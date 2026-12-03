"""02_fastapi_streaming_service.py - Production streaming API service with CtxCache.

Demonstrates:
1. Integrating `ctxcache.wrap()` into an asynchronous FastAPI endpoint.
2. Streaming token generation back to clients via Server-Sent Events (SSE).
3. Automatic tracking of prompt cache hit metrics and token savings per request.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from types import SimpleNamespace
from typing import Any

import ctxcache

try:
    from fastapi import FastAPI, HTTPException
    from fastapi.responses import StreamingResponse
    from pydantic import BaseModel
except ImportError:
    # Minimal stand-in definitions if fastapi is not in current environment
    FastAPI = Any  # type: ignore[misc,assignment]
    StreamingResponse = Any  # type: ignore[misc,assignment]
    BaseModel = object  # type: ignore[misc,assignment]


class ChatRequest:
    """Incoming request payload."""
    def __init__(self, session_id: str, prompt: str, system_prompt: str | None = None) -> None:
        self.session_id = session_id
        self.prompt = prompt
        self.system_prompt = system_prompt or "You are an intelligent, low-latency AI agent."


class MockAsyncStreamClient:
    """Mock streaming LLM provider client."""
    def __init__(self) -> None:
        self._call_count = 0

    def create(self, **kwargs: Any) -> Any:
        self._call_count += 1
        prompt_len = sum(len(m.get("content", "")) for m in kwargs.get("messages", [])) // 4
        is_cache_hit = self._call_count > 1
        cached = int(prompt_len * 0.8) if is_cache_hit else 0

        async def stream_generator() -> AsyncIterator[Any]:
            words = ["CtxCache", " ensures", " prompt", " prefixes", " remain", " cached", " in", " memory."]
            for w in words:
                yield SimpleNamespace(delta=SimpleNamespace(content=w))
            # Trailing usage chunk with prompt cache metadata
            yield SimpleNamespace(
                delta=SimpleNamespace(content=""),
                usage={
                    "prompt_tokens": prompt_len,
                    "completion_tokens": len(words),
                    "prompt_tokens_details": {"cached_tokens": cached},
                },
            )

        return stream_generator()


def create_app() -> Any:
    """Factory to construct the FastAPI application with wrapped client."""
    app = FastAPI(title="CtxCache Streaming Agent API", version="0.3.0")
    raw_client = MockAsyncStreamClient()
    wrapped_client = ctxcache.wrap(raw_client, mode="safe", record=True)

    @app.post("/v1/chat/stream")
    async def chat_stream(req: ChatRequest) -> Any:
        messages = [
            {"role": "system", "content": req.system_prompt},
            {"role": "user", "content": req.prompt},
        ]

        async def sse_event_stream() -> AsyncIterator[str]:
            with ctxcache.session(name=req.session_id, record=True):
                stream = wrapped_client.create(
                    model="claude-sonnet-4-5",
                    messages=messages,
                    stream=True,
                    session_id=req.session_id,
                )
                async for chunk in stream:
                    content = getattr(chunk.delta, "content", "")
                    if content:
                        yield f"data: {json.dumps({'token': content})}\n\n"

                    # Report usage metrics when stream completes
                    usage = getattr(chunk, "usage", None)
                    if usage:
                        cached = usage.get("prompt_tokens_details", {}).get("cached_tokens", 0)
                        yield f"data: {json.dumps({'metrics': {'cached_tokens': cached}})}\n\n"

                yield "data: [DONE]\n\n"

        return StreamingResponse(sse_event_stream(), media_type="text/event-stream")

    return app


if __name__ == "__main__":
    print("FastAPI CtxCache streaming integration loaded successfully.")
    print("Run with: uvicorn examples.02_fastapi_streaming_service:create_app --factory --port 8000")
