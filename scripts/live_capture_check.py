#!/usr/bin/env python3
"""B-028 Item 1 & B-029 Item 2: Non-circular live provider capture & streaming check.

For each call shape (non-streaming, streaming sync, streaming async):
  1. Captures the provider's raw usage block directly from Bedrock BEFORE ctxcache touches it.
  2. Lets ctxcache.wrap(..., mode="optimize") record the exact same call.
  3. Compares provider (read, write, uncached, output) vs ctxcache ledger fields.
  4. Prints one line per call with MATCH or DIFF.

Run with:
  AWS_PROFILE=tieot uv run --extra dev --with boto3 python scripts/live_capture_check.py
"""

from __future__ import annotations

import asyncio
import json
import os
import tempfile
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import boto3

import ctxcache
from ctxcache.examples import LONG_SYSTEM
from ctxcache.ledger import Ledger

MODEL = os.environ.get("CTXCACHE_BEDROCK_MODEL", "amazon.nova-pro-v1:0")
REGION = os.environ.get("AWS_REGION", "us-east-1")
FIXTURE_DIR = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "real"


class _BotoConverseAdapter:
    """Thin adapter exposing Bedrock converse & converse_stream while teeing raw provider usage."""

    def __init__(self, runtime: Any, raw_log: list[dict[str, Any]]) -> None:
        self._runtime = runtime
        self._raw_log = raw_log

    def create(self, **kwargs: Any) -> Any:
        stream = bool(kwargs.pop("stream", False))
        kwargs.pop("session_id", None)
        model = kwargs.pop("model")
        body = {k: v for k, v in kwargs.items() if k in ("system", "messages", "inferenceConfig", "toolConfig")}
        if not stream:
            resp = self._runtime.converse(modelId=model, **body)
            raw_u = dict(resp.get("usage") or {})
            self._raw_log.append(raw_u)
            return SimpleNamespace(usage=raw_u)

        resp = self._runtime.converse_stream(modelId=model, **body)
        raw_log = self._raw_log

        def _iter_events():
            captured: dict[str, Any] = {}
            for ev in resp["stream"]:
                if "metadata" in ev and "usage" in ev["metadata"]:
                    captured = dict(ev["metadata"]["usage"])
                    raw_log.append(captured)
                    yield {"usage": captured}
                else:
                    yield ev

        return _iter_events()


class _AsyncBotoConverseAdapter:
    """Async adapter mirroring AsyncAnthropic/async Bedrock streaming."""

    def __init__(self, runtime: Any, raw_log: list[dict[str, Any]]) -> None:
        self._sync = _BotoConverseAdapter(runtime, raw_log)

    async def create(self, **kwargs: Any) -> Any:
        sync_stream = self._sync.create(**kwargs)

        async def _aiter():
            for ev in sync_stream:
                yield ev

        return _aiter()


def _provider_tuple(raw: dict[str, Any]) -> tuple[int, int, int, int]:
    return (
        int(raw.get("cacheReadInputTokens", 0)),
        int(raw.get("cacheWriteInputTokens", 0)),
        int(raw.get("inputTokens", 0)),
        int(raw.get("outputTokens", 0)),
    )


def _check_pair(
    shape: str,
    raw_log: list[dict[str, Any]],
    rows: list[dict[str, Any]],
) -> tuple[bool, list[str]]:
    ok = True
    lines: list[str] = []
    for idx, (raw, row) in enumerate(zip(raw_log, rows, strict=True), start=1):
        pr, pw, pu, po = _provider_tuple(raw)
        cr, cw, cu, co = (
            int(row["read_tokens"]),
            int(row["write_tokens"]),
            int(row["uncached_tokens"]),
            int(row["output_tokens"]),
        )
        status = "MATCH" if (pr, pw, pu, po) == (cr, cw, cu, co) else "DIFF"
        if status != "MATCH":
            ok = False
        lines.append(
            f"{shape} call {idx} | provider(r={pr}, w={pw}, u={pu}, o={po}) | "
            f"ctxcache(r={cr}, w={cw}, u={cu}, o={co}) | {status}"
        )
    return ok, lines


def main() -> None:
    runtime = boto3.client("bedrock-runtime", region_name=REGION)
    tmp_home = Path(tempfile.mkdtemp(prefix="ctxcache_live_"))
    os.environ["CTXCACHE_HOME"] = str(tmp_home)
    os.environ["CTXCACHE_TRACE_DIR"] = str(tmp_home)

    all_ok = True
    all_raw: list[dict[str, Any]] = []
    all_rows: list[dict[str, Any]] = []
    captured_fixtures: dict[str, Any] = {}

    def _call_kwargs(turn: int, stream: bool, sid: str) -> dict[str, Any]:
        return {
            "model": MODEL,
            "session_id": sid,
            "stream": stream,
            "system": [
                {"text": f"{LONG_SYSTEM}\nCurrent time: 2026-12-08T00:15:0{turn}Z"},
                {"cachePoint": {"type": "default"}},
            ],
            "messages": [{"role": "user", "content": [{"text": f"Reply OK {turn}."}]}],
            "inferenceConfig": {"maxTokens": 8},
        }

    # 1. Non-streaming (2 calls -> turn 2 reads cache)
    raw_ns: list[dict[str, Any]] = []
    w_ns = ctxcache.wrap(_BotoConverseAdapter(runtime, raw_ns), mode="optimize")
    for t in (1, 2):
        w_ns.create(**_call_kwargs(t, False, "live-ns"))
    rows_ns = Ledger().list_calls("live-ns")
    ok, lines = _check_pair("bedrock-nova-nonstreaming", raw_ns, rows_ns)
    all_ok &= ok
    for ln in lines:
        print(ln)
    all_raw.extend(raw_ns)
    all_rows.extend(rows_ns)
    captured_fixtures["bedrock-nova-converse-live.json"] = {
        "source": "live",
        "model": MODEL,
        "region": REGION,
        "turn_1_write": raw_ns[0],
        "turn_2_read": raw_ns[1],
    }

    # 2. Streaming sync (2 calls -> turn 2 reads cache)
    raw_ss: list[dict[str, Any]] = []
    w_ss = ctxcache.wrap(_BotoConverseAdapter(runtime, raw_ss), mode="optimize")
    for t in (3, 4):
        list(w_ss.create(**_call_kwargs(t, True, "live-stream-sync")))
    rows_ss = Ledger().list_calls("live-stream-sync")
    ok, lines = _check_pair("bedrock-nova-streaming-sync", raw_ss, rows_ss)
    all_ok &= ok
    for ln in lines:
        print(ln)
    all_raw.extend(raw_ss)
    all_rows.extend(rows_ss)
    captured_fixtures["bedrock-nova-streaming-sync-live.json"] = {
        "source": "live",
        "model": MODEL,
        "region": REGION,
        "turn_1_write": raw_ss[0],
        "turn_2_read": raw_ss[1],
    }

    # 3. Streaming async (2 calls -> turn 2 reads cache)
    raw_sa: list[dict[str, Any]] = []
    w_sa = ctxcache.wrap(_AsyncBotoConverseAdapter(runtime, raw_sa), mode="optimize")

    async def _run_async_pair() -> None:
        for t in (5, 6):
            st = await w_sa.create(**_call_kwargs(t, True, "live-stream-async"))
            async for _ in st:
                pass

    asyncio.run(_run_async_pair())
    rows_sa = Ledger().list_calls("live-stream-async")
    ok, lines = _check_pair("bedrock-nova-streaming-async", raw_sa, rows_sa)
    all_ok &= ok
    for ln in lines:
        print(ln)
    all_raw.extend(raw_sa)
    all_rows.extend(rows_sa)
    captured_fixtures["bedrock-nova-streaming-async-live.json"] = {
        "source": "live",
        "model": MODEL,
        "region": REGION,
        "turn_1_write": raw_sa[0],
        "turn_2_read": raw_sa[1],
    }

    # Save live fixtures unedited
    FIXTURE_DIR.mkdir(parents=True, exist_ok=True)
    for fname, payload in captured_fixtures.items():
        (FIXTURE_DIR / fname).write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    # Independent cost check against raw provider usage (Nova Pro: $0.80 in/write, $0.20 read, $3.20 out per 1M)
    indep = sum(
        (
            Decimal(u.get("inputTokens", 0)) * Decimal("0.80")
            + Decimal(u.get("cacheWriteInputTokens", 0)) * Decimal("0.80")
            + Decimal(u.get("cacheReadInputTokens", 0)) * Decimal("0.20")
            + Decimal(u.get("outputTokens", 0)) * Decimal("3.20")
        )
        / Decimal("1000000")
        for u in all_raw
    )
    ledger_total = sum(Decimal(r["cost_usd"]) for r in all_rows)
    print(
        f"LIVE BILL CHECK ({len(all_raw)} calls): independent_raw={indep:.8f} USD | "
        f"ctxcache_ledger={ledger_total:.8f} USD | diff={abs(indep - ledger_total):.8f}"
    )

    if not all_ok:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
