# CtxCache Production Examples

This directory contains executable, end-to-end integration examples for `ctxcache`.

## Overview of Examples

| Example | Description | Key Capabilities Demonstrated |
| :--- | :--- | :--- |
| **[`01_quickstart_openai.py`](01_quickstart_openai.py)** | Standard OpenAI / LiteLLM integration. | `wrap(client)`, `session()`, `volatile()` dynamic tagging. |
| **[`02_fastapi_streaming_service.py`](02_fastapi_streaming_service.py)** | Low-latency FastAPI streaming endpoint. | Async SSE streaming, per-stream cache metrics, clean service architecture. |
| **[`03_opentelemetry_tracing.py`](03_opentelemetry_tracing.py)** | OpenTelemetry observability & APM. | Span attributes, cache hit-rate calculation, Datadog/Phoenix tracing. |

For `ctxcache test`: [`first-test`](first-test) is a broken, a fixed, and a healthy app. [`text-to-sql`](text-to-sql) is an agent with tools, run through a scripted session.

## Running the Examples

All examples include self-contained mock clients, allowing them to run out-of-the-box without requiring live API keys or cloud credentials:

```bash
# 1. Quickstart multi-turn prompt caching
python examples/01_quickstart_openai.py

# 2. OpenTelemetry metrics
python examples/03_opentelemetry_tracing.py
```

To run against a live LLM endpoint, simply set your provider's API key:
```bash
export OPENAI_API_KEY="sk-..."
python examples/01_quickstart_openai.py
```
