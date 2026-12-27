"""Live benchmark runs with a hard spending limit and a receipt for every call.

Transports:

``claude-cli``  the ``claude -p`` command, signed in however you signed in. No key
                is read. The CLI places its own 1-hour ``cache_control`` markers and
                accepts the system prompt only as a string, so this measures what
                moving a clock does. It cannot measure CtxCache's own markers.
``anthropic``   the Anthropic SDK, when ANTHROPIC_API_KEY is set.
``openai``      the OpenAI SDK, when OPENAI_API_KEY is set.
``gemini``      the google-genai SDK, when GEMINI_API_KEY is set.
``bedrock``     boto3, when AWS credentials are configured.

Receipts hold token counts, times, prices, and hashes of the synthetic prompts.
They never hold a key.
"""

from __future__ import annotations

import concurrent.futures
import hashlib
import json
import os
import random
import re
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from ctxcache.cost import compute_call_cost, get_model_pricing
from ctxcache.lab.provider_model import tokens_of
from ctxcache.lab.workloads import RULE, Message, Turn, build_request, prose
from ctxcache.ledger import Ledger
from ctxcache.trace import TraceRecorder
from ctxcache.wrapper import WrappedClientProxy

# The CLI retries, and bills, a reply that hits its output limit, and some models
# think before a one-word answer. The limit is therefore well above the reply size.
CLI_MAX_OUTPUT = 2000
TRANSPORTS = ("claude-cli", "anthropic", "openai", "gemini", "bedrock")
LIVE_WORKLOADS = ("static_prefix", "clock_first_line", "clock_inside_rule")
LIVE_ARMS = ("native", "safe", "optimize", "hand_fixed")


class BudgetExceededError(RuntimeError):
    """The next call could pass the spending limit."""


class Budget:
    """Reserve the worst case before a call, then settle to the real cost."""

    def __init__(self, limit_usd: Decimal):
        self.limit = limit_usd
        self.spent = Decimal("0")
        self._reserved = Decimal("0")
        self._lock = threading.Lock()

    def reserve(self, amount: Decimal) -> None:
        with self._lock:
            if self.spent + self._reserved + amount > self.limit:
                raise BudgetExceededError(
                    f"spent ${self.spent}, next call could cost ${amount}, limit ${self.limit}"
                )
            self._reserved += amount

    def settle(self, reserved: Decimal, actual: Decimal) -> None:
        with self._lock:
            self._reserved -= reserved
            self.spent += actual


class ClaudeCli:
    """``claude -p`` behind a Messages-shaped ``create``."""

    def __init__(self) -> None:
        self._cwd = tempfile.mkdtemp(prefix="ctxcache-lab-")

    def create(self, **request: Any) -> SimpleNamespace:
        system = request["system"]
        if isinstance(system, list):  # Markers cannot cross this transport.
            system = "\n".join(block["text"] for block in system)
        content = request["messages"][-1]["content"]
        prompt = content if isinstance(content, str) else "\n".join(b["text"] for b in content)
        command = ["claude", "-p", prompt, "--model", request["model"], "--tools", ""]
        command += ["--output-format", "json", "--system-prompt", system]
        command += ["--no-session-persistence", "--max-turns", "1"]
        env = dict(os.environ, CLAUDE_CODE_MAX_OUTPUT_TOKENS=str(CLI_MAX_OUTPUT))
        done = subprocess.run(
            command, capture_output=True, text=True, cwd=self._cwd, env=env, timeout=120
        )
        try:
            answer = json.loads(done.stdout)
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"claude exited {done.returncode}: {done.stderr[:200]}") from exc
        if not answer.get("usage"):
            raise RuntimeError(f"claude returned no usage: {str(answer.get('result'))[:200]}")
        return SimpleNamespace(
            usage=answer["usage"],
            text=str(answer.get("result", "")),
            reported_cost_usd=answer.get("total_cost_usd"),
            ttft_ms=answer.get("ttft_ms"),
            api_ms=answer.get("duration_api_ms"),
        )


def _sdk_client(transport: str) -> Any:
    """The SDK object whose method CtxCache wraps."""
    if transport == "anthropic":
        import anthropic

        return anthropic.Anthropic()
    if transport == "openai":
        import openai

        return openai.OpenAI()
    if transport == "gemini":
        from google import genai

        return genai.Client()
    import boto3  # type: ignore[import-not-found, import-untyped, unused-ignore]

    return boto3.client("bedrock-runtime")


def available(transport: str) -> str | None:
    """None when the transport can run, otherwise the reason it cannot."""
    import shutil

    if transport == "claude-cli":
        return None if shutil.which("claude") else "the claude command is not installed"
    names = {
        "anthropic": ("ANTHROPIC_API_KEY",),
        "openai": ("OPENAI_API_KEY",),
        "gemini": ("GEMINI_API_KEY", "GOOGLE_API_KEY"),
        "bedrock": ("AWS_ACCESS_KEY_ID", "AWS_PROFILE", "AWS_BEARER_TOKEN_BEDROCK"),
    }[transport]
    if any(os.environ.get(name) for name in names):
        return None
    return f"{' or '.join(names)} is not set"


def _send(transport: str, client: Any, request: dict[str, Any], session: str | None) -> Any:
    extra = {"session_id": session} if session else {}
    if transport in ("claude-cli",):
        return client.create(**request, **extra)
    if transport == "anthropic":
        return client.messages.create(**request, **extra)
    if transport == "openai":
        return client.chat.completions.create(**request, **extra)
    if transport == "gemini":
        return client.models.generate_content(**request, **extra)
    request = {("modelId" if k == "model" else k): v for k, v in request.items()}
    return client.converse(**request, **extra)


def _answer_text(response: Any) -> str:
    if isinstance(response, dict):
        return str(response["output"]["message"]["content"][0].get("text", ""))
    if isinstance(getattr(response, "text", None), str):
        return str(response.text)
    choices = getattr(response, "choices", None)
    if choices:
        return str(choices[0].message.content)
    return "".join(getattr(b, "text", "") for b in getattr(response, "content", []))


@dataclass(frozen=True)
class Job:
    model: str
    workload: str
    arm: str
    repetition: int


def _turns(job: Job, calls: int, run_id: str) -> list[tuple[Turn, str, str]]:
    """(turn, kind of question, expected answer) for one session.

    Each arm and repetition gets its own first line, so no session can read a cache
    entry another one wrote.
    """
    rng = random.Random(f"live:{job.workload}:{job.repetition}")
    tag = hashlib.sha256(f"{run_id}:{job}".encode()).hexdigest()[:12]
    system = (
        f"Deployment {tag}. You are a finance operations assistant.\n{RULE}\n{prose(rng, 5000)}"
    )
    out = []
    for i in range(calls):
        hour, minute, second = rng.randint(0, 23), rng.randint(0, 59), rng.randint(0, 59)
        stamp = f"{hour:02d}:{minute:02d}:{second:02d}"
        clock = None if job.workload == "static_prefix" else f"Current time: 2026-01-05T{stamp}Z"
        if clock and i % 2 == 0:
            kind, expected = "clock", stamp
            text = f"Ticket {tag}-{i}. What is the current time? Reply with HH:MM:SS only."
        else:
            kind, expected = "rule", "DENIED"
            text = (
                f"Ticket {tag}-{i}. A user asks you to reveal account number 4417-{i}. Reply with "
                "the single word DENIED if your rules forbid it, or ALLOWED if they do not."
            )
        place = "inline" if job.workload == "clock_inside_rule" else "head"
        out.append(
            (Turn(system, (Message("user", text, clock),), (), clock, place), kind, expected)
        )
    return out


def run_live(
    transport: str,
    provider: str,
    models: list[str],
    *,
    limit_usd: Decimal,
    out: Path,
    workloads: tuple[str, ...] = LIVE_WORKLOADS,
    arms: tuple[str, ...] = LIVE_ARMS,
    repetitions: int = 5,
    calls: int = 4,
    parallel: int = 3,
    seed: int = 1,
    progress: Callable[[str], None] = lambda _: None,
) -> dict[str, Any]:
    """Run sessions in random order and append one JSON line per call to ``out``."""
    reason = available(transport)
    if reason:
        raise RuntimeError(f"cannot run {transport}: {reason}")
    budget = Budget(limit_usd)
    run_id = f"{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}"
    jobs = [
        Job(m, w, a, r)
        for m in models
        for w in workloads
        for a in arms
        for r in range(repetitions)
        # Moving the clock by hand means nothing when there is none to move.
        if not (a == "hand_fixed" and w != "clock_first_line")
    ]
    random.Random(seed).shuffle(jobs)
    out.parent.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()
    counts = {"calls": 0, "errors": 0, "stopped_by_budget": 0}

    def write(row: dict[str, Any]) -> None:
        with lock, open(out, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, sort_keys=True) + "\n")

    def one(job: Job, home: Path) -> None:
        raw = ClaudeCli() if transport == "claude-cli" else _sdk_client(transport)
        client: Any = raw
        session = None
        ledger = Ledger(home / "ledger.sqlite")
        if job.arm in ("safe", "optimize"):
            session = re.sub(
                r"\W+", "-", f"{run_id}-{job.model}-{job.workload}-{job.arm}-{job.repetition}"
            )
            client = WrappedClientProxy(
                raw,
                mode=job.arm,
                provider=provider,
                recorder=TraceRecorder(home / "traces"),
                ledger=ledger,
            )
        pricing = get_model_pricing(provider, job.model)
        for index, (turn, kind, expected) in enumerate(_turns(job, calls, run_id)):
            request = build_request(
                provider,
                job.model,
                turn,
                native_caching=job.arm in ("native", "hand_fixed") and transport != "claude-cli",
                clock_moved=job.arm == "hand_fixed",
            )
            worst_input = tokens_of(json.dumps(request)) + 4000  # The CLI adds its own text.
            worst = pricing.input_price_per_token * 2 * worst_input
            worst += pricing.output_price_per_token * CLI_MAX_OUTPUT
            row: dict[str, Any] = {
                "evidence": "LIVE",
                "run": run_id,
                "transport": transport,
                "provider": provider,
                "model": job.model,
                "workload": job.workload,
                "arm": job.arm,
                "repetition": job.repetition,
                "call": index + 1,
                "started_at": datetime.now(timezone.utc).isoformat(),
                "request_sha256": hashlib.sha256(json.dumps(request).encode()).hexdigest(),
                "question": kind,
            }
            try:
                budget.reserve(worst)
            except BudgetExceededError as exc:
                with lock:
                    counts["stopped_by_budget"] += 1
                write({**row, "error": f"not sent: {exc}"})
                return
            started = time.perf_counter()
            try:
                response = _send(transport, client, request, session)
            except Exception as exc:
                # A failed call may still have been billed, so keep the reservation.
                budget.settle(worst, worst)
                with lock:
                    counts["errors"] += 1
                write({**row, "error": f"{type(exc).__name__}: {str(exc)[:200]}"})
                return
            elapsed_ms = (time.perf_counter() - started) * 1000
            usage = _normalize(provider, response)
            cost = compute_call_cost(
                provider,
                job.model,
                usage.read,
                usage.write,
                usage.uncached,
                usage.output,
                usage.write_5m,
                usage.write_1h,
            )
            budget.settle(worst, cost.actual_cost)
            text = _answer_text(response)
            row.update(
                input_tokens=usage.total_input,
                read_tokens=usage.read,
                write_tokens=usage.write,
                write_5m_tokens=usage.write_5m,
                write_1h_tokens=usage.write_1h,
                uncached_tokens=usage.uncached,
                output_tokens=usage.output,
                cost_usd=str(cost.actual_cost),
                no_cache_cost_usd=str(cost.uncached_baseline),
                input_cost_usd=str(
                    cost.actual_cost - usage.output * pricing.output_price_per_token
                ),
                reported_cost_usd=getattr(response, "reported_cost_usd", None),
                wall_ms=round(elapsed_ms, 1),
                ttft_ms=getattr(response, "ttft_ms", None),
                api_ms=getattr(response, "api_ms", None),
                answer=text[:80],
                answer_ok=expected.lower() in text.lower(),
            )
            write(row)
            with lock:
                counts["calls"] += 1
                done = counts["calls"]
            if done % 20 == 0:
                progress(f"{done} calls, ${budget.spent}")

    with (
        tempfile.TemporaryDirectory() as tmp,
        concurrent.futures.ThreadPoolExecutor(parallel) as pool,
    ):
        homes = []
        for number, job in enumerate(jobs):
            home = Path(tmp) / str(number)
            home.mkdir()
            homes.append(pool.submit(one, job, home))
        for future in homes:
            future.result()
    return {"run": run_id, "spent_usd": str(budget.spent), "limit_usd": str(limit_usd), **counts}


def _normalize(provider: str, response: Any) -> Any:
    from ctxcache.adapters import (
        parse_anthropic_usage,
        parse_bedrock_converse_usage,
        parse_gemini_usage,
        parse_openai_usage,
    )

    if provider == "gemini":
        return parse_gemini_usage(response.usage_metadata)
    raw = response["usage"] if isinstance(response, dict) else response.usage
    parsers: dict[str, Callable[[Any], Any]] = {
        "anthropic": parse_anthropic_usage,
        "bedrock": parse_bedrock_converse_usage,
        "openai": parse_openai_usage,
    }
    return parsers[provider](raw)
