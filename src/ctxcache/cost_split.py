"""Where the input cost of a session goes, split by cause.

Every token of every request is given exactly one price and one reason, so the parts
always add up to the total. A token is one of these:

- new text, which has to be paid for once;
- text the provider had already been sent. At best it costs the cache price. Whatever
  was paid above that is waste, and it is booked to the cause of the miss;
- the surcharge for writing a cache entry, which is waste when nobody reads the entry.

Costs are on one scale: the whole session without any caching is 100. SIMULATED, from
the provider's published rules and prices.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field

from ctxcache.cost import get_model_pricing, supports_explicit_breakpoints
from ctxcache.lab.provider_model import Block, CacheResult, tokens_of

# reason -> (what it is, can it be avoided)
PARTS: dict[str, tuple[str, bool]] = {
    "new_text": ("Text the model had not seen before", False),
    "cache_reads": ("Text sent again, at the cache price", False),
    "cache_writes": ("Surcharge for writing cache entries that were read later", False),
    "too_short": ("Text sent again, below the size this model can cache", False),
    "unread_writes": ("Surcharge for writing cache entries that nobody read", True),
    "compaction": ("Text sent again after the history was shortened", False),
    "other_prompt": (
        "The conversation was sent again under another system prompt or tool list",
        True,
    ),
    "first_image": ("The first image in a conversation makes Claude cache it again", False),
    "idle_expiry": ("The entry had expired: the session paused for too long", True),
    "parallel_start": ("Calls started side by side, before the first had filled the cache", True),
    "lookback_miss": ("One turn added more blocks than a cache marker looks back over", True),
    "no_breakpoints": ("Nothing asked the provider to cache this text", True),
    "marker_misplaced": ("No cache marker at the end of the text that repeats", True),
    "cache_steps": ("The provider caches in fixed steps, and this was the remainder", False),
}
# Why the simulator says an existing entry was not read -> the reason above.
_MISSED = {
    "expired": "idle_expiry",
    "not_ready": "parallel_start",
    "out_of_reach": "lookback_miss",
}


@dataclass
class Part:
    reason: str
    cost: float  # on the scale where the session without caching is 100
    tokens: int
    calls: list[int] = field(default_factory=list)
    avoidable: bool = False


@dataclass
class SeenCall:
    """One call after the simulator has priced it."""

    number: int
    blocks: list[Block]
    ends: list[int]
    hashes: list[str]
    result: CacheResult
    missed: tuple[int, str] | None
    markers: bool  # the request asks for caching, or needs not to
    # The earlier call this one continues, and what changed since: a cause, or None.
    reference: int | None = None  # index into the list of calls
    changed: str | None = None


def _overlap(a: str, b: str) -> int:
    """Characters that two versions of one text share at the start and at the end."""
    size = min(len(a), len(b))
    head = next((i for i in range(size) if a[i] != b[i]), size)
    tail = next((i for i in range(size - head) if a[-1 - i] != b[-1 - i]), size - head)
    return head + tail


def _resent(call: SeenCall, ref: SeenCall, start: int) -> int:
    """Tokens from block ``start`` on that the reference call had sent as well."""
    old = Counter(b.text for b in ref.blocks[start:])
    total = 0
    for index, block in enumerate(call.blocks[start:], start):
        size = tokens_of(block.text)
        if old[block.text]:
            old[block.text] -= 1
            total += size
        elif index < len(ref.blocks) and block.instructions == ref.blocks[index].instructions:
            # The same text with a small edit was sent before, all but the edit. Two messages
            # that only start or end alike are different ones.
            share = _overlap(ref.blocks[index].text, block.text) / max(1, len(block.text))
            if block.instructions or share >= 0.5:
                total += int(size * share)
    return total


def split_cost(provider: str, model: str, calls: Sequence[SeenCall]) -> list[Part]:
    """The cost of the session in parts, avoidable ones first, each group by size."""
    pricing = get_model_pricing(provider, model)
    read_price = float(pricing.read_multiplier)
    writes = (
        (float(pricing.write_multiplier_1h), "write_1h"),
        (float(pricing.write_multiplier), "write_5m"),
    )
    automatic = provider == "gemini" or (
        provider == "openai" and not supports_explicit_breakpoints(provider, model)
    )
    last_read: dict[str, int] = {}
    for index, call in enumerate(calls):
        for end, key in zip(call.ends, call.hashes, strict=True):
            if end <= call.result.read:
                last_read[key] = index
    parts: dict[str, Part] = {}
    without_caching = 0.0
    seen: set[str] = set()
    late_seen: set[str] = set()  # top-level instructions that sit after the input

    for index, call in enumerate(calls):
        result = call.result
        unit = float(pricing.prices_for(result.total)[0])
        without_caching += unit * result.total

        def book(
            reason: str, tokens: int, price: float,
            unit: float = unit, call: SeenCall = call,
        ) -> None:  # fmt: skip
            if tokens <= 0 or not price:
                return
            avoidable = PARTS[reason][1] if reason in PARTS else True
            part = parts.setdefault(reason, Part(reason, 0.0, 0, [], avoidable))
            part.cost += unit * tokens * price
            part.tokens += tokens
            if part.calls[-1:] != [call.number]:
                part.calls.append(call.number)

        # What each token cost: (first token, last token, price), in prompt order.
        spans: list[tuple[int, int, float]] = []
        position = result.read
        for price, name in writes:
            size = getattr(result, name)
            if size:
                spans.append((position, position + size, price))
                position += size
        if position < result.total:
            spans.append((position, result.total, 1.0))

        # Why each token was paid for again: (up to token, reason).
        repeated = max((e for e, h in zip(call.ends, call.hashes, strict=True) if h in seen),
                       default=0)  # fmt: skip
        repeated = max(repeated, result.read)
        reasons: list[tuple[int, str]] = []
        first_new = sum(1 for e in call.ends if e <= repeated)
        resent = 0
        if call.changed and call.reference is not None:
            resent = _resent(call, calls[call.reference], first_new)
        small = repeated + resent < pricing.min_prefix_tokens
        if small:
            reasons.append((repeated + resent, "too_short"))
        else:
            if call.missed and call.missed[0] <= repeated:
                why = _MISSED[call.missed[1]]
                if why == "lookback_miss" and not call.markers:
                    why = "no_breakpoints"
                reasons.append((call.missed[0], why))
            rest = "marker_misplaced" if call.markers else "no_breakpoints"
            if automatic:
                rest = "cache_steps"
            reasons.append((repeated, rest))
            reasons.append((repeated + resent, call.changed or "new_text"))
        last = call.blocks[-1] if call.blocks else None
        if (
            last
            and last.text.startswith("system:")
            and not (last.instructions or last.ends_message)
        ):
            if last.text in late_seen and tokens_of(last.text) >= pricing.min_prefix_tokens:
                reasons.append((result.total - tokens_of(last.text), "new_text"))
                reasons.append((result.total, "instructions_not_cached"))
            late_seen.add(last.text)
        reasons.append((result.total, "new_text"))

        book("cache_reads", result.read, read_price)
        for start, stop, price in spans:
            at = start
            for upto, reason in reasons:
                size = min(stop, upto) - at
                if size <= 0:
                    continue
                at += size
                if reason == "new_text":
                    book("new_text", size, min(price, 1.0))  # Some models write for free.
                elif reason in ("too_short", "cache_steps"):
                    book(reason, size, min(price, 1.0))
                else:
                    book("cache_reads", size, min(price, read_price))
                    book(reason, size, max(0.0, price - read_price))
                if reason in ("new_text", "too_short", "cache_steps") and price > 1.0:
                    used = _read_later(call, last_read, index, at - size, at)
                    book("cache_writes", used, price - 1.0)
                    book("unread_writes", size - used, price - 1.0)
        seen.update(call.hashes)

    for part in parts.values():
        part.cost = 100 * part.cost / without_caching if without_caching else 0.0
    return sorted(parts.values(), key=lambda p: (not p.avoidable, -p.cost))


def _read_later(
    call: SeenCall, last_read: dict[str, int], index: int, start: int, stop: int
) -> int:
    """Tokens in [start, stop) that a later call read from the cache."""
    reach = max(
        (e for e, h in zip(call.ends, call.hashes, strict=True) if last_read.get(h, -1) > index),
        default=0,
    )
    return max(0, min(stop, reach) - start)
