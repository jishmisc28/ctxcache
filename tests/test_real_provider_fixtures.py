"""B-027 Item 1: Verify ctxcache usage normalization against live & official docs-example provider fixtures."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

import ctxcache
from ctxcache.adapters.anthropic import parse_anthropic_usage
from ctxcache.adapters.bedrock import parse_bedrock_converse_usage
from ctxcache.adapters.openai import parse_openai_usage
from ctxcache.ledger import Ledger

FIXTURES = Path(__file__).parent / "fixtures" / "real"


def _load(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def test_bedrock_nova_converse_live_fixture() -> None:
    fx = _load("bedrock-nova-converse-live.json")
    assert fx["source"] == "live"
    u1 = parse_bedrock_converse_usage(fx["turn_1_write"])
    assert u1.uncached == fx["turn_1_write"]["inputTokens"]
    assert u1.write == fx["turn_1_write"]["cacheWriteInputTokens"]
    assert u1.read == fx["turn_1_write"]["cacheReadInputTokens"]
    assert u1.output == fx["turn_1_write"]["outputTokens"]
    assert u1.total_input == u1.uncached + u1.write + u1.read

    u2 = parse_bedrock_converse_usage(fx["turn_2_read"])
    assert u2.uncached == fx["turn_2_read"]["inputTokens"]
    assert u2.read == fx["turn_2_read"]["cacheReadInputTokens"]
    assert u2.write == fx["turn_2_read"]["cacheWriteInputTokens"]
    assert u2.output == fx["turn_2_read"]["outputTokens"]


def test_claude_1h_nonstreaming_live_fixture() -> None:
    fx = _load("claude-1h-nonstreaming-live.json")
    assert fx["source"] == "live"
    u = parse_anthropic_usage(fx["usage"])
    assert u.uncached == 2
    assert u.write == 3784
    assert u.read == 0
    assert u.output == 4
    assert u.write_5m == 0
    assert u.write_1h == 3784


def test_claude_5m_nonstreaming_docs_example() -> None:
    fx = _load("claude-5m-nonstreaming-docs-example.json")
    assert fx["source"] == "docs-example"
    u = parse_anthropic_usage(fx["usage"])
    assert u.uncached == 50
    assert u.write == 2048
    assert u.read == 0
    assert u.output == 120
    assert u.write_5m == 2048
    assert u.write_1h == 0


def test_claude_streaming_sync_and_async_docs_examples(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CTXCACHE_HOME", str(tmp_path))
    monkeypatch.setenv("CTXCACHE_TRACE_DIR", str(tmp_path))
    for fname, exp_5m, exp_1h, exp_out in [
        ("claude-5m-streaming-sync-docs-example.json", 2048, 0, 85),
        ("claude-1h-streaming-sync-docs-example.json", 0, 4096, 64),
    ]:
        fx = _load(fname)
        assert fx["source"] == "docs-example"

        events = fx["events"]

        class _SyncMessages:
            __module__ = "anthropic.resources.messages"

            def __init__(self, evs: list[Any]) -> None:
                self._evs = evs

            def create(self, **kwargs: Any) -> Any:
                return iter(self._evs)

        class _SyncClient:
            __module__ = "anthropic"

            def __init__(self, evs: list[Any]) -> None:
                self.messages = _SyncMessages(evs)

        wrapped = ctxcache.wrap(_SyncClient(events), mode="observe")
        list(
            wrapped.messages.create(
                model="claude-sonnet-4-5", messages=[], stream=True, session_id=fname
            )
        )
        row = Ledger().list_calls(fname)[-1]
        assert row["write_tokens"] == exp_5m + exp_1h
        assert row["output_tokens"] == exp_out

    async def _run_async(fname: str, exp_5m: int, exp_1h: int, exp_out: int) -> None:
        fx = _load(fname)
        assert fx["source"] == "docs-example"

        async def _aiter() -> Any:
            for ev in fx["events"]:
                yield ev

        class _AsyncMessages:
            __module__ = "anthropic.resources.messages"

            async def create(self, **kwargs: Any) -> Any:
                return _aiter()

        class _AsyncClient:
            __module__ = "anthropic"

            def __init__(self) -> None:
                self.messages = _AsyncMessages()

        wrapped = ctxcache.wrap(_AsyncClient(), mode="observe")
        stream = await wrapped.messages.create(
            model="claude-sonnet-4-5", messages=[], stream=True, session_id=fname
        )
        async for _ in stream:
            pass
        row = Ledger().list_calls(fname)[-1]
        assert row["write_tokens"] == exp_5m + exp_1h
        assert row["output_tokens"] == exp_out

    asyncio.run(_run_async("claude-5m-streaming-async-docs-example.json", 2048, 0, 90))
    asyncio.run(_run_async("claude-1h-streaming-async-docs-example.json", 0, 4096, 72))


def test_openai_chat_completions_and_responses_docs_examples() -> None:
    chat_fx = _load("openai-chat-completions-docs-example.json")
    u_chat = parse_openai_usage(chat_fx["usage"])
    assert u_chat.read == 1920
    assert u_chat.uncached == 2006 - 1920
    assert u_chat.output == 300

    resp_fx = _load("openai-responses-docs-example.json")
    u_resp = parse_openai_usage(resp_fx["usage"])
    assert u_resp.read == 1792
    assert u_resp.uncached == 2048 - 1792
    assert u_resp.output == 128
