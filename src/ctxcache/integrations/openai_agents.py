"""OpenAI Agents SDK integration adapter for CtxCache prompt caching."""

from __future__ import annotations

import warnings
from typing import Any

import ctxcache
from ctxcache.wrapper import WrappedClientProxy

_DEFAULT_AGENTS_CLIENT: Any = None


def set_default_openai_client(
    client: Any,
    *,
    mode: ctxcache.Mode = "safe",
    use_for_tracing: bool = False,
) -> Any:
    """Wrap and register the default client with the OpenAI Agents SDK.

    Calls ``agents.set_default_openai_client(wrapped)`` when ``openai-agents``
    is installed so that Agent runs actually dispatch through the wrapped client.
    """
    global _DEFAULT_AGENTS_CLIENT
    wrapped = client if isinstance(client, WrappedClientProxy) else ctxcache.wrap(client, mode=mode)
    _DEFAULT_AGENTS_CLIENT = wrapped

    try:
        import agents  # type: ignore[import-not-found]
    except ImportError:
        warnings.warn(
            "openai-agents is not installed; wrapped client stored locally in ctxcache "
            "but could not be registered with agents.set_default_openai_client().",
            UserWarning,
            stacklevel=2,
        )
        return wrapped

    sdk_setter = getattr(agents, "set_default_openai_client", None)
    if callable(sdk_setter):
        try:
            sdk_setter(wrapped, use_for_tracing=use_for_tracing)
        except TypeError:
            sdk_setter(wrapped)
    return wrapped


def get_default_openai_client() -> Any:
    """Retrieve the configured default client for OpenAI Agents SDK."""
    return _DEFAULT_AGENTS_CLIENT


def wrap_agents_client(
    client: Any,
    mode: ctxcache.Mode = "safe",
    record: bool = False,
    strict: bool = False,
    recorder: ctxcache.TraceRecorder | None = None,
) -> Any:
    """Wrap an OpenAI or AsyncOpenAI client for the Agents SDK.

    Usage:
        from openai import OpenAI
        from ctxcache.integrations.openai_agents import set_default_openai_client

        set_default_openai_client(OpenAI(), mode="safe")
    """
    return ctxcache.wrap(client, mode=mode, record=record, strict=strict, recorder=recorder)
