"""OpenAI usage parser and adapter (INV-06)."""

from __future__ import annotations

from typing import Any

from ctxcache.adapters.base import NormalizedUsage


def parse_openai_usage(usage_obj: Any) -> NormalizedUsage:
    """Normalize OpenAI usage so read + write + uncached == prompt_tokens (INV-06)."""
    raw: dict[str, Any] = {}
    if hasattr(usage_obj, "model_dump"):
        raw = usage_obj.model_dump()
    elif isinstance(usage_obj, dict):
        raw = usage_obj
    else:
        raw = {k: getattr(usage_obj, k) for k in dir(usage_obj) if not k.startswith("_")}

    prompt_tokens = int(raw.get("prompt_tokens", raw.get("input_tokens", 0)) or 0)
    output = int(raw.get("completion_tokens", raw.get("output_tokens", 0)) or 0)

    # Read tokens from prompt_tokens_details.cached_tokens or input_tokens_details.cached_tokens (Responses API)
    details = raw.get("prompt_tokens_details") or raw.get("input_tokens_details") or {}
    if not isinstance(details, dict):
        details = {k: getattr(details, k, 0) for k in ("cached_tokens", "cache_write_tokens")}
    read = int(details.get("cached_tokens", 0) or 0)
    # GPT-5.6 and later bill cache writes and report them next to cached_tokens.
    write = int(details.get("cache_write_tokens") or raw.get("cache_write_tokens") or 0)
    uncached = max(0, prompt_tokens - read - write)

    return NormalizedUsage(
        read=read,
        write=write,
        uncached=uncached,
        output=output,
        total_input=prompt_tokens,
        raw=raw,
    )
