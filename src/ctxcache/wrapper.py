"""Dynamic wrapper proxy for LLM clients supporting observe and safe modes."""

from __future__ import annotations

import copy
import inspect
import logging
import threading
import time
import warnings
from collections import OrderedDict
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from ctxcache import CtxCachePrefixBreak, clock
from ctxcache.adapters import (
    NormalizedUsage,
    parse_anthropic_usage,
    parse_bedrock_converse_usage,
    parse_gemini_usage,
    parse_openai_usage,
)
from ctxcache.cost import (
    CallCost,
    cache_hit_saves_money,
    compute_call_cost,
    min_prefix_tokens,
    supports_cache_points,
    supports_explicit_breakpoints,
)
from ctxcache.fingerprint import fingerprint_message
from ctxcache.guard import PrefixGuard
from ctxcache.layout import LayoutMemory
from ctxcache.ledger import Ledger
from ctxcache.markers import (
    caller_has_markers,
    has_cache_points,
    mark_conversation,
    mark_converse_conversation,
    mark_converse_system,
    mark_openai_instructions,
    mark_system,
    mark_tools,
    openai_caller_manages,
    stop_openai_cache_writes,
)
from ctxcache.marking import MarkingPolicy
from ctxcache.otel import record_span
from ctxcache.planner import plan_breakpoints
from ctxcache.request_view import RequestView
from ctxcache.segments import Segment, segment_request
from ctxcache.sim.tokens import count_text_tokens
from ctxcache.streams import RecordedAsyncStream, RecordedStream
from ctxcache.toolorder import first_spelling, stable_order, tool_name
from ctxcache.trace import TraceRecorder, get_trace_recorder
from ctxcache.volatile_text import VOLATILE_PATTERN

logger = logging.getLogger(__name__)

# Arguments CtxCache understands and the model API does not.
_CTXCACHE_ONLY = frozenset({"session_id"})


# Token counts here are estimates, so only a prompt clearly under the minimum counts as under.
_MINIMUM_MARGIN = 0.75

# Sessions kept in memory per wrapped method. The oldest is dropped first, so a
# server that uses one session id per user does not grow without limit.
MAX_SESSIONS = 4096


@dataclass
class _SessionState:
    """What this process remembers about one session."""

    guard: PrefixGuard
    cacheable: bool = False  # the last request could write a cache entry
    expect_hit: bool = False  # and so could this one, so a stable prefix should hit
    tool_order: list[str] = field(default_factory=list)
    tool_spelling: dict[str, Any] = field(default_factory=dict)
    layout: LayoutMemory = field(default_factory=LayoutMemory)
    marking: MarkingPolicy = field(default_factory=MarkingPolicy)
    tools_marking: MarkingPolicy = field(default_factory=MarkingPolicy)


def _estimate_tokens(data: Any) -> int:
    if isinstance(data, dict) and isinstance(data.get("content"), str):
        return count_text_tokens(data["content"]) + 8
    return count_text_tokens(str(data))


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
        self._sessions: OrderedDict[str, _SessionState] = OrderedDict()
        self._lock = threading.RLock()
        self._call_counter = 0

    def _session(self, session_id: str) -> _SessionState:
        state = self._sessions.get(session_id)
        if state is None:
            strict = self.strict if self.mode in ("safe", "optimize") else False
            state = _SessionState(guard=PrefixGuard(strict=strict, ttl_seconds=3600.0))
            self._sessions[session_id] = state
            while len(self._sessions) > MAX_SESSIONS:
                self._sessions.popitem(last=False)
        self._sessions.move_to_end(session_id)
        return state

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
        notes: list[str] | None = None,
    ) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
        """Build the request to send in safe and optimize modes.

        Safe mode keeps every message, system, and tool text the caller passed. It
        may reorder tools into first-seen order (INV-02), add cache markers, and
        append text the caller attached with ``ctxcache.volatile``. Optimize mode
        also moves per-call values out of the system prompt.
        """
        mod_kwargs = copy.deepcopy(kwargs)
        view = RequestView(mod_kwargs)
        state = self._session(session_id)
        breaks_list: list[dict[str, Any]] = []
        changes_list: list[dict[str, Any]] = []

        # 1. Tools go back to the order the provider saw first.
        tools = view.tools
        if tools:
            ordered = stable_order(tools, state.tool_order)
            if ordered is not tools:
                view.set_tools(ordered)
                changes_list.append(
                    {
                        "kind": "tool_order_restored",
                        "first_seen_order": [tool_name(t) for t in ordered],
                        "reordered_order": [tool_name(t) for t in tools],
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

            spelled = first_spelling(ordered, state.tool_spelling)
            if spelled is not ordered:
                view.set_tools(spelled)
                details = "Restored the JSON key order the tools were first sent with"
                changes_list.append({"kind": "tool_keys_restored", "details": details})

        # 2. Per-call text goes to the tail, when a cache hit is worth having.
        move = self.mode == "optimize"
        if move:
            reason = self._why_not_move(view, mod_kwargs)
            if reason is not None:
                move = False
                changes_list.append({"kind": "volatile_not_moved", "details": reason})
        changes_list.extend(view.rewrite(state.layout, notes or [], move_system_text=move))

        # 3. Compare with the previous call (raises CtxCachePrefixBreak if strict).
        segments = segment_request(system=view.system, tools=view.tools, messages=view.messages)
        event = self._evaluate_guard(state, view, mod_kwargs, segments)
        if event is not None:
            breaks_list.append(event)

        # 4. Cache markers and routing key.
        self._add_cache_metadata(mod_kwargs, state, segments, cache_key_session, changes_list)
        # A miss is the provider's only when this call and the last one could cache.
        held_back = any(
            c["kind"] in ("cache_control_skipped", "cache_writes_stopped") for c in changes_list
        )
        state.expect_hit = state.cacheable and not held_back
        state.cacheable = not held_back
        return mod_kwargs, breaks_list, changes_list

    def _why_not_move(self, view: RequestView, kwargs: dict[str, Any]) -> str | None:
        """A reason to leave a per-call value where it is, or None to move it.

        Moving text changes what the model reads, so it has to buy something.
        """
        text = self._instruction_text(kwargs) if view.kind != "gemini" else str(view.system)
        if not VOLATILE_PATTERN.search(text):
            return None  # Nothing to move, so nothing to explain.
        model = str(kwargs.get("model") or kwargs.get("modelId"))
        saves = cache_hit_saves_money(self.provider, model)
        if saves is None:
            return f"No price is known for {model}, so moving text could raise the bill"
        if not saves:
            return (
                f"At {model}'s list price a cache hit costs more than writing the prompt "
                "again, so the per-call value was left in place"
            )
        minimum = min_prefix_tokens(self.provider, model)
        if minimum is not None:
            size = sum(_estimate_tokens(part) for part in (text, view.tools, view.messages))
            if size < minimum * _MINIMUM_MARGIN:
                return f"The prompt is under {model}'s {minimum}-token cache minimum"
        return None

    def _evaluate_guard(
        self,
        state: _SessionState,
        view: RequestView,
        kwargs: dict[str, Any],
        segments: list[Segment],
    ) -> dict[str, Any] | None:
        total_tokens = sum(_estimate_tokens(s.data) for s in segments)
        minimum = min_prefix_tokens(
            self.provider, str(kwargs.get("model") or kwargs.get("modelId"))
        )
        if minimum is not None:
            state.guard.min_prefix_tokens = minimum
        ttl = self._extract_request_ttl(kwargs)
        if ttl is not None:
            state.guard.ttl_seconds = ttl
        event = state.guard.evaluate_call(
            curr_params={k: v for k, v in kwargs.items() if k in ("model", "temperature")},
            curr_tools=view.tools,
            curr_system=str(view.system),
            curr_messages=view.messages,
            total_tokens=total_tokens,
            ts=clock.now(),
        )
        if event is None:
            return None
        return {
            "cause": event.cause,
            "user_caused": event.user_caused,
            "level": event.level,
            "details": event.details,
        }

    def _add_cache_metadata(
        self,
        mod_kwargs: dict[str, Any],
        state: _SessionState,
        segments: list[Segment],
        cache_key_session: str | None,
        changes_list: list[dict[str, Any]],
    ) -> None:
        from ctxcache import get_current_session

        curr_session = get_current_session()
        expected_calls = 2
        expected_pause = False
        if curr_session is not None:
            if curr_session._expected_calls is not None:
                expected_calls = curr_session._expected_calls
            expected_pause = curr_session._expected_pause

        plan = plan_breakpoints(
            provider=self.provider,
            segments=segments,
            expected_calls=expected_calls,
            session_id=cache_key_session,
            expected_pause=expected_pause,
        )
        if not plan.should_cache:
            return
        if plan.prompt_cache_key and self.provider == "openai":
            mod_kwargs.setdefault("prompt_cache_key", plan.prompt_cache_key)

        def changed(kind: str, details: str, **extra: Any) -> None:
            changes_list.append({"kind": kind, **extra, "details": details})

        model = str(mod_kwargs.get("model") or mod_kwargs.get("modelId"))
        if self.provider == "bedrock":
            if supports_cache_points("bedrock", model) and not has_cache_points(mod_kwargs):
                if mark_converse_system(mod_kwargs):
                    changed("cache_point_added", "Added a cachePoint after the system prompt")
                if state.guard.conversation_grew and mark_converse_conversation(mod_kwargs):
                    changed("cache_point_added", "Added a cachePoint after the newest message")
            return
        openai_markers = self.provider == "openai" and supports_explicit_breakpoints(
            "openai", model
        )
        if not openai_markers and self.provider != "anthropic":
            return

        leading = self._instruction_text(mod_kwargs)
        tool_prints = "".join(fingerprint_message(t) for t in mod_kwargs.get("tools") or [])
        now = clock.now()
        ttl = state.marking.ttl_for(fingerprint_message([tool_prints, leading]), leading, now)
        if plan.breakpoints and plan.breakpoints[0].ttl_seconds >= 3600 and ttl == "5m":
            ttl = "1h"  # The caller said a pause is coming.

        if openai_markers:
            if openai_caller_manages(mod_kwargs):
                return
            if ttl is not None and mark_openai_instructions(mod_kwargs):
                changed(
                    "cache_breakpoint_added",
                    "Marked the end of the instructions so a new question can reuse them",
                )
            elif ttl is None and stop_openai_cache_writes(mod_kwargs):
                changed(
                    "cache_writes_stopped",
                    "The instructions change between calls, so a cache write would be wasted",
                )
            return

        if not plan.breakpoints or caller_has_markers(mod_kwargs):
            return
        if ttl is None:
            tools_ttl = state.tools_marking.ttl_for(tool_prints, "", now) if tool_prints else None
            if tools_ttl is not None and mark_tools(mod_kwargs, tools_ttl):
                changed(
                    "cache_control_added",
                    "Marked the tools only: the system prompt changes between calls",
                    ttl=tools_ttl,
                )
            else:
                changed(
                    "cache_control_skipped",
                    "The prompt changes between calls, so a cache write would be wasted",
                )
            return
        if mark_system(mod_kwargs, ttl):
            changed(
                "cache_control_added",
                "Marked the Anthropic system block for prompt caching",
                ttl=ttl,
            )
        # The conversation is worth caching once it has been seen to grow by
        # appending. A one-shot prompt, or one whose history is rebuilt each time,
        # would pay the write premium and never read it back.
        if state.guard.conversation_grew and mark_conversation(mod_kwargs, ttl):
            changed(
                "cache_control_added",
                "Marked the newest message so the next turn reads this history",
                ttl=ttl,
            )

    @staticmethod
    def _instruction_text(kwargs: dict[str, Any]) -> str:
        """System text, or the leading system and developer messages."""
        parts = [str(kwargs.get("system") or kwargs.get("instructions") or "")]
        items = kwargs.get("messages") or kwargs.get("input")
        for item in items if isinstance(items, list) else []:
            if not isinstance(item, dict) or item.get("role") not in ("system", "developer"):
                break
            parts.append(str(item.get("content")))
        return "\n".join(parts)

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
        from ctxcache import get_current_session

        context = get_current_session()
        explicit_session = kwargs.get("session_id") or (context.session_id if context else None)
        session_id = str(explicit_session) if explicit_session else "default"
        cache_key_session = str(explicit_session) if explicit_session else None

        send_kwargs = kwargs
        recorded_breaks: list[dict[str, Any]] = []
        recorded_changes: list[dict[str, Any]] = []

        if self.mode == "observe":
            # INV-01: observe sends byte-identical requests
            send_kwargs = kwargs
            try:
                if context is not None and context.pop_volatile():
                    logger.warning(
                        "ctxcache.volatile() text is not sent in observe mode, because observe "
                        "never changes the request. Use mode='safe' or mode='optimize'."
                    )
                with self._lock:
                    state = self._session(session_id)
                    view = RequestView(kwargs)
                    segments = segment_request(
                        system=view.system, tools=view.tools, messages=view.messages
                    )
                    observed = self._evaluate_guard(state, view, kwargs, segments)
                if observed is not None:
                    recorded_breaks.append(observed)
            except Exception:
                logger.debug("Observe guard evaluation failed", exc_info=True)
        elif self.mode in ("safe", "optimize"):
            notes: list[str] = []
            try:
                notes = context.pop_volatile() if context is not None else []
                with self._lock:
                    send_kwargs, recorded_breaks, recorded_changes = self._process_safe_request(
                        kwargs, session_id, cache_key_session, notes
                    )
            except CtxCachePrefixBreak:
                raise
            except Exception as e:
                # INV-07: Fail-open: internal error sends original request unchanged and records ctxcache_error
                logger.exception(
                    "CtxCache internal error; failing open with original request: %s", e
                )
                if notes:
                    logger.error("Text passed to ctxcache.volatile() was not sent on this call")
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
        model_name = str(kwargs.get("model") or kwargs.get("modelId") or "unknown")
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
        if self.api == "converse_stream" and isinstance(response, dict) and "stream" in response:
            finish: dict[str, Any] = {
                "args": args,
                "kwargs": kwargs,
                "session_id": session_id,
                "call_idx": call_idx,
                "model_name": model_name,
                "ts_start": ts_start,
                "recorded_breaks": recorded_breaks,
                "recorded_changes": recorded_changes,
            }
            return {**response, "stream": self._wrap_sync_stream(response["stream"], **finish)}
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
        if isinstance(response, (str, bytes, dict, list)):
            return False
        if not stream_flag and self.api != "generate_content_stream":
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
            and self._session(session_id).expect_hit
            and prefix_was_stable
            and usage_reported
            and normalized_usage.read == 0
            and normalized_usage.total_input >= self._session(session_id).guard.min_prefix_tokens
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
            uncached_cost_usd=cost_info.uncached_baseline,
            ts_first_token=ts_first_token,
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
            completed = getattr(item, "response", None)  # OpenAI Responses events
            if completed is not None and getattr(completed, "usage", None) is not None:
                sources.append(completed.usage)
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

    def _wrap_sync_stream(self, response: Any, **finish: Any) -> RecordedStream:
        def on_finish(final: Any, first_at: float | None) -> None:
            self._finalize_quietly(final, ts_first_token=first_at, **finish)

        return RecordedStream(response, self._merge_stream_usage, on_finish)

    def _wrap_coroutine(self, response: Any, **finish: Any) -> Any:
        async def awaited() -> Any:
            inner = await response
            if hasattr(inner, "__aiter__") and not isinstance(inner, (str, bytes, dict, list)):
                return self._wrap_async_stream(inner, **finish)
            self._finalize_quietly(inner, ts_first_token=None, ts_end=time.time(), **finish)
            return inner

        return awaited()

    def _wrap_async_stream(self, response: Any, **finish: Any) -> RecordedAsyncStream:
        def on_finish(final: Any, first_at: float | None) -> None:
            self._finalize_quietly(final, ts_first_token=first_at, **finish)

        return RecordedAsyncStream(response, self._merge_stream_usage, on_finish)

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
        if isinstance(response, dict) and self.provider == "bedrock":  # boto3 returns dicts
            if response.get("usage"):
                return parse_bedrock_converse_usage(response["usage"])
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

        if name in ("messages", "chat", "models", "responses", "completions", "aio"):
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

        if name in ("converse", "converse_stream") and self._provider == "bedrock":
            if name not in self._wrapped_methods:
                self._wrapped_methods[name] = WrappedMethod(
                    attr,
                    provider="bedrock",
                    api=name,
                    mode=self.mode,
                    record=self.record,
                    strict=self.strict,
                    recorder=self.recorder,
                    ledger=self.ledger,
                )
            return self._wrapped_methods[name]

        if name in ("create", "generate_content", "generate_content_stream") and callable(attr):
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
                    api = name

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
