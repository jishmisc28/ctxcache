"""Time to first token on a real model with a real prefix cache, on this machine.

llama.cpp keeps the attention state of the previous prompt and reuses the longest
matching prefix. That is the same principle a provider cache works on, so it shows
in real milliseconds what a clock at the top of a prompt costs. It says nothing
about any provider's prices, hit rates, or absolute latency.

    pip install llama-cpp-python
    python bench/lab/local_engine.py --gguf MODEL.gguf --out receipts.jsonl
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import random
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from ctxcache.lab.workloads import RULE, Message, Turn, _clock, build_request, prose
from ctxcache.ledger import Ledger
from ctxcache.trace import TraceRecorder
from ctxcache.wrapper import WrappedClientProxy

ARMS = ("plain", "optimize", "hand_fixed")
WORKLOADS = ("static_prefix", "clock_first_line")


class Engine:
    """Chat-shaped client around one llama.cpp context."""

    def __init__(self, gguf: str, threads: int):
        from llama_cpp import Llama

        self.llm = Llama(gguf, n_ctx=4096, n_threads=threads, verbose=False, seed=0)

    def create(self, **request: Any) -> SimpleNamespace:
        before = list(self.llm._input_ids)
        started = time.perf_counter()
        first = None
        for _ in self.llm.create_chat_completion(
            messages=request["messages"], max_tokens=4, temperature=0, stream=True
        ):
            first = first or time.perf_counter()  # The role chunk follows the first token.
        after = list(self.llm._input_ids)
        shared = 0
        for old, new in zip(before, after, strict=False):
            if old != new:
                break
            shared += 1
        assert first is not None
        usage = {
            "prompt_tokens": len(after),
            "completion_tokens": 0,
            "prompt_tokens_details": {"cached_tokens": shared},
        }
        return SimpleNamespace(usage=usage, ttft_ms=(first - started) * 1000)


def turns(workload: str, repetition: int, calls: int) -> list[Turn]:
    rng = random.Random(f"engine:{workload}:{repetition}")
    system = f"You are a finance operations assistant.\n{RULE}\n{prose(rng, 1000)}"
    base = rng.randint(0, 10**9)
    out = []
    for i in range(calls):
        clock = _clock(random.Random(base), i) if workload == "clock_first_line" else None
        out.append(
            Turn(system, (Message("user", f"Question {i}: {prose(rng, 25)}", clock),), (), clock)
        )
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gguf", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--repetitions", type=int, default=6)
    parser.add_argument("--calls", type=int, default=6)
    parser.add_argument("--threads", type=int, default=4)
    args = parser.parse_args()
    engine = Engine(args.gguf, args.threads)
    with open(args.gguf, "rb") as handle:
        digest = hashlib.file_digest(handle, "sha256").hexdigest()
    host = {"machine": platform.machine(), "threads": args.threads, "system": platform.system()}
    plan = [(w, a, r) for w in WORKLOADS for a in ARMS for r in range(args.repetitions)]
    random.Random(1).shuffle(plan)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp, open(args.out, "a", encoding="utf-8") as out:
        for workload, arm, repetition in plan:
            engine.llm.reset()  # Every session starts cold.
            engine.llm.input_ids[:] = 0
            client: Any = engine
            if arm == "optimize":
                client = WrappedClientProxy(
                    engine,
                    mode="optimize",
                    provider="openai",
                    recorder=TraceRecorder(tmp),
                    ledger=Ledger(Path(tmp) / "ledger.sqlite"),
                )
            for index, turn in enumerate(turns(workload, repetition, args.calls)):
                request = build_request(
                    "openai", "local", turn, native_caching=False, clock_moved=arm == "hand_fixed"
                )
                started = time.perf_counter()
                extra = {"session_id": f"{workload}-{repetition}"} if arm == "optimize" else {}
                answer = client.create(**request, **extra)
                row = {
                    "evidence": "LOCAL_ENGINE",
                    "engine": "llama.cpp",
                    "model_file": Path(args.gguf).name,
                    "model_sha256": digest,
                    "host": host,
                    "workload": workload,
                    "arm": arm,
                    "repetition": repetition,
                    "call": index + 1,
                    "input_tokens": answer.usage["prompt_tokens"],
                    "read_tokens": answer.usage["prompt_tokens_details"]["cached_tokens"],
                    "ttft_ms": round(answer.ttft_ms, 2),
                    "wall_ms": round((time.perf_counter() - started) * 1000, 2),
                }
                out.write(json.dumps(row, sort_keys=True) + "\n")
                out.flush()


if __name__ == "__main__":
    main()
