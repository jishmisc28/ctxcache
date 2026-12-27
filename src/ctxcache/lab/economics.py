"""Break-even arithmetic for prompt caching, in exact decimals."""

from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from ctxcache.cost import compute_call_cost, get_model_pricing, load_providers_toml


def break_even_reads(write_multiplier: Decimal, read_multiplier: Decimal) -> int | None:
    """Fewest full reads of one entry that pay for writing it. None if reads save nothing."""
    if read_multiplier >= 1:
        return None
    surcharge = write_multiplier - 1
    if surcharge <= 0:
        return 0
    return math.ceil(surcharge / (1 - read_multiplier))


@dataclass(frozen=True)
class Estimate:
    """Cost of ``calls`` identical-shape calls under three situations."""

    no_cache_usd: Decimal
    working_cache_usd: Decimal
    broken_cache_usd: Decimal  # the cache is written on every call and never read

    @property
    def saving_from_fixing(self) -> Decimal:
        return self.broken_cache_usd - self.working_cache_usd


def estimate(
    provider: str,
    model: str,
    *,
    prefix_tokens: int,
    new_tokens: int,
    output_tokens: int,
    calls: int,
    calls_per_entry: int = 50,
) -> Estimate:
    """Compare no caching, a working cache, and a cache broken on every call.

    ``calls_per_entry`` is how many calls one cache entry serves before it expires.
    """
    pricing = get_model_pricing(provider, model)
    cached = prefix_tokens if prefix_tokens >= pricing.min_prefix_tokens else 0
    rest = prefix_tokens - cached + new_tokens
    plain = compute_call_cost(provider, model, 0, 0, cached + rest, output_tokens).actual_cost
    write = compute_call_cost(provider, model, 0, cached, rest, output_tokens).actual_cost
    read = compute_call_cost(provider, model, cached, 0, rest, output_tokens).actual_cost
    writes = min(calls, math.ceil(calls / max(1, calls_per_entry)))
    return Estimate(
        no_cache_usd=plain * calls,
        working_cache_usd=write * writes + read * (calls - writes),
        broken_cache_usd=write * calls,
    )


def model_table() -> list[dict[str, Any]]:
    """Every priced model with its cache rules and break-even point."""
    rows = []
    for provider, info in load_providers_toml()["providers"].items():
        for model in info.get("models", {}):
            p = get_model_pricing(provider, model)
            million = Decimal(1_000_000)
            rows.append(
                {
                    "provider": provider,
                    "model": model,
                    "input_per_million": float(p.input_price_per_token * million),
                    "output_per_million": float(p.output_price_per_token * million),
                    "read_multiplier": float(p.read_multiplier),
                    "write_multiplier": float(p.write_multiplier),
                    "write_multiplier_1h": float(p.write_multiplier_1h)
                    if provider == "anthropic"
                    else None,
                    "min_prefix_tokens": p.min_prefix_tokens,
                    "break_even_reads": break_even_reads(p.write_multiplier, p.read_multiplier),
                    "long_prompt_threshold": p.long_prompt_threshold,
                }
            )
    return rows
