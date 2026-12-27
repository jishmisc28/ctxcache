"""The documented rules, the price table, and the simulator must say the same thing."""

from __future__ import annotations

import json
from datetime import date
from typing import Any

import pytest

from ctxcache.capabilities import model_facts, rules
from ctxcache.cli import main
from ctxcache.cost import load_providers_toml
from ctxcache.lab import provider_model
from ctxcache.lab.provider_model import ProviderCacheModel


def rule(provider: str, topic: str) -> Any:
    return next(r["value"] for r in rules(provider) if r["topic"] == topic)


def test_every_rule_has_a_source_a_date_and_a_confidence() -> None:
    for r in rules():
        assert r["source"].startswith("https://")
        assert date.fromisoformat(r["checked"]) <= date.today()
        assert r["confidence"] in ("documented", "measured", "assumed")
    keys = [(r["provider"], r["topic"]) for r in rules()]
    assert len(keys) == len(set(keys))
    needed = {"activation", "lifetime_seconds", "usage_fields"}
    for provider in ("anthropic", "openai", "gemini"):
        assert needed <= {t for p, t in keys if p == provider}


def test_the_simulator_uses_the_documented_values() -> None:
    assert rule("anthropic", "lookback_blocks") == provider_model.LOOKBACK
    model = "claude-sonnet-5-6"
    text = "word " * 4000

    def request(markers: int) -> dict[str, Any]:
        mark = {"cache_control": {"type": "ephemeral"}}
        blocks = [{"type": "text", "text": f"{i}{text}", **mark} for i in range(markers)]
        return {"system": blocks, "messages": [{"role": "user", "content": "q"}]}

    limit = rule("anthropic", "max_markers")
    ProviderCacheModel("anthropic", model).call(request(limit), 0)
    with pytest.raises(ValueError):
        ProviderCacheModel("anthropic", model).call(request(limit + 1), 0)
    lifetime = rule("anthropic", "lifetime_seconds")
    for wait, hit in ((lifetime - 1, True), (lifetime + 1, False)):
        cache = ProviderCacheModel("anthropic", model)
        cache.call(request(1), 0)
        assert (cache.call(request(1), wait).read > 0) is hit


def test_the_price_table_agrees_with_the_rules() -> None:
    table = load_providers_toml()["providers"]
    assert table["anthropic"]["max_breakpoints"] == rule("anthropic", "max_markers")
    assert table["anthropic"]["default_ttl_seconds"] == rule("anthropic", "lifetime_seconds")
    assert table["openai"]["default_ttl_seconds"] == rule("openai", "lifetime_seconds")


def test_gemini_4_write_price_is_due_for_a_change() -> None:
    """Fails on the day Google's new price starts, so the table cannot go stale quietly."""
    due = date.fromisoformat(rule("gemini", "price_change"))
    write = load_providers_toml()["providers"]["gemini"]["models"]["gemini-4-neon"][
        "write_multiplier"
    ]
    if date.today() < due:
        assert write == 1.0
    else:
        assert write == 1.25, (
            "Gemini 4 cache writes cost 1.25x from 2027-01-12: update providers.toml"
        )


def test_an_unknown_model_is_reported_as_unknown(capsys: Any) -> None:
    assert model_facts("anthropic", "claude-next-9") is None
    assert main(["providers", "--model", "claude-next-9"]) == 4
    assert "unknown" in capsys.readouterr().out
    assert main(["providers", "anthropic", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)
