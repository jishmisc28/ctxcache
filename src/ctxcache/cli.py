"""CtxCache command-line interface."""

from __future__ import annotations

import argparse
import json
import os
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any

from ctxcache.ledger import Ledger


def cmd_report(args: argparse.Namespace) -> int:
    """Generate session summary report."""
    session_id = args.session
    ledger_path = args.ledger
    ledger = Ledger(ledger_path)

    summary = ledger.get_session_summary(session_id)
    if not summary:
        print(f"Error: No records found for session '{session_id}' in ledger.")
        return 1

    tot_calls = summary["total_calls"]
    tot_in = summary["total_input"]
    tot_read = summary["total_read"]
    tot_write = summary["total_write"]
    tot_uncached = summary["total_uncached"]
    tot_out = summary["total_output"]
    cost_usd = summary["cost_usd"]
    read_share_pct = summary["read_share"] * 100.0

    # Read trace to print breaks if trace exists
    trace_dir_env = os.environ.get("CTXCACHE_TRACE_DIR")
    if trace_dir_env:
        trace_path = Path(trace_dir_env) / f"{session_id}.jsonl"
    else:
        ctxcache_dir = os.environ.get("CTXCACHE_HOME", os.path.expanduser("~/.ctxcache"))
        trace_path = Path(ctxcache_dir) / "traces" / f"{session_id}.jsonl"

    breaks_list: list[dict[str, Any]] = []
    changes_list: list[dict[str, Any]] = []
    if trace_path.exists():
        with open(trace_path, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    call_entry = json.loads(line)
                    c_num = call_entry.get("call", 1)
                    for b in call_entry.get("breaks", []):
                        b["call"] = c_num
                        breaks_list.append(b)
                    for ch in call_entry.get("changes", []):
                        ch["call"] = c_num
                        changes_list.append(ch)

    calls = ledger.list_calls(session_id)
    unreported_calls = sum(1 for c in calls if not c.get("usage_reported", 1))
    unpriced_calls = sum(1 for c in calls if not c.get("priced", 1))
    print(f"\nSession Report: {session_id}")
    print(
        f"calls {tot_calls} · input {tot_in:,} tok · read {tot_read:,} ({read_share_pct:.1f}%) · written {tot_write:,} · uncached {tot_uncached:,} · output {tot_out:,}"
    )
    print(f"total cost: ${cost_usd} USD")
    compared = [c for c in calls if c.get("uncached_cost_usd") is not None]
    if compared:
        paid = sum((Decimal(c["cost_usd"]) for c in compared), Decimal(0))
        plain = sum((Decimal(c["uncached_cost_usd"]) for c in compared), Decimal(0))
        if plain > 0:
            change = (plain - paid) / plain * 100
            word = "less" if change >= 0 else "MORE"
            print(f"without caching: ${plain} USD ({abs(change):.1f}% {word} with caching)")
    if unreported_calls:
        print(
            f"usage not reported: {unreported_calls} call(s) "
            "(for streamed OpenAI calls, pass stream_options={'include_usage': True})"
        )
    if unpriced_calls:
        print(f"not priced: {unpriced_calls} call(s)")

    if changes_list:
        print(f"\ntransformations ({len(changes_list)}):")
        for ch in changes_list:
            c = ch.get("call", "?")
            kind = ch.get("kind", "unknown")
            desc = ch.get("details", "") or ch.get("description", "")
            print(f"  call {c:<4} {kind:<22} {desc}")

    if breaks_list:
        print(f"\nprefix breaks ({len(breaks_list)}):")
        for b in breaks_list:
            c = b.get("call", "?")
            cause = b.get("cause", "unknown")
            details = b.get("details", "")
            print(f"  call {c:<4} {cause:<20} {details}")
    else:
        print("\nprefix breaks: 0")

    by_call: dict[int, dict[str, Any]] = {}
    for b in breaks_list:
        call_num = b.get("call")
        if isinstance(call_num, int) and call_num not in by_call:
            by_call[call_num] = b

    header = (
        "turn  prompt tokens  cached tokens  hit share  cause  "
        "first changed segment  cost  avoidable tokens"
    )
    print(f"\n{header}")
    for call in calls:
        prompt = int(call["read_tokens"]) + int(call["write_tokens"]) + int(call["uncached_tokens"])
        cached = int(call["read_tokens"])
        share = f"{(cached / prompt):.3f}" if prompt else "0.000"
        br = by_call.get(int(call["call_index"]))
        cause = str(br.get("cause")) if br else ""
        if not call.get("usage_reported", 1):
            cause = "usage_not_reported" if not cause else f"{cause},usage_not_reported"
        segment = str(br.get("level")) if br else ""
        # The ledger has no avoidable-token column. Leave the cell blank.
        if not call.get("usage_reported", 1):
            cost_display = "usage not reported"
        elif not call.get("priced", 1):
            cost_display = "not priced"
        else:
            cost_display = call["cost_usd"]
        print(
            f"{call['call_index']}  {prompt}  {cached}  {share}  {cause}  "
            f"{segment}  {cost_display}  "
        )

    return 0


def cmd_diagnose(args: argparse.Namespace) -> int:
    """Diagnose cache breaks in a JSONL trace file."""
    trace_path = Path(args.trace_file)
    if not trace_path.exists():
        print(f"Error: Trace file '{trace_path}' does not exist.")
        return 1

    calls: list[dict[str, Any]] = []
    with open(trace_path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                calls.append(json.loads(line))

    if not calls:
        print(f"Trace file '{trace_path}' is empty.")
        return 1

    tot_in = sum(
        c.get("usage", {}).get("read", 0)
        + c.get("usage", {}).get("write", 0)
        + c.get("usage", {}).get("uncached", 0)
        for c in calls
    )
    tot_read = sum(c.get("usage", {}).get("read", 0) for c in calls)
    read_share = (tot_read / tot_in * 100.0) if tot_in > 0 else 0.0

    session_name = calls[0].get("session", trace_path.stem)
    print(
        f"\nDiagnosing trace: {trace_path.name} (session '{session_name}') · read share {read_share:.1f}%"
    )

    found_breaks = False
    for c in calls:
        call_num = c.get("call", 1)
        for b in c.get("breaks", []):
            found_breaks = True
            cause = b.get("cause", "")
            level = b.get("level", "")
            details = b.get("details", "")
            print(f"  call {call_num}: level {level} · cause {cause}")
            print(f"    detail: {details}")
            if cause == "volatile_in_prefix":
                print(
                    "    fix: relocate dynamic values to tail with ctxcache.volatile(...) or mode='optimize'"
                )
            elif cause == "tools_reordered":
                print("    fix: mode='safe' will restore first-seen tool order automatically")
            elif cause == "below_minimum":
                print("    note: prefix below provider caching threshold")

    if not found_breaks:
        print("  No prefix breaks diagnosed in this trace.")

    return 0


def cmd_replay(args: argparse.Namespace) -> int:
    """Replay session trace through simulator under observe, safe, and optimize modes."""
    from ctxcache.replay import format_replay_table, replay_trace_file

    trace_file = Path(args.trace_file)
    if not trace_file.exists():
        print(f"Error: Trace file '{trace_file}' does not exist.")
        return 1

    modes = [m.strip() for m in args.modes.split(",") if m.strip()]
    provider = getattr(args, "provider", "gemini")
    model = getattr(args, "model", "gemini-2.5-flash")

    summaries = replay_trace_file(
        trace_path=trace_file,
        modes=modes,
        provider=provider,
        model=model,
    )
    print(format_replay_table(summaries))
    return 0


def cmd_guard(args: argparse.Namespace) -> int:
    """Run tests and check for regression in prefix cache stability against baseline."""
    import subprocess
    import tempfile

    baseline_path = Path(args.baseline) if args.baseline else None
    run_cmd = args.run

    with tempfile.TemporaryDirectory() as tmp_dir:
        env = dict(os.environ)
        env["CTXCACHE_TRACE_DIR"] = tmp_dir
        print(f"[CtxCache Guard] Executing test suite: {run_cmd}")
        res = subprocess.run(run_cmd, shell=True, env=env)
        if res.returncode != 0:
            print(f"[CtxCache Guard] Command failed with exit code {res.returncode}")
            return res.returncode

        # Collect user-caused breaks from newly generated traces
        new_breaks: list[dict[str, Any]] = []
        for trace_file in Path(tmp_dir).glob("*.jsonl"):
            with open(trace_file, encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        call = json.loads(line)
                        for b in call.get("breaks", []):
                            if b.get("user_caused", True):
                                new_breaks.append(b)

        # Collect baseline breaks
        baseline_breaks: list[dict[str, Any]] = []
        if baseline_path and baseline_path.exists():
            base_files = (
                [baseline_path] if baseline_path.is_file() else list(baseline_path.glob("*.jsonl"))
            )
            for trace_file in base_files:
                with open(trace_file, encoding="utf-8") as f:
                    for line in f:
                        if line.strip():
                            call = json.loads(line)
                            for b in call.get("breaks", []):
                                if b.get("user_caused", True):
                                    baseline_breaks.append(b)

        # Check for regressions
        if len(new_breaks) > len(baseline_breaks):
            print(
                f"\n[CtxCache Guard FAILED] Detected {len(new_breaks)} user-caused prefix breaks (baseline had {len(baseline_breaks)}):"
            )
            for b in new_breaks:
                print(
                    f"  cause: {b.get('cause')} · level: {b.get('level')} · details: {b.get('details')}"
                )
            return 1

        print(
            f"\n[CtxCache Guard PASSED] All sessions verified. {len(new_breaks)} user-caused breaks detected."
        )
        return 0


def cmd_check(args: argparse.Namespace) -> int:
    """Run a command against a local trace directory and fail on a new prefix break.

    Exit codes:
    0  at least one call, no user-caused prefix break
    1  a user-caused prefix break was recorded
    2  the command exited non-zero
    3  no calls were recorded (allowed with --allow-empty)
    """
    import subprocess
    import tempfile

    from ctxcache.guard import is_user_caused

    with tempfile.TemporaryDirectory() as tmp_dir:
        env = dict(os.environ)
        env["CTXCACHE_TRACE_DIR"] = tmp_dir
        env["CTXCACHE_HOME"] = tmp_dir
        res = subprocess.run(args.run, shell=True, env=env)
        if res.returncode != 0:
            print(f"ctxcache check: command exited {res.returncode}")
            return 2

        calls = 0
        user_breaks: list[dict[str, Any]] = []
        for trace_file in Path(tmp_dir).glob("*.jsonl"):
            with open(trace_file, encoding="utf-8") as handle:
                for line in handle:
                    if not line.strip():
                        continue
                    calls += 1
                    call = json.loads(line)
                    for item in call.get("breaks", []):
                        cause = str(item.get("cause", ""))
                        caused = item.get("user_caused")
                        if caused is None:
                            caused = is_user_caused(cause)
                        if caused:
                            user_breaks.append(item)

        if calls == 0 and not args.allow_empty:
            print("ctxcache check: no calls recorded")
            return 3
        if user_breaks:
            print(f"ctxcache check: {len(user_breaks)} user-caused prefix break(s)")
            for item in user_breaks:
                print(f"  {item.get('cause', '')}  {item.get('level', '')}")
            return 1
        print(f"ctxcache check: {calls} call(s), no user-caused prefix break")
        return 0


def cmd_bench(args: argparse.Namespace) -> int:
    """Run benchmark suite and generate Cache Efficiency Report."""
    cwd = Path.cwd()
    if str(cwd) not in sys.path:
        sys.path.insert(0, str(cwd))
    if str(cwd / "src") not in sys.path:
        sys.path.insert(0, str(cwd / "src"))

    from bench.m4.runner import run_m4_benchmark

    summary = run_m4_benchmark()
    if args.report:
        print(f"\n[Cache Efficiency Report generated and frozen at {summary.get('report_file')}]")
        print(f"Overall Cost Reduction: {summary.get('overall_savings_pct')}%")
        print(f"Calibration MAE: {summary.get('calibration_holdout_mae_points')} points")
    return 0 if summary.get("gate_verified", False) else 1


def cmd_demo(_args: argparse.Namespace) -> int:
    """Run the offline demo. No API key and no network."""
    from ctxcache.demo import render_demo

    sys.stdout.write(render_demo())
    return 0


def cmd_scenarios(args: argparse.Namespace) -> int:
    """Print the four offline scenarios. Optionally write the HTML page."""
    from ctxcache.scenarios import render_html, run_scenarios

    scenarios = run_scenarios()
    for scenario in scenarios:
        print(scenario.title)
        for row in scenario.rows:
            print(
                f"  {row.mode:8}  read {row.read_pct:5.1f}%  "
                f"cost {row.cost_ratio:.2f}x  app-caused breaks {row.user_caused_breaks}"
            )
    if args.html:
        Path(args.html).write_text(render_html(scenarios), encoding="utf-8")
        print(f"wrote {args.html}")
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    """Static scan of a Python codebase for prompt-cache breaks (no API key)."""
    from ctxcache.doctor import scan_path

    target = Path(args.path)
    if not target.exists():
        print(f"Error: Path '{target}' does not exist.")
        return 2

    files_scanned, findings = scan_path(target)
    if args.json:
        print(
            json.dumps(
                {
                    "path": str(target),
                    "files_scanned": files_scanned,
                    "findings": [f.to_dict() for f in findings],
                },
                indent=2,
            )
        )
    else:
        print(f"ctxcache doctor: scanned {files_scanned} Python file(s) in {target}")
        if not findings:
            print("  0 cache-break patterns found.")
        else:
            print(f"  {len(findings)} potential prompt-cache break(s) found:\n")
            for f in findings:
                print(f"  {f.file}:{f.line}  [{f.rule}]")
                print(f"    {f.message}")
                print(f"    fix: {f.fix}")

    if findings and not args.no_fail:
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ctxcache", description="CtxCache context engine CLI")
    subparsers = parser.add_subparsers(dest="command")

    from ctxcache import usertest

    usertest.add_parsers(subparsers)

    p_providers = subparsers.add_parser(
        "providers", help="Show the caching rules this version uses, with source and date"
    )
    p_providers.add_argument("provider", nargs="?", help="anthropic, openai, bedrock, or gemini")
    p_providers.add_argument("--model", help="Show what is known about one model")
    p_providers.add_argument("--json", action="store_true")

    # report
    p_report = subparsers.add_parser(
        "report", help="Report prompt caching performance for a session"
    )
    p_report.add_argument("--session", required=True, help="Session ID to report")
    p_report.add_argument("--ledger", default=None, help="Path to SQLite ledger file")

    # diagnose
    p_diagnose = subparsers.add_parser("diagnose", help="Diagnose cache breaks in a trace file")
    p_diagnose.add_argument("trace_file", help="Path to session .jsonl trace file")

    # replay
    p_replay = subparsers.add_parser(
        "replay", help="Replay session trace through simulator across modes"
    )
    p_replay.add_argument("trace_file", help="Path to session .jsonl trace file")
    p_replay.add_argument(
        "--modes",
        default="observe,safe,optimize",
        help="Comma-separated modes to replay (default: observe,safe,optimize)",
    )
    p_replay.add_argument("--provider", default="gemini", help="Provider to simulate")
    p_replay.add_argument("--model", default="gemini-2.5-flash", help="Model to simulate")

    # guard
    p_guard = subparsers.add_parser("guard", help="Check test runs against baseline cache breaks")
    p_guard.add_argument("--baseline", default=None, help="Directory or file with baseline traces")
    p_guard.add_argument("--run", required=True, help="Command to run agent test suite")

    # check
    p_check = subparsers.add_parser(
        "check",
        help="Run a command on the local fake provider and fail on a user-caused prefix break",
        description=(
            "Runs COMMAND with CTXCACHE_HOME and CTXCACHE_TRACE_DIR pointed at an empty directory. "
            "The command should call ctxcache.wrap around ctxcache.testing.FakeProvider so no "
            "network is used. "
            "Exit 0: calls recorded and no user-caused prefix break. "
            "Exit 1: a user-caused prefix break (tool reorder, volatile system text, "
            "rewritten history, or another user-caused cause). "
            "Exit 2: the command exited non-zero. "
            "Exit 3: no calls recorded. Pass --allow-empty to allow that."
        ),
    )
    p_check.add_argument("--run", required=True, help="Command to run")
    p_check.add_argument(
        "--allow-empty",
        action="store_true",
        help="Exit 0 when the command records no calls",
    )

    # demo
    subparsers.add_parser(
        "demo",
        help="Offline demo: three cache breaks, then the fix (no API key)",
    )

    # scenarios
    p_scenarios = subparsers.add_parser(
        "scenarios",
        help="Replay four offline cache scenarios (no API key, no provider bill)",
    )
    p_scenarios.add_argument(
        "--html",
        default=None,
        help="Write the scenario page to this path",
    )

    # bench
    p_bench = subparsers.add_parser("bench", help="Run benchmark suite")
    p_bench.add_argument(
        "--report", action="store_true", help="Generate/freeze Cache Efficiency Report"
    )

    # doctor
    p_doctor = subparsers.add_parser(
        "doctor",
        help="Scan Python files for prompt-cache breaks (clock in system prompt, unstable tool order)",
    )
    p_doctor.add_argument(
        "path",
        nargs="?",
        default=".",
        help="File or directory to scan (default: current directory)",
    )
    p_doctor.add_argument(
        "--json",
        action="store_true",
        help="Output findings as JSON",
    )
    p_doctor.add_argument(
        "--no-fail",
        action="store_true",
        help="Exit 0 even when findings are reported",
    )

    # lab
    from ctxcache.lab import cli as lab_cli

    lab_cli.add_parser(subparsers)

    argv = list(sys.argv[1:] if argv is None else argv)
    rest: list[str] = []
    if argv[:1] == ["test"] and "--" in argv:  # everything after -- is the user's command
        cut = argv.index("--")
        argv, rest = argv[:cut], argv[cut + 1 :]
    args = parser.parse_args(argv)
    args.rest = rest

    if args.command == "test":
        return usertest.cmd_test(args)
    elif args.command == "providers":
        from ctxcache.capabilities import cmd_providers

        return cmd_providers(args)
    elif args.command == "verify":
        return usertest.cmd_verify(args)
    elif args.command == "report":
        return cmd_report(args)
    elif args.command == "diagnose":
        return cmd_diagnose(args)
    elif args.command == "replay":
        return cmd_replay(args)
    elif args.command == "guard":
        return cmd_guard(args)
    elif args.command == "check":
        return cmd_check(args)
    elif args.command == "demo":
        return cmd_demo(args)
    elif args.command == "scenarios":
        return cmd_scenarios(args)
    elif args.command == "bench":
        return cmd_bench(args)
    elif args.command == "doctor":
        return cmd_doctor(args)
    elif args.command == "lab":
        return lab_cli.main(args)
    else:
        parser.print_help()
        return 0


if __name__ == "__main__":
    sys.exit(main())
