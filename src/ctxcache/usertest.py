"""``ctxcache test`` and ``ctxcache verify``: check your own prompts, with no key."""

from __future__ import annotations

import argparse
import importlib
import json
import os
import subprocess
import sys
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

from ctxcache.cost_split import PARTS
from ctxcache.diagnosis import CAUSES, UNFIXABLE, VERDICTS, ModelReport, diagnose
from ctxcache.integrity import Verdict, check_sequence, worst
from ctxcache.recorder import RecordedCall, RecordingServer, gemini_request, read_script
from ctxcache.volatile_text import VOLATILE_PATTERN

EXIT = """exit codes:
  0  the cache works, or a miss is expected (prompt too short, entry expired)
  1  something breaks the cache, or the waste is above --max-waste. With --max-waste
     also when a step of --script was not used
  2  the command failed, or the input could not be read
  3  nothing to judge: no calls, or no call with an earlier one to compare
  4  the model is not in the price table, so caching is unknown"""

CONTENT = {
    "identical": "the request is unchanged",
    "annotation": "only cache settings change. The model is given the same content",
    "normalised": "same content. Only its order or JSON layout changes",
    "review": "the same words reach the model, but some move out of the system prompt",
    "unknown": "a field this check does not understand changes",
    "unsafe": "content is lost or changed. Do not use this",
}


def add_parsers(subparsers: Any) -> None:
    raw = argparse.RawDescriptionHelpFormatter
    test = subparsers.add_parser(
        "test",
        help="Find out whether your prompt cache works. No key, no code changes",
        formatter_class=raw,
        description=(
            "Test your own application, recorded requests, or a function that builds a request.\n\n"
            "  ctxcache test -- python my_agent.py      run it against a local stand-in\n"
            "  ctxcache test -- node my_agent.js        any language with an official SDK\n"
            "  ctxcache test requests.jsonl             one JSON request body per line\n"
            "  ctxcache test my_module:build_request    called three times\n\n"
            "Nothing is sent to a provider. Your API keys are hidden from the command."
        ),
        epilog=EXIT,
    )
    test.add_argument("target", nargs="?", help="A .jsonl file or module:function")
    test.add_argument("--provider", choices=("anthropic", "openai", "gemini", "bedrock"),
                      help="Provider of recorded requests, when it cannot be told")  # fmt: skip
    test.add_argument("--model", help="Judge the requests as if sent to this model")
    test.add_argument("--runs", type=int, default=1, metavar="N",
                      help="Run the command N times, to catch changes between runs")  # fmt: skip
    test.add_argument("--call-tools", action="store_true",
                      help="Answer the first question with a call to your first tool, so an agent "
                      "loop runs. Your tool code WILL execute, with placeholder arguments")  # fmt: skip
    test.add_argument("--script", metavar="FILE",
                      help="JSON list of the replies to give: tools to call and text to say, so a "
                      "whole agent session runs. Your tool code WILL execute")  # fmt: skip
    test.add_argument("--show-text", action="store_true",
                      help="Show up to 60 characters of the text that changed")  # fmt: skip
    test.add_argument("--save", metavar="FILE",
                      help="Write the full recorded requests, prompts included, to FILE")  # fmt: skip
    test.add_argument("--max-waste", type=float, metavar="PERCENT",
                      help="For CI: fail when more than this share of the input cost could "
                      "have been avoided")  # fmt: skip
    test.add_argument("--json", action="store_true", help="Print the result as JSON")

    verify = subparsers.add_parser(
        "verify",
        help="Check that a caching tool did not change your request",
        formatter_class=raw,
        description=(
            "Compare requests recorded without and with a caching tool, any tool.\n\n"
            "  ctxcache test --save before.jsonl -- python my_app.py\n"
            "  ctxcache test --save after.jsonl  -- python my_app_with_middleware.py\n"
            "  ctxcache verify before.jsonl after.jsonl"
        ),
        epilog=(
            "exit codes:\n  0  the model is given the same content\n"
            "  1  content was lost or changed\n  2  the files could not be read\n"
            "  4  text moved, or a field is unknown: a person should look"
        ),
    )
    verify.add_argument("before")
    verify.add_argument("after")
    verify.add_argument("--json", action="store_true", help="Print the result as JSON")


# --- reading requests ---------------------------------------------------------------


def guess_provider(request: dict[str, Any]) -> str:
    model = str(request.get("model") or request.get("modelId") or "").lower()
    if "modelId" in request or "toolConfig" in request or "inferenceConfig" in request:
        return "bedrock"
    if "contents" in request or model.startswith("gemini"):
        return "gemini"
    if "claude" in model:
        return "anthropic"
    return "openai"


def read_requests(
    path: str, provider: str | None = None, model: str | None = None
) -> list[RecordedCall]:
    """Requests from a JSON Lines file. Each line is a body, or ``{"request": body, ...}``."""
    calls: list[RecordedCall] = []
    with open(path, encoding="utf-8") as handle:
        for number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                item = json.loads(line)
            except ValueError as error:
                raise ValueError(f"{path}, line {number}: not JSON ({error})") from None
            if not isinstance(item, dict):
                raise ValueError(f"{path}, line {number}: expected a JSON object")
            outer = item if isinstance(item.get("request"), dict) else {}
            calls.append(
                _as_call(
                    outer.get("request", item),
                    provider or outer.get("provider"),
                    model or outer.get("model"),
                    float(outer.get("at", len(calls))),
                    outer.get("ready"),
                    f"{path}, line {number}",
                )
            )
    return calls


def _as_call(
    request: dict[str, Any], provider: str | None, model: str | None, at: float,
    ready: float | None, source: str,
) -> RecordedCall:  # fmt: skip
    if not any(k in request for k in ("messages", "input", "contents", "instructions")):
        raise ValueError(f"{source}: no messages, input, or contents in this request")
    provider = provider or guess_provider(request)
    name = str(model or request.get("model") or request.get("modelId") or "unknown")
    name = name.split("/", 1)[1] if name.startswith((f"{provider}/", "models/")) else name
    if provider == "gemini" and "config" not in request:
        request = gemini_request(name, {k: v for k, v in request.items() if k != "model"})
    key = "modelId" if provider == "bedrock" else "model"
    return RecordedCall(provider, name, {**request, key: name}, at, ready)


def _from_function(spec: str, provider: str | None, model: str | None) -> list[RecordedCall]:
    module_name, _, attribute = spec.partition(":")
    if "" not in sys.path:
        sys.path.insert(0, "")
    function = importlib.import_module(module_name)
    for part in attribute.split("."):
        function = getattr(function, part)
    calls = []
    for index in range(3):
        if index:
            time.sleep(1.05)  # so a clock in the prompt has moved on
        request = function()  # type: ignore[operator]
        if not isinstance(request, dict):
            raise ValueError(f"{spec} returned {type(request).__name__}, expected a request dict")
        plain = json.loads(json.dumps(request, default=_dump))
        calls.append(_as_call(plain, provider, model, time.time(), None, spec))
    return calls


def _dump(value: Any) -> Any:
    dump = getattr(value, "model_dump", None)
    return dump(exclude_none=True) if callable(dump) else str(value)


def save(calls: list[RecordedCall], path: str) -> None:
    # Full prompts: readable by their owner only.
    private = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with open(private, "w", encoding="utf-8") as handle:
        for c in calls:
            row = {"provider": c.provider, "model": c.model, "at": c.at, "ready": c.ready,
                   "request": c.request}  # fmt: skip
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


# --- test ---------------------------------------------------------------------------


def cmd_test(args: argparse.Namespace) -> int:
    command = list(args.rest)
    target = args.target
    unsupported: list[str] = []
    steps = (0, 0)
    unused: list[str] = []
    failed = 0
    if target and target.endswith((".jsonl", ".json")) and not command:
        try:
            calls = read_requests(target, args.provider, args.model)
        except (OSError, ValueError) as error:
            return _fail(str(error), args.json)
    elif target and ":" in target and not command and not Path(target).exists():
        try:
            calls = _from_function(target, args.provider, args.model)
        except Exception as error:  # the user's own code
            return _fail(f"{target}: {type(error).__name__}: {error}", args.json)
    elif command and not target:
        try:
            script = read_script(args.script) if args.script else None
        except (OSError, ValueError, TypeError) as error:
            return _fail(str(error), args.json)
        with RecordingServer(call_tools=args.call_tools, script=script) as server:
            for _ in range(max(1, args.runs)):
                try:
                    # The command's own output goes to stderr, so --json stays readable.
                    done = subprocess.run(command, env=server.environment(), stdout=sys.stderr)
                except OSError as error:
                    return _fail(f"could not run {command[0]}: {error}", args.json)
                failed = failed or done.returncode
            calls = server.recording.calls
            unsupported = sorted(set(server.recording.unsupported))
            steps = (server.steps_total - server.steps_left, server.steps_total)
            unused = server.steps_unused
        if args.model:
            for call in calls:
                call.model = args.model
                call.request["modelId" if call.provider == "bedrock" else "model"] = args.model
    else:
        return _fail("give a command after --, a .jsonl file, or module:function", args.json)

    if args.save and calls:
        save(calls, args.save)
    reports = diagnose(calls, show_text=args.show_text)
    code = _exit_code(reports, failed)
    too_much = []
    for r in reports:
        share = 100 * r.waste / r.cost_index if r.cost_index else 0.0
        if args.max_waste is not None and share > args.max_waste:
            too_much.append(f"{r.model}: {share:.0f}% of the input cost is waste. "
                            f"The limit is {args.max_waste:g}%")  # fmt: skip
    # A script that no longer fits the agent tests a shorter session, and would pass in CI.
    misfit = bool(unused) and args.max_waste is not None
    if (too_much or misfit) and not failed:
        code = 1
    if args.json:
        result = {
            "exit_code": code,
            "calls": len(calls),
            "command_exit": failed,
            "unsupported_paths": unsupported,
            "script_steps": {"used": steps[0], "total": steps[1], "unused": unused},
            "over_the_limit": too_much,
            "models": [r.to_dict() for r in reports],
        }
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return code
    print(render_reports(reports, len(calls)))
    for line in too_much:
        print(f"TOO MUCH WASTE   {line}")
    for path in unsupported:
        print(f"Not checked: {path}. ctxcache test does not serve this API path.")
    if steps[1] and calls:
        print(f"Script: {steps[0]} of {steps[1]} steps were used.")
    for line in unused[:5] if calls else []:
        print(f"  Not used, {line}.")
    if len(unused) > 5 and calls:
        print(f"  And {len(unused) - 5} more.")
    if misfit:
        print("  This fails the check, because --max-waste was given: the session was cut short.")
    if not calls and not failed:
        print(
            "No model call reached the local stand-in. It listens where ANTHROPIC_BASE_URL, "
            "OPENAI_BASE_URL,\nGOOGLE_GEMINI_BASE_URL, and AWS_ENDPOINT_URL_BEDROCK_RUNTIME "
            "point. A client with its address\nwritten in the code will not use them."
        )
    if failed:
        early = "" if calls else ", before any model call. Its own error is above"
        print(f"The command exited with code {failed}{early}.")
    if args.save and calls:
        print(f"Saved {len(calls)} full request(s), prompts included, to {args.save}")
    return code


def _fail(message: str, as_json: bool) -> int:
    print(json.dumps({"exit_code": 2, "error": message}) if as_json else f"ctxcache: {message}")
    return 2


def _exit_code(reports: list[ModelReport], failed: int) -> int:
    verdicts = {r.verdict for r in reports}
    if "broken" in verdicts:
        return 1
    if failed:
        return 2
    if not verdicts or verdicts == {"not_enough"}:
        return 3
    if "unknown" in verdicts:
        return 4
    return 0


def _list(numbers: list[int]) -> str:
    if len(numbers) > 6:
        return f"{len(numbers)} calls, first at {numbers[0]}"
    return f"call{'s' if len(numbers) > 1 else ''} " + ", ".join(map(str, numbers))


def _parts(r: ModelReport) -> list[str]:
    """The cost of the session, one line per reason."""
    if not r.parts or not r.comparable:
        return []
    lines = ["", f"  Input cost {r.cost_index:.0f}, where no caching is 100. It went to:"]
    for p in r.parts:
        if p.cost < 0.5:
            continue
        what = PARTS[p.reason][0] if p.reason in PARTS else CAUSES[p.reason][0]
        where = f"  ({_list(p.calls)})" if p.avoidable or p.reason == "compaction" else ""
        lines.append(f"  {p.cost:>5.0f}  {'waste  ' if p.avoidable else '       '}{what}{where}")
    if r.waste >= 0.5:
        lines.append(f"  Waste: {r.waste:.0f} of {r.cost_index:.0f}")
    return lines


def render_reports(reports: list[ModelReport], total: int) -> str:
    lines = [f"ctxcache test: {total} call(s) checked. Nothing was sent to a provider.", ""]
    for r in reports:
        lines.append(f"{VERDICTS[r.verdict]}   {r.provider} {r.model}")
        lines.append(f"  {r.calls} call(s), the longest about {r.prompt_tokens:,} tokens")
        if r.comparable and r.cost_index is not None:
            lines.append(f"  {r.hits} of {r.comparable} repeat call(s) read from the cache")
        for index, f in enumerate(r.findings, start=1):
            lines += ["", f"  {index}. {'Minor: ' if f.minor else ''}{f.meaning}."]
            lines.append(f"     Where  {f.where} ({_list(f.calls)})")
            if f.before is not None:
                lines += [f"     Before {f.before!r}", f"     After  {f.after!r}"]
            lines.append(f"     Cost   about {f.tokens:,} tokens paid for again on each of them")
            lines.append(f"     Fix    {f.advice}.")
        if r.verdict == "too_short":
            lines.append(f"  This model caches nothing under {r.minimum_tokens:,} tokens.")
        if r.verdict == "not_enough":
            lines.append(
                "  No call had an earlier one to reuse. Make a second call, or add --runs 2."
            )
        if r.cost_index is not None and r.comparable:
            lines += _parts(r)
        for n, t in enumerate(t for t in r.fixes if t.helps):
            text = t.change.split("\n")
            lines += ["", f"  {'Then' if n else 'Fix that was tested'}: {text[0]}"]
            lines += [f"      {code}" for code in text[1:]]
            lines.append(f"    Input cost {t.before:.0f} -> {t.after:.0f}. "
                         f"Content check: {CONTENT[t.content]}")  # fmt: skip
        lines += [f"  Tried, and not worth it here: {t.change.splitlines()[0].rstrip(':')} "
                  f"({t.before:.1f} -> {t.after:.1f})" for t in r.fixes if not t.helps]  # fmt: skip
        reached = min([t.after for t in r.fixes if t.helps], default=r.cost_index)
        if r.fix is not None and reached is not None and r.fix.cost_index < reached - 2:
            lines.append("")
            lines.append(
                f'  Tested fix: ctxcache.wrap(client, mode="{r.fix.mode}") '
                f"brings it to {r.fix.cost_index:.0f}"
            )
            lines.append(f"  Content check: {CONTENT[r.fix.content]}")
        elif r.findings and r.cost_index is not None and not any(t.helps for t in r.fixes):
            lines.append(f"  {UNFIXABLE}. The advice above has not been tested.")
        lines += [f"  Note: {n}." for n in r.notes]
        if r.rules:
            lines.append(f"  SIMULATED from {r.rules}. Not a bill.")
        lines.append("")
    return "\n".join(lines).rstrip() + ("\n" if reports else "")


# --- verify -------------------------------------------------------------------------


def cmd_verify(args: argparse.Namespace) -> int:
    try:
        before, after = read_requests(args.before), read_requests(args.after)
    except (OSError, ValueError) as error:
        return _fail(str(error), args.json)
    if not before:
        return _fail(f"{args.before} holds no requests", args.json)
    old, new = [c.request for c in before], [c.request for c in after]
    verdicts = _check(old, new)
    level = worst(verdicts)
    only_values = False
    if level == "unsafe":
        # Two recordings of one app hold two different clocks. Look past the values.
        masked = _check(_mask_values(old), _mask_values(new))
        if worst(masked) != "unsafe":
            verdicts, level, only_values = masked, "review", True
    code = {"unsafe": 1, "review": 4, "unknown": 4}.get(level, 0)
    if args.json:
        rows = [{"call": i, **v.to_dict()} for i, v in enumerate(verdicts, start=1)]
        out = {"exit_code": code, "level": level, "values_differ": only_values, "calls": rows}
        print(json.dumps(out, indent=2))
        return code
    print(render_verdicts(verdicts, len(before), level))
    if only_values:
        print("  Times or IDs have other values in the second recording. Two runs of an app with")
        print("  a clock always differ like this. A tool sending an old time would look the same.")
        print("  To rule that out, fix the clock in your app for both recordings.")
    for name, calls in (("before", before), ("after", after)):
        for r in diagnose(calls):
            if r.cost_index is not None:
                print(f"  {name:<7} {r.model}: input cost {r.cost_index:.0f}, "
                      f"{r.hits} of {r.comparable} repeat calls hit (SIMULATED)")  # fmt: skip
    return code


def _check(old: list[Any], new: list[Any]) -> list[Verdict]:
    """Compare two recordings. A value that an earlier message holds is there to be read."""
    verdicts = check_sequence(old, new)
    for v in verdicts:
        v.changes = [
            replace(c, level="review") if c.kind == "current_value_not_in_newest_input" else c
            for c in v.changes
        ]
    return verdicts


def _mask_values(value: Any) -> Any:
    """The same requests with every time and ID replaced by one fixed word."""
    if isinstance(value, str):
        return VOLATILE_PATTERN.sub("VALUE", value)
    if isinstance(value, list):
        return [_mask_values(v) for v in value]
    if isinstance(value, dict):
        return {k: _mask_values(v) for k, v in value.items()}
    return value


def render_verdicts(verdicts: list[Verdict], total: int, level: str | None = None) -> str:
    level = level or worst(verdicts)
    title = {"unsafe": "CONTENT CHANGED", "review": "LOOK AT THIS", "unknown": "LOOK AT THIS"}
    lines = [f"{title.get(level, 'CONTENT PRESERVED')}   {total} call(s) compared"]
    lines.append(f"  {CONTENT[level][0].upper()}{CONTENT[level][1:]}.")
    grouped: dict[tuple[str, str, str, str], list[int]] = {}
    for index, verdict in enumerate(verdicts, start=1):
        for c in verdict.changes:
            grouped.setdefault((c.level, c.kind, c.where, c.detail), []).append(index)
    for (lvl, kind, where, detail), calls in grouped.items():
        text = f"  [{lvl}] {kind.replace('_', ' ')} in {where} ({_list(calls)})"
        lines.append(text + (f": {detail}" if detail else ""))
    lines.append("  Same content does not promise the same answer: models can react to order.")
    return "\n".join(lines)
