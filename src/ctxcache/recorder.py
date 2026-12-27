"""A local stand-in for the model APIs that records what an application sends.

``ctxcache test -- <command>`` starts this server on 127.0.0.1 and points the
Anthropic, OpenAI, Gemini, and Bedrock SDKs at it with their own environment
variables, so the application needs no change. Nothing leaves the machine.
Requests are held in memory and written nowhere unless the user asks.

This is a test double, not a proxy: it never forwards a request.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import unquote

from ctxcache.lab.provider_model import CacheResult, ProviderCacheModel, render, tokens_of

REPLY = "SIMULATED reply from ctxcache test."
NO_KEY = "ctxcache-test-no-key"
MAX_BODY = 64 * 1024 * 1024


@dataclass
class RecordedCall:
    """One model request, in the provider's own argument names."""

    provider: str
    model: str
    request: dict[str, Any]
    at: float
    ready: float | None = None  # when the reply started, if known


@dataclass
class Recording:
    calls: list[RecordedCall] = field(default_factory=list)
    unsupported: list[str] = field(default_factory=list)


def from_wire(path: str, body: dict[str, Any]) -> tuple[str, str, dict[str, Any], bool] | None:
    """(provider, model, request, streaming) for an API path, or None when it is not one."""
    path = path.split("?")[0].rstrip("/")
    if path.endswith("/messages"):
        return "anthropic", str(body.get("model")), body, bool(body.get("stream"))
    if path.endswith(("/chat/completions", "/responses")):
        return "openai", str(body.get("model")), body, bool(body.get("stream"))
    gemini = re.search(r"/models/([^/:]+):(generateContent|streamGenerateContent)$", path)
    if gemini:
        model = unquote(gemini[1])
        return "gemini", model, gemini_request(model, body), gemini[2].startswith("stream")
    converse = re.search(r"/model/([^/]+)/converse$", path)
    if converse:
        model = unquote(converse[1])
        return "bedrock", model, {**body, "modelId": model}, False
    return None


def gemini_request(model: str, body: dict[str, Any]) -> dict[str, Any]:
    """A Gemini REST body in the argument names the Python SDK uses."""
    config = dict(body.get("generationConfig") or {})
    system = body.get("systemInstruction") or body.get("system_instruction")
    if isinstance(system, dict):
        system = system.get("parts")
    if system:
        config["system_instruction"] = system
    if body.get("tools"):
        config["tools"] = [
            {"function_declarations": t["functionDeclarations"]}
            if isinstance(t, dict) and "functionDeclarations" in t
            else t
            for t in body["tools"]
        ]
    known = ("contents", "generationConfig", "systemInstruction", "system_instruction", "tools")
    config.update({k: v for k, v in body.items() if k not in known})
    return {"model": model, "contents": body.get("contents") or [], "config": config}


def example_for(schema: Any, depth: int = 0) -> Any:
    """The smallest value that fits a JSON Schema, so an application can parse the reply."""
    if not isinstance(schema, dict) or depth > 8:
        return "x"
    if "const" in schema:
        return schema["const"]
    if schema.get("enum"):
        return schema["enum"][0]
    for key in ("anyOf", "oneOf", "allOf"):
        if schema.get(key):
            return example_for(schema[key][0], depth + 1)
    kind = schema.get("type")
    kind = kind[0] if isinstance(kind, list) and kind else kind
    if kind == "object" or "properties" in schema:
        fields = schema.get("properties") or {}
        wanted = schema.get("required") or list(fields)
        return {k: example_for(fields.get(k), depth + 1) for k in wanted}
    if kind == "array":
        return [example_for(schema.get("items"), depth + 1)] if schema.get("minItems") else []
    return {"integer": 1, "number": 1, "boolean": False, "null": None}.get(str(kind), "x")


def _wanted_schema(request: dict[str, Any]) -> Any:
    """The JSON schema the application asked the reply to follow, if any."""
    choices = (
        (request.get("response_format") or {}).get("json_schema"),
        (request.get("text") or {}).get("format"),
        (request.get("output_config") or {}).get("format"),
        request.get("output_format"),
    )
    for choice in choices:
        if isinstance(choice, dict) and isinstance(choice.get("schema"), dict):
            return choice["schema"]
    config = request.get("config") or {}
    return config.get("responseSchema") or config.get("responseJsonSchema")


def _tool_call(request: dict[str, Any], provider: str) -> tuple[str, Any] | None:
    """(name, example arguments) of the first tool, when the newest input is a question."""
    items = request.get("messages") or request.get("input") or []
    if provider not in ("anthropic", "openai") or not request.get("tools"):
        return None
    if isinstance(items, list) and items:
        last = items[-1]
        content = last.get("content")
        if last.get("role") != "user" or (
            isinstance(content, list) and any(b.get("type") == "tool_result" for b in content)
        ):
            return None
    tool = next((t for t in request["tools"] if isinstance(t, dict)), None)
    if tool is None:
        return None
    function = tool.get("function")
    inner: dict[str, Any] = function if isinstance(function, dict) else tool
    if not inner.get("name"):
        return None
    schema = inner.get("input_schema") or inner.get("parameters") or {}
    return str(inner["name"]), example_for({"type": "object", **schema})


@dataclass
class Step:
    """One scripted model reply: call a tool, or say something."""

    tool: str | None = None
    # None: placeholder values that fit the tool's schema. A list: one call per item, all in
    # the same reply, as a model does when it starts several sub-agents at once.
    args: dict[str, Any] | list[dict[str, Any]] | None = None
    text: str = REPLY
    when: str | None = None  # only for a request that contains this regular expression
    pause: float = 0.0  # seconds that pass before this reply, on the cache clock only
    repeat: int = 1


def read_script(path: str) -> list[Step]:
    """Steps from a JSON file: ``[{"tool": "search", "args": {...}}, {"text": "Done."}]``."""
    with open(path, encoding="utf-8") as handle:
        rows = json.load(handle)
    known = set(Step.__dataclass_fields__)
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        raise ValueError(f"{path}: expected a JSON list of steps")
    for number, row in enumerate(rows, start=1):
        if set(row) - known:
            raise ValueError(f"{path}, step {number}: unknown field {sorted(set(row) - known)[0]}")
    return [Step(**r) for r in rows]


class RecordingServer:
    """Runs in a background thread. Use as a context manager."""

    def __init__(self, *, call_tools: bool = False, first_reply_delay: float = 1.1,
                 reply_time: float = 0.15, script: list[Step] | None = None):  # fmt: skip
        self.recording = Recording()
        self.call_tools = call_tools
        self._steps = [replace(step) for step in script or []]
        self.steps_total = sum(step.repeat for step in self._steps)
        self._taken: set[int] = set()  # steps used at least once, by identity
        self._offered: set[str] = set()  # names of all tools seen
        self._skipped = 0.0  # scripted pauses so far
        self._stored: dict[str, list[Any]] = {}  # Responses API conversations, by reply ID
        # The first reply waits so that a clock with one-second steps has moved on by
        # the second call. A fast mock would otherwise hide it.
        self.first_reply_delay = first_reply_delay
        # How long a scripted reply takes, so that calls made side by side overlap.
        self.reply_time = reply_time
        self._lock = threading.Lock()
        self._caches: dict[tuple[str, str], ProviderCacheModel | None] = {}
        recorder = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args: Any) -> None:
                pass

            def do_GET(self) -> None:
                if self.path.rstrip("/").endswith("/models"):
                    self._json(200, {"object": "list", "data": [], "has_more": False})
                else:
                    recorder.recording.unsupported.append(f"GET {self.path.split('?')[0]}")
                    self._json(404, _error("ctxcache test does not serve this path"))

            def do_POST(self) -> None:
                size = int(self.headers.get("Content-Length") or 0)
                if size > MAX_BODY:
                    self._json(413, _error("request too large"))
                    return
                try:
                    body = json.loads(self._read_body(size) or b"{}")
                except (ValueError, UnicodeDecodeError):
                    self._json(400, _error("request body is not JSON"))
                    return
                if self.path.split("?")[0].endswith("/count_tokens"):
                    total = sum(tokens_of(b.text) for b in render("anthropic", body))
                    self._json(200, {"input_tokens": total})
                    return
                found = from_wire(self.path, body)
                if found is None:
                    recorder.recording.unsupported.append(f"POST {self.path.split('?')[0]}")
                    self._json(404, _error("ctxcache test does not serve this path"))
                    return
                provider, model, request, streaming = found
                recorder.answer(self, provider, model, request, streaming)

            def _read_body(self, size: int) -> bytes:
                if "chunked" not in (self.headers.get("Transfer-Encoding") or "").lower():
                    return self.rfile.read(size)
                parts: list[bytes] = []
                while True:
                    length = int(self.rfile.readline().split(b";")[0].strip() or b"0", 16)
                    if length == 0:
                        self.rfile.readline()
                        return b"".join(parts)
                    parts.append(self.rfile.read(length))
                    self.rfile.readline()

            def _json(self, status: int, value: Any) -> None:
                data = json.dumps(value).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def events(self, items: Iterator[tuple[str | None, Any]]) -> None:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Connection", "close")
                self.end_headers()
                for name, value in items:
                    head = f"event: {name}\n" if name else ""
                    text = value if isinstance(value, str) else json.dumps(value)
                    self.wfile.write(f"{head}data: {text}\n\n".encode())
                self.close_connection = True

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self._server.server_address[1]}"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    def __enter__(self) -> RecordingServer:
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self._server.shutdown()
        self._server.server_close()

    def environment(self) -> dict[str, str]:
        """The caller's environment, pointed here and with every real key replaced.

        Replacing the keys means an application with a hard-coded API address fails
        with an authentication error. It cannot spend money by accident.
        """
        env = dict(os.environ)
        env.update(
            {
                "ANTHROPIC_BASE_URL": self.url,
                "OPENAI_BASE_URL": f"{self.url}/v1",
                "OPENAI_API_BASE": f"{self.url}/v1",
                "GOOGLE_GEMINI_BASE_URL": self.url,
                "AWS_ENDPOINT_URL_BEDROCK_RUNTIME": self.url,
                "ANTHROPIC_API_KEY": NO_KEY,
                "OPENAI_API_KEY": NO_KEY,
                "GEMINI_API_KEY": NO_KEY,
                "GOOGLE_API_KEY": NO_KEY,
                "AWS_ACCESS_KEY_ID": NO_KEY,
                "AWS_SECRET_ACCESS_KEY": NO_KEY,
            }
        )
        env.setdefault("AWS_DEFAULT_REGION", "us-east-1")
        for name in ("ANTHROPIC_AUTH_TOKEN", "AWS_SESSION_TOKEN", "AWS_PROFILE",
                     "AWS_BEARER_TOKEN_BEDROCK"):  # fmt: skip
            env.pop(name, None)
        for name in ("NO_PROXY", "no_proxy"):
            env[name] = ",".join(filter(None, [env.get(name), "127.0.0.1", "localhost"]))
        return env

    @property
    def steps_left(self) -> int:
        return sum(step.repeat for step in self._steps)

    @property
    def steps_unused(self) -> list[str]:
        """Steps that no request took, each with the reason."""
        out = []
        for number, step in enumerate(self._steps, start=1):
            if id(step) not in self._taken:
                why = "no request matched it, or the agent stopped earlier"
                if step.tool and step.tool not in self._offered:
                    why = f"the agent offers no tool named {step.tool}"
                out.append(f"step {number}: {why}")
        return out

    def _next_step(self, request: dict[str, Any]) -> Step | None:
        """The first unused step that this request can take. Call with the lock held."""
        names = _tools(request)
        self._offered.update(names)
        text = json.dumps(request, ensure_ascii=False, default=str)
        for step in self._steps:
            if step.repeat < 1 or (step.tool and step.tool not in names):
                continue
            if step.when and not re.search(step.when, text):
                continue
            step.repeat -= 1
            self._taken.add(id(step))
            return step
        return None

    def answer(
        self, handler: Any, provider: str, model: str, request: dict[str, Any], streaming: bool
    ) -> None:
        with self._lock:
            first = not self.recording.calls
            step = self._next_step(request)
            self._skipped += step.pause if step else 0.0
            now = time.time() + self._skipped
            number = len(self.recording.calls) + 1
            earlier = self._stored.get(str(request.get("previous_response_id")))
            if earlier is not None:  # The provider holds the earlier turns, so put them back.
                request = {**request, "input": [*earlier, *_as_items(request.get("input"))]}
            held = self.first_reply_delay if first else self.reply_time if step else 0.0
            self.recording.calls.append(RecordedCall(provider, model, request, now, now + held))
            key = (provider, model)
            if key not in self._caches:
                try:
                    self._caches[key] = ProviderCacheModel(provider, model)
                except KeyError:
                    self._caches[key] = None
            cache = self._caches[key]
            try:
                total = sum(tokens_of(b.text) for b in render(provider, request, model))
                result = (
                    cache.call(request, now, now + held) if cache else CacheResult(0, 0, 0, total)
                )
            except ValueError as error:  # The provider would reject these markers.
                handler._json(400, _error(str(error)))
                return
        if held:
            time.sleep(held)
        schema = _wanted_schema(request)
        text = REPLY if schema is None else json.dumps(example_for(schema))
        one = _tool_call(request, provider) if self.call_tools else None
        calls = [one] if one else []
        if step is not None:
            text = step.text if step.text != REPLY else text
            calls = []
            if step.tool:
                args = step.args
                if args is None:
                    args = example_for({"type": "object", **_tools(request)[step.tool]["schema"]})
                calls = [(step.tool, a) for a in (args if isinstance(args, list) else [args])]
        if provider == "anthropic":
            self._anthropic(handler, model, number, result, text, calls, streaming)
        elif provider == "openai" and "messages" in request:
            self._chat(handler, model, number, result, text, calls, request, streaming)
        elif provider == "openai":
            output = self._responses(
                handler, model, number, result, text, calls, _tools(request), streaming
            )
            with self._lock:
                self._stored[f"resp_test_{number}"] = [*_as_items(request.get("input")), *output]
        elif provider == "gemini":
            self._gemini(handler, result, text, calls, streaming)
        else:
            usage = {
                "inputTokens": result.uncached,
                "outputTokens": 8,
                "totalTokens": result.total + 8,
                "cacheReadInputTokens": result.read,
                "cacheWriteInputTokens": result.write_5m + result.write_1h,
            }
            content: list[dict[str, Any]] = [
                {"toolUse": {"toolUseId": f"tooluse_{number}{tail}", "name": n, "input": a}}
                for tail, n, a in _numbered(calls)
            ]
            message = {"role": "assistant", "content": content or [{"text": text}]}
            handler._json(
                200,
                {
                    "output": {"message": message},
                    "stopReason": "tool_use" if calls else "end_turn",
                    "usage": usage,
                    "metrics": {"latencyMs": 1},
                },
            )

    @staticmethod
    def _anthropic(
        handler: Any, model: str, number: int, result: CacheResult, text: str, calls: Any,
        streaming: bool,
    ) -> None:  # fmt: skip
        usage = {
            "input_tokens": result.uncached,
            "output_tokens": 8,
            "cache_read_input_tokens": result.read,
            "cache_creation_input_tokens": result.write_5m + result.write_1h,
            "cache_creation": {
                "ephemeral_5m_input_tokens": result.write_5m,
                "ephemeral_1h_input_tokens": result.write_1h,
            },
        }
        blocks: list[dict[str, Any]] = [
            {"type": "tool_use", "id": f"toolu_test_{number}{tail}", "name": n, "input": a}
            for tail, n, a in _numbered(calls)
        ] or [{"type": "text", "text": text}]
        stop = "tool_use" if calls else "end_turn"
        message = {
            "id": f"msg_test_{number}",
            "type": "message",
            "role": "assistant",
            "model": model,
        }
        if not streaming:
            done = {"content": blocks, "stop_reason": stop, "stop_sequence": None, "usage": usage}
            handler._json(200, {**message, **done})
            return
        body: list[dict[str, Any]] = []
        for index, block in enumerate(blocks):
            empty = {**block, "input": {}} if calls else {**block, "text": ""}
            deltas = [{"type": "text_delta", "text": t} for t in _pieces(text)]
            if calls:
                deltas = [{"type": "input_json_delta", "partial_json": json.dumps(block["input"])}]
            body += [
                {"type": "content_block_start", "index": index, "content_block": empty},
                *({"type": "content_block_delta", "index": index, "delta": d} for d in deltas),
                {"type": "content_block_stop", "index": index},
            ]
        start: dict[str, Any] = {
            **message,
            "content": [],
            "stop_reason": None,
            "stop_sequence": None,
        }
        ending = {"stop_reason": stop, "stop_sequence": None}
        events: list[dict[str, Any]] = [
            {"type": "message_start", "message": {**start, "usage": usage}},
            *body,
            {"type": "message_delta", "delta": ending, "usage": {"output_tokens": 8}},
            {"type": "message_stop"},
        ]
        handler.events((e["type"], e) for e in events)

    @staticmethod
    def _chat(
        handler: Any,
        model: str,
        number: int,
        result: CacheResult,
        text: str,
        calls: Any,
        request: dict[str, Any],
        streaming: bool,
    ) -> None:
        usage = {
            "prompt_tokens": result.total,
            "completion_tokens": 8,
            "total_tokens": result.total + 8,
            "prompt_tokens_details": {
                "cached_tokens": result.read,
                "cache_write_tokens": result.write_5m + result.write_1h,
            },
        }
        message: dict[str, Any] = {"role": "assistant", "content": text}
        if calls:
            message = {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {"id": f"call_test_{number}{tail}", "type": "function",
                     "function": {"name": n, "arguments": json.dumps(a)}}
                    for tail, n, a in _numbered(calls)
                ],
            }  # fmt: skip
        reason = "tool_calls" if calls else "stop"
        base = {"id": f"chatcmpl-test-{number}", "created": 0, "model": model}
        if not streaming:
            choice = {"index": 0, "message": message, "finish_reason": reason}
            done = {"object": "chat.completion", "choices": [choice], "usage": usage}
            handler._json(200, {**base, **done})
            return
        for index, made in enumerate(message.get("tool_calls") or []):
            made["index"] = index
        base["object"] = "chat.completion.chunk"
        said = [message] if calls else [{**message, "content": t} for t in _pieces(text)]
        choices = [
            *([{"index": 0, "delta": m, "finish_reason": None}] for m in said),
            [{"index": 0, "delta": {}, "finish_reason": reason}],
        ]
        chunks: list[Any] = [{**base, "choices": c} for c in choices]
        if (request.get("stream_options") or {}).get("include_usage"):
            chunks.append({**base, "choices": [], "usage": usage})
        handler.events((None, c) for c in [*chunks, "[DONE]"])

    @staticmethod
    def _responses(
        handler: Any, model: str, number: int, result: CacheResult, text: str, calls: Any,
        tools: dict[str, dict[str, Any]], streaming: bool,
    ) -> list[dict[str, Any]]:  # fmt: skip
        items: list[dict[str, Any]] = []
        for tail, name, args in _numbered(calls):
            item: dict[str, Any] = {
                "type": "function_call",
                "id": f"fc_test_{number}{tail}",
                "call_id": f"call_test_{number}{tail}",
                "name": name,
                "arguments": json.dumps(args),
                "status": "completed",
            }
            offered = tools.get(name) or {}
            if offered.get("custom"):  # A free-text tool. The step gives {"input": "..."}.
                item["type"] = "custom_tool_call"
                del item["arguments"]
                item["input"] = str((args or {}).get("input", ""))
            if offered.get("namespace"):
                item["namespace"] = offered["namespace"]
            items.append(item)
        items = items or [
            {
                "type": "message",
                "id": f"msg_test_{number}",
                "role": "assistant",
                "status": "completed",
                "content": [{"type": "output_text", "text": text, "annotations": []}],
            }
        ]
        response = {
            "id": f"resp_test_{number}",
            "object": "response",
            "created_at": 0,
            "status": "completed",
            "model": model,
            "output": items,
            "parallel_tool_calls": True,
            "tool_choice": "auto",
            "tools": [],
            "error": None,
            "incomplete_details": None,
            "instructions": None,
            "metadata": {},
            "usage": {
                "input_tokens": result.total,
                "output_tokens": 8,
                "total_tokens": result.total + 8,
                "input_tokens_details": {"cached_tokens": result.read},
                "output_tokens_details": {"reasoning_tokens": 0},
            },
        }
        if not streaming:
            handler._json(200, response)
            return items
        started = {**response, "status": "in_progress", "output": [], "usage": None}
        events: list[dict[str, Any]] = [{"type": "response.created", "response": started}]
        for index, item in enumerate(items):
            place = {"output_index": index, "item_id": item["id"]}
            opened = {**item, "content": []}
            if calls:
                opened = {**item, ("input" if "input" in item else "arguments"): ""}
            events.append(
                {"type": "response.output_item.added", "output_index": index, "item": opened}
            )
            if not calls:
                part = {"type": "output_text", "text": "", "annotations": []}
                at = {**place, "content_index": 0}
                events += [
                    {"type": "response.content_part.added", **at, "part": part},
                    {"type": "response.output_text.delta", **at, "delta": text, "logprobs": []},
                    {"type": "response.output_text.done", **at, "text": text, "logprobs": []},
                    {"type": "response.content_part.done", **at, "part": item["content"][0]},
                ]
            elif "input" in item:
                events.append({"type": "response.custom_tool_call_input.done", **place,
                               "input": item["input"]})  # fmt: skip
            else:
                events.append({"type": "response.function_call_arguments.done", **place,
                               "name": item["name"], "arguments": item["arguments"]})  # fmt: skip
            events.append(
                {"type": "response.output_item.done", "output_index": index, "item": item}
            )
        events.append({"type": "response.completed", "response": response})
        handler.events((e["type"], {**e, "sequence_number": i}) for i, e in enumerate(events))
        return items

    @staticmethod
    def _gemini(handler: Any, result: CacheResult, text: str, calls: Any, streaming: bool) -> None:
        parts: list[Any] = [{"functionCall": {"name": n, "args": a}} for n, a in calls]
        content = {"role": "model", "parts": parts or [{"text": text}]}
        reply = {
            "candidates": [{"content": content, "finishReason": "STOP", "index": 0}],
            "usageMetadata": {
                "promptTokenCount": result.total,
                "cachedContentTokenCount": result.read,
                "candidatesTokenCount": 8,
                "totalTokenCount": result.total + 8,
            },
        }
        if streaming:
            handler.events(iter([(None, reply)]))
        else:
            handler._json(200, reply)


def _numbered(calls: list[tuple[str, Any]]) -> list[tuple[str, str, Any]]:
    """(ID suffix, tool, arguments). A single call has no suffix."""
    return [(f"_{i}" if len(calls) > 1 else "", n, a) for i, (n, a) in enumerate(calls)]


def _pieces(text: str) -> list[str]:
    """Text in the small parts a provider streams. Some applications parse as it arrives."""
    return re.findall(r"\s*\S+\s*?(?=\s|$)|\s+$", text) or [text]


def _as_items(value: Any) -> list[Any]:
    if isinstance(value, str):
        return [{"role": "user", "content": value}]
    return list(value or [])


def _tools(request: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """The tools a request offers, by name, for every provider's format."""
    config = request.get("config") or {}
    listed = request.get("tools") or (request.get("toolConfig") or {}).get("tools")
    queue = [(t, None) for t in listed or config.get("tools") or []]
    items = request.get("input")
    for item in items if isinstance(items, list) else []:
        if isinstance(item, dict) and item.get("type") == "additional_tools":
            queue += [(t, None) for t in item.get("tools") or []]
    out: dict[str, dict[str, Any]] = {}
    while queue:
        tool, space = queue.pop(0)
        if not isinstance(tool, dict):
            continue
        if tool.get("type") == "namespace":
            queue += [(t, tool.get("name")) for t in tool.get("tools") or []]
            continue
        inner = tool.get("function") or tool.get("toolSpec") or tool
        for item in tool.get("function_declarations") or [inner]:
            if isinstance(item, dict) and item.get("name"):
                schema = item.get("input_schema") or item.get("parameters")
                schema = schema or (item.get("inputSchema") or {}).get("json")
                schema = schema or item.get("parametersJsonSchema") or {}
                out[str(item["name"])] = {
                    "schema": schema,
                    "namespace": space,
                    "custom": tool.get("type") == "custom",
                }
    return out


def _error(message: str) -> dict[str, Any]:
    return {"type": "error", "error": {"type": "invalid_request_error", "message": message}}
