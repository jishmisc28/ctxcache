# Copied by scripts/sync_conformance.py from src/ctxcache/integrity.py. Edit it there.
"""Compare a model request before and after something rewrote it.

A caching layer can raise the hit rate by quietly changing what the model reads.
This module answers one question: is the request that left still the request the
application made? It works on plain request bodies, so it can judge any tool.

It imports nothing from the rest of the package and shares no code with the
transformations it checks. ``conformance/`` carries an identical copy.

Levels, from harmless to harmful:

``identical``   nothing changed
``annotation``  only cache settings or transport fields changed
``normalised``  same content in another order or shape (tool order, JSON key order)
``review``      the model reads the same words somewhere else, or in another order
``unknown``     a field this module does not understand changed
``unsafe``      an instruction, message, tool, schema, or parameter was lost or changed

``normalised`` and below mean "the same content", not "the same answer": models can
react to tool order. No comparison of requests can promise identical behaviour.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, field
from typing import Any

LEVELS = ("identical", "annotation", "normalised", "review", "unknown", "unsafe")

# Cache settings. They tell the provider what to store and never reach the model.
_CACHE_KEYS = frozenset(
    {
        "cache_control", "prompt_cache_breakpoint", "prompt_cache_key", "prompt_cache_options",
        "prompt_cache_retention", "cachePoint",
    }
)  # fmt: skip
# How the reply is delivered or the call is labelled.
_TRANSPORT_KEYS = frozenset(
    {
        "stream", "stream_options", "metadata", "user", "store", "service_tier", "session_id",
        "safety_identifier", "requestMetadata", "diagnostics", "extra_headers", "timeout",
    }
)  # fmt: skip
_CONTENT_KEYS = frozenset(
    {
        "system", "instructions", "system_instruction", "systemInstruction", "messages", "input",
        "contents", "tools", "toolConfig", "tool_config", "config", "functions",
    }
)  # fmt: skip
# Settings that change the answer. Same setting, different spelling per API.
_BEHAVIOUR_KEYS = frozenset(
    {
        "model", "modelId", "max_tokens", "max_completion_tokens", "max_output_tokens",
        "temperature", "top_p", "top_k", "stop", "stop_sequences", "tool_choice", "thinking",
        "reasoning", "reasoning_effort", "parallel_tool_calls", "response_format", "text",
        "output_config", "output_format", "seed", "presence_penalty", "frequency_penalty", "n",
        "logit_bias", "inferenceConfig", "additionalModelRequestFields", "guardrailConfig",
        "generationConfig", "generation_config", "safetySettings", "safety_settings",
        "cachedContent", "previous_response_id", "truncation", "betas", "context_management",
        "function_call", "modalities", "verbosity",
    }
)  # fmt: skip

_DIRECTIVE = re.compile(
    r"\b(?:must|never|always|don't|do not|should|shall|cannot|can't|may not|only|refuse|ensure|"
    r"avoid|require[sd]?|if|unless|until|before|after|you are|you're)\b",
    re.IGNORECASE,
)
_SENTENCES = re.compile(r"(?<=[.!?;])\s+|\n+")
_MAX_LABEL_CHARS = 40


@dataclass(frozen=True)
class Change:
    """One difference. ``detail`` holds counts and positions, never prompt text."""

    level: str
    kind: str
    where: str
    detail: str = ""


@dataclass
class Verdict:
    changes: list[Change] = field(default_factory=list)

    @property
    def level(self) -> str:
        return max((c.level for c in self.changes), key=LEVELS.index, default="identical")

    @property
    def preserved(self) -> bool:
        """The model is given the same content, in the same roles."""
        return LEVELS.index(self.level) <= LEVELS.index("normalised")

    def to_dict(self) -> dict[str, Any]:
        return {
            "level": self.level,
            "preserved": self.preserved,
            "changes": [asdict(c) for c in self.changes],
        }


# --- one view of every request shape -----------------------------------------------


@dataclass
class Message:
    role: str
    text: str
    # Everything that is not plain text (images, tool calls, tool results), in order.
    parts: list[str]
    blocks: int


@dataclass
class RequestContent:
    system: str
    messages: list[Message]
    tools: list[dict[str, Any]]
    settings: dict[str, Any]
    annotations: str


def _plain(value: Any) -> Any:
    """``value`` as JSON data, without cache settings. SDK objects are unpacked."""
    dump = getattr(value, "model_dump", None)
    if callable(dump):
        value = dump(exclude_none=True)
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items() if k not in _CACHE_KEYS}
    if isinstance(value, (list, tuple)):
        return [
            _plain(v)
            for v in value
            if not (
                isinstance(v, dict) and v and set(v) <= {"cachePoint", "type"} and "cachePoint" in v
            )
        ]
    if isinstance(value, (bytes, bytearray)):
        return {"bytes": bytes(value).hex()}
    return value


def _dumps(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)


def _annotations(value: Any, path: str = "") -> list[str]:
    """Every cache setting in the request, with where it sits."""
    found = []
    if isinstance(value, dict):
        for key, item in value.items():
            if key in _CACHE_KEYS:
                found.append(f"{path}/{key}={_dumps(item)}")
            else:
                found.extend(_annotations(item, f"{path}/{key}"))
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            found.extend(_annotations(item, f"{path}/{index}"))
    return found


def _body(content: Any) -> tuple[str, list[str], int]:
    """(text, other parts, number of blocks) of a message or system body."""
    content = _plain(content)
    if content is None:
        return "", [], 0
    if isinstance(content, str):
        return content, [], 1
    if isinstance(content, dict):
        content = content["parts"] if isinstance(content.get("parts"), list) else [content]
    texts, parts = [], []
    for block in content if isinstance(content, list) else [content]:
        if isinstance(block, str):
            texts.append(block)
        elif isinstance(block, dict) and isinstance(block.get("text"), str):
            texts.append(block["text"])
            extra = {k: v for k, v in block.items() if k not in ("text", "type")}
            if extra:
                parts.append(_dumps(extra))
        else:
            if isinstance(block, dict) and "content" in block:  # a tool result
                text, inner, _ = _body(block["content"])
                block = {**block, "content": [text, *inner]}
                if block.get("is_error") is False:  # the default, often written out
                    del block["is_error"]
            parts.append(_dumps(block))
    return "\n".join(texts), parts, len(texts) + len(parts)


def _tool(tool: Any) -> dict[str, Any]:
    """Name, description, and schema of a tool in any provider's wrapping."""
    tool = _plain(tool)
    if not isinstance(tool, dict):
        return {"name": str(tool)}
    inner = tool.get("function") or tool.get("toolSpec")
    if isinstance(inner, dict):
        tool = {**{k: v for k, v in tool.items() if k not in ("function", "toolSpec")}, **inner}
    schema = tool.get("input_schema", tool.get("parameters", tool.get("inputSchema")))
    if isinstance(schema, dict) and set(schema) == {"json"}:
        schema = schema["json"]
    known = ("name", "description", "input_schema", "parameters", "inputSchema")
    out = {
        "name": tool.get("name", tool.get("type", "")),
        "description": tool.get("description") or "",
        "schema": _schema(schema or {}),
    }
    extra = {k: v for k, v in tool.items() if k not in known and v is not None}
    if extra.get("type") in ("function", "custom"):
        extra.pop("type")
    if extra:
        out["extra"] = extra
    return out


def _schema(schema: Any) -> Any:
    """A JSON Schema with ``required`` and ``enum`` sorted. Both are sets by the standard."""
    if isinstance(schema, dict):
        return {
            k: sorted(v, key=str)
            if k in ("required", "enum") and isinstance(v, list)
            else _schema(v)
            for k, v in schema.items()
        }
    if isinstance(schema, list):
        return [_schema(v) for v in schema]
    return schema


def read_request(request: dict[str, Any]) -> RequestContent:
    config = request.get("config")
    config = _plain(config) if config is not None else {}
    config = config if isinstance(config, dict) else {}
    system_parts = [
        _body(source)[0]
        for source in (
            request.get("system"),
            request.get("instructions"),
            request.get("system_instruction"),
            request.get("systemInstruction"),
            config.get("system_instruction"),
        )
        if source
    ]
    items = request.get("messages")
    if items is None:
        items = request.get("input", request.get("contents"))
    if isinstance(items, str):
        items = [{"role": "user", "content": items}]
    messages: list[Message] = []
    leading = True
    for item in items or []:
        dump = getattr(item, "model_dump", None)
        item = dump(exclude_none=True) if callable(dump) else item
        if isinstance(item, str):
            item = {"role": "user", "content": item}
        role = str(item.get("role") or item.get("type") or "user")
        if role in ("system", "developer") and leading:
            system_parts.append(_body(item.get("content"))[0])
            continue
        leading = False
        text, parts, blocks = _body(item.get("content", item.get("parts")))
        rest = {k: v for k, v in _plain(item).items() if k not in ("role", "content", "parts")}
        rest = {k: v for k, v in rest.items() if v not in (None, [], "")}
        if rest:  # tool_calls, tool_call_id, name, a Responses item's own fields
            parts = [*parts, _dumps(rest)]
        messages.append(Message(role, text, parts, blocks))

    tool_config = request.get("toolConfig") or request.get("tool_config") or {}
    raw_tools = request.get("tools") or config.get("tools")
    settings: dict[str, Any] = {}
    if isinstance(tool_config, dict):
        raw_tools = raw_tools or tool_config.get("tools")
        rest = {k: v for k, v in _plain(tool_config).items() if k != "tools"}
        if rest:
            settings["tool_choice"] = rest
    tools: list[dict[str, Any]] = []
    for tool in raw_tools or []:
        tool = _plain(tool)
        if not tool:
            continue
        group = tool.get("function_declarations", tool.get("functionDeclarations"))
        tools.extend(_tool(t) for t in (group if isinstance(group, list) else [tool]))
    for key, value in request.items():
        if key not in _CONTENT_KEYS and key not in _CACHE_KEYS and key not in _TRANSPORT_KEYS:
            if value is not None:
                settings[key] = _plain(value)
    for key, value in config.items():
        if key not in ("system_instruction", "tools") and value is not None:
            settings[f"config.{key}"] = value
    transport = {k: request[k] for k in sorted(_TRANSPORT_KEYS & set(request))}
    marks = _dumps([_annotations(request), transport])
    return RequestContent("\n".join(p for p in system_parts if p), messages, tools, settings, marks)


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENTENCES.split(text) if s.strip()]


def _squash(text: str) -> str:
    return " ".join(text.split())


def _copies(flat: str, view: RequestContent) -> int:
    return _squash(" ".join(" ".join([m.text, *m.parts]) for m in view.messages)).count(flat)


# --- the comparison -----------------------------------------------------------------


class SequenceChecker:
    """Compares the calls of one session in order.

    It has to see the session, not single calls: a tool that moved a clock on turn 1
    must keep sending that text on turn 2 to keep the cache, and only the history
    shows where the text came from.
    """

    def __init__(self) -> None:
        self._system_seen: set[str] = set()

    def check(self, app: dict[str, Any], sent: dict[str, Any]) -> Verdict:
        """Compare the application's request with the one that was sent."""
        before, after = read_request(app), read_request(sent)
        out = Verdict()
        now = set(_sentences(before.system))
        self._system_seen |= now
        moved = self._system(before, after, out)
        self._messages(before, after, moved, out)
        self._tools(before.tools, after.tools, out)
        self._settings(before.settings, after.settings, out)
        if before.annotations != after.annotations:
            out.changes.append(Change("annotation", "cache_settings", "request"))
        if not out.changes and _dumps_ordered(app) != _dumps_ordered(sent):
            out.changes.append(Change("normalised", "same_content_other_shape", "request"))
        return out

    def _system(self, before: RequestContent, after: RequestContent, out: Verdict) -> set[str]:
        if before.system == after.system:
            return set()
        old, new = _sentences(before.system), _sentences(after.system)
        if _squash(before.system) == _squash(after.system):
            out.changes.append(Change("normalised", "whitespace_or_blocks", "system"))
            return set()
        missing, added = Counter(old) - Counter(new), Counter(new) - Counter(old)
        if not missing and not added:
            out.changes.append(
                Change("review", "system_reordered", "system", "same sentences, another order")
            )
            return set()
        moved: set[str] = set()
        newest = after.messages[-1] if after.messages else None
        inputs = [m for m in after.messages if m.role in ("user", "tool")]
        targets = [m for m in (newest, inputs[-1] if inputs else None) if m is not None]
        last_text = _squash(" ".join(" ".join([m.text, *m.parts]) for m in targets))
        any_text = _squash(" ".join(m.text for m in after.messages))
        # The user may have typed the same words. Only an extra copy counts as moved.
        app_text = _squash(" ".join(" ".join([m.text, *m.parts]) for m in before.messages))
        for sentence in missing:
            flat = _squash(sentence)
            if flat in last_text and _copies(flat, after) > app_text.count(flat):
                moved.add(sentence)
                if _DIRECTIVE.search(sentence):
                    out.changes.append(
                        Change("unsafe", "instruction_left_system", "system",
                               f"a {len(sentence)}-character instruction now has a user's authority")
                    )  # fmt: skip
                else:
                    out.changes.append(
                        Change("review", "text_moved_to_message", "system",
                               f"{len(sentence)} characters moved to the newest input")
                    )  # fmt: skip
            elif flat in any_text and flat not in app_text:
                out.changes.append(
                    Change("unsafe", "current_value_not_in_newest_input", "system",
                           f"{len(sentence)} characters only appear in an older message")
                )  # fmt: skip
            else:
                out.changes.append(
                    Change("unsafe", "system_text_lost", "system", f"{len(sentence)} characters")
                )
        for sentence in added:
            out.changes.append(
                Change("unsafe", "system_text_added", "system", f"{len(sentence)} characters")
            )
        return moved

    def _messages(
        self, before: RequestContent, after: RequestContent, moved: set[str], out: Verdict
    ) -> None:
        old, new = before.messages, after.messages
        if len(old) != len(new):
            kind = "message_dropped" if len(new) < len(old) else "message_added"
            only_moved = len(new) == len(old) + 1 and new[-1].role == "user"
            if only_moved and self._leftover(new[-1].text) is not None and moved:
                out.changes.append(
                    Change("review", "message_added_for_moved_text", f"messages[{len(old)}]")
                )
                new = new[:-1]
            else:
                out.changes.append(
                    Change("unsafe", kind, "messages", f"{len(old)} became {len(new)}")
                )
                return
        keys = [(m.role, m.text, tuple(m.parts)) for m in old]
        sent = [(m.role, m.text, tuple(m.parts)) for m in new]
        if keys != sent and Counter(keys) == Counter(sent):
            out.changes.append(Change("unsafe", "messages_reordered", "messages"))
            return
        for index, (a, b) in enumerate(zip(old, new, strict=True)):
            where = f"messages[{index}]"
            if a.role != b.role:
                out.changes.append(
                    Change("unsafe", "role_changed", where, f"{a.role} became {b.role}")
                )
            if a.parts != b.parts:
                self._parts(a, b, where, out)
            if a.text == b.text:
                continue
            if b.text.startswith(a.text) or b.text.endswith(a.text):
                front = b.text.startswith(a.text)
                extra = b.text[len(a.text) :] if front else b.text[: -len(a.text)]
                label = self._leftover(extra)
                if label is not None:
                    detail = f"{len(extra)} characters from the system prompt"
                    if label:
                        detail += f", plus a {label}-character label"
                    out.changes.append(Change("review", "text_appended", where, detail))
                    continue
                out.changes.append(
                    Change("unsafe", "message_text_added", where, f"{len(extra)} characters")
                )
            elif _squash(a.text) == _squash(b.text):
                out.changes.append(Change("normalised", "whitespace", where))
            else:
                out.changes.append(Change("unsafe", "message_text_changed", where))

    def _parts(self, a: Message, b: Message, where: str, out: Verdict) -> None:
        if Counter(a.parts) == Counter(b.parts):
            out.changes.append(Change("unsafe", "parts_reordered", where))
            return
        # A tool result can carry the moved text as an extra block of its own.
        if len(a.parts) == len(b.parts):
            for x, y in zip(a.parts, b.parts, strict=True):
                if x != y and not self._result_grew(x, y):
                    break
            else:
                out.changes.append(Change("review", "text_appended", f"{where} tool result"))
                return
        out.changes.append(
            Change("unsafe", "non_text_content_changed", where, "image, tool call, or tool result")
        )

    def _result_grew(self, before: str, after: str) -> bool:
        x, y = json.loads(before), json.loads(after)
        if not (isinstance(x, dict) and isinstance(y, dict) and "content" in x and "content" in y):
            return False
        if {**x, "content": 0} != {**y, "content": 0} or x["content"][1:] != y["content"][1:]:
            return False
        first, second = str(x["content"][0]), str(y["content"][0])
        return second.startswith(first) and self._leftover(second[len(first) :]) is not None

    def _leftover(self, extra: str) -> int | None:
        """Characters of label around text that came from a system prompt, or None.

        None means some of the added text has no source: a tool wrote it.
        """
        rest = _squash(extra)
        found = False
        for sentence in sorted(self._system_seen, key=len, reverse=True):
            flat = _squash(sentence)
            if flat and flat in rest:
                rest = rest.replace(flat, " ")
                found = True
        rest = "".join(rest.split())
        return len(rest) if found and len(rest) <= _MAX_LABEL_CHARS else None

    @staticmethod
    def _tools(before: list[Any], after: list[Any], out: Verdict) -> None:
        old, new = [_dumps(t) for t in before], [_dumps(t) for t in after]
        if old == new:
            raw_old = [json.dumps(t, default=str) for t in before]
            if raw_old != [json.dumps(t, default=str) for t in after]:
                out.changes.append(Change("normalised", "tool_keys_reordered", "tools"))
            return
        if Counter(old) == Counter(new):
            out.changes.append(Change("normalised", "tools_reordered", "tools"))
            return
        names_old = Counter(str(t.get("name")) for t in before)
        names_new = Counter(str(t.get("name")) for t in after)
        lost, extra = names_old - names_new, names_new - names_old
        if lost:
            out.changes.append(Change("unsafe", "tool_dropped", "tools", f"{lost.total()} tool(s)"))
        if extra:
            out.changes.append(Change("unsafe", "tool_added", "tools", f"{extra.total()} tool(s)"))
        if not lost and not extra:
            changed = (Counter(old) - Counter(new)).total()
            out.changes.append(
                Change("unsafe", "tool_definition_changed", "tools", f"{changed} tool(s)")
            )

    @staticmethod
    def _settings(before: dict[str, Any], after: dict[str, Any], out: Verdict) -> None:
        for key in sorted(set(before) | set(after)):
            if _dumps(before.get(key)) == _dumps(after.get(key)):
                continue
            known = key in _BEHAVIOUR_KEYS or key.startswith("config.")
            what = "changed" if key in before and key in after else (
                "dropped" if key in before else "added"
            )  # fmt: skip
            level = "unsafe" if known or what == "dropped" else "unknown"
            out.changes.append(Change(level, f"setting_{what}", key))


def _dumps_ordered(value: Any) -> str:
    return json.dumps(_plain(value), ensure_ascii=False, default=str)


def check_request(app: dict[str, Any], sent: dict[str, Any]) -> Verdict:
    """Compare a single request with what was sent for it."""
    return SequenceChecker().check(app, sent)


def check_sequence(app: Sequence[dict[str, Any]], sent: Sequence[dict[str, Any]]) -> list[Verdict]:
    """Compare every call of one session. Both sides must hold the same number of calls."""
    if len(app) != len(sent):
        verdict = Verdict(
            [Change("unsafe", "calls_differ", "session", f"{len(app)} became {len(sent)}")]
        )
        return [verdict]
    checker = SequenceChecker()
    return [checker.check(a, b) for a, b in zip(app, sent, strict=True)]


def worst(verdicts: Iterable[Verdict]) -> str:
    return max((v.level for v in verdicts), key=LEVELS.index, default="identical")
