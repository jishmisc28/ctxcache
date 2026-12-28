# ctxcache

[![CI](https://github.com/jishmisc28/ctxcache/actions/workflows/ci.yml/badge.svg)](https://github.com/jishmisc28/ctxcache/actions)
[![PyPI version](https://img.shields.io/pypi/v/ctxcache.svg)](https://pypi.org/project/ctxcache/)
[![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](https://github.com/jishmisc28/ctxcache/blob/main/LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)

ctxcache checks whether your AI agent's prompt cache is working. If it is not, it shows which part of the prompt breaks it, what that costs, and what to change.

It works with Claude, OpenAI, Gemini, and Amazon Bedrock. You do not need an API key, and you do not change your code.

## What a prompt cache is

An agent sends the same long instructions to the model on every call. Providers keep a copy of that text and charge much less for it the next time, but only if the prompt **starts with exactly the same text**. If something near the top changes, such as the current time, you pay for the whole prompt again. The provider does not report an error.

![Two calls compared. With the time on the first line, the second call pays for the whole prompt again. With the time at the end, the instructions are read from the cache](https://raw.githubusercontent.com/jishmisc28/ctxcache/main/docs/media/prompt-cache.png)

## How ctxcache works

![Your agent runs as usual. ctxcache answers its model calls on your machine, compares the prompts, and prints a report](https://raw.githubusercontent.com/jishmisc28/ctxcache/main/docs/media/how-it-works.png)

## Get started

**1. Install it** in the same environment as your agent.

```bash
pip install ctxcache
```

**2. Run your agent through it.** Put `ctxcache test --` in front of the command you normally use.

```bash
ctxcache test -- python my_agent.py
```

**3. Read the first line of the result.** It says `CACHE WORKING` or `CACHE BROKEN`.

If you do not have an agent at hand, use this small example:

```bash
pip install anthropic
curl -O https://raw.githubusercontent.com/jishmisc28/ctxcache/main/examples/first-test/broken.py
ctxcache test -- python broken.py
```

![Terminal session: the test finds the current time on line 1 of an agent's system prompt, and passes after the time is moved to the user message](https://raw.githubusercontent.com/jishmisc28/ctxcache/main/docs/media/ctxcache-test.gif)

## Read the result

This is what the example prints:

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

| Part | What it tells you |
|---|---|
| `Where` | The place in the prompt that changed, and in which calls |
| `Fix` | What to change |
| `Input cost 125` | What the prompts cost compared with no caching, which is always 100. Lower is better. Above 100 means that caching costs you extra |
| `waste` | The part of the cost you could avoid |
| `Fix that was tested` | ctxcache made the change on a copy of your requests and worked out the new cost |

## What it can find

| Problem | What to change |
|---|---|
| A time, date, or ID near the top of the prompt | Move it to the end of each new message, and keep it there in the history |
| Tools sent in a different order | Keep one order |
| Old messages edited or removed | Add new messages, and leave the old ones as they are |
| No cache marker sent to Claude | Turn on caching in your framework, or add `cache_control` |
| A pause longer than the cache lasts | Use the longer cache time |
| Several sub-agents started at the same moment | Start one first, then the others |

[Every problem it can report](https://github.com/jishmisc28/ctxcache/blob/main/docs/DIAGNOSTICS.md) · [Why is my prompt cache not working?](https://github.com/jishmisc28/ctxcache/blob/main/docs/PROMPT_CACHE_NOT_WORKING.md)

## What you can configure

### Options for the test

Put these before the `--`. For example: `ctxcache test --runs 2 -- python my_agent.py`

| Option | What it does |
|---|---|
| `--script FILE` | Gives your agent a list of replies, so it runs a whole session with its tools |
| `--call-tools` | Answers the first question with a call to your first tool |
| `--runs N` | Runs your command N times. For programs that make one call per run |
| `--model MODEL` | Judges the prompts as if they were sent to this model |
| `--max-waste PERCENT` | Fails when more than this share of the cost could be avoided |
| `--save FILE` | Saves the requests, with the full prompts, to a file |
| `--show-text` | Shows up to 60 characters of the text that changed |
| `--json` | Prints the result as JSON |

With `--script` and `--call-tools`, your own tools really run.

### A session with tools

Without a script, the model's answer is one fixed sentence, so most agents stop after one step. A script says what the model should answer. Save this as `session.json`, with the names of your own tools:

```json
[
  {"tool": "find_order", "args": {"order_id": "A-1042"}},
  {"text": "Order A-1042 can be refunded."}
]
```

```bash
ctxcache test --script session.json -- python my_agent.py
```

[All fields of a script](https://github.com/jishmisc28/ctxcache/blob/main/docs/QUICKSTART.md#run-a-whole-agent-session)

### A check on every change

The command exits with an error when the cache is broken, so it can run in GitHub Actions:

```yaml
- run: pip install ctxcache -r requirements.txt
- run: ctxcache test --max-waste 10 -- python my_agent.py
```

### Fixes inside your app

You can change the prompt yourself. Or wrap the client you already use, and ctxcache prepares each request before it is sent:

```python
import ctxcache
from anthropic import Anthropic

client = ctxcache.wrap(Anthropic(), mode="safe")
client.messages.create(
    model="claude-sonnet-5-6",
    max_tokens=200,
    system="Your long, stable instructions",
    messages=[{"role": "user", "content": "Hello"}],
)
```

| Mode | What it does to your requests |
|---|---|
| `observe` | Changes nothing. Records what the cache does |
| `safe` (default) | Keeps the tool order the same and adds cache markers. Your text is not edited |
| `optimize` | The same as `safe`, and moves lines with a time or an ID out of the system prompt |

[Examples for OpenAI and Bedrock, and more about the modes](https://github.com/jishmisc28/ctxcache/blob/main/docs/WRAP.md)

## Check that a fix kept your prompt

Save the requests before and after a change, and compare them:

```bash
ctxcache test --save before.jsonl -- python my_agent.py
ctxcache test --save after.jsonl  -- python my_agent_fixed.py
ctxcache verify before.jsonl after.jsonl
```

## What it works with

| | |
|---|---|
| **Providers** | Anthropic Messages, OpenAI Chat and Responses, Gemini, Bedrock Converse |
| **Languages** | Python, and the Anthropic, OpenAI, and Gemini SDKs for TypeScript |
| **Frameworks** | Those that use these SDKs. We ran it on 20, including LangChain, LlamaIndex, CrewAI, and Pydantic AI. [Results](https://github.com/jishmisc28/ctxcache/blob/main/docs/REAL_AGENTS.md) |
| **Not supported** | Bedrock `converse_stream` in `ctxcache test`, WebSocket APIs, and clients with a fixed server address |

## Limits

- The costs are calculated from the providers' published rules. They are an estimate, not your bill.
- On 235 real Claude calls, the calculation was right every time about whether the cache was used. OpenAI and Gemini have not been checked with real calls.
- The markers that `ctxcache.wrap` adds for Claude have not been checked with real calls.
- `ctxcache test` sends nothing to a provider. Your agent's own tools can still use the network.

[All limits](https://github.com/jishmisc28/ctxcache/blob/main/docs/LIMITS.md) · [Where each number comes from](https://github.com/jishmisc28/ctxcache/blob/main/docs/CLAIMS.md)

## More

[Quickstart](https://github.com/jishmisc28/ctxcache/blob/main/docs/QUICKSTART.md) · [Provider rules](https://github.com/jishmisc28/ctxcache/blob/main/docs/PROVIDERS.md) · [Changelog](https://github.com/jishmisc28/ctxcache/blob/main/CHANGELOG.md) · [Contributing](https://github.com/jishmisc28/ctxcache/blob/main/CONTRIBUTING.md) · [Report a problem](https://github.com/jishmisc28/ctxcache/issues)
