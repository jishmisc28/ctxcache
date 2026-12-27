"""Small changes an application can make itself, one per cause of waste.

Each function takes the recorded calls and returns the calls the application would
have made with that change. The caller prices them again and checks the content, so a
fix is only shown after it has been replayed on the session it is meant for.

A cause without an entry here has no change that is safe to make blindly. For example,
a history that is rewritten can only be fixed by the code that rewrites it.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Callable, Sequence
from dataclasses import replace
from typing import Any

from ctxcache.fingerprint import fingerprint_content
from ctxcache.recorder import RecordedCall

Fix = Callable[[Sequence[RecordedCall]], list[RecordedCall]]
MARK = {"type": "ephemeral"}


def _with(call: RecordedCall, request: dict[str, Any]) -> RecordedCall:
    return replace(call, request=request)


def _blocks(content: Any) -> list[Any]:
    return [{"type": "text", "text": content}] if isinstance(content, str) else list(content or [])


def _markers(request: dict[str, Any]) -> list[dict[str, Any]]:
    """Every block with a marker, in prompt order: tools, system, messages."""
    found = [t for t in request.get("tools") or [] if isinstance(t, dict)]
    system = request.get("system")
    found += [b for b in (system if isinstance(system, list) else []) if isinstance(b, dict)]
    for message in request.get("messages") or []:
        content = message.get("content")
        found += [b for b in (content if isinstance(content, list) else []) if isinstance(b, dict)]
    return [b for b in found if b.get("cache_control")]


def _trim(request: dict[str, Any]) -> None:
    """At most four markers: the earliest one and the newest ones stay."""
    marked = _markers(request)
    room = 4 - bool(request.get("cache_control"))
    for block in marked[1 : 1 + max(0, len(marked) - room)]:
        del block["cache_control"]


def _markable(block: Any) -> bool:
    return isinstance(block, dict) and block.get("type") not in ("thinking", "redacted_thinking")


def _mark_message(message: dict[str, Any]) -> None:
    content = _blocks(message.get("content"))
    if content and _markable(content[-1]):
        content[-1] = {**content[-1], "cache_control": dict(MARK)}
        message["content"] = content


def turn_on_anthropic(calls: Sequence[RecordedCall]) -> list[RecordedCall]:
    out = []
    for call in calls:
        request = copy.deepcopy(call.request)
        system = _blocks(request.get("system"))
        if system:
            system[-1] = {**system[-1], "cache_control": dict(MARK)}
            request["system"] = system
        if request.get("messages"):
            _mark_message(request["messages"][-1])
            request.pop("cache_control", None)
        ttls = {(b["cache_control"] or {}).get("ttl") for b in _markers(request)}
        if "1h" in ttls:  # One lifetime for all: a longer one must not follow a shorter one.
            for block in _markers(request):
                block["cache_control"] = {**MARK, "ttl": "1h"}
        _trim(request)
        out.append(_with(call, request))
    return out


def mark_stable_part(calls: Sequence[RecordedCall]) -> list[RecordedCall]:
    """Mark the last message that the next request sends again unchanged.

    For applications that rewrite the end of their history on every turn.
    """
    plain = [[fingerprint_content(m) for m in c.request.get("messages") or []] for c in calls]
    out = []
    for index, call in enumerate(turn_on_anthropic(calls)):
        request = call.request
        shared = 0
        for later in plain[index + 1 :]:
            pairs = zip(plain[index], later, strict=False)
            same = next((i for i, (a, b) in enumerate(pairs) if a != b), None)
            shared = max(shared, min(len(plain[index]), len(later)) if same is None else same)
        messages = request.get("messages") or []
        if 0 < shared < len(messages):
            content = messages[-1].get("content")
            for block in content if isinstance(content, list) else []:
                block.pop("cache_control", None)
            _mark_message(messages[shared - 1])
            _trim(request)
        out.append(call)
    return out


def turn_on_bedrock(calls: Sequence[RecordedCall]) -> list[RecordedCall]:
    point = {"cachePoint": {"type": "default"}}
    out = []
    for call in calls:
        request = copy.deepcopy(call.request)
        if request.get("system"):
            plain = [b for b in request["system"] if "cachePoint" not in b]
            request["system"] = [*plain, dict(point)]
        for message in request.get("messages") or []:
            message["content"] = [b for b in message["content"] if "cachePoint" not in b]
        if request.get("messages"):
            request["messages"][-1]["content"].append(dict(point))
        out.append(_with(call, request))
    return out


def second_marker(calls: Sequence[RecordedCall]) -> list[RecordedCall]:
    """Mark the message where the previous request of the same conversation ended."""
    out: list[RecordedCall] = []
    ended: dict[str, int] = {}
    for call in calls:
        request = copy.deepcopy(call.request)
        messages = request.get("messages") or []
        key = json.dumps([call.request.get("system"), (messages or [None])[0]], default=str)
        last = ended.get(key)
        if last is not None and last < len(messages):
            _mark_message(messages[last])
            _trim(request)
        ended[key] = len(messages) - 1
        out.append(_with(call, request))
    return out


def one_hour(calls: Sequence[RecordedCall]) -> list[RecordedCall]:
    out = []
    for call in calls:
        request = copy.deepcopy(call.request)
        for block in _markers(request):
            block["cache_control"] = {**block["cache_control"], "ttl": "1h"}
        if request.get("cache_control"):
            request["cache_control"] = {**request["cache_control"], "ttl": "1h"}
        out.append(_with(call, request))
    return out


def one_hour_system(calls: Sequence[RecordedCall]) -> list[RecordedCall]:
    """Only tools and system prompt live an hour. The history keeps the cheaper entry."""
    out = []
    for call in calls:
        request = copy.deepcopy(call.request)
        for block in _markers({**request, "messages": []}):
            block["cache_control"] = {**block["cache_control"], "ttl": "1h"}
        out.append(_with(call, request))
    return out


def one_first(calls: Sequence[RecordedCall]) -> list[RecordedCall]:
    """Calls that started side by side wait until the first one has begun to answer."""
    out: list[RecordedCall] = []
    ready = float("-inf")  # when the first call of the current group answered
    for call in calls:
        length = (call.ready or call.at) - call.at
        if call.at < ready:
            out.append(replace(call, at=ready, ready=ready + length))
        else:
            out.append(call)
            ready = call.at + length
    return out


def sort_tools(calls: Sequence[RecordedCall]) -> list[RecordedCall]:
    def name(tool: Any) -> str:
        inner = tool.get("function") or tool.get("toolSpec") or tool
        return str(inner.get("name")) if isinstance(inner, dict) else str(tool)

    def tidy(tools: list[Any]) -> list[Any]:
        marks = [t.get("cache_control") for t in tools if t.get("cache_control")]
        plain = [{k: v for k, v in t.items() if k != "cache_control"} for t in tools]
        ordered = [json.loads(json.dumps(t, sort_keys=True)) for t in sorted(plain, key=name)]
        if marks:
            ordered[-1]["cache_control"] = marks[-1]
        return ordered

    out = []
    for call in calls:
        tools = call.request.get("tools")
        if isinstance(tools, list) and all(isinstance(t, dict) for t in tools):
            out.append(_with(call, {**call.request, "tools": tidy(tools)}))
        else:
            out.append(call)
    return out


def move_changing_lines(calls: Sequence[RecordedCall]) -> list[RecordedCall]:
    """Lines of the system prompt that differ between calls go after the newest message."""

    def text_of(request: dict[str, Any]) -> list[str]:
        blocks = _blocks(request.get("system"))
        return "\n".join(b.get("text", "") for b in blocks if isinstance(b, dict)).split("\n")

    versions = [text_of(c.request) for c in calls]
    keep: list[set[str]] = []
    for lines in versions:
        # Only compare with calls that use the same prompt template.
        family = [set(v) for v in versions if 2 * len(set(v) & set(lines)) >= len(set(lines))]
        keep.append(set.intersection(*family) if family else set(lines))
    out = []
    for call, lines, fixed in zip(calls, versions, keep, strict=True):
        moved = [line for line in lines if line not in fixed]
        messages = call.request.get("messages") or []
        if not moved or not messages or messages[-1].get("role") != "user":
            out.append(call)
            continue
        request = copy.deepcopy(call.request)
        stays = "\n".join(line for line in lines if line in fixed)
        request["system"] = [{"type": "text", "text": stays, "cache_control": dict(MARK)}]
        request.pop("cache_control", None)
        _mark_message(request["messages"][-1])
        # After the marker, so the next request still finds everything before it.
        request["messages"][-1]["content"].append({"type": "text", "text": "\n".join(moved)})
        _trim(request)
        out.append(_with(call, request))
    return out


def drop_markers(calls: Sequence[RecordedCall]) -> list[RecordedCall]:
    out = []
    for call in calls:
        request = copy.deepcopy(call.request)
        for block in _markers(request):
            del block["cache_control"]
        request.pop("cache_control", None)
        out.append(_with(call, request))
    return out


def developer_message(calls: Sequence[RecordedCall]) -> list[RecordedCall]:
    out = []
    for call in calls:
        request = dict(call.request)
        text = request.pop("instructions", None)
        if text:
            items = request.get("input")
            items = [{"role": "user", "content": items}] if isinstance(items, str) else items
            request["input"] = [{"role": "developer", "content": text}, *(items or [])]
        out.append(_with(call, request))
    return out


_ON = (
    "Mark the end of the system prompt and the newest message:\n"
    'system=[{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}]\n'
    'messages[-1]["content"][-1]["cache_control"] = {"type": "ephemeral"}'
)
_STABLE = (
    "Mark the last message that is never rewritten, not the newest one:\n"
    'messages[LAST_STABLE]["content"][-1]["cache_control"] = {"type": "ephemeral"}'
)
_BEDROCK_ON = (
    "Add a cache point after the system prompt and after the newest message:\n"
    'system.append({"cachePoint": {"type": "default"}})\n'
    'messages[-1]["content"].append({"cachePoint": {"type": "default"}})'
)
_TOOLS = 'Sort the tools before sending them:\ntools = sorted(tools, key=lambda t: t["name"])'
_FIRST = (
    "Start one call first. Start the others when its reply begins:\n"
    "first = await call(jobs[0])\n"
    "rest = await asyncio.gather(*(call(job) for job in jobs[1:]))"
)
_MOVE = "Take the lines that change out of the system prompt. Add them after the newest message"
_HOUR = 'Keep entries for an hour:\n"cache_control": {"type": "ephemeral", "ttl": "1h"}'
_HOUR_SYSTEM = (
    "Keep the system prompt for an hour, and the history for five minutes as now:\n"
    'system[-1]["cache_control"] = {"type": "ephemeral", "ttl": "1h"}'
)
_SECOND = "Keep a marker on the message where the previous request ended, next to the newest one"
_DROP = "Remove the cache markers. Nothing in this session reads what they write"
_DEVELOPER = (
    "Send the instructions as the first input item:\n"
    'input=[{"role": "developer", "content": INSTRUCTIONS}, *history]'
)

# (provider, cause) -> changes to try. The cheapest one is kept.
FIXES: dict[tuple[str, str], list[tuple[Fix, str]]] = {
    ("anthropic", "no_breakpoints"): [(turn_on_anthropic, _ON), (mark_stable_part, _STABLE)],
    ("anthropic", "marker_misplaced"): [
        (turn_on_anthropic, _ON),
        (mark_stable_part, _STABLE),
    ],
    ("anthropic", "history_rewritten"): [(mark_stable_part, _STABLE)],
    ("anthropic", "lookback_miss"): [(second_marker, _SECOND)],
    ("anthropic", "idle_expiry"): [(one_hour, _HOUR), (one_hour_system, _HOUR_SYSTEM)],
    ("anthropic", "volatile_in_prefix"): [(move_changing_lines, _MOVE)],
    ("anthropic", "system_changed"): [(move_changing_lines, _MOVE)],
    ("anthropic", "write_never_read"): [(drop_markers, _DROP)],
    ("bedrock", "no_breakpoints"): [(turn_on_bedrock, _BEDROCK_ON)],
    ("bedrock", "marker_misplaced"): [(turn_on_bedrock, _BEDROCK_ON)],
    ("openai", "instructions_not_cached"): [(developer_message, _DEVELOPER)],
}
for _provider in ("anthropic", "openai", "bedrock", "gemini"):
    FIXES[_provider, "parallel_start"] = [(one_first, _FIRST)]
for _provider in ("anthropic", "openai"):
    FIXES[_provider, "tools_reordered"] = [(sort_tools, _TOOLS)]
    FIXES[_provider, "tool_keys_reordered"] = [(sort_tools, _TOOLS)]
