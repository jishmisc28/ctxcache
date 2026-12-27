"""Run workloads through the real ``ctxcache.wrap`` path against the provider model."""

from __future__ import annotations

import random
import tempfile
from collections.abc import Iterable
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import ctxcache
from ctxcache import clock
from ctxcache.cost import compute_call_cost
from ctxcache.lab.correctness import check_history, check_request
from ctxcache.lab.provider_model import ProviderCacheModel
from ctxcache.lab.stats import bootstrap_ratio_ci
from ctxcache.lab.workloads import WORKLOADS, build_request
from ctxcache.ledger import Ledger
from ctxcache.trace import TraceRecorder
from ctxcache.wrapper import WrappedClientProxy

# (provider, model). Several price tiers of each provider.
MODELS: tuple[tuple[str, str], ...] = (
    ("anthropic", "claude-haiku-5-5"),
    ("anthropic", "claude-sonnet-5-6"),
    ("anthropic", "claude-opus-5-6"),
    ("openai", "gpt-5.5"),
    ("openai", "gpt-6-luna"),
    ("openai", "gpt-6.2-sol"),
    ("gemini", "gemini-3.5-flash"),
    ("bedrock", "amazon.nova-pro-v1:0"),
)

ARMS: dict[str, str] = {
    "plain": "The application as written, with no cache settings",
    "native": "The provider's documented caching, set up by hand, no CtxCache",
    "observe": "CtxCache observe around the plain application",
    "safe": "CtxCache safe around the plain application",
    "optimize": "CtxCache optimize around the plain application",
    "native+optimize": "CtxCache optimize around an application that already caches",
    "hand_fixed": "Documented caching, clock and tool order fixed by hand, no CtxCache",
}
_MODE: dict[str, ctxcache.Mode] = {
    "observe": "observe",
    "safe": "safe",
    "optimize": "optimize",
    "native+optimize": "optimize",
}
OUTPUT_TOKENS = 64


class SimulatedClient:
    """A client whose answers come from the provider model. No network."""

    def __init__(self, provider: str, model: str):
        self._cache = ProviderCacheModel(provider, model)
        self.now = 0.0
        self.sent: list[dict[str, Any]] = []
        self.results: list[Any] = []

    def create(self, **request: Any) -> SimpleNamespace:
        result = self._cache.call(request, self.now)
        self.sent.append(request)
        self.results.append(result)
        usage = self._cache.usage(result, OUTPUT_TOKENS)
        if self._cache.provider == "gemini":
            return SimpleNamespace(usage_metadata=usage)
        return SimpleNamespace(usage=usage)


def run_session(
    provider: str, model: str, workload: str, arm: str, repetition: int, home: Path
) -> list[dict[str, Any]]:
    """Run one session and return one row per call."""
    spec = WORKLOADS[workload]
    # The same seed for every arm: each comparison uses identical text.
    turns = spec.make(random.Random(f"{workload}:{repetition}"))
    raw = SimulatedClient(provider, model)
    client: Any = raw
    ledger: Ledger | None = None
    recorder = TraceRecorder(home / "traces")
    if arm in _MODE:
        ledger = Ledger(home / "ledger.sqlite")
        client = WrappedClientProxy(
            raw,
            mode=_MODE[arm],
            provider=provider,
            recorder=recorder,
            ledger=ledger,
        )
    session = f"{provider}-{model}-{workload}-{arm}-{repetition}".replace(":", "_")
    rows = []
    previous: tuple[int, dict[str, Any]] | None = None
    for index, turn in enumerate(turns):
        raw.now += turn.gap_seconds
        request = build_request(
            provider,
            model,
            turn,
            native_caching=arm in ("native", "native+optimize", "hand_fixed"),
            clock_moved=arm == "hand_fixed",
        )
        problems: list[str] = []
        if arm in _MODE:
            with clock.at(raw.now):
                client.create(session_id=session, **request)
            problems = check_request(request, raw.sent[-1], spec.protected)
            grew = previous is not None and len(turn.messages) > previous[0] > 0
            if grew and previous is not None and not check_history(previous[1], raw.sent[-1]):
                problems.append("history_not_stable")
            if arm == "observe" and raw.sent[-1] != request:
                problems.append("observe_changed_request")
        else:
            client.create(**request)
        previous = (len(turn.messages), raw.sent[-1])
        result = raw.results[-1]
        cost = compute_call_cost(
            provider,
            model,
            result.read,
            result.write_5m + result.write_1h,
            result.uncached,
            OUTPUT_TOKENS,
            result.write_5m,
            result.write_1h,
        )
        rows.append(
            {
                "evidence": "SIMULATED",
                "provider": provider,
                "model": model,
                "workload": workload,
                "arm": arm,
                "repetition": repetition,
                "call": index + 1,
                "input_tokens": result.total,
                "read_tokens": result.read,
                "write_tokens": result.write_5m + result.write_1h,
                "uncached_tokens": result.uncached,
                "output_tokens": OUTPUT_TOKENS,
                "cost_usd": str(cost.actual_cost),
                "no_cache_cost_usd": str(cost.uncached_baseline),
                "problems": problems,
            }
        )
    if ledger is not None:
        _check_ledger(ledger, session, rows)
        for row, trace in zip(rows, recorder.read_session(session), strict=True):
            # CtxCache fails open: an internal error sends the original request. That
            # is right in production, and must never pass silently in a benchmark.
            if any(b["cause"] == "ctxcache_error" for b in trace["breaks"]):
                row["problems"].append("internal_error")
    return rows


def _check_ledger(ledger: Ledger, session: str, rows: list[dict[str, Any]]) -> None:
    """The ledger must agree with the cache model, token for token and cent for cent."""
    for row, booked in zip(rows, ledger.list_calls(session), strict=True):
        same = (
            booked["read_tokens"] == row["read_tokens"]
            and booked["write_tokens"] == row["write_tokens"]
            and booked["uncached_tokens"] == row["uncached_tokens"]
            and Decimal(booked["cost_usd"]) == Decimal(row["cost_usd"])
        )
        if not same:
            row["problems"].append("ledger_mismatch")


def _run_model(job: tuple[str, str, list[str], int]) -> list[dict[str, Any]]:
    provider, model, workloads, repetitions = job
    rows: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory() as tmp:
        plan = [(w, arm, rep) for w in workloads for rep in range(repetitions) for arm in ARMS]
        random.Random(f"order:{model}").shuffle(plan)
        for workload, arm, repetition in plan:
            rows.extend(run_session(provider, model, workload, arm, repetition, Path(tmp)))
    return rows


def run_matrix(
    models: Iterable[tuple[str, str]] = MODELS,
    workloads: Iterable[str] | None = None,
    repetitions: int = 10,
    processes: int = 1,
) -> list[dict[str, Any]]:
    """Every workload, arm, and model. Deterministic for a given argument list."""
    jobs = [(p, m, list(workloads or WORKLOADS), repetitions) for p, m in models]
    if processes > 1:
        import multiprocessing

        with multiprocessing.get_context("spawn").Pool(processes) as pool:
            parts = pool.map(_run_model, jobs, chunksize=1)
    else:
        parts = [_run_model(job) for job in jobs]
    rows = [row for part in parts for row in part]
    rows.sort(
        key=lambda r: (
            r["provider"],
            r["model"],
            r["workload"],
            r["arm"],
            r["repetition"],
            r["call"],
        )
    )
    return rows


def summarize(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One line per model, workload, and arm, compared with ``plain`` and ``native``."""
    totals: dict[tuple[str, str, str, str], dict[int, dict[str, float]]] = {}
    for row in rows:
        key = (row["provider"], row["model"], row["workload"], row["arm"])
        rep = totals.setdefault(key, {}).setdefault(
            row["repetition"],
            {"cost": 0.0, "none": 0.0, "input": 0, "read": 0, "write": 0, "calls": 0, "bad": 0},
        )
        rep["cost"] += float(row["cost_usd"])
        rep["none"] += float(row["no_cache_cost_usd"])
        rep["input"] += row["input_tokens"]
        rep["read"] += row["read_tokens"]
        rep["write"] += row["write_tokens"]
        rep["calls"] += 1
        rep["bad"] += bool(row["problems"])
    out = []
    for (provider, model, workload, arm), reps in totals.items():
        line: dict[str, Any] = {
            "evidence": "SIMULATED",
            "provider": provider,
            "model": model,
            "workload": workload,
            "arm": arm,
            "repetitions": len(reps),
            "calls": int(sum(r["calls"] for r in reps.values())),
            "read_share": sum(r["read"] for r in reps.values())
            / max(1, sum(r["input"] for r in reps.values())),
            "cost_usd": sum(r["cost"] for r in reps.values()),
            "no_cache_cost_usd": sum(r["none"] for r in reps.values()),
            "calls_with_problems": int(sum(r["bad"] for r in reps.values())),
        }
        for baseline in ("plain", "native"):
            other = totals.get((provider, model, workload, baseline))
            if other is None:
                continue
            pairs = [(other[i]["cost"], reps[i]["cost"]) for i in sorted(reps)]
            point, low, high = bootstrap_ratio_ci(pairs, resamples=500)
            line[f"saving_vs_{baseline}"] = point
            line[f"saving_vs_{baseline}_low"] = low
            line[f"saving_vs_{baseline}_high"] = high
        out.append(line)
    return out
