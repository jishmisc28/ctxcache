"""01_quickstart_openai.py - Quickstart guide for CtxCache with OpenAI client.

Demonstrates:
1. Wrapping an OpenAI client with `ctxcache.wrap()`.
2. Running a multi-turn conversation inside a `ctxcache.session()`.
3. Adding volatile notes (timestamps, query parameters) that don't invalidate prompt cache.
4. Inspecting cached token stats and cost savings.
"""

from __future__ import annotations

import os
from types import SimpleNamespace
from typing import Any

import ctxcache


def mock_openai_client() -> Any:
    """Mock OpenAI client for demonstration without an active API key."""
    class MockChatCompletions:
        def __init__(self) -> None:
            self._call_count = 0

        def create(self, **kwargs: Any) -> Any:
            self._call_count += 1
            messages = kwargs.get("messages", [])
            user_msg = messages[-1]["content"] if messages else ""

            # Simulate prompt caching: calls 2+ have cached tokens
            cached_tokens = 0 if self._call_count == 1 else 1500
            prompt_tokens = 1600
            completion_tokens = 80

            response = SimpleNamespace(
                id=f"chatcmpl-mock-{self._call_count}",
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(
                            role="assistant",
                            content=f"Processed: '{user_msg[:30]}...' with cache awareness.",
                        )
                    )
                ],
                usage={
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": completion_tokens,
                    "total_tokens": prompt_tokens + completion_tokens,
                    "prompt_tokens_details": {"cached_tokens": cached_tokens},
                },
            )
            return response

    class MockOpenAI:
        def __init__(self) -> None:
            self.chat = SimpleNamespace(completions=MockChatCompletions())

    return MockOpenAI()


def main() -> None:
    print("=== CtxCache OpenAI Quickstart ===")

    # 1. Initialize client (use real OpenAI if API key set, otherwise mock)
    if os.getenv("OPENAI_API_KEY"):
        try:
            from openai import OpenAI
            raw_client = OpenAI()
            print("Using live OpenAI client.")
        except ImportError:
            raw_client = mock_openai_client()
            print("openai package not installed; using mock client.")
    else:
        raw_client = mock_openai_client()
        print("OPENAI_API_KEY not set; using mock client.")

    # 2. Wrap client with CtxCache (mode='safe' preserves exact payload, 'optimize' reorders)
    client = ctxcache.wrap(raw_client, mode="safe", record=True)

    # 3. Multi-turn session: CtxCache stabilizes prefix tokens
    with ctxcache.session(name="demo-session-01", record=True) as sess:
        print(f"\n[Session Started: {sess.session_id}]")

        # System prompt + large context (static prefix)
        static_system_prompt = (
            "You are an enterprise AI assistant with access to comprehensive internal docs. "
            * 50
        )

        turns = [
            "What were Q3 revenue numbers?",
            "Can you break that down by geography?",
            "Summarize the European expansion risks.",
        ]

        history: list[dict[str, str]] = [
            {"role": "system", "content": static_system_prompt}
        ]

        for idx, turn in enumerate(turns, start=1):
            # Attach dynamic ephemeral data (e.g. current query timestamp)
            sess.volatile(f"turn_idx={idx};client_ts=2026-11-29T13:30:00Z")

            history.append({"role": "user", "content": turn})

            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=history,
                session_id=sess.session_id,
            )

            assistant_reply = response.choices[0].message.content
            history.append({"role": "assistant", "content": assistant_reply})

            usage = getattr(response, "usage", None)
            cached_tokens = 0
            prompt_tokens = "N/A"
            if isinstance(usage, dict):
                prompt_tokens = usage.get("prompt_tokens", "N/A")
                cached_tokens = usage.get("prompt_tokens_details", {}).get("cached_tokens", 0)
            elif usage is not None:
                prompt_tokens = getattr(usage, "prompt_tokens", "N/A")
                details = getattr(usage, "prompt_tokens_details", None)
                if details is not None:
                    cached_tokens = getattr(details, "cached_tokens", 0) if not isinstance(details, dict) else details.get("cached_tokens", 0)

            print(f"Turn {idx}: Prompt Tokens={prompt_tokens}, Cached Tokens={cached_tokens}")
            print(f"  Assistant: {assistant_reply[:60]}...")

    print("\n[Session Complete] Prefix retention preserved cache warmth across turns.")


if __name__ == "__main__":
    main()
