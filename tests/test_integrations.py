"""Mini-suite integration tests for LangGraph, Pydantic AI, and OpenAI Agents SDK (BUILD_HANDBOOK §10.2)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from bench.tasks.registry import get_all_tasks
from ctxcache.integrations.langgraph import CtxCacheMiddleware
from ctxcache.integrations.openai_agents import (
    get_default_openai_client,
    set_default_openai_client,
    wrap_agents_client,
)
from ctxcache.integrations.pydantic_ai import CtxCachePydanticAIModel, wrap_pydantic_ai_client
from ctxcache.trace import TraceRecorder


class MockModelClient:
    def __init__(self) -> None:
        self.call_count = 0
        self.last_kwargs: dict[str, Any] = {}

    def create(self, *args: Any, **kwargs: Any) -> Any:
        self.call_count += 1
        self.last_kwargs = kwargs

        class Resp:
            usage = {
                "prompt_tokens": 1500,
                "completion_tokens": 50,
                "prompt_tokens_details": {"cached_tokens": 1200},
            }

        return Resp()


def test_langgraph_middleware_mini_suite() -> None:
    """Verifies that LangGraph CtxCacheMiddleware transforms state and preserves prefix stability."""
    tasks = get_all_tasks()[:3]
    middleware = CtxCacheMiddleware(mode="optimize", session_id="langgraph-mini-test")

    for task in tasks:
        state = {
            "system": f"You are a coding agent for {task.title}.\nCurrent time: 2026-10-19T14:35:00Z\nDo task.",
            "messages": [
                {"role": "user", "content": task.user_query},
                {"role": "assistant", "content": "Working on it..."},
            ],
            "tools": task.tools,
        }

        # Step 1: Middleware processes graph node state
        transformed_state = middleware(state)

        # In optimize mode, volatile timestamp must be relocated out of system prompt
        assert "Current time:" not in transformed_state.get("system", "")
        # Relocated content must appear in messages
        msgs = transformed_state["messages"]
        assert any("Runtime Context:" in m["content"] for m in msgs)
        assert len(transformed_state.get("_ctxcache_changes", [])) > 0


def test_langgraph_observe_passthrough() -> None:
    """Verifies that CtxCacheMiddleware in observe mode passes messages through unmodified by reference (INV-01)."""

    class CustomMessage:
        def __init__(self, content: str, msg_type: str = "human"):
            self.content = content
            self.type = msg_type

    orig_msgs = [
        CustomMessage("Message 1"),
        CustomMessage("Message 2", msg_type="ai"),
    ]
    state = {
        "system": "System prompt",
        "messages": orig_msgs,
        "tools": [{"name": "tool_b"}, {"name": "tool_a"}],
    }

    middleware = CtxCacheMiddleware(mode="observe", session_id="observe-test")
    out_state = middleware(state)

    # State messages must be identical list/objects
    assert out_state["messages"] is orig_msgs
    assert out_state["messages"][0] is orig_msgs[0]
    assert out_state["system"] == "System prompt"
    assert "_ctxcache_changes" not in out_state


def test_pydantic_ai_adapter_mini_suite(tmp_path: Path) -> None:
    """Verifies that Pydantic AI adapter wraps client and executes mini-suite."""
    tasks = get_all_tasks()[:3]
    recorder = TraceRecorder(trace_dir=tmp_path)

    for task in tasks:
        raw_client = MockModelClient()
        wrapped_client = wrap_pydantic_ai_client(raw_client, mode="safe", recorder=recorder)

        # Mock Pydantic AI Model structure
        class MockPydanticModel:
            def __init__(self, c: Any):
                self.client = c

        model = MockPydanticModel(wrapped_client)
        adapter = CtxCachePydanticAIModel(model, mode="safe")

        # Execute call
        resp = adapter.client.create(
            model="gpt-4o",
            messages=[{"role": "user", "content": task.user_query}],
            session_id=f"pydantic-ai-{task.id}",
        )
        assert resp is not None
        assert raw_client.call_count == 1

        trace = recorder.read_session(f"pydantic-ai-{task.id}")
        assert len(trace) == 1
        assert trace[0]["usage"]["read"] == 1200


def test_openai_agents_sdk_adapter_mini_suite(tmp_path: Path) -> None:
    """Verifies that OpenAI Agents SDK adapter configures default client and executes mini-suite."""
    tasks = get_all_tasks()[:3]
    recorder = TraceRecorder(trace_dir=tmp_path)

    raw_client = MockModelClient()
    wrapped_client = wrap_agents_client(raw_client, mode="safe", recorder=recorder)
    set_default_openai_client(wrapped_client)

    active_client = get_default_openai_client()
    assert active_client is not None

    for task in tasks:
        resp = active_client.create(
            model="gpt-4o",
            messages=[{"role": "user", "content": task.user_query}],
            session_id=f"agents-sdk-{task.id}",
        )
        assert resp is not None

    assert raw_client.call_count == 3


def test_openai_agents_registers_wrapped_client_with_sdk(monkeypatch: Any) -> None:
    """Verifies set_default_openai_client forwards the wrapped client to agents.set_default_openai_client."""
    import sys
    import types

    from ctxcache.wrapper import WrappedClientProxy

    captured: dict[str, Any] = {}
    fake_agents = types.ModuleType("agents")

    def fake_setter(client: Any, use_for_tracing: bool = False) -> None:
        captured["client"] = client
        captured["use_for_tracing"] = use_for_tracing

    fake_agents.set_default_openai_client = fake_setter  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "agents", fake_agents)

    raw_client = MockModelClient()
    returned = set_default_openai_client(raw_client, mode="safe", use_for_tracing=True)

    assert isinstance(returned, WrappedClientProxy)
    assert captured["client"] is returned
    assert captured["use_for_tracing"] is True


def test_langgraph_middleware_restores_first_seen_tool_order_in_state() -> None:
    """Verifies CtxCacheMiddleware writes the restored first-seen tool order back into state['tools']."""
    middleware = CtxCacheMiddleware(mode="safe", session_id="tool-order-test")
    tools_turn_1 = [{"name": "search"}, {"name": "calculator"}, {"name": "read_file"}]
    tools_turn_2 = [{"name": "read_file"}, {"name": "search"}, {"name": "calculator"}]

    out1 = middleware(
        {
            "system": "Static system",
            "messages": [{"role": "user", "content": "hi"}],
            "tools": tools_turn_1,
        }
    )
    out2 = middleware(
        {
            "system": "Static system",
            "messages": [{"role": "user", "content": "next"}],
            "tools": tools_turn_2,
        }
    )

    assert [t["name"] for t in out1["tools"]] == ["search", "calculator", "read_file"]
    assert [t["name"] for t in out2["tools"]] == ["search", "calculator", "read_file"]
