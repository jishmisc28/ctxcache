"""Anthropic usage parser and adapter (INV-06)."""

from __future__ import annotations

from typing import Any

from ctxcache.adapters.base import NormalizedUsage


def parse_anthropic_usage(usage_obj: Any) -> NormalizedUsage:
    """Normalize Anthropic usage.

    The live Messages API reports ``input_tokens`` as the uncached tail.
    ``cache_read_input_tokens`` and ``cache_creation_input_tokens`` are
    extra, not a subset of that field. The gross input is the sum.
    """
    raw: dict[str, Any] = {}
    if hasattr(usage_obj, "model_dump"):
        raw = usage_obj.model_dump()
    elif isinstance(usage_obj, dict):
        raw = usage_obj
    else:
        raw = {k: getattr(usage_obj, k) for k in dir(usage_obj) if not k.startswith("_")}

    uncached = int(raw.get("input_tokens", 0) or 0)
    read = int(raw.get("cache_read_input_tokens", 0) or 0)
    write = int(raw.get("cache_creation_input_tokens", 0) or 0)
    output = int(raw.get("output_tokens", 0) or 0)

    cache_creation = raw.get("cache_creation")
    if isinstance(cache_creation, dict):
        write_5m = int(cache_creation.get("ephemeral_5m_input_tokens", 0) or 0)
        write_1h = int(cache_creation.get("ephemeral_1h_input_tokens", 0) or 0)
    elif cache_creation is not None:
        write_5m = int(getattr(cache_creation, "ephemeral_5m_input_tokens", 0) or 0)
        write_1h = int(getattr(cache_creation, "ephemeral_1h_input_tokens", 0) or 0)
    else:
        write_5m = 0
        write_1h = 0

    return NormalizedUsage(
        read=read,
        write=write,
        uncached=uncached,
        output=output,
        total_input=uncached + read + write,
        raw=raw,
        write_5m=write_5m,
        write_1h=write_1h,
    )
