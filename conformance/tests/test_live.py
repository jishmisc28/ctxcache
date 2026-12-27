"""The live track, against a local stand-in. No test here calls a provider."""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from prompt_cache_conformance import cli, corpus, live
from prompt_cache_conformance.judge.provider_model import ProviderCacheModel

CASES = {c["id"]: c for c in corpus.load()}
SECRET = "sk-secret-value"


class StandIn(BaseHTTPRequestHandler):
    """Anthropic's usage fields, computed by the simulator, unless told to break."""

    never_hit = False
    seen: list[dict[str, Any]] = []
    cache = ProviderCacheModel("anthropic", "claude-sonnet-5-6")

    def do_POST(self) -> None:  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        self.seen.append(body)
        r = type(self).cache.call(body, len(self.seen))
        read = 0 if self.never_hit else r.read
        usage = {"input_tokens": r.uncached, "output_tokens": 3,
                 "cache_read_input_tokens": read,
                 "cache_creation_input_tokens": r.write_5m + r.read - read}  # fmt: skip
        data = json.dumps({"usage": usage}).encode()
        self.send_response(200)
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args: Any) -> None:
        pass


@pytest.fixture
def url(monkeypatch: Any) -> Iterator[str]:
    monkeypatch.setenv("ANTHROPIC_API_KEY", SECRET)
    monkeypatch.setattr(live.time, "sleep", lambda s: None)
    StandIn.seen, StandIn.never_hit = [], False
    StandIn.cache = ProviderCacheModel("anthropic", "claude-sonnet-5-6")
    server = ThreadingHTTPServer(("127.0.0.1", 0), StandIn)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def rows(url: str, limit: str, *ids: str) -> list[dict[str, Any]]:
    return list(live.run([CASES[i] for i in ids], Decimal(limit), url, sleep=lambda s: None))


def test_agreement_and_disagreement_are_both_seen(url: str) -> None:
    calls = [r for r in rows(url, "5", "PCC-001") if r["type"] == "live_call"]
    assert [c["hit"] for c in calls] == [False] + [True] * (len(calls) - 1)
    assert all(c["agrees"] for c in calls)
    StandIn.never_hit = True
    calls = [r for r in rows(url, "5", "PCC-001") if r["type"] == "live_call"]
    assert [c["agrees"] for c in calls] == [True] + [False] * (len(calls) - 1)


def test_the_limit_stops_before_it_is_passed(url: str) -> None:
    out = rows(url, "0.06", "PCC-001", "PCC-001")
    assert out[-1]["type"] == "live_stop"
    assert Decimal(out[-1]["spent_usd"]) <= Decimal("0.06")
    assert rows(url, "0.000001", "PCC-001")[1]["type"] == "live_stop"
    assert sum(r["type"] == "live_call" for r in out) == len(StandIn.seen)


def test_worst_cost_is_never_below_the_real_cost(url: str) -> None:
    for row in rows(url, "50", "PCC-001", "PCC-002"):
        if row["type"] == "live_call":
            case, call = CASES[row["case"]], row["call"] - 1
            worst = live.worst_cost("anthropic", row["model"], case["calls"][call]["request"])
            assert Decimal(row["cost_usd"]) <= worst


def test_receipts_hold_no_key_or_prompt_and_are_labelled_local(url: str, tmp_path: Path) -> None:
    out = tmp_path / "live.jsonl"
    args = ["live", "--case", "PCC-001", "--limit-usd", "5", "--out", str(out), "--base-url", url]
    assert cli.main(args) == 2 and not out.exists(), "without --yes nothing is sent"
    assert StandIn.seen == []
    assert cli.main([*args, "--yes"]) == 0
    text = out.read_text()
    assert SECRET not in text and "Where is order" not in text
    assert '"LIVE"' not in text and '"LOCAL"' in text
    assert cli.main([*args, "--yes"]) == 2, "a receipt file is never overwritten"


def test_runs_do_not_share_a_prefix(url: str) -> None:
    rows(url, "50", "PCC-001", "PCC-001")
    first = {json.dumps(b["system"])[:80] for b in StandIn.seen}
    assert len(first) == 1  # same run and case: one label
    rows(url, "50", "PCC-001")
    assert len({json.dumps(b["system"])[:80] for b in StandIn.seen}) == 2
