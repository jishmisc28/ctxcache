"""Decide when a cache marker is worth its write charge.

A cache write costs more than plain input (1.25x or 2x on Anthropic, 1.25x on
GPT-5.6 and later). Marking a prompt that is different next time pays that charge
and gets nothing back. This policy watches what each session does and marks only
text with a fair chance of being read again.
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, field

from ctxcache.volatile_text import VOLATILE_PATTERN

FIVE_MINUTES = 300.0
ONE_HOUR = 3600.0
_MAX_PREFIXES = 256


@dataclass
class MarkingPolicy:
    """Per-session memory of which instruction prefixes came back, and how soon."""

    _last_seen: OrderedDict[str, float] = field(default_factory=OrderedDict)
    _new: int = 0
    _reused: int = 0
    _gap: float | None = None  # smoothed seconds between uses of the same prefix

    def ttl_for(self, prefix: str, system_text: str, now: float) -> str | None:
        """ "5m" or "1h" to mark this prefix, or None to leave it unmarked.

        The first prefix in a session is marked, because most sessions make more
        than one call. After that an unseen prefix is marked only while earlier
        ones have been reused at least as often as new ones appeared.
        """
        last = self._last_seen.get(prefix)
        if last is not None:
            self._reused += 1
            gap = now - last
            self._gap = gap if self._gap is None else 0.5 * gap + 0.5 * self._gap
            worth_it = True
        else:
            worth_it = self._new <= self._reused
            self._new += 1
        self._last_seen[prefix] = now
        self._last_seen.move_to_end(prefix)
        while len(self._last_seen) > _MAX_PREFIXES:
            self._last_seen.popitem(last=False)

        if not worth_it:
            return None
        # A clock probably changes next time. Text that has already come back
        # unchanged is stable, whatever it looks like: "in force since 2026-01-01T00:00Z".
        if last is None and VOLATILE_PATTERN.search(system_text):
            return None
        if self._gap is not None and self._gap > ONE_HOUR:
            return None  # Every entry would expire before it is read.
        if self._gap is not None and self._gap > FIVE_MINUTES:
            return "1h"
        return "5m"
