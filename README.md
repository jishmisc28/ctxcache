# CtxCache

[![CI](https://github.com/jishmisc28/ctxcache/actions/workflows/ci.yml/badge.svg)](https://github.com/jishmisc28/ctxcache/actions)
[![PyPI version](https://img.shields.io/pypi/v/ctxcache.svg)](https://pypi.org/project/ctxcache/)
[![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)

A changing timestamp in a system prompt breaks prefix caching; moving it to the user turn cut a Claude Haiku 5.5 run from $0.00124700 to $0.00035128 (with Claude Code cache_control already set, isolating the relocation; receipt: bench/live/2026-12-01-claude-models.json).

```bash
pip install ctxcache && ctxcache doctor .
```

```python
client = ctxcache.wrap(client, mode="observe")
```

It leaves outbound bytes unchanged and records cache read, write, uncached token counts and break causes to `~/.ctxcache/ledger.sqlite`.

CtxCache only wraps in-process Python SDK clients and does not proxy external HTTP traffic or cut cost on static prompts.

## Wrap your client

```python
import ctxcache
from anthropic import Anthropic

client = ctxcache.wrap(Anthropic(), mode="optimize")  # modes: "observe", "safe" (default), "optimize"
response = client.messages.create(
    model="claude-sonnet-4-5",
    max_tokens=1024,
    system="You are a precise assistant.\nCurrent time: 2026-12-01T12:00:00Z",
    messages=[{"role": "user", "content": "Analyze system logs."}],
)
```

* **`observe`:** Byte-identical passthrough; records cache read/write/uncached tokens and break causes to `~/.ctxcache/ledger.sqlite` (token counts only, never prompt text).
* **`safe` (default):** Never changes message text. Restores first-seen tool order, attaches one Anthropic `cache_control` marker on the system block, and sets OpenAI `prompt_cache_key` when `session_id` is passed.
* **`optimize`:** Everything in `safe`, plus relocates volatile lines (timestamps, UUIDs) out of the system prompt onto the user turn.

## Live results (CtxCache `optimize` clock move)

With Claude Code prompt caching active, moving a changing timestamp out of the system prompt onto the user turn via `optimize` reduced billed call cost on all four tested Claude models (one pair per model; share of call = difference / clock-in-system cost):

| Model | Clock in system prompt | Clock moved (`optimize`) | Less | Share of call |
|---|---:|---:|---:|---:|
| Claude Haiku 5.5 | $0.00124700 | $0.00035128 | $0.00089572 | 71.8% |
| Claude Sonnet 5.5 | $0.0152880 | $0.0062605 | $0.0090275 | 59.1% |
| Claude Opus 5.5 | $0.0305200 | $0.0124810 | $0.0180390 | 59.1% |
| Claude Fable 5.2 | $0.0609920 | $0.0244330 | $0.0365590 | 60.0% |

Receipts: [`bench/live/2026-11-30-haiku-claude-code.json`](bench/live/2026-11-30-haiku-claude-code.json), [`bench/live/2026-12-01-claude-models.json`](bench/live/2026-12-01-claude-models.json) (twelve Sonnet, Opus, and Fable calls totaled $0.2850687).

* **Simulation study:** Replaying a 20-task suite through four framework adapters and two price lists (`Gemini 2.5 Flash`, `gpt-4o`) yields a **42.0%** input-cost reduction (`docs/REPORT.md`).
* **Unwrapped provider probes:** Bedrock Nova/Kimi K3 cache-read verification and Codex user-turn clock checks are archived in `bench/live/`.

## Framework integrations & CI

* **OpenAI Agents SDK:** `ctxcache.integrations.openai_agents.set_default_openai_client(OpenAI())` wraps and registers the client via `agents.set_default_openai_client(...)`.
* **LangGraph / LangChain:** `CtxCacheMiddleware(mode="optimize")` stabilizes state tool ordering and relocates volatile system lines (wrap the underlying SDK client with `ctxcache.wrap` for wire-level markers).
* **CI gate:** Run `ctxcache doctor .` or `ctxcache check --run "..."` in CI with zero API keys ([`examples/github-action/workflow.yml`](examples/github-action/workflow.yml)).

## Honesty & documentation

* **What is proven vs. not yet proven:** [`docs/CLAIMS.md`](docs/CLAIMS.md) · [`docs/LIMITS.md`](docs/LIMITS.md) · [`docs/REPORT.md`](docs/REPORT.md)
* **Not yet measured live:** Direct-SDK `safe`-mode `cache_control` billing on Anthropic with a fresh prefix nonce (requires direct API credentials; tracked in [`docs/LIMITS.md`](docs/LIMITS.md)).
* **Tests:** `pip install -e ".[dev]" && pytest -q -m "not contract"` (`p50 <= 2 ms`, `p99 <= 5 ms` at ~50k tokens, fail-open after provider response).
