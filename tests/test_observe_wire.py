"""Observe must not add a field to the dict the client method receives.

OpenAI, Anthropic, and Gemini SDKs serialize that dict later. This file does not
compare those later bytes. Bedrock Converse serializes in this repo, so that
test also compares the JSON body.
"""

from __future__ import annotations

import json
import urllib.request
from types import SimpleNamespace
from typing import Any

import pytest

import ctxcache
from ctxcache.bedrock_converse import BedrockConverse


def _assert_no_injected_field(sent: dict[str, Any], original: dict[str, Any]) -> None:
    assert set(sent) - set(original) == set()
    assert set(original) - set(sent) <= {"session_id"}
    assert "prompt_cache_key" not in sent
    for key, value in sent.items():
        assert value is original[key]


class OpenAICompletions:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    def create(self, **kwargs: Any) -> SimpleNamespace:
        self.sent.append(kwargs)
        return SimpleNamespace(usage={"prompt_tokens": 3, "completion_tokens": 1})


class OpenAIChat:
    def __init__(self, completions: OpenAICompletions) -> None:
        self.completions = completions


class OpenAIRoot:
    def __init__(self) -> None:
        self._completions = OpenAICompletions()
        self.chat = OpenAIChat(self._completions)


class AnthropicMessages:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    def create(self, **kwargs: Any) -> SimpleNamespace:
        self.sent.append(kwargs)
        return SimpleNamespace(
            usage={"input_tokens": 3, "output_tokens": 1, "cache_read_input_tokens": 0}
        )


class AnthropicRoot:
    def __init__(self) -> None:
        self.messages = AnthropicMessages()


class GeminiModels:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    def generate_content(self, **kwargs: Any) -> SimpleNamespace:
        self.sent.append(kwargs)
        return SimpleNamespace(
            usage_metadata={"prompt_token_count": 3, "candidates_token_count": 1}
        )


class GeminiRoot:
    def __init__(self) -> None:
        self.models = GeminiModels()


@pytest.fixture
def isolated_home(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CTXCACHE_HOME", str(tmp_path))
    monkeypatch.setenv("CTXCACHE_TRACE_DIR", str(tmp_path))


def test_observe_openai_does_not_inject_a_field(isolated_home: None) -> None:
    root = OpenAIRoot()
    messages = [{"role": "user", "content": "hello"}]
    marker = object()
    original = {
        "model": "gpt-4o",
        "messages": messages,
        "temperature": 0,
        "custom_marker": marker,
        "session_id": "s",
    }
    before = set(original)
    wrapped = ctxcache.wrap(root, mode="observe")
    wrapped.chat.completions.create(**original)
    assert set(original) == before
    sent = root._completions.sent[0]
    _assert_no_injected_field(sent, original)
    assert sent["messages"] is messages
    assert sent["custom_marker"] is marker


def test_observe_anthropic_does_not_inject_a_field(isolated_home: None) -> None:
    root = AnthropicRoot()
    messages = [{"role": "user", "content": "hello"}]
    marker = object()
    original = {
        "model": "claude-3-5-sonnet-20241022",
        "system": "rules",
        "messages": messages,
        "custom_marker": marker,
        "session_id": "s",
    }
    before = set(original)
    wrapped = ctxcache.wrap(root, mode="observe")
    wrapped.messages.create(**original)
    assert set(original) == before
    sent = root.messages.sent[0]
    _assert_no_injected_field(sent, original)
    assert sent["messages"] is messages


def test_safe_anthropic_marks_the_system_block(isolated_home: None) -> None:
    """Safe keeps the system words and adds one cache_control marker."""

    class AnthropicMessages:
        def __init__(self) -> None:
            self.sent: list[dict[str, Any]] = []

        def create(self, **kwargs: Any) -> SimpleNamespace:
            self.sent.append(kwargs)
            return SimpleNamespace(
                usage={
                    "input_tokens": 2,
                    "cache_creation_input_tokens": 0,
                    "cache_read_input_tokens": 0,
                    "output_tokens": 1,
                }
            )

    class AnthropicRoot:
        def __init__(self) -> None:
            self.messages = AnthropicMessages()

    root = AnthropicRoot()
    rule = "The repository rule is stable. " * 400
    system = f"Current time: 2026-12-01T00:30:00\n{rule}"
    wrapped = ctxcache.wrap(root, mode="optimize")
    wrapped.messages.create(
        model="claude-sonnet-5-5",
        system=system,
        messages=[{"role": "user", "content": "ok"}],
    )
    sent = root.messages.sent[0]
    block = sent["system"][0]
    assert block["text"] == rule.strip()
    assert "Current time:" not in block["text"]
    assert block["cache_control"] == {"type": "ephemeral", "ttl": "5m"}
    assert sent["messages"][0]["content"] != "ok"


def test_observe_returns_live_anthropic_usage(isolated_home: None) -> None:
    """A real Haiku usage object must not raise after the provider has answered."""

    class Messages:
        def create(self, **kwargs: Any) -> SimpleNamespace:
            return SimpleNamespace(
                usage={
                    "input_tokens": 2,
                    "cache_creation_input_tokens": 6207,
                    "cache_read_input_tokens": 0,
                    "output_tokens": 4,
                }
            )

    class Root:
        def __init__(self) -> None:
            self.messages = Messages()

    wrapped = ctxcache.wrap(Root(), mode="observe")
    response = wrapped.messages.create(
        model="claude-haiku-5-5",
        system="rules",
        messages=[{"role": "user", "content": "ok"}],
    )
    assert response.usage["cache_creation_input_tokens"] == 6207


def test_observe_gemini_does_not_inject_a_field(isolated_home: None) -> None:
    root = GeminiRoot()
    contents = [{"role": "user", "parts": [{"text": "hello"}]}]
    marker = object()
    original = {
        "model": "gemini-2.5-flash",
        "contents": contents,
        "custom_marker": marker,
        "session_id": "s",
    }
    before = set(original)
    wrapped = ctxcache.wrap(root, mode="observe")
    wrapped.models.generate_content(**original)
    assert set(original) == before
    sent = root.models.sent[0]
    _assert_no_injected_field(sent, original)
    assert sent["contents"] is contents


def test_observe_bedrock_converse_does_not_inject_a_field(
    isolated_home: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: dict[str, Any] = {}

    class _Response:
        def read(self) -> bytes:
            return b'{"usage": {}}'

        def __enter__(self) -> _Response:
            return self

        def __exit__(self, *_args: object) -> bool:
            return False

    def _urlopen(request: urllib.request.Request, timeout: int = 0) -> _Response:
        captured["body"] = request.data
        return _Response()

    monkeypatch.setattr(urllib.request, "urlopen", _urlopen)
    seen: list[dict[str, Any]] = []

    class RecordingBedrock(BedrockConverse):
        def create(self, **kwargs: Any) -> SimpleNamespace:
            seen.append(kwargs)
            return super().create(**kwargs)

    messages = [{"role": "user", "content": [{"text": "ok"}]}]
    system = [{"text": "stable"}]
    original = {
        "model": "amazon.nova-micro-v1:0",
        "system": system,
        "messages": messages,
        "inferenceConfig": {"maxTokens": 8, "temperature": 0},
        "session_id": "s",
    }
    expected = {
        "system": system,
        "messages": messages,
        "inferenceConfig": {"maxTokens": 8, "temperature": 0},
    }
    before_body = json.dumps(expected, sort_keys=True)
    before = set(original)
    client = RecordingBedrock("https://example.invalid", "test-key")
    wrapped = ctxcache.wrap(client, mode="observe")
    wrapped.create(**original)
    assert set(original) == before
    _assert_no_injected_field(seen[0], original)
    assert seen[0]["messages"] is messages
    assert seen[0]["system"] is system
    assert json.loads(captured["body"].decode()) == expected
    assert json.dumps(json.loads(captured["body"].decode()), sort_keys=True) == before_body
    assert b"session_id" not in captured["body"]
    assert b"prompt_cache_key" not in captured["body"]
    assert b"test-key" not in captured["body"]
