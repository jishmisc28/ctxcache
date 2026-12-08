"""Assert that ctxcache's ledger cost model matches live receipt costs for cache writes and reads.

Covers:
1. Amazon Nova Pro on AWS Bedrock (cache writes billed at 0.00x = $0.00/1M per AWS Cost Explorer 2026-12-06/07; reads at 0.25x = $0.20/1M).
2. Anthropic Claude Sonnet 4.5 (cache writes billed at 1.25x input = $3.75/1M, reads at 0.10x = $0.30/1M).
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

from ctxcache.cost import compute_call_cost

RECEIPT = (
    Path(__file__).resolve().parent.parent / "bench" / "live" / "2026-12-05-nova-pro-10turn.json"
)


def test_nova_pro_report_cost_matches_receipt():
    data = json.loads(RECEIPT.read_text())
    calls = data["with_wrap"]["calls"]

    # Turn 1: writes 3,738 prefix tokens (billed at $0.00/1M per AWS Cost Explorer)
    c1 = calls[0]
    cost1 = compute_call_cost(
        provider="bedrock",
        model="amazon.nova-pro-v1:0",
        read_tokens=c1["cache_read_input_tokens"],
        write_tokens=c1["cache_write_input_tokens"],
        uncached_tokens=c1["input_tokens"],
        output_tokens=c1["output_tokens"],
    )
    assert cost1.actual_cost == Decimal("0.00007280")

    # Turn 2: reads 3,738 prefix tokens (billed at 0.25x input)
    c2 = calls[1]
    cost2 = compute_call_cost(
        provider="bedrock",
        model="amazon.nova-pro-v1:0",
        read_tokens=c2["cache_read_input_tokens"],
        write_tokens=c2["cache_write_input_tokens"],
        uncached_tokens=c2["input_tokens"],
        output_tokens=c2["output_tokens"],
    )
    assert cost2.actual_cost == Decimal("0.00082040")
    assert cost2.actual_cost == Decimal(c2["usd"])

    # Turn 1 (free cache write) costs less than Turn 2 (0.25x cache read), 2-turn sum == $0.00089320
    assert cost1.actual_cost < cost2.actual_cost
    assert cost1.actual_cost + cost2.actual_cost == Decimal("0.00089320")


def test_anthropic_cache_write_uses_surcharge_rate():
    # Anthropic claude-sonnet-4-5: input=$3/1M, write=1.25x ($3.75/1M), read=0.10x ($0.30/1M), output=$15/1M
    write_cost = compute_call_cost(
        provider="anthropic",
        model="claude-sonnet-4-5",
        read_tokens=0,
        write_tokens=4000,
        uncached_tokens=20,
        output_tokens=10,
    )
    # 4000 * 3.75/1M + 20 * 3.00/1M + 10 * 15.00/1M = 0.015 + 0.00006 + 0.00015 = 0.01521000
    assert write_cost.actual_cost == Decimal("0.01521000")
    # Write surcharge means actual_cost > uncached_baseline on a pure write turn
    assert write_cost.actual_cost > write_cost.uncached_baseline

    read_cost = compute_call_cost(
        provider="anthropic",
        model="claude-sonnet-4-5",
        read_tokens=4000,
        write_tokens=0,
        uncached_tokens=20,
        output_tokens=10,
    )
    # 4000 * 0.30/1M + 20 * 3.00/1M + 10 * 15.00/1M = 0.0012 + 0.00006 + 0.00015 = 0.00141000
    assert read_cost.actual_cost == Decimal("0.00141000")
    assert write_cost.actual_cost > read_cost.actual_cost
