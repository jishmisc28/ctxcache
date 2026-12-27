"""Keep tool definitions in the order the provider saw first.

Every result is a permutation of the input: no tool is added, dropped, or
edited. ``first_spelling`` also restores the JSON key order the provider saw first,
and only for a definition that is otherwise equal. That holds for each provider's tool shape, including built-in tools
that have a ``type`` and no name.
"""

from __future__ import annotations

import copy
import json
from typing import Any

from ctxcache.fingerprint import fingerprint_message


def tool_name(tool: Any) -> str:
    """Name of a tool in any supported shape, or "" when it has none."""
    if not isinstance(tool, dict):
        return str(getattr(tool, "name", "") or "")
    if tool.get("name"):
        return str(tool["name"])
    for nested in ("function", "toolSpec"):  # OpenAI Chat, Bedrock Converse
        inner = tool.get(nested)
        if isinstance(inner, dict) and inner.get("name"):
            return str(inner["name"])
    return ""


def tool_key(tool: Any) -> str:
    """Stable identity. Named tools match by name so an edited schema keeps its slot."""
    name = tool_name(tool)
    if name:
        return f"name:{name}"
    return f"def:{fingerprint_message(tool)}"


def stable_order(tools: list[Any], first_seen: list[str]) -> list[Any]:
    """Return ``tools`` with known tools in first-seen order and new ones after them.

    ``first_seen`` is extended in place with keys not met before.
    """
    keys = [tool_key(tool) for tool in tools]
    rank = {key: position for position, key in enumerate(first_seen)}
    for key in keys:
        if key not in rank:
            rank[key] = len(first_seen)
            first_seen.append(key)
    # sorted() is stable, so tools that share a key keep their given order.
    order = sorted(range(len(tools)), key=lambda i: rank[keys[i]])
    if order == list(range(len(tools))):
        return tools
    result = [tools[i] for i in order]
    return _keep_markers_in_position(tools, result)


def first_spelling(tools: list[Any], seen: dict[str, Any]) -> list[Any]:
    """Return ``tools`` with each unchanged tool written the way it was written first.

    Two dicts that differ only in key order are equal in Python but are different
    text to the provider. ``seen`` is updated in place.
    """
    result = list(tools)
    changed = False
    for index, tool in enumerate(tools):
        if not isinstance(tool, dict):
            continue
        plain = {k: v for k, v in tool.items() if k != "cache_control"}
        key = tool_key(tool)
        first = seen.get(key)
        if first is None or first != plain:
            seen[key] = copy.deepcopy(plain)
        elif json.dumps(first, default=str) != json.dumps(plain, default=str):
            result[index] = copy.deepcopy(first)
            if "cache_control" in tool:
                result[index]["cache_control"] = tool["cache_control"]
            changed = True
    return result if changed else tools


def _keep_markers_in_position(before: list[Any], after: list[Any]) -> list[Any]:
    """A caller's cache marker belongs to a position in the list, not to a tool."""
    marked = {
        index: tool["cache_control"]
        for index, tool in enumerate(before)
        if isinstance(tool, dict) and "cache_control" in tool
    }
    if not marked:
        return after
    result: list[Any] = []
    for index, tool in enumerate(after):
        if isinstance(tool, dict):
            tool = {key: value for key, value in tool.items() if key != "cache_control"}
            if index in marked:
                tool["cache_control"] = marked[index]
        result.append(tool)
    return result
