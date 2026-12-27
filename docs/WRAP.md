# Fix it with `ctxcache.wrap`

You can move a clock or add a marker by hand and save the same. `wrap` does it inside your app, keeps it fixed, and measures the result. There is no proxy, and prompts are not stored unless you turn on [tool-output offloading](LIMITS.md).

```python
client = ctxcache.wrap(Anthropic())                   # adds markers, keeps tool order stable
client = ctxcache.wrap(Anthropic(), mode="optimize")  # also moves clocks and IDs out of the system prompt
```

## Does `wrap` help you?

| Your traffic | What ctxcache does |
|---|---|
| A clock, date, or request ID in the system prompt | `optimize` moves it to the user message, and the rest of the prompt starts hitting the cache |
| Tools sent in a different order each call | `safe` restores the first order |
| Claude, Nova, or GPT-5.6 and later, with no cache settings | `safe` adds the markers those models need |
| A prompt that is already stable and already cached | Nothing. Your bill stays the same |
| A clock written inside an instruction sentence | Nothing. ctxcache does not edit instructions, so move it yourself |
| Prompts under the model's cache minimum | Nothing. The provider will not cache them |

You can fix the prompt by hand and save the same. For clocks and tool order, ctxcache matched the hand fix and never beat it. What it adds is finding the problem, keeping it fixed, choosing when a cache marker is worth paying for, and measuring the result.

## Quickstart

Each example sends the same long prompt with a new time on every call, first without ctxcache and then with it.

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
        model="claude-sonnet-5-6",
        max_tokens=64,
        system=f"{LONG_SYSTEM}\nCurrent time: 2026-12-05T09:00:0{i}Z",
        messages=[{"role": "user", "content": f"Reply OK {i}."}],
    )
    print(f"no-wrap call {i} cache_read:", getattr(r.usage, "cache_read_input_tokens", 0))

# After: one line with ctxcache.wrap (call 2 hits cache)
client = ctxcache.wrap(raw, mode="optimize")
for i in range(1, 3):
    r = client.messages.create(
        model="claude-sonnet-5-6",
        max_tokens=64,
        session_id="demo-session",
        system=f"{LONG_SYSTEM}\nCurrent time: 2026-12-05T09:00:0{i}Z",
        messages=[{"role": "user", "content": f"Reply OK {i}."}],
    )
    print(f"wrapped call {i} cache_read:", getattr(r.usage, "cache_read_input_tokens", 0))
```

### OpenAI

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

### AWS Bedrock

`boto3` clients can be wrapped directly.

```python
import boto3
import ctxcache

client = ctxcache.wrap(boto3.client("bedrock-runtime"), mode="safe")
reply = client.converse(
    modelId="amazon.nova-pro-v1:0",
    system=[{"text": "Your long, stable instructions"}],
    messages=[{"role": "user", "content": [{"text": "Hello"}]}],
    session_id="demo-session",
)
```

On Nova, AWS lists cache writes at $0, below the price of a read. A changing prompt with a `cachePoint` costs *less* than one that hits, so `optimize` leaves it alone there.

## See what happened

```bash
ctxcache report --session demo-session
```

This prints tokens read, written, and uncached for each call, what you paid, what the same calls would have cost with no caching, and why any call missed. Only counts, costs, and hashes are saved.

## Modes

| Mode | What it changes | When to use it |
|---|---|---|
| `observe` | Nothing. The request bytes are identical | First, to see what you have |
| `safe` (default) | Never edits your text. Keeps tool order stable. Adds cache markers, and leaves out markers on prompts that keep changing. Sends OpenAI's `prompt_cache_key` when you pass `session_id` | Most applications |
| `optimize` | `safe`, plus moves whole clock and ID lines from the system prompt to the newest user message | Prompts with a clock, date, or ID in them. It moves text, so check your answers |

If ctxcache itself fails, your original request is sent. `safe` costs about 25% more than no caching on a call that is never repeated, so use `observe` for one-off jobs. [All modes compared](MODES.md)

```python
with ctxcache.session("checkout-42"):
    ctxcache.volatile("Cart total: 3 items")  # added to the user message, not the cached part
    client.messages.create(...)
```

## What has been tested, and how

| Provider | Real SDK, recorded HTTP | Live calls |
|---|---|---|
| Anthropic Messages, sync and streaming | Yes | Through Claude Code only. ctxcache's own markers are untested live |
| OpenAI Chat Completions and Responses | Yes | None |
| Google Gemini `generate_content` | Yes | None |
| Bedrock `converse`, `converse_stream` | Yes | Nova Pro, 2026-12-05, through an earlier version |

Only `create()`, `generate_content()`, `generate_content_stream()`, `converse()`, and `converse_stream()` are wrapped. Helpers such as `messages.stream()` and `chat.completions.parse()` pass through, are not recorded, and warn once. For streamed OpenAI Chat calls, pass `stream_options={"include_usage": True}` so the reply reports usage. Framework helpers for LangChain, LangGraph, OpenAI Agents SDK, and Pydantic AI have unit tests only.
