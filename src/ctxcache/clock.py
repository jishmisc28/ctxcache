"""Current time, replaceable so a simulation can run hours of gaps instantly."""

from __future__ import annotations

import contextvars
import time
from collections.abc import Iterator
from contextlib import contextmanager

_fixed: contextvars.ContextVar[float | None] = contextvars.ContextVar("ctxcache_now", default=None)


def now() -> float:
    fixed = _fixed.get()
    return time.time() if fixed is None else fixed


@contextmanager
def at(timestamp: float) -> Iterator[None]:
    """Make ``now()`` return ``timestamp`` inside the block."""
    token = _fixed.set(timestamp)
    try:
        yield
    finally:
        _fixed.reset(token)
