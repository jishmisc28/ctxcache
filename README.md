# ctxcache

[![CI](https://github.com/jishmisc28/ctxcache/actions/workflows/ci.yml/badge.svg)](https://github.com/jishmisc28/ctxcache/actions)
[![PyPI version](https://img.shields.io/pypi/v/ctxcache.svg)](https://pypi.org/project/ctxcache/)
[![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)

One changing timestamp in your system prompt makes every call miss the provider's prompt cache. ctxcache fixes that inside your Python process with one line, no proxy. ctxcache is an in-process Python library for teams running LLM agents who want provider prompt caching to actually hit, without deploying a proxy or gateway.

![ctxcache 10-turn live Bedrock Nova Pro demo: cache misses turned into 3,738-token cache hits](https://raw.githubusercontent.com/jishmisc28/ctxcache/main/docs/media/ctxcache-demo.gif)

## Measured savings (live receipts)

Every number below is generated from tracked JSON receipts by `scripts/build_savings_table.py`:

| Model | Turns | Setup | Cost before | Cost after | Cost / 1,000 calls | Saved % | Receipt |
|---|---|---|---:|---:|---:|---:|---|
| Claude Haiku 5.5 | 1 pair | Clock moved out of system prompt (`optimize`) | $0.00124700 | $0.00035128 | $1.25 -> $0.35 | 71.8% | [2026-11-30-haiku-claude-code.json](https://github.com/jishmisc28/ctxcache/blob/main/bench/live/2026-11-30-haiku-claude-code.json) |
| Claude Sonnet 5.5 | 1 pair | Clock moved out of system prompt (`optimize`) | $0.0152880 | $0.0062605 | $15.29 -> $6.26 | 59.0% | [2026-12-01-claude-models.json](https://github.com/jishmisc28/ctxcache/blob/main/bench/live/2026-12-01-claude-models.json) |
| Claude Opus 5.5 | 1 pair | Clock moved out of system prompt (`optimize`) | $0.0305200 | $0.0124810 | $30.52 -> $12.48 | 59.1% | [2026-12-01-claude-models.json](https://github.com/jishmisc28/ctxcache/blob/main/bench/live/2026-12-01-claude-models.json) |
| Claude Fable 5.2 | 1 pair | Clock moved out of system prompt (`optimize`) | $0.0609920 | $0.0244330 | $60.99 -> $24.43 | 59.9% | [2026-12-01-claude-models.json](https://github.com/jishmisc28/ctxcache/blob/main/bench/live/2026-12-01-claude-models.json) |
| Amazon Nova Pro (Bedrock) | 10 turns | Same clock-in-system session: no wrap vs `ctxcache.wrap(..., mode="optimize")` | $0.03058480 | $0.01044700 | $3.06 -> $1.04 | 65.8% | [2026-12-05-nova-pro-10turn.json](https://github.com/jishmisc28/ctxcache/blob/main/bench/live/2026-12-05-nova-pro-10turn.json) |

*Haiku 5.5 dollars were computed by hand from Anthropic's price page. ctxcache 0.4.6 does not price this model yet.*

*Every number is computed directly from tracked JSON receipts in `bench/live/`. Claude rows are single-pair calls with Claude Code `cache_control` already active (isolating timestamp relocation); Amazon Nova Pro is a 10-turn live Bedrock Converse session comparing identical calls without `ctxcache.wrap` vs with `ctxcache.wrap(..., mode="optimize")`. These numbers do not cover static prompts that already hit cache or models without prompt caching.*



## Quickstart (see a miss turn into a cache hit)

Install ctxcache:

```bash
pip install ctxcache
```

Each example uses `ctxcache.examples.LONG_SYSTEM` (~2,400 tokens, above provider cache minimums) with a changing timestamp in the system prompt across two calls. Run once without `ctxcache.wrap` to see `cache_read = 0`, then wrap your client to see call 2 hit the cache.

### AWS Bedrock (Converse API)

```bash
export AWS_BEARER_TOKEN_BEDROCK="..."
```

```python
import os
import ctxcache
from ctxcache.bedrock_converse import BedrockConverse
from ctxcache.examples import LONG_SYSTEM

raw = BedrockConverse(
    endpoint="https://bedrock-runtime.us-east-1.amazonaws.com",
    api_key=os.environ["AWS_BEARER_TOKEN_BEDROCK"],
)

# Before: without ctxcache.wrap (every call misses cache)
for i in range(1, 3):
    r = raw.create(
        model="amazon.nova-pro-v1:0",
        system=[
            {"text": f"{LONG_SYSTEM}\nCurrent time: 2026-12-05T09:00:0{i}Z"},
            {"cachePoint": {"type": "default"}},
        ],
        messages=[{"role": "user", "content": [{"text": f"Reply OK {i}."}]}],
        inferenceConfig={"maxTokens": 16},
    )
    print(f"no-wrap call {i} cache_read:", r.usage.get("cacheReadInputTokens", 0))

# After: one line with ctxcache.wrap (call 2 hits cache)
client = ctxcache.wrap(raw, mode="optimize")
for i in range(1, 3):
    r = client.create(
        model="amazon.nova-pro-v1:0",
        session_id="demo-session",
        system=[
            {"text": f"{LONG_SYSTEM}\nCurrent time: 2026-12-05T09:00:0{i}Z"},
            {"cachePoint": {"type": "default"}},
        ],
        messages=[{"role": "user", "content": [{"text": f"Reply OK {i}."}]}],
        inferenceConfig={"maxTokens": 16},
    )
    print(f"wrapped call {i} cache_read:", r.usage.get("cacheReadInputTokens", 0))
```

Expected output (cold cache: call 1 writes the 3,738-token prefix once at standard input rate, and call 2 reads it from cache at a discount):

```text
no-wrap call 1 cache_read: 0
no-wrap call 2 cache_read: 0
wrapped call 1 cache_read: 0
wrapped call 2 cache_read: 3738
```

Running `ctxcache report --session demo-session` prints:

```text
Session Report: demo-session
calls 2 · input 7,530 tok · read 3,738 (49.6%) · written 3,738 · uncached 54 · output 32
total cost: $0.00388360 USD
turn 1: 3765 tok | cached 0    (0.0%)  | cost $0.00306320
turn 2: 3765 tok | cached 3738 (99.3%) | cost $0.00082040
```

### AWS Bedrock (`boto3` streaming — `converse_stream`)

To wrap `boto3` streaming calls directly (the exact path verified in `tests/fixtures/real/bedrock-nova-streaming-sync-live.json` and `bedrock-nova-streaming-async-live.json`), run `scripts/verify_stream_live.py`:

```bash
AWS_PROFILE=your-profile AWS_REGION=us-east-1 uv run --extra dev --with boto3 python scripts/verify_stream_live.py
```

Recorded sync streaming output (`amazon.nova-pro-v1:0`, fresh prefix, `tests/fixtures/real/bedrock-nova-streaming-sync-live.json`):

```text
Session Report: nova-cold-sync
calls 2 · input 7,594 tok · read 3,770 (49.6%) · written 3,770 · uncached 54 · output 32
total cost: $0.00391560 USD
turn 1: 3,770 written, 0 read ($0.00308880)
turn 2: 0 written, 3,770 read ($0.00082680)
```

### Anthropic

```bash
export ANTHROPIC_API_KEY="sk-ant-..."
```

```python
import ctxcache
from anthropic import Anthropic
from ctxcache.examples import LONG_SYSTEM

raw = Anthropic()

# Before: without ctxcache.wrap (every call misses cache)
for i in range(1, 3):
    r = raw.messages.create(
        model="claude-sonnet-5-5",
        max_tokens=64,
        system=f"{LONG_SYSTEM}\nCurrent time: 2026-12-05T09:00:0{i}Z",
        messages=[{"role": "user", "content": f"Reply OK {i}."}],
    )
    print(f"no-wrap call {i} cache_read:", getattr(r.usage, "cache_read_input_tokens", 0))

# After: one line with ctxcache.wrap (call 2 hits cache)
client = ctxcache.wrap(raw, mode="optimize")
for i in range(1, 3):
    r = client.messages.create(
        model="claude-sonnet-5-5",
        max_tokens=64,
        session_id="demo-session",
        system=f"{LONG_SYSTEM}\nCurrent time: 2026-12-05T09:00:0{i}Z",
        messages=[{"role": "user", "content": f"Reply OK {i}."}],
    )
    print(f"wrapped call {i} cache_read:", getattr(r.usage, "cache_read_input_tokens", 0))
```

### OpenAI

*Note: OpenAI Chat Completions and Responses are tested against documented response examples and a local stub server, not yet against live OpenAI API calls. Only `create()` and `generate_content()` (plus Bedrock `converse`/`converse_stream`) are wrapped; helper paths such as `messages.stream()`, `chat.completions.parse()`, and `client.beta.*` pass through unrecorded and emit a one-time warning. For streamed OpenAI calls, pass `stream_options={"include_usage": True}` or `ctxcache report` will mark the call as usage not reported.*

```bash
export OPENAI_API_KEY="sk-..."
```

```python
import ctxcache
from openai import OpenAI
from ctxcache.examples import LONG_SYSTEM

raw = OpenAI()

# Before: without ctxcache.wrap (every call misses cache)
for i in range(1, 3):
    r = raw.chat.completions.create(
        model="gpt-4o-mini",
        messages=[
            {"role": "system", "content": f"{LONG_SYSTEM}\nCurrent time: 2026-12-05T09:00:0{i}Z"},
            {"role": "user", "content": f"Reply OK {i}."},
        ],
    )
    details = getattr(r.usage, "prompt_tokens_details", None)
    print(f"no-wrap call {i} cache_read:", getattr(details, "cached_tokens", 0))

# After: one line with ctxcache.wrap (call 2 hits cache)
client = ctxcache.wrap(raw, mode="optimize")
for i in range(1, 3):
    r = client.chat.completions.create(
        model="gpt-4o-mini",
        session_id="demo-session",
        messages=[
            {"role": "system", "content": f"{LONG_SYSTEM}\nCurrent time: 2026-12-05T09:00:0{i}Z"},
            {"role": "user", "content": f"Reply OK {i}."},
        ],
    )
    details = getattr(r.usage, "prompt_tokens_details", None)
    print(f"wrapped call {i} cache_read:", getattr(details, "cached_tokens", 0))
```

Inspect what hit or missed your cache locally (token counts only, never prompt text):

```bash
ctxcache report --session demo-session
```

## How it works

Provider prompt caches match exact byte prefixes. One changing timestamp, UUID, or reordered tool definition inside your system prompt invalidates every token after it and bills the whole prefix at full input rate. ctxcache sits inside your Python process between your app and the provider SDK.

![ctxcache architecture and prefix stabilization flow](https://raw.githubusercontent.com/jishmisc28/ctxcache/main/docs/media/architecture.svg)

| Mode | What it changes | When to use it |
|---|---|---|
| `observe` | Nothing (byte-identical passthrough). Logs cache reads, writes, uncached tokens, and break causes to `~/.ctxcache/ledger.sqlite`. | First day in production when you want visibility with zero behavioral risk. |
| `safe` (default) | Never edits message text. Restores first-seen tool order, adds one Anthropic `cache_control` marker on the system block, and sets OpenAI `prompt_cache_key`. | Production agents where prompt text must stay untouched, but tool shuffling or missing markers break caching. |
| `optimize` | Everything in `safe`, plus relocates volatile lines (timestamps, UUIDs, request IDs) out of the system prompt onto the user turn. | Production agents whose system prompts inject clocks, dates, or per-turn IDs on every call. |

## Works with

ctxcache ships adapters and framework helpers tested in our benchmark suite:

- **SDKs:** Anthropic, OpenAI, AWS Bedrock Converse, Google Gemini
- **Frameworks:** LangChain, LangGraph, OpenAI Agents SDK, Pydantic AI

**Verification scope (`INV-06`):**
- **Verified live against real provider responses:** Amazon Nova Pro on AWS Bedrock Converse (non-streaming via `BedrockConverse`, plus sync and async streaming cold cache writes and reads via `boto3.client("bedrock-runtime").converse_stream` wrapped with `ctxcache.wrap` in `tests/fixtures/real/bedrock-nova-*-live.json`) and Claude non-streaming 1-hour cache writes (`bench/live/2026-12-01-claude-models.json`).
- **Not yet verified live:** OpenAI Chat Completions and Responses, Google Gemini, Claude 5-minute and streaming shapes, and framework helpers (LangChain, LangGraph, OpenAI Agents SDK, Pydantic AI) are tested against documented response examples, local stub servers, or unit mocks, not yet against live provider calls (`tests/fixtures/real/*-docs-example.json`).
- **Simulation:** In simulation across 20 fixed tasks, input cost fell 23.5 percent with OpenAI's real 0.50x cached-input rate (`docs/REPORT.md`). Live receipts are in `bench/live/`.

## Models priced in 0.4.6

Calls to models outside this list still track token counts and cache hit share, and appear as `not priced: N call(s)` in `ctxcache report`. Fast, flex, and batch tiers are billed at the standard rate. (`claude-haiku-5-5` changes price above 100,000 prompt tokens and is currently reported as `not priced`; `claude-sonnet-4-5` minimum 1,024 tokens is marked unverified.)

- **OpenAI (2):** `gpt-4o`, `gpt-4o-mini`
- **Anthropic (6):** `claude-sonnet-4-5`, `claude-haiku-4-5`, `claude-opus-4-5`, `claude-sonnet-5-5`, `claude-opus-5-5`, `claude-fable-5-2`
- **Google Gemini (3):** `gemini-2.5-flash`, `gemini-2.5-flash-lite`, `gemini-3.5-flash`
- **AWS Bedrock (11):** `amazon.nova-micro-v1:0`, `amazon.nova-lite-v1:0`, `amazon.nova-pro-v1:0`, `openai.gpt-oss-120b-1:0`, `us.moonshotai.kimi-k3`, `moonshotai.kimi-k3`, `global.moonshotai.kimi-k3`, `us.xai.grok-4.7`, `xai.grok-4.7`, `us.xai.grok-4.6`, `xai.grok-4.6`

## When it will not help

- **Static prompts that already hit cache:** If your system prompt and tool schemas never change across turns and your provider already caches them, ctxcache will not lower your bill further.
- **Short prompts below provider cache minimums:** Providers require a minimum cached prefix length (typically 1,024+ tokens) before cache discounts apply.
- **Models without prompt caching:** Some hosted endpoints (for example `openai.gpt-oss-120b-1:0` on Bedrock) do not expose prompt caching yet.
- **Non-Python or external HTTP proxies:** ctxcache wraps Python SDK clients in-process and does not proxy traffic from other languages.

## Scan your codebase before changing a line

Run `ctxcache doctor` on any Python repository (no API key required) to find system-prompt clocks, unstable tool ordering, and unsorted `json.dumps` calls:

```bash
ctxcache doctor .
```

You can also run the offline simulator to see three cache breaks and fixes locally:

```bash
ctxcache demo
```

## Contributing and citation

Issues, benchmark receipts, and pull requests are welcome. See [docs/REPRODUCE.md](docs/REPRODUCE.md) to re-run the simulator and live probes.

