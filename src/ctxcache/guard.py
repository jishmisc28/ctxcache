"""Prefix guard and break taxonomy."""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from ctxcache.exceptions import CtxCachePrefixBreak
from ctxcache.fingerprint import fingerprint_content
from ctxcache.toolorder import tool_name
from ctxcache.volatile_text import VOLATILE_PATTERN

# Taxonomy of cause codes and user attribution
# INV-10: below_minimum, short_session, ttl_expired, and provider_miss are NEVER user-caused.
CAUSE_ATTRIBUTION: dict[str, bool] = {
    "below_minimum": False,
    "short_session": False,
    "ttl_expired": False,
    "provider_miss": False,
    "params_changed": True,
    "tools_changed": True,
    "tools_reordered": True,
    "volatile_in_prefix": True,
    "system_changed": True,
    "session_mutated": True,
    "image_toggled": True,
    "history_rewritten": True,
    "no_breakpoints": True,
    "metadata_dropped": False,  # Framework caused
    "cold_subagent": False,  # Design trade-off
}


def is_user_caused(cause: str) -> bool:
    """Return whether a prefix break cause is attributable to user/application code (INV-10)."""
    return CAUSE_ATTRIBUTION.get(cause, False)


@dataclass(frozen=True)
class BreakEvent:
    cause: str
    user_caused: bool
    level: str  # "tools", "system", "messages"
    message_index: int | None
    tokens_rewritten: int
    details: str


def _message_print(message: Any) -> str:
    """Fingerprint of a message. A string is taken to be one already."""
    return message if isinstance(message, str) else fingerprint_content(message)


# How much of each end of a message to remember. Long enough that two different
# questions rarely share it, short enough to survive an edit in the middle.
_EDGE_CHARS = 24
_MAX_CONVERSATIONS = 64
_LARGE_MESSAGE_CHARS = 4000  # about 1,000 tokens, the usual cache minimum
Edges = tuple[str, str, int]


def _message_edges(message: Any) -> Edges:
    """Fingerprints of the first and last few characters of a message's text, and its length.

    An edited message usually keeps one end. A new question keeps neither. Only
    hashes are kept, so prompts do not stay in memory.
    """
    if not isinstance(message, dict):
        return "", "", 0
    content = message.get("content", message.get("parts"))
    if isinstance(content, list):
        content = "".join(
            str(b.get("text", "")) if isinstance(b, dict) else str(b) for b in content
        )
    if not isinstance(content, str) or len(content) < _EDGE_CHARS:
        return "", "", 0
    role = str(message.get("role"))
    return (
        fingerprint_content({"role": role, "content": content[:_EDGE_CHARS]}),
        fingerprint_content({"role": role, "content": content[-_EDGE_CHARS:]}),
        len(content),
    )


def find_history_rewrite(
    previous: Sequence[str],
    current: Sequence[str],
    previous_edges: Sequence[Edges] = (),
    current_edges: Sequence[Edges] = (),
) -> tuple[int, str] | None:
    """(message index, what happened) when earlier messages were changed, else None.

    ``previous`` and ``current`` are message fingerprints. A changed message is not
    by itself a rewrite. These are all healthy, because the system prompt and tools
    still hit the cache:

    - the conversation grew, was retried, or was rewound to an earlier point;
    - a new question follows the same shared messages (few-shot examples);
    - a new conversation started, sharing nothing with the last one.
    """
    shared = 0
    for before, after in zip(previous, current, strict=False):
        if before != after:
            break
        shared += 1
    if shared == min(len(previous), len(current)):
        return None

    if shared < len(previous_edges) and shared < len(current_edges):
        head, tail, size = previous_edges[shared]
        new_head, new_tail, new_size = current_edges[shared]
        same_head = bool(head) and head == new_head
        same_tail = bool(tail) and tail == new_tail
        if same_head or same_tail:
            if not shared == len(previous) - 1 == len(current) - 1:
                return shared, f"Historical message at index {shared} was edited"
            # Two newest messages built from one template are normal. A large one
            # that changes at the start and not at the end loses everything after
            # the change.
            if not same_head and min(size, new_size) >= _LARGE_MESSAGE_CHARS:
                return shared, f"The start of the large message at index {shared} changed"
            return None

    if shared == 0:
        # Did the tail of the last call survive under a different start?
        kept = set(previous[1:]) & set(current)
        run = any(
            previous[i : i + 2] == list(current[j : j + 2])
            for i in range(1, len(previous) - 1)
            for j in range(len(current) - 1)
        )
        if run or (len(previous) > 1 and previous[-1] in kept and len(current) > 1):
            return 0, "Earlier messages were dropped or replaced at the start of the history"
        if len(previous) < len(current) <= len(previous) + 2:
            # One reply and one new message longer, so it reads as the next turn.
            return 0, "Historical message at index 0 was modified"
        return None
    if shared >= len(previous) - 1:
        # Only the newest message differs. A follow-up turn on top of it means the
        # application changed that message after sending it.
        if len(current) > len(previous):
            return shared, f"Historical message at index {shared} was modified"
        return None
    return shared, f"Historical message at index {shared} was modified"


def classify_break_cause(
    prev_params: dict[str, Any],
    curr_params: dict[str, Any],
    prev_tools: list[dict[str, Any]],
    curr_tools: list[dict[str, Any]],
    prev_system: str,
    curr_system: str,
    prev_messages: Sequence[dict[str, Any] | str],
    curr_messages: Sequence[dict[str, Any] | str],
    total_tokens: int,
    min_prefix_tokens: int,
    time_gap_seconds: float,
    ttl_seconds: float,
    provider_read_tokens: int | None = None,
    prev_edges: Sequence[Edges] | None = None,
    curr_edges: Sequence[Edges] | None = None,
) -> BreakEvent | None:
    """Classifies divergence between calls strictly in precedence order."""
    # 1. below_minimum
    if total_tokens < min_prefix_tokens:
        return BreakEvent(
            cause="below_minimum",
            user_caused=False,
            level="system",
            message_index=None,
            tokens_rewritten=0,
            details=f"Context tokens ({total_tokens}) below provider minimum ({min_prefix_tokens})",
        )

    # 3. ttl_expired
    if time_gap_seconds > ttl_seconds:
        return BreakEvent(
            cause="ttl_expired",
            user_caused=False,
            level="system",
            message_index=None,
            tokens_rewritten=total_tokens,
            details=f"Call gap ({time_gap_seconds:.1f}s) exceeded provider TTL ({ttl_seconds:.1f}s)",
        )

    # 4. provider_miss
    # Only when the caller supplies the provider's read count. A missing count
    # means the call has not been answered yet, which is not a miss.
    if (
        provider_read_tokens is not None
        and prev_params == curr_params
        and prev_tools == curr_tools
        and prev_system == curr_system
        and prev_messages == curr_messages[: len(prev_messages)]
        and provider_read_tokens == 0
        and len(prev_messages) > 0
    ):
        return BreakEvent(
            cause="provider_miss",
            user_caused=False,
            level="system",
            message_index=None,
            tokens_rewritten=total_tokens,
            details="Identical prefix within TTL had 0 cached tokens reported by provider",
        )

    # 5. params_changed. Sampling settings such as temperature are not part of the
    # cached prompt, so changing them is not a break.
    for k in ("model", "tool_choice", "parallel_tool_calls"):
        if prev_params.get(k) != curr_params.get(k):
            return BreakEvent(
                cause="params_changed",
                user_caused=True,
                level="system",
                message_index=None,
                tokens_rewritten=total_tokens,
                details=f"Parameter '{k}' changed from '{prev_params.get(k)}' to '{curr_params.get(k)}'",
            )

    # 6 & 7. tools_changed / tools_reordered
    prev_names = [tool_name(t) for t in prev_tools]
    curr_names = [tool_name(t) for t in curr_tools]
    if sorted(prev_names) == sorted(curr_names) and prev_names != curr_names:
        return BreakEvent(
            cause="tools_reordered",
            user_caused=True,
            level="tools",
            message_index=None,
            tokens_rewritten=total_tokens,
            details=f"Tools order changed: {prev_names} -> {curr_names}",
        )
    if prev_tools != curr_tools:
        return BreakEvent(
            cause="tools_changed",
            user_caused=True,
            level="tools",
            message_index=None,
            tokens_rewritten=total_tokens,
            details="Tool definitions or count differed from previous call",
        )

    # 8. volatile_in_prefix
    if prev_system != curr_system:
        if VOLATILE_PATTERN.search(curr_system):
            return BreakEvent(
                cause="volatile_in_prefix",
                user_caused=True,
                level="system",
                message_index=0,
                tokens_rewritten=total_tokens,
                details="Detected volatile timestamp, date, or git hash in system prompt",
            )
        # 9. system_changed
        return BreakEvent(
            cause="system_changed",
            user_caused=True,
            level="system",
            message_index=0,
            tokens_rewritten=total_tokens,
            details="System prompt differed from previous call",
        )

    # 12. history_rewritten
    rewrite = find_history_rewrite(
        [_message_print(m) for m in prev_messages],
        [_message_print(m) for m in curr_messages],
        [_message_edges(m) for m in prev_messages] if prev_edges is None else prev_edges,
        [_message_edges(m) for m in curr_messages] if curr_edges is None else curr_edges,
    )
    if rewrite is not None:
        index, details = rewrite
        return BreakEvent(
            cause="history_rewritten",
            user_caused=True,
            level="messages",
            message_index=index,
            tokens_rewritten=total_tokens,
            details=details,
        )

    return None


class PrefixGuard:
    """Tracks session history and verifies prefix stability across consecutive calls."""

    def __init__(
        self, strict: bool = False, min_prefix_tokens: int = 2048, ttl_seconds: float = 3600.0
    ):
        self.strict = strict
        self.min_prefix_tokens = min_prefix_tokens
        self.ttl_seconds = ttl_seconds
        self.prev_params: dict[str, Any] = {}
        self.prev_tools: list[dict[str, Any]] = []
        self.prev_system: str = ""
        # Fingerprints, not the messages. A caller that edits a message dict in place
        # would otherwise edit our copy too, and prompts would stay in memory.
        self.prev_messages: list[str] = []
        self.prev_edges: list[Edges] = []
        # Conversations seen lately, by first message. A server that never passes a
        # session id interleaves several, and each continues its own.
        self._conversations: OrderedDict[str, tuple[list[str], list[Edges]]] = OrderedDict()
        self.conversation_grew = False
        self.last_ts: float | None = None

    def evaluate_call(
        self,
        curr_params: dict[str, Any],
        curr_tools: list[dict[str, Any]],
        curr_system: str,
        curr_messages: list[dict[str, Any]],
        total_tokens: int,
        ts: float,
        provider_read_tokens: int | None = None,
    ) -> BreakEvent | None:
        """Evaluate upcoming call against previous call state."""
        time_gap = (ts - self.last_ts) if self.last_ts is not None else 0.0
        prints = [fingerprint_content(m) for m in curr_messages]
        edges = [_message_edges(m) for m in curr_messages]
        curr_tools = [{"name": tool_name(t), "print": fingerprint_content(t)} for t in curr_tools]
        previous, previous_edges = self.prev_messages, self.prev_edges
        if prints and prints[0] in self._conversations:
            previous, previous_edges = self._conversations[prints[0]]
        grew = bool(previous) and len(prints) > len(previous)
        grew = grew and prints[: len(previous)] == previous

        event = None
        if self.prev_messages or self.prev_system or self.prev_tools:
            event = classify_break_cause(
                prev_params=self.prev_params,
                curr_params=curr_params,
                prev_tools=self.prev_tools,
                curr_tools=curr_tools,
                prev_system=self.prev_system,
                curr_system=curr_system,
                prev_messages=previous,
                curr_messages=prints,
                total_tokens=total_tokens,
                min_prefix_tokens=self.min_prefix_tokens,
                time_gap_seconds=time_gap,
                ttl_seconds=self.ttl_seconds,
                provider_read_tokens=provider_read_tokens,
                prev_edges=previous_edges,
                curr_edges=edges,
            )
        elif total_tokens < self.min_prefix_tokens:
            event = BreakEvent(
                cause="below_minimum",
                user_caused=False,
                level="system",
                message_index=None,
                tokens_rewritten=0,
                details=f"Context tokens ({total_tokens}) below provider minimum ({self.min_prefix_tokens})",
            )

        if event is not None and self.strict and event.user_caused:
            raise CtxCachePrefixBreak(
                f"Prefix break detected: {event.cause} ({event.details})",
                cause=event.cause,
                level=event.level,
                message_index=event.message_index,
            )

        # Update previous call state
        self.prev_params = dict(curr_params)
        self.prev_tools = list(curr_tools)
        self.prev_system = curr_system
        self.prev_messages = prints
        self.prev_edges = edges
        if prints:
            self._conversations[prints[0]] = (prints, edges)
            self._conversations.move_to_end(prints[0])
            while len(self._conversations) > _MAX_CONVERSATIONS:
                self._conversations.popitem(last=False)
        if previous:
            self.conversation_grew = grew
        self.last_ts = ts

        return event
