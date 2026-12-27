# ctxcache: find out why your prompt cache is not working

[![CI](https://github.com/jishmisc28/ctxcache/actions/workflows/ci.yml/badge.svg)](https://github.com/jishmisc28/ctxcache/actions)
[![PyPI version](https://img.shields.io/pypi/v/ctxcache.svg)](https://pypi.org/project/ctxcache/)
[![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](https://github.com/jishmisc28/ctxcache/blob/main/LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)

ctxcache runs your AI agent against a local stand-in for Claude, OpenAI, Gemini, or Bedrock. It shows what your prompt cache wastes, the line that causes it, and whether a fix helps. **No API key, no code change, no proxy.**

```bash
pip install ctxcache
ctxcache test -- python my_agent.py
```

![Terminal session: ctxcache test finds the current time on line 1 of an agent's system prompt, and passes after the time is moved to the user message](https://raw.githubusercontent.com/jishmisc28/ctxcache/main/docs/media/ctxcache-test.gif)

## Why it matters

Providers often charge a tenth of the price, or less, for the part of a prompt they have just seen, but only if it starts exactly the same. A clock, a shuffled tool list, or an edited old message silently turns that off. There is no error. On Claude, and on GPT-5.6 and later, you can then pay about 25% more than with no caching at all.

## What it prints

[This small app](https://github.com/jishmisc28/ctxcache/blob/main/examples/first-test/broken.py) has a clock on line 1 of its system prompt:

```text
CACHE BROKEN   anthropic claude-sonnet-5-6
  3 call(s), the longest about 2,397 tokens
  0 of 2 repeat call(s) read from the cache

  1. A value that changes on every call sits inside the system prompt.
     Where  system prompt, line 1, character 33 (calls 2, 3)
     Cost   about 2,379 tokens paid for again on each of them
     Fix    Put that line at the end of each new user message or tool result, and keep it in the history.

  Input cost 125, where no caching is 100. It went to:
     80  waste  A value that changes on every call sits inside the system prompt  (calls 2, 3)
      8  waste  Surcharge for writing cache entries that nobody read  (calls 1, 2, 3)
     34         Text the model had not seen before
      3         Text sent again, at the cache price
  Waste: 88 of 125

  Fix that was tested: Take the lines that change out of the system prompt. Add them after the newest message
    Input cost 125 -> 46. Content check: the same words reach the model, but some move out of the system prompt
  SIMULATED from https://platform.claude.com/docs/en/build-with-claude/prompt-caching (read 2026-12-08). Not a bill.
```

Every token has one price and one reason, so the parts add up. A fix is shown only after it was replayed on your own requests.

## What we found in 20 real agents

We ran 20 open-source agents and frameworks, unmodified and pinned. **None had a changing clock in its system prompt, the bug most guides warn about.** We found these instead:

- **Eight send no cache marker to Claude unless you ask:** LangChain, LlamaIndex, Pydantic AI, Strands, Agno, CAMEL, Aider, and Open Interpreter. In five of them, the documented option cut the simulated input cost by 72% to 77%.
- **A caching option that does nothing** on newer models, and says nothing.
- **History sent in the wrong order,** which also changes what the model reads.
- **Skills listed in disk order,** so resuming a session can lose the cache.
- Codex, OpenCode, CrewAI, deepagents, smolagents, and others were fine.

Real agents, simulated provider. [Every result, the source line behind it, and how to repeat it](https://github.com/jishmisc28/ctxcache/blob/main/docs/REAL_AGENTS.md)

## Test a whole agent session

Give the stand-in a list of replies, and your agent runs its real tools through a long session, sub-agents and pauses included:

```bash
ctxcache test --script session.json -- python my_agent.py
```

It also finds entries that expired in a pause, and sub-agents that started before the first one filled the cache. Try it on a [text-to-SQL agent](https://github.com/jishmisc28/ctxcache/blob/main/examples/text-to-sql) whose cache stays broken after the clock is fixed. [Write a script](https://github.com/jishmisc28/ctxcache/blob/main/docs/QUICKSTART.md#run-a-whole-agent-session)

## Keep it fixed in CI

```yaml
- run: pip install ctxcache -r requirements.txt
- run: ctxcache test --max-waste 10 -- python my_agent.py
```

The step fails when something breaks the cache, or when more than 10% of the input cost could have been avoided.

## Check that a fix did not change your prompt

This works for any caching tool, not only ctxcache:

```bash
ctxcache test --save before.jsonl -- python app.py
ctxcache test --save after.jsonl  -- python app_fixed.py
ctxcache verify before.jsonl after.jsonl
```

## Fix it in your app

Change the line yourself, or wrap the client:

```python
import ctxcache
from anthropic import Anthropic

client = ctxcache.wrap(Anthropic())  # adds markers, keeps tool order stable
client.messages.create(
    model="claude-sonnet-5-6",
    max_tokens=200,
    system="Your long, stable instructions",
    messages=[{"role": "user", "content": "Hello"}],
)
```

`mode="optimize"` also moves clocks and IDs out of the system prompt. [Modes, OpenAI, Gemini, Bedrock, and when it does not help](https://github.com/jishmisc28/ctxcache/blob/main/docs/WRAP.md)

## Common questions

**Why is `cache_read_input_tokens` always 0?** Usually the start of the prompt changes, the prompt is too short, or no marker was sent. `ctxcache test` tells you which. [All causes and fixes](https://github.com/jishmisc28/ctxcache/blob/main/docs/PROMPT_CACHE_NOT_WORKING.md)

**I moved the timestamp to the end. Is that enough?** Not always. On Claude, if the marker sits on the timestamp, a 40-call session costs nearly as much as no caching (96 of 100, simulated). Marking the block before it brings that to 10. [The experiment](https://github.com/jishmisc28/ctxcache/blob/main/docs/TIMESTAMP_AT_THE_END.md)

**Does it send my prompts anywhere?** No. `ctxcache test` answers every model call on your machine. Your agent's own tools do run, and may use the network.

**Are the numbers real?** `ctxcache test` simulates each provider's published rules, so treat its costs as an estimate. On 235 real Claude calls it predicted hit or miss correctly every time. In those calls, moving a clock cut input cost by 58% on Haiku 5.5 and 49% on Sonnet 5.6. They ran through Claude Code, which sets its own markers. We have not yet checked OpenAI, Gemini, or ctxcache's own markers on Claude with live calls. [Method and receipts](https://github.com/jishmisc28/ctxcache/blob/main/docs/LAB_FINDINGS.md)

**Is it a response cache like GPTCache, or a KV cache like LMCache?** No. It is about the prompt cache your model provider runs. [The difference](https://github.com/jishmisc28/ctxcache/blob/main/docs/CONCEPTS.md)

## How it compares

| You want | Use |
|---|---|
| To test an agent before release, with no key and no traffic | ctxcache |
| To know that a caching tool did not change your prompt | ctxcache |
| To watch live traffic through a proxy, or self-hosted models | [prefixwise](https://github.com/tejachavali/prefixwise) |
| The cost of cache misses in Claude Code or Codex logs you already have | prefixwise or cachonomics |
| Caching for a stable prompt in LangChain or LiteLLM | Their own option |

In a blind test of 30 broken and 30 healthy sessions, written by an AI agent without access to our code, ctxcache found 25 and raised 1 false alarm, with `--max-waste 10`. [All results, and where others do better](https://github.com/jishmisc28/ctxcache/blob/main/docs/BENCHMARK.md)

## More

[Quickstart](https://github.com/jishmisc28/ctxcache/blob/main/docs/QUICKSTART.md) · [What the results mean](https://github.com/jishmisc28/ctxcache/blob/main/docs/DIAGNOSTICS.md) · [Provider rules](https://github.com/jishmisc28/ctxcache/blob/main/docs/PROVIDERS.md) · [Limits](https://github.com/jishmisc28/ctxcache/blob/main/docs/LIMITS.md) · [Source of every number here](https://github.com/jishmisc28/ctxcache/blob/main/docs/CLAIMS.md) · [Contributing](https://github.com/jishmisc28/ctxcache/blob/main/CONTRIBUTING.md) · [Changelog](https://github.com/jishmisc28/ctxcache/blob/main/CHANGELOG.md)

If ctxcache got your agent wrong, [tell us](https://github.com/jishmisc28/ctxcache/issues). A wrong result is the most useful report we can get.
