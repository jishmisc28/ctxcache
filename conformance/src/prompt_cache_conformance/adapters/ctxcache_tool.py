"""ctxcache, any version. usage: ctxcache_tool.py MODE

``observe``, ``safe``, and ``optimize`` go through ``ctxcache.wrap``. Detection uses
``ctxcache test`` when this version has it, and the older FakeProvider check when not.
"""

import json
import os
import shutil
import sys
import tempfile

HOME = tempfile.mkdtemp()
os.environ["CTXCACHE_HOME"] = HOME

import ctxcache  # noqa: E402
from _adapter import Unsupported, run_json, serve  # noqa: E402

MODE = sys.argv[1]
CLI = [sys.executable, "-m", "ctxcache.cli"]
HAS_TEST = run_json([*CLI, "test", "--help"])[0] == 0
CAUSES = {
    "volatile_in_prefix": "changing_text", "system_changed": "changing_text",
    "tools_reordered": "tool_order", "tool_keys_reordered": "tool_serialization",
    "tools_changed": "tool_set", "history_rewritten": "history_edit",
    "no_breakpoints": "missing_marker", "marker_misplaced": "misplaced_marker",
    "marker_rejected": "invalid_marker", "write_never_read": "changing_text",
    "lookback_miss": "misplaced_marker",
}  # fmt: skip
VERDICTS = {0: "pass", 1: "fail"}


class Raw:
    def __init__(self):
        self.sent = []

    def create(self, **request):
        self.sent.append(request)
        return {"usage": {}}


def transform_client(provider, raw):
    from ctxcache.wrapper import WrappedClientProxy

    return WrappedClientProxy(raw, mode=MODE, provider=provider)


def transform(message):
    raw = Raw()
    wrapped = transform_client(message["provider"], raw)
    for call in message["calls"]:
        wrapped.create(**call["request"])
    return {"requests": raw.sent}


def detect(message):
    if not HAS_TEST:
        return detect_old(message)
    with tempfile.NamedTemporaryFile("w", suffix=".jsonl") as file:
        for call in message["calls"]:
            row = {"provider": message["provider"], "at": call["at"], "request": call["request"]}
            file.write(json.dumps(row) + "\n")
        file.flush()
        code, data, error = run_json([*CLI, "test", "--json", file.name])
    if data is None:
        return {"error": error}
    return answer(code, data)


def answer(code, data):
    causes = [f["cause"] for m in data.get("models", []) for f in m["findings"]]
    verdicts = [m["verdict"] for m in data.get("models", [])]
    verdict = VERDICTS.get(code, "unknown")
    return {"verdict": verdict, "causes": sorted({CAUSES[c] for c in causes if c in CAUSES}), "raw": verdicts}


def detect_old(message):
    from ctxcache.testing import FakeProvider

    if message["provider"] == "bedrock":
        raise Unsupported("this version's FakeProvider has no Bedrock client")
    from pathlib import Path

    from ctxcache.guard import is_user_caused
    from ctxcache.trace import TraceRecorder
    from ctxcache.wrapper import WrappedClientProxy

    provider = message["provider"]
    causes = set()
    with tempfile.TemporaryDirectory() as folder:
        fake = FakeProvider(provider=provider)
        wrapped = WrappedClientProxy(fake, mode="observe", provider=provider,
                                     recorder=TraceRecorder(Path(folder)))  # fmt: skip
        for call in message["calls"]:
            target = {"anthropic": lambda: wrapped.messages.create,
                      "openai": lambda: wrapped.chat.completions.create,
                      "gemini": lambda: wrapped.models.generate_content}[provider]()  # fmt: skip
            target(**call["request"])
        for path in Path(folder).rglob("*.jsonl"):
            for line in path.read_text().splitlines():
                for item in json.loads(line).get("breaks", []):
                    caused = item.get("user_caused")
                    if caused or (caused is None and is_user_caused(str(item.get("cause")))):
                        causes.add(str(item.get("cause")))
    return {"verdict": "fail" if causes else "pass",
            "causes": sorted({CAUSES.get(c, c) for c in causes}), "raw": sorted(causes)}  # fmt: skip


def account(message):
    import importlib

    from ctxcache.cost import compute_call_cost

    provider = message["provider"]
    module = importlib.import_module(f"ctxcache.adapters.{provider}")
    name = "bedrock_converse" if provider == "bedrock" else provider
    u = getattr(module, f"parse_{name}_usage")(message["usage"])
    cost = compute_call_cost(provider, message["model"], u.read, u.write, u.uncached, u.output,
                             u.write_5m, u.write_1h)  # fmt: skip
    return {"cost_usd": str(cost.actual_cost)}


def agent(message):
    if not HAS_TEST:
        raise Unsupported("this version tests only applications built on its FakeProvider")
    env = {**os.environ, **message.get("env", {})}
    options = ["--call-tools"] if message.get("tools") else []
    code, data, error = run_json(
        [*CLI, "test", "--json", *options, "--", *message["command"]], env=env
    )
    return {"error": error} if data is None else answer(code, data)


version = ctxcache.__version__
serve({"name": f"ctxcache {MODE}", "version": version}, transform=transform, detect=detect,
      account=account, agent=agent)  # fmt: skip
shutil.rmtree(HOME, ignore_errors=True)
