"""Write the tables of docs/REAL_AGENTS.md from the receipts and the independent labels.

usage: python scripts/build_real_agents.py [--check]
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
PAGE = ROOT / "docs/REAL_AGENTS.md"
RESULTS = ROOT / "realworld/results/2026-12-27/results.json"
NAMES = {
    "no_breakpoints": "caching_not_requested",
    "marker_misplaced": "caching_not_requested",
    "system_changed": "system_prompt_changes",
    "other_prompt": "same_conversation_other_prompt",
    "tools_changed": "tools_change",
    "compaction": "history_rewritten",
}
WORDS = {
    "caching_not_requested": "asks for no caching",
    "history_rewritten": "rewrites its history",
    "system_prompt_changes": "changes its system prompt",
    "same_conversation_other_prompt": "sends the conversation again under another prompt",
    "idle_expiry": "entry expired in a pause",
    "parallel_start": "sub-agents start together",
    "too_short": "too short to cache",
}


def main_model(row):
    return max(row["result"]["models"], key=lambda m: m["calls"])


def causes(model):
    """Causes the tool reports: findings, and waste worth 1 point or more."""
    found = [f["cause"] for f in model["findings"]]
    found += [p["reason"] for p in model["parts"]
              if (p["avoidable"] or p["reason"] == "compaction") and p["cost"] >= 1.0]  # fmt: skip
    if model["verdict"] == "too_short":
        found.append("too_short")
    skip = ("unread_writes",)
    return {NAMES.get(c, c) for c in found if c not in skip}


def tables() -> str:
    rows = json.loads(RESULTS.read_text())["agents"]
    labels = {r["session"]: r for r in json.loads((ROOT / "realworld/labels.json").read_text())}
    out = [
        "| Agent | Version | Calls | Input cost | Waste | What the test found | Cost with the tested fix |",
        "|---|---|---:|---:|---:|---|---:|",
    ]
    compare = ["| Session | The test says | The independent reader says | |", "|---|---|---|---|"]
    agree = 0
    for row in rows:
        m = main_model(row)
        name = row["agent"] + ("-cache" if row["caching_option"] else "")
        found = causes(m)
        text = ", ".join(sorted(WORDS.get(c, c) for c in found)) or "nothing"
        fixed = [f["after"] for f in m["fixes"] if f["helps"]]
        shown = row["agent"] + (", caching option on" if row["caching_option"] else "")
        out.append(
            f"| {shown} | {row['version']} | {m['calls']} | {m['cost_index']:.0f} | "
            f"{m['waste']:.0f} | {text} | {f'{fixed[-1]:.0f}' if fixed else ''} |"
        )
        label = labels[name]
        theirs = {label["label"], *label["more_labels"]} - {"healthy"}
        same = found == theirs
        agree += same
        said = ", ".join(sorted(WORDS.get(c, c) for c in theirs)) or "nothing"
        compare.append(f"| {name} | {text} | {said} | {'same' if same else 'differs'} |")
    head = f"Same causes in {agree} of {len(rows)} sessions."
    return "\n".join(out) + "\n<!-- split -->\n" + head + "\n\n" + "\n".join(compare)


def main() -> int:
    results, comparison = tables().split("\n<!-- split -->\n")
    page = PAGE.read_text()
    for name, text in (("results", results), ("comparison", comparison)):
        page = re.sub(
            rf"(<!-- {name}:start -->\n).*?(\n<!-- {name}:end -->)",
            lambda m, text=text: m[1] + text + m[2],
            page,
            flags=re.DOTALL,
        )
    if "--check" in sys.argv:
        return int(page != PAGE.read_text())
    PAGE.write_text(page)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
