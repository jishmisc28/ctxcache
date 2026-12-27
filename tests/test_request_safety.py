"""Random requests: whatever ctxcache does, the model must get the same material."""

from __future__ import annotations

import copy
import json
import os
import tempfile
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from ctxcache.lab.correctness import check_request
from ctxcache.ledger import Ledger
from ctxcache.trace import TraceRecorder
from ctxcache.wrapper import WrappedClientProxy

LINES = st.sampled_from(
    [
        "Current time: 2026-01-01T09:00:00Z",
        "Request ID: 1b4e28ba-2fa1-11d2-883f-0016d3cca427",
        "Current branch: main",
        "Never push to main after 2026-01-01T09:00:00Z.",
        "Answer in French.",
        "",
        "  - keep   odd   spacing\t",
        "Policy text. " * 300,
    ]
)
SYSTEM = st.lists(LINES, max_size=5).map("\n".join)
TOOLS = st.lists(
    st.sampled_from(
        [
            {"name": "a"},
            {"name": "b", "x": 1},
            {"type": "web_search"},
            {"type": "bash", "name": "sh"},
        ]
    ),
    max_size=5,
)
TURNS = st.lists(st.sampled_from(["hi", "what time is it?", "x" * 5000]), min_size=1, max_size=4)


class Client:
    def __init__(self):
        self.sent = []

    def create(self, **kwargs):
        self.sent.append(kwargs)
        return SimpleNamespace(usage={"input_tokens": 5, "output_tokens": 1})


def wrap(raw, home, mode="optimize", provider="anthropic"):
    return WrappedClientProxy(
        raw,
        mode=mode,
        provider=provider,
        recorder=TraceRecorder(Path(home) / "t"),
        ledger=Ledger(Path(home) / "l.sqlite"),
    )


# HYPOTHESIS_MAX=3000 for a long search.
@settings(max_examples=int(os.environ.get("HYPOTHESIS_MAX", "200")), deadline=None)
@given(
    calls=st.lists(st.tuples(SYSTEM, TOOLS, TURNS), min_size=1, max_size=4),
    mode=st.sampled_from(["safe", "optimize"]),
    provider=st.sampled_from(["anthropic", "openai"]),
)
def test_nothing_is_lost_added_or_changed(calls, mode, provider):
    with tempfile.TemporaryDirectory() as home:
        raw = Client()
        client = wrap(raw, home, mode, provider)
        for system, tools, turns in calls:
            # OpenAI conversations here end some turns with a tool result.
            roles = ["user", "assistant", "tool" if provider == "openai" else "user", "assistant"]
            messages = [{"role": role, "content": t} for role, t in zip(roles, turns, strict=False)]
            request = {"model": "claude-sonnet-5-6", "messages": messages, "tools": tools}
            if provider == "anthropic":
                request["system"] = system
            else:
                request["model"] = "gpt-6.2-sol"
                request["messages"] = [{"role": "system", "content": system}, *messages]
            before = copy.deepcopy(request)
            client.create(session_id="s", **request)
            assert request == before, "the caller's objects changed"
            rule = "Never push to main after 2026-01-01T09:00:00Z."
            assert check_request(before, raw.sent[-1], rule if rule in system else "") == []


@pytest.mark.parametrize(
    "odd",
    [
        {"messages": []},
        {"messages": None},
        {"messages": [{"role": "user"}]},
        {"messages": [{"role": "user", "content": None}]},
        {"messages": [SimpleNamespace(role="user", content="q")]},
        {"messages": ({"role": "user", "content": "q"},)},
        {"messages": [{"role": "user", "content": "q"}], "system": None},
        {"messages": [{"role": "user", "content": "q"}], "tools": None},
        {
            "messages": [{"role": "assistant", "content": "prefill"}],
            "system": "Now: 2026-01-01T09:00:00Z",
        },
        {},
    ],
)
@pytest.mark.parametrize("mode", ["observe", "safe", "optimize"])
def test_unusual_requests_still_reach_the_provider(odd, mode, tmp_path):
    raw = Client()
    wrap(raw, tmp_path, mode).create(model="claude-sonnet-5-6", **odd)
    assert len(raw.sent) == 1
    assert set(raw.sent[0]) == {"model", *odd}
    if odd.get("system"):
        assert "09:00:00" in json.dumps(raw.sent[0])


def test_threads_sharing_a_client_lose_no_calls(tmp_path):
    raw = Client()
    client = wrap(raw, tmp_path)

    def work(n):
        for i in range(15):
            client.create(
                model="claude-sonnet-5-6",
                system=f"Current time: 2026-01-01T09:00:{i:02d}Z\n" + "Rules. " * 1000,
                messages=[{"role": "user", "content": f"{n}-{i}"}],
                session_id=f"s{n % 2}",
            )

    threads = [threading.Thread(target=work, args=(n,)) for n in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    booked = sum(len(Ledger(tmp_path / "l.sqlite").list_calls(s)) for s in ("s0", "s1"))
    assert len(raw.sent) == booked == 90
    for sent in raw.sent:
        assert sent["messages"][0]["content"].count("Current time") == 1
