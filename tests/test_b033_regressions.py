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


def test_hand_recompute_every_priced_model() -> None:
    """Recompute one call by hand for every priced model in providers.toml."""
    providers = load_providers_toml()["providers"]
    checked = 0
    for prov_name, prov_data in providers.items():
        models = prov_data.get("models", {})
        for model_name, cfg in models.items():
            inp = Decimal(str(cfg["input_price_per_million"]))
            out = Decimal(str(cfg["output_price_per_million"]))
            rm = Decimal(str(cfg.get("read_multiplier", prov_data.get("read_multiplier", 1.0))))
            wm = Decimal(str(cfg.get("write_multiplier", prov_data.get("write_multiplier", 1.0))))

            read_tok, write_tok, uncached_tok, out_tok = 2000, 1000, 500, 100
            million = Decimal("1000000")
            expected = (
                Decimal(uncached_tok) * inp / million
                + Decimal(read_tok) * inp * rm / million
                + Decimal(write_tok) * inp * wm / million
                + Decimal(out_tok) * out / million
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
            checked += 1
    assert checked >= 15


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
