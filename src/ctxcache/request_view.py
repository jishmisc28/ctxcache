"""One view of system text, tools, and messages across provider request shapes.

=================== ======================== ===================== ==============
API                 system                   tools                 messages
=================== ======================== ===================== ==============
Anthropic Messages  ``system``               ``tools``             ``messages``
OpenAI Chat         leading system/developer ``tools``             ``messages``
OpenAI Responses    ``instructions``         ``tools``             ``input``
Bedrock Converse    ``system``               ``toolConfig.tools``  ``messages``
Gemini              ``config`` fields        ``config`` fields     ``contents``
=================== ======================== ===================== ==============

Reads never modify the request. Writes only happen in safe and optimize modes,
on a copy.
"""

from __future__ import annotations

from typing import Any

from ctxcache.layout import (
    LayoutMemory,
    attach_to_tail,
    optimize_chat_messages,
    optimize_converse_system,
    optimize_layout,
)
from ctxcache.segments import contents_as_messages


def _get(container: Any, name: str) -> Any:
    if isinstance(container, dict):
        return container.get(name)
    return getattr(container, name, None)


def _set(container: Any, name: str, value: Any) -> None:
    if isinstance(container, dict):
        container[name] = value
    else:
        setattr(container, name, value)


def _only_function_group(tools: Any) -> Any:
    """Gemini usually nests every function in one ``Tool``. Return it, or None."""
    if isinstance(tools, list) and len(tools) == 1:
        if isinstance(_get(tools[0], "function_declarations"), list):
            return tools[0]
    return None


class RequestView:
    """Read and rewrite the cacheable parts of one request."""

    def __init__(self, kwargs: dict[str, Any]):
        self.kwargs = kwargs
        if "contents" in kwargs and "messages" not in kwargs:
            self.kind = "gemini"
        elif "input" in kwargs or "instructions" in kwargs:
            self.kind = "responses"
        elif "toolConfig" in kwargs:
            self.kind = "converse"
        else:
            self.kind = "messages"

    @property
    def system(self) -> Any:
        if self.kind == "gemini":
            return _get(self.kwargs.get("config"), "system_instruction") or ""
        if self.kind == "responses":
            return self.kwargs.get("instructions") or ""
        return self.kwargs.get("system") or ""

    @property
    def tools(self) -> list[Any]:
        if self.kind == "gemini":
            found = _get(self.kwargs.get("config"), "tools")
            group = _only_function_group(found)
            if group is not None:
                found = _get(group, "function_declarations")
        elif self.kind == "converse":
            found = _get(self.kwargs.get("toolConfig"), "tools")
        else:
            found = self.kwargs.get("tools")
        return found if isinstance(found, list) else []

    @property
    def messages(self) -> list[dict[str, Any]]:
        if self.kind == "gemini":
            return contents_as_messages(self.kwargs.get("contents"))
        if self.kind == "responses":
            found = self.kwargs.get("input")
            if isinstance(found, str):
                return [{"role": "user", "content": found}]
        else:
            found = self.kwargs.get("messages")
        if not isinstance(found, list):
            return []
        return [m if isinstance(m, dict) else _as_dict(m) for m in found]

    def set_tools(self, tools: list[Any]) -> None:
        if self.kind == "gemini":
            group = _only_function_group(_get(self.kwargs["config"], "tools"))
            if group is not None:
                _set(group, "function_declarations", tools)
            else:
                _set(self.kwargs["config"], "tools", tools)
        elif self.kind == "converse":
            _set(self.kwargs["toolConfig"], "tools", tools)
        else:
            self.kwargs["tools"] = tools

    def rewrite(
        self, memory: LayoutMemory, notes: list[str], move_system_text: bool
    ) -> list[dict[str, Any]]:
        """Apply layout changes in place. Returns the change records.

        With ``move_system_text`` off (safe mode) only ``notes`` are written, plus
        notes already sent on earlier turns.
        """
        if self.kind == "gemini":
            return self._rewrite_gemini(memory, notes, move_system_text)
        key = "input" if self.kind == "responses" else "messages"
        raw = self.kwargs.get(key)
        if raw is not None and not isinstance(raw, str) and not _all_dicts(raw):
            return []  # SDK objects. Sent as given.
        messages = self.messages
        if not any(m.get("role") == "user" for m in messages):
            # Nowhere to move text to. A new user message could follow an assistant
            # prefill and change what the model is asked to do.
            move_system_text = False
        if not move_system_text:
            if not notes and not memory:
                return []
            new_messages, changes = attach_to_tail(messages, [], memory, notes)
            self._write_messages(key, raw, messages, new_messages)
            return changes

        system_key = "instructions" if self.kind == "responses" else "system"
        system = self.kwargs.get(system_key)
        tools = self.tools
        if isinstance(system, list):
            new_system, new_messages, changes = optimize_converse_system(
                system, messages, tools, memory, notes
            )
        elif isinstance(system, str) and system:
            new_system, new_messages, changes = optimize_layout(  # type: ignore[assignment]
                system, messages, tools, memory, notes
            )
        else:
            new_system = system  # type: ignore[assignment]
            new_messages, changes = optimize_chat_messages(messages, tools, memory, notes)
        if new_system != system:
            if new_system:
                self.kwargs[system_key] = new_system
            else:
                self.kwargs.pop(system_key, None)
        self._write_messages(key, raw, messages, new_messages)
        return changes

    def _write_messages(
        self, key: str, raw: Any, before: list[dict[str, Any]], after: list[dict[str, Any]]
    ) -> None:
        if after == before:
            return
        if isinstance(raw, str) and len(after) == 1:
            self.kwargs[key] = after[0]["content"]
        else:
            self.kwargs[key] = after

    def _rewrite_gemini(
        self, memory: LayoutMemory, notes: list[str], move_system_text: bool
    ) -> list[dict[str, Any]]:
        contents = self.kwargs.get("contents")
        config = self.kwargs.get("config")
        system = self.system
        before = self.messages
        if move_system_text and isinstance(system, str) and system:
            new_system, after, changes = optimize_layout(system, before, None, memory, notes)
            if not _write_gemini_contents(self.kwargs, contents, before, after):
                return []
            if new_system != system:
                _set(config, "system_instruction", new_system or None)
            return changes
        if not notes and not memory:
            return []
        after, changes = attach_to_tail(before, [], memory, notes)
        return changes if _write_gemini_contents(self.kwargs, contents, before, after) else []


def _write_gemini_contents(
    kwargs: dict[str, Any],
    contents: Any,
    before: list[dict[str, Any]],
    after: list[dict[str, Any]],
) -> bool:
    """Append the text that ``after`` adds to each turn. False when a shape is unknown."""
    if after == before:
        return True
    added = [
        (i, str(new["content"])[len(str(old["content"])) :])
        for i, (old, new) in enumerate(zip(before, after, strict=False))
        if new != old
    ]
    extra = [str(m["content"]) for m in after[len(before) :]]
    if isinstance(contents, str):
        kwargs["contents"] = contents + "".join(text for _, text in added) + "".join(extra)
        return True
    if not isinstance(contents, list) or not all(
        isinstance(item, str) or (isinstance(item, dict) and isinstance(item.get("parts"), list))
        for item in contents
    ):
        return False
    updated = list(contents)
    for index, text in added:
        item = updated[index]
        if isinstance(item, str):
            updated[index] = item + text
        else:
            updated[index] = {**item, "parts": [*item["parts"], {"text": text.lstrip("\n")}]}
    updated.extend({"role": "user", "parts": [{"text": text}]} for text in extra)
    kwargs["contents"] = updated
    return True


def _all_dicts(items: Any) -> bool:
    return isinstance(items, list) and all(isinstance(item, dict) for item in items)


def _as_dict(item: Any) -> dict[str, Any]:
    dump = getattr(item, "model_dump", None)
    if callable(dump):
        dumped = dump()
        if isinstance(dumped, dict):
            return dumped
    return {"role": str(getattr(item, "role", "user")), "content": str(item)}
