# Copied by scripts/sync_conformance.py from src/ctxcache/lab/provider_model.py. Edit it there.
"""A model of each provider's prompt cache, written from its documentation.

The model reads the exact request the client sent, in the provider's own format.
It returns usage in the provider's own field names, so the wrapped client parses
it the same way it parses a real response. It never calls a network.

Rules and sources, all read 2026-12-25:

Anthropic  https://platform.claude.com/docs/en/build-with-claude/prompt-caching
    Explicit markers (at most 4) plus an optional top-level automatic marker on
    the last block. Each marker looks back over at most 20 block positions. The
    entry lives 5 minutes or 1 hour, refreshed on read. Nothing below the
    model's minimum is cached.
OpenAI     https://developers.openai.com/api/docs/guides/prompt-caching
    From GPT-6.2, top-level ``instructions`` are placed after the input and are
    never cached. Before GPT-5.6: automatic breakpoints at a fixed token interval (2,048 for
    GPT-5.5), reported in multiples of 128, no write charge. From GPT-5.6: one
    automatic breakpoint at the end of the latest message plus explicit ones.
Bedrock    https://docs.aws.amazon.com/bedrock/latest/userguide/prompt-caching.html
    ``cachePoint`` blocks, about 20 blocks of lookback, 5 minutes.
Gemini     https://ai.google.dev/gemini-api/docs/caching
    Implicit caching is opportunistic. The model is the best case: any shared
    prefix above the minimum is read. Real hit rates are lower.

An entry can be read only once the first reply has started, so calls sent side by
side do not share one. Pass ``ready`` to say when that was.

Known simplifications: every request reaches the same machine, nothing is evicted
early, and tokens are estimated from characters.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, replace
from typing import Any

from prompt_cache_conformance.judge.cost import (
    get_model_pricing,
    instructions_after_input,
    supports_explicit_breakpoints,
)

LOOKBACK = 20
# Message fields that are not prompt text, or that are read on their own.
_MESSAGE_FRAME = {
    "role", "content", "parts", "id", "status", "name", "type", "phase",
    "cache_control", "prompt_cache_breakpoint",
}  # fmt: skip
CHARS_PER_TOKEN = 3.85


def message_settings(provider: str, model: str, request: dict[str, Any]) -> dict[str, Any]:
    """Claude settings that are part of the prompt from the first message on.

    Changing one of them loses the cached messages. Tools and system prompt can stay
    cached, or not, depending on the model. This keeps them, the better case. A value set
    to the documented default is the same as no value.
    https://platform.claude.com/docs/en/build-with-claude/thinking/reference/context-and-caching
    https://platform.claude.com/docs/en/build-with-claude/effort (both read 2026-12-27)
    """
    if provider != "anthropic":
        return {}
    thinking = {k: v for k, v in (request.get("thinking") or {}).items() if k != "display"}
    default = "adaptive" if re.search(r"-5(-|$)", model) else "disabled"
    kind = thinking.get("type", default)
    budget = thinking.get("budget_tokens") if kind == "enabled" else None
    medium = re.search(r"(sonnet-5-6|opus-5-[56]|haiku-5-5)", model)
    effort = (request.get("output_config") or {}).get("effort")
    choice = request.get("tool_choice") or {}
    return {
        "thinking": [kind, budget],
        "effort": effort or ("medium" if medium else "high"),
        "tool_choice": [choice.get("type", "auto"), choice.get("name")],
        "images": _has_image(request.get("messages")),
    }


def _has_image(value: Any) -> bool:
    if isinstance(value, list):
        return any(_has_image(v) for v in value)
    return isinstance(value, dict) and (
        value.get("type") == "image" or _has_image(value.get("content"))
    )


def tokens_of(text: str) -> int:
    return max(1, round(len(text) / CHARS_PER_TOKEN)) if text else 0


@dataclass(frozen=True)
class Block:
    """One unit of the rendered prompt."""

    text: str
    marker_ttl: float | None = None  # seconds, when a breakpoint sits after this block
    ends_message: bool = False
    instructions: bool = False
    tool: str = ""  # "tool_use" or "tool_result": a run of one kind is one lookback position


@dataclass(frozen=True)
class CacheResult:
    read: int
    write_5m: int
    write_1h: int
    uncached: int

    @property
    def total(self) -> int:
        return self.read + self.write_5m + self.write_1h + self.uncached


def _content_blocks(role: str, content: Any) -> list[tuple[str, dict[str, Any]]]:
    """(text, original block) pairs for a message body in any provider's shape."""
    if isinstance(content, str):
        return [(f"{role}:{content}", {})]
    out: list[tuple[str, dict[str, Any]]] = []
    for part in content if isinstance(content, list) else []:
        if isinstance(part, str):
            out.append((f"{role}:{part}", {}))
        elif isinstance(part, dict):
            if set(part) == {"cachePoint"}:
                out.append(("", part))
                continue
            kept = {
                k: v
                for k, v in part.items()
                if k not in ("cache_control", "prompt_cache_breakpoint")
            }
            inner = kept.get("content")
            if kept.get("type") == "tool_result" and isinstance(inner, list):
                # A string and a one-item text list are the same result, marked or not.
                clean = [
                    {k: v for k, v in i.items() if k != "cache_control"}
                    if isinstance(i, dict)
                    else i
                    for i in inner
                ]
                one = clean[0] if len(clean) == 1 and isinstance(clean[0], dict) else {}
                kept["content"] = one["text"] if set(one) == {"type", "text"} else clean
            text = kept["text"] if isinstance(kept.get("text"), str) else json.dumps(kept)
            out.append((f"{role}:{text}", part))
    return out


def _tool_text(tool: Any) -> str:
    if isinstance(tool, dict):
        tool = {k: v for k, v in tool.items() if k != "cache_control"}
    return "tool:" + json.dumps(tool)


def render(provider: str, request: dict[str, Any], model: str | None = None) -> list[Block]:
    """The prompt in cache order: tools, then system, then messages."""
    model = model or str(request.get("model"))
    last_instructions = request.get("instructions")
    if not (last_instructions and instructions_after_input(provider, model)):
        last_instructions = None
    blocks: list[Block] = []

    def add(text: str, source: dict[str, Any], *, instructions: bool = False) -> None:
        if "cachePoint" in source:
            if blocks:
                last = blocks.pop()
                ttl = 3600.0 if source["cachePoint"].get("ttl") == "1h" else 300.0
                blocks.append(replace(last, marker_ttl=ttl))
            return
        ttl_seconds: float | None = None
        control = source.get("cache_control")
        if isinstance(control, dict):
            ttl_seconds = 3600.0 if control.get("ttl") == "1h" else 300.0
        if source.get("prompt_cache_breakpoint"):
            ttl_seconds = 1800.0
        kind = str(source.get("type"))
        tool = kind if kind in ("tool_use", "tool_result") else ""
        blocks.append(Block(text, ttl_seconds, False, instructions, tool))

    config = request.get("config") or {}
    tools = (
        request.get("tools")
        or (request.get("toolConfig") or {}).get("tools")
        or (config.get("tools") if isinstance(config, dict) else None)
        or []
    )
    for tool in tools:
        if isinstance(tool, dict) and "cachePoint" in tool:
            add("", tool)
        else:
            add(_tool_text(tool), tool if isinstance(tool, dict) else {}, instructions=True)
    system = (
        request.get("system")
        or (None if last_instructions else request.get("instructions"))
        or (config.get("system_instruction") if isinstance(config, dict) else None)
    )
    if system:
        for text, source in _content_blocks("system", system):
            add(text, source, instructions=True)
    messages = request.get("messages") or request.get("input") or request.get("contents") or []
    if isinstance(messages, str):
        messages = [{"role": "user", "content": messages}]
    leading = True
    for message in messages:
        role = str(message.get("role", "user"))
        leading = leading and role in ("system", "developer")
        body = message.get("content", message.get("parts", ""))
        parts = _content_blocks(role, body)
        # Tool calls and results that OpenAI formats keep outside ``content``.
        extra = {k: v for k, v in message.items() if k not in _MESSAGE_FRAME}
        if extra:
            parts.append((f"{role}:{json.dumps(extra, default=str)}", {}))
        for text, source in parts:
            add(text, source, instructions=leading)
        if blocks:
            last = blocks.pop()
            blocks.append(replace(last, ends_message=True))
    if provider == "anthropic" and request.get("cache_control") and blocks:
        last = blocks.pop()
        ttl = 3600.0 if request["cache_control"].get("ttl") == "1h" else 300.0
        blocks.append(replace(last, marker_ttl=last.marker_ttl or ttl, ends_message=True))
    if last_instructions:
        blocks.append(Block(f"system:{last_instructions}"))
    return blocks


class ProviderCacheModel:
    """Cache state for one organisation on one model."""

    def __init__(self, provider: str, model: str):
        self.provider = provider
        self.model = model
        self.pricing = get_model_pricing(provider, model)
        self.minimum = self.pricing.min_prefix_tokens
        self.explicit_openai = supports_explicit_breakpoints(provider, model)
        # prefix hash -> (expires at, lifetime, readable from)
        self._entries: dict[str, tuple[float, float, float]] = {}
        # About the latest call: its blocks, where each ends in tokens, and each prefix hash.
        self.blocks: list[Block] = []
        self.ends: list[int] = []
        self.hashes: list[str] = []
        # The longest entry it could have used and did not: (tokens, why).
        # why: "expired", "not_ready" (its reply had not started), "out_of_reach".
        self.missed: tuple[int, str] | None = None

    def render(self, request: dict[str, Any]) -> list[Block]:
        """The prompt in cache order: tools, then system, then messages."""
        return render(self.provider, request, self.model)

    def call(self, request: dict[str, Any], now: float, ready: float | None = None) -> CacheResult:
        """Apply one request to the cache and return its token split.

        ``ready`` is when the reply started. Entries written here can be read from then on.
        """
        ready = now if ready is None else max(now, ready)
        blocks = self.render(request)
        hashes: list[str] = []
        ends: list[int] = []
        digest = hashlib.sha256(self.model.encode())
        total = 0
        settings = json.dumps(message_settings(self.provider, self.model, request))
        for index, block in enumerate(blocks):
            if not block.instructions and (index == 0 or blocks[index - 1].instructions):
                digest.update(settings.encode())
            digest.update(block.text.encode("utf-8", errors="surrogatepass") + b"\0")
            hashes.append(digest.hexdigest())
            total += tokens_of(block.text)
            ends.append(total)
        self.blocks, self.ends, self.hashes = blocks, ends, hashes
        self.missed = None

        if self.provider in ("anthropic", "bedrock") and self.pricing.read_multiplier < 1:
            return self._with_markers(blocks, hashes, ends, total, now, ready)
        if self.explicit_openai:
            options = request.get("prompt_cache_options") or {}
            automatic = options.get("mode", "implicit") != "explicit"
            return self._openai_messages(blocks, hashes, ends, total, now, ready, automatic)
        if self.provider in ("openai", "gemini"):
            return self._automatic(blocks, total, now, ready)
        return CacheResult(0, 0, 0, total)

    def _live(self, key: str, now: float) -> bool:
        entry = self._entries.get(key)
        return entry is not None and entry[0] > now >= entry[2]

    def _touch(self, key: str, now: float) -> None:
        _, lifetime, readable = self._entries[key]
        self._entries[key] = (now + lifetime, lifetime, readable)

    def _write(self, key: str, now: float, lifetime: float, ready: float) -> None:
        old = self._entries.get(key)
        if old is not None and old[0] > now:  # Two calls side by side wrote the same entry.
            ready = min(ready, old[2])
        self._entries[key] = (now + lifetime, lifetime, ready)

    def _note_miss(self, keys: list[tuple[int, str]], read: int, now: float) -> None:
        """Remember the longest entry that exists for this prompt and was not read."""
        for end, key in reversed(keys):
            if end <= read:
                return
            entry = self._entries.get(key)
            if entry is not None:
                why = "expired" if entry[0] <= now else "not_ready"
                self.missed = (end, "out_of_reach" if self._live(key, now) else why)
                return

    def _with_markers(
        self, blocks: list[Block], hashes: list[str], ends: list[int], total: int, now: float,
        ready: float,
    ) -> CacheResult:  # fmt: skip
        marks = [i for i, b in enumerate(blocks) if b.marker_ttl is not None]
        if len(marks) > 4:
            raise ValueError("400: a request can carry at most 4 cache breakpoints")
        lifetimes = [blocks[i].marker_ttl or 0.0 for i in marks]
        if any(later > earlier for earlier, later in zip(lifetimes, lifetimes[1:], strict=False)):
            raise ValueError("400: a 1-hour breakpoint must come before 5-minute breakpoints")
        eligible = [i for i in marks if ends[i] >= self.minimum]
        hit = -1
        for i in eligible:
            positions = 0
            for j in range(i, -1, -1):
                follows = j < i and blocks[j].tool and blocks[j].tool == blocks[j + 1].tool
                positions += not follows
                if positions > LOOKBACK:
                    break
                if self._live(hashes[j], now):
                    hit = max(hit, j)
                    break
        if hit >= 0:
            self._touch(hashes[hit], now)
        read = ends[hit] if hit >= 0 else 0
        self._note_miss(list(zip(ends, hashes, strict=True)), read, now)
        position = read
        written = {300.0: 0, 3600.0: 0}
        for i in eligible:
            if i <= hit:
                continue
            lifetime = blocks[i].marker_ttl or 300.0
            written[lifetime] += ends[i] - position
            position = ends[i]
            self._write(hashes[i], now, lifetime, ready)
        return CacheResult(read, written[300.0], written[3600.0], total - position)

    def _openai_messages(
        self,
        blocks: list[Block],
        hashes: list[str],
        ends: list[int],
        total: int,
        now: float,
        ready: float,
        automatic: bool,
    ) -> CacheResult:
        """GPT-5.6 and later: explicit breakpoints, plus the automatic one unless it is off."""
        message_ends = [i for i, b in enumerate(blocks) if b.ends_message]
        instruction_ends = [i for i, b in enumerate(blocks) if b.instructions]
        explicit = [i for i, b in enumerate(blocks) if b.marker_ttl is not None]
        writes = sorted(explicit[-4:])
        lookups = set(explicit)
        if automatic:
            writes = sorted({*explicit[-3:], *message_ends[-1:]})
            lookups |= {*message_ends[-21:], *instruction_ends[-1:]}
        hit = max(
            (i for i in lookups if ends[i] >= self.minimum and self._live(hashes[i], now)),
            default=-1,
        )
        if hit >= 0:
            self._touch(hashes[hit], now)
        read = ends[hit] if hit >= 0 else 0
        self._note_miss(list(zip(ends, hashes, strict=True)), read, now)
        position = read
        for i in writes:
            if i > hit and ends[i] >= self.minimum:
                position = ends[i]
                self._write(hashes[i], now, 1800.0, ready)
        return CacheResult(read, position - read, 0, total - position)

    def _automatic(self, blocks: list[Block], total: int, now: float, ready: float) -> CacheResult:
        """Token-interval breakpoints: earlier OpenAI models and Gemini (best case)."""
        interval = 2048 if self.provider == "openai" and self.model.startswith("gpt-5.5") else 128
        text = "\0".join(b.text for b in blocks)
        lifetime = 1800.0 if self.provider == "openai" else 3600.0
        read = 0
        step = max(1, int(interval * CHARS_PER_TOKEN))
        digest = hashlib.sha256(self.model.encode())
        keys: list[tuple[int, str]] = []
        for index in range(len(text) // step):
            digest.update(text[index * step : (index + 1) * step].encode("utf-8", "surrogatepass"))
            position = (index + 1) * interval
            if self.minimum <= position <= total:
                keys.append((position, digest.hexdigest()))
        for position, key in keys:
            if self._live(key, now):
                read = max(read, position)
        self._note_miss(keys, read, now)
        for _, key in keys:
            self._write(key, now, lifetime, ready)
        return CacheResult(read, 0, 0, total - read)

    def usage(self, result: CacheResult, output_tokens: int) -> dict[str, Any]:
        """The result in the provider's own usage fields."""
        write = result.write_5m + result.write_1h
        if self.provider == "anthropic":
            return {
                "input_tokens": result.uncached,
                "cache_read_input_tokens": result.read,
                "cache_creation_input_tokens": write,
                "cache_creation": {
                    "ephemeral_5m_input_tokens": result.write_5m,
                    "ephemeral_1h_input_tokens": result.write_1h,
                },
                "output_tokens": output_tokens,
            }
        if self.provider == "bedrock":
            return {
                "inputTokens": result.uncached,
                "cacheReadInputTokens": result.read,
                "cacheWriteInputTokens": write,
                "outputTokens": output_tokens,
                "totalTokens": result.total + output_tokens,
            }
        if self.provider == "gemini":
            return {
                "prompt_token_count": result.total,
                "cached_content_token_count": result.read,
                "candidates_token_count": output_tokens,
            }
        return {
            "prompt_tokens": result.total,
            "completion_tokens": output_tokens,
            "prompt_tokens_details": {"cached_tokens": result.read, "cache_write_tokens": write},
        }
