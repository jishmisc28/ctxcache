# Limits

What this repository does not prove.

**Observe is checked on the dict passed into the client method.** `tests/test_observe_wire.py` fails if `mode="observe"` adds a field, including `prompt_cache_key`, on an OpenAI-shaped client, an Anthropic-shaped client, a Gemini-shaped client, or Bedrock Converse. Nested message objects stay the same object. `session_id` is removed before the client sees the call. OpenAI, Anthropic, and Gemini SDKs serialize that dict later; those later bytes are not compared. Bedrock Converse builds the JSON in `src/ctxcache/bedrock_converse.py`, and the same test compares that body. A key outside `system`, `messages`, `inferenceConfig`, and `toolConfig` is not in that JSON.

**OpenAI and Anthropic keys are not assumed.** Live rows that exist are in `docs/BENCH.md`. Models that returned no cache field, or that were not called, are not a savings result.

**The Claude prices in the README were taken while Claude Code set `cache_control`.** `safe` and `optimize` write that marker on the system block inside this process. On Sonnet, through `claude -p`, the marker was on the dict and absent from the CLI command. The API recorded `ephemeral_5m_input_tokens` 0 and a 1-hour write. Both calls read 2,806 tokens from a cache that was already warm. Receipt: `bench/live/2026-12-01-sonnet-marker.json`. That read is not this library's marker.

**The 0.00 MAE is a fit to traces this repo generated.** `docs/REPORT.md` records that error on held-out simulator sessions. It does not forecast a production bill.

**Optimize can move text.** In optimize mode a timestamp or other volatile string can leave the system prefix and land on the user turn. Safe mode does not do that. The move is a layout change, recorded as an action, not a claim that the model saw the same bytes.
