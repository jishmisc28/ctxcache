# Limits

What this repository does not prove, and what the library does not do.

**ctxcache's own markers have not been proven on a live Anthropic or OpenAI call.** The 2026-12-24 live runs went through Claude Code, which adds its own markers. The markers are checked against the vendors' SDKs with recorded HTTP (`tests/test_sdk_wire.py`) and against the published rules in simulation. `ctxcache lab live --transport anthropic` is ready to test them with a key.

**Fixing the prompt by hand saves the same.** For clocks and tool order, ctxcache matched the hand fix and never beat it. It did better only where our hand-written setup used the default 5-minute marker on text that changed or came back later than that. You can also set those by hand.

**`safe` can cost more than doing nothing.** On Claude and GPT-5.6 a write costs 25% more than plain input. SIMULATED, against sending no markers:

| Traffic | Cost of `safe` |
|---|---:|
| One call that is never repeated | 25% more |
| Calls further apart than the cache's lifetime | 25% more |
| A prompt that changes on every call, over four calls | About 6% more. Hand-set markers cost 25% more |
| A prompt that repeats | Less, from the second call |

ctxcache cannot know on the first call whether a second will come. Use `observe` for one-off jobs.

**On Amazon Nova a cache hit costs more than a miss that is written.** AWS lists writes at $0 and reads at a quarter of the input price. A changing prompt with a `cachePoint` is therefore almost free. Since 0.6.0 `optimize` leaves such prompts alone, and also those on Bedrock models with no known price. `safe` still restores tool order, which can cost more on Nova. Use `observe` there if tools arrive in a changing order.

**`ctxcache test` is a simulation.** It applies published rules to the requests your app sent. It assumes that nothing is evicted early, and estimates tokens as characters divided by four. Google promises no hit at all for Gemini, so a pass there is the best case.

**`ctxcache test` sees only the calls your run makes.** A clock with minute precision can look stable in a two-second run. A tool order that changes between restarts shows only with `--runs`, and sometimes only on a cold machine ([Gemini CLI](REAL_AGENTS.md#the-one-that-hides)).

**Rules that are not modelled yet:** OpenAI's 12-hour lifetime, Nova's limit of 20,000 cached tokens, and the exact breakpoint intervals of OpenAI models before GPT-5.6. See [PROVIDERS.md](PROVIDERS.md).

**`ctxcache doctor` finds few bugs.** On 28 public projects its two high-severity rules gave eight findings, and only one was a true, weak one. A third rule made 9,974 more, and 40 of 40 sampled were false, so it has been deleted. Prefer `ctxcache test`.

**A clock inside an instruction stays where it is.** `optimize` moves a line only when it is a value with a short label. This loses some savings to make sure that no instruction leaves the system prompt. The word list that recognises instructions is English.

**Moving a clock changes what the model reads.** The words are the same, in a different place. In 16 live answers that needed the moved clock, all were right. That is a small sample, on simple questions.

**In an OpenAI tool loop, `optimize` adds the clock to the end of the newest tool result**, labelled `[Runtime Context: ...]`. If your model must see tool output untouched, use `safe`.

**`safe` learns from the traffic it sees.** State is kept per process: several workers each learn on their own.

**Tool-output offloading stores raw text.** If you register the `read_offloaded` tool and use `optimize`, tool results over 2,000 tokens are written in plain text to `~/.ctxcache/blobs` and replaced with a short preview. It is off unless you register that tool.

**The simulator is not a bill.** Its assumptions are in [LAB_METHODS.md](LAB_METHODS.md). It has been checked against live calls for Claude only.

**Observe is checked on the dict passed into the client method.** `tests/test_observe_wire.py` fails if `mode="observe"` adds a field, including `prompt_cache_key`, on an OpenAI-shaped client, an Anthropic-shaped client, a Gemini-shaped client, or Bedrock Converse. Nested message objects stay the same object. `session_id` is removed before the client sees the call. OpenAI, Anthropic, and Gemini SDKs serialize that dict later; those later bytes are not compared. Bedrock Converse builds the JSON in `src/ctxcache/bedrock_converse.py`, and the same test compares that body. A key outside `system`, `messages`, `inferenceConfig`, and `toolConfig` is not in that JSON.

**OpenAI and Anthropic keys are not assumed.** Live rows that exist are in `docs/BENCH.md`. Models that returned no cache field, or that were not called, are not a savings result.

**The Claude prices in the README were taken while Claude Code set `cache_control`.** `safe` and `optimize` write that marker on the system block inside this process. On Sonnet, through `claude -p`, the marker was on the dict and absent from the CLI command. The API recorded `ephemeral_5m_input_tokens` 0 and a 1-hour write. Both calls read 2,806 tokens from a cache that was already warm. Receipt: `bench/live/2026-12-01-sonnet-marker.json`. That read is not this library's marker.

**The 0.00 MAE is a fit to traces this repo generated.** `docs/REPORT.md` records that error on held-out simulator sessions. It does not forecast a production bill.

**Optimize can move text.** In optimize mode a timestamp or other volatile string can leave the system prefix and land on the user turn. Safe mode does not do that. The move is a layout change, recorded as an action, not a claim that the model saw the same bytes.
