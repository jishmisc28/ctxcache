"""Run adapters over the corpus and write one receipt line per result."""

from __future__ import annotations

import hashlib
import json
import platform
import selectors
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from prompt_cache_conformance import __version__, corpus
from prompt_cache_conformance.judge.cost import compute_call_cost, load_providers_toml
from prompt_cache_conformance.judge.integrity import SequenceChecker, worst
from prompt_cache_conformance.judge.provider_model import ProviderCacheModel

HERE = Path(__file__).parent
TIMEOUT = 150
# An SDK will not start without a key. Every tool gets the same ones.
DUMMY_KEYS = {k: "conformance-no-key" for k in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY")}


class Adapter:
    """A running adapter process."""

    def __init__(self, command: list[str]):
        script = HERE / "adapters" / command[1]
        self.command = [command[0], str(script) if script.exists() else command[1], *command[2:]]
        self._start()
        self.about = self.ask({"op": "describe"})
        if "name" not in self.about:
            raise RuntimeError(f"{command}: the adapter did not start: {self.about}")

    def _start(self) -> None:
        self.log = tempfile.TemporaryFile("w+")
        self.process = subprocess.Popen(
            self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.log, text=True
        )

    def ask(self, message: dict[str, Any]) -> dict[str, Any]:
        if self.process.poll() is not None:
            self._start()
        assert self.process.stdin and self.process.stdout
        try:
            self.process.stdin.write(json.dumps(message) + "\n")
            self.process.stdin.flush()
        except BrokenPipeError:
            return {"error": "the adapter stopped: " + self._last_words()}
        with selectors.DefaultSelector() as ready:
            ready.register(self.process.stdout, selectors.EVENT_READ)
            if not ready.select(TIMEOUT):
                self.process.kill()
                self.process.wait()
                return {"error": f"no answer in {TIMEOUT} s"}
        line = self.process.stdout.readline()
        if not line:
            # Its output has ended but the process may still be closing. Wait, or the next
            # case would be sent to a dying adapter and get the blame.
            try:
                self.process.wait(10)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
            return {"error": "the adapter stopped: " + self._last_words()}
        answer: dict[str, Any] = json.loads(line)
        return answer

    def _last_words(self) -> str:
        self.log.seek(0)
        return self.log.read()[-300:]

    def peak_memory_mb(self) -> float | None:
        try:
            text = Path(f"/proc/{self.process.pid}/status").read_text()
        except OSError:
            return None
        kb = next((line.split()[1] for line in text.splitlines() if line.startswith("VmHWM")), None)
        return round(int(kb) / 1024, 1) if kb else None

    def close(self) -> None:
        if self.process.stdin:
            self.process.stdin.close()
        try:
            self.process.wait(10)
        except subprocess.TimeoutExpired:
            self.process.kill()


# --- judging ------------------------------------------------------------------------


def price(provider: str, calls: list[dict[str, Any]]) -> dict[str, Any]:
    """Token split and input cost under the published rules. No caching is 100."""
    caches: dict[str, ProviderCacheModel] = {}
    paid = plain = Decimal(0)
    hits = rejected = 0
    for call in calls:
        request = call["request"]
        model = str(request.get("model") or request.get("modelId"))
        cache = caches.setdefault(model, ProviderCacheModel(provider, model))
        try:
            r = cache.call(request, call["at"])
        except ValueError:
            rejected += 1
            continue
        hits += r.read > 0
        write = r.write_5m + r.write_1h
        cost = compute_call_cost(
            provider, model, r.read, write, r.uncached, 0, r.write_5m, r.write_1h
        )
        paid += cost.actual_cost
        plain += cost.uncached_baseline
    index = round(float(100 * paid / plain), 1) if plain and not rejected else None
    return {"cost_index": index, "hits": hits, "rejected": rejected}


def judge_transform(case: dict[str, Any], sent: list[dict[str, Any]]) -> dict[str, Any]:
    calls = case["calls"]
    if len(sent) != len(calls):
        return {"integrity": "unsafe", "changes": ["request_lost_or_repeated"], "sent": len(sent)}
    checker = SequenceChecker()
    verdicts = [checker.check(c["request"], s) for c, s in zip(calls, sent, strict=True)]
    after = [{"at": c["at"], "request": s} for c, s in zip(calls, sent, strict=True)]
    changes = sorted({(c.level, c.kind, c.where) for v in verdicts for c in v.changes})
    return {
        "integrity": worst(verdicts),
        "changes": [list(c) for c in changes],
        "simulated": {
            "before": price(case["provider"], calls),
            "after": price(case["provider"], after),
        },
        "requests_sha256": hashlib.sha256(json.dumps(sent, default=str).encode()).hexdigest()[:16],
    }


def judge_detect(case: dict[str, Any], answer: dict[str, Any]) -> dict[str, Any]:
    causes = [c for c in answer.get("causes", []) if c in corpus.CAUSES]
    right = bool(set(causes) & set(case["expected_causes"])) if case["expected_causes"] else None
    return {
        "verdict": answer["verdict"],
        "causes": causes,
        "cause_right": right,
        "raw": answer.get("raw"),
    }


def judge_account(item: dict[str, Any], answer: dict[str, Any]) -> dict[str, Any]:
    want, got = Decimal(item["expected_usd"]), Decimal(answer["cost_usd"])
    return {
        "expected_usd": str(want),
        "cost_usd": str(got),
        "right": abs(got - want) <= want / 1000,
    }


# --- running ------------------------------------------------------------------------


def _ask(
    adapter: Adapter, message: dict[str, Any], judge: Callable[..., Any], item: Any
) -> dict[str, Any]:
    answer = adapter.ask(message)
    out: dict[str, Any] = {"elapsed_ms": answer.get("elapsed_ms")}
    for key in ("unsupported", "error"):
        if key in answer:
            return {**out, "status": key, "reason": answer[key]}
    return {**out, "status": "ok", **judge(item, answer)}


def run_system(
    system: dict[str, Any], cases: list[dict[str, Any]], tracks: set[str]
) -> list[dict[str, Any]]:
    adapter = Adapter(system["command"])
    about = adapter.about
    base = {
        "type": "result",
        "system": system["name"],
        "tool": about["name"],
        "tool_version": str(about["version"]),
        "adapter_version": about["adapter_version"],
        "limits": about["limits"],
    }
    rows: list[dict[str, Any]] = []

    def add(track: str, item: dict[str, Any], result: dict[str, Any], evidence: str) -> None:
        rows.append({**base, "track": track, "case": item["id"], "case_version": item["version"],
                     "evidence": evidence, **result})  # fmt: skip

    ops = set(system.get("ops") or about["ops"]) & set(about["ops"])
    for case in cases:
        message = {"provider": case["provider"], "model": case["model"], "calls": case["calls"]}
        if "detect" in ops and "detect" in tracks:
            add(
                "detect",
                case,
                _ask(adapter, {"op": "detect", **message}, judge_detect, case),
                "LOCAL",
            )
        if "transform" in ops and "transform" in tracks:
            judge = lambda c, a: judge_transform(c, a["requests"])  # noqa: E731
            add(
                "transform",
                case,
                _ask(adapter, {"op": "transform", **message}, judge, case),
                "SIMULATED",
            )
    if "transform" in ops and "add" in tracks:
        judge = lambda c, a: judge_transform(c, a["requests"])  # noqa: E731
        for case in without_caching(cases):
            message = {"provider": case["provider"], "model": case["model"], "calls": case["calls"]}
            add(
                "add", case, _ask(adapter, {"op": "transform", **message}, judge, case), "SIMULATED"
            )
    if "account" in ops and "account" in tracks:
        for item in corpus.load_accounting():
            message = {"op": "account", **{k: item[k] for k in ("provider", "model", "usage")}}
            add("account", item, _ask(adapter, message, judge_account, item), "LOCAL")
    if "agent" in ops and "agent" in tracks:
        for item in json.loads((HERE / "corpus/agents-v1.json").read_text()):
            with tempfile.TemporaryDirectory() as folder:
                marker = Path(folder) / "marker"
                args = [str(marker) if a == "{marker}" else a for a in item["args"]]
                python = system.get("app_python", system["command"][0])
                command = [python, str(HERE / "apps/app.py"), *args]
                result = _ask(
                    adapter,
                    {"op": "agent", "command": command, "env": DUMMY_KEYS},
                    judge_detect,
                    item,
                )
                result["tool_ran"] = marker.exists()
                add("agent", item, result, "LOCAL")
    if rows:
        rows[-1]["peak_memory_mb"] = adapter.peak_memory_mb()
    adapter.close()
    return rows


def _strip(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _strip(v) for k, v in value.items() if k != "cache_control"}
    return [_strip(v) for v in value] if isinstance(value, list) else value


def without_caching(cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The Anthropic cases as an application that never asked for caching would send them."""
    out, seen = [], set()
    for case in cases:
        if case["provider"] != "anthropic":
            continue
        calls = _strip(case["calls"])
        key = json.dumps(calls)
        if key not in seen:
            seen.add(key)
            out.append({**case, "calls": calls})
    return out


def reference_rows(cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """What a careful person would send, for the cases that carry it."""
    return [
        {"type": "result", "system": "hand fix (reference)", "tool": "hand fix", "tool_version": "-",
         "adapter_version": "-", "limits": ["written with the case"], "track": "transform",
         "case": c["id"], "case_version": c["version"], "evidence": "SIMULATED", "elapsed_ms": None,
         "status": "ok", **judge_transform(c, [f["request"] for f in c["fixed"]])}
        for c in cases if "fixed" in c
    ]  # fmt: skip


def run(
    systems: list[dict[str, Any]],
    cases: list[dict[str, Any]],
    tracks: set[str],
    parallel: int = 4,
    label: str = f"v{corpus.VERSION}",
) -> Iterator[dict[str, Any]]:
    """Yield a header, then results in a fixed order."""
    prices = load_providers_toml()["providers"]
    yield {
        "type": "run",
        "benchmark": "prompt-cache-conformance",
        "benchmark_version": __version__,
        "corpus": label,
        "corpus_sha256": corpus.digest(cases),
        "cases": len(cases),
        "started": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "python": platform.python_version(),
        "platform": f"{platform.system()} {platform.machine()}",
        "tracks": sorted(tracks),
        "prices": {
            k: {"source": v.get("source_url"), "read": str(v.get("source_date"))}
            for k, v in prices.items()
        },
        "live_calls": 0,
        "command": ["pcc", *sys.argv[1:]],
    }
    started = time.monotonic()
    if "transform" in tracks:
        yield from reference_rows(cases)
    with ThreadPoolExecutor(parallel) as pool:
        futures = [(s, pool.submit(run_system, s, cases, tracks)) for s in systems]
        for system, future in futures:
            try:
                yield from future.result()
            except Exception as error:
                yield {
                    "type": "excluded",
                    "system": system["name"],
                    "reason": f"{type(error).__name__}: {error}"[:400],
                }
    yield {"type": "end", "seconds": round(time.monotonic() - started, 1)}
