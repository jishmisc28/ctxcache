# Questions

Answers use the receipts on main. Unknown means the experiment has not been run.

## Who pays

Engineers with a long system prompt, tools, and many turns. Unknown which of them have a bill large enough to notice. The experiment is interviews, not another benchmark.

## How they notice today

Usually they do not. A dropped `cached_tokens` count has no cause attached. That is the gap `explain` is for. Not built yet.

## Cost, latency, or rate limits

The receipts we have are dollars and token counts. Time to first token was not recorded. Unknown which one a buyer cares about more.

## What survives a provider adding automatic caching

Break diagnosis, a CI check that the prefix changed, and a normalizer for usage fields. Turning caching on does not survive. The Sonnet marker rerun already showed a subscription CLI turning caching on by itself.

## What each mode changes

`observe` sends the request unchanged. `safe` may restore tool order, add one Anthropic `cache_control` on the system block, and set an OpenAI `prompt_cache_key` only when `session_id` is passed. `optimize` may also move a timestamp out of the system text. A rendered diff of a live HTTP body is not in the repo yet.

## Overhead

`tests/test_perf.py` checks p50 under 2 ms and p99 under 5 ms at about 50,000 tokens, GC off. A published p50 and p99 table at 1k, 10k, and 100k is M1.

## What is stored

The ledger stores token counts and cost, not prompt text, unless recording is turned on. Nothing is sent off the machine by the library.

## How to remove it

Stop calling `ctxcache.wrap`. One line.

## Smallest falsifier of "safe enables Anthropic caching"

Two `observe` calls and two `safe` calls, different nonce, through `anthropic.Anthropic()`, HTTP body captured. Pass only if the safe call writes `ephemeral_5m` and the observe call does not. The `claude -p` path cannot do this. No API key is on this machine. Unknown until that session.

## Where users find tools

Unknown as a ranked list. The first three to try after M1, in order: a field guide that is more accurate than the provider docs, a pytest or doctor command that needs no key, and one upstream listing. Not a launch post before that.
