"""What one small habit costs over a long agent session. SIMULATED from published rules.

    python experiments/append-only/run.py            # prints the tables, writes results.json

Each session is written as request bodies and priced by `ctxcache test`, the same command
you would run on your own agent.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

HERE = Path(__file__).parent
CLAUDE, GPT = "claude-sonnet-5-6", "gpt-5.4"
MARK = {"cache_control": {"type": "ephemeral"}}
WORDS = (
    "check the ledger entry against the bank line and note any difference found in the row ".split()
)


def words(count: int, seed: int) -> str:
    """Text that differs by seed, so that no two turns look alike."""
    return f"[{seed}] " + " ".join(
        WORDS[(seed * 7 + i * (seed % 5 + 1)) % len(WORDS)] for i in range(count)
    )


SYSTEM = words(2400, 1)


def clock(turn: int) -> str:
    return f"Current time: 2026-12-27T10:{turn // 2 % 60:02d}:{turn * 7 % 60:02d}.{turn * 7919 % 1000:03d}Z"


def session(model: str, turns: int, habit: str) -> list[dict[str, Any]]:
    """One conversation: each turn adds a tool-sized message and a short answer."""
    claude = model == CLAUDE
    rows = []
    for now in range(turns):
        messages: list[dict[str, Any]] = []
        for turn in range(now + 1):
            newest = turn == now
            blocks: list[dict[str, Any]] = [{"type": "text", "text": words(300, 100 + turn)}]
            keep_clock = habit == "kept in history" or (newest and habit.startswith("newest"))
            if keep_clock:
                blocks.append({"type": "text", "text": clock(turn)})
            if habit == "reminder removed" and newest:
                blocks.append({"type": "text", "text": "Remember: answer in JSON."})
            if claude and newest and "automatic" not in habit:
                at = 0 if habit == "newest, marker before it" else -1
                blocks[at] = {**blocks[at], **MARK}
            messages.append({"role": "user", "content": blocks})
            if not newest:
                messages.append({"role": "assistant", "content": words(40, 500 + turn)})
        system = f"{clock(now)}\n{SYSTEM}" if habit == "top of system prompt" else SYSTEM
        body: dict[str, Any] = {"model": model, "messages": messages}
        if claude:
            body["system"] = [{"type": "text", "text": system, **MARK}]
            if "automatic" in habit:  # one marker for the whole request, placed by the provider
                body = {**body, **MARK, "system": system}
        else:
            body["messages"] = [{"role": "system", "content": system}, *messages]
        rows.append({"at": now * 30.0, "ready": now * 30.0 + 3, "request": body})
    return rows


def parallel(agents: int, together: bool) -> list[dict[str, Any]]:
    """Sub-agents that share a long prompt and each get their own task."""
    rows = []
    for n in range(agents):
        at = 0.0 if together or n == 0 else 4.0
        body = {
            "model": CLAUDE,
            "system": [{"type": "text", "text": words(9000, 1), **MARK}],
            "messages": [{"role": "user", "content": f"Task {n}: {words(30, 900 + n)}"}],
        }
        rows.append({"at": at, "ready": at + 3, "request": body})
    return rows


def pauses(minutes: float, ttl: str) -> list[dict[str, Any]]:
    """Twelve turns with a person who answers after `minutes`."""
    rows = session(CLAUDE, 12, "none")
    for n, row in enumerate(rows):
        row["at"], row["ready"] = n * minutes * 60, n * minutes * 60 + 3
        if ttl == "1h":
            text = json.dumps(row["request"]).replace('"ephemeral"', '"ephemeral", "ttl": "1h"')
            row["request"] = json.loads(text)
    return rows


def price(rows: list[dict[str, Any]]) -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as folder:
        log = Path(folder) / "session.jsonl"
        log.write_text("\n".join(map(json.dumps, rows)))
        done = subprocess.run(
            [sys.executable, "-m", "ctxcache.cli", "test", "--json", str(log)],
            capture_output=True, text=True,
        )  # fmt: skip
    model = json.loads(done.stdout)["models"][0]
    return {"cost": round(model["cost_index"], 1), "hits": model["hits"], "exit": done.returncode}


def main() -> None:
    habits = ["none", "top of system prompt", "newest, not kept", "newest, not kept, automatic caching",
              "newest, marker before it",
              "kept in history", "reminder removed"]  # fmt: skip
    out: dict[str, Any] = {"label": "SIMULATED", "clock": {}, "parallel": {}, "pauses": {}}
    for model, some in (
        (CLAUDE, habits),
        (GPT, [h for h in habits if "marker" not in h and "automatic" not in h]),
    ):
        for habit in some:
            out["clock"][f"{model} | {habit}"] = {
                turns: price(session(model, turns, habit)) for turns in (5, 10, 20, 40)
            }
    for agents in (2, 4, 8, 16):
        out["parallel"][agents] = {
            "together": price(parallel(agents, True)), "one first": price(parallel(agents, False)),
        }  # fmt: skip
    for minutes in (1, 4, 6, 20, 50, 70):
        out["pauses"][minutes] = {ttl: price(pauses(minutes, ttl)) for ttl in ("5m", "1h")}
    (HERE / "results.json").write_text(json.dumps(out, indent=1) + "\n")
    for name, table in out.items():
        if isinstance(table, dict):
            print(f"\n{name}")
            for key, row in table.items():
                print(f"  {key!s:<46}", {k: v["cost"] for k, v in row.items()})


if __name__ == "__main__":
    main()
