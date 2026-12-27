"""pcc: run and report the prompt cache conformance suite."""

from __future__ import annotations

import argparse
import json
import os
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib

from prompt_cache_conformance import __version__, corpus, live, report, runner

TRACKS = ("detect", "transform", "add", "account", "agent")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="pcc", description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="Run adapters over the corpus. No network, no key")
    run.add_argument("--systems", required=True, help="TOML file listing the systems to run")
    run.add_argument("--out", required=True, help="Folder for receipts.jsonl and the reports")
    run.add_argument("--only", help="Run one system by name")
    run.add_argument("--cases", help="A folder of cases, or heldout-1, in place of the main corpus")
    run.add_argument("--track", action="append", choices=TRACKS, help="Default: all")
    run.add_argument("--parallel", type=int, default=4)

    rep = sub.add_parser("report", help="Rebuild every table from receipts.jsonl")
    rep.add_argument("receipts")
    rep.add_argument("--out", help="Folder. Default: the receipts' own")
    rep.add_argument("--check", action="store_true", help="Fail if the files on disk differ")

    val = sub.add_parser("validate", help="Check the corpus, or a folder of new cases")
    val.add_argument("folder", nargs="?")

    listing = sub.add_parser("list", help="List the cases")
    listing.add_argument("--json", action="store_true")

    paid = sub.add_parser(
        "live", help="Costs money. Send cases to the provider and compare with the simulator"
    )
    paid.add_argument("--case", action="append", required=True, help="A case ID. Repeatable")
    paid.add_argument("--limit-usd", required=True, type=Decimal, help="Hard spending limit")
    paid.add_argument("--out", required=True, help="Receipt file, .jsonl. Must not exist")
    paid.add_argument("--yes", action="store_true", help="Confirm that this may spend money")
    paid.add_argument("--base-url", help="A stand-in server. Its receipts are labelled LOCAL")

    args = parser.parse_args(argv)
    if args.command == "live":
        return _live(args)
    if args.command == "validate":
        folder = _case_folder(args.folder)
        problems = corpus.validate(folder)
        print("\n".join(problems) or f"{len(corpus.load(folder))} cases, no problems")
        return 1 if problems else 0
    if args.command == "list":
        cases = corpus.load(raw=True)
        if args.json:
            print(json.dumps(cases, indent=1))
        for c in [] if args.json else cases:
            print(f"{c['id']}  {c['health']:<9}  {c['title']}")
        return 0
    if args.command == "report":
        rows = report.read(args.receipts)
        folder = Path(args.out or Path(args.receipts).parent)
        return report.write(rows, folder, check=args.check)
    return _run(args)


def _run(args: argparse.Namespace) -> int:
    base = Path(args.systems).resolve().parent
    with open(args.systems, "rb") as handle:
        systems: list[dict[str, Any]] = tomllib.load(handle)["system"]
    for system in systems:  # paths in the file are relative to the file
        for key in ("command", "app_python"):
            value = system.get(key)
            if isinstance(value, str):
                system[key] = _resolve(base, value)
            elif value:
                system[key] = [_resolve(base, v) for v in value]
    if args.only:
        systems = [s for s in systems if s["name"] == args.only]
    folder = _case_folder(args.cases)
    problems = corpus.validate(folder)
    if problems or not systems:
        print("\n".join(problems) or "no systems to run")
        return 2
    cases = corpus.load(folder)
    label = f"v{corpus.VERSION}" if folder is None else folder.name
    tracks = set(args.track or (TRACKS if folder is None else TRACKS[:3]))
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    with open(out / "receipts.jsonl", "w", encoding="utf-8") as handle_out:
        for row in runner.run(systems, cases, tracks, args.parallel, label):
            handle_out.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
            handle_out.flush()
            rows.append(row)
    if not any(r["type"] == "result" for r in rows):
        print("nothing ran")
        return 3
    report.write(rows, out)
    print((out / "scorecard.md").read_text())
    return 2 if any(r["type"] == "excluded" for r in rows) else 0


def _live(args: argparse.Namespace) -> int:
    """Exit 0: every answered call matched the simulator. 1: some did not. 2: refused. 3: none ran."""
    known = {c["id"]: c for c in [*corpus.load(), *corpus.load(corpus.HERE / "heldout-1")]}
    unknown = [c for c in args.case if c not in known]
    cases = [known[c] for c in args.case if c in known]
    providers = {c["provider"] for c in cases if c["provider"] in live.ENDPOINTS}
    missing = [e for p in sorted(providers) if not os.environ.get(e := live.ENDPOINTS[p][2])]
    problem = (
        f"unknown cases: {', '.join(unknown)}" if unknown
        else "the limit must be above zero" if args.limit_usd <= 0
        else f"set {', '.join(missing)}" if missing
        else f"{args.out} already exists" if Path(args.out).exists()
        else "" if args.yes
        else f"This may spend up to ${args.limit_usd}. Add --yes to confirm"
    )  # fmt: skip
    if problem:
        print(problem)
        return 2
    calls = []
    with open(args.out, "x", encoding="utf-8") as handle:
        for row in live.run(cases, args.limit_usd, args.base_url):
            handle.write(json.dumps(row) + "\n")
            handle.flush()
            print(json.dumps(row))
            if row["type"] == "live_call" and row["agrees"] is not None:
                calls.append(row["agrees"])
    print(f"{sum(calls)} of {len(calls)} calls behaved as the simulator predicted")
    return 3 if not calls else 0 if all(calls) else 1


def _case_folder(name: str | None) -> Path | None:
    if name is None:
        return None
    built_in = corpus.HERE / name
    return built_in if built_in.is_dir() else Path(name)


def _resolve(base: Path, value: str) -> str:
    if value == "python":
        return sys.executable
    return str(base / value) if value.startswith(("./", "../")) else value


if __name__ == "__main__":
    raise SystemExit(main())
