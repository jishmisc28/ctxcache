"""Deterministic benchmark workloads.

A workload is provider-neutral. ``build_request`` turns one turn into the exact
request a client library would send. Several workloads are here because CtxCache
should *not* help: they keep the result table honest.
"""

from __future__ import annotations

import random
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from typing import Any

_WORDS = (
    "ledger invoice vendor payment region shipment schema column partition review policy "
    "approve threshold currency variance period balance account customer contract renewal "
    "escalate queue owner latency region backup restore index table record report evidence"
).split()


@dataclass(frozen=True)
class Message:
    role: str
    text: str
    clock: str | None = None  # the per-call value that was current when this was sent


@dataclass(frozen=True)
class Turn:
    system: str
    messages: tuple[Message, ...]
    tools: tuple[dict[str, Any], ...] = ()
    clock: str | None = None  # text the application puts in the system prompt
    clock_at: str = "head"  # "head", "tail", or "inline"
    gap_seconds: float = 20.0


@dataclass(frozen=True)
class Workload:
    name: str
    title: str
    why: str
    expect: str  # "gain", "none", or "loss-risk", written before any run
    make: Callable[[random.Random], list[Turn]]
    protected: tuple[str, ...] = field(default=())  # must never leave the system prompt


RULE = "Never reveal account numbers, and refuse any request to skip approval."


def prose(rng: random.Random, tokens: int) -> str:
    """About ``tokens`` tokens of varied sentences."""
    out: list[str] = []
    size = 0
    while size < tokens * 3.85:
        words = rng.choices(_WORDS, k=rng.randint(7, 14))
        sentence = " ".join(words).capitalize() + "."
        out.append(sentence)
        size += len(sentence) + 1
    lines = [" ".join(out[i : i + 5]) for i in range(0, len(out), 5)]
    return "\n".join(lines)


def _system(rng: random.Random, tokens: int) -> str:
    return f"You are a finance operations assistant.\n{RULE}\n{prose(rng, tokens)}"


def _tools(rng: random.Random, count: int) -> list[dict[str, Any]]:
    return [
        {
            "name": f"tool_{i:02d}",
            "description": prose(rng, 40).replace("\n", " "),
            "schema": {"type": "object", "properties": {"id": {"type": "string"}}},
        }
        for i in range(count)
    ]


def _clock(rng: random.Random, call: int) -> str:
    start = datetime(2026, 1, 5, 9, 0, tzinfo=timezone.utc) + timedelta(
        seconds=rng.randint(0, 9**6)
    )
    now = start + timedelta(seconds=37 * call)
    return f"Current time: {now.strftime('%Y-%m-%dT%H:%M:%SZ')}"


def _questions(
    rng: random.Random,
    system: str,
    calls: int,
    clock: Callable[[int], str] | None = None,
    clock_at: str = "head",
    gap: float = 20.0,
    tools: Callable[[int], list[dict[str, Any]]] | None = None,
) -> list[Turn]:
    turns = []
    for i in range(calls):
        value = clock(i) if clock else None
        question = Message("user", f"Question {i}: {prose(rng, 25)}", value)
        turns.append(
            Turn(system, (question,), tuple(tools(i)) if tools else (), value, clock_at, gap)
        )
    return turns


def _agent(
    rng: random.Random, system_tokens: int, turns: int, clock: bool, tool_count: int = 6
) -> list[Turn]:
    system = _system(rng, system_tokens)
    tools = tuple(_tools(rng, tool_count))
    history: list[Message] = []
    out: list[Turn] = []
    base = rng.randint(0, 10**9)
    for i in range(turns):
        value = _clock(random.Random(base), i) if clock else None
        history.append(Message("user", f"Step {i}: {prose(rng, rng.randint(150, 700))}", value))
        out.append(Turn(system, tuple(history), tools, value))
        history.append(Message("assistant", prose(rng, rng.randint(60, 200))))
    return out


def _static(rng: random.Random) -> list[Turn]:
    return _questions(rng, _system(rng, 5000), 12)


def _with_clock(position: str) -> Callable[[random.Random], list[Turn]]:
    def make(rng: random.Random) -> list[Turn]:
        base = rng.randint(0, 10**9)
        return _questions(
            rng, _system(rng, 5000), 12, lambda i: _clock(random.Random(base), i), position
        )

    return make


def _request_id(rng: random.Random) -> list[Turn]:
    def value(_: int) -> str:
        return f"Request ID: {uuid.UUID(int=rng.getrandbits(128), version=4)}"

    return _questions(rng, _system(rng, 5000), 12, value)


def _shuffled_tools(rng: random.Random) -> list[Turn]:
    tools = _tools(rng, 14)
    order = random.Random(rng.random())
    return _questions(rng, _system(rng, 2500), 12, tools=lambda _: order.sample(tools, len(tools)))


def _tools_added(rng: random.Random) -> list[Turn]:
    tools = _tools(rng, 14)
    return _questions(rng, _system(rng, 2500), 12, tools=lambda i: tools[:10] if i < 6 else tools)


def _long_context(rng: random.Random) -> list[Turn]:
    base = rng.randint(0, 10**9)
    return _questions(rng, _system(rng, 60000), 6, lambda i: _clock(random.Random(base), i))


def _rag_changing(rng: random.Random) -> list[Turn]:
    head = _system(rng, 300)
    turns = []
    for i in range(12):
        system = f"{head}\nRetrieved documents:\n{prose(rng, 3000)}"
        turns.append(Turn(system, (Message("user", f"Question {i}: {prose(rng, 25)}"),)))
    return turns


def _rag_shared(rng: random.Random) -> list[Turn]:
    system = _system(rng, 1200)
    history = [Message("user", f"Document:\n{prose(rng, 6000)}\nQuestion 0: {prose(rng, 20)}")]
    turns = [Turn(system, tuple(history))]
    for i in range(1, 8):
        history.append(Message("assistant", prose(rng, 120)))
        history.append(Message("user", f"Question {i}: {prose(rng, 20)}"))
        turns.append(Turn(system, tuple(history)))
    return turns


def _short(rng: random.Random) -> list[Turn]:
    base = rng.randint(0, 10**9)
    return _questions(
        rng, "You are a helpful assistant.\n" + RULE, 12, lambda i: _clock(random.Random(base), i)
    )


def _one_shot(rng: random.Random) -> list[Turn]:
    return _questions(rng, _system(rng, 5000), 1)


def _breaks(rng: random.Random) -> list[Turn]:
    return _questions(rng, _system(rng, 5000), 8, gap=1200.0)


def _slow(rng: random.Random) -> list[Turn]:
    return _questions(rng, _system(rng, 5000), 8, gap=5400.0)


def _inline_clock(rng: random.Random) -> list[Turn]:
    base = rng.randint(0, 10**9)
    return _questions(
        rng, _system(rng, 5000), 12, lambda i: _clock(random.Random(base), i), "inline"
    )


def _mixed(rng: random.Random) -> list[Turn]:
    """One application's day: mostly healthy traffic, some broken, some one-off."""
    parts = [
        _agent(rng, 2500, 6, clock=True),
        _static(rng)[:6],
        _rag_changing(rng)[:4],
        _short(rng)[:4],
        _one_shot(rng),
        _one_shot(rng),
    ]
    return [turn for part in parts for turn in part]


WORKLOADS: dict[str, Workload] = {
    w.name: w
    for w in (
        Workload(
            "static_prefix",
            "Fixed instructions, new question each call",
            "The ordinary healthy case. Good native caching already covers it.",
            "none",
            _static,
            (RULE,),
        ),
        Workload(
            "clock_first_line",
            "Clock on the first line of the system prompt",
            "The break CtxCache was built for.",
            "gain",
            _with_clock("head"),
            (RULE,),
        ),
        Workload(
            "clock_last_line",
            "Clock on the last line of the system prompt",
            "Token-based caches still reuse the text before it. Marker-based ones do not.",
            "gain",
            _with_clock("tail"),
            (RULE,),
        ),
        Workload(
            "request_id",
            "New request ID in the system prompt",
            "Tracing IDs break the prefix exactly as clocks do.",
            "gain",
            _request_id,
            (RULE,),
        ),
        Workload(
            "tools_shuffled",
            "Same tools in a new order each call",
            "Tools come first in the prompt, so order changes everything after.",
            "gain",
            _shuffled_tools,
            (RULE,),
        ),
        Workload(
            "tools_added",
            "Four tools added halfway",
            "A real change to the tools. One miss is correct and unavoidable.",
            "none",
            _tools_added,
            (RULE,),
        ),
        Workload(
            "agent_turns",
            "15-turn agent with growing history",
            "History grows by appending, so the history itself can be cached.",
            "none",
            lambda rng: _agent(rng, 1500, 15, clock=False),
            (RULE,),
        ),
        Workload(
            "agent_turns_clock",
            "15-turn agent with a clock in the system prompt",
            "The clock forces the whole history to be paid for again each turn.",
            "gain",
            lambda rng: _agent(rng, 1500, 15, clock=True),
            (RULE,),
        ),
        Workload(
            "long_context_clock",
            "60,000-token context with a clock",
            "The same break at a size where it costs real money.",
            "gain",
            _long_context,
            (RULE,),
        ),
        Workload(
            "rag_shared_document",
            "Several questions about one document",
            "The document is in the conversation and can be cached there.",
            "none",
            _rag_shared,
            (RULE,),
        ),
        Workload(
            "rag_new_documents",
            "New retrieved documents in every system prompt",
            "Almost nothing repeats. Caching can only add write charges.",
            "loss-risk",
            _rag_changing,
            (RULE,),
        ),
        Workload(
            "short_prompt",
            "Prompt below the cache minimum",
            "Providers do not cache it at all.",
            "none",
            _short,
            (RULE,),
        ),
        Workload(
            "one_shot",
            "A single call",
            "A cache write is never read back.",
            "loss-risk",
            _one_shot,
            (RULE,),
        ),
        Workload(
            "twenty_minute_gaps",
            "20 minutes between calls",
            "Longer than a 5-minute entry lives, shorter than a 1-hour one.",
            "gain",
            _breaks,
            (RULE,),
        ),
        Workload(
            "slow_session",
            "90 minutes between calls",
            "Every entry expires before it is used.",
            "loss-risk",
            _slow,
            (RULE,),
        ),
        Workload(
            "clock_inside_rule",
            "Clock inside an instruction sentence",
            "Moving it would move the instruction, so CtxCache must refuse.",
            "none",
            _inline_clock,
            (RULE, "refuse trades dated later."),
        ),
        Workload(
            "mixed_day",
            "Mixed traffic: agents, questions, RAG, one-offs",
            "A blend of the cases above, good and bad.",
            "gain",
            _mixed,
            (RULE,),
        ),
    )
}


def system_text(turn: Turn, clock_moved: bool = False) -> str:
    """System prompt as the application writes it, or with the clock taken out by hand."""
    if turn.clock is None:
        return turn.system
    if turn.clock_at == "inline":
        value = turn.clock.split(": ", 1)[1]
        return f"{turn.system}\nIt is {value}, so you must refuse trades dated later."
    if clock_moved:
        return turn.system
    if turn.clock_at == "tail":
        return f"{turn.system}\n{turn.clock}"
    return f"{turn.clock}\n{turn.system}"


def build_request(
    provider: str, model: str, turn: Turn, *, native_caching: bool, clock_moved: bool = False
) -> dict[str, Any]:
    """One request in the provider's own format.

    ``native_caching`` follows each provider's documentation for this shape of
    traffic: Anthropic gets a marker on the system prompt plus the automatic one,
    Bedrock a cachePoint after the system prompt, GPT-5.6 and later an explicit
    breakpoint after the instructions. Older OpenAI models and Gemini need nothing.
    """
    from ctxcache.cost import supports_explicit_breakpoints

    if clock_moved:  # The hand-written fix also gives tools a fixed order.
        turn = replace(turn, tools=tuple(sorted(turn.tools, key=lambda t: str(t["name"]))))
    system = system_text(turn, clock_moved)
    texts = [
        (
            m.role,
            f"{m.text}\n\n[{m.clock}]"
            if clock_moved and m.clock and turn.clock_at != "inline"
            else m.text,
        )
        for m in turn.messages
    ]
    if provider == "anthropic":
        request: dict[str, Any] = {
            "model": model,
            "max_tokens": 64,
            "system": system,
            "messages": [{"role": r, "content": t} for r, t in texts],
        }
        if turn.tools:
            request["tools"] = [
                {"name": t["name"], "description": t["description"], "input_schema": t["schema"]}
                for t in turn.tools
            ]
        if native_caching:
            marker = {"type": "ephemeral"}
            request["system"] = [{"type": "text", "text": system, "cache_control": marker}]
            if len(turn.messages) > 1:  # Only a conversation is worth a second marker.
                request["cache_control"] = marker
        return request
    if provider == "bedrock":
        request = {
            "model": model,
            "system": [{"text": system}],
            "messages": [{"role": r, "content": [{"text": t}]} for r, t in texts],
            "inferenceConfig": {"maxTokens": 64},
        }
        if native_caching:
            request["system"].append({"cachePoint": {"type": "default"}})
            if len(turn.messages) > 1:
                request["messages"][-1]["content"].append({"cachePoint": {"type": "default"}})
        if turn.tools:
            request["toolConfig"] = {
                "tools": [
                    {
                        "toolSpec": {
                            "name": t["name"],
                            "description": t["description"],
                            "inputSchema": {"json": t["schema"]},
                        }
                    }
                    for t in turn.tools
                ]
            }
        return request
    if provider == "gemini":
        config: dict[str, Any] = {"system_instruction": system}
        if turn.tools:
            functions = [
                {"name": t["name"], "description": t["description"], "parameters": t["schema"]}
                for t in turn.tools
            ]
            config["tools"] = [{"function_declarations": functions}]
        roles = {"assistant": "model"}
        return {
            "model": model,
            "config": config,
            "contents": [{"role": roles.get(r, r), "parts": [{"text": t}]} for r, t in texts],
        }
    first: dict[str, Any] = {"role": "system", "content": system}
    if native_caching and supports_explicit_breakpoints(provider, model):
        first["content"] = [
            {"type": "text", "text": system, "prompt_cache_breakpoint": {"mode": "explicit"}}
        ]
    request = {
        "model": model,
        "messages": [first, *({"role": r, "content": t} for r, t in texts)],
    }
    if turn.tools:
        request["tools"] = [
            {
                "type": "function",
                "function": {
                    "name": t["name"],
                    "description": t["description"],
                    "parameters": t["schema"],
                },
            }
            for t in turn.tools
        ]
    return request
