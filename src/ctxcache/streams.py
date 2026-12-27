"""Stream wrappers that keep the SDK stream's own interface.

A plain generator would drop ``with ... as stream``, ``stream.close()``, and any
attribute the SDK adds. These wrappers forward all of that and report the call
once: when the stream ends, is closed, fails, or is garbage collected.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any


class _StreamBase:
    def __init__(
        self,
        inner: Any,
        merge_usage: Callable[[dict[str, Any], Any], None],
        on_finish: Callable[[Any, float | None], None],
    ):
        self._inner = inner
        self._merge_usage = merge_usage
        self._on_finish = on_finish
        self._usage: dict[str, Any] = {}
        self._last: Any = None
        self._first_at: float | None = None
        self._finished = False

    def __getattr__(self, name: str) -> Any:
        if name == "_inner":  # Only during a failed construction.
            raise AttributeError(name)
        return getattr(self._inner, name)

    def _see(self, item: Any) -> None:
        if self._first_at is None:
            self._first_at = time.time()
        self._merge_usage(self._usage, item)
        self._last = item

    def _finish(self) -> None:
        if self._finished:
            return
        self._finished = True
        final = type("_StreamResult", (), {"usage": self._usage})() if self._usage else self._last
        self._on_finish(final, self._first_at)

    def __del__(self) -> None:
        # A caller that breaks out of the loop and drops the stream still paid for it.
        if getattr(self, "_finished", True) is False:
            self._finish()


class RecordedStream(_StreamBase):
    """Sync stream."""

    def __iter__(self) -> RecordedStream:
        self._iterator = iter(self._inner)
        return self

    def __next__(self) -> Any:
        if "_iterator" not in self.__dict__:
            self._iterator = iter(self._inner)
        try:
            item = next(self._iterator)
        except BaseException:
            self._finish()
            raise
        self._see(item)
        return item

    def __enter__(self) -> RecordedStream:
        enter = getattr(self._inner, "__enter__", None)
        if callable(enter):
            enter()
        return self

    def __exit__(self, *exc: Any) -> Any:
        try:
            leave = getattr(self._inner, "__exit__", None)
            if callable(leave):
                return leave(*exc)
            self.close()
            return None
        finally:
            self._finish()

    def close(self) -> None:
        try:
            close = getattr(self._inner, "close", None)
            if callable(close):
                close()
        finally:
            self._finish()


class RecordedAsyncStream(_StreamBase):
    """Async stream."""

    def __aiter__(self) -> RecordedAsyncStream:
        self._iterator = self._inner.__aiter__()
        return self

    async def __anext__(self) -> Any:
        if "_iterator" not in self.__dict__:
            self._iterator = self._inner.__aiter__()
        try:
            item = await self._iterator.__anext__()
        except BaseException:
            self._finish()
            raise
        self._see(item)
        return item

    async def __aenter__(self) -> RecordedAsyncStream:
        enter = getattr(self._inner, "__aenter__", None)
        if callable(enter):
            await enter()
        return self

    async def __aexit__(self, *exc: Any) -> Any:
        try:
            leave = getattr(self._inner, "__aexit__", None)
            if callable(leave):
                return await leave(*exc)
            await self.close()
            return None
        finally:
            self._finish()

    async def close(self) -> None:
        try:
            for name in ("close", "aclose"):  # SDK streams, then async generators
                close = getattr(self._inner, name, None)
                if callable(close):
                    result = close()
                    if hasattr(result, "__await__"):
                        await result
                    break
        finally:
            self._finish()

    async def aclose(self) -> None:
        await self.close()
