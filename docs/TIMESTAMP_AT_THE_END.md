# Does moving the timestamp to the end of the prompt fix the cache?

**Not by itself on Claude. It depends on where the cache marker is.** If the marker sits on the timestamp, or you use automatic caching, the conversation is never read from the cache, and the loss grows with every call.

![Line chart: input cost by where the timestamp goes, over 5 to 40 calls](media/chart-timestamp.png)

SIMULATED from the providers' published rules. No caching is 100. One conversation that grows by about 300 words a call, on Claude Sonnet 5.6 unless named.

| Where the timestamp goes | 5 calls | 10 | 20 | 40 |
|---|---:|---:|---:|---:|
| Line 1 of the system prompt | 125 | 125 | 125 | 125 |
| End of the newest message, automatic caching | 125 | 125 | 125 | 125 |
| End of the newest message, marker on it | 57 | 64 | 80 | 96 |
| End of the newest message, **marker on the block before it** | 34 | 22 | 14 | **10** |
| End of every message, and kept in the history | 34 | 22 | 14 | **10** |
| End of the newest message, GPT-5.4 | 33 | 23 | 18 | 14 |

## Why

Claude saves the prompt **only at a marker**. [Anthropic says so](https://platform.claude.com/docs/en/build-with-claude/prompt-caching): "Cache writes occur only at your breakpoint." If the marker is on the timestamp, the saved text ends with that time. On the next call the old message no longer has it, so nothing matches after the system prompt. Automatic caching puts its one marker on the last block, which is the timestamp.

GPT-5.4 compares the prompt from the start and reuses what is equal, so a changed ending costs only the ending.

## Fix

Either mark the text before the timestamp:

```python
{"role": "user", "content": [
    {"type": "text", "text": question, "cache_control": {"type": "ephemeral"}},
    {"type": "text", "text": f"Current time: {now}"},   # after the marker
]}
```

or store the timestamp with the message and send it again unchanged.

## Check your own agent

```bash
pip install ctxcache
ctxcache test -- python my_agent.py
```

On the 20-call session above, it names the marker as the cause and tests a fix: 80 to 19 with your marker, 125 to 19 with automatic caching.

[The experiment](../experiments/append-only/run.py) · [Every number](../experiments/append-only/results.json) · No live call was made for this page.
