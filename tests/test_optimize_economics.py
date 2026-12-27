"""optimize moves text only when a cache hit is worth having."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from ctxcache.cost import cache_hit_saves_money
from ctxcache.wrapper import WrappedClientProxy

RULES = "Follow the policy. " * 1500


class Raw:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    def create(self, **request: Any) -> SimpleNamespace:
        self.sent.append(request)
        return SimpleNamespace(usage={})


def _send(tmp_path: Any, monkeypatch: Any, provider: str, model: str, rules: str) -> dict[str, Any]:
    monkeypatch.setenv("CTXCACHE_HOME", str(tmp_path))
    raw = Raw()
    client: Any = WrappedClientProxy(raw, mode="optimize", provider=provider)
    text = f"Current time: 2026-01-01T09:00:01Z\n{rules}"
    system: Any = [{"text": text}] if provider == "bedrock" else text
    client.create(model=model, system=system, messages=[{"role": "user", "content": "q"}])
    return raw.sent[0]


@pytest.mark.parametrize(
    "provider,model,moves",
    [
        ("anthropic", "claude-sonnet-5-6", True),
        ("anthropic", "a-model-released-tomorrow", True),
        ("bedrock", "us.moonshotai.kimi-k3", True),
        ("bedrock", "amazon.nova-pro-v1:0", False),  # writes are free, reads are not
        ("bedrock", "openai.gpt-oss-120b-1:0", False),  # no cached price at all
        ("bedrock", "a-model-released-tomorrow", False),  # no price to judge by
    ],
)
def test_a_clock_moves_only_where_a_hit_is_cheaper(
    provider: str, model: str, moves: bool, tmp_path: Any, monkeypatch: Any
) -> None:
    sent = _send(tmp_path, monkeypatch, provider, model, RULES)
    assert ("Current time" in str(sent["messages"])) is moves
    assert ("Current time" in str(sent["system"])) is not moves


def test_a_prompt_under_the_minimum_is_left_alone(tmp_path: Any, monkeypatch: Any) -> None:
    sent = _send(tmp_path, monkeypatch, "anthropic", "claude-sonnet-5-6", "Be brief.")
    assert "Current time" in str(sent["system"])
    assert sent["messages"] == [{"role": "user", "content": "q"}]


def test_unknown_price_is_unknown() -> None:
    assert cache_hit_saves_money("bedrock", "new-model") is None
    assert cache_hit_saves_money("bedrock", "amazon.nova-micro-v1:0") is False
