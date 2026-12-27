"""Time CtxCache adds to a call, in this process, without any network."""

from __future__ import annotations

import platform
import random
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import ctxcache
from ctxcache.lab.stats import percentile
from ctxcache.lab.workloads import prose
from ctxcache.ledger import Ledger
from ctxcache.trace import TraceRecorder
from ctxcache.wrapper import WrappedClientProxy

SIZES = (1_000, 10_000, 50_000, 200_000)
MODES: tuple[ctxcache.Mode, ...] = ("observe", "safe", "optimize")


class _Instant:
    def create(self, **_: Any) -> SimpleNamespace:
        return SimpleNamespace(usage={"input_tokens": 1, "output_tokens": 1})


def measure(iterations: int = 150, seed: int = 3) -> list[dict[str, Any]]:
    """Full cost of a wrapped call: request rewrite, ledger write, and trace write."""
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        for size in SIZES:
            rng = random.Random(seed)
            per_message = max(50, size // 40)
            messages = [
                {"role": "user" if i % 2 == 0 else "assistant", "content": prose(rng, per_message)}
                for i in range(39)
            ]
            request = {
                "model": "claude-sonnet-5-6",
                "system": f"Current time: 2026-01-01T00:00:00Z\n{prose(rng, per_message)}",
                "messages": messages,
            }
            for mode in MODES:
                client = WrappedClientProxy(
                    _Instant(),
                    mode=mode,
                    provider="anthropic",
                    recorder=TraceRecorder(Path(tmp) / "traces"),
                    ledger=Ledger(Path(tmp) / f"{mode}-{size}.sqlite"),
                )
                times = []
                for i in range(iterations + 10):
                    started = time.perf_counter()
                    client.create(session_id="s", **request)
                    if i >= 10:  # warm-up
                        times.append((time.perf_counter() - started) * 1000)
                rows.append(
                    {
                        "evidence": "LOCAL_TIMING",
                        "python": sys.version.split()[0],
                        "machine": platform.machine(),
                        "mode": mode,
                        "prompt_tokens": size,
                        "iterations": iterations,
                        "p50_ms": round(percentile(times, 50), 3),
                        "p95_ms": round(percentile(times, 95), 3),
                        "p99_ms": round(percentile(times, 99), 3),
                        "calls_per_second": round(1000 * len(times) / sum(times), 1),
                    }
                )
    return rows
