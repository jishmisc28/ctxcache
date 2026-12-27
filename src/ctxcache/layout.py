"""Prompt layout optimization and volatile relocation."""

from __future__ import annotations

from typing import Any

from ctxcache.fingerprint import fingerprint_content
from ctxcache.offload import offload_large_tool_outputs
from ctxcache.volatile_text import split_volatile


class LayoutMemory:
    """Exact suffixes already sent, so a later turn can repeat those bytes.

    Keyed by the index and fingerprint of the application's original message.
    A rewritten message does not match, and the old suffix is not applied to it.
    """

    def __init__(self) -> None:
        self._by_index: dict[int, tuple[str, str, dict[str, Any] | None]] = {}

    def replay(self, index: int, message: dict[str, Any]) -> dict[str, Any] | None:
        """The message as it was sent before, with its suffix, or None if not seen."""
        found = self._by_index.get(index)
        if found is None:
            return None
        digest, suffix, empty_block = found
        if digest != fingerprint_content(message):
            return None
        content = message.get("content")
        if empty_block is not None and isinstance(content, str):
            # It was a list while it carried the caller's cache marker. Keep the
            # list, or the provider sees one block where it cached two.
            message = {**message, "content": [{**empty_block, "text": content}]}
        return _with_suffix(message, suffix)

    def remember(self, index: int, message: dict[str, Any], suffix: str) -> None:
        content = message.get("content")
        empty_block = _text_block_like(content, "") if isinstance(content, list) else None
        self._by_index[index] = (fingerprint_content(message), suffix, empty_block)

    def __bool__(self) -> bool:
        return bool(self._by_index)


def _text_block_like(blocks: list[Any], text: str) -> dict[str, Any]:
    """A text block in the shape its neighbours use.

    Anthropic and OpenAI Chat require ``type: text``, OpenAI Responses requires
    ``type: input_text``, and Bedrock Converse rejects a ``type`` key.
    """
    types = [str(b["type"]) for b in blocks if isinstance(b, dict) and "type" in b]
    if any(kind.startswith("input_") for kind in types):
        return {"type": "input_text", "text": text}
    if types or not blocks or any(isinstance(b, str) for b in blocks):
        return {"type": "text", "text": text}
    return {"text": text}


def _with_suffix(message: dict[str, Any], suffix: str) -> dict[str, Any]:
    updated = dict(message)
    content = updated.get("content", "")
    if isinstance(content, str):
        updated["content"] = f"{content}{suffix}"
    elif isinstance(content, list):
        blocks: list[Any] = []
        for block in content:
            blocks.append(dict(block) if isinstance(block, dict) else block)
        blocks.append(_text_block_like(blocks, suffix.lstrip("\n")))
        updated["content"] = blocks
    return updated


def _runtime_suffix(snippets: list[str]) -> str:
    block = "\n".join(snippets)
    return f"\n\n[Runtime Context:\n{block}]"


def _not_moved_change(count: int) -> dict[str, Any]:
    return {
        "kind": "volatile_not_moved",
        "source": "system",
        "count": count,
        "details": (
            f"{count} system sentence(s) hold a per-call value inside an instruction. "
            "Moving them could change behavior, so they were left in place and will miss "
            "the cache. Put the value on its own line."
        ),
    }


def attach_to_tail(
    messages: list[dict[str, Any]],
    snippets: list[str],
    memory: LayoutMemory | None = None,
    notes: list[str] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Write per-call text onto the newest message, and repeat what was sent before.

    ``snippets`` came out of the system prompt. ``notes`` came from
    ``ctxcache.volatile(...)``. When ``memory`` is set, a suffix already sent on an
    earlier message is written again unchanged, because the provider has cached
    those bytes. The current values are always sent, even when that costs a miss.
    """
    pending = [*snippets, *(notes or [])]
    result = [dict(m) for m in messages]
    changes: list[dict[str, Any]] = []

    # A tool result is the newest input in an agent loop, so it can carry the text too.
    target_idx = None
    for idx in range(len(result) - 1, -1, -1):
        writable = isinstance(result[idx].get("content"), (str, list))
        if result[idx].get("role") == "user" or (result[idx].get("role") == "tool" and writable):
            target_idx = idx
            break

    def record(kind: str, index: int, **extra: Any) -> None:
        changes.append({"kind": kind, "source": "system", "target_message_index": index, **extra})

    if memory:
        for idx, message in enumerate(result):
            if idx == target_idx and pending:
                continue
            sent_before = memory.replay(idx, message)
            if sent_before is not None:
                result[idx] = sent_before
                record("volatile_retained", idx)

    if not pending:
        return result, changes

    if target_idx is None:
        result.append({"role": "user", "content": _runtime_suffix(pending).lstrip("\n")})
        record("volatile_relocated", len(result) - 1, snippets=len(pending))
        return result, changes

    original = result[target_idx]
    if isinstance(original.get("content", ""), (str, list)):
        suffix = _runtime_suffix(pending)
        result[target_idx] = _with_suffix(original, suffix)
        if memory is not None:
            memory.remember(target_idx, original, suffix)
    record("volatile_relocated", target_idx, snippets=len(pending))
    return result, changes


def relocate_volatile_in_system(
    system: str,
    messages: list[dict[str, Any]],
    memory: LayoutMemory | None = None,
    notes: list[str] | None = None,
) -> tuple[str, list[dict[str, Any]], list[dict[str, Any]]]:
    """Move per-call statements from a string system prompt to the user turn (INV-05).

    Returns (optimized_system, optimized_messages, changes).
    """
    split = split_volatile(system)
    changes = [_not_moved_change(split.kept_in_place)] if split.kept_in_place else []
    if not split.moved and not notes and not memory:
        return system, messages, changes
    new_messages, attached = attach_to_tail(messages, split.moved, memory, notes)
    return split.stable, new_messages, changes + attached


def split_system_blocks(system: list[Any]) -> tuple[list[Any], list[str], int]:
    """Split volatile text out of a block-shaped system prompt, block by block.

    Blocks keep their positions, so text after a cache checkpoint is never pulled
    in front of it. When a block empties, its ``cache_control`` moves to the block
    before it, and a ``cachePoint`` with nothing before it is dropped because the
    provider rejects one.
    """
    rebuilt: list[Any] = []
    moved: list[str] = []
    kept = 0
    for block in system:
        if not (isinstance(block, dict) and isinstance(block.get("text"), str)):
            if isinstance(block, dict) and "cachePoint" in block and not rebuilt:
                continue
            rebuilt.append(block)
            continue
        split = split_volatile(block["text"])
        moved.extend(split.moved)
        kept += split.kept_in_place
        if not split.moved:
            rebuilt.append(block)
        elif split.stable:
            rebuilt.append({**block, "text": split.stable})
        elif "cache_control" in block and rebuilt and isinstance(rebuilt[-1], dict):
            rebuilt[-1] = {"cache_control": block["cache_control"], **rebuilt[-1]}
    if not moved:
        return system, [], kept
    return rebuilt, moved, kept


def optimize_layout(
    system: str,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None = None,
    memory: LayoutMemory | None = None,
    notes: list[str] | None = None,
) -> tuple[str, list[dict[str, Any]], list[dict[str, Any]]]:
    """Apply all optimize-mode layout transformations and record all changes (INV-05)."""
    new_system, new_messages, changes = relocate_volatile_in_system(
        system, messages, memory=memory, notes=notes
    )
    new_messages, offload_changes = offload_large_tool_outputs(new_messages, tools)
    return new_system, new_messages, [*changes, *offload_changes]


def optimize_converse_system(
    system: list[Any],
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None = None,
    memory: LayoutMemory | None = None,
    notes: list[str] | None = None,
) -> tuple[list[Any], list[dict[str, Any]], list[dict[str, Any]]]:
    """Move a clock out of a block-shaped system and leave cache checkpoints alone."""
    new_system, moved, kept = split_system_blocks(system)
    changes = [_not_moved_change(kept)] if kept else []
    new_messages = messages
    if moved or notes or memory:
        new_messages, attached = attach_to_tail(messages, moved, memory, notes)
        changes.extend(attached)
    new_messages, offload_changes = offload_large_tool_outputs(new_messages, tools)
    return new_system, new_messages, [*changes, *offload_changes]


def optimize_chat_messages(
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None = None,
    memory: LayoutMemory | None = None,
    notes: list[str] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Relocate volatile text from the leading system or developer messages.

    Chat Completions keeps the system text in ``messages``, not a top-level
    ``system`` field. A system message later in the conversation is left alone:
    it is history the provider already cached.
    """
    head: list[dict[str, Any]] = []
    moved: list[str] = []
    kept = 0
    for message in messages:
        if message.get("role") not in ("system", "developer"):
            break
        content = message.get("content")
        if isinstance(content, str):
            split = split_volatile(content)
            moved.extend(split.moved)
            kept += split.kept_in_place
            if split.moved and not split.stable:
                continue  # Nothing but a clock. An empty system message is invalid.
            head.append({**message, "content": split.stable} if split.moved else message)
        elif isinstance(content, list):
            blocks, block_moved, block_kept = split_system_blocks(content)
            moved.extend(block_moved)
            kept += block_kept
            if block_moved and not blocks:
                continue
            head.append({**message, "content": blocks} if block_moved else message)
        else:
            head.append(message)
    n_head = next(
        (i for i, m in enumerate(messages) if m.get("role") not in ("system", "developer")),
        len(messages),
    )
    rest = messages[n_head:]
    changes = [_not_moved_change(kept)] if kept else []
    if moved or notes or memory:
        rest, attached = attach_to_tail(rest, moved, memory, notes)
        changes.extend(attached)
    rest, offload_changes = offload_large_tool_outputs(rest, tools)
    return [*head, *rest], [*changes, *offload_changes]
