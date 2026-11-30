"""Offline demo. No API key and no network. Prices come from the simulator."""

from __future__ import annotations

from typing import Any

from ctxcache.guard import PrefixGuard
from ctxcache.replay import replay_trace_events
from ctxcache.scenarios import clock_in_system, history_rewritten, tools_shuffled
from ctxcache.sim.tokens import count_text_tokens

_PROVIDER = "gemini"
_MODEL = "gemini-2.5-flash"


def _causes(calls: list[dict[str, Any]]) -> list[str]:
    guard = PrefixGuard(strict=False)
    names: list[str] = []
    for index, call in enumerate(calls, start=1):
        kwargs = call["request"]["kwargs"]
        system = str(kwargs.get("system", ""))
        messages = list(kwargs.get("messages", []))
        tools = list(kwargs.get("tools") or [])
        tokens = count_text_tokens(system, model=_MODEL)
        tokens += sum(count_text_tokens(str(m.get("content", "")), model=_MODEL) for m in messages)
        if tools:
            tokens += count_text_tokens(str(tools), model=_MODEL)
        event = guard.evaluate_call(
            curr_params={"model": _MODEL},
            curr_tools=tools,
            curr_system=system,
            curr_messages=messages,
            total_tokens=tokens,
            ts=float(call.get("ts", index * 10.0)),
        )
        if event is not None and event.user_caused:
            names.append(event.cause)
    return names


def _price(calls: list[dict[str, Any]], mode: str) -> str:
    summary = replay_trace_events(calls, mode=mode, provider=_PROVIDER, model=_MODEL)
    return f"${summary.cost_usd}"


def _kept_history() -> list[dict[str, Any]]:
    """The same first message on the next turn. The rewrite is not applied."""
    first = history_rewritten()[0]
    kwargs = first["request"]["kwargs"]
    second = {
        "v": 1,
        "ts": 110.0,
        "request": {
            "kwargs": {
                "system": kwargs["system"],
                "tools": list(kwargs["tools"]),
                "messages": [
                    kwargs["messages"][0],
                    {"role": "assistant", "content": "Noted."},
                    {"role": "user", "content": "Continue."},
                ],
            }
        },
    }
    return [first, second]


def render_demo() -> str:
    """Broken run, then the same three cases with the documented fix."""
    broken = (
        ("clock in the system prompt", clock_in_system()),
        ("shuffled tools", tools_shuffled()),
        ("rewritten history", history_rewritten()),
    )
    lines = [
        "SIM. No API key. No network.",
        f"Prices are the simulator ({_PROVIDER} {_MODEL}), not a provider bill.",
        "Price table: src/ctxcache/data/providers.toml",
        "broken",
    ]
    for title, calls in broken:
        cause = _causes(calls)[-1]
        lines.append(f"  {cause}  {title}  simulator {_price(calls, 'observe')}")

    clock = clock_in_system()
    tools = tools_shuffled()
    kept = _kept_history()
    kept_causes = _causes(kept)
    kept_label = ", ".join(kept_causes) if kept_causes else "none"
    lines.append("fixed")
    lines.append(
        "  optimize moves the clock out of the system prompt"
        f"  simulator {_price(clock, 'optimize')}"
    )
    lines.append(f"  safe restores the first-seen tool order  simulator {_price(tools, 'safe')}")
    lines.append(
        "  the first message is left as sent"
        f"  causes {kept_label}"
        f"  simulator {_price(kept, 'observe')}"
    )
    return "\n".join(lines) + "\n"
