"""Place Anthropic ``cache_control`` markers without breaking the caller's own.

Facts used here, from Anthropic's prompt caching page (read 2026-12-24):
at most 4 markers per request, a 1-hour marker must come before any 5-minute
marker, and empty text or thinking blocks cannot carry one.
https://platform.claude.com/docs/en/build-with-claude/prompt-caching
"""

from __future__ import annotations

from typing import Any

_MARKABLE = frozenset({"text", "image", "document", "tool_use", "tool_result"})


def caller_has_markers(kwargs: dict[str, Any]) -> bool:
    """True when the application already manages caching in this request.

    Adding a marker next to the caller's own can exceed the limit of four or put a
    5-minute marker ahead of a 1-hour one. Both are 400 errors, so a request that
    carries any marker is left alone.
    """
    if kwargs.get("cache_control"):
        return True
    for key in ("tools", "system"):
        value = kwargs.get(key)
        if isinstance(value, list) and any(_marked(item) for item in value):
            return True
    messages = kwargs.get("messages")
    if isinstance(messages, list):
        for message in messages:
            content = message.get("content") if isinstance(message, dict) else None
            if isinstance(content, list) and any(_marked(block) for block in content):
                return True
    return False


def _marked(item: Any) -> bool:
    if isinstance(item, dict):
        return bool(item.get("cache_control"))
    return bool(getattr(item, "cache_control", None))


def mark_system(kwargs: dict[str, Any], ttl: str) -> bool:
    """Mark the end of the system prompt. The text does not change."""
    system = kwargs.get("system")
    marker = {"type": "ephemeral", "ttl": ttl}
    if isinstance(system, str) and system.strip():
        kwargs["system"] = [{"type": "text", "text": system, "cache_control": marker}]
        return True
    if isinstance(system, list) and system and isinstance(system[-1], dict):
        if system[-1].get("text"):
            kwargs["system"] = [*system[:-1], {**system[-1], "cache_control": marker}]
            return True
    return False


def mark_tools(kwargs: dict[str, Any], ttl: str) -> bool:
    """Mark the end of the tool list, for when the system prompt keeps changing."""
    tools = kwargs.get("tools")
    if not isinstance(tools, list) or not tools or not isinstance(tools[-1], dict):
        return False
    marker = {"type": "ephemeral", "ttl": ttl}
    kwargs["tools"] = [*tools[:-1], {**tools[-1], "cache_control": marker}]
    return True


def mark_conversation(kwargs: dict[str, Any], ttl: str = "5m") -> bool:
    """Mark the newest message so the next turn can read the conversation so far."""
    messages = kwargs.get("messages")
    if not isinstance(messages, list) or not messages or not isinstance(messages[-1], dict):
        return False
    last = messages[-1]
    content = last.get("content")
    marker = {"type": "ephemeral", "ttl": ttl}
    if isinstance(content, str) and content.strip():
        blocks: list[Any] = [{"type": "text", "text": content, "cache_control": marker}]
    elif isinstance(content, list) and content and isinstance(content[-1], dict):
        block = content[-1]
        if block.get("type") not in _MARKABLE:
            return False
        if block.get("type") == "text" and not str(block.get("text", "")).strip():
            return False
        blocks = [*content[:-1], {**block, "cache_control": marker}]
    else:
        return False
    kwargs["messages"] = [*messages[:-1], {**last, "content": blocks}]
    return True


def openai_caller_manages(kwargs: dict[str, Any]) -> bool:
    """True when the request already picks its own OpenAI cache breakpoints."""
    options = kwargs.get("prompt_cache_options")
    if isinstance(options, dict) and options.get("mode") == "explicit":
        return True
    for key in ("messages", "input"):
        items = kwargs.get(key)
        if not isinstance(items, list):
            continue
        for item in items:
            content = item.get("content") if isinstance(item, dict) else None
            if isinstance(content, list) and any(
                isinstance(block, dict) and block.get("prompt_cache_breakpoint")
                for block in content
            ):
                return True
    return False


def mark_openai_instructions(kwargs: dict[str, Any]) -> bool:
    """Mark the end of the leading system or developer messages.

    From GPT-5.6 on, OpenAI saves a prefix only at the end of the latest message. A
    fixed system prompt followed by a different question each time therefore never
    matches: the saved prefix includes the old question. One explicit breakpoint
    after the instructions fixes that, and automatic breakpoints stay on.
    https://developers.openai.com/api/docs/guides/prompt-caching (read 2026-12-24)
    """
    key = "input" if isinstance(kwargs.get("input"), list) else "messages"
    items = kwargs.get(key)
    if not isinstance(items, list):
        return False
    index = -1
    for position, item in enumerate(items):
        if not isinstance(item, dict) or item.get("role") not in ("system", "developer"):
            break
        index = position
    if index < 0 or index == len(items) - 1:
        return False  # Nothing to mark, or the automatic breakpoint already lands here.
    message = items[index]
    content = message.get("content")
    text_type = "input_text" if key == "input" else "text"
    breakpoint_field = {"prompt_cache_breakpoint": {"mode": "explicit"}}
    if isinstance(content, str) and content:
        blocks: list[Any] = [{"type": text_type, "text": content, **breakpoint_field}]
    elif isinstance(content, list) and content and isinstance(content[-1], dict):
        if content[-1].get("type") != text_type:
            return False
        blocks = [*content[:-1], {**content[-1], **breakpoint_field}]
    else:
        return False
    kwargs[key] = [*items[:index], {**message, "content": blocks}, *items[index + 1 :]]
    return True


def has_cache_points(kwargs: dict[str, Any]) -> bool:
    """True when a Converse request already carries a ``cachePoint``."""
    tools = (kwargs.get("toolConfig") or {}).get("tools") or []
    messages = kwargs.get("messages") or []
    containers = [kwargs.get("system") or [], tools, *(m.get("content") or [] for m in messages)]
    return any(isinstance(b, dict) and "cachePoint" in b for blocks in containers for b in blocks)


def mark_converse_system(kwargs: dict[str, Any]) -> bool:
    """Add one ``cachePoint`` after a Bedrock Converse system prompt."""
    system = kwargs.get("system")
    if not isinstance(system, list) or not system:
        return False
    kwargs["system"] = [*system, {"cachePoint": {"type": "default"}}]
    return True


def mark_converse_conversation(kwargs: dict[str, Any]) -> bool:
    """Add one ``cachePoint`` after the newest Converse message."""
    messages = kwargs.get("messages")
    if not isinstance(messages, list) or not messages:
        return False
    last = messages[-1]
    if not isinstance(last, dict) or not isinstance(last.get("content"), list):
        return False
    content = [*last["content"], {"cachePoint": {"type": "default"}}]
    kwargs["messages"] = [*messages[:-1], {**last, "content": content}]
    return True


def stop_openai_cache_writes(kwargs: dict[str, Any]) -> bool:
    """Switch off the automatic breakpoint for a request that will not be read again.

    From GPT-5.6 on, the automatic breakpoint bills the whole prompt at 1.25x. In
    explicit mode with no breakpoints there is no cache write and no surcharge.
    """
    if "prompt_cache_options" in kwargs:
        return False
    kwargs["prompt_cache_options"] = {"mode": "explicit"}
    return True
