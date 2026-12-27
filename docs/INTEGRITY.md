# Request integrity

A cache hit is worthless if the model was asked something else. This page defines what "the same request" means here, and how it is checked.

The code is `src/ctxcache/integrity.py`. It imports nothing from the rest of ctxcache and shares no code with the changes it judges, so it can judge any tool. `conformance/` has an identical copy, and CI fails if they differ.

## Levels

| Level | Meaning | Example | `ctxcache verify` exit code |
|---|---|---|---:|
| `identical` | Nothing changed | | 0 |
| `annotation` | Only cache settings or delivery fields changed | `cache_control` added | 0 |
| `normalised` | Same content in another order or shape | Tools back in their first order | 0 |
| `review` | Same words, in another place | A clock moved from the system prompt to the question | 4 |
| `unknown` | A field the judge does not know changed | A new provider field | 4 |
| `unsafe` | Something was lost, added, or altered | A rule missing from the system prompt | 1 |

A request gets the level of its worst change. `unknown` is never treated as safe.

## What is compared

| Part of the request | Harmless | Needs a look | Unsafe |
|---|---|---|---|
| System and developer text | Split into other blocks | Moved to a message | Lost, or edited |
| User and assistant messages | Text as string or as block | Text added that came from the system prompt | Lost, edited, reordered, or repeated |
| Tool names, descriptions, schemas | Order, JSON key order, `required` and `enum` order | | Any other difference |
| Tool calls and their arguments | JSON key order | | Any other difference |
| Tool results | `is_error: false`, which is the default | Moved text added at the end | Any other difference |
| Output schema | JSON key order | | Any other difference |
| Images and documents | | | Any difference |
| Cache markers and cache keys | Always | | |
| Delivery fields such as `stream`, `metadata`, `user` | Always | | |
| Settings that change the answer: model, temperature, token limits, tool choice, reasoning | | | Any difference |
| Any other field | | `unknown` | |
| Conversation | | | A request lost or sent twice, or earlier turns that changed only after the tool |

`enum` and `required` are treated as sets, as JSON Schema defines them. A model can still react to their order.

## What it cannot promise

The same content does not guarantee the same answer. Models react to order, and to where text sits. A clock moved to the user message has the same words with less authority. That is why it is `review`, not safe.

## Check any tool

```bash
ctxcache test --save before.jsonl -- python app.py
ctxcache test --save after.jsonl  -- python app_with_caching_tool.py
ctxcache verify before.jsonl after.jsonl
```

If the app puts the current time in its prompt, the two recordings hold two times. `verify` then reports `review` and says that only times or IDs differ. A tool that sends an old time looks the same, so fix the clock in your app if you need to rule that out.

## Privacy

- Everything runs on your machine. Nothing is sent anywhere.
- Output has locations, counts, and hashes. `--show-text` adds up to 60 characters of the text that changed.
- `--save` is the one option that writes full prompts to disk, to the file you name. Delete it when you are done.

## Tests

- `tests/test_integrity.py` plants more than 20 kinds of damage, one at a time, and requires each to be caught.
- 2,292 requests from the benchmark lab, sent through ctxcache, were judged with no unsafe and no unknown result.
- In the conformance run the judge caught ctxcache 0.4.6 losing system text (PCC-046).
