"""Find per-call text in a system prompt, and split it from the instructions around it.

A provider prompt cache matches an exact prefix, so one clock in the system
prompt re-bills everything after it. Moving the clock fixes that. Moving an
*instruction* does not: text on the user turn carries less authority than text
in the system prompt. This module therefore moves only short label-and-value
statements ("Current time: ..."), and reports what it refused to move.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_UUID = r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"
_DATETIME = (
    r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:[.,]\d+)?)?(?:\s?(?:Z|UTC|GMT|[+-]\d{2}:?\d{2}))?"
)
_CLOCK = (
    r"\b(?:time|now|clock|timestamp)\b[^\n.]{0,24}?(?:\b|(?<=\dT))\d{1,2}:\d{2}(?::\d{2}(?:[.,]\d+)?)?"
    r"(?:\s?(?:[AP]M|Z|UTC|GMT|[+-]\d{2}:?\d{2}))?\b"
)
_EPOCH = r"\b(?:time|now|timestamp|epoch|ts)\b\s*[:=]\s*\d{10}(?:\d{3})?\b"
_LABELLED_ID = (
    r"\b(?:session|request|trace|run|correlation|conversation)[ _-]?id\b\s*[:=]\s*[\w.:-]+"
)
_COMMIT = r"\b(?:commit|HEAD|sha)\b\s*(?:[:=]\s*)?\b(?=[0-9a-f]*\d)[0-9a-f]{7,40}\b"
_BRANCH = r"\b(?:git |current )branch\s*[:=]\s*[\w./-]+"

VOLATILE_PATTERN = re.compile(
    "|".join(
        f"(?:{p})" for p in (_DATETIME, _UUID, _CLOCK, _EPOCH, _LABELLED_ID, _COMMIT, _BRANCH)
    ),
    re.IGNORECASE,
)

# A sentence holding one of these tells the model what to do. It stays put.
_DIRECTIVE = re.compile(
    r"\b(?:must|never|always|don't|do not|should|shall|cannot|can't|may not|only|refuse|ensure|"
    r"avoid|require[sd]?|if|unless|until|before|after|you are|you're|your)\b",
    re.IGNORECASE,
)
_SENTENCE_BREAK = re.compile(r"(?<=[.!?;])\s+")
_MAX_LABEL_WORDS = 8


@dataclass
class VolatileSplit:
    """Result of separating per-call values from stable system text."""

    stable: str
    moved: list[str] = field(default_factory=list)
    # Count only. The text itself is never recorded (INV-09).
    kept_in_place: int = 0


def is_movable(sentence: str) -> bool:
    """True when a sentence is only a short label around a per-call value."""
    if not VOLATILE_PATTERN.search(sentence):
        return False
    rest = VOLATILE_PATTERN.sub(" ", sentence)
    return not _DIRECTIVE.search(rest) and len(re.findall(r"\w+", rest)) <= _MAX_LABEL_WORDS


def split_volatile(system: str) -> VolatileSplit:
    """Split movable per-call statements out of ``system``.

    Text with nothing to move is returned unchanged, byte for byte.
    """
    if not system or not VOLATILE_PATTERN.search(system):
        return VolatileSplit(stable=system)

    kept_lines: list[str] = []
    moved: list[str] = []
    kept_in_place = 0
    for line in system.split("\n"):
        if not VOLATILE_PATTERN.search(line):
            kept_lines.append(line)
            continue
        stay: list[str] = []
        for sentence in _SENTENCE_BREAK.split(line):
            if is_movable(sentence):
                moved.append(sentence.strip())
            else:
                stay.append(sentence)
                if VOLATILE_PATTERN.search(sentence):
                    kept_in_place += 1
        if stay:
            kept_lines.append(" ".join(stay))
    if not moved:
        return VolatileSplit(stable=system, kept_in_place=kept_in_place)
    return VolatileSplit(
        stable="\n".join(kept_lines).strip(), moved=moved, kept_in_place=kept_in_place
    )
