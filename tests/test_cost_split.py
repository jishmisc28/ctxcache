"""The cost split of a session: it adds up, and each cause is worth what it says."""

from __future__ import annotations

import copy
import json
from typing import Any

import pytest

from ctxcache.diagnosis import ModelReport, diagnose
from ctxcache.recorder import RecordedCall

MODEL = "claude-sonnet-5-6"
MARK = {"type": "ephemeral"}
SYSTEM = "".join(f"Rule {n}: answer from the policy, never from memory. " for n in range(320))
TOOLS = [
    {"name": n, "description": f"Tool {n}. " * 20, "input_schema": {"type": "object"}}
    for n in ("alpha", "beta", "gamma")
]


class Session:
    """A small agent loop that marks its system prompt and its newest message."""

    def __init__(self, *, markers: bool = True) -> None:
        self.calls: list[RecordedCall] = []
        self.now = 1000.0
        self.markers = markers

    def send(
        self, messages: list[dict[str, Any]], system: str = SYSTEM, tools: Any = None,
        at: float | None = None, mark_last: bool = True,
    ) -> None:  # fmt: skip
        request: dict[str, Any] = {
            "model": MODEL,
            "tools": copy.deepcopy(TOOLS if tools is None else tools),
            "system": [{"type": "text", "text": system}],
            "messages": copy.deepcopy(messages),
        }
        if self.markers:
            request["system"][-1]["cache_control"] = MARK
            if mark_last:
                request["messages"][-1]["content"][-1]["cache_control"] = MARK
        at = self.now if at is None else at
        self.calls.append(RecordedCall("anthropic", MODEL, request, at, at + 2.0))
        self.now = max(self.now, at) + 10.0


def user(text: str, size: int = 60) -> dict[str, Any]:
    return {"role": "user", "content": [{"type": "text", "text": f"{text} " * size}]}


def step(number: int, blocks: int = 1) -> list[dict[str, Any]]:
    """One assistant turn and the user's reply, with this many text blocks in it."""
    said = [{"type": "text", "text": f"Step {number}.{b} " * 40} for b in range(blocks)]
    return [{"role": "assistant", "content": said}, user(f"Go on {number}")]


def chat(session: Session, turns: int, **change: Any) -> Session:
    messages = [user("Start")]
    for n in range(turns):
        if n in change.get("pause_before", ()):
            session.now += 1200
        system = (
            f"Current time: 2026-12-27T10:00:{n:02d}Z\n{SYSTEM}" if change.get("clock") else SYSTEM
        )
        tools = TOOLS[::-1] if change.get("shuffle") and n % 2 else TOOLS
        session.send(messages, system, tools, mark_last=change.get("mark_last", True))
        messages += step(n, change.get("blocks", {}).get(n, 1))
    return session


def only(calls: list[RecordedCall]) -> ModelReport:
    (report,) = diagnose(calls)
    assert report.cost_index is not None
    assert sum(p.cost for p in report.parts) == pytest.approx(report.cost_index, abs=0.01)
    return report


def waste(report: ModelReport) -> dict[str, float]:
    return {p.reason: p.cost for p in report.parts if p.avoidable and p.cost >= 1.0}


def test_healthy_session_has_next_to_no_waste() -> None:
    report = only(chat(Session(), 20).calls)
    assert waste(report) == {}
    assert report.verdict == "working" and report.fixes == []


@pytest.mark.parametrize(
    ("cause", "change", "after"),
    [
        ("idle_expiry", {"pause_before": (6, 12)}, "annotation"),
        ("volatile_in_prefix", {"clock": True}, "review"),
        ("tools_reordered", {"shuffle": True}, "normalised"),
        ("marker_misplaced", {"mark_last": False}, "annotation"),
    ],
)
def test_waste_is_the_price_difference(cause: str, change: dict[str, Any], after: str) -> None:
    good, bad = only(chat(Session(), 20).calls), only(chat(Session(), 20, **change).calls)
    assert good.cost_index is not None and bad.cost_index is not None
    assert list(waste(bad))[0] == cause
    # The healthy session is what is left when the waste is taken away.
    assert sum(waste(bad).values()) == pytest.approx(
        bad.cost_index - good.cost_index, rel=0.02, abs=1.5
    )
    # The suggested change gets most of it back, and says what it does to the content.
    fix = bad.fixes[0]
    assert (fix.cause, fix.content) == (cause, after)
    assert bad.cost_index - bad.fixes[-1].after > 0.5 * waste(bad)[cause]


def test_no_markers() -> None:
    good = only(chat(Session(), 20).calls)
    bad = only(chat(Session(markers=False), 20).calls)
    assert list(waste(bad)) == ["no_breakpoints"]
    assert bad.fixes[-1].after == pytest.approx(good.cost_index, abs=0.5)


def test_lookback_miss_is_found_and_fixed() -> None:
    # Turn 5 adds 30 blocks, so the next marker cannot see the last entry.
    report = only(chat(Session(), 12, blocks={5: 30}).calls)
    assert waste(report)["lookback_miss"] >= 1.0
    (finding,) = report.findings
    assert (finding.cause, finding.calls) == ("lookback_miss", [7])
    assert [f.cause for f in report.fixes] == ["lookback_miss"]


def test_many_parallel_tool_calls_are_one_lookback_position() -> None:
    session = Session()
    messages = [user("Start")]
    session.send(messages)
    ids = [f"t{n}" for n in range(30)]
    messages += [
        {"role": "assistant",
         "content": [{"type": "tool_use", "id": i, "name": "alpha", "input": {}} for i in ids]},
        {"role": "user",
         "content": [{"type": "tool_result", "tool_use_id": i, "content": "ok"} for i in ids]},
    ]  # fmt: skip
    session.send(messages)
    report = only(session.calls)
    assert report.hits == 1 and waste(report).keys() <= {"unread_writes"}


def test_sub_agents_started_together() -> None:
    session = Session()
    for n in range(6):
        session.send([user(f"Look at file {n}")], at=1000.0 + n / 10)
    report = only(session.calls)
    assert waste(report)["parallel_start"] > 50
    assert report.verdict == "expected_miss"
    fix = report.fixes[0]
    assert (fix.cause, fix.content) == ("parallel_start", "identical")
    one_by_one = Session()
    for n in range(6):
        one_by_one.send([user(f"Look at file {n}")])
    assert fix.after == pytest.approx(only(one_by_one.calls).cost_index, abs=0.5)


def test_compaction_is_shown_and_not_blamed() -> None:
    session = chat(Session(), 15)
    session.send([user("Summary of the work so far", 100), *step(99)])
    report = only(session.calls)
    assert report.findings == [] and report.verdict == "working"


def test_side_call_with_another_prompt() -> None:
    session = chat(Session(), 12)
    messages = session.calls[-1].request["messages"]
    session.send([*messages, *step(50)], system="You write short titles.", tools=[])
    report = only(session.calls)
    assert waste(report)["other_prompt"] > 1.0


def test_the_split_survives_json() -> None:
    report = only(chat(Session(), 8, pause_before=(4,)).calls)
    parts = json.loads(json.dumps(report.to_dict()))["parts"]
    assert sum(p["cost"] for p in parts) == pytest.approx(report.cost_index)
    assert {p["reason"] for p in parts if p["avoidable"]} >= {"idle_expiry"}


@pytest.mark.parametrize("provider,model", [("openai", "gpt-5.6-sol"), ("openai", "gpt-5.5"),
                                            ("gemini", "gemini-3.5-flash")])  # fmt: skip
def test_parts_add_up_for_automatic_caches(provider: str, model: str) -> None:
    calls = []
    for n in range(12):
        history = [{"role": "user", "content": f"Turn {i} " * 200} for i in range(n + 1)]
        request: dict[str, Any] = {"model": model}
        if provider == "gemini":
            parts = [{"role": "user", "parts": [{"text": h["content"]}]} for h in history]
            request |= {"contents": parts, "config": {"system_instruction": SYSTEM}}
        else:
            request["messages"] = [{"role": "system", "content": SYSTEM}, *history]
        at = 1000.0 + 10 * n + (9000 if n > 6 else 0)
        calls.append(RecordedCall(provider, model, request, at, at + 1))
    report = only(calls)
    assert "idle_expiry" in waste(report)


def test_instructions_after_the_input_are_booked() -> None:
    calls = []
    for n in range(6):
        history = [{"role": "user", "content": f"Turn {i} " * 100} for i in range(n + 1)]
        request = {"model": "gpt-6.2-sol", "instructions": SYSTEM, "input": history}
        calls.append(RecordedCall("openai", "gpt-6.2-sol", request, 1000.0 + n))
    report = only(calls)
    assert waste(report)["instructions_not_cached"] > 20
    assert [(f.cause, f.content) for f in report.fixes] == [
        ("instructions_not_cached", "normalised")
    ]


def test_one_unmarked_helper_prompt_does_not_fail_a_long_session() -> None:
    session = chat(Session(), 40)
    session.markers = False
    for n in range(2):
        session.send([user(f"Title {n}")], system="You write titles. " * 250, tools=[])
    report = only(session.calls)
    assert report.verdict == "working"
    assert [(f.cause, f.minor) for f in report.findings] == [("no_breakpoints", True)]


def test_a_fix_that_does_not_pay_is_reported() -> None:
    report = only(chat(Session(), 40, pause_before=(1,)).calls)
    assert all(f.helps == (f.after <= f.before - 0.5) for f in report.fixes)


def test_a_changed_setting_loses_the_messages() -> None:
    session = chat(Session(), 12)
    for call in session.calls[6:]:
        call.request["tool_choice"] = {"type": "any"}
    report = only(session.calls)
    assert waste(report)["settings_changed"] >= 1.0
    (finding,) = report.findings
    assert (finding.where, finding.calls) == ("tool_choice", [7])


def test_a_default_setting_is_no_change() -> None:
    session = chat(Session(), 12)
    for call in session.calls[6:]:
        call.request |= {
            "tool_choice": {"type": "auto"},
            "thinking": {"type": "adaptive", "display": "summarized"},
            "output_config": {"effort": "medium"},
        }
    assert only(session.calls).findings == []


def test_the_first_image_is_a_cost_and_not_a_fault() -> None:
    session = chat(Session(), 12)
    image = {"type": "image", "source": {"type": "base64", "data": "AAAA"}}
    messages = session.calls[-1].request["messages"]
    session.send([*messages, {"role": "user", "content": [image]}])
    report = only(session.calls)
    assert report.findings == []
    assert "first_image" in {p.reason for p in report.parts}


def test_a_word_changed_in_an_old_message_costs_the_whole_message() -> None:
    """One edited word used to turn a long message into new text, and the loss into zero."""
    session, still = Session(), Session()
    messages: list[dict[str, Any]] = [user("Read this contract.", 700)]
    for number in range(4):
        still.send(messages)
        edited = copy.deepcopy(messages)
        edited[0]["content"][0]["text"] = (
            f"Sent {number} turns ago. " + (messages[0]["content"][0]["text"])
        )
        session.send(edited)
        messages += step(number)
    report, healthy = only(session.calls), only(still.calls)
    assert report.verdict == "broken"
    assert [(f.cause, f.minor) for f in report.findings] == [("history_rewritten", False)]
    assert waste(report)["history_rewritten"] > 0.05 * (report.cost_index or 0)
    assert healthy.verdict == "working"


def test_a_note_that_leaves_with_the_next_message_is_fine() -> None:
    """The advised place for changing text: behind the marker, in the newest message."""
    session = Session()
    messages: list[dict[str, Any]] = [user("Question one", 60)]
    for number in range(6):
        noted = copy.deepcopy(messages)
        noted[-1]["content"][-1]["cache_control"] = MARK
        noted[-1]["content"].append({"type": "text", "text": f"The time is 10:{number:02d}."})
        session.send(noted, mark_last=False)
        messages += step(number)
    assert only(session.calls).verdict == "working"


def test_the_same_tools_with_changed_text_are_a_finding() -> None:
    """A user's name in a tool description. A new conversation with other tools is fine."""
    session, other = Session(), Session()
    for number in range(4):
        named = copy.deepcopy(TOOLS)
        named[0]["description"] += f" The user is number {number}."
        session.send([user(f"Question {number}")], tools=named)
        other.send([user(f"Question {number}")], tools=TOOLS[: 2 + number % 2])
    assert "tools_changed" in [f.cause for f in only(session.calls).findings]
    assert "tools_changed" not in [f.cause for f in only(other.calls).findings]


def test_hints_that_do_not_fail_the_check() -> None:
    """Another model, another cache key, another effort: said aloud, and not priced."""
    calls = []
    messages: list[dict[str, Any]] = [{"role": "user", "content": "Start"}]
    for number in range(6):
        model = "gpt-5.6-sol" if number % 2 else "gpt-5.4"
        request = {
            "model": model, "prompt_cache_key": f"key-{number}",
            "reasoning_effort": "low" if number < 3 else "high",
            "messages": [{"role": "system", "content": SYSTEM}, *copy.deepcopy(messages)],
        }  # fmt: skip
        calls.append(RecordedCall("openai", model, request, 10.0 * number))
        messages += [{"role": "assistant", "content": f"Reply {number}"},
                     {"role": "user", "content": f"Next {number}"}]  # fmt: skip
    for report in diagnose(calls):
        text = " ".join(report.notes)
        assert "Models do not share" in text
        assert "prompt_cache_key changes" in text
        assert "reasoning effort changes" in text
        assert report.verdict != "broken"


def test_no_hints_for_a_plain_session() -> None:
    session = chat(Session(), 5)
    assert only(session.calls).notes == []
