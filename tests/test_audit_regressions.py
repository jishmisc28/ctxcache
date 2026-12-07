"""Regression tests for the 9 audit findings (pricing, sessions, TTL, streaming, replay, CLI)."""

from __future__ import annotations

import io
import json
from contextlib import redirect_stdout
from decimal import Decimal
from types import SimpleNamespace as Obj
from unittest.mock import patch

import pytest

import ctxcache
from ctxcache import trace as trace_mod
from ctxcache import wrapper
from ctxcache.cli import main
from ctxcache.compaction import compute_compaction_payback
from ctxcache.ledger import Ledger
from ctxcache.replay import replay_trace_file


@pytest.fixture(autouse=True)
def _reset_trace_recorder():
    trace_mod._default_recorder = None
    yield
    trace_mod._default_recorder = None


class _ChatCompletions:
    def create(self, **kwargs):
        return Obj(
            usage={
                "prompt_tokens": 5000,
                "completion_tokens": 80,
                "prompt_tokens_details": {"cached_tokens": 4096},
            }
        )


class _Responses:
    def create(self, **kwargs):
        return Obj(
            usage={
                "input_tokens": 5000,
                "output_tokens": 80,
                "input_tokens_details": {"cached_tokens": 4096},
            }
        )


class _AnthropicMessages:
    def __init__(self, respond):
        self.respond = respond

    def create(self, **kwargs):
        return self.respond()


def _usage(read=0, write=0, tail=0, output=0, **extra):
    return Obj(
        usage={
            "cache_read_input_tokens": read,
            "cache_creation_input_tokens": write,
            "input_tokens": tail,
            "output_tokens": output,
            **extra,
        }
    )


def test_1_anthropic_5m_and_1h_cache_write_pricing(tmp_path, monkeypatch):
    monkeypatch.setenv("CTXCACHE_HOME", str(tmp_path))
    monkeypatch.setenv("CTXCACHE_TRACE_DIR", str(tmp_path))
    for short, long_, expected in (
        (10000, 0, Decimal("0.03750000")),
        (0, 10000, Decimal("0.06000000")),
        (4000, 6000, Decimal("0.05100000")),
    ):
        sid = f"bill-{short}-{long_}"
        client = ctxcache.wrap(
            Obj(
                messages=_AnthropicMessages(
                    lambda s=short, l_=long_: _usage(
                        write=10000,
                        cache_creation={
                            "ephemeral_5m_input_tokens": s,
                            "ephemeral_1h_input_tokens": l_,
                        },
                    )
                )
            ),
            "observe",
        ).messages
        client.create(
            model="claude-sonnet-4-5",
            max_tokens=100,
            messages=[{"role": "user", "content": "test"}],
            session_id=sid,
        )
        row = Ledger().list_calls(sid)[-1]
        assert Decimal(row["cost_usd"]) == expected


def test_2_strict_mode_isolates_sessions(tmp_path, monkeypatch):
    monkeypatch.setenv("CTXCACHE_HOME", str(tmp_path))
    monkeypatch.setenv("CTXCACHE_TRACE_DIR", str(tmp_path))
    client = ctxcache.wrap(_ChatCompletions(), "safe", strict=True)
    client.create(
        model="gpt-4o",
        messages=[{"role": "user", "content": "apples " * 2000}],
        session_id="strict-a",
    )
    # Distinct session_id on the same wrapper must not raise history_rewritten
    client.create(
        model="gpt-4o",
        messages=[{"role": "user", "content": "berries " * 2000}],
        session_id="strict-b",
    )
    assert len(Ledger().list_calls("strict-b")) == 1


def test_3_expected_5m_ttl_expiry_reports_ttl_expired(tmp_path, monkeypatch):
    monkeypatch.setenv("CTXCACHE_HOME", str(tmp_path))
    monkeypatch.setenv("CTXCACHE_TRACE_DIR", str(tmp_path))
    system = [
        {
            "type": "text",
            "text": "Stable system context. " * 450,
            "cache_control": {"type": "ephemeral", "ttl": "5m"},
        }
    ]
    answers = iter([_usage(write=4000, tail=5), _usage(read=0, write=4000, tail=5)])
    client = ctxcache.wrap(Obj(messages=_AnthropicMessages(lambda: next(answers))), "safe").messages
    clock = Obj(time=lambda: 1000.0)
    with patch.object(wrapper, "time", clock):
        client.create(
            model="claude-sonnet-4-5",
            max_tokens=100,
            system=system,
            messages=[{"role": "user", "content": "test"}],
            session_id="ttl-5m-360",
        )
        clock.time = lambda: 1360.0
        client.create(
            model="claude-sonnet-4-5",
            max_tokens=100,
            system=system,
            messages=[{"role": "user", "content": "test"}],
            session_id="ttl-5m-360",
        )
    rows = [json.loads(line) for line in (tmp_path / "ttl-5m-360.jsonl").read_text().splitlines()]
    causes = [b["cause"] for b in rows[-1]["breaks"]]
    assert causes == ["ttl_expired"]


def test_4_compaction_payback_exact_crossover():
    plan = compute_compaction_payback(
        provider="anthropic",
        model="claude-sonnet-4-5",
        history_tokens=50000,
        summary_tokens=5000,
        expected_remaining_calls=8,
    )
    assert plan.payback_calls_k == 8
    assert plan.should_compact is True


def test_5_openai_responses_provider_and_usage(tmp_path, monkeypatch):
    monkeypatch.setenv("CTXCACHE_HOME", str(tmp_path))
    monkeypatch.setenv("CTXCACHE_TRACE_DIR", str(tmp_path))
    client = ctxcache.wrap(Obj(responses=_Responses()), "observe")
    client.responses.create(model="gpt-4o", input="hello", session_id="responses")
    row = Ledger().list_calls("responses")[-1]
    assert row["provider"] == "openai"
    assert row["read_tokens"] == 4096
    assert row["output_tokens"] == 80
    assert Decimal(row["cost_usd"]) > Decimal("0")


def test_6_sync_anthropic_streaming_preserves_usage(tmp_path, monkeypatch):
    monkeypatch.setenv("CTXCACHE_HOME", str(tmp_path))
    monkeypatch.setenv("CTXCACHE_TRACE_DIR", str(tmp_path))
    ans = _usage(read=4096, write=128, tail=12, output=80)
    events = [
        Obj(type="message_start", message=ans),
        Obj(type="message_delta", usage={"output_tokens": 80}),
        Obj(type="message_stop"),
    ]
    buf_client = ctxcache.wrap(Obj(messages=_AnthropicMessages(lambda: ans)), "observe").messages
    buf_client.create(
        model="claude-sonnet-4-5",
        max_tokens=100,
        messages=[{"role": "user", "content": "test"}],
        session_id="buffered",
    )
    stream_client = ctxcache.wrap(
        Obj(messages=_AnthropicMessages(lambda: iter(events))), "observe"
    ).messages
    got = list(
        stream_client.create(
            model="claude-sonnet-4-5",
            max_tokens=100,
            messages=[{"role": "user", "content": "test"}],
            session_id="stream",
            stream=True,
        )
    )
    assert got == events
    assert (
        Ledger().list_calls("stream")[-1]["cost_usd"]
        == Ledger().list_calls("buffered")[-1]["cost_usd"]
    )
    assert Ledger().list_calls("stream")[-1]["output_tokens"] == 80


def test_7_replay_reads_native_recorded_trace(tmp_path, monkeypatch):
    monkeypatch.setenv("CTXCACHE_HOME", str(tmp_path))
    monkeypatch.setenv("CTXCACHE_TRACE_DIR", str(tmp_path))
    client = ctxcache.wrap(_ChatCompletions(), "observe", record=True)
    for _ in range(2):
        client.create(
            model="gpt-4o",
            messages=[{"role": "user", "content": "repeated analysis context " * 480}],
            session_id="replay",
        )
    summary = replay_trace_file(tmp_path / "replay.jsonl", ["observe"], "openai", "gpt-4o")[0]
    assert summary.total_input > 0
    assert summary.read_tokens > 0


def test_8_and_9_observe_detects_system_changed_and_report_uses_trace_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("CTXCACHE_HOME", str(tmp_path))
    monkeypatch.setenv("CTXCACHE_TRACE_DIR", str(tmp_path))
    client = ctxcache.wrap(_ChatCompletions(), "observe")
    for word in ("version A ", "version B "):
        client.create(
            model="gpt-4o",
            system=word * 1100,
            messages=[{"role": "user", "content": "continue"}],
            session_id="obs-sys",
        )
    rows = [json.loads(line) for line in (tmp_path / "obs-sys.jsonl").read_text().splitlines()]
    assert [b["cause"] for b in rows[-1]["breaks"]] == ["system_changed"]

    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = main(["report", "--session", "obs-sys"])
    assert rc == 0
    assert "system_changed" in buf.getvalue()
