"""``ctxcache lab``: run, extend, and read the benchmark."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

DEFAULT_OUT = Path("ctxcache-lab")


def _money(text: str) -> Decimal:
    try:
        value = Decimal(text)
    except InvalidOperation as exc:
        raise argparse.ArgumentTypeError(f"{text!r} is not an amount") from exc
    if not value.is_finite() or value <= 0:
        raise argparse.ArgumentTypeError("the limit must be more than zero")
    return value


def add_parser(subparsers: Any) -> None:
    lab = subparsers.add_parser("lab", help="Benchmark caching across providers and workloads")
    actions = lab.add_subparsers(dest="lab_command", required=True)

    run = actions.add_parser("run", help="Offline benchmark and dashboard. No key, no cost")
    run.add_argument("--out", type=Path, default=DEFAULT_OUT, help="Output folder")
    run.add_argument("--repetitions", type=int, default=10)
    run.add_argument("--quick", action="store_true", help="2 repetitions, 3 models")
    run.add_argument("--receipts", type=Path, help="Folder with live and engine receipts to add")

    live = actions.add_parser("live", help="Real provider calls. Costs money, needs a limit")
    live.add_argument("--transport", required=True, help="claude-cli, anthropic, openai, ...")
    live.add_argument("--model", action="append", required=True, help="Repeat for more models")
    live.add_argument("--limit-usd", type=_money, required=True, help="Hard spending limit")
    live.add_argument("--repetitions", type=int, default=5)
    live.add_argument("--calls", type=int, default=4, help="Calls per session")
    live.add_argument("--out", type=Path, default=DEFAULT_OUT / "receipts" / "live")

    cost = actions.add_parser("cost", help="What a working or broken cache costs you")
    cost.add_argument("--provider", required=True)
    cost.add_argument("--model", required=True)
    cost.add_argument("--prefix-tokens", type=int, default=5000, help="Repeated instructions")
    cost.add_argument("--new-tokens", type=int, default=200, help="New text per call")
    cost.add_argument("--output-tokens", type=int, default=200)
    cost.add_argument("--calls", type=int, default=100_000)

    actions.add_parser("models", help="Cache prices, minimums, and break-even for every model")


def _load(folder: Path | None, kind: str) -> list[dict[str, Any]]:
    from ctxcache.lab.report import read_jsonl

    return read_jsonl((folder / kind).glob("*.jsonl")) if folder else []


def _run(args: argparse.Namespace) -> int:
    from ctxcache.lab import overhead, report, simulate

    started = time.time()
    models = simulate.MODELS
    repetitions = args.repetitions
    if args.quick:
        models = tuple(m for m in models if m[1] in ("claude-sonnet-5-6", "gpt-6.2-sol", "gpt-5.5"))
        repetitions = 2
    print(f"Simulating {len(models)} models, {repetitions} repetitions, no network")
    timing = overhead.measure(iterations=40 if args.quick else 150)
    workers = min(len(models), os.cpu_count() or 1)
    rows = simulate.run_matrix(models, repetitions=repetitions, processes=workers)
    summary = simulate.summarize(rows)
    receipts = args.receipts or (args.out / "receipts")
    result = report.build(summary, timing, _load(receipts, "live"), _load(receipts, "engine"))
    paths = report.write_all(result, args.out)
    raw = args.out / "simulated_calls.csv"
    report.write_csv([{**r, "problems": ";".join(r["problems"])} for r in rows], raw)
    bad = sum(bool(r["problems"]) for r in rows)
    print_summary(summary)
    print(f"\n{len(rows):,} simulated calls, {bad} with a correctness problem")
    print(f"{time.time() - started:.0f}s. Open {paths[-1]}")
    return 1 if bad else 0


def print_summary(summary: list[dict[str, Any]]) -> None:
    from ctxcache.lab.workloads import WORKLOADS

    shown = ("plain", "native", "safe", "optimize")
    for model in dict.fromkeys(line["model"] for line in summary):
        print(f"\n{model}  (SIMULATED cost, 100 = no caching at all)")
        print(f"  {'':46}" + "".join(f"{arm:>10}" for arm in shown))
        for name, workload in WORKLOADS.items():
            cells = {
                s["arm"]: 100 * s["cost_usd"] / s["no_cache_cost_usd"]
                for s in summary
                if s["model"] == model and s["workload"] == name
            }
            print(f"  {workload.title:46}" + "".join(f"{cells[arm]:10.0f}" for arm in shown))


def _live(args: argparse.Namespace) -> int:
    from ctxcache.lab.live import TRANSPORTS, available, run_live

    if args.transport not in TRANSPORTS:
        print(f"Unknown transport. Choose from: {', '.join(TRANSPORTS)}")
        return 2
    reason = available(args.transport)
    if reason:
        print(f"Cannot run {args.transport}: {reason}. Nothing was sent.")
        return 2
    provider = "anthropic" if args.transport == "claude-cli" else args.transport
    name = "-".join([time.strftime("%Y-%m-%d"), args.transport, *args.model]).replace(":", "_")
    path = args.out / f"{name}.jsonl"
    try:
        result = run_live(
            args.transport,
            provider,
            args.model,
            limit_usd=args.limit_usd,
            out=path,
            repetitions=args.repetitions,
            calls=args.calls,
            progress=lambda text: print(text, flush=True),
        )
    except KeyError as exc:
        print(f"No sourced price, so the limit cannot be enforced: {exc}. Nothing was sent.")
        return 2
    print(json.dumps(result, indent=1))
    print(
        f"Receipts: {path}\nAdd them to the dashboard: ctxcache lab run --receipts {args.out.parent}"
    )
    return 1 if result["errors"] else 0


def _cost(args: argparse.Namespace) -> int:
    from ctxcache.lab.economics import estimate

    try:
        found = estimate(
            args.provider,
            args.model,
            prefix_tokens=args.prefix_tokens,
            new_tokens=args.new_tokens,
            output_tokens=args.output_tokens,
            calls=args.calls,
        )
    except KeyError as exc:
        print(f"Error: {exc.args[0]}")
        return 2
    print(f"{args.calls:,} calls to {args.model} at list price")
    print(f"  no caching            ${found.no_cache_usd:,.2f}")
    print(f"  cache broken per call ${found.broken_cache_usd:,.2f}")
    print(f"  cache working         ${found.working_cache_usd:,.2f}")
    if found.saving_from_fixing < 0:
        print("  Cache writes are priced below reads here: a changing prompt costs less, not more.")
    return 0


def _models() -> int:
    from ctxcache.lab.economics import model_table

    head = ("provider", "model", "input $/M", "read x", "write x", "minimum", "reads to pay back")
    print("{:10} {:30} {:>9} {:>7} {:>8} {:>8} {:>18}".format(*head))
    for row in model_table():
        reads = row["break_even_reads"]
        print(
            f"{row['provider']:10} {row['model']:30} {row['input_per_million']:9g} "
            f"{row['read_multiplier']:7g} {row['write_multiplier']:8g} "
            f"{row['min_prefix_tokens']:8d} {'no discount' if reads is None else reads:>18}"
        )
    return 0


def main(args: argparse.Namespace) -> int:
    if args.lab_command == "run":
        return _run(args)
    if args.lab_command == "live":
        return _live(args)
    if args.lab_command == "cost":
        return _cost(args)
    return _models()


if __name__ == "__main__":
    sys.exit("Use: ctxcache lab")
