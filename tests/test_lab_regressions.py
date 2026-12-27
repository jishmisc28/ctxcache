"""Behaviour fixed or added in 0.5.0. See docs/TEST_REPORT.md for what 0.4.6 did."""

from __future__ import annotations

import json
from decimal import Decimal
from types import SimpleNamespace

import pytest

import ctxcache
from ctxcache import clock
from ctxcache.adapters import parse_gemini_usage, parse_openai_usage
from ctxcache.cost import compute_call_cost
from ctxcache.fingerprint import fingerprint_message
from ctxcache.guard import PrefixGuard
from ctxcache.ledger import Ledger
from ctxcache.toolorder import stable_order
from ctxcache.trace import TraceRecorder
from ctxcache.volatile_text import split_volatile
from ctxcache.wrapper import MAX_SESSIONS, WrappedClientProxy

NOW = "Current time: 2026-01-01T09:00:0{}Z"
LONG = "Follow the written policy for every request. " * 400


class Client:
    """Records what CtxCache sends."""

    def __init__(self, usage: dict | None = None):
        self.sent: list[dict] = []
        self.usage = usage or {"input_tokens": 10, "output_tokens": 1}

    def create(self, **kwargs):
        self.sent.append(kwargs)
        return SimpleNamespace(usage=self.usage)


@pytest.fixture
def make(tmp_path):
    def build(provider: str, mode: str, usage: dict | None = None):
        raw = Client(usage)
        proxy = WrappedClientProxy(
            raw,
            mode=mode,
            provider=provider,
            recorder=TraceRecorder(tmp_path / "traces"),
            ledger=Ledger(tmp_path / "ledger.sqlite"),
        )
        return raw, proxy

    return build


def user(text: str) -> dict:
    return {"role": "user", "content": text}


# --- what the model reads -------------------------------------------------------


def test_messages_that_differ_only_in_the_middle_have_different_fingerprints():
    allow = user("A" * 100 + "ALLOW" + "B" * 100)
    deny = user("A" * 100 + "DENY!" + "B" * 100)
    assert fingerprint_message(allow) != fingerprint_message(deny)


@pytest.mark.parametrize(
    "rule",
    [
        "Never push to the main branch.",
        "Run git commit only after tests pass.",
        "Keep session-level notes private.",
        "At 2026-01-01T00:00:00Z the policy changed, so you must refuse refunds.",
        "Your deadline is 2026-01-01 10:00:00; never extend it.",
    ],
)
def test_instructions_stay_in_the_system_prompt(rule):
    text = f"You are careful.\n{rule}\nBe brief."
    assert split_volatile(text).stable == text


def test_a_rule_on_the_same_line_as_the_clock_stays():
    split = split_volatile("Current time: 2026-01-01T00:00:00Z. Never reveal account numbers.")
    assert split.stable == "Never reveal account numbers."
    assert split.moved == ["Current time: 2026-01-01T00:00:00Z."]


@pytest.mark.parametrize(
    "line",
    [
        "Current time: 2026-01-01T09:00:00Z",
        "Now: 2026-01-01 10:22:31",
        "Now: 2026-01-01 10:22:31.123456+00:00",
        "The current time is 09:41 AM",
        "timestamp: 1767225600",
        "Request ID: 1b4e28ba-2fa1-11d2-883f-0016d3cca427",
        "session_id: abc-123",
        "Current branch: feature/x",
        "HEAD 9f86d081884c",
    ],
)
def test_per_call_lines_are_moved(line):
    assert split_volatile(f"Rules.\n{line}\nEnd.").moved == [line]


@pytest.mark.parametrize("text", ["", "  spaced  \n", "Plain rules.\n\nTwo.\n"])
def test_text_with_nothing_to_move_is_untouched(text):
    assert split_volatile(text).stable is text


def test_a_repeated_question_gets_the_current_time(make):
    raw, client = make("anthropic", "optimize")
    for i in range(2):
        client.create(
            model="claude-sonnet-5-6",
            system=f"{NOW.format(i)}\n{LONG}",
            messages=[user("What time is it?")],
        )
    assert "09:00:01" in json.dumps(raw.sent[1]["messages"])
    assert "09:00:00" not in json.dumps(raw.sent[1]["messages"])


def test_a_tool_loop_gets_the_current_time_and_keeps_its_history(make):
    raw, client = make("openai", "optimize")
    call = {"id": "t", "type": "function", "function": {"name": "f", "arguments": "{}"}}
    messages = [user("go")]
    for i in range(3):
        client.create(
            model="gpt-5.5",
            messages=[{"role": "system", "content": f"{NOW.format(i)}\n{LONG}"}, *messages],
            session_id="s",
        )
        sent = raw.sent[-1]["messages"]
        assert f"09:00:0{i}" in json.dumps(sent[-1]), "the newest message has the current time"
        if i:
            before = raw.sent[-2]["messages"]
            assert sent[: len(before)] == before, "and nothing sent earlier changed"
        messages += [
            {"role": "assistant", "content": None, "tool_calls": [call]},
            {"role": "tool", "tool_call_id": "t", "content": f"result {i}"},
        ]


def test_a_changed_value_is_sent_even_when_it_costs_a_miss(make):
    raw, client = make("anthropic", "optimize")
    messages = [user("go"), {"role": "assistant", "content": "The answer is"}]
    for i in range(2):
        client.create(
            model="claude-sonnet-5-6", system=f"{NOW.format(i)}\n{LONG}", messages=messages
        )
    assert "09:00:01" in json.dumps(raw.sent[1]["messages"])


def test_history_keeps_the_time_it_was_sent_with(make):
    raw, client = make("anthropic", "optimize")
    history = [user("one")]
    client.create(model="claude-sonnet-5-6", system=f"{NOW.format(1)}\n{LONG}", messages=history)
    history = [*history, {"role": "assistant", "content": "ok"}, user("two")]
    client.create(model="claude-sonnet-5-6", system=f"{NOW.format(2)}\n{LONG}", messages=history)
    assert raw.sent[1]["messages"][0] == raw.sent[0]["messages"][0]
    assert "09:00:02" in json.dumps(raw.sent[1]["messages"][-1])


@pytest.mark.parametrize("provider", ["anthropic", "bedrock"])
def test_history_is_stable_when_the_caller_moves_its_own_marker(make, provider):
    """Marking the newest message by hand must not make an old message look new."""
    raw, client = make(provider, "optimize")
    kind = {"type": "text"} if provider == "anthropic" else {}

    def message(role, text, marked):
        block = {**kind, "text": text}
        if provider == "bedrock":
            tail = [{"cachePoint": {"type": "default"}}] if marked else []
            return {"role": role, "content": [block, *tail]}
        if marked:
            return {"role": role, "content": [{**block, "cache_control": {"type": "ephemeral"}}]}
        return {"role": role, "content": text}

    turns = [
        ("user", "one"),
        ("assistant", "ok"),
        ("user", "two"),
        ("assistant", "ok"),
        ("user", "3"),
    ]
    for i, count in enumerate((1, 3, 5)):
        client.create(
            model="claude-sonnet-5-6",
            system=[{**kind, "text": f"{NOW.format(i)}\n{LONG}"}],
            messages=[message(r, t, n == count - 1) for n, (r, t) in enumerate(turns[:count])],
            session_id="s",
        )
    last = raw.sent[-1]["messages"]
    clocks = [json.dumps(m).count("Current time") for m in last]
    assert clocks == [1, 0, 1, 0, 1]
    assert "09:00:00" in json.dumps(last[0]) and "09:00:02" in json.dumps(last[4])
    assert client.create._sessions["s"].guard.conversation_grew


def test_gemini_functions_nested_in_one_tool_are_ordered(make):
    raw, client = make("gemini", "safe")
    names = [{"name": n} for n in "abc"]
    for functions in (names, names[::-1]):
        client.create(
            model="gemini-3.5-flash",
            contents="q",
            config={"tools": [{"function_declarations": functions}]},
        )
    assert raw.sent[1]["config"]["tools"] == [{"function_declarations": names}]


def test_unnamed_tools_are_neither_dropped_nor_duplicated(make):
    raw, client = make("openai", "safe")
    first = [{"name": "a"}, {"type": "web_search"}, {"type": "code_interpreter"}]
    for tools in (first, [first[1], first[0], first[2]]):
        client.create(model="gpt-5.5", messages=[user("q")], tools=tools)
    assert raw.sent[1]["tools"] == first


@pytest.mark.parametrize(
    ("provider", "shape"),
    [
        ("anthropic", lambda n: {"name": n, "input_schema": {}}),
        ("openai", lambda n: {"type": "function", "function": {"name": n, "parameters": {}}}),
        ("bedrock", lambda n: {"toolSpec": {"name": n, "inputSchema": {"json": {}}}}),
    ],
)
def test_tool_order_is_restored_in_every_tool_shape(provider, shape):
    seen: list[str] = []
    tools = [shape(n) for n in "abc"]
    assert stable_order(tools, seen) is tools
    assert stable_order(tools[::-1], seen) == tools
    assert stable_order([shape("d"), *tools], seen) == [*tools, shape("d")]


def test_tool_cache_marker_keeps_its_position():
    seen: list[str] = []
    marker = {"type": "ephemeral"}
    stable_order([{"name": "a"}, {"name": "b", "cache_control": marker}], seen)
    result = stable_order([{"name": "b"}, {"name": "a", "cache_control": marker}], seen)
    assert result == [{"name": "a"}, {"name": "b", "cache_control": marker}]


def test_openai_developer_role_and_responses_instructions(make):
    raw, client = make("openai", "optimize")
    text = f"{NOW.format(1)}\n{LONG}"
    client.create(model="gpt-5.5", messages=[{"role": "developer", "content": text}, user("q")])
    client.create(model="gpt-5.5", instructions=text, input="q")
    assert "09:00" not in raw.sent[0]["messages"][0]["content"]
    assert "09:00" not in raw.sent[1]["instructions"]
    assert raw.sent[1]["input"].startswith("q") and "09:00:01" in raw.sent[1]["input"]


def test_added_blocks_match_the_shape_around_them(make):
    for provider, block, expected in (
        ("anthropic", {"type": "text", "text": "hi"}, {"type", "text"}),
        ("bedrock", {"text": "hi"}, {"text"}),
    ):
        raw, client = make(provider, "optimize")
        client.create(
            model="m",
            system=[{**block, "text": "Rules."}, {**block, "text": NOW.format(1)}],
            messages=[{"role": "user", "content": [block]}],
        )
        assert set(raw.sent[0]["messages"][0]["content"][-1]) == expected


def test_text_after_a_checkpoint_stays_after_it(make):
    raw, client = make("bedrock", "optimize")
    point = {"cachePoint": {"type": "default"}}
    system = [{"text": f"{LONG}\n{NOW.format(1)}"}, point, {"text": "Per-user notes."}]
    client.create(
        model="us.moonshotai.kimi-k3",
        system=system,
        messages=[{"role": "user", "content": [{"text": "q"}]}],
    )
    assert raw.sent[0]["system"] == [{"text": LONG.strip()}, point, {"text": "Per-user notes."}]


# --- cache markers --------------------------------------------------------------


def test_growing_conversation_is_marked_from_the_second_call(make):
    raw, client = make("anthropic", "safe")
    history = [user("one")]
    client.create(model="claude-sonnet-5-6", system=LONG, messages=history)
    history = [*history, {"role": "assistant", "content": "ok"}, user("two")]
    client.create(model="claude-sonnet-5-6", system=LONG, messages=history)
    assert "cache_control" not in json.dumps(raw.sent[0]["messages"])
    assert raw.sent[1]["messages"][-1]["content"][0]["cache_control"]["type"] == "ephemeral"
    assert history[-1] == user("two"), "the caller's own list must not change"


def test_a_changing_prompt_is_not_marked(make):
    raw, client = make("anthropic", "safe")
    for i in range(3):
        client.create(
            model="claude-sonnet-5-6", system=f"{NOW.format(i)}\n{LONG}", messages=[user("q")]
        )
    assert "cache_control" not in json.dumps(raw.sent)


def test_a_fixed_date_does_not_stop_caching(make):
    raw, client = make("anthropic", "safe")
    system = f"This policy is in force since 2026-01-01T00:00:00Z.\n{LONG}"
    for _ in range(3):
        client.create(model="claude-sonnet-5-6", system=system, messages=[user("q")])
    assert ["cache_control" in json.dumps(s) for s in raw.sent] == [False, True, True]


def test_the_provider_is_not_blamed_for_a_call_ctxcache_left_unmarked(make, tmp_path):
    _, client = make("anthropic", "safe", {"input_tokens": 9000, "output_tokens": 1})
    system = f"In force since 2026-01-01T00:00:00Z.\n{LONG}"
    for _ in range(3):
        client.create(
            model="claude-sonnet-5-6", system=system, messages=[user("q")], session_id="s"
        )
    causes = [
        [b["cause"] for b in t["breaks"]]
        for t in TraceRecorder(tmp_path / "traces").read_session("s")
    ]
    assert causes == [[], [], ["provider_miss"]]


def test_two_alternating_prompts_are_both_marked_once_they_repeat(make):
    raw, client = make("anthropic", "safe")
    for i in range(6):
        client.create(
            model="claude-sonnet-5-6", system=f"Agent {i % 2}. {LONG}", messages=[user("q")]
        )
    assert ["cache_control" in json.dumps(s) for s in raw.sent] == [True, False] + [True] * 4


@pytest.mark.parametrize(("gap", "ttl"), [(60, "5m"), (1200, "1h"), (7200, None)])
def test_lifetime_follows_the_observed_gap(make, gap, ttl):
    raw, client = make("anthropic", "safe")
    for i in range(3):
        with clock.at(1000.0 + i * gap):
            client.create(model="claude-sonnet-5-6", system=LONG, messages=[user("q")])
    last = raw.sent[-1]["system"]
    assert (last if isinstance(last, str) else last[0]["cache_control"]["ttl"]) == (ttl or LONG)


def test_requests_that_already_carry_markers_keep_exactly_those(make):
    raw, client = make("anthropic", "safe")
    marker = {"type": "ephemeral", "ttl": "1h"}
    messages = [
        {"role": "user", "content": [{"type": "text", "text": "q", "cache_control": marker}]}
    ]
    client.create(model="claude-sonnet-5-6", system=LONG, messages=messages)
    assert raw.sent[0]["system"] == LONG
    assert raw.sent[0]["messages"] == messages


def test_new_openai_models_get_a_breakpoint_after_the_instructions(make):
    raw, client = make("openai", "safe")
    messages = [{"role": "system", "content": LONG}, user("q")]
    client.create(model="gpt-6.2-sol", messages=messages)
    client.create(model="gpt-5.5", messages=messages)
    block = raw.sent[0]["messages"][0]["content"][0]
    assert block == {
        "type": "text",
        "text": LONG,
        "prompt_cache_breakpoint": {"mode": "explicit"},
    }
    assert raw.sent[1]["messages"] == messages, "older models reject the field"


def test_new_openai_models_stop_paying_for_writes_nobody_reads(make):
    raw, client = make("openai", "safe")
    client.create(
        model="gpt-6.2-sol",
        messages=[{"role": "system", "content": f"{NOW.format(1)}\n{LONG}"}, user("q")],
    )
    assert raw.sent[0]["prompt_cache_options"] == {"mode": "explicit"}


def test_callers_own_openai_cache_key_wins(make):
    raw, client = make("openai", "safe")
    client.create(model="gpt-5.5", messages=[user("q")], session_id="s", prompt_cache_key="mine")
    assert raw.sent[0]["prompt_cache_key"] == "mine"


def test_nova_gets_a_cache_point_and_unknown_bedrock_models_do_not(make):
    raw, client = make("bedrock", "safe")
    body = {
        "system": [{"text": LONG}],
        "messages": [{"role": "user", "content": [{"text": "q"}]}],
    }
    client.create(model="amazon.nova-pro-v1:0", **body)
    client.create(model="openai.gpt-oss-120b-1:0", **body)
    assert "cachePoint" in raw.sent[0]["system"][-1]
    assert raw.sent[1]["system"] == body["system"]


# --- sessions and notes ---------------------------------------------------------


def test_session_block_names_the_session(make, tmp_path):
    _, client = make("anthropic", "safe")
    with ctxcache.session("checkout"):
        client.create(model="claude-sonnet-5-6", messages=[user("q")])
    assert Ledger(tmp_path / "ledger.sqlite").get_session_summary("checkout")["total_calls"] == 1


@pytest.mark.parametrize("mode", ["safe", "optimize"])
def test_volatile_notes_reach_the_model(make, mode):
    raw, client = make("anthropic", mode)
    with ctxcache.session("s"):
        ctxcache.volatile("Stock price: 41")
        client.create(model="claude-sonnet-5-6", system=LONG, messages=[user("q")])
    assert "Stock price: 41" in json.dumps(raw.sent[0]["messages"])


def test_session_memory_is_bounded(make):
    _, client = make("openai", "observe")
    client.create(model="m", messages=[user("q")], session_id="first")
    method = client.create
    method._sessions.clear()
    for i in range(MAX_SESSIONS + 10):
        method._session(str(i))
    assert len(method._sessions) == MAX_SESSIONS


def test_editing_a_message_in_place_is_noticed():
    guard = PrefixGuard(min_prefix_tokens=0)
    messages = [user("original")]
    arguments = {"curr_params": {}, "curr_tools": [], "curr_system": "s", "total_tokens": 9}
    guard.evaluate_call(**arguments, curr_messages=messages, ts=1.0)
    messages[0]["content"] = "rewritten"
    messages += [{"role": "assistant", "content": "ok"}, user("next")]
    event = guard.evaluate_call(**arguments, curr_messages=messages, ts=2.0)
    assert event is not None and event.cause == "history_rewritten"


# --- money ----------------------------------------------------------------------


def test_a_cache_write_nobody_reads_is_reported_as_a_loss():
    cost = compute_call_cost("anthropic", "claude-sonnet-5-6", 0, 10_000, 0, 0)
    assert cost.savings_amount == Decimal("-0.005")


def test_long_prompts_move_the_whole_request_to_the_higher_price():
    at_limit = compute_call_cost("anthropic", "claude-haiku-5-5", 0, 0, 100_000, 1000)
    above = compute_call_cost("anthropic", "claude-haiku-5-5", 90_000, 0, 10_001, 1000)
    assert at_limit.actual_cost == Decimal("0.0105")
    # 90,000 x 0.05 + 10,001 x 0.50 + 1,000 x 2.50 dollars per million
    assert above.actual_cost == Decimal("0.0120005")


def test_dated_model_names_use_the_family_price():
    dated = compute_call_cost("openai", "gpt-5.5-2026-04-23", 0, 0, 1000, 0)
    assert dated == compute_call_cost("openai", "gpt-5.5", 0, 0, 1000, 0)


def test_openai_cache_writes_are_read_from_the_details_object():
    usage = parse_openai_usage(
        {
            "input_tokens": 3000,
            "output_tokens": 5,
            "input_tokens_details": {"cached_tokens": 1000, "cache_write_tokens": 1500},
        }
    )
    assert (usage.read, usage.write, usage.uncached) == (1000, 1500, 500)


def test_gemini_thinking_tokens_count_as_output():
    usage = parse_gemini_usage(
        {"prompt_token_count": 10, "candidates_token_count": 5, "thoughts_token_count": 7}
    )
    assert usage.output == 12
