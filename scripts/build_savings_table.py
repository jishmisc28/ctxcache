#!/usr/bin/env python3
"""Generate the ctxcache README savings table directly from bench/live/*.json.

No numbers are hand-typed: every cost, per-1,000-calls figure, and percentage
is computed from the tracked JSON receipts under bench/live/.
"""

from __future__ import annotations

import json
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIVE = ROOT / "bench" / "live"
REPO_BLOB = "https://github.com/jishmisc28/ctxcache/blob/main/bench/live"


def pct_saved(before: Decimal, after: Decimal) -> str:
    if before <= 0:
        return "0.0%"
    pct = ((before - after) / before) * Decimal("100")
    return f"{pct.quantize(Decimal('0.1'), rounding=ROUND_HALF_UP)}%"


def per_1k(cost: Decimal, calls: int) -> str:
    v = (cost / Decimal(calls)) * Decimal("1000")
    return f"${v.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)}"


def build_rows() -> list[tuple[str, str, str, str, str, str, str, str]]:
    rows: list[tuple[str, str, str, str, str, str, str, str]] = []

    # 1. Haiku 5.5 (2026-11-30-haiku-claude-code.json)
    haiku_file = "2026-11-30-haiku-claude-code.json"
    hd = json.loads((LIVE / haiku_file).read_text())
    h_before = Decimal(hd["calls"][0]["usd"])
    h_after = Decimal(hd["calls"][1]["usd"])
    rows.append(
        (
            "Claude Haiku 5.5",
            "1 pair",
            "Clock moved out of system prompt (`optimize`)",
            f"${h_before}",
            f"${h_after}",
            f"{per_1k(h_before, 1)} -> {per_1k(h_after, 1)}",
            pct_saved(h_before, h_after),
            f"[{haiku_file}]({REPO_BLOB}/{haiku_file})",
        )
    )

    # 2. Sonnet 5.5, Opus 5.5, Fable 5.2 (2026-12-01-claude-models.json)
    cm_file = "2026-12-01-claude-models.json"
    cm = json.loads((LIVE / cm_file).read_text())
    labels = {
        "claude-sonnet-5-5": "Claude Sonnet 5.5",
        "claude-opus-5-5": "Claude Opus 5.5",
        "claude-fable-5-2": "Claude Fable 5.2",
    }
    by_model: dict[str, dict[str, Decimal]] = {}
    for c in cm["calls"]:
        by_model.setdefault(c["model"], {})[c["call"]] = Decimal(c["usd"])
    for model_id, label in labels.items():
        m_calls = by_model[model_id]
        before = m_calls["safe-new-clock"]
        after = m_calls["optimize-same-clock"]
        rows.append(
            (
                label,
                "1 pair",
                "Clock moved out of system prompt (`optimize`)",
                f"${before}",
                f"${after}",
                f"{per_1k(before, 1)} -> {per_1k(after, 1)}",
                pct_saved(before, after),
                f"[{cm_file}]({REPO_BLOB}/{cm_file})",
            )
        )

    # 3. Bedrock Nova Pro 10-turn session (2026-12-05-nova-pro-10turn.json)
    np_file = "2026-12-05-nova-pro-10turn.json"
    np = json.loads((LIVE / np_file).read_text())
    turns = int(np["turns"])
    n_before = Decimal(np["without_wrap"]["total_usd"])
    n_after = Decimal(np["with_wrap"]["total_usd"])
    rows.append(
        (
            "Amazon Nova Pro (Bedrock)",
            f"{turns} turns",
            'Same clock-in-system session: no wrap vs `ctxcache.wrap(..., mode="optimize")`',
            f"${n_before}",
            f"${n_after}",
            f"{per_1k(n_before, turns)} -> {per_1k(n_after, turns)}",
            pct_saved(n_before, n_after),
            f"[{np_file}]({REPO_BLOB}/{np_file})",
        )
    )

    return rows


def render_markdown() -> str:
    lines = [
        "| Model | Turns | Setup | Cost before | Cost after | Cost / 1,000 calls | Saved % | Receipt |",
        "|---|---|---|---:|---:|---:|---:|---|",
    ]
    for model, turns, setup, before, after, p1k, saved, receipt in build_rows():
        lines.append(
            f"| {model} | {turns} | {setup} | {before} | {after} | {p1k} | {saved} | {receipt} |"
        )
    lines.append("")
    lines.append(
        '*Every number is computed directly from tracked JSON receipts in `bench/live/`. Claude rows are single-pair calls with Claude Code `cache_control` already active (isolating timestamp relocation); Amazon Nova Pro is a 10-turn live Bedrock Converse session comparing identical calls without `ctxcache.wrap` vs with `ctxcache.wrap(..., mode="optimize")`. These numbers do not cover static prompts that already hit cache or models without prompt caching.*'
    )
    return "\n".join(lines)


if __name__ == "__main__":
    print(render_markdown())
