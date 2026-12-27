"""Work out whether a set of recorded requests can use the provider's prompt cache.

Input is what an application sent, in order. The answer has three parts:

1. What broke the shared prefix, found by comparing requests. This needs no rules.
2. What the provider would have cached, from its published rules. SIMULATED.
3. Whether ctxcache's own fix helps. The recorded requests go through the real
   wrapper, the result is priced, and an independent judge checks the content.
"""

from __future__ import annotations

import json
import re
import tempfile
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal

from ctxcache import clock
from ctxcache.cost import (
    compute_call_cost,
    get_model_pricing,
    instructions_after_input,
    load_providers_toml,
)
from ctxcache.cost_split import Part, SeenCall, _resent, split_cost
from ctxcache.fingerprint import fingerprint_content
from ctxcache.fixes import FIXES
from ctxcache.guard import _message_edges, find_history_rewrite
from ctxcache.integrity import RequestContent, check_sequence, read_request, worst
from ctxcache.lab.provider_model import (
    Block,
    CacheResult,
    ProviderCacheModel,
    message_settings,
    render,
    tokens_of,
)
from ctxcache.recorder import RecordedCall
from ctxcache.volatile_text import VOLATILE_PATTERN

_DATE = re.compile(
    r"\b\d{4}-\d{2}-\d{2}(?!\d)|\b\d{1,2} (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)"
)
_NUMBERS = re.compile(r"\d+")

# cause -> (what it means, what to do by hand)
CAUSES: dict[str, tuple[str, str]] = {
    "volatile_in_prefix": (
        "A value that changes on every call sits inside the system prompt",
        "Put that line at the end of each new user message or tool result, and keep it in the history",
    ),
    "system_changed": (
        "The system prompt is different from the last call",
        "Move the part that changes (a name, a setting, retrieved text) into the user message",
    ),
    "tools_reordered": (
        "The same tools were sent in another order",
        "Sort the tool list before sending it",
    ),
    "tool_keys_reordered": (
        "The same tool was written with its JSON keys in another order",
        "Build tool definitions once, or serialise them with sorted keys",
    ),
    "tools_changed": (
        "A tool was added, removed, or edited between calls",
        "Send one fixed tool list for the whole conversation",
    ),
    "history_rewritten": (
        "Messages that were already sent have changed",
        "Append new messages and leave old ones exactly as they were",
    ),
    "settings_changed": (
        "A setting that is part of the prompt changed: thinking, effort, or tool choice",
        "Keep these settings the same for the whole conversation",
    ),
    "no_breakpoints": (
        "Nothing in the request asks this model to cache the shared part",
        "Add a cache marker at the end of the part that stays the same",
    ),
    "marker_misplaced": (
        "The cache marker sits after text that changes, so it never matches",
        "Put a marker at the end of the part that stays the same",
    ),
    "lookback_miss": (
        "One turn added more blocks than a cache marker looks back over",
        "Keep a second marker on the last message of the previous turn",
    ),
    "instructions_not_cached": (
        "This model puts top-level instructions after the input, where they are never cached",
        "Send them as a developer message at the start of input",
    ),
    "write_never_read": (
        "Every call paid to write a cache entry, and no call read one",
        "Remove the marker, or move the part that repeats to the front and mark that",
    ),
    "marker_rejected": (
        "The provider would reject these cache markers",
        "Follow the provider's marker format and limits",
    ),
}
# A system prompt that changes on fewer than this share of calls is noted, not failed.
RARE_CHANGE = 0.25
UNFIXABLE = "ctxcache cannot fix this one for you"


@dataclass
class Finding:
    cause: str
    calls: list[int]  # 1-based positions in the recording
    where: str
    tokens: int  # estimated tokens paid for again on one of these calls
    meaning: str
    advice: str
    before: str | None = None  # prompt text, filled only on request
    after: str | None = None
    minor: bool = False  # costs next to nothing, or little and rarely


@dataclass
class FixTest:
    """What happened when the recorded requests were sent through ctxcache."""

    mode: str
    cost_index: float
    content: str  # an integrity level
    changes: list[str]


@dataclass
class TestedFix:
    """One small change, replayed on the recorded session."""

    cause: str
    change: str  # what to do, and the code for it
    before: float  # input cost, no caching = 100
    after: float
    content: str  # an integrity level, compared with the requests as recorded
    helps: bool = True  # False: it was tried, and this session would not get cheaper


@dataclass
class ModelReport:
    provider: str
    model: str
    calls: int
    verdict: str
    findings: list[Finding] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    minimum_tokens: int | None = None
    prompt_tokens: int = 0
    hits: int = 0
    comparable: int = 0  # calls that had an earlier call to reuse
    cost_index: float | None = None  # input cost, no caching = 100
    parts: list[Part] = field(default_factory=list)  # they add up to cost_index
    fixes: list[TestedFix] = field(default_factory=list)  # applied one after the other
    fix: FixTest | None = None
    rules: str = ""

    @property
    def waste(self) -> float:
        """The part of ``cost_index`` that did not have to be paid."""
        return sum(p.cost for p in self.parts if p.avoidable)

    def to_dict(self) -> dict[str, Any]:
        return {"evidence": "SIMULATED", **asdict(self), "waste": self.waste}


VERDICTS = {
    "working": "CACHE WORKING",
    "broken": "CACHE BROKEN",
    "too_short": "TOO SHORT TO CACHE",
    "not_enough": "NOT ENOUGH CALLS TO JUDGE",
    "expected_miss": "NO HITS, FOR AN EXPECTED REASON",
    "unknown": "UNKNOWN MODEL",
}


def diagnose(calls: Sequence[RecordedCall], show_text: bool = False) -> list[ModelReport]:
    """One report per model. Models never share a cache."""
    groups: dict[tuple[str, str], list[tuple[int, RecordedCall]]] = {}
    for index, call in enumerate(calls, start=1):
        groups.setdefault((call.provider, call.model), []).append((index, call))
    reports = [_report(p, m, group, show_text) for (p, m), group in groups.items()]
    for (provider, _), group in groups.items():
        report = next(r for r in reports if (r.provider, r.model) == (provider, group[0][1].model))
        report.notes += _hints(provider, group, calls)
    return reports


def _hints(
    provider: str, group: list[tuple[int, RecordedCall]], calls: Sequence[RecordedCall]
) -> list[str]:
    """Habits that can cost cache hits, where no document promises how many."""
    hints = []
    # A conversation is known by its first messages. Each step of it holds the ones before.
    parts: dict[str, set[str]] = {}
    keys: dict[str, set[str]] = {}
    efforts: dict[str, set[str]] = {}
    mine = {id(call) for _, call in group}
    for call in calls:
        messages = _raw_messages(call.request)
        if call.provider != provider or len(messages) < 2 and id(call) not in mine:
            continue
        start = json.dumps(messages[:1], sort_keys=True, default=str)
        start = re.sub(r', "(cache_control|prompt_cache_breakpoint)": \{[^{}]*\}', "", start)
        parts.setdefault(start, set()).add(call.model)
        if id(call) in mine and provider == "openai":
            keys.setdefault(start, set()).add(str(call.request.get("prompt_cache_key")))
            effort = call.request.get("reasoning_effort")
            effort = effort or (call.request.get("reasoning") or {}).get("effort")
            efforts.setdefault(start, set()).add(str(effort))
    model = group[0][1].model
    others = {m for models in parts.values() if model in models for m in models} - {model}
    if others:
        hints.append(
            f"The same conversation also runs on {', '.join(sorted(others))}. Models do not share "
            "a cache, so each switch pays for the history again"
        )
    if any(len(k) > 1 for k in keys.values()):
        hints.append(
            "prompt_cache_key changes within a conversation. Calls with different keys may not "
            "reach the same cache, so the real hit rate can be lower than shown here"
        )
    if any(len(e) > 1 for e in efforts.values()):
        hints.append(
            "The reasoning effort changes within a conversation. OpenAI says that this can "
            "rewrite its hidden instructions, and then the cache is lost. Not counted here"
        )
    return hints


@dataclass
class _Seen:
    """A call, taken apart once."""

    number: int
    call: RecordedCall
    content: RequestContent
    raw_tools: list[str]
    messages: list[str]
    blocks: list[Block]


def _raw_tools(request: dict[str, Any]) -> list[str]:
    config = request.get("config") or {}
    tools = request.get("tools") or (request.get("toolConfig") or {}).get("tools")
    tools = tools or (config.get("tools") if isinstance(config, dict) else None) or []
    if len(tools) == 1 and isinstance(tools[0], dict) and "function_declarations" in tools[0]:
        tools = tools[0]["function_declarations"]
    marks = ("cache_control", "cachePoint", "prompt_cache_breakpoint")
    plain = [
        {k: v for k, v in t.items() if k not in marks} if isinstance(t, dict) else t for t in tools
    ]
    return [json.dumps(t, default=str) for t in plain if t]


def _raw_messages(request: dict[str, Any]) -> list[Any]:
    items = request.get("messages") or request.get("input") or request.get("contents") or []
    if isinstance(items, str):
        items = [{"role": "user", "content": items}]
    start = 0
    while start < len(items) and (
        isinstance(items[start], dict) and items[start].get("role") in ("system", "developer")
    ):
        start += 1
    return [
        i if isinstance(i, dict) else {"role": "user", "content": str(i)} for i in items[start:]
    ]


def _take_apart(number: int, call: RecordedCall) -> _Seen:
    messages = _raw_messages(call.request)
    return _Seen(
        number,
        call,
        read_request(call.request),
        _raw_tools(call.request),
        [fingerprint_content(m) for m in messages],
        render(call.provider, call.request, call.model),
    )


def _common(a: str, b: str) -> int:
    size = min(len(a), len(b))
    low, high = 0, size
    while low < high:  # binary search on equal prefixes
        middle = (low + high + 1) // 2
        if a[:middle] == b[:middle]:
            low = middle
        else:
            high = middle - 1
    return low


def _same_agent(a: _Seen, b: _Seen) -> bool:
    """Two calls built from one prompt template, as opposed to two different agents."""
    if a.content.system and a.content.system == b.content.system:
        return True
    names_a, names_b = _tool_names(a), _tool_names(b)
    if (names_a or names_b) and 2 * len(names_a & names_b) < max(len(names_a), len(names_b)):
        return False
    x, y = a.content.system, b.content.system
    if x == y:
        return True
    if not x or not y:
        return False
    longest = max(len(x), len(y))
    head = _common(x, y)
    tail = _common(x[::-1], y[::-1])
    lines = set(x.split("\n")) & set(y.split("\n"))
    return max(head + tail, sum(len(line) for line in lines)) >= longest / 2


def _reference(seen: list[_Seen], current: _Seen) -> _Seen | None:
    """The earlier call whose cache entry this one should be able to use."""
    family = [s for s in seen if _same_agent(s, current)]
    if not family:
        return None

    def shared_turns(s: _Seen) -> int:
        count = 0
        for a, b in zip(s.messages, current.messages, strict=False):
            if a != b:
                break
            count += 1
        return count

    # The same prompt first, then the same conversation, then the most recent call.
    def same_prompt(s: _Seen) -> bool:
        return s.content.system == current.content.system and s.raw_tools == current.raw_tools

    return max(family, key=lambda s: (same_prompt(s), shared_turns(s), s.number))


def _shared_tokens(a: _Seen, b: _Seen) -> int:
    total = 0
    for x, y in zip(a.blocks, b.blocks, strict=False):
        if x.text != y.text:
            return total + int(_common(x.text, y.text) / 3.85)
        total += tokens_of(x.text)
    return total


def _reusable(seen: _Seen) -> int:
    """Tokens before the newest message: what a follow-up call could read."""
    ends = [i for i, b in enumerate(seen.blocks) if b.ends_message]
    stop = ends[-2] + 1 if len(ends) > 1 else sum(1 for b in seen.blocks if b.instructions)
    return sum(tokens_of(b.text) for b in seen.blocks[: max(stop, 0)])


def _changed_line(before: str, after: str) -> tuple[int, str, str]:
    old, new = before.split("\n"), after.split("\n")
    for index, (a, b) in enumerate(zip(old, new, strict=False)):
        if a != b:
            return index + 1, a, b
    index = min(len(old), len(new))
    return index + 1, "".join(old[index : index + 1]), "".join(new[index : index + 1])


def _window(text: str, other: str) -> str:
    """Up to 60 characters around the first difference."""
    start = max(0, _common(text, other) - 24)
    piece = text[start : start + 60]
    return ("…" if start else "") + piece + ("…" if start + 60 < len(text) else "")


def _tool_names(seen: _Seen) -> set[str]:
    return {str(t.get("name")) for t in seen.content.tools}


def _find_break(ref: _Seen, cur: _Seen) -> tuple[str, str, str, str] | None:
    """(cause, where, old text, new text) of the first difference in cache order."""
    if ref.raw_tools != cur.raw_tools:
        old, new = ref.content.tools, cur.content.tools
        plain_old = [json.dumps(t, sort_keys=True, default=str) for t in old]
        plain_new = [json.dumps(t, sort_keys=True, default=str) for t in new]
        spot = next(
            (
                i
                for i, (a, b) in enumerate(zip(ref.raw_tools, cur.raw_tools, strict=False))
                if a != b
            ),
            min(len(ref.raw_tools), len(cur.raw_tools)),
        )
        where = f"tools, from tool {spot + 1}"
        if plain_old == plain_new:
            return "tool_keys_reordered", where, "", ""
        if sorted(plain_old) == sorted(plain_new):
            return "tools_reordered", where, "", ""
        return "tools_changed", where, "", ""
    if ref.content.system != cur.content.system:
        line, a, b = _changed_line(ref.content.system, cur.content.system)
        spot = _common(a, b)
        where = f"system prompt, line {line}, character {spot + 1}"
        volatile = bool(VOLATILE_PATTERN.search(b)) and (
            VOLATILE_PATTERN.sub("", a) == VOLATILE_PATTERN.sub("", b)
        )
        # "Request 41" and "Request 42", or a clock format the pattern does not know.
        volatile = volatile or (
            bool(_DATE.search(b)) and _NUMBERS.sub("", a) == _NUMBERS.sub("", b)
        )
        cause = "volatile_in_prefix" if volatile else "system_changed"
        return cause, where, _window(a, b), _window(b, a)
    rewrite = find_history_rewrite(
        ref.messages,
        cur.messages,
        [_message_edges(m) for m in _raw_messages(ref.call.request)],
        [_message_edges(m) for m in _raw_messages(cur.call.request)],
    )
    if rewrite is not None:
        index = rewrite[0]
        first, second = ref.content.messages, cur.content.messages
        a = first[index].text if index < len(first) else ""
        b = second[index].text if index < len(second) else ""
        return "history_rewritten", f"message {index + 1}", _window(a, b), _window(b, a)
    old_set, new_set = (
        message_settings(s.call.provider, s.call.model, s.call.request) for s in (ref, cur)
    )
    if ref.messages[:1] == cur.messages[:1]:
        names = [k for k in old_set if old_set[k] != new_set[k]]
        if names == ["images"]:
            return "first_image", "messages", "", ""
        if names:
            return "settings_changed", ", ".join(n for n in names if n != "images"), "", ""
    return None


def _shortened(before: _Seen, after: _Seen) -> bool:
    """The history was cut or summarised: fewer messages, and less text."""
    if len(after.messages) >= len(before.messages):
        return False
    return sum(len(b.text) for b in after.blocks) < sum(len(b.text) for b in before.blocks)


def _caches_alone(provider: str, request: dict[str, Any]) -> bool:
    """OpenAI and Gemini cache without being asked, unless the request turns it off."""
    options = request.get("prompt_cache_options") or {}
    return provider in ("openai", "gemini") and options.get("mode") != "explicit"


def _has_markers(request: dict[str, Any]) -> bool:
    text = json.dumps(request, default=str)
    return any(f'"{k}"' in text for k in ("cache_control", "cachePoint", "prompt_cache_breakpoint"))


def _bad_marker(provider: str, model: str, request: dict[str, Any]) -> str | None:
    text = json.dumps(request, default=str)
    if provider == "openai" and '"cache_control"' in text:
        return "cache_control is an Anthropic field. OpenAI models do not read it"
    if provider == "anthropic":
        kinds = set(re.findall(r'"cache_control": \{"type": "([^"]*)"', text))
        if kinds - {"ephemeral"}:
            return 'cache_control type must be "ephemeral"'
        if '"cachePoint"' in text:
            return "cachePoint is a Bedrock Converse block. The Anthropic API rejects it"
    return None


def _cost(provider: str, model: str, results: Sequence[CacheResult]) -> float:
    """Input cost of the session, with no caching = 100."""
    paid = plain = 0.0
    for r in results:
        write = r.write_5m + r.write_1h
        cost = compute_call_cost(
            provider, model, r.read, write, r.uncached, 0, r.write_5m, r.write_1h
        )
        paid += float(cost.actual_cost)
        plain += float(cost.uncached_baseline)
    return 100 * paid / plain if plain else 100.0


def _report(
    provider: str,
    model: str,
    group: list[tuple[int, RecordedCall]],
    show_text: bool,
    try_fixes: bool = True,
) -> ModelReport:
    out = ModelReport(provider, model, len(group), "unknown")
    seen: list[_Seen] = []
    cache: ProviderCacheModel | None = None
    try:
        cache = ProviderCacheModel(provider, model)
        out.minimum_tokens = cache.minimum
        info = load_providers_toml()["providers"][provider]
        out.rules = f"{info.get('source_url', '')} (read {info.get('source_date', 'unknown')})"
    except KeyError:
        out.notes.append(
            f"{model} is not in the price table, so only changes to the prompt were checked. "
            "Whether this model caches at all is unknown"
        )
    if (
        cache is not None
        and provider == "bedrock"
        and not get_model_pricing(provider, model).cache_points
        and '"cachePoint"' in json.dumps([c.request for _, c in group], default=str)
    ):
        out.notes.append(
            f"No source we have read says that {model} accepts cachePoint blocks. "
            "Check one live reply before you rely on the hits shown here"
        )
    found: dict[tuple[str, str], Finding] = {}
    results: list[CacheResult] = []
    priced: list[SeenCall] = []
    places: dict[int, int] = {}  # call number -> position in priced
    expired = short = 0
    lost_history = 0

    def add(cause: str, number: int, where: str, tokens: int, a: str = "", b: str = "") -> None:
        meaning, advice = CAUSES[cause]
        # The same clock differs at another character on each call. That is one problem.
        place = where.partition(", character")[0]
        if cause == "history_rewritten":  # A growing chat breaks one message later each time.
            place = ""
        item = found.setdefault((cause, place), Finding(cause, [], where, tokens, meaning, advice))
        item.calls.append(number)
        item.tokens = max(item.tokens, tokens)
        if show_text and item.before is None and (a or b):
            item.before, item.after = a, b

    everything = [_take_apart(number, call) for number, call in group]
    versions = len({s.content.system for s in everything})
    # Two prompt variants used in turn, or one edit in a long run, cost one miss each.
    few_versions = (versions - 1) / len(everything) < RARE_CHANGE
    rare = 0
    for cur in everything:
        number, call = cur.number, cur.call
        size = sum(tokens_of(b.text) for b in cur.blocks)
        out.prompt_tokens = max(out.prompt_tokens, size)
        problem = _bad_marker(provider, model, call.request)
        result: CacheResult | None = None
        if cache is not None:
            try:
                result = cache.call(call.request, call.at, call.ready)
            except ValueError as error:
                problem = str(error)
        if problem:
            add("marker_rejected", number, problem, size)
        if result is not None:
            results.append(result)
            out.hits += result.read > 0
        ref = _reference(seen, cur)
        broken = _find_break(ref, cur) if ref else None
        missed = cache.missed if cache is not None and result is not None else None
        if cache is not None and result is not None:
            entry = SeenCall(number, cache.blocks, cache.ends, cache.hashes, result, missed,
                             _has_markers(call.request) or _caches_alone(provider, call.request))  # fmt: skip
            if ref is not None and ref.number in places:
                entry.reference = places[ref.number]
                entry.changed = broken[0] if broken else None
                # Two versions used in turn: this one matches the call before last, but the
                # newest messages were sent under the other version.
                latest = next(s for s in reversed(seen) if _same_agent(s, cur))
                other = _find_break(latest, cur) if not broken and latest is not ref else None
                if other and other[0] != "history_rewritten" and latest.number in places:
                    entry.reference, entry.changed = places[latest.number], other[0]
                if entry.changed == "history_rewritten" and _shortened(ref, cur):
                    entry.changed = "compaction"
            elif ref is None and priced:
                # A summary, a title, or a judge: the same conversation under another prompt.
                overlap = [_resent(entry, old, 0) for old in priced]
                best = max(range(len(priced)), key=lambda i: (overlap[i], i))
                if overlap[best] >= cache.minimum:
                    entry.reference, entry.changed = best, "other_prompt"
            places[number] = len(priced)
            priced.append(entry)
        seen.append(cur)
        if ref is None:
            continue
        out.comparable += 1
        reusable = min(_reusable(cur), _reusable(ref)) or _shared_tokens(ref, cur)
        late = str(call.request.get("instructions") or "")
        if cache is not None and instructions_after_input(provider, model):
            if tokens_of(late) >= cache.minimum:
                add("instructions_not_cached", number, "instructions", tokens_of(late))
        shared = _shared_tokens(ref, cur)
        if cache is not None and max(shared, reusable) < cache.minimum:
            short += 1
            continue
        if broken is not None:
            cause, where, a, b = broken
            if cause == "system_changed" and few_versions:
                rare += 1
                continue
            if cause == "first_image":
                continue
            if (
                cause == "tools_changed"
                and ref.messages[:1] != cur.messages[:1]
                and _tool_names(ref) != _tool_names(cur)
            ):
                continue  # A new conversation may start with its own tools.
            if cause == "history_rewritten" and _shortened(ref, cur):
                continue  # Compaction is a choice. The cost split shows what it costs.
            add(cause, number, where, max(0, reusable - shared) or size, a, b)
            continue
        if result is None or problem:
            continue
        if result.read == 0:
            why = missed[1] if missed else ""
            if why == "expired":
                expired += 1
            elif why == "not_ready":
                pass  # Started before the first reply. The cost split shows what it costs.
            elif why == "out_of_reach" and _has_markers(call.request):
                add("lookback_miss", number, "cache settings", shared)
            else:
                cause = "marker_misplaced" if _has_markers(call.request) else "no_breakpoints"
                add(cause, number, "cache settings", shared)
        elif missed and missed[1] == "out_of_reach" and missed[0] - result.read >= 1024:
            add("lookback_miss", number, "cache settings", missed[0] - result.read)
        elif not missed and shared - result.read >= max(1024, cache.minimum if cache else 0):
            lost_history = max(lost_history, shared - result.read)

    written = [r.write_5m + r.write_1h for r in results]
    if len(group) >= 3 and out.comparable == 0 and not out.hits and all(written):
        index = _cost(provider, model, results)
        if index > 102:
            numbers = [n for n, _ in group]
            for n in numbers:
                add("write_never_read", n, "cache settings", max(written))
    if cache is not None and results:
        out.cost_index = _cost(provider, model, results)
        out.parts = split_cost(provider, model, priced)
    # A call can lose the cache for two reasons. The comparison above reports the first one.
    for part in out.parts:
        if part.reason in ("no_breakpoints", "marker_misplaced", "lookback_miss") and (
            part.cost >= 2.0 and not any(cause == part.reason for cause, _ in found)
        ):
            for number in part.calls:
                add(part.reason, number, "cache settings", part.tokens // len(part.calls))
    # A loss that is small and rare, or next to nothing, is shown and does not fail the check.
    # A small one on many calls does fail, because it grows with the session and a test run is
    # often short. Entries that a change left unread are part of what the change costs.
    worth = {p.reason: p.cost for p in out.parts}
    unread = worth.get("unread_writes", 0.0)
    pricing = cache.pricing if cache is not None else None
    # Where writing is free, a miss costs time and no money, so money cannot rank it.
    if (
        out.cost_index
        and out.comparable
        and pricing
        and pricing.write_multiplier >= pricing.read_multiplier
    ):
        for (cause, _), item in found.items():
            if cause not in ("marker_rejected", "write_never_read"):
                share = (worth.get(cause, 0.0) + unread) / out.cost_index
                rare_loss = len(item.calls) <= 0.2 * out.comparable
                item.minor = share < 0.01 or (share < 0.05 and rare_loss)
    out.findings = sorted(found.values(), key=lambda f: (f.minor, -f.tokens * len(f.calls)))
    if lost_history:
        out.notes.append(
            f"About {lost_history:,} more tokens per call could be read from the cache with a "
            "second marker on the newest message"
        )
    if rare:
        out.notes.append(
            f"{versions} versions of the system prompt were used. Each has its own cache entry, "
            f"and the first call of each new one paid full price ({rare} call(s))"
        )
    if expired:
        out.notes.append(f"{expired} call(s) came after the cache entry had expired")
    if not out.findings:
        for s in seen[:1]:
            text = s.content.system
            if VOLATILE_PATTERN.search(text) or _DATE.search(text):
                out.notes.append(
                    "The system prompt holds a date, time, or ID that did not change in this "
                    "run. If it changes in production, each change costs a cache miss"
                )
    if any(not f.minor for f in out.findings):
        out.verdict = "broken"
    elif out.comparable == 0:
        out.verdict = "not_enough"
    elif cache is None:
        out.verdict = "unknown"
    elif out.hits:
        out.verdict = "working"
    elif short:
        out.verdict = "too_short"
    else:
        out.verdict = "expected_miss"
    if cache is not None and out.comparable and try_fixes:
        out.fixes = _small_fixes(out, [c for _, c in group])
    if cache is not None and out.findings and out.cost_index is not None and try_fixes:
        out.fix = _try_fix([c for _, c in group], provider, model, out.cost_index)
    return out


def _small_fixes(report: ModelReport, calls: list[RecordedCall]) -> list[TestedFix]:
    """Fix the most expensive cause, price the session again, and go on with the next."""
    original = [c.request for c in calls]
    current, now = list(calls), report
    kept: list[TestedFix] = []
    tried: set[str] = set()
    while now.cost_index is not None:
        causes = [p.reason for p in now.parts if p.avoidable and p.cost >= 1.0]
        causes += [f.cause for f in now.findings]
        cause = next((c for c in causes if c not in tried and (now.provider, c) in FIXES), None)
        if cause is None:
            break
        tried.add(cause)
        tests: list[tuple[TestedFix, list[RecordedCall], ModelReport]] = []
        for change, text in FIXES[now.provider, cause]:
            if any(text == k.change for k in kept):
                continue
            try:
                changed = change(current)
            except (AttributeError, KeyError, TypeError, IndexError):
                continue  # A request shape this change was not written for.
            numbered = list(enumerate(changed, start=1))
            after = _report(now.provider, now.model, numbered, False, try_fixes=False)
            if after.cost_index is None or any(
                f.cause == "marker_rejected" for f in after.findings
            ):
                continue
            level = worst(check_sequence(original, [c.request for c in changed]))
            if level not in ("unsafe", "unknown"):
                result = TestedFix(cause, text, now.cost_index, after.cost_index, level)
                tests.append((result, changed, after))
        if not tests:
            continue
        best, changed, after = min(tests, key=lambda t: t[0].after)
        best.helps = best.after <= best.before - 0.5
        kept.append(best)
        if best.helps:
            current, now = changed, after
    return kept


class _Capture:
    def __init__(self, provider: str, model: str):
        self.cache = ProviderCacheModel(provider, model)
        self.sent: list[dict[str, Any]] = []
        self.results: list[CacheResult] = []
        self.now = 0.0
        self.ready: float | None = None

    def create(self, **request: Any) -> dict[str, Any]:
        self.sent.append(request)
        self.results.append(self.cache.call(request, self.now, self.ready))
        return {"usage": self.cache.usage(self.results[-1], 1)}


def _try_fix(
    calls: list[RecordedCall], provider: str, model: str, as_sent: float
) -> FixTest | None:
    """Send the recorded requests through ctxcache and keep the mildest mode that helps."""
    from ctxcache.ledger import Ledger
    from ctxcache.trace import TraceRecorder
    from ctxcache.wrapper import WrappedClientProxy

    best: FixTest | None = None
    modes: tuple[Literal["safe", "optimize"], ...] = ("safe", "optimize")
    for mode in modes:
        raw = _Capture(provider, model)
        with tempfile.TemporaryDirectory() as tmp:
            client: Any = WrappedClientProxy(
                raw,
                mode=mode,
                provider=provider,
                ledger=Ledger(Path(tmp) / "ledger.sqlite"),
                recorder=TraceRecorder(Path(tmp)),
            )
            try:
                for call in calls:
                    raw.now, raw.ready = call.at, call.ready
                    with clock.at(call.at):
                        client.create(**{k: v for k, v in call.request.items() if k != "stream"})
            except ValueError:
                return None  # The application's own markers are invalid.
        plain = [{k: v for k, v in c.request.items() if k != "stream"} for c in calls]
        verdicts = check_sequence(plain, raw.sent)
        cost = _cost(provider, model, raw.results)
        kinds = sorted({c.kind for v in verdicts for c in v.changes})
        test = FixTest(mode, cost, worst(verdicts), kinds)
        if cost < min(as_sent, best.cost_index if best else as_sent) - 2:
            best = test
    return best
