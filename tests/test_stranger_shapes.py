"""What a first-time user tries. Each shape must get the right verdict, cause, and exit code.

The first shape failed in every release up to 0.5.0: a new question on each call was
reported as rewritten history.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

import ctxcache
from ctxcache.cli import main
from ctxcache.guard import PrefixGuard
from ctxcache.testing import FakeProvider

POLICY = "Follow the refund policy exactly as written. " * 400
TOOLS = [
    {"name": n, "description": f"Tool {n}", "input_schema": {"type": "object", "properties": {}}}
    for n in ("search", "refund", "email")
]


def user(text: str) -> dict[str, Any]:
    return {"role": "user", "content": text}


def assistant(text: str) -> dict[str, Any]:
    return {"role": "assistant", "content": text}


def _requests(shape: str) -> list[dict[str, Any]]:
    history = [user("Where is my order?"), assistant("Which one?"), user("Number 7."),
               assistant("It shipped."), user("When?"), assistant("Monday."), user("Thanks.")]  # fmt: skip
    out = []
    for i in range(3):
        request = {"system": POLICY, "tools": TOOLS, "messages": [user(f"Question number {i}?")]}
        if shape == "growing_history":
            request["messages"] = history[: 2 * i + 1]
        elif shape == "clock_first":
            request["system"] = f"Current time: 2026-01-01T09:00:0{i}Z\n{POLICY}"
        elif shape == "user_name_first":
            request["system"] = f"You are helping {('Ann', 'Bob', 'Cy')[i]}.\n{POLICY}"
        elif shape == "tools_shuffled":
            request["tools"] = TOOLS[i:] + TOOLS[:i]
        elif shape == "tool_keys_shuffled":
            request["tools"] = [dict(reversed(t.items())) if i % 2 else t for t in TOOLS]
        elif shape == "history_trimmed":
            request["messages"] = history[2 * i : 2 * i + 3]
        elif shape == "history_edited":
            request["messages"] = [user(f"[{i} files open] Where is my order?"), *history[1:3]]
        elif shape == "shared_examples":
            request["messages"] = [*history[:2], user(f"Question number {i}?")]
        elif shape == "one_off":
            return [request]
        elif shape == "below_minimum":
            request["system"] = "Be brief."
        elif shape == "independent_conversations":
            request["messages"] = [user(f"Topic {i}"), assistant("ok"), user(f"More on {i}")]
        out.append(request)
    return out


HEALTHY = ["new_question", "growing_history", "shared_examples", "one_off", "below_minimum",
           "independent_conversations"]  # fmt: skip
BROKEN = {
    "clock_first": "volatile_in_prefix",
    "user_name_first": "system_changed",
    "tools_shuffled": "tools_reordered",
    "tool_keys_shuffled": "tools_changed",
    "history_trimmed": "history_rewritten",
    "history_edited": "history_rewritten",
}


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("CTXCACHE_HOME", str(tmp_path))
    monkeypatch.setenv("CTXCACHE_TRACE_DIR", str(tmp_path / "traces"))
    monkeypatch.setattr("ctxcache.trace._default_recorder", None)
    return tmp_path


def _user_causes(home: Path, session: str) -> list[str]:
    lines = (home / "traces" / f"{session}.jsonl").read_text().splitlines()
    return [b["cause"] for line in lines for b in json.loads(line)["breaks"] if b["user_caused"]]


def _run(shape: str, mode: Any) -> None:
    client = ctxcache.wrap(FakeProvider(provider="anthropic"), mode=mode)
    for request in _requests(shape):
        client.messages.create(
            model="claude-sonnet-4-5", max_tokens=16, session_id="shape", **request
        )


@pytest.mark.parametrize("mode", ["observe", "safe", "optimize"])
@pytest.mark.parametrize("shape", HEALTHY)
def test_healthy_shapes_raise_no_alarm(shape: str, mode: str, home: Path, capsys: Any) -> None:
    _run(shape, mode)
    assert _user_causes(home, "shape") == []
    assert main(["report", "--session", "shape"]) == 0
    assert "history_rewritten" not in capsys.readouterr().out


@pytest.mark.parametrize("shape,cause", BROKEN.items())
def test_broken_shapes_name_the_right_cause(shape: str, cause: str, home: Path) -> None:
    _run(shape, "observe")
    assert _user_causes(home, "shape") == [cause, cause]


@pytest.mark.parametrize("shape", [*HEALTHY, *BROKEN])
def test_check_exit_code_and_output(shape: str) -> None:
    script = f"import sys; sys.path.insert(0, {str(Path(__file__).parent)!r}); "
    script += f"import test_stranger_shapes as t; t._run({shape!r}, 'observe')"
    command = f'{sys.executable} -c "{script}"'
    done = subprocess.run(
        [sys.executable, "-m", "ctxcache.cli", "check", "--run", command],
        capture_output=True, text=True, timeout=60,
    )  # fmt: skip
    if shape in BROKEN:
        assert done.returncode == 1, done.stdout
        assert BROKEN[shape] in done.stdout
        assert all(c not in done.stdout for c in set(BROKEN.values()) - {BROKEN[shape]})
    else:
        assert done.returncode == 0, done.stdout


def test_temperature_does_not_break_the_prefix() -> None:
    """Providers key the cache on the prompt. Temperature is not part of it."""
    guard = PrefixGuard(min_prefix_tokens=1)
    for i, temperature in enumerate((0.0, 0.7)):
        event = guard.evaluate_call(
            {"model": "m", "temperature": temperature}, [], "s", [user("q")], 10, float(i)
        )
    assert event is None


def test_a_mock_without_markers_reports_no_hit() -> None:
    """Anthropic caches nothing without a marker, so the mock must not claim a hit."""
    provider = FakeProvider(provider="anthropic")
    marked = [{"type": "text", "text": POLICY, "cache_control": {"type": "ephemeral"}}]
    for system, expected in ((POLICY, False), (marked, True)):
        for i in range(2):
            reply = provider.messages.create(
                model="claude-sonnet-4-5", max_tokens=16, system=system, messages=[user(f"q{i}")]
            )
        assert (reply.usage.cache_read_input_tokens > 0) is expected


def test_interleaved_conversations_each_continue_their_own() -> None:
    """A server that never passes a session id mixes several conversations."""
    guard = PrefixGuard(min_prefix_tokens=1)
    a = [user("Conversation A starts here")]
    b = [user("A different one, B, starts here")]
    order = [a, b, [*a, assistant("ok"), user("more A")], [*b, assistant("ok"), user("more B")]]
    events = [
        guard.evaluate_call({}, [], "s", messages, 10, float(i)) for i, messages in enumerate(order)
    ]
    assert events == [None] * 4


def test_a_large_message_that_changes_at_the_start_is_a_break() -> None:
    guard = PrefixGuard(min_prefix_tokens=1)
    events = [
        guard.evaluate_call({}, [], "", [user(f"Question {q}\n{POLICY}")], 10, float(i))
        for i, q in enumerate(("about returns, one", "on delivery, two"))
    ]
    # Both start with "Question ", but the first 24 characters differ.
    assert events[1] is not None and events[1].cause == "history_rewritten"
