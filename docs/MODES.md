# What each mode changes

| | `observe` | `safe` (default) | `optimize` |
|---|---|---|---|
| Changes the request | No | Yes | Yes |
| Worst integrity level | `identical` | `normalised` | `review` |
| Can cost more than no ctxcache | No | Yes, about 25% on a call that never repeats | Same |
| Reversible | | Yes. Remove `wrap` | Yes. Remove `wrap` |

## Every change

| Change | Mode | When | Why it is considered safe | Providers | Can it raise cost? | Tests |
|---|---|---|---|---|---|---|
| Add cache markers | `safe` | Claude, Nova, GPT-5.6 and later, and none set by you | Markers never reach the model | Not Gemini or older OpenAI models, which cache by themselves | Yes: a write that nobody reads | `test_optimize_economics`, `test_sdk_wire` |
| Leave markers off | `safe` | A prefix that has just been seen to change | Nothing is added | Same | No | `test_growing_conversation_is_marked_from_the_second_call` |
| Restore tool order | `safe` | The same tools arrive in another order | Same set of tools. Models can still react to order | All | On Nova only | `test_tool_order_is_restored_in_every_tool_shape` |
| Restore JSON key order | `safe` | An equal tool arrives with other key order | Equal JSON | All | On Nova only | `test_request_safety` |
| `prompt_cache_key` | `safe` | You pass `session_id`, OpenAI only | A routing hint | OpenAI | No | `test_sdk_wire` |
| Move a clock or ID line | `optimize` | The line is a short label and a value, holds no instruction, and a hit would save money | Same words, but **out of the system prompt**. Not proven harmless: check your answers | All, except where a hit does not pay | Yes: a miss when the moved value cannot be reused | `test_instructions_stay_in_the_system_prompt`, `test_optimize_economics` |
| Shorten long tool results | `optimize` | Only if you register the `read_offloaded` tool | The model can fetch the full text. It may not | All | It can, if the model fetches it | `test_invariants` |

## Never changed

Instructions, user text, tool descriptions and schemas, tool calls, model, temperature, token limits, and any field ctxcache does not know.

## When something goes wrong

If ctxcache fails while preparing a request, your original request is sent. Unsupported methods pass through unchanged and warn once.
