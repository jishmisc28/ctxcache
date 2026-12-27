"""pcc live: send cases to the real provider, to test this suite's own yardstick.

The other tracks price requests from published rules. This one asks whether the rules
predict what a provider does: for each call, did a read happen when the simulator said so?

It spends money, so it needs --limit-usd and --yes. Before each call it reserves the most
the call could cost, and stops when the limit could be passed. A receipt has token counts,
never prompt text or keys. Live receipts are kept in their own file and are never mixed
with simulated ones.
"""

from __future__ import annotations

import copy
import json
import os
import time
import urllib.error
import urllib.request
import uuid
from collections.abc import Callable, Iterator
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from prompt_cache_conformance.judge.cost import compute_call_cost, get_model_pricing
from prompt_cache_conformance.judge.provider_model import ProviderCacheModel

MAX_OUTPUT = 16
LONGEST_CASE_S = 90  # cases that wait for an entry to expire are left out
ENDPOINTS = {
    "anthropic": ("https://api.anthropic.com", "/v1/messages", "ANTHROPIC_API_KEY"),
    "openai": ("https://api.openai.com", "/v1/chat/completions", "OPENAI_API_KEY"),
}


def eligible(case: dict[str, Any]) -> str | None:
    """Why a case cannot run live, or None."""
    if case["provider"] not in ENDPOINTS:
        return "no live transport for this provider"
    if case["calls"][-1]["at"] - case["calls"][0]["at"] > LONGEST_CASE_S:
        return "waits longer than the live track allows"
    if case["provider"] == "openai" and any("input" in c["request"] for c in case["calls"]):
        return "Responses requests are not sent"
    for call in case["calls"]:
        try:
            get_model_pricing(case["provider"], call["request"]["model"])
        except KeyError:
            return "no price for this model, so spending cannot be limited"
    return None


def salted(request: dict[str, Any], salt: str) -> dict[str, Any]:
    """The same request with a run label up front, so no earlier run or case warmed it."""
    out = copy.deepcopy(request)
    for tool in out.get("tools") or []:
        place = tool.get("function", tool)
        if "description" in place:
            place["description"] = f"[{salt}] {place['description']}"
    holder = out if out.get("system") else out["messages"][0]
    key = "system" if holder is out else "content"
    if isinstance(holder[key], str):
        holder[key] = f"[{salt}]\n{holder[key]}"
    else:
        first = next(b for b in holder[key] if "text" in b)
        first["text"] = f"[{salt}]\n{first['text']}"
    return out


def usage_of(provider: str, usage: dict[str, Any]) -> dict[str, int]:
    if provider == "anthropic":
        read = usage.get("cache_read_input_tokens") or 0
        write = usage.get("cache_creation_input_tokens") or 0
        hour = (usage.get("cache_creation") or {}).get("ephemeral_1h_input_tokens") or 0
        return {"read": read, "write": write, "write_1h": hour,
                "uncached": usage["input_tokens"], "output": usage["output_tokens"]}  # fmt: skip
    details = usage.get("prompt_tokens_details") or {}
    read, write = details.get("cached_tokens") or 0, details.get("cache_write_tokens") or 0
    return {"read": read, "write": write, "write_1h": 0,
            "uncached": usage["prompt_tokens"] - read - write,
            "output": usage["completion_tokens"]}  # fmt: skip


def _cost(provider: str, model: str, u: dict[str, int]) -> Decimal:
    five = u["write"] - u["write_1h"]
    return compute_call_cost(
        provider, model, u["read"], u["write"], u["uncached"], u["output"], five, u["write_1h"]
    ).actual_cost


def worst_cost(provider: str, model: str, request: dict[str, Any]) -> Decimal:
    """One token per two characters, all written at the highest rate. Real text is nearer four."""
    size = len(json.dumps(request)) // 2
    usage = {"read": 0, "write": size, "write_1h": size, "uncached": 0, "output": 4 * MAX_OUTPUT}
    return max(_cost(provider, model, usage), _cost(provider, model, {**usage, "write_1h": 0}))


def post(provider: str, request: dict[str, Any], base_url: str | None) -> dict[str, Any]:
    base, path, env = ENDPOINTS[provider]
    key = os.environ[env]
    headers = {"content-type": "application/json"}
    if provider == "anthropic":
        headers |= {"x-api-key": key, "anthropic-version": "2023-06-01"}
    else:
        headers["authorization"] = f"Bearer {key}"
    call = urllib.request.Request(
        (base_url or base) + path, json.dumps(request).encode(), headers, method="POST"
    )
    with urllib.request.urlopen(call, timeout=120) as reply:
        answer: dict[str, Any] = json.load(reply)
    return answer


def run(
    cases: list[dict[str, Any]],
    limit_usd: Decimal,
    base_url: str | None = None,
    sleep: Callable[[float], None] | None = None,
) -> Iterator[dict[str, Any]]:
    """One receipt per call. Stops, and says so, before the limit could be passed."""
    spent = Decimal(0)
    run_id = uuid.uuid4().hex[:12]
    # A stand-in must never produce a receipt that reads as a provider's answer.
    evidence = "LIVE" if base_url is None else "LOCAL"
    yield {"type": "live_run", "run": run_id, "evidence": evidence, "limit_usd": str(limit_usd),
           "started": datetime.now(timezone.utc).isoformat(timespec="seconds")}  # fmt: skip
    for case in cases:
        why = eligible(case)
        if why:
            yield {"type": "live_skip", "case": case["id"], "why": why}
            continue
        provider = case["provider"]
        caches: dict[str, ProviderCacheModel] = {}
        began = time.monotonic()
        for number, call in enumerate(case["calls"], start=1):
            request = salted(call["request"], f"run {run_id} {case['id']}")
            limit = "max_completion_tokens" if provider == "openai" else "max_tokens"
            request.pop("max_tokens", None)
            request[limit] = MAX_OUTPUT
            model = request["model"]
            worst = worst_cost(provider, model, request)
            if spent + worst > limit_usd:
                yield {"type": "live_stop", "spent_usd": str(spent), "why": "spending limit"}
                return
            (sleep or time.sleep)(max(0.0, call["at"] - case["calls"][0]["at"] - (time.monotonic() - began)))
            row: dict[str, Any] = {"type": "live_call", "run": run_id, "evidence": evidence,
                                   "case": case["id"], "call": number, "model": model}  # fmt: skip
            cache = caches.setdefault(model, ProviderCacheModel(provider, model))
            try:
                row["predicted_hit"] = cache.call(request, call["at"]).read > 0
            except ValueError:
                row["predicted_hit"] = None  # the rules say the provider refuses this request
            try:
                usage = usage_of(provider, post(provider, request, base_url)["usage"])
            except urllib.error.HTTPError as error:
                row |= {"status": error.code, "agrees": row["predicted_hit"] is None}
                yield row
                if error.code in (401, 403, 429) or error.code >= 500:
                    yield {
                        "type": "live_stop",
                        "spent_usd": str(spent),
                        "why": f"HTTP {error.code}",
                    }
                    return
                continue
            except (OSError, KeyError, ValueError) as error:
                spent += worst  # the call may have been billed
                yield row | {"status": type(error).__name__, "agrees": None, "cost_usd": str(worst)}
                continue
            cost = _cost(provider, model, usage)
            spent += cost
            row |= {"status": 200, "usage": usage, "hit": usage["read"] > 0, "cost_usd": str(cost)}
            yield row | {"agrees": row["hit"] == row["predicted_hit"]}
    yield {"type": "live_end", "spent_usd": str(spent)}
