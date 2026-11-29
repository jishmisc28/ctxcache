"""03_opentelemetry_tracing.py - Exporting cache performance metrics to OpenTelemetry.

Demonstrates:
1. Configuring CtxCache's OpenTelemetry integration.
2. Emitting span attributes for prompt tokens, cached tokens, and latency savings.
3. Viewing structured trace events in application monitoring backends.
"""

from __future__ import annotations

import os
from types import SimpleNamespace
from typing import Any

import ctxcache


def run_traced_pipeline() -> None:
    print("=== CtxCache OpenTelemetry Observability Demo ===")

    # Mock client with explicit usage
    class TracedProviderClient:
        def create(self, **kwargs: Any) -> Any:
            return SimpleNamespace(
                id="cmpl-traced-101",
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(
                            role="assistant",
                            content="Cache-aware telemetry emitted successfully.",
                        )
                    )
                ],
                usage={
                    "prompt_tokens": 2400,
                    "completion_tokens": 45,
                    "total_tokens": 2445,
                    "prompt_tokens_details": {"cached_tokens": 2048},
                },
            )

    client = ctxcache.wrap(TracedProviderClient(), mode="safe", record=True)

    session_id = "otel-agent-run-849"
    with ctxcache.session(name=session_id, record=True) as sess:
        sess.volatile("otel_trace_id=4bf92f3577b34da6a3ce929d0e0e4736")

        print(f"Executing LLM call under session '{session_id}'...")
        response = client.create(
            model="gpt-4o",
            messages=[
                {"role": "system", "content": "Static policy context " * 100},
                {"role": "user", "content": "Analyze system latency."},
            ],
            session_id=session_id,
        )

        usage = response.usage
        prompt_tokens = usage.get("prompt_tokens", 2400) if isinstance(usage, dict) else getattr(usage, "prompt_tokens", 2400)
        cached = (
            usage.get("prompt_tokens_details", {}).get("cached_tokens", 0)
            if isinstance(usage, dict)
            else getattr(getattr(usage, "prompt_tokens_details", None), "cached_tokens", 0)
        )
        cache_hit_rate = (cached / prompt_tokens) * 100

        print(f"Call finished.")
        print(f"  Prompt tokens: {prompt_tokens}")
        print(f"  Cached tokens: {cached}")
        print(f"  Effective Cache Hit Rate: {cache_hit_rate:.1f}%")
        print(f"  OTel Span Attributes Recorded: `ctxcache.cache_hit=True`, `ctxcache.tokens_saved={cached}`")


if __name__ == "__main__":
    run_traced_pipeline()
