# What we found, 2026-12-24

Method: [LAB_METHODS.md](LAB_METHODS.md). Data: `bench/results/2026-12-24/` and `bench/receipts/`. Open `bench/results/2026-12-24/dashboard.html` to explore it.

## 1. A clock in the system prompt switches caching off, and moving it switches it back on

LIVE, through Claude Code, clock on the first line of a 5,000-token system prompt. Savings are on input cost and include the first call, which always pays to fill the cache.

| Model | Sessions | Setup | Later calls that hit | Input cost saved against provider caching alone | 95% interval |
|---|---:|---|---:|---:|---:|
| Haiku 5.5 | 5 | `safe` | 0 of 15 | 0% | 0% to 0% |
| Haiku 5.5 | 5 | `optimize` | 15 of 15 | 58% | 57% to 58% |
| Haiku 5.5 | 5 | fixed by hand | 15 of 15 | 58% | 58% to 58% |
| Sonnet 5.6 | 3 | `safe` | 0 of 6 | 0% | 0% to 0% |
| Sonnet 5.6 | 3 | `optimize` | 6 of 6 | 49% | 40% to 53% |
| Sonnet 5.6 | 3 | fixed by hand | 6 of 6 | 49% | 40% to 53% |

Three sessions are few, so treat the Sonnet interval as rough.

Two live controls behaved as expected: 0% saved with no clock, and 0% saved with the clock inside an instruction, which ctxcache leaves alone.

## 2. Doing nothing about it can cost more than no caching

SIMULATED, 100 = no caching at all:

| Model | Provider caching, clock on first line | `safe` | `optimize` | Provider caching, stable prompt |
|---|---:|---:|---:|---:|
| Claude Sonnet 5.6 | 123 | 100 | 21 | 21 |
| Claude Haiku 5.5 | 123 | 100 | 25 | 25 |
| GPT-6.2 Sol | 124 | 100 | 21 | 21 |
| GPT-5.5 | 100 | 100 | 38 | 38 |
| Gemini 3.5 Flash, best case | 100 | 100 | 25 | 25 |
| Amazon Nova Pro | 6 | 6 | 27 | 27 |

On Claude and GPT-5.6 and later, every call pays the 25% write charge for an entry nobody reads. ctxcache 0.4.6 made this mistake too: its `safe` mode always added a marker. Version 0.5.0 stops marking text that keeps changing.

## 3. On Amazon Nova the usual advice is wrong

AWS lists cache writes on Nova at $0, less than a read. A prompt that breaks the cache on every call is therefore the cheapest one, as long as it carries a `cachePoint`. In the mixed workload `optimize` costs 44% more than provider caching alone.

The old README said ctxcache saved 75.6% on Nova Pro. Its receipt priced writes at $0.80 per million. At the AWS price, the session without ctxcache cost about a fourteenth of the one with it. The claim is withdrawn, and `safe` is recommended there. Please confirm the $0 price on your own AWS bill, because we have only the price list.

## 4. In mixed traffic the gain is smaller

SIMULATED mix of agents, short questions, RAG, and one-off calls, `optimize` against provider caching alone:

| Model | Input and output cost saved | 95% interval |
|---|---:|---:|
| Claude Sonnet 5.6, Opus 5.6 | 33% | 33% to 34% |
| Claude Haiku 5.5 | 31% | 31% to 32% |
| GPT-6.2 Sol | 34% | 33% to 35% |
| GPT-6 Luna | 32% | 32% to 33% |
| GPT-5.5 | 22% | 21% to 23% |
| Gemini 3.5 Flash, best case | 22% | 20% to 24% |
| Amazon Nova Pro | 44% more expensive | |

The intervals cover only random variation in our workload. They do not cover how different your traffic is. The mix contains clocks because we put them there. If your prompts have none, expect about 0%.

## 5. ctxcache does not beat a careful engineer

For clocks and tool order, `optimize` and the hand fix cost the same on every model. ctxcache is worth using if you want the problem found, kept fixed as prompts change, and measured. It is not worth using for a single stable prompt.

## 6. Waiting time

LOCAL_ENGINE, a 0.5B-parameter model on 4 CPU threads, about 600-token prompts, calls after the first, 5 sessions each:

| Workload | Setup | Prompt reused | Mean time to first token | 95% interval |
|---|---|---:|---:|---:|
| Clock on first line | as written | 4% | 5,530 ms | 5,007 to 6,072 ms |
| Clock on first line | `optimize` | 91% | 486 ms | 412 to 573 ms |
| Clock on first line | fixed by hand | 91% | 452 ms | 366 to 523 ms |
| No clock | as written | 95% | 246 ms | 201 to 292 ms |
| No clock | `optimize` | 95% | 206 ms | 179 to 236 ms |

This shows the mechanism. A slow CPU makes reading the prompt dominate, so the ratio on a provider's hardware will be much smaller. In our live calls, first-token times overlapped between setups, so **we claim no live speed-up**.

## 7. What ctxcache itself costs

LOCAL_TIMING, including ledger and trace writes: 2.3 ms median and 5.6 ms at p99 for `safe` on a 50,000-token request, 5.8 ms and 8.8 ms for `optimize` at 200,000 tokens. Most of it is writing the ledger. Provider calls take hundreds of milliseconds or more.

## 8. Is the simulator believable?

It predicted hit or miss correctly on 235 of 235 live Claude calls (87 hits, 148 misses). It is untested against live OpenAI, Gemini, or Bedrock calls.

## 9. Did answers change?

In 106,960 simulated calls, no text, tool, or instruction was lost, added, or changed, and every ledger entry matched. An earlier full run found 170 calls where history was not stable. That was a real bug, now fixed and tested. A randomized test then found that `optimize` could repeat an old clock value when the newest message was not from the user. That is fixed too, and 1,500 random conversations pass.

LIVE, all setups: 93 of 93 clock questions right, and 137 of 142 rule questions right. All five wrong answers came from Haiku and were spread over setups: 2 with provider caching alone, 1 with `safe`, and 2 with `optimize` on a prompt that `optimize` does not change. We see no sign that moving the clock harms answers, but the sample is too small to rule out a small effect.

## What it cost

235 live calls, 1.56 million input tokens, about 88 cents at API list price, under limits of 40 cents for Haiku and 80 cents for Sonnet. The last Sonnet call was not sent because it could have passed the limit. A separate 8-call pilot cost about 1 cent and is not in the results.

## Still open

1. ctxcache's own markers on a live Anthropic call.
2. Any live OpenAI, Gemini, or Bedrock run of 0.5.0.
3. Real production traffic.
