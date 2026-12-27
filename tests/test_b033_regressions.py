"""Regression tests for B-033: OpenAI gpt-4o/gpt-4o-mini published pricing parity,
hand-verified cost per priced model, with_options re-wrapping, raw/streaming response
warnings, and unpriced model reporting."""

from __future__ import annotations

import argparse
import warnings
from decimal import Decimal
from types import SimpleNamespace

import ctxcache
from ctxcache.cli import cmd_report
from ctxcache.cost import compute_call_cost, load_providers_toml
from ctxcache.ledger import Ledger
from ctxcache.wrapper import _WARNED_UNWRAPPED_ATTRS


def test_gpt4o_exact_published_price() -> None:
    # OpenAI published: $2.50/M input, $1.25/M cached input (0.50x), $10.00/M output
    # 728 * 2.50e-6 + 3072 * 1.25e-6 + 8 * 10.00e-6
    # = 0.00182000 + 0.00384000 + 0.00008000 = 0.00574000
    cost = compute_call_cost(
        provider="openai",
        model="gpt-4o",
        read_tokens=3072,
        write_tokens=0,
        uncached_tokens=728,
        output_tokens=8,
    )
    assert cost.actual_cost == Decimal("0.00574000")


# Hardcoded published price table (input, cached_input, cache_write, output USD per 1M tokens,
# source URL, date read). Independent of providers.toml so a bad TOML edit always fails this test.
PUBLISHED_PRICES: list[tuple[str, str, str, str, str, str, str, str]] = [
    (
        "gemini",
        "gemini-2.5-flash",
        "0.30",
        "0.03",
        "0.30",
        "2.50",
        "https://ai.google.dev/gemini-api/docs/pricing",
        "2026-12-08",
    ),
    (
        "gemini",
        "gemini-2.5-flash-lite",
        "0.10",
        "0.01",
        "0.10",
        "0.40",
        "https://ai.google.dev/gemini-api/docs/pricing",
        "2026-12-08",
    ),
    (
        "gemini",
        "gemini-4-carbon",
        "4.00",
        "0.20",
        "4.00",
        "20.00",
        "https://ai.google.dev/gemini-api/docs/pricing",
        "2026-12-25",
    ),
    (
        "gemini",
        "gemini-4-neon",
        "3.00",
        "0.15",
        "3.00",
        "15.00",
        "https://ai.google.dev/gemini-api/docs/pricing",
        "2026-12-25",
    ),
    (
        "gemini",
        "gemini-helium",
        "1.50",
        "0.075",
        "1.50",
        "7.50",
        "https://ai.google.dev/gemini-api/docs/pricing",
        "2026-12-25",
    ),
    (
        "gemini",
        "gemini-4-hydrogen",
        "1.50",
        "0.075",
        "1.50",
        "7.50",
        "https://ai.google.dev/gemini-api/docs/pricing",
        "2026-12-25",
    ),
    (
        "gemini",
        "gemini-3.8-flash",
        "1.50",
        "0.15",
        "1.50",
        "7.50",
        "https://ai.google.dev/gemini-api/docs/pricing",
        "2026-12-27",
    ),
    (
        "gemini",
        "gemini-3.5-flash",
        "1.50",
        "0.15",
        "1.50",
        "9.00",
        "https://ai.google.dev/gemini-api/docs/pricing",
        "2026-12-08",
    ),
    (
        "anthropic",
        "claude-sonnet-4-5",
        "3.00",
        "0.30",
        "3.75",
        "15.00",
        "https://platform.claude.com/docs/en/build-with-claude/prompt-caching",
        "2026-12-08",
    ),
    (
        "anthropic",
        "claude-haiku-4-5",
        "1.00",
        "0.10",
        "1.25",
        "5.00",
        "https://platform.claude.com/docs/en/build-with-claude/prompt-caching",
        "2026-12-08",
    ),
    (
        "anthropic",
        "claude-opus-4-5",
        "5.00",
        "0.50",
        "6.25",
        "25.00",
        "https://platform.claude.com/docs/en/build-with-claude/prompt-caching",
        "2026-12-08",
    ),
    (
        "anthropic",
        "claude-sonnet-5-5",
        "2.00",
        "0.10",
        "2.50",
        "10.00",
        "https://platform.claude.com/docs/en/build-with-claude/prompt-caching",
        "2026-12-08",
    ),
    (
        "anthropic",
        "claude-opus-5-5",
        "4.00",
        "0.20",
        "5.00",
        "20.00",
        "https://platform.claude.com/docs/en/build-with-claude/prompt-caching",
        "2026-12-08",
    ),
    (
        "anthropic",
        "claude-fable-5-2",
        "8.00",
        "0.20",
        "10.00",
        "40.00",
        "https://platform.claude.com/docs/en/build-with-claude/prompt-caching",
        "2026-12-08",
    ),
    (
        "openai",
        "gpt-4o",
        "2.50",
        "1.25",
        "2.50",
        "10.00",
        "https://openai.com/api/pricing/",
        "2026-12-08",
    ),
    (
        "openai",
        "gpt-4o-mini",
        "0.15",
        "0.075",
        "0.15",
        "0.60",
        "https://openai.com/api/pricing/",
        "2026-12-08",
    ),
    (
        "bedrock",
        "amazon.nova-micro-v1:0",
        "0.035",
        "0.00875",
        "0.00",
        "0.140",
        "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonBedrock/20261111013037/us-east-1/index.json",
        "2026-11-11",
    ),
    (
        "bedrock",
        "amazon.nova-lite-v1:0",
        "0.060",
        "0.015",
        "0.00",
        "0.240",
        "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonBedrock/20261111013037/us-east-1/index.json",
        "2026-11-11",
    ),
    (
        "bedrock",
        "amazon.nova-pro-v1:0",
        "0.80",
        "0.20",
        "0.00",
        "3.20",
        "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonBedrock/20261111013037/us-east-1/index.json",
        "2026-11-11",
    ),
    (
        "bedrock",
        "openai.gpt-oss-120b-1:0",
        "0.15",
        "0.15",
        "0.15",
        "0.60",
        "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonBedrock/20261111013037/us-east-1/index.json",
        "2026-11-11",
    ),
    (
        "bedrock",
        "us.moonshotai.kimi-k3",
        "3.30",
        "0.33",
        "4.125",
        "16.50",
        "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonBedrock/20261111013037/us-east-1/index.json",
        "2026-11-11",
    ),
    (
        "bedrock",
        "moonshotai.kimi-k3",
        "3.30",
        "0.33",
        "4.125",
        "16.50",
        "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonBedrock/20261111013037/us-east-1/index.json",
        "2026-11-11",
    ),
    (
        "bedrock",
        "global.moonshotai.kimi-k3",
        "3.00",
        "0.30",
        "3.75",
        "15.00",
        "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonBedrock/20261111013037/us-east-1/index.json",
        "2026-11-11",
    ),
    (
        "bedrock",
        "us.xai.grok-4.7",
        "2.20",
        "0.55",
        "2.20",
        "6.60",
        "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonBedrock/20261111013037/us-east-1/index.json",
        "2026-11-11",
    ),
    (
        "bedrock",
        "xai.grok-4.7",
        "2.20",
        "0.55",
        "2.20",
        "6.60",
        "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonBedrock/20261111013037/us-east-1/index.json",
        "2026-11-11",
    ),
    (
        "bedrock",
        "us.xai.grok-4.6",
        "2.20",
        "0.55",
        "2.20",
        "6.60",
        "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonBedrock/20261111013037/us-east-1/index.json",
        "2026-11-11",
    ),
    (
        "bedrock",
        "xai.grok-4.6",
        "2.20",
        "0.55",
        "2.20",
        "6.60",
        "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonBedrock/20261111013037/us-east-1/index.json",
        "2026-11-11",
    ),
    (
        "anthropic",
        "claude-opus-5-6",
        "4.00",
        "0.20",
        "5.00",
        "20.00",
        "https://platform.claude.com/docs/en/about-claude/pricing",
        "2026-12-24",
    ),
    (
        "anthropic",
        "claude-sonnet-5-6",
        "2.00",
        "0.10",
        "2.50",
        "10.00",
        "https://platform.claude.com/docs/en/about-claude/pricing",
        "2026-12-24",
    ),
    (
        "anthropic",
        "claude-opus-5",
        "5.00",
        "0.50",
        "6.25",
        "25.00",
        "https://platform.claude.com/docs/en/about-claude/pricing",
        "2026-12-24",
    ),
    (
        "anthropic",
        "claude-sonnet-5",
        "2.00",
        "0.20",
        "2.50",
        "10.00",
        "https://platform.claude.com/docs/en/about-claude/pricing",
        "2026-12-24",
    ),
    (
        "anthropic",
        "claude-fable-5-1",
        "10.00",
        "0.25",
        "12.50",
        "50.00",
        "https://platform.claude.com/docs/en/about-claude/pricing",
        "2026-12-24",
    ),
    (
        "anthropic",
        "claude-fable-5",
        "10.00",
        "1.00",
        "12.50",
        "50.00",
        "https://platform.claude.com/docs/en/about-claude/pricing",
        "2026-12-24",
    ),
    (
        "anthropic",
        "claude-opus-4-8",
        "5.00",
        "0.50",
        "6.25",
        "25.00",
        "https://platform.claude.com/docs/en/about-claude/pricing",
        "2026-12-24",
    ),
    (
        "anthropic",
        "claude-opus-4-7",
        "5.00",
        "0.50",
        "6.25",
        "25.00",
        "https://platform.claude.com/docs/en/about-claude/pricing",
        "2026-12-24",
    ),
    (
        "anthropic",
        "claude-opus-4-6",
        "5.00",
        "0.50",
        "6.25",
        "25.00",
        "https://platform.claude.com/docs/en/about-claude/pricing",
        "2026-12-24",
    ),
    (
        "anthropic",
        "claude-sonnet-4-6",
        "3.00",
        "0.30",
        "3.75",
        "15.00",
        "https://platform.claude.com/docs/en/about-claude/pricing",
        "2026-12-24",
    ),
    (
        "anthropic",
        "claude-haiku-5-5",
        "0.10",
        "0.01",
        "0.125",
        "0.50",
        "https://platform.claude.com/docs/en/about-claude/pricing",
        "2026-12-24",
    ),
    (
        "openai",
        "gpt-6.3-astra",
        "8.00",
        "0.40",
        "10.00",
        "40.00",
        "https://developers.openai.com/api/docs/pricing",
        "2026-12-24",
    ),
    (
        "openai",
        "gpt-6.2-sol",
        "2.00",
        "0.10",
        "2.50",
        "10.00",
        "https://developers.openai.com/api/docs/pricing",
        "2026-12-24",
    ),
    (
        "openai",
        "gpt-6.1-terra",
        "1.00",
        "0.05",
        "1.25",
        "5.00",
        "https://developers.openai.com/api/docs/pricing",
        "2026-12-24",
    ),
    (
        "openai",
        "gpt-6-luna",
        "0.10",
        "0.01",
        "0.125",
        "0.50",
        "https://developers.openai.com/api/docs/pricing",
        "2026-12-24",
    ),
    (
        "openai",
        "gpt-6.2-astra",
        "8.00",
        "0.40",
        "10.00",
        "40.00",
        "https://developers.openai.com/api/docs/pricing",
        "2026-12-24",
    ),
    (
        "openai",
        "gpt-6-astra",
        "10.00",
        "1.00",
        "12.50",
        "50.00",
        "https://developers.openai.com/api/docs/pricing",
        "2026-12-24",
    ),
    (
        "openai",
        "gpt-6.1-sol",
        "2.00",
        "0.10",
        "2.50",
        "10.00",
        "https://developers.openai.com/api/docs/pricing",
        "2026-12-24",
    ),
    (
        "openai",
        "gpt-6-sol",
        "2.00",
        "0.20",
        "2.50",
        "10.00",
        "https://developers.openai.com/api/docs/pricing",
        "2026-12-24",
    ),
    (
        "openai",
        "gpt-5.6-sol",
        "5.00",
        "0.50",
        "6.25",
        "30.00",
        "https://developers.openai.com/api/docs/pricing",
        "2026-12-24",
    ),
    (
        "openai",
        "gpt-5.6-terra",
        "2.00",
        "0.20",
        "2.50",
        "12.00",
        "https://developers.openai.com/api/docs/pricing",
        "2026-12-24",
    ),
    (
        "openai",
        "gpt-5.6-luna",
        "0.20",
        "0.02",
        "0.25",
        "1.20",
        "https://developers.openai.com/api/docs/pricing",
        "2026-12-24",
    ),
    (
        "openai",
        "gpt-5.5",
        "5.00",
        "0.50",
        "5.00",
        "30.00",
        "https://developers.openai.com/api/docs/pricing",
        "2026-12-24",
    ),
    (
        "openai",
        "gpt-5.4",
        "2.50",
        "0.25",
        "2.50",
        "15.00",
        "https://developers.openai.com/api/docs/pricing",
        "2026-12-24",
    ),
    (
        "openai",
        "gpt-5.4-mini",
        "0.75",
        "0.075",
        "0.75",
        "4.50",
        "https://developers.openai.com/api/docs/pricing",
        "2026-12-24",
    ),
    (
        "openai",
        "gpt-5.4-nano",
        "0.20",
        "0.02",
        "0.20",
        "1.25",
        "https://developers.openai.com/api/docs/pricing",
        "2026-12-24",
    ),
    (
        "openai",
        "gpt-5.2",
        "1.75",
        "0.175",
        "1.75",
        "14.00",
        "https://developers.openai.com/api/docs/pricing",
        "2026-12-24",
    ),
    (
        "openai",
        "gpt-5.1",
        "1.25",
        "0.125",
        "1.25",
        "10.00",
        "https://developers.openai.com/api/docs/pricing",
        "2026-12-24",
    ),
    (
        "openai",
        "gpt-4.1",
        "2.00",
        "0.50",
        "2.00",
        "8.00",
        "https://developers.openai.com/api/docs/pricing",
        "2026-12-24",
    ),
]


def test_hand_recompute_every_priced_model() -> None:
    """Verify every priced model in providers.toml against an independent hardcoded price table."""
    providers = load_providers_toml()["providers"]
    toml_pairs = {
        (prov_name, model_name)
        for prov_name, prov_data in providers.items()
        for model_name in prov_data.get("models", {})
    }
    table_pairs = {(row[0], row[1]) for row in PUBLISHED_PRICES}
    assert toml_pairs == table_pairs, f"TOML/table mismatch: {toml_pairs ^ table_pairs}"

    million = Decimal("1000000")
    read_tok, write_tok, uncached_tok, out_tok = 2000, 1000, 500, 100
    for prov_name, model_name, inp_s, cached_s, write_s, out_s, _url, _date in PUBLISHED_PRICES:
        expected = (
            Decimal(uncached_tok) * Decimal(inp_s) / million
            + Decimal(read_tok) * Decimal(cached_s) / million
            + Decimal(write_tok) * Decimal(write_s) / million
            + Decimal(out_tok) * Decimal(out_s) / million
        )
        got = compute_call_cost(
            provider=prov_name,
            model=model_name,
            read_tokens=read_tok,
            write_tokens=write_tok,
            uncached_tokens=uncached_tok,
            output_tokens=out_tok,
        )
        assert got.actual_cost == expected, (
            f"{prov_name}/{model_name}: expected {expected}, got {got.actual_cost}"
        )


def test_with_options_rewraps_and_raw_streaming_warn_once(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("CTXCACHE_HOME", str(tmp_path))
    monkeypatch.setenv("CTXCACHE_TRACE_DIR", str(tmp_path))
    _WARNED_UNWRAPPED_ATTRS.clear()

    class FakeCompletions:
        __module__ = "openai.resources.chat.completions.completions"

        def create(self, **kwargs):
            return SimpleNamespace(
                usage={
                    "prompt_tokens": 3800,
                    "completion_tokens": 8,
                    "prompt_tokens_details": {"cached_tokens": 3072},
                }
            )

    class FakeChat:
        __module__ = "openai.resources.chat.chat"

        def __init__(self) -> None:
            self.completions = FakeCompletions()

    class FakeOpenAI:
        __module__ = "openai._client"

        def __init__(self, timeout: float = 30.0) -> None:
            self.timeout = timeout
            self.chat = FakeChat()
            self.with_raw_response = SimpleNamespace(chat="raw")
            self.with_streaming_response = SimpleNamespace(chat="stream")

        def with_options(self, *, timeout: float = 10.0) -> FakeOpenAI:
            return FakeOpenAI(timeout=timeout)

    wrapped = ctxcache.wrap(FakeOpenAI(), mode="optimize")
    opted = wrapped.with_options(timeout=5.0)
    assert opted.chat.completions.create.provider == "openai"

    opted.chat.completions.create(
        model="gpt-4o",
        session_id="b033-with-options",
        messages=[{"role": "user", "content": "hi"}],
    )
    rows = Ledger().list_calls("b033-with-options")
    assert len(rows) == 1
    assert rows[0]["cost_usd"] == "0.00574000"

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        _ = wrapped.with_raw_response
        _ = wrapped.with_raw_response
        _ = wrapped.with_streaming_response
        _ = wrapped.with_streaming_response
    assert len(caught) == 2


def test_unpriced_model_reported_as_not_priced(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.setenv("CTXCACHE_HOME", str(tmp_path))
    monkeypatch.setenv("CTXCACHE_TRACE_DIR", str(tmp_path))

    class FakeCompletions:
        __module__ = "openai.resources.chat.completions.completions"

        def create(self, **kwargs):
            return SimpleNamespace(usage={"prompt_tokens": 1000, "completion_tokens": 50})

    class FakeChat:
        __module__ = "openai.resources.chat.chat"

        def __init__(self) -> None:
            self.completions = FakeCompletions()

    class FakeOpenAI:
        __module__ = "openai._client"

        def __init__(self) -> None:
            self.chat = FakeChat()

    wrapped = ctxcache.wrap(FakeOpenAI(), mode="observe")
    wrapped.chat.completions.create(
        model="gpt-unknown-model-99",
        session_id="b033-unpriced",
        messages=[{"role": "user", "content": "hi"}],
    )
    rows = Ledger().list_calls("b033-unpriced")
    assert rows[0]["priced"] == 0

    rc = cmd_report(argparse.Namespace(session="b033-unpriced", ledger=None))
    assert rc == 0
    out = capsys.readouterr().out
    assert "not priced: 1 call(s)" in out
    assert "not priced" in out


def test_readme_sonnet55_quickstart_produces_dollar_total_in_report(
    tmp_path, monkeypatch, capsys
) -> None:
    """B-035 item 3: README Anthropic quickstart (claude-sonnet-5-5) reports a real dollar total.

    Uses inline typed usage dicts with a fake client (not a recorded live usage block).
    """
    monkeypatch.setenv("CTXCACHE_HOME", str(tmp_path))
    monkeypatch.setenv("CTXCACHE_TRACE_DIR", str(tmp_path))

    usages = [
        {
            "input_tokens": 12,
            "cache_creation_input_tokens": 3811,
            "cache_read_input_tokens": 0,
            "output_tokens": 2,
        },
        {
            "input_tokens": 12,
            "cache_creation_input_tokens": 0,
            "cache_read_input_tokens": 3811,
            "output_tokens": 2,
        },
    ]

    class FakeMessages:
        __module__ = "anthropic.resources.messages"

        def create(self, **kwargs):
            return SimpleNamespace(usage=usages.pop(0))

    class FakeAnthropic:
        __module__ = "anthropic._client"

        def __init__(self) -> None:
            self.messages = FakeMessages()

    client = ctxcache.wrap(FakeAnthropic(), mode="optimize")
    for i in (1, 2):
        client.messages.create(
            model="claude-sonnet-5-5",
            max_tokens=64,
            session_id="b035-sonnet55",
            system=f"{ctxcache.examples.LONG_SYSTEM}\nCurrent time: 2026-12-08T11:00:0{i}Z",
            messages=[{"role": "user", "content": f"Reply OK {i}."}],
        )

    rc = cmd_report(argparse.Namespace(session="b035-sonnet55", ledger=None))
    assert rc == 0
    out = capsys.readouterr().out
    assert "not priced" not in out
    assert "total cost: $0.00999660 USD" in out


def test_replay_claude_1h_live_receipts_exact_match(tmp_path, monkeypatch) -> None:
    """B-036 item 1: Replay all 12 calls in bench/live/2026-12-01-claude-models.json through
    ctxcache.wrap using write_multiplier_1h from providers.toml; every call must match the
    receipt's usd to the last digit."""
    import json
    from pathlib import Path

    monkeypatch.setenv("CTXCACHE_HOME", str(tmp_path))
    monkeypatch.setenv("CTXCACHE_TRACE_DIR", str(tmp_path))

    receipt_path = (
        Path(__file__).resolve().parent.parent / "bench" / "live" / "2026-12-01-claude-models.json"
    )
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))

    for idx, entry in enumerate(receipt["calls"], start=1):
        usage_payload = {
            "input_tokens": entry["input_tokens"],
            "cache_creation_input_tokens": entry["cache_write_input_tokens"],
            "cache_read_input_tokens": entry["cache_read_input_tokens"],
            "output_tokens": entry["output_tokens"],
            "cache_creation": {
                "ephemeral_5m_input_tokens": 0,
                "ephemeral_1h_input_tokens": entry["cache_write_input_tokens"],
            },
        }

        class _FakeMessages:
            __module__ = "anthropic.resources.messages"

            def __init__(self, payload: dict[str, object]) -> None:
                self._payload = payload

            def create(self, **kwargs):
                return SimpleNamespace(usage=self._payload)

        class _FakeAnthropic:
            __module__ = "anthropic._client"

            def __init__(self, payload: dict[str, object]) -> None:
                self.messages = _FakeMessages(payload)

        sid = f"receipt-1h-{idx}"
        wrapped = ctxcache.wrap(_FakeAnthropic(usage_payload), mode="observe")
        wrapped.messages.create(
            model=entry["model"],
            max_tokens=16,
            session_id=sid,
            messages=[{"role": "user", "content": "ok"}],
        )
        row = Ledger().list_calls(sid)[-1]
        assert Decimal(row["cost_usd"]) == Decimal(entry["usd"]), (
            f"{entry['model']} {entry['call']}: got {row['cost_usd']}, expected {entry['usd']}"
        )
