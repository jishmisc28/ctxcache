"""Dynamic wrapper proxy for LLM clients supporting observe and safe modes."""

from __future__ import annotations

import copy
import inspect
import logging
import time
import warnings
from collections.abc import AsyncIterator, Callable, Iterator
from decimal import Decimal
from typing import Any

from ctxcache import CtxCachePrefixBreak
from ctxcache.adapters import (
    NormalizedUsage,
    parse_anthropic_usage,
    parse_bedrock_converse_usage,
    parse_gemini_usage,
    parse_openai_usage,
)
from ctxcache.cost import CallCost, compute_call_cost
from ctxcache.guard import PrefixGuard
from ctxcache.layout import (
    LayoutMemory,
    optimize_chat_messages,
    optimize_converse_system,
    optimize_layout,
)
from ctxcache.ledger import Ledger
from ctxcache.otel import record_span
from ctxcache.planner import get_ttl_optimizer, plan_breakpoints
from ctxcache.segments import contents_as_messages, segment_request
from ctxcache.sim.tokens import count_text_tokens
from ctxcache.trace import TraceRecorder, get_trace_recorder

logger = logging.getLogger(__name__)

# Arguments CtxCache understands and the model API does not.
_CTXCACHE_ONLY = frozenset({"session_id"})


def _mark_anthropic_system(provider: str, mod_kwargs: dict[str, Any], plan: Any) -> str | None:
    """Put one cache_control marker on the Anthropic system text.

    The system words stay the same. A string system becomes one text block so
    the marker has somewhere to sit. A system the caller already marked is left
    alone. Observe never reaches this function.
    """
    if provider != "anthropic" or not plan.should_cache or not plan.breakpoints:
        return None
    system = mod_kwargs.get("system")
    if not system:
        return None
    ttl = "1h" if plan.breakpoints[0].ttl_seconds >= 3600 else "5m"
    marker = {"type": "ephemeral", "ttl": ttl}
    if isinstance(system, str):
        mod_kwargs["system"] = [{"type": "text", "text": system, "cache_control": marker}]
        return ttl
    if isinstance(system, list) and system and isinstance(system[-1], dict):
        if "cache_control" in system[-1]:
            return None
        system[-1] = {**system[-1], "cache_control": marker}
        return ttl
    return None


class WrappedMethod:
    """Intercepts client creation calls to measure, protect, and trace prompt caching."""

    def __init__(
        self,
        target_fn: Callable[..., Any],
        provider: str,
        api: str,
        mode: str,
        record: bool,
        strict: bool,
        recorder: TraceRecorder | None = None,
        ledger: Ledger | None = None,
    ):
        self._target_fn = target_fn
        self.provider = provider
        self.api = api
        self.mode = mode
        self.record = record
        self.strict = strict
        self.recorder = recorder or get_trace_recorder()
        self.ledger = ledger or Ledger()
        self.guard = PrefixGuard(strict=strict)
        self._guards: dict[str, PrefixGuard] = {}
        self._layout_memory: dict[str, LayoutMemory] = {}
        self._call_counter = 0
        self._first_seen_tools_order: dict[str, list[dict[str, Any]]] = {}

    def _get_guard(self, session_id: str, ttl_seconds: float | None = None) -> PrefixGuard:
        guard = self._guards.get(session_id)
        if guard is None:
            guard = PrefixGuard(
                strict=self.strict if self.mode in ("safe", "optimize") else False,
                ttl_seconds=ttl_seconds if ttl_seconds is not None else 3600.0,
            )
            self._guards[session_id] = guard
        elif ttl_seconds is not None:
            guard.ttl_seconds = ttl_seconds
        return guard

    def _extract_request_ttl(self, kwargs: dict[str, Any]) -> float | None:
        if self.provider != "anthropic":
            return None
        ttls: list[float] = []
        for container in (kwargs.get("system"), kwargs.get("messages"), kwargs.get("tools")):
            if isinstance(container, list):
                for item in container:
                    if isinstance(item, dict):
                        cc = item.get("cache_control")
                        if isinstance(cc, dict) and cc.get("type") == "ephemeral":
                            ttl_str = cc.get("ttl", "5m")
                            ttls.append(3600.0 if ttl_str == "1h" else 300.0)
        return min(ttls) if ttls else None

    def _process_safe_request(
        self,
        kwargs: dict[str, Any],
        session_id: str,
        cache_key_session: str | None = None,
    ) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
        """Safe mode request processing:

        - Restores first-seen tool order if reordered (INV-02)
        - Preserves exact message and tool content
        - Adds cache planning metadata
        - Evaluates prefix guard divergence
        """
        mod_kwargs = copy.deepcopy(kwargs)
        breaks_list: list[dict[str, Any]] = []
        changes_list: list[dict[str, Any]] = []

        # 1. Restore first-seen tool order if application reordered them
        tools = mod_kwargs.get("tools")
        if tools and isinstance(tools, list):
            if session_id not in self._first_seen_tools_order:
                self._first_seen_tools_order[session_id] = list(tools)
            else:
                first_seen = self._first_seen_tools_order[session_id]
                first_seen_names = [str(t.get("name", "")) for t in first_seen]
                current_names = [str(t.get("name", "")) for t in tools]
                if (
                    sorted(first_seen_names) == sorted(current_names)
                    and first_seen_names != current_names
                ):
                    # Restore first-seen order!
                    tool_map = {str(t.get("name", "")): t for t in tools}
                    restored_tools = [
                        tool_map[name] for name in first_seen_names if name in tool_map
                    ]
                    mod_kwargs["tools"] = restored_tools
                    changes_list.append(
                        {
                            "kind": "tool_order_restored",
                            "first_seen_order": first_seen_names,
                            "reordered_order": current_names,
                            "details": "Restored first-seen tool order to protect prefix cache",
                        }
                    )
                    breaks_list.append(
                        {
                            "cause": "tools_reordered",
                            "user_caused": True,
                            "level": "tools",
                            "details": "Restored first-seen tool order in safe mode",
                        }
                    )

        # In optimize mode: optimize layout (relocate volatile system prompts, offload large tool outputs)
        if self.mode == "optimize":
            layout_memory = self._layout_memory.setdefault(session_id, LayoutMemory())
            raw_messages = mod_kwargs.get("messages")
            chat_messages: list[dict[str, Any]] | None = None
            if isinstance(raw_messages, list) and all(
                isinstance(item, dict) for item in raw_messages
            ):
                typed_messages: list[dict[str, Any]] = list(raw_messages)
                if any(message.get("role") == "system" for message in typed_messages):
                    chat_messages = typed_messages
            system_value = mod_kwargs.get("system", "")
            if isinstance(system_value, list):
                raw_for_converse = mod_kwargs.get("messages", [])
                converse_messages = raw_for_converse if isinstance(raw_for_converse, list) else []
                opt_system, opt_messages, layout_changes = optimize_converse_system(
                    system_value,
                    converse_messages,
                    tools=mod_kwargs.get("tools"),
                    memory=layout_memory,
                )
                if opt_system != system_value:
                    mod_kwargs["system"] = opt_system
                if opt_messages != converse_messages:
                    mod_kwargs["messages"] = opt_messages
                changes_list.extend(layout_changes)
            elif not mod_kwargs.get("system") and chat_messages is not None:
                opt_messages, layout_changes = optimize_chat_messages(
                    chat_messages,
                    tools=mod_kwargs.get("tools"),
                    memory=layout_memory,
                )
                if opt_messages != chat_messages:
                    mod_kwargs["messages"] = opt_messages
                changes_list.extend(layout_changes)
            else:
                system_text = system_value if isinstance(system_value, str) else ""
                layout_system, layout_messages, layout_changes = optimize_layout(
                    system=system_text,
                    messages=mod_kwargs.get("messages", []),
                    tools=mod_kwargs.get("tools"),
                    memory=layout_memory,
                )
                if layout_system != system_text:
                    mod_kwargs["system"] = layout_system
                if layout_messages != mod_kwargs.get("messages", []):
                    mod_kwargs["messages"] = layout_messages
                changes_list.extend(layout_changes)

        # 2. Segment request. Gemini puts the prompt in ``contents``, not ``messages``.
        # Counting only ``messages`` scored that prompt as 0 tokens.
        messages = mod_kwargs.get("messages") or []
        if not messages and "contents" in mod_kwargs:
            messages = contents_as_messages(mod_kwargs.get("contents"))
        system = mod_kwargs.get("system", "")
        segments = segment_request(
            system=system,
            tools=mod_kwargs.get("tools"),
            messages=messages,
        )

        # 3. Guard divergence check (raises CtxCachePrefixBreak if strict=True)
        total_tokens = sum(count_text_tokens(str(s.data)) for s in segments)
        guard = self._get_guard(session_id, ttl_seconds=self._extract_request_ttl(mod_kwargs))
        event = guard.evaluate_call(
            curr_params={k: v for k, v in kwargs.items() if k in ("model", "temperature")},
            curr_tools=mod_kwargs.get("tools", []),
            curr_system=str(system),
            curr_messages=messages,
            total_tokens=total_tokens,
            ts=time.time(),
        )
        if event is not None:
            breaks_list.append(
                {
                    "cause": event.cause,
                    "user_caused": event.user_caused,
                    "level": event.level,
                    "details": event.details,
                }
            )

        # 4. Plan breakpoints and TTL optimization (§5.4)
        from ctxcache import get_current_session

        curr_session = get_current_session()
        expected_calls = 2
        expected_pause = False
        if curr_session is not None:
            if curr_session._expected_calls is not None:
                expected_calls = curr_session._expected_calls
            expected_pause = curr_session._expected_pause

        get_ttl_optimizer().record_call(session_id)

        plan = plan_breakpoints(
            provider=self.provider,
            segments=segments,
            expected_calls=expected_calls,
            session_id=cache_key_session,
            expected_pause=expected_pause,
        )
        if plan.should_cache and plan.prompt_cache_key:
            mod_kwargs["prompt_cache_key"] = plan.prompt_cache_key
        ttl = _mark_anthropic_system(self.provider, mod_kwargs, plan)
        if ttl is not None:
            changes_list.append(
                {
                    "kind": "cache_control_added",
                    "ttl": ttl,
                    "details": "Marked the Anthropic system block for prompt caching",
                }
            )

        return mod_kwargs, breaks_list, changes_list

    def _outbound_kwargs(self, send_kwargs: dict[str, Any]) -> dict[str, Any]:
        """Drop CtxCache-only arguments before the provider sees the call.

        ``prompt_cache_key`` is an OpenAI field. Gemini and Converse reject it.
        """
        cleaned = {key: value for key, value in send_kwargs.items() if key not in _CTXCACHE_ONLY}
        if self.provider != "openai":
            cleaned.pop("prompt_cache_key", None)
        return cleaned

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        self._call_counter += 1
        call_idx = self._call_counter
        explicit_session = kwargs.get("session_id")
        session_id = str(explicit_session) if explicit_session else "default"
        cache_key_session = str(explicit_session) if explicit_session else None

        send_kwargs = kwargs
        recorded_breaks: list[dict[str, Any]] = []
        recorded_changes: list[dict[str, Any]] = []

        if self.mode == "observe":
            # INV-01: observe sends byte-identical requests
            send_kwargs = kwargs
            try:
                obs_messages = kwargs.get("messages") or []
                if not obs_messages and "contents" in kwargs:
                    obs_messages = contents_as_messages(kwargs.get("contents"))
                obs_system = kwargs.get("system", "")
                obs_segments = segment_request(
                    system=obs_system,
                    tools=kwargs.get("tools"),
                    messages=obs_messages,
                )
                obs_tokens = sum(count_text_tokens(str(s.data)) for s in obs_segments)
                guard = self._get_guard(session_id, ttl_seconds=self._extract_request_ttl(kwargs))
                obs_event = guard.evaluate_call(
                    curr_params={k: v for k, v in kwargs.items() if k in ("model", "temperature")},
                    curr_tools=kwargs.get("tools", []),
                    curr_system=str(obs_system),
                    curr_messages=obs_messages,
                    total_tokens=obs_tokens,
                    ts=time.time(),
                )
                if obs_event is not None:
                    recorded_breaks.append(
                        {
                            "cause": obs_event.cause,
                            "user_caused": obs_event.user_caused,
                            "level": obs_event.level,
                            "details": obs_event.details,
                        }
                    )
            except Exception:
                logger.debug("Observe guard evaluation failed", exc_info=True)
        elif self.mode in ("safe", "optimize"):
            try:
                send_kwargs, recorded_breaks, recorded_changes = self._process_safe_request(
                    kwargs, session_id, cache_key_session
                )
            except CtxCachePrefixBreak:
                raise
            except Exception as e:
                # INV-07: Fail-open: internal error sends original request unchanged and records ctxcache_error
                logger.exception(
                    "CtxCache internal error; failing open with original request: %s", e
                )
                send_kwargs = kwargs
                recorded_breaks.append(
                    {
                        "cause": "ctxcache_error",
                        "user_caused": False,
                        "level": "system",
                        "details": f"Internal CtxCache exception: {e}",
                    }
                )

        ts_start = time.time()
        model_name = str(kwargs.get("model", "unknown"))
        response = self._target_fn(*args, **self._outbound_kwargs(send_kwargs))

        if inspect.isasyncgen(response):
            return self._wrap_async_stream(
                response,
                args=args,
                kwargs=kwargs,
                session_id=session_id,
                call_idx=call_idx,
                model_name=model_name,
                ts_start=ts_start,
                recorded_breaks=recorded_breaks,
                recorded_changes=recorded_changes,
            )
        if inspect.iscoroutine(response):
            return self._wrap_coroutine(
                response,
                args=args,
                kwargs=kwargs,
                session_id=session_id,
                call_idx=call_idx,
                model_name=model_name,
                ts_start=ts_start,
                recorded_breaks=recorded_breaks,
                recorded_changes=recorded_changes,
            )
        if self._is_sync_stream(response, kwargs.get("stream")):
            return self._wrap_sync_stream(
                response,
                args=args,
                kwargs=kwargs,
                session_id=session_id,
                call_idx=call_idx,
                model_name=model_name,
                ts_start=ts_start,
                recorded_breaks=recorded_breaks,
                recorded_changes=recorded_changes,
            )

        self._finalize_quietly(
            response,
            args=args,
            kwargs=kwargs,
            session_id=session_id,
            call_idx=call_idx,
            model_name=model_name,
            ts_start=ts_start,
            ts_end=time.time(),
            ts_first_token=None,
            recorded_breaks=recorded_breaks,
            recorded_changes=recorded_changes,
        )
        return response

    def _is_sync_stream(self, response: Any, stream_flag: Any) -> bool:
        if not stream_flag or isinstance(response, (str, bytes, dict, list)):
            return False
        return isinstance(response, Iterator)

    def _finalize_call(
        self,
        response: Any,
        *,
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        session_id: str,
        call_idx: int,
        model_name: str,
        ts_start: float,
        ts_end: float,
        ts_first_token: float | None,
        recorded_breaks: list[dict[str, Any]],
        recorded_changes: list[dict[str, Any]],
    ) -> None:
        normalized_usage = (
            self._extract_usage(response)
            if response is not None
            else NormalizedUsage(read=0, write=0, uncached=0, output=0, total_input=0, raw={})
        )
        usage_reported = bool(normalized_usage.raw)
        priced = True
        try:
            cost_info = compute_call_cost(
                provider=self.provider,
                model=model_name,
                read_tokens=normalized_usage.read,
                write_tokens=normalized_usage.write,
                uncached_tokens=normalized_usage.uncached,
                output_tokens=normalized_usage.output,
                write_5m_tokens=normalized_usage.write_5m,
                write_1h_tokens=normalized_usage.write_1h,
            )
        except KeyError as exc:
            priced = False
            logger.warning("No sourced price for %s/%s", self.provider, model_name)
            cost_info = CallCost(
                actual_cost=Decimal("0"),
                uncached_baseline=Decimal("0"),
                savings_amount=Decimal("0"),
                cost_ratio=Decimal("1"),
            )
            recorded_breaks.append(
                {
                    "cause": "ctxcache_error",
                    "user_caused": False,
                    "level": "system",
                    "details": f"No sourced price in providers.toml: {exc}",
                }
            )

        prefix_was_stable = not any(
            item.get("cause") not in ("ctxcache_error",) for item in recorded_breaks
        )
        if (
            self.mode in ("safe", "optimize")
            and call_idx > 1
            and prefix_was_stable
            and usage_reported
            and normalized_usage.read == 0
            and normalized_usage.total_input >= self.guard.min_prefix_tokens
        ):
            recorded_breaks.append(
                {
                    "cause": "provider_miss",
                    "user_caused": False,
                    "level": "system",
                    "details": "Identical prefix had 0 cached tokens reported by the provider",
                }
            )

        self.ledger.record_call(
            session_id=session_id,
            call_index=call_idx,
            ts_start=ts_start,
            ts_end=ts_end,
            provider=self.provider,
            model=model_name,
            mode=self.mode,
            read_tokens=normalized_usage.read,
            write_tokens=normalized_usage.write,
            uncached_tokens=normalized_usage.uncached,
            output_tokens=normalized_usage.output,
            cost_usd=cost_info.actual_cost,
            breaks_count=len(recorded_breaks),
            usage_reported=usage_reported,
            priced=priced,
        )
        record_span(
            session_id=session_id,
            call_index=call_idx,
            provider=self.provider,
            model=model_name,
            mode=self.mode,
            read_tokens=normalized_usage.read,
            write_tokens=normalized_usage.write,
            uncached_tokens=normalized_usage.uncached,
            output_tokens=normalized_usage.output,
            cost_usd=str(cost_info.actual_cost),
            breaks_count=len(recorded_breaks),
        )
        body_to_record = None
        if self.record and response is not None:
            body_to_record = {
                "request": {
                    "args": [str(a) for a in args],
                    "kwargs": {k: v for k, v in kwargs.items() if k != "client"},
                },
                "response": self._extract_response_body(response),
            }
        self.recorder.record_call(
            session_id=session_id,
            call_index=call_idx,
            ts_start=ts_start,
            ts_end=ts_end,
            ts_first_token=ts_first_token,
            provider=self.provider,
            api=self.api,
            model=model_name,
            mode=self.mode,
            params={
                k: v
                for k, v in kwargs.items()
                if k in ("temperature", "top_p", "max_tokens", "stream")
            },
            fingerprints={"tools": [], "system": [], "messages": []},
            usage={
                "raw": normalized_usage.raw,
                "read": normalized_usage.read,
                "write": normalized_usage.write,
                "uncached": normalized_usage.uncached,
                "output": normalized_usage.output,
                "cost_usd": str(cost_info.actual_cost),
                "usage_reported": usage_reported,
                "priced": priced,
                **({} if usage_reported else {"status": "usage not reported"}),
            },
            breaks=recorded_breaks,
            changes=recorded_changes,
            body=body_to_record,
            record_body=self.record,
        )

    def _merge_stream_usage(self, acc: dict[str, Any], item: Any) -> None:
        sources: list[Any] = []
        if isinstance(item, dict):
            msg = item.get("message")
            if isinstance(msg, dict) and msg.get("usage") is not None:
                sources.append(msg["usage"])
            elif msg is not None and getattr(msg, "usage", None) is not None:
                sources.append(msg.usage)
            meta = item.get("metadata")
            if isinstance(meta, dict) and meta.get("usage") is not None:
                sources.append(meta["usage"])
            if item.get("usage") is not None:
                sources.append(item["usage"])
        else:
            if hasattr(item, "message") and item.message is not None:
                msg_usage = getattr(item.message, "usage", None)
                if msg_usage is not None:
                    sources.append(msg_usage)
            if hasattr(item, "usage") and item.usage is not None:
                sources.append(item.usage)
        for src in sources:
            if hasattr(src, "model_dump"):
                d = src.model_dump()
            elif isinstance(src, dict):
                d = src
            else:
                d = {k: getattr(src, k) for k in dir(src) if not k.startswith("_")}
            for k, v in d.items():
                if v is not None:
                    acc[k] = v

    def _wrap_sync_stream(
        self,
        response: Iterator[Any],
        **finish: Any,
    ) -> Iterator[Any]:
        def chunks() -> Iterator[Any]:
            first_at: float | None = None
            last: Any = None
            stream_usage: dict[str, Any] = {}
            try:
                for item in response:
                    if first_at is None:
                        first_at = time.time()
                    self._merge_stream_usage(stream_usage, item)
                    last = item
                    yield item
            finally:
                final_obj = (
                    type("_StreamResult", (), {"usage": stream_usage})() if stream_usage else last
                )
                self._finalize_quietly(final_obj, ts_first_token=first_at, **finish)

        return chunks()

    def _wrap_coroutine(self, response: Any, **finish: Any) -> Any:
        async def awaited() -> Any:
            inner = await response
            if hasattr(inner, "__aiter__") and not isinstance(inner, (str, bytes, dict, list)):
                return self._wrap_async_stream(inner, **finish)
            self._finalize_quietly(inner, ts_first_token=None, ts_end=time.time(), **finish)
            return inner

        return awaited()

    def _wrap_async_stream(self, response: AsyncIterator[Any], **finish: Any) -> AsyncIterator[Any]:
        async def chunks() -> AsyncIterator[Any]:
            first_at: float | None = None
            last: Any = None
            stream_usage: dict[str, Any] = {}
            try:
                async for item in response:
                    if first_at is None:
                        first_at = time.time()
                    self._merge_stream_usage(stream_usage, item)
                    last = item
                    yield item
            finally:
                final_obj = (
                    type("_StreamResult", (), {"usage": stream_usage})() if stream_usage else last
                )
                self._finalize_quietly(final_obj, ts_first_token=first_at, **finish)

        return chunks()

    def _finalize_quietly(self, response: Any, **finish: Any) -> None:
        try:
            self._finalize_call(
                response,
                ts_end=finish.pop("ts_end", time.time()),
                **finish,
            )
        except Exception:
            logger.exception("CtxCache could not record a finished call")

    def _extract_usage(self, response: Any) -> NormalizedUsage:
        """Normalize usage across providers into read, write, uncached, output (INV-06)."""
        if hasattr(response, "usage") and response.usage is not None:
            raw_u = response.usage
            if self.provider == "bedrock" or (
                isinstance(raw_u, dict) and "cacheReadInputTokens" in raw_u
            ):
                return parse_bedrock_converse_usage(raw_u)
            if self.provider == "anthropic" or (
                isinstance(raw_u, dict) and "cache_read_input_tokens" in raw_u
            ):
                return parse_anthropic_usage(raw_u)
            return parse_openai_usage(raw_u)

        if hasattr(response, "usage_metadata") and response.usage_metadata is not None:
            return parse_gemini_usage(response.usage_metadata)

        # Default fallback: zero usage
        return NormalizedUsage(read=0, write=0, uncached=0, output=0, total_input=0, raw={})

    def _extract_response_body(self, response: Any) -> Any:
        if hasattr(response, "model_dump"):
            return response.model_dump()
        if hasattr(response, "to_dict"):
            return response.to_dict()
        return str(response)


_UNWRAPPED_PASSTHROUGH_ATTRS = frozenset(
    {
        "stream",
        "parse",
        "beta",
        "with_raw_response",
        "with_streaming_response",
        "converse",
        "converse_stream",
    }
)
_WARNED_UNWRAPPED_ATTRS: set[str] = set()


def _detect_provider_from_client(target_client: Any) -> str | None:
    """Detect provider from the client's module path (reliable across sub-resources)."""
    mod = (getattr(type(target_client), "__module__", "") or "").lower()
    if mod == "openai" or mod.startswith("openai."):
        return "openai"
    if mod == "anthropic" or mod.startswith("anthropic."):
        return "anthropic"
    if mod.startswith("google.genai") or mod.startswith("google.generativeai"):
        return "gemini"
    if mod.startswith("botocore") or mod.startswith("boto3"):
        return "bedrock"
    return None


class WrappedClientProxy:
    """Proxy that wraps a provider client's create/generate methods."""

    def __init__(
        self,
        target_client: Any,
        mode: str = "safe",
        record: bool = False,
        strict: bool = False,
        recorder: TraceRecorder | None = None,
        ledger: Ledger | None = None,
        provider: str | None = None,
    ):
        self._target_client = target_client
        self.mode = mode
        self.record = record
        self.strict = strict
        self.recorder = recorder
        self.ledger = ledger
        self._provider = provider or _detect_provider_from_client(target_client)
        self._sub_proxies: dict[str, Any] = {}
        self._wrapped_methods: dict[str, WrappedMethod] = {}

    def __getattr__(self, name: str) -> Any:
        attr = getattr(self._target_client, name)

        if name in _UNWRAPPED_PASSTHROUGH_ATTRS:
            warn_key = f"{type(self._target_client).__name__}.{name}"
            if warn_key not in _WARNED_UNWRAPPED_ATTRS:
                _WARNED_UNWRAPPED_ATTRS.add(warn_key)
                warnings.warn(
                    f"ctxcache does not wrap '{name}' on {type(self._target_client).__name__}; "
                    "calls through this path pass through unrecorded. "
                    "Use create()/generate_content() for caching and ledger tracking.",
                    UserWarning,
                    stacklevel=2,
                )
            return attr

        if name == "with_options" and callable(attr):

            def _wrapped_with_options(*args: Any, **kwargs: Any) -> Any:
                new_target = attr(*args, **kwargs)
                return WrappedClientProxy(
                    new_target,
                    mode=self.mode,
                    record=self.record,
                    strict=self.strict,
                    recorder=self.recorder,
                    ledger=self.ledger,
                    provider=self._provider,
                )

            return _wrapped_with_options

        if name in ("messages", "chat", "models", "responses", "completions"):
            if name not in self._sub_proxies:
                self._sub_proxies[name] = WrappedClientProxy(
                    attr,
                    mode=self.mode,
                    record=self.record,
                    strict=self.strict,
                    recorder=self.recorder,
                    ledger=self.ledger,
                    provider=self._provider,
                )
            return self._sub_proxies[name]

        if name in ("create", "generate_content") and callable(attr):
            if name not in self._wrapped_methods:
                target_class_name = self._target_client.__class__.__name__.lower()
                provider = self._provider or _detect_provider_from_client(self._target_client)
                api = name
                if provider is None:
                    provider = "gemini"
                    if "anthropic" in target_class_name or "messages" in target_class_name:
                        provider = "anthropic"
                    elif "bedrock" in target_class_name:
                        provider = "bedrock"
                    elif (
                        "openai" in target_class_name
                        or "chat" in target_class_name
                        or "completions" in target_class_name
                        or "responses" in target_class_name
                    ):
                        provider = "openai"
                    elif any(k in target_class_name for k in ("gemini", "models", "genai")):
                        provider = "gemini"

                if provider == "anthropic":
                    api = "messages"
                elif provider == "bedrock":
                    api = "converse"
                elif provider == "openai":
                    api = "responses" if "responses" in target_class_name else "chat"
                elif provider == "gemini":
                    api = "generate_content"

                self._wrapped_methods[name] = WrappedMethod(
                    attr,
                    provider=provider,
                    api=api,
                    mode=self.mode,
                    record=self.record,
                    strict=self.strict,
                    recorder=self.recorder,
                    ledger=self.ledger,
                )

            return self._wrapped_methods[name]

        return attr
