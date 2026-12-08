#!/usr/bin/env python3
"""B-030: Live AnthropicBedrock & AsyncAnthropicBedrock streaming + cache-write verification.

Wraps real `AnthropicBedrock` and `AsyncAnthropicBedrock` clients via `ctxcache.wrap(..., mode="optimize")`.
Each shape uses a UNIQUE system prefix so Call 1 writes cache and Call 2 reads cache.
Captures raw provider usage BEFORE ctxcache records it, then compares field-by-field.

Run with one command once Anthropic use-case access is approved on AWS profile `tieot`:
  AWS_PROFILE=tieot uv run --extra dev --with "anthropic[bedrock]" python scripts/live_capture_anthropic_bedrock.py
"""

from __future__ import annotations

import asyncio
import os
import tempfile
from pathlib import Path
from typing import Any

from anthropic import AnthropicBedrock, AsyncAnthropicBedrock

import ctxcache
from ctxcache.examples import LONG_SYSTEM
from ctxcache.ledger import Ledger

MODEL = os.environ.get("CTXCACHE_CLAUDE_BEDROCK_MODEL", "us.anthropic.claude-haiku-4-5-20251001-v1:0")
REGION = os.environ.get("AWS_REGION", "us-east-1")


def _sys(shape_tag: str, turn: int, ttl: str) -> list[dict[str, Any]]:
    cc: dict[str, Any] = {"type": "ephemeral"}
    if ttl == "1h":
        cc["ttl"] = "1h"
    return [
        {
            "type": "text",
            "text": f"[SHAPE:{shape_tag}|TTL:{ttl}]\n{LONG_SYSTEM}\nCurrent time: 2026-12-08T00:35:0{turn}Z",
            "cache_control": cc,
        }
    ]


def _print_line(shape: str, call_n: int, raw: dict[str, Any], row: dict[str, Any]) -> bool:
    pr = int(raw.get("cache_read_input_tokens", 0) or 0)
    pw = int(raw.get("cache_creation_input_tokens", 0) or 0)
    pu = int(raw.get("input_tokens", 0) or 0)
    po = int(raw.get("output_tokens", 0) or 0)
    cr = int(row["read_tokens"])
    cw = int(row["write_tokens"])
    cu = int(row["uncached_tokens"])
    co = int(row["output_tokens"])
    status = "MATCH" if (pr, pw, pu, po) == (cr, cw, cu, co) else "DIFF"
    print(
        f"{shape} call {call_n} | provider(r={pr}, w={pw}, u={pu}, o={po}) | "
        f"ctxcache(r={cr}, w={cw}, u={cu}, o={co}) | {status}"
    )
    return status == "MATCH"


def main() -> None:
    tmp_home = Path(tempfile.mkdtemp(prefix="ctxcache_anthropic_live_"))
    os.environ["CTXCACHE_HOME"] = str(tmp_home)
    os.environ["CTXCACHE_TRACE_DIR"] = str(tmp_home)

    all_ok = True
    sync_client = ctxcache.wrap(AnthropicBedrock(aws_region=REGION), mode="optimize")

    for ttl in ("5m", "1h"):
        # 1. Non-streaming (unique prefix per TTL)
        sid_ns = f"claude-ns-{ttl}"
        for turn in (1, 2):
            resp = sync_client.messages.create(
                model=MODEL,
                max_tokens=16,
                session_id=sid_ns,
                system=_sys("nonstreaming", turn, ttl),
                messages=[{"role": "user", "content": f"Reply OK {turn}."}],
            )
            raw = resp.usage.model_dump()
            row = Ledger().list_calls(sid_ns)[-1]
            all_ok &= _print_line(f"claude-bedrock-nonstreaming-{ttl}", turn, raw, row)

        # 2. Streaming sync (unique prefix per TTL)
        sid_ss = f"claude-stream-sync-{ttl}"
        for turn in (1, 2):
            stream = sync_client.messages.create(
                model=MODEL,
                max_tokens=16,
                stream=True,
                session_id=sid_ss,
                system=_sys("streaming-sync", turn, ttl),
                messages=[{"role": "user", "content": f"Reply OK {turn}."}],
            )
            raw_acc: dict[str, Any] = {}
            for ev in stream:
                if hasattr(ev, "message") and getattr(ev.message, "usage", None):
                    raw_acc.update({k: v for k, v in ev.message.usage.model_dump().items() if v is not None})
                if hasattr(ev, "usage") and getattr(ev, "usage", None):
                    raw_acc.update({k: v for k, v in ev.usage.model_dump().items() if v is not None})
            row = Ledger().list_calls(sid_ss)[-1]
            all_ok &= _print_line(f"claude-bedrock-streaming-sync-{ttl}", turn, raw_acc, row)

        # 3. Streaming async (real AsyncAnthropicBedrock, unique prefix per TTL)
        async def _run_async(t: str) -> bool:
            ok = True
            ac = ctxcache.wrap(AsyncAnthropicBedrock(aws_region=REGION), mode="optimize")
            sid_sa = f"claude-stream-async-{t}"
            for turn in (1, 2):
                stream = await ac.messages.create(
                    model=MODEL,
                    max_tokens=16,
                    stream=True,
                    session_id=sid_sa,
                    system=_sys("streaming-async", turn, t),
                    messages=[{"role": "user", "content": f"Reply OK {turn}."}],
                )
                raw_acc: dict[str, Any] = {}
                async for ev in stream:
                    if hasattr(ev, "message") and getattr(ev.message, "usage", None):
                        raw_acc.update({k: v for k, v in ev.message.usage.model_dump().items() if v is not None})
                    if hasattr(ev, "usage") and getattr(ev, "usage", None):
                        raw_acc.update({k: v for k, v in ev.usage.model_dump().items() if v is not None})
                row = Ledger().list_calls(sid_sa)[-1]
                ok &= _print_line(f"claude-bedrock-streaming-async-{t}", turn, raw_acc, row)
            return ok

        all_ok &= asyncio.run(_run_async(ttl))

    if not all_ok:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
