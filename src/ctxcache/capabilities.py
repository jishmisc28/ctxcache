"""``ctxcache providers``: the caching rules this version works from, and where they come from."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from ctxcache.cost import get_model_pricing, load_providers_toml

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib


def rules(provider: str | None = None) -> list[dict[str, Any]]:
    with open(Path(__file__).parent / "data" / "capabilities.toml", "rb") as handle:
        found: list[dict[str, Any]] = tomllib.load(handle)["rule"]
    return [r for r in found if provider in (None, r["provider"])]


def model_facts(provider: str, model: str) -> dict[str, Any] | None:
    """What is known about one model, or None. Unknown is an answer, not an error."""
    try:
        p = get_model_pricing(provider, model)
    except KeyError:
        return None
    million = 1_000_000
    info = load_providers_toml()["providers"][provider]
    return {
        "provider": provider,
        "model": model,
        "minimum_tokens": p.min_prefix_tokens,
        "input_usd_per_million": str((p.input_price_per_token * million).normalize()),
        "read_multiplier": str(p.read_multiplier),
        "write_multiplier": str(p.write_multiplier),
        "price_source": info.get("source_url"),
        "price_read": str(info.get("source_date")),
    }


def cmd_providers(args: argparse.Namespace) -> int:
    known = sorted({r["provider"] for r in rules()})
    if args.provider and args.provider not in known:
        print(f"unknown provider {args.provider}. Known: {', '.join(known)}")
        return 4
    if args.model:
        facts = next(
            (
                f
                for p in ([args.provider] if args.provider else known)
                if (f := model_facts(p, args.model))
            ),
            None,
        )
        if args.json:
            print(json.dumps(facts or {"model": args.model, "known": False}, indent=2))
        elif facts is None:
            print(
                f"{args.model}: unknown. It may cache or not. This version has no price or minimum for it."
            )
        else:
            print("\n".join(f"{k.replace('_', ' '):<24} {v}" for k, v in facts.items()))
        return 0 if facts else 4
    found = rules(args.provider)
    if args.json:
        print(json.dumps(found, indent=2, default=str))
        return 0
    for r in found:
        print(f"{r['provider']}  {r['topic'].replace('_', ' ')}: {r['value']}")
        print(f"    {r['detail']}")
        print(f"    {r['confidence']}, {r['checked']}, {r['source']}")
    return 0
