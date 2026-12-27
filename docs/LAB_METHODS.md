# How the benchmark works

## Four kinds of evidence, never mixed

| Label | What it is | What it can show |
|---|---|---|
| LIVE | Usage reported by a provider for a real call | Real hits, real cost, real answers |
| SIMULATED | The real ctxcache code talking to a model of the provider's published cache rules | Many workloads and models, at list price |
| LOCAL_ENGINE | A small open model in llama.cpp with a real prefix cache | Real waiting time, on one machine |
| LOCAL_TIMING | ctxcache on its own, no network | The time ctxcache adds |

Every row carries its label. Other people's published numbers appear only in [COMPARISON.md](COMPARISON.md).

## Setups compared

| Setup | Meaning |
|---|---|
| `plain` | The application with no cache settings |
| `native` | The provider's documented caching, set up by hand |
| `observe`, `safe`, `optimize` | ctxcache around `plain` |
| `native+optimize` | ctxcache around an application that already caches |
| `hand_fixed` | Documented caching, with the clock and tool order fixed by hand |

`native` is the fair baseline. `plain` flatters any caching tool on models that need markers.

## Workloads

17 workloads, each with its expected result written in `src/ctxcache/lab/workloads.py`. They cover fixed prompts, clocks in three places, request IDs, shuffled and growing tool lists, 15-turn agents, a 60,000-token context, document questions, RAG, and a realistic mix. Six are there because ctxcache should not help much: a stable prompt, a prompt below the minimum, a single call, long gaps, changing RAG text, and a clock inside an instruction.

## Statistics

- Order is shuffled with a fixed seed.
- Intervals are 95% bootstrap intervals over sessions. Calls in one session share a cache, so they are not independent.
- Setups are compared in pairs with the same prompts. If the limit stops a session early, only calls that both setups made are compared.
- Failed and unsent calls stay in the receipts and are counted.

## Correctness checks on every simulated call

A separate checker that shares no code with the transforms compares what the application sent with what the provider would receive. No word may be lost or added beyond the runtime note, the safety rule must still be in the system prompt, the tools must be the same set, and earlier turns must stay the same. Each call's ledger entry must match the simulated bill exactly. `ctxcache lab run` exits with an error if any check fails.

## Live calls

Each session starts with its own ID, so no session can read another's cache. Half the questions ask for the current time and half test a rule in the system prompt. Before each call the worst-case cost is reserved, and the run stops if it could pass the limit. The receipt holds token counts, times, cost, the answer, and a hash of the request.

## Known weaknesses

- Simulated tokens are estimated from characters. Shares and ratios are more reliable than absolute cost.
- The simulator assumes no early eviction and one machine. Gemini's implicit caching is modelled as the best case, so real hit rates will be lower.
- The mixed workload is our guess at realistic traffic. Your mix will differ.
- Claude Code adds its own text and markers to live calls.
- First-token times from live calls vary too much at this sample size to claim a speed-up.
