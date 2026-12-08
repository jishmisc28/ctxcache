#!/usr/bin/env python3
"""Reproducible one-command live verification of boto3 Bedrock converse_stream
cold cache writes and cache reads (sync and async) through ctxcache.wrap.

Run with any AWS profile that has amazon.nova-pro-v1:0 enabled in us-east-1:
  AWS_PROFILE=your-profile AWS_REGION=us-east-1 uv run --extra dev --with boto3 python scripts/verify_stream_live.py
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any

import boto3

import ctxcache
from ctxcache.cli import cmd_report
from ctxcache.examples import LONG_SYSTEM

MODEL = os.environ.get("CTXCACHE_NOVA_MODEL", "amazon.nova-pro-v1:0")
REGION = os.environ.get("AWS_REGION", "us-east-1")


class BedrockStreamClient:
    """Thin adapter exposing .create(stream=True) over boto3 bedrock-runtime converse_stream."""

    __module__ = "botocore.client"

    def __init__(self, brt: Any, async_mode: bool = False) -> None:
        self._brt = brt
        self.async_mode = async_mode

    def create(self, **kwargs: Any) -> Any:
        kwargs.pop("stream", None)
        model_id = kwargs.pop("model")
        req = {
            "modelId": model_id,
            "system": kwargs["system"],
            "messages": kwargs["messages"],
            "inferenceConfig": kwargs.get("inferenceConfig", {"maxTokens": 16}),
        }
        resp = self._brt.converse_stream(**req)
        req_id = resp.get("ResponseMetadata", {}).get("RequestId", "")
        stream = resp["stream"]

        if self.async_mode:

            async def _agen() -> Any:
                for ev in stream:
                    if "metadata" in ev and "usage" in ev["metadata"]:
                        yield {"usage": dict(ev["metadata"]["usage"]), "_request_id": req_id}
                    else:
                        yield ev

            return _agen()

        def _gen() -> Any:
            for ev in stream:
                if "metadata" in ev and "usage" in ev["metadata"]:
                    yield {"usage": dict(ev["metadata"]["usage"]), "_request_id": req_id}
                else:
                    yield ev

        return _gen()


def _make_system(prefix_tag: str, turn: int) -> list[dict[str, Any]]:
    return [
        {
            "text": f"[UNIQUE-COLD-PREFIX:{prefix_tag}]\n{LONG_SYSTEM}\nCurrent time: 2026-12-08T13:14:0{turn}Z"
        },
        {"cachePoint": {"type": "default"}},
    ]


def main() -> None:
    tag = f"LIVE-{int(time.time())}"
    brt = boto3.client("bedrock-runtime", region_name=REGION)
    tmp = Path(tempfile.mkdtemp(prefix="ctxcache_stream_live_"))
    os.environ["CTXCACHE_HOME"] = str(tmp)
    os.environ["CTXCACHE_TRACE_DIR"] = str(tmp)

    sync_client = ctxcache.wrap(BedrockStreamClient(brt, async_mode=False), mode="optimize")
    sync_out: dict[str, Any] = {}
    for turn in (1, 2):
        it = sync_client.create(
            model=MODEL,
            stream=True,
            session_id="nova-cold-sync",
            system=_make_system(f"SYNC-{tag}", turn),
            messages=[{"role": "user", "content": [{"text": f"Reply OK {turn}."}]}],
            inferenceConfig={"maxTokens": 16},
        )
        u_cap, rid = {}, ""
        for ev in it:
            if isinstance(ev, dict) and "usage" in ev:
                u_cap, rid = ev["usage"], ev.get("_request_id", "")
        sync_out[f"turn_{turn}"] = {"request_id": rid, "usage": u_cap}

    async def _run_async() -> dict[str, Any]:
        ac = ctxcache.wrap(BedrockStreamClient(brt, async_mode=True), mode="optimize")
        out: dict[str, Any] = {}
        for turn in (1, 2):
            ait = ac.create(
                model=MODEL,
                stream=True,
                session_id="nova-cold-async",
                system=_make_system(f"ASYNC-{tag}", turn),
                messages=[{"role": "user", "content": [{"text": f"Reply OK {turn}."}]}],
                inferenceConfig={"maxTokens": 16},
            )
            u_cap, rid = {}, ""
            async for ev in ait:
                if isinstance(ev, dict) and "usage" in ev:
                    u_cap, rid = ev["usage"], ev.get("_request_id", "")
            out[f"turn_{turn}"] = {"request_id": rid, "usage": u_cap}
        return out

    async_out = asyncio.run(_run_async())

    print("=== SYNC RAW ===")
    print(json.dumps(sync_out, indent=2))
    print("=== ASYNC RAW ===")
    print(json.dumps(async_out, indent=2))
    cmd_report(argparse.Namespace(session="nova-cold-sync", ledger=None))
    cmd_report(argparse.Namespace(session="nova-cold-async", ledger=None))

    assert sync_out["turn_1"]["usage"].get("cacheWriteInputTokens", 0) > 0
    assert sync_out["turn_2"]["usage"].get("cacheReadInputTokens", 0) > 0
    assert async_out["turn_1"]["usage"].get("cacheWriteInputTokens", 0) > 0
    assert async_out["turn_2"]["usage"].get("cacheReadInputTokens", 0) > 0


if __name__ == "__main__":
    main()
