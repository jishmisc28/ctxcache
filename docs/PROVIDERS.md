# Provider rules

Built by `python scripts/build_provider_docs.py` from `src/ctxcache/data/capabilities.toml` and `providers.toml`. Edit those, not this page. `ctxcache providers` prints the same rules.

| Confidence | Meaning |
|---|---|
| documented | Read in the provider's own docs on the date shown |
| measured | Also seen in this project's live receipts |
| assumed | Not documented. The simulator needs a value, so it uses this one |

A model that is not in the table is reported as unknown. ctxcache does not guess from a model's name.

## Anthropic

| Topic | Value | Detail | Confidence | Checked |
|---|---|---|---|---|
| activation | explicit | Nothing is cached without cache_control on a block, or the automatic top-level cache_control. | documented | [2026-12-25](https://platform.claude.com/docs/en/build-with-claude/prompt-caching) |
| max markers | 4 | A request with more is refused. | documented | [2026-12-25](https://platform.claude.com/docs/en/build-with-claude/prompt-caching) |
| lookback blocks | 20 | Each marker checks at most 20 block positions, itself included. | documented | [2026-12-25](https://platform.claude.com/docs/en/build-with-claude/prompt-caching) |
| lifetime seconds | 300 | Five minutes, refreshed on use. ttl 1h gives one hour at twice the input price. One-hour markers come before five-minute ones. | documented | [2026-12-25](https://platform.claude.com/docs/en/build-with-claude/prompt-caching) |
| below minimum | ignored | The marker is ignored with no error. Minimums run from 512 to 4,096 tokens by model. | documented | [2026-12-25](https://platform.claude.com/docs/en/build-with-claude/prompt-caching) |
| usage fields | input_tokens excludes cached tokens | Add cache_read_input_tokens and cache_creation_input_tokens. The write split by lifetime is in cache_creation. | measured | [2026-12-25](https://platform.claude.com/docs/en/build-with-claude/prompt-caching) |

Prices from [platform.claude.com](https://platform.claude.com/docs/en/build-with-claude/prompt-caching), read 2026-12-08 unless the data file says otherwise. Read and write are multiples of the input price.

| Model | Minimum tokens | Input, USD per million | Read | Write |
|---|---:|---:|---:|---:|
| `claude-fable-5` | 512 | 10 | 0.1 | 1.25 |
| `claude-fable-5-1` | 512 | 10 | 0.025 | 1.25 |
| `claude-fable-5-2` | 512 | 8 | 0.025 | 1.25 |
| `claude-haiku-4-5` | 4,096 | 1 | 0.1 | 1.25 |
| `claude-haiku-5-5` | 512 | 0.1 | 0.1 | 1.25 |
| `claude-opus-4-5` | 4,096 | 5 | 0.1 | 1.25 |
| `claude-opus-4-6` | 4,096 | 5 | 0.1 | 1.25 |
| `claude-opus-4-7` | 2,048 | 5 | 0.1 | 1.25 |
| `claude-opus-4-8` | 1,024 | 5 | 0.1 | 1.25 |
| `claude-opus-5` | 512 | 5 | 0.1 | 1.25 |
| `claude-opus-5-5` | 512 | 4 | 0.05 | 1.25 |
| `claude-opus-5-6` | 512 | 4 | 0.05 | 1.25 |
| `claude-sonnet-4-5` | 1,024 | 3 | 0.1 | 1.25 |
| `claude-sonnet-4-6` | 1,024 | 3 | 0.1 | 1.25 |
| `claude-sonnet-5` | 1,024 | 2 | 0.1 | 1.25 |
| `claude-sonnet-5-5` | 512 | 2 | 0.05 | 1.25 |
| `claude-sonnet-5-6` | 512 | 2 | 0.05 | 1.25 |

## OpenAI

| Topic | Value | Detail | Confidence | Checked |
|---|---|---|---|---|
| activation | automatic | From GPT-5.6 also explicit prompt_cache_breakpoint blocks. Explicit-only mode with no breakpoint caches nothing. | documented | [2026-12-25](https://developers.openai.com/api/docs/guides/prompt-caching) |
| max markers | 4 | Four cache writes per request from GPT-5.6. In implicit mode the automatic breakpoint uses one. | documented | [2026-12-25](https://developers.openai.com/api/docs/guides/prompt-caching) |
| instructions placement | after input from GPT-6.2 | Top-level instructions are appended after input on GPT-6.2 and later and billed as plain input on every call. A developer message at the start of input is cached. | documented | [2026-12-25](https://developers.openai.com/api/docs/guides/prompt-caching) |
| lifetime seconds | 1800 | From GPT-5.6 at least 30 minutes, with writes at 1.25 times input. ttl 12h costs 2.5 times input; the simulator does not model it yet. | documented | [2026-12-25](https://developers.openai.com/api/docs/guides/prompt-caching) |
| breakpoint interval | 2048 | GPT-5.5 and earlier models place breakpoints at intervals that differ by model. The simulator uses 2,048 for GPT-5.5 and 128 for the others. | assumed | [2026-12-24](https://developers.openai.com/api/docs/guides/prompt-caching) |
| usage fields | input tokens include cached tokens | cached_tokens is a part of the total. Adding it again counts it twice. | documented | [2026-12-25](https://developers.openai.com/api/docs/guides/prompt-caching) |

Prices from [openai.com](https://openai.com/api/pricing/), read 2026-12-08 unless the data file says otherwise. Read and write are multiples of the input price.

| Model | Minimum tokens | Input, USD per million | Read | Write |
|---|---:|---:|---:|---:|
| `gpt-4.1` | 1,024 | 2 | 0.25 | 1 |
| `gpt-4o` | 1,024 | 2.5 | 0.5 | 1 |
| `gpt-4o-mini` | 1,024 | 0.15 | 0.5 | 1 |
| `gpt-5.1` | 1,024 | 1.25 | 0.1 | 1 |
| `gpt-5.2` | 1,024 | 1.75 | 0.1 | 1 |
| `gpt-5.4` | 1,024 | 2.5 | 0.1 | 1 |
| `gpt-5.4-mini` | 1,024 | 0.75 | 0.1 | 1 |
| `gpt-5.4-nano` | 1,024 | 0.2 | 0.1 | 1 |
| `gpt-5.5` | 1,024 | 5 | 0.1 | 1 |
| `gpt-5.6-luna` | 1,024 | 0.2 | 0.1 | 1.25 |
| `gpt-5.6-sol` | 1,024 | 5 | 0.1 | 1.25 |
| `gpt-5.6-terra` | 1,024 | 2 | 0.1 | 1.25 |
| `gpt-6-astra` | 1,024 | 10 | 0.1 | 1.25 |
| `gpt-6-luna` | 1,024 | 0.1 | 0.1 | 1.25 |
| `gpt-6-sol` | 1,024 | 2 | 0.1 | 1.25 |
| `gpt-6.1-sol` | 1,024 | 2 | 0.05 | 1.25 |
| `gpt-6.1-terra` | 1,024 | 1 | 0.05 | 1.25 |
| `gpt-6.2-astra` | 1,024 | 8 | 0.05 | 1.25 |
| `gpt-6.2-sol` | 1,024 | 2 | 0.05 | 1.25 |
| `gpt-6.3-astra` | 1,024 | 8 | 0.05 | 1.25 |

## Google Gemini

| Topic | Value | Detail | Confidence | Checked |
|---|---|---|---|---|
| activation | implicit | On by default from Gemini 2.5. Opportunistic: Google promises no hit. Gemini 4 has implicit caching only. | documented | [2026-12-25](https://ai.google.dev/gemini-api/docs/caching) |
| price change | 2027-01-12 | From this day cache writes on Gemini 4 cost 1.25 times input. The price table still has the rate valid today. | documented | [2026-12-25](https://ai.google.dev/gemini-api/docs/caching) |
| lifetime seconds | 3600 | Google gives no guaranteed lifetime, only best effort up to 24 hours. The simulator uses one hour and always hits, which is the best case. | assumed | [2026-12-25](https://ai.google.dev/gemini-api/docs/caching) |
| usage fields | prompt tokens include cached tokens | cachedContentTokenCount is a part of promptTokenCount. | documented | [2026-12-25](https://ai.google.dev/gemini-api/docs/caching) |

Prices from [ai.google.dev](https://ai.google.dev/gemini-api/docs/pricing), read 2026-12-08 unless the data file says otherwise. Read and write are multiples of the input price.

| Model | Minimum tokens | Input, USD per million | Read | Write |
|---|---:|---:|---:|---:|
| `gemini-2.5-flash` | 2,048 | 0.3 | 0.1 | 1 |
| `gemini-2.5-flash-lite` | 2,048 | 0.1 | 0.1 | 1 |
| `gemini-3.5-flash` | 4,096 | 1.5 | 0.1 | 1 |
| `gemini-3.8-flash` | 4,096 | 1.5 | 0.1 | 1 |
| `gemini-4-carbon` | 4,096 | 4 | 0.05 | 1 |
| `gemini-4-hydrogen` | 4,096 | 1.5 | 0.05 | 1 |
| `gemini-4-neon` | 4,096 | 3 | 0.05 | 1 |
| `gemini-helium` | 4,096 | 1.5 | 0.05 | 1 |

## Amazon Bedrock

| Topic | Value | Detail | Confidence | Checked |
|---|---|---|---|---|
| activation | explicit | cachePoint blocks on Converse. On OpenAI models Converse does not support explicit caching. Nova also caches implicitly for latency, and does not report it. | documented | [2026-12-25](https://docs.aws.amazon.com/bedrock/latest/userguide/prompt-caching.html) |
| max markers | 4 | Four checkpoints for Claude and Nova. | documented | [2026-12-25](https://docs.aws.amazon.com/bedrock/latest/userguide/prompt-caching.html) |
| marker fields | system and messages on Nova | Claude also accepts a checkpoint in tools. Nova does not. | documented | [2026-12-25](https://docs.aws.amazon.com/bedrock/latest/userguide/prompt-caching.html) |
| maximum tokens | 20000 | Nova caches at most 20,000 tokens. The simulator does not model this limit yet. | documented | [2026-12-25](https://docs.aws.amazon.com/bedrock/latest/userguide/prompt-caching.html) |
| lookback blocks | 20 | About 20 content blocks before a checkpoint, described for Claude. The simulator uses it for every Bedrock model. | assumed | [2026-12-25](https://docs.aws.amazon.com/bedrock/latest/userguide/prompt-caching.html) |
| usage fields | inputTokens excludes cached tokens | Add cacheReadInputTokens and cacheWriteInputTokens. | measured | [2026-12-25](https://docs.aws.amazon.com/bedrock/latest/userguide/prompt-caching.html) |

Prices from [pricing.us-east-1.amazonaws.com](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonBedrock/20261111013037/us-east-1/index.json), read 2026-11-11 unless the data file says otherwise. Read and write are multiples of the input price.

| Model | Minimum tokens | Input, USD per million | Read | Write |
|---|---:|---:|---:|---:|
| `amazon.nova-lite-v1:0` | 1,024 | 0.06 | 0.25 | 0 |
| `amazon.nova-micro-v1:0` | 1,024 | 0.035 | 0.25 | 0 |
| `amazon.nova-pro-v1:0` | 1,024 | 0.8 | 0.25 | 0 |
| `global.moonshotai.kimi-k3` | 1,024 | 3 | 0.1 | 1.25 |
| `moonshotai.kimi-k3` | 1,024 | 3.3 | 0.1 | 1.25 |
| `openai.gpt-oss-120b-1:0` | 1,024 | 0.15 | 1 | 1 |
| `us.moonshotai.kimi-k3` | 1,024 | 3.3 | 0.1 | 1.25 |
| `us.xai.grok-4.6` | 1,024 | 2.2 | 0.25 | 1 |
| `us.xai.grok-4.7` | 1,024 | 2.2 | 0.25 | 1 |
| `xai.grok-4.6` | 1,024 | 2.2 | 0.25 | 1 |
| `xai.grok-4.7` | 1,024 | 2.2 | 0.25 | 1 |
