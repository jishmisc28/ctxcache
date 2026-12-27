"""Check that the request sent still says what the application said.

A higher cache-hit rate is worthless if the model reads something different. These
checks compare the application's request with the one that left CtxCache. They
share no code with the transformations they check.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from typing import Any

_MARKER_KEYS = ("cache_control", "prompt_cache_breakpoint")


def _texts(content: Any) -> list[str]:
    if isinstance(content, str):
        return [content]
    out = []
    for part in content if isinstance(content, list) else []:
        if isinstance(part, str):
            out.append(part)
        elif isinstance(part, dict) and isinstance(part.get("text"), str):
            out.append(part["text"])
        elif isinstance(part, dict) and "cachePoint" not in part:
            out.append(json.dumps({k: v for k, v in part.items() if k not in _MARKER_KEYS}))
    return out


def split_request(request: dict[str, Any]) -> tuple[str, list[tuple[str, str]], list[str]]:
    """(instruction text, [(role, text)], [tool definitions]) for any provider shape."""
    config = request.get("config") or {}
    system = "\n".join(
        _texts(
            request.get("system")
            or request.get("instructions")
            or config.get("system_instruction")
            or ""
        )
    )
    messages: list[tuple[str, str]] = []
    items = request.get("messages") or request.get("input") or request.get("contents") or []
    if isinstance(items, str):
        items = [{"role": "user", "content": items}]
    for item in items:
        text = "\n".join(_texts(item.get("content", item.get("parts", ""))))
        if item["role"] in ("system", "developer") and not messages:
            system = f"{system}\n{text}" if system else text
        else:
            messages.append((item["role"], text))
    tools = (
        request.get("tools")
        or (request.get("toolConfig") or {}).get("tools")
        or config.get("tools")
        or []
    )
    if len(tools) == 1 and "function_declarations" in tools[0]:  # Gemini
        tools = tools[0]["function_declarations"]
    plain = [
        json.dumps({k: v for k, v in t.items() if k not in _MARKER_KEYS}, sort_keys=True)
        for t in tools
    ]
    return system, messages, plain


def _words(*texts: str) -> Counter[str]:
    joined = " ".join(texts).replace("[Runtime Context:", " ").replace("]", " ")
    return Counter(re.findall(r"\S+", joined))


def check_request(
    app: dict[str, Any], sent: dict[str, Any], protected: tuple[str, ...] = ()
) -> list[str]:
    """Problems found, as short codes. An empty list means equivalent."""
    app_system, app_messages, app_tools = split_request(app)
    sent_system, sent_messages, sent_tools = split_request(sent)
    problems = []
    if Counter(app_tools) != Counter(sent_tools):
        problems.append("tools_differ")
    if len(app_messages) != len(sent_messages):
        problems.append("message_count_differs")
    for (app_role, app_text), (sent_role, sent_text) in zip(
        app_messages, sent_messages, strict=False
    ):
        if app_role != sent_role or not sent_text.startswith(app_text):
            problems.append("message_text_changed")
            break
    lost = _words(app_system) - _words(sent_system, *(t for _, t in sent_messages))
    if lost:
        problems.append("system_text_lost")
    for sentence in protected:
        if sentence in app_system and sentence not in sent_system:
            problems.append("instruction_left_system_prompt")
    # A system prompt that was only a clock is empty once the clock has moved, and
    # providers reject empty text. "system_text_lost" already checks its words.
    if set(app) - set(sent) - {"session_id", "system", "instructions"}:
        problems.append("argument_dropped")
    return problems


def check_history(previous: dict[str, Any], current: dict[str, Any]) -> bool:
    """True when ``current`` repeats every message of ``previous`` unchanged."""
    _, before, _ = split_request(previous)
    _, after, _ = split_request(current)
    return after[: len(before)] == before
