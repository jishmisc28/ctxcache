"""Shared by every adapter. Standard library only, so it runs in any tool's environment.

An adapter is a program. It reads one JSON object per line and answers with one JSON
object per line. The runner never tells it the expected answer.

  {"op": "describe"}                       -> {"name", "version", "adapter_version", "ops", "limits"}
  {"op": "detect", "provider", "model", "calls": [{"at", "request"}]}
                                           -> {"verdict": "pass|fail|unknown", "causes": [...], "raw": ...}
  {"op": "transform", ... same input}      -> {"requests": [...]}, one per call
  {"op": "account", "provider", "model", "usage"} -> {"cost_usd": "0.0012"}
  {"op": "agent", "command": [...], "env": {...}} -> same answer as detect

Any op may answer {"unsupported": "why"} instead. An exception becomes {"error": "..."}.
"""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

KEY = "conformance-no-key"


class Unsupported(Exception):
    """The tool, or this adapter, does not handle this input."""


def serve(describe: dict[str, Any], **ops: Callable[[dict[str, Any]], dict[str, Any]]) -> None:
    out = sys.stdout
    sys.stdout = sys.stderr  # a tool that prints must not corrupt the protocol
    for line in sys.stdin:
        message = json.loads(line)
        op = message.get("op")
        started = time.perf_counter()
        if op == "describe":
            answer: dict[str, Any] = {
                "adapter_version": "1",
                "limits": [],
                **describe,
                "ops": sorted(ops),
            }
        elif op not in ops:
            answer = {"unsupported": f"{op} is not something this tool does"}
        else:
            try:
                answer = ops[op](message)
            except Unsupported as reason:
                answer = {"unsupported": str(reason)}
            except Exception as error:
                answer = {"error": f"{type(error).__name__}: {error}"[:300]}
        answer.setdefault("elapsed_ms", round((time.perf_counter() - started) * 1000, 3))
        out.write(json.dumps(answer, default=str) + "\n")
        out.flush()


def run_json(command: list[str], **options: Any) -> tuple[int, Any, str]:
    """Run a command line tool and parse what it printed."""
    done = subprocess.run(command, capture_output=True, text=True, timeout=120, **options)
    try:
        return done.returncode, json.loads(done.stdout), done.stderr
    except ValueError:
        return done.returncode, None, (done.stderr or done.stdout)[-300:]


class Wire:
    """A local endpoint that keeps every body it gets and answers with fixed text."""

    def __init__(self) -> None:
        self.bodies: list[dict[str, Any]] = []
        wire = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args: Any) -> None:
                pass

            def do_GET(self) -> None:
                self.answer({"data": []})

            def do_POST(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                wire.bodies.append(body)
                model = body.get("model")
                if self.path.split("?")[0].endswith("/messages"):
                    self.answer(
                        {"id": "msg_1", "type": "message", "role": "assistant", "model": model,
                         "content": [{"type": "text", "text": "ok"}], "stop_reason": "end_turn",
                         "stop_sequence": None,
                         "usage": {"input_tokens": 10, "output_tokens": 1,
                                   "cache_read_input_tokens": 0,
                                   "cache_creation_input_tokens": 0}}
                    )  # fmt: skip
                else:
                    message = {"role": "assistant", "content": "ok"}
                    self.answer(
                        {"id": "c1", "object": "chat.completion", "created": 0, "model": model,
                         "choices": [{"index": 0, "message": message, "finish_reason": "stop"}],
                         "usage": {"prompt_tokens": 10, "completion_tokens": 1,
                                   "total_tokens": 11}}
                    )  # fmt: skip

            def answer(self, value: Any) -> None:
                data = json.dumps(value).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        server.daemon_threads = True
        self.url = f"http://127.0.0.1:{server.server_address[1]}"
        threading.Thread(target=server.serve_forever, daemon=True).start()

    def take(self) -> list[dict[str, Any]]:
        bodies, self.bodies = self.bodies, []
        return bodies


def to_chat(request: dict[str, Any]) -> dict[str, Any]:
    """An Anthropic request in OpenAI chat format, for tools that only take that."""
    system = request.get("system") or []
    if isinstance(system, str):
        system = [{"type": "text", "text": system}]
    if any("cache_control" in b for b in system) or request.get("cache_control"):
        raise Unsupported("the request already has cache markers, and this tool adds them")
    messages: list[dict[str, Any]] = []
    if system:
        messages.append({"role": "system", "content": [dict(b) for b in system]})
    for message in request["messages"]:
        messages += _chat_messages(message)
    tools = [
        {"type": "function", "function": {
            "name": t["name"], "description": t.get("description", ""),
            "parameters": t["input_schema"]}}
        for t in request.get("tools") or []
    ]  # fmt: skip
    return {"messages": messages, **({"tools": tools} if tools else {})}


def _chat_messages(message: dict[str, Any]) -> list[dict[str, Any]]:
    role, content = message["role"], message["content"]
    if isinstance(content, str):
        return [dict(message)]
    out: list[dict[str, Any]] = []
    parts: list[dict[str, Any]] = []
    calls: list[dict[str, Any]] = []
    for block in content:
        kind = block["type"]
        if kind == "text":
            parts.append({"type": "text", "text": block["text"]})
        elif kind == "image" and block["source"]["type"] == "base64":
            source = block["source"]
            url = f"data:{source['media_type']};base64,{source['data']}"
            parts.append({"type": "image_url", "image_url": {"url": url}})
        elif kind == "tool_use":
            function = {"name": block["name"], "arguments": json.dumps(block["input"])}
            calls.append({"id": block["id"], "type": "function", "function": function})
        elif kind == "tool_result" and isinstance(block["content"], str):
            out.append({"role": "tool", "tool_call_id": block["tool_use_id"],
                        "content": block["content"]})  # fmt: skip
        else:
            raise Unsupported(f"this adapter does not convert a {kind} block")
    if calls:
        out.append({"role": role, "content": parts or None, "tool_calls": calls})
    elif parts:
        out.append({"role": role, "content": parts})
    return out


def without_markers(value: Any) -> Any:
    """The same request with every Anthropic cache marker taken out."""
    if isinstance(value, dict):
        return {k: without_markers(v) for k, v in value.items() if k != "cache_control"}
    if isinstance(value, list):
        return [without_markers(v) for v in value]
    return value
