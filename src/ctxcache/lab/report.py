"""Collect receipts into one result set, then write JSON, CSV, and the dashboard."""

from __future__ import annotations

import csv
import json
import math
from collections.abc import Callable, Iterable
from datetime import datetime, timezone
from importlib import resources
from pathlib import Path
from typing import Any

import ctxcache
from ctxcache.lab.economics import model_table
from ctxcache.lab.simulate import ARMS
from ctxcache.lab.stats import bootstrap_mean_ci, bootstrap_ratio_ci, percentile
from ctxcache.lab.workloads import WORKLOADS


def read_jsonl(paths: Iterable[Path]) -> list[dict[str, Any]]:
    rows = []
    for path in sorted(paths):
        with open(path, encoding="utf-8") as handle:
            for line in handle:
                if line.strip():
                    rows.append({**json.loads(line), "receipt": path.name})
    return rows


def _group(rows: list[dict[str, Any]], *keys: str) -> dict[tuple[Any, ...], list[dict[str, Any]]]:
    out: dict[tuple[Any, ...], list[dict[str, Any]]] = {}
    for row in rows:
        out.setdefault(tuple(row[k] for k in keys), []).append(row)
    return out


def _per_session(
    rows: list[dict[str, Any]], value: Callable[[dict[str, Any]], float]
) -> list[float]:
    """Mean per session. Calls in one session share a cache, so sessions are the unit."""
    return [
        sum(value(r) for r in session) / len(session)
        for _, session in sorted(_group(rows, "repetition").items())
    ]


def summarize_live(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Per model, workload, and arm. Failed calls are counted, never dropped silently."""
    out = []
    for (model, workload, arm), group in sorted(_group(rows, "model", "workload", "arm").items()):
        good = [r for r in group if "error" not in r]
        line: dict[str, Any] = {
            "evidence": "LIVE",
            "transport": group[0]["transport"],
            "model": model,
            "workload": workload,
            "arm": arm,
            "calls": len(good),
            "failed_calls": len(group) - len(good),
            "sessions": len({r["repetition"] for r in good}),
        }
        if good:
            later = [r for r in good if r["call"] > 1]
            cost = bootstrap_mean_ci(_per_session(good, lambda r: float(r["input_cost_usd"])))
            ttft = [float(r["ttft_ms"]) for r in later if r.get("ttft_ms")]
            line.update(
                read_share=sum(r["read_tokens"] for r in good)
                / sum(r["input_tokens"] for r in good),
                later_calls_with_a_read=sum(r["read_tokens"] > 0 for r in later),
                later_calls=len(later),
                input_cost_per_call=cost[0],
                input_cost_low=cost[1],
                input_cost_high=cost[2],
                total_cost_usd=sum(float(r["cost_usd"]) for r in good),
                ttft_p50_ms=percentile(ttft, 50),
                ttft_p95_ms=percentile(ttft, 95),
                ttft_p99_ms=percentile(ttft, 99),
                answers_ok=sum(r["answer_ok"] for r in good),
            )
            for kind in ("clock", "rule"):
                asked = [r for r in good if r["question"] == kind]
                line[f"{kind}_asked"] = len(asked)
                line[f"{kind}_ok"] = sum(r["answer_ok"] for r in asked)
        out.append(line)
    return out


def compare_live(
    rows: list[dict[str, Any]], before: str = "native", after: str = "optimize"
) -> list[dict[str, Any]]:
    """Input-cost saving of ``after`` over ``before``, paired by repetition.

    A session that the spending limit cut short is compared only on the calls that
    both setups made. Otherwise the shorter session would look cheaper.
    """
    out = []
    for (model, workload), group in sorted(_group(rows, "model", "workload").items()):
        costs: dict[str, dict[int, dict[int, float]]] = {before: {}, after: {}}
        for row in group:
            if "error" not in row and row["arm"] in costs:
                session = costs[row["arm"]].setdefault(row["repetition"], {})
                session[row["call"]] = float(row["input_cost_usd"])
        pairs = []
        for repetition in sorted(set(costs[before]) & set(costs[after])):
            old, new = costs[before][repetition], costs[after][repetition]
            calls = set(old) & set(new)
            pairs.append((sum(old[c] for c in calls), sum(new[c] for c in calls)))
        if not pairs:
            continue
        point, low, high = bootstrap_ratio_ci(pairs)
        out.append(
            {
                "model": model,
                "workload": workload,
                "before": before,
                "after": after,
                "pairs": len(pairs),
                "saving": point,
                "low": low,
                "high": high,
            }
        )
    return out


def summarize_engine(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for (workload, arm), group in sorted(_group(rows, "workload", "arm").items()):
        later = [r for r in group if r["call"] > 1]
        times = [r["ttft_ms"] for r in later]
        mean = bootstrap_mean_ci(_per_session(later, lambda r: float(r["ttft_ms"])))
        out.append(
            {
                "evidence": "LOCAL_ENGINE",
                "workload": workload,
                "arm": arm,
                "sessions": len({r["repetition"] for r in group}),
                "later_calls": len(later),
                "read_share": sum(r["read_tokens"] for r in later)
                / sum(r["input_tokens"] for r in later),
                "ttft_mean_ms": mean[0],
                "ttft_low_ms": mean[1],
                "ttft_high_ms": mean[2],
                "ttft_p50_ms": percentile(times, 50),
                "ttft_p95_ms": percentile(times, 95),
                "ttft_p99_ms": percentile(times, 99),
            }
        )
    return out


def _clean(value: Any) -> Any:
    """NaN is not JSON. An unknown number is null."""
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_clean(v) for v in value]
    return value


def build(
    simulated: list[dict[str, Any]],
    overhead: list[dict[str, Any]],
    live: list[dict[str, Any]],
    engine: list[dict[str, Any]],
) -> dict[str, Any]:
    result = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "ctxcache_version": getattr(ctxcache, "__version__", "unknown"),
        "arms": ARMS,
        "workloads": {
            w.name: {"title": w.title, "why": w.why, "expected": w.expect}
            for w in WORKLOADS.values()
        },
        "simulated": simulated,
        "live": summarize_live(live),
        "live_comparison": compare_live(live) + compare_live(live, "native", "hand_fixed"),
        "live_receipts": sorted({r["receipt"] for r in live}),
        "engine": summarize_engine(engine),
        "engine_host": engine[0]["host"] | {"model_file": engine[0]["model_file"]}
        if engine
        else None,
        "overhead": overhead,
        "models": model_table(),
    }
    cleaned: dict[str, Any] = _clean(result)
    return cleaned


def write_csv(rows: list[dict[str, Any]], path: Path) -> None:
    if not rows:
        return
    fields = list(dict.fromkeys(key for row in rows for key in row))
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fields)
        writer.writeheader()
        writer.writerows(rows)


def write_all(result: dict[str, Any], out: Path) -> list[Path]:
    """Write results.json, one CSV per table, and dashboard.html into ``out``."""
    out.mkdir(parents=True, exist_ok=True)
    written = [out / "results.json"]
    written[0].write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    for name in ("simulated", "live", "live_comparison", "engine", "overhead", "models"):
        if result[name]:
            written.append(out / f"{name}.csv")
            write_csv(result[name], written[-1])
    template = resources.files("ctxcache.lab").joinpath("dashboard.html").read_text("utf-8")
    # "<" is escaped so no value can close the script element.
    data = json.dumps(result, separators=(",", ":")).replace("<", "\\u003c")
    written.append(out / "dashboard.html")
    written[-1].write_text(template.replace("__RESULTS__", data), encoding="utf-8")
    return written
