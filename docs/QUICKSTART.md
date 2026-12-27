# Quickstart

You need Python 3.10 or later. No API key, and no change to your code.

```bash
pip install ctxcache
```

## Test an app

```bash
ctxcache test -- python my_app.py
```

ctxcache starts your app, answers its model calls from a small local server, and checks whether the prompts would have hit the provider's cache. Nothing goes to a provider. The answers say `SIMULATED`, so an app that needs a real answer may stop early.

It works with any program that uses an official SDK:

```bash
ctxcache test -- node my_agent.js
ctxcache test --runs 2 -- python one_shot.py     # an app that makes one call per run
ctxcache test --call-tools -- python agent.py    # also runs your tools, with placeholder input
```

| Works with | Does not work with |
|---|---|
| Anthropic Messages, OpenAI Chat and Responses, Gemini, Bedrock Converse. Python SDKs, and the Anthropic, OpenAI and Gemini TypeScript SDKs. Streaming, except on Bedrock | Bedrock `converse_stream` and `InvokeModel`, WebSocket APIs, clients with a hard-coded base URL |

## Run a whole agent session

The stand-in answers with one fixed sentence, so an agent would stop after one step. Give it the replies instead, as a JSON list:

```json
[
  {"tool": "find_order", "args": {"order_id": "A-1042"}},
  {"tool": "ask_expert", "args": [{"topic": "tents"}, {"topic": "stoves"}]},
  {"text": "Order A-1042 can be refunded."},
  {"text": "Welcome back.", "pause": 1500}
]
```

```bash
ctxcache test --script session.json -- python my_agent.py
```

| Field | Meaning |
|---|---|
| `tool`, `args` | Call this tool. A list of `args` makes several calls in one reply. Without `args`, placeholders are used |
| `text` | Say this |
| `when` | Use the step only for a request that contains this regular expression. Needed when sub-agents run side by side |
| `pause` | Seconds that pass before this call, on the cache clock only. The test does not wait |
| `repeat` | Use the step this many times |

Each request takes the first unused step it can use. **Your tools really run**, with the arguments in the script. The report says how many steps were used, and why a step was not. With `--max-waste`, an unused step fails the check, because the session was cut short.

## Test saved requests

One JSON request body per line:

```bash
ctxcache test requests.jsonl
```

Add `"at": 12.5` beside a `"request"` to give the time of a call in seconds, and `"ready"` for when its reply started. Entries expire, and calls made side by side cannot share one, so real times give a better answer. `--save session.jsonl` writes this format.

## Test the function that builds your prompt

```bash
ctxcache test my_module:build_request
```

It is called three times, and the results are compared.

## Read the result

```text
CACHE BROKEN   anthropic claude-sonnet-5-6
```

Every problem comes with where it is, what it costs, and how to fix it by hand. Then it shows whether ctxcache's own fix worked when tried on your requests. [All verdicts and causes](DIAGNOSTICS.md).

## Decide

1. **Fix it by hand** if it is one line in one prompt. That saves the same.
2. **Or wrap the client** if prompts come from many places: `client = ctxcache.wrap(client)`.
   **Moving a clock?** Add it to each new user message *and* to each tool result, and keep it in the messages you store. If you add it only when sending, the cache [can stay broken on Claude](TIMESTAMP_AT_THE_END.md).
3. **Check the change** with `ctxcache verify before.jsonl after.jsonl`. [How it decides](INTEGRITY.md)

   | Exit code | Meaning |
   |---|---|
   | 0 | The model is given the same content |
   | 1 | Content was lost or changed |
   | 2 | A file could not be read |
   | 4 | Text moved, or a field is unknown. A person should look. A moved clock always ends here, never at 0 |

   Two runs hold two different times, and `verify` says so. For a strict comparison, give your app a fixed time in both runs.
4. **Confirm on real traffic.** Look for `cache_read_input_tokens` (Anthropic) or `cached_tokens` (OpenAI) in real replies. The test is a simulation.

## Keep it fixed

```yaml
- run: pip install ctxcache -r requirements.txt
- run: ctxcache test --max-waste 10 --script tests/session.json -- python my_agent.py
```

The step fails with exit code 1 when a change breaks the cache, when more than 10% of the input cost could have been avoided, or when the agent no longer follows the script.

- A long `pause` in the script counts: if the entry expires, that is waste. Leave pauses out, or allow more.
- **A date that does not change during the run is not caught.** The report prints a note about it, and the step passes. Pass `--show-text` to see up to 60 characters of any text that did change.

## Try it on a ready example

`examples/first-test` has a healthy app, a broken one, and a fixed one. `examples/text-to-sql` has an agent with tools and a script. The healthy app prints:

```text
CACHE WORKING   anthropic claude-sonnet-5-6
  3 call(s), the longest about 2,386 tokens
  2 of 2 repeat call(s) read from the cache

  Input cost 45, where no caching is 100. It went to:
     34         Text the model had not seen before
      8         Surcharge for writing cache entries that were read later
      3         Text sent again, at the cache price
```
