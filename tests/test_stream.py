"""A streamed or awaited reply is counted when it finishes, not when it starts."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import ctxcache
from ctxcache.trace import TraceRecorder

_USAGE = {
    "prompt_tokens": 10,
    "completion_tokens": 2,
    "prompt_tokens_details": {"cached_tokens": 8},
}


def test_stream_is_counted_after_the_last_chunk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CTXCACHE_HOME", str(tmp_path))

    class ChatStream:
        def create(self, **kwargs: Any) -> Any:
            assert kwargs["stream"] is True

            def chunks() -> Any:
                yield SimpleNamespace(text="Hi")
                yield SimpleNamespace(usage=dict(_USAGE))

            return chunks()

    recorder = TraceRecorder(trace_dir=tmp_path)
    wrapped = ctxcache.wrap(ChatStream(), mode="observe", recorder=recorder)
    stream = wrapped.create(
        model="gpt-4o-mini",
        messages=[{"role": "user", "content": "Hello"}],
        stream=True,
        session_id="stream-1",
    )
    assert recorder.read_session("stream-1") == []
    texts = [chunk.text for chunk in stream if hasattr(chunk, "text")]
    assert texts == ["Hi"]
    usage = recorder.read_session("stream-1")[0]["usage"]
    assert usage["read"] == 8
    assert usage["uncached"] == 2
    assert usage["output"] == 2


def test_async_call_is_counted_after_await(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CTXCACHE_HOME", str(tmp_path))

    class ChatAsync:
        async def create(self, **_kwargs: Any) -> SimpleNamespace:
            return SimpleNamespace(usage=dict(_USAGE))

    recorder = TraceRecorder(trace_dir=tmp_path)
    wrapped = ctxcache.wrap(ChatAsync(), mode="observe", recorder=recorder)

    async def run() -> SimpleNamespace:
        return await wrapped.create(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": "Hello"}],
            session_id="async-1",
        )

    result = asyncio.run(run())
    assert result.usage["prompt_tokens"] == 10
    usage = recorder.read_session("async-1")[0]["usage"]
    assert usage["read"] == 8
    assert usage["output"] == 2


def test_bedrock_converse_stream_raw_events_sync_and_async(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Replay raw boto3 converse_stream events (including nested metadata.usage) through ctxcache.wrap."""
    import json

    from ctxcache.ledger import Ledger

    fixture = json.loads(
        Path("tests/fixtures/real/bedrock-nova-streaming-sync-live.json").read_text()
    )
    t1_usage = fixture["turn_1_write"]
    t2_usage = fixture["turn_2_read"]

    def make_events(usage_dict: dict[str, Any], reply_text: str) -> list[dict[str, Any]]:
        return [
            {"messageStart": {"role": "assistant"}},
            {"contentBlockDelta": {"delta": {"text": reply_text}, "contentBlockIndex": 0}},
            {"contentBlockStop": {"contentBlockIndex": 0}},
            {"messageStop": {"stopReason": "end_turn"}},
            {"metadata": {"usage": usage_dict, "metrics": {"latencyMs": 312}}},
        ]

    class FakeBedrockStreamClient:
        __module__ = "botocore.client"

        def __init__(self, async_mode: bool = False) -> None:
            self.async_mode = async_mode
            self.calls = 0

        def create(self, **kwargs: Any) -> Any:
            self.calls += 1
            evs = make_events(t1_usage if self.calls == 1 else t2_usage, f"OK {self.calls}")
            if self.async_mode:

                async def _agen() -> Any:
                    for ev in evs:
                        yield ev

                return _agen()
            return iter(evs)

    monkeypatch.setenv("CTXCACHE_HOME", str(tmp_path))

    # Sync replay
    sync_wrapped = ctxcache.wrap(FakeBedrockStreamClient(False), mode="optimize")
    for turn in (1, 2):
        list(
            sync_wrapped.create(
                model="amazon.nova-pro-v1:0",
                stream=True,
                session_id="nova-raw-sync",
                messages=[{"role": "user", "content": [{"text": f"Reply OK {turn}."}]}],
            )
        )
    ledger = Ledger()
    rows = ledger.list_calls(session_id="nova-raw-sync")
    assert len(rows) == 2
    assert rows[0]["write_tokens"] == 3770
    assert rows[1]["read_tokens"] == 3770
    assert round(float(rows[0]["cost_usd"]) + float(rows[1]["cost_usd"]), 8) == 0.00391560

    # Async replay
    async_wrapped = ctxcache.wrap(FakeBedrockStreamClient(True), mode="optimize")

    async def _run() -> None:
        for turn in (1, 2):
            ait = async_wrapped.create(
                model="amazon.nova-pro-v1:0",
                stream=True,
                session_id="nova-raw-async",
                messages=[{"role": "user", "content": [{"text": f"Reply OK {turn}."}]}],
            )
            async for _ in ait:
                pass

    asyncio.run(_run())
    arows = ledger.list_calls(session_id="nova-raw-async")
    assert len(arows) == 2
    assert arows[0]["write_tokens"] == 3770
    assert arows[1]["read_tokens"] == 3770
    assert round(float(arows[0]["cost_usd"]) + float(arows[1]["cost_usd"]), 8) == 0.00391560
