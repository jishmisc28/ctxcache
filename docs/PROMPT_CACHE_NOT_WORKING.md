# Why is my prompt cache not working?

A provider's prompt cache matches the exact start of your prompt: tools first, then the system prompt, then the messages. **If one character near the start differs from the last call, everything after it is paid for again.** There is no error message.

To see which cause you have, with no API key and no code change:

```bash
pip install ctxcache
ctxcache test -- python my_agent.py
```

## First, look at the usage fields

| Provider | Tokens read from the cache | Tokens written to it |
|---|---|---|
| Claude | `usage.cache_read_input_tokens` | `usage.cache_creation_input_tokens` |
| OpenAI Chat | `usage.prompt_tokens_details.cached_tokens` | |
| OpenAI Responses | `usage.input_tokens_details.cached_tokens` | |
| Gemini | `usage_metadata.cached_content_token_count` | |
| Bedrock Converse | `usage.cacheReadInputTokens` | `usage.cacheWriteInputTokens` |

- **Both are 0 on Claude:** no marker was sent, or the prompt is too short.
- **Writes on every call and no reads:** the start of the prompt changes, or the marker sits after text that changes. You pay about 25% extra each time.
- **Reads, but fewer than you expect:** part of the history changes, or entries expire.

## The causes

### 1. Nobody asked for caching

Claude and Amazon Nova cache only when the request has a marker. Eight of the [20 agents and frameworks we ran](REAL_AGENTS.md) send none to Claude by default. Look for a caching option in your framework, or add:

```python
system=[{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}]
```

### 2. A clock or ID at the start of the prompt

Put the time at the end of each new user message or tool result, and **keep it in the history**. If you add it only when sending, then on Claude the marker must sit on the block before it. Otherwise [the loss grows with every call](TIMESTAMP_AT_THE_END.md).

### 3. Tools, tables, or skills in another order

Sets, directory listings, and database queries without `ORDER BY` can return the same items in another order. Sort them before they go into the prompt. This can hide in tests: one agent we ran failed only on a cold start.

### 4. Old messages are edited

Removing a reminder, shortening an old tool result, or rebuilding the first message changes the history. Only append.

### 5. The marker is in the wrong place

A marker after text that changes never matches. Put one at the end of the stable part, and one on the newest message. Automatic caching marks the last block, so it fails if that block changes.

### 6. The prompt is too short

Models have a minimum, from 512 to 4,096 tokens. Below it the marker is ignored, with no error. [Minimum by model](PROVIDERS.md)

### 7. The entry expired

An entry on Claude lives five minutes after its last use, unless you ask for an hour. An agent that waits for a person often pays again.

### 8. Calls started side by side

An entry can be read only once the first reply has begun. Four sub-agents that start together each pay for the same prompt. Start one, then the rest.

### 9. A setting changed

On Claude, thinking, effort, and tool choice are part of the prompt. Every model also has its own cache, so a switch starts cold.

### 10. Another code path builds another prompt

A summary, title, or judge call that resends the conversation under different instructions reads nothing. Append the question to the conversation instead.

## Keep it fixed

```yaml
- run: ctxcache test --max-waste 10 -- python my_agent.py
```

[What each result means](DIAGNOSTICS.md) · [Test a session with tools](QUICKSTART.md#run-a-whole-agent-session) · [Provider rules with sources](PROVIDERS.md)
