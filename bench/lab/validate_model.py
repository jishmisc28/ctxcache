"""Does the simulator predict what the provider did? Hit or miss, call by call.

It rebuilds every request in the live receipts, runs it through the cache model, and
compares "some of the prompt was read from cache" with what the provider reported.

    python bench/lab/validate_model.py bench/receipts/live/*.jsonl
"""

from __future__ import annotations

import json
import sys
import tempfile
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from ctxcache.lab.live import Job, _turns
from ctxcache.lab.provider_model import ProviderCacheModel
from ctxcache.lab.workloads import build_request
from ctxcache.ledger import Ledger
from ctxcache.trace import TraceRecorder
from ctxcache.wrapper import WrappedClientProxy


def predict(job: Job, calls: int, run_id: str) -> list[bool]:
    model = ProviderCacheModel("anthropic", job.model)
    seen: list[bool] = []

    class Client:
        def create(self, **request: Any) -> SimpleNamespace:
            result = model.call(request, float(len(seen)))
            seen.append(result.read > 0)
            return SimpleNamespace(usage=model.usage(result, 1))

    with tempfile.TemporaryDirectory() as tmp:
        client: Any = Client()
        extra: dict[str, Any] = {}
        if job.arm in ("safe", "optimize"):
            client = WrappedClientProxy(
                client,
                mode=job.arm,  # type: ignore[arg-type]
                provider="anthropic",
                recorder=TraceRecorder(tmp),
                ledger=Ledger(Path(tmp) / "ledger.sqlite"),
            )
            extra = {"session_id": "s"}
        for turn, _, _ in _turns(job, calls, run_id):
            # The command line tool marks the system prompt itself, in every arm.
            request = build_request(
                "anthropic",
                job.model,
                turn,
                native_caching=True,
                clock_moved=job.arm == "hand_fixed",
            )
            client.create(**request, **extra)
    return seen


def main(paths: list[str]) -> None:
    rows = [json.loads(line) for path in paths for line in open(path, encoding="utf-8")]
    sessions: dict[tuple[str, Job], list[dict[str, Any]]] = {}
    for row in rows:
        if "error" not in row:
            job = Job(row["model"], row["workload"], row["arm"], row["repetition"])
            sessions.setdefault((row["run"], job), []).append(row)
    table: Counter[tuple[bool, bool]] = Counter()
    for (run_id, job), calls in sessions.items():
        for row, hit in zip(calls, predict(job, len(calls), run_id), strict=True):
            table[hit, row["read_tokens"] > 0] += 1
            if hit != (row["read_tokens"] > 0):
                print("disagrees:", job, "call", row["call"])
    agree = table[True, True] + table[False, False]
    print(f"{agree} of {sum(table.values())} calls agree")
    print(
        f"hit predicted and seen {table[True, True]}, miss predicted and seen {table[False, False]}"
    )


if __name__ == "__main__":
    main(sys.argv[1:])
