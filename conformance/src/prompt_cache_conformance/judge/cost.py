# Copied by scripts/sync_conformance.py from src/ctxcache/cost.py. Edit it there.
"""Cost model computing provider call costs in exact Decimal arithmetic (INV-13)."""

from __future__ import annotations

import functools
import re
import sys
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib


@dataclass(frozen=True)
class ModelPricing:
    input_price_per_token: Decimal
    output_price_per_token: Decimal
    read_multiplier: Decimal
    write_multiplier: Decimal
    min_prefix_tokens: int
    write_multiplier_1h: Decimal = Decimal("1.0")
    # The model accepts developer-placed OpenAI prompt_cache_breakpoint fields.
    explicit_breakpoints: bool = False
    # The model accepts Bedrock Converse cachePoint blocks.
    cache_points: bool = False
    instructions_after_input: bool = False
    # Some models charge the whole request more once its prompt passes a length.
    long_prompt_threshold: int | None = None
    long_input_price_per_token: Decimal | None = None
    long_output_price_per_token: Decimal | None = None

    def prices_for(self, prompt_tokens: int) -> tuple[Decimal, Decimal]:
        """(input, output) price per token for a request with this prompt length."""
        if (
            self.long_prompt_threshold is not None
            and prompt_tokens > self.long_prompt_threshold
            and self.long_input_price_per_token is not None
            and self.long_output_price_per_token is not None
        ):
            return self.long_input_price_per_token, self.long_output_price_per_token
        return self.input_price_per_token, self.output_price_per_token


@dataclass(frozen=True)
class CallCost:
    """Cost of one call. ``savings_amount`` is negative when caching cost more.

    A cache write costs more than plain input on several providers. Before 0.5.0
    that loss was reported as zero, which overstated savings when summed.
    """

    actual_cost: Decimal
    uncached_baseline: Decimal
    savings_amount: Decimal
    cost_ratio: Decimal


_DATE_SUFFIX = re.compile(r"-(?:\d{8}|\d{4}-\d{2}-\d{2})$")
_providers_cache: dict[str, Any] | None = None


def load_providers_toml(path: str | Path | None = None) -> dict[str, Any]:
    global _providers_cache
    if path is None and _providers_cache is not None:
        return _providers_cache

    if path is None:
        data_path = Path(__file__).parent / "data" / "providers.toml"
    else:
        data_path = Path(path)

    with open(data_path, "rb") as f:
        loaded: Any = tomllib.load(f)
    data = {str(key): value for key, value in loaded.items()}

    if path is None:
        _providers_cache = data
    return data


def get_model_pricing(provider: str, model: str) -> ModelPricing:
    """Lookup pricing parameters for a given provider and model from providers.toml."""
    providers_data = load_providers_toml()
    providers_dict = providers_data.get("providers", {})
    if provider not in providers_dict:
        raise KeyError(
            f"Provider '{provider}' not found in providers.toml. Configured providers: {list(providers_dict.keys())}"
        )

    provider_info = providers_dict[provider]
    models_dict = provider_info.get("models", {})
    if model not in models_dict:
        model = _DATE_SUFFIX.sub("", model)  # "gpt-5.5-2026-04-23" is priced as "gpt-5.5"
    if model not in models_dict:
        # Cross-provider model lookup fallback
        for alt_prov, alt_info in providers_dict.items():
            if model in alt_info.get("models", {}):
                provider = alt_prov
                provider_info = alt_info
                models_dict = alt_info.get("models", {})
                break
        else:
            raise KeyError(
                f"Model '{model}' not configured for provider '{provider}' in providers.toml. Configured models: {list(models_dict.keys())}"
            )

    model_info = models_dict[model]

    # Multipliers & minimums: model-level override or provider-level default
    if "read_multiplier" in model_info:
        read_mult = Decimal(str(model_info["read_multiplier"]))
    elif "read_multiplier" in provider_info:
        read_mult = Decimal(str(provider_info["read_multiplier"]))
    else:
        raise KeyError(f"read_multiplier missing for {provider}/{model} in providers.toml")

    if "write_multiplier" in model_info:
        write_mult = Decimal(str(model_info["write_multiplier"]))
    elif "write_multiplier" in provider_info:
        write_mult = Decimal(str(provider_info["write_multiplier"]))
    else:
        raise KeyError(f"write_multiplier missing for {provider}/{model} in providers.toml")

    if "write_multiplier_1h" in model_info:
        write_mult_1h = Decimal(str(model_info["write_multiplier_1h"]))
    elif "write_multiplier_1h" in provider_info:
        write_mult_1h = Decimal(str(provider_info["write_multiplier_1h"]))
    else:
        write_mult_1h = write_mult

    if "min_prefix_tokens" in model_info:
        min_prefix = int(model_info["min_prefix_tokens"])
    elif "min_prefix_tokens" in provider_info:
        min_prefix = int(provider_info["min_prefix_tokens"])
    else:
        raise KeyError(f"min_prefix_tokens missing for {provider}/{model} in providers.toml")

    # Prices in toml are per million tokens
    if "input_price_per_million" not in model_info or "output_price_per_million" not in model_info:
        raise KeyError(
            f"Pricing per million tokens missing for {provider}/{model} in providers.toml"
        )

    in_per_m = Decimal(str(model_info["input_price_per_million"]))
    out_per_m = Decimal(str(model_info["output_price_per_million"]))

    million = Decimal("1000000")
    p_in = in_per_m / million
    p_out = out_per_m / million

    return ModelPricing(
        input_price_per_token=p_in,
        output_price_per_token=p_out,
        read_multiplier=read_mult,
        write_multiplier=write_mult,
        min_prefix_tokens=min_prefix,
        write_multiplier_1h=write_mult_1h,
        explicit_breakpoints=bool(model_info.get("explicit_breakpoints", False)),
        instructions_after_input=bool(model_info.get("instructions_after_input", False)),
        cache_points=bool(model_info.get("cache_points", False)),
        long_prompt_threshold=(
            int(model_info["long_prompt_threshold"])
            if "long_prompt_threshold" in model_info
            else None
        ),
        long_input_price_per_token=_per_token(model_info, "long_input_price_per_million"),
        long_output_price_per_token=_per_token(model_info, "long_output_price_per_million"),
    )


def _per_token(model_info: dict[str, Any], key: str) -> Decimal | None:
    value = model_info.get(key)
    return Decimal(str(value)) / Decimal("1000000") if value is not None else None


@functools.lru_cache(maxsize=256)
def min_prefix_tokens(provider: str, model: str) -> int | None:
    """Smallest prompt this model caches, or None when it is not in the table."""
    try:
        return get_model_pricing(provider, model).min_prefix_tokens
    except KeyError:
        return None


@functools.lru_cache(maxsize=256)
def supports_explicit_breakpoints(provider: str, model: str) -> bool:
    """True for models known to accept OpenAI explicit cache breakpoints."""
    try:
        return get_model_pricing(provider, model).explicit_breakpoints
    except KeyError:
        return False


@functools.lru_cache(maxsize=256)
def instructions_after_input(provider: str, model: str) -> bool:
    """True where top-level ``instructions`` are placed after the input and never cached."""
    try:
        return get_model_pricing(provider, model).instructions_after_input
    except KeyError:
        return False


@functools.lru_cache(maxsize=256)
def supports_cache_points(provider: str, model: str) -> bool:
    """True for Bedrock models known to accept cachePoint blocks. Others reject them."""
    try:
        return get_model_pricing(provider, model).cache_points
    except KeyError:
        return False


@functools.lru_cache(maxsize=256)
def cache_hit_saves_money(provider: str, model: str) -> bool | None:
    """Whether reading a prefix costs less than writing it again on every call.

    False on Amazon Nova, where a cache write is listed at $0 and a read is not: a
    prompt that changes on every call then costs less than one that hits. None when
    the model has no price here and its provider's models differ.
    """
    try:
        pricing = get_model_pricing(provider, model)
    except KeyError:
        return None if provider == "bedrock" else True
    return pricing.read_multiplier < min(pricing.write_multiplier, Decimal(1))


def compute_call_cost(
    provider: str,
    model: str,
    read_tokens: int,
    write_tokens: int,
    uncached_tokens: int,
    output_tokens: int,
    write_5m_tokens: int = 0,
    write_1h_tokens: int = 0,
) -> CallCost:
    """Compute exact cost in USD for a single call and its uncached baseline (INV-13).

    Formula:
    call_cost = p_in * (r * read + w * write + uncached) + p_out * output
    uncached_baseline = p_in * (read + write + uncached) + p_out * output
    """
    pricing = get_model_pricing(provider, model)

    read_dec = Decimal(read_tokens)
    write_dec = Decimal(write_tokens)
    uncached_dec = Decimal(uncached_tokens)
    output_dec = Decimal(output_tokens)

    # Actual cost with caching discounts and write premiums
    if write_5m_tokens > 0 or write_1h_tokens > 0:
        w5_dec = Decimal(write_5m_tokens)
        w1h_dec = Decimal(write_1h_tokens)
        rem_write = max(Decimal("0"), write_dec - w5_dec - w1h_dec)
        write_1h_mult = pricing.write_multiplier_1h
        effective_write = pricing.write_multiplier * (w5_dec + rem_write) + write_1h_mult * w1h_dec
    else:
        effective_write = pricing.write_multiplier * write_dec

    p_in, p_out = pricing.prices_for(read_tokens + write_tokens + uncached_tokens)
    effective_input_tokens = pricing.read_multiplier * read_dec + effective_write + uncached_dec
    actual_cost = (p_in * effective_input_tokens) + (p_out * output_dec)

    # Uncached baseline (no cache hits or writes)
    total_input_tokens = read_dec + write_dec + uncached_dec
    uncached_baseline = (p_in * total_input_tokens) + (p_out * output_dec)

    savings_amount = uncached_baseline - actual_cost
    cost_ratio = (
        actual_cost / uncached_baseline if uncached_baseline > Decimal("0") else Decimal("1")
    )

    return CallCost(
        actual_cost=actual_cost.quantize(Decimal("0.00000001"), rounding=ROUND_HALF_UP),
        uncached_baseline=uncached_baseline.quantize(Decimal("0.00000001"), rounding=ROUND_HALF_UP),
        savings_amount=savings_amount.quantize(Decimal("0.00000001"), rounding=ROUND_HALF_UP),
        cost_ratio=cost_ratio.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP),
    )
