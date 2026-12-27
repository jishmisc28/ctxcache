"""prefixwise. usage: prefixwise_tool.py default|strict

Detection: ``prefixwise check --bodies``. ``strict`` adds --strict, which also fails on
edits to the history or system prompt. Rewriting: ``prefixwise serve --optimize`` in front
of a local endpoint. The proxy stays up between cases.
"""

import atexit
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from importlib.metadata import version

from _adapter import KEY, Unsupported, Wire, run_json, serve

BIN = os.path.join(os.path.dirname(sys.executable), "prefixwise")
STRICT = ["--strict"] if sys.argv[1] == "strict" else []
CAUSES = {
    "volatile_system": "changing_text", "system_edit": "changing_text",
    "tool_result_mutation": "history_edit", "history_edit": "history_edit",
}  # fmt: skip


def causes_of(finding):
    """prefixwise uses one name where the suite uses two. It gets credit for either."""
    cause = finding["cause"]
    if cause == "tool_reserialize":
        return ["tool_order", "tool_serialization"]
    if cause == "breakpoint_misplaced":
        return ["missing_marker", "misplaced_marker"]
    return [CAUSES.get(cause, cause)]


def answer(code, data, error):
    if data is None:
        return {"error": error}
    raw = sorted({f["cause"] for f in data["findings"]})
    evidence = sorted({f["evidence"] or "" for f in data["findings"]})[:3]
    verdict = (
        "unknown"
        if data["summary"]["nothing_checked"]
        else {0: "pass", 2: "fail"}.get(code, "unknown")
    )
    return {"verdict": verdict, "causes": sorted({c for f in data["findings"] for c in causes_of(f)}),
            "raw": {"causes": raw, "evidence": evidence, "warnings": len(data["warnings"])}}  # fmt: skip


def detect(message):
    if message["provider"] not in ("anthropic", "openai"):
        raise Unsupported("--bodies reads Anthropic and OpenAI request bodies only")
    with tempfile.NamedTemporaryFile("w", suffix=".jsonl") as file:
        before = 0
        for call in message["calls"]:
            row = {"request": call["request"], "gap_seconds": call["at"] - before}
            file.write(json.dumps(row) + "\n")
            before = call["at"]
        file.flush()
        return answer(*run_json([BIN, "check", *STRICT, "--json", "--bodies", file.name]))


def agent(message):
    env = {**os.environ, **message.get("env", {})}
    return answer(*run_json([BIN, "check", *STRICT, "--json", "--", *message["command"]], env=env))


class Proxy:
    def __init__(self):
        self.wire = Wire()
        self.folder = tempfile.mkdtemp()
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        self.url = f"http://127.0.0.1:{port}"
        self.process = subprocess.Popen(
            [BIN, "serve", "--optimize", "--port", str(port), "--upstream", self.wire.url,
             "--ledger", os.path.join(self.folder, "l.db")],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )  # fmt: skip
        atexit.register(self.close)
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", port), 0.2).close()
                return
            except OSError:
                time.sleep(0.1)
        raise RuntimeError("the proxy did not start")

    def close(self):
        self.process.terminate()
        shutil.rmtree(self.folder, ignore_errors=True)


proxy = None


def transform(message):
    global proxy
    path = {"anthropic": "/v1/messages", "openai": "/v1/chat/completions"}.get(message["provider"])
    if path is None:
        raise Unsupported("its fixes cover Anthropic and OpenAI requests")
    proxy = proxy or Proxy()
    proxy.wire.take()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    started = time.perf_counter()
    for call in message["calls"]:
        opener.open(
            urllib.request.Request(
                proxy.url + path, json.dumps(call["request"]).encode(),
                {"Content-Type": "application/json", "x-api-key": KEY,
                 "Authorization": f"Bearer {KEY}", "anthropic-version": "2023-06-01"},
            ), timeout=30,
        ).read()  # fmt: skip
    return {
        "requests": proxy.wire.take(),
        "elapsed_ms": round((time.perf_counter() - started) * 1000, 3),
    }


serve({"name": f"prefixwise {sys.argv[1]}", "version": version("prefixwise"),
       "limits": ["times include a local proxy hop"]},
      detect=detect, transform=transform, agent=agent)  # fmt: skip
