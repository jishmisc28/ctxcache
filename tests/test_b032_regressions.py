"""Regression tests for B-032: OpenAI SDK module detection, unreported stream usage,
unwrapped passthrough warnings, and version parity."""

from __future__ import annotations

import argparse
import warnings
from types import SimpleNamespace

import ctxcache
from ctxcache.cli import cmd_report
from ctxcache.ledger import Ledger
from ctxcache.wrapper import _WARNED_UNWRAPPED_ATTRS


def test_version_matches_rc() -> None:
    assert ctxcache.__version__ == "0.4.6rc1"


def test_openai_module_detection_sets_provider_and_keeps_prompt_cache_key(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setenv("CTXCACHE_HOME", str(tmp_path))
    monkeypatch.setenv("CTXCACHE_TRACE_DIR", str(tmp_path))

    sent_kwargs: list[dict] = []

    class FakeCompletions:
        __module__ = "openai.resources.chat.completions.completions"

        def create(self, **kwargs):
            sent_kwargs.append(dict(kwargs))
            return SimpleNamespace(
                usage={
                    "prompt_tokens": 3800,
                    "completion_tokens": 8,
                    "prompt_tokens_details": {"cached_tokens": 3072},
                }
            )

        def parse(self, **kwargs):
            return {"parsed": True}

    class FakeChat:
        __module__ = "openai.resources.chat.chat"

        def __init__(self) -> None:
            self.completions = FakeCompletions()

    class FakeOpenAI:
        __module__ = "openai._client"

        def __init__(self) -> None:
            self.chat = FakeChat()

    wrapped = ctxcache.wrap(FakeOpenAI(), mode="optimize")
    assert wrapped.chat.completions.create.provider == "openai"
    assert wrapped.chat.completions.create.api == "chat"

    wrapped.chat.completions.create(
        model="gpt-4o",
        session_id="b032-mod-detect",
        messages=[
            {"role": "system", "content": ctxcache.examples.LONG_SYSTEM},
            {"role": "user", "content": "Reply OK"},
        ],
    )
    assert "prompt_cache_key" in sent_kwargs[0]
    assert "session_id" not in sent_kwargs[0]

    rows = Ledger().list_calls("b032-mod-detect")
    assert len(rows) == 1
    assert rows[0]["provider"] == "openai"
    assert float(rows[0]["cost_usd"]) > 0
    assert rows[0]["usage_reported"] == 1


def test_stream_without_usage_marked_unreported_and_counted_in_report(
    tmp_path, monkeypatch, capsys
) -> None:
    monkeypatch.setenv("CTXCACHE_HOME", str(tmp_path))
    monkeypatch.setenv("CTXCACHE_TRACE_DIR", str(tmp_path))

    class FakeCompletions:
        __module__ = "openai.resources.chat.completions.completions"

        def create(self, **kwargs):
            def _gen():
                yield SimpleNamespace(
                    choices=[SimpleNamespace(delta=SimpleNamespace(content="OK"))]
                )

            return _gen()

    class FakeChat:
        __module__ = "openai.resources.chat.chat"

        def __init__(self) -> None:
            self.completions = FakeCompletions()

    class FakeOpenAI:
        __module__ = "openai._client"

        def __init__(self) -> None:
            self.chat = FakeChat()

    wrapped = ctxcache.wrap(FakeOpenAI(), mode="optimize")
    chunks = list(
        wrapped.chat.completions.create(
            model="gpt-4o",
            session_id="b032-no-usage",
            stream=True,
            messages=[{"role": "user", "content": "hi"}],
        )
    )
    assert len(chunks) == 1
    rows = Ledger().list_calls("b032-no-usage")
    assert rows[0]["usage_reported"] == 0

    rc = cmd_report(argparse.Namespace(session="b032-no-usage", ledger=None))
    assert rc == 0
    out = capsys.readouterr().out
    assert "usage not reported: 1 call(s)" in out


def test_unwrapped_passthrough_warns_once() -> None:
    _WARNED_UNWRAPPED_ATTRS.clear()

    class DummyMessages:
        def stream(self):
            return "raw-stream"

    class DummyClient:
        def __init__(self) -> None:
            self.messages = DummyMessages()
            self.beta = SimpleNamespace(chat="beta-chat")

    wrapped = ctxcache.wrap(DummyClient(), mode="safe")
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        _ = wrapped.messages.stream
        _ = wrapped.messages.stream
        _ = wrapped.beta
        _ = wrapped.beta
    assert len(caught) == 2
