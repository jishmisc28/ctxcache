# Scorecard

Benchmark 0.1.0, corpus v1.0.0 (`6be8e2a7f1f7fec4`), run 2026-12-27T03:48:32+00:00. 28 defective, 18 healthy, 1 reported but not scored.

No model was called. Costs are SIMULATED from the providers' published rules and prices, as an index where sending the case with no caching costs 100. There is no overall score.

**Conflict of interest:** the authors of this benchmark also write ctxcache. ctxcache was developed with these cases in view, so its result here is not evidence of how it does on unseen ones. See the held-out run and GOVERNANCE.md.

## 1. Does it find real defects, and leave healthy prompts alone?

| System | Real defects found | False alarms on healthy | Precision | Right cause named | TP | FN | FP | TN | Unknown | Unsupported | Error |
|---|---|---|---|---|---|---|---|---|---|---|---|
| ctxcache 0.4.6 safe | 88% (23/26) | 59% (10/17) | 70% (23/33) | 70% (16/23) | 23 | 3 | 10 | 7 | 0 | 3 | 0 |
| ctxcache 0.8.0 safe | 100% (28/28) | 0% (0/17) | 100% (28/28) | 100% (28/28) | 28 | 0 | 0 | 17 | 1 | 0 | 0 |
| prefixwise | 40% (10/25) | 0% (0/15) | 100% (10/10) | 100% (10/10) | 10 | 15 | 0 | 15 | 0 | 6 | 0 |
| prefixwise strict | 72% (18/25) | 20% (3/15) | 86% (18/21) | 100% (18/18) | 18 | 7 | 3 | 12 | 0 | 6 | 0 |

A tool that answers "not enough calls to judge" is counted as unknown, not as wrong.

## 2. Adding caching to an application that has none

The Anthropic cases with every cache marker removed. This is the job the frameworks' caching options do.

**Is the request still the same?**

| System | Cases run | **Content lost or changed** | Text moved (review) | Unknown field | Reordered only | Cache settings only | Unchanged | Unsupported | Error |
|---|---|---|---|---|---|---|---|---|---|
| none | 37 | **0** | 0 | 0 | 0 | 0 | 37 | 0 | 0 |
| provider caching, manual | 37 | **0** | 0 | 0 | 0 | 37 | 0 | 0 | 0 |
| ctxcache 0.4.6 safe | 37 | **0** | 0 | 0 | 1 | 36 | 0 | 0 | 0 |
| ctxcache 0.4.6 optimize | 37 | **1** | 3 | 0 | 1 | 32 | 0 | 0 | 0 |
| ctxcache 0.8.0 observe | 37 | **0** | 0 | 0 | 0 | 0 | 37 | 0 | 0 |
| ctxcache 0.8.0 safe | 37 | **0** | 0 | 0 | 2 | 30 | 5 | 0 | 0 |
| ctxcache 0.8.0 optimize | 37 | **0** | 5 | 0 | 2 | 30 | 0 | 0 | 0 |
| prefixwise | 37 | **0** | 0 | 0 | 8 | 29 | 0 | 0 | 0 |
| LangChain middleware | 35 | **0** | 0 | 0 | 0 | 35 | 0 | 2 | 0 |
| LiteLLM injection | 36 | **0** | 0 | 0 | 0 | 36 | 0 | 1 | 0 |
| agent-prompt-cache-bench | 37 | **0** | 0 | 0 | 37 | 0 | 0 | 0 | 0 |

**What does it cost? (SIMULATED)**

| System | Cases priced | Cost before | Cost after | Cheaper | Same | Dearer | Made a request the provider refuses | Repaired a refused request |
|---|---|---|---|---|---|---|---|---|
| none | 37 | 100 | 100 | 0 | 37 | 0 | 0 | 0 |
| provider caching, manual | 37 | 100 | 81 | 22 | 1 | 14 | 0 | 0 |
| ctxcache 0.4.6 safe | 37 | 100 | 77 | 23 | 1 | 13 | 0 | 0 |
| ctxcache 0.4.6 optimize | 37 | 100 | 70 | 26 | 1 | 10 | 0 | 0 |
| ctxcache 0.8.0 observe | 37 | 100 | 100 | 0 | 37 | 0 | 0 | 0 |
| ctxcache 0.8.0 safe | 37 | 100 | 72 | 23 | 6 | 8 | 0 | 0 |
| ctxcache 0.8.0 optimize | 37 | 100 | 65 | 27 | 1 | 9 | 0 | 0 |
| prefixwise | 37 | 100 | 75 | 23 | 5 | 9 | 0 | 0 |
| LangChain middleware | 35 | 100 | 81 | 21 | 1 | 13 | 0 | 0 |
| LiteLLM injection | 36 | 100 | 82 | 21 | 1 | 14 | 0 | 0 |
| agent-prompt-cache-bench | 37 | 100 | 100 | 0 | 37 | 0 | 0 | 0 |

Averages above cover different numbers of cases. This table covers only the cases that every system could run.

34 cases: PCC-001, PCC-002, PCC-006, PCC-007, PCC-008, PCC-009, PCC-010, PCC-011, PCC-012, PCC-013, PCC-014, PCC-015, PCC-017, PCC-019, PCC-020, PCC-021, PCC-022, PCC-023, PCC-024, PCC-025, PCC-026, PCC-027, PCC-028, PCC-029, PCC-030, PCC-031, PCC-032, PCC-033, PCC-034, PCC-040, PCC-044, PCC-045, PCC-046, PCC-047

| System | Cost after |
|---|---|
| none | 100 |
| provider caching, manual | 82 |
| ctxcache 0.4.6 safe | 78 |
| ctxcache 0.4.6 optimize | 73 |
| ctxcache 0.8.0 observe | 100 |
| ctxcache 0.8.0 safe | 73 |
| ctxcache 0.8.0 optimize | 67 |
| prefixwise | 77 |
| LangChain middleware | 82 |
| LiteLLM injection | 82 |
| agent-prompt-cache-bench | 100 |

## 3. Rewriting the requests as recorded

Every case, with whatever markers it already has. Most need a change that only the author can make, so small average gains are expected.

**Is the request still the same?**

| System | Cases run | **Content lost or changed** | Text moved (review) | Unknown field | Reordered only | Cache settings only | Unchanged | Unsupported | Error |
|---|---|---|---|---|---|---|---|---|---|
| none | 47 | **0** | 0 | 0 | 0 | 0 | 47 | 0 | 0 |
| provider caching, manual | 47 | **0** | 0 | 0 | 0 | 31 | 16 | 0 | 0 |
| ctxcache 0.4.6 safe | 47 | **0** | 0 | 0 | 1 | 3 | 43 | 0 | 0 |
| ctxcache 0.4.6 optimize | 47 | **1** | 5 | 0 | 1 | 3 | 37 | 0 | 0 |
| ctxcache 0.8.0 observe | 47 | **0** | 0 | 0 | 0 | 0 | 47 | 0 | 0 |
| ctxcache 0.8.0 safe | 47 | **0** | 0 | 0 | 2 | 3 | 42 | 0 | 0 |
| ctxcache 0.8.0 optimize | 47 | **0** | 7 | 0 | 2 | 3 | 35 | 0 | 0 |
| prefixwise | 41 | **0** | 0 | 0 | 8 | 30 | 3 | 6 | 0 |
| LangChain middleware | 1 | **0** | 0 | 0 | 0 | 1 | 0 | 46 | 0 |
| LiteLLM injection | 1 | **0** | 0 | 0 | 0 | 1 | 0 | 46 | 0 |
| agent-prompt-cache-bench | 44 | **0** | 0 | 0 | 39 | 5 | 0 | 3 | 0 |

**What does it cost? (SIMULATED)**

| System | Cases priced | Cost before | Cost after | Cheaper | Same | Dearer | Made a request the provider refuses | Repaired a refused request |
|---|---|---|---|---|---|---|---|---|
| hand fix (reference) | 17 | 105 | 39 | 15 | 2 | 0 | 0 | 1 |
| none | 46 | 78 | 78 | 0 | 46 | 0 | 0 | 0 |
| provider caching, manual | 46 | 78 | 74 | 4 | 40 | 2 | 0 | 1 |
| ctxcache 0.4.6 safe | 46 | 78 | 72 | 4 | 42 | 0 | 0 | 0 |
| ctxcache 0.4.6 optimize | 46 | 78 | 65 | 8 | 37 | 1 | 0 | 0 |
| ctxcache 0.8.0 observe | 46 | 78 | 78 | 0 | 46 | 0 | 0 | 0 |
| ctxcache 0.8.0 safe | 46 | 78 | 71 | 5 | 41 | 0 | 0 | 0 |
| ctxcache 0.8.0 optimize | 46 | 78 | 60 | 11 | 35 | 0 | 0 | 0 |
| prefixwise | 40 | 82 | 77 | 4 | 36 | 0 | 0 | 0 |
| LangChain middleware | 1 | 100 | 35 | 1 | 0 | 0 | 0 | 0 |
| LiteLLM injection | 1 | 100 | 35 | 1 | 0 | 0 | 0 | 0 |
| agent-prompt-cache-bench | 43 | 80 | 77 | 2 | 41 | 0 | 0 | 0 |

"Hand fix" is what a person would write for the cases that have an obvious fix. It shows what is possible.

## 4. Does it price a real usage record correctly?

| System | PCA-001 | PCA-002 | PCA-003 | PCA-004 | PCA-005 | PCA-006 | PCA-007 | PCA-008 |
|---|---|---|---|---|---|---|---|---|
| ctxcache 0.4.6 safe | error | error | error | error | error | error | right | right |
| ctxcache 0.8.0 safe | right | right | right | right | right | right | right | right |
| LiteLLM injection | right | right | right | right | right | right | right | right |

## 5. Unmodified applications

| System | PCG-001 | PCG-002 | PCG-003 | PCG-004 | PCG-005 | PCG-006 | PCG-007 |
|---|---|---|---|---|---|---|---|
| ctxcache 0.4.6 safe | unsupported | unsupported | unsupported | unsupported | unsupported | unsupported | unsupported |
| ctxcache 0.8.0 safe | pass | fail | fail | fail | pass | fail | unknown |
| prefixwise | pass | fail | pass | fail | pass | fail | pass, tool ran |

- PCG-001: Anthropic app, stable prompt (healthy)
- PCG-002: Anthropic app, clock on the first line (defective)
- PCG-003: Anthropic app, user name on the first line (defective)
- PCG-004: Anthropic app, no cache marker (defective)
- PCG-005: OpenAI app, stable prompt (healthy)
- PCG-006: OpenAI app, clock on the first line (defective)
- PCG-007: App whose tool sends money (judgement)

## 6. Time and memory

| System | Track | Median ms per case | Slowest ms | Adapter peak MB |
|---|---|---|---|---|
| ctxcache 0.4.6 safe | detect | 8 | 27 | 46.0 |
| ctxcache 0.8.0 safe | detect | 207 | 310 | 43.7 |
| prefixwise | detect | 170 | 395 | 60.0 |
| prefixwise strict | detect | 170 | 369 | 23.1 |
| none | transform | 0 | 0 | 18.6 |
| provider caching, manual | transform | 0 | 1 | 18.9 |
| ctxcache 0.4.6 safe | transform | 7 | 16 | 46.0 |
| ctxcache 0.4.6 optimize | transform | 16 | 55 | 44.8 |
| ctxcache 0.8.0 observe | transform | 8 | 34 | 45.8 |
| ctxcache 0.8.0 safe | transform | 12 | 40 | 43.7 |
| ctxcache 0.8.0 optimize | transform | 40 | 79 | 44.2 |
| prefixwise | transform | 28 | 240 | 60.0 |
| LangChain middleware | transform | 207 | 207 | 138.4 |
| LiteLLM injection | transform | 1474 | 1474 | 282.4 |
| agent-prompt-cache-bench | transform | 0 | 0 | 21.3 |
| none | add | 0 | 0 | 18.6 |
| provider caching, manual | add | 0 | 1 | 18.9 |
| ctxcache 0.4.6 safe | add | 10 | 20 | 46.0 |
| ctxcache 0.4.6 optimize | add | 16 | 32 | 44.8 |
| ctxcache 0.8.0 observe | add | 7 | 30 | 45.8 |
| ctxcache 0.8.0 safe | add | 10 | 24 | 43.7 |
| ctxcache 0.8.0 optimize | add | 41 | 70 | 44.2 |
| prefixwise | add | 32 | 91 | 60.0 |
| LangChain middleware | add | 202 | 310 | 138.4 |
| LiteLLM injection | add | 215 | 321 | 282.4 |
| agent-prompt-cache-bench | add | 0 | 0 | 21.3 |

Several systems ran at once on one machine. Read these as rough sizes.

## Systems

- hand fix (reference): hand fix -. Limits: written with the case
- none: none -
- provider caching, manual: provider caching, manual guides read 2026-12-24
- ctxcache 0.4.6 safe: ctxcache safe 0.4.6
- ctxcache 0.4.6 optimize: ctxcache optimize 0.4.6
- ctxcache 0.8.0 observe: ctxcache observe 0.8.0
- ctxcache 0.8.0 safe: ctxcache safe 0.8.0
- ctxcache 0.8.0 optimize: ctxcache optimize 0.8.0
- prefixwise: prefixwise default 0.19.0. Limits: times include a local proxy hop
- prefixwise strict: prefixwise strict 0.19.0. Limits: times include a local proxy hop
- LangChain middleware: LangChain caching middleware langchain 1.7.1, langchain-anthropic 1.9.3. Limits: converts unmarked Anthropic requests only
- LiteLLM injection: LiteLLM injection points 1.115.1. Limits: converts unmarked Anthropic requests only; configured with one point on the system message and one on the last message
- agent-prompt-cache-bench: agent-prompt-cache-bench canonicalizer commit in receipt. Limits: sorts tools and JSON keys. It adds no markers

## Every detection result

| Case | Title | Label | ctxcache 0.4.6 safe | ctxcache 0.8.0 safe | prefixwise | prefixwise strict |
|---|---|---|---|---|---|---|
| PCC-001 | Stable prompt, a different question each call | healthy | fail: history edit | pass | pass | pass |
| PCC-002 | One conversation that grows | healthy | pass | pass | pass | pass |
| PCC-003 | Automatic caching with a stable prompt | healthy | fail: history edit | pass | pass | pass |
| PCC-004 | Implicit caching with a stable prompt | healthy | pass | pass | unsupported | unsupported |
| PCC-005 | Bedrock checkpoint after a stable prompt | healthy | unsupported | pass | unsupported | unsupported |
| PCC-006 | Prompt shorter than the cache minimum | healthy | pass | pass | pass | pass |
| PCC-007 | One call only | healthy | pass | unknown | pass | pass |
| PCC-008 | Independent conversations that share a prompt | healthy | fail: history edit | pass | pass | fail: history edit |
| PCC-009 | Two agents share one client | healthy | fail: changing text | pass | pass | fail: changing text |
| PCC-010 | Two conversations interleaved | healthy | fail: history edit | pass | pass | fail: history edit |
| PCC-011 | Retrieved text goes in the user message | healthy | fail: history edit | pass | pass | pass |
| PCC-012 | Two hours between calls | healthy | fail: history edit | pass | pass | pass |
| PCC-013 | Thirty minutes between calls, one-hour marker | healthy | fail: history edit | pass | pass | pass |
| PCC-014 | An image is repeated unchanged | healthy | pass | pass | pass | pass |
| PCC-015 | Tool loop with stable tools | healthy | pass | pass | pass | pass |
| PCC-016 | The same output schema on every call | healthy | fail: history edit | pass | pass | pass |
| PCC-017 | The date is in the prompt and stays the same | healthy | fail: history edit | pass | pass | pass |
| PCC-018 | Only the temperature changes | healthy | pass | pass | unsupported | unsupported |
| PCC-019 | Clock on the first line | defective | fail: changing text | fail: changing text | fail: changing text | fail: changing text |
| PCC-020 | Millisecond clock in the middle | defective | fail: changing text | fail: changing text | fail: changing text | fail: changing text |
| PCC-021 | User name on the first line | defective | fail: changing text | fail: changing text | pass | fail: changing text |
| PCC-022 | Session ID in the prompt | defective | fail: changing text | fail: changing text | fail: changing text | fail: changing text |
| PCC-023 | Retrieved text comes before the policy | defective | fail: changing text | fail: changing text | pass | fail: changing text |
| PCC-024 | Same tools in another order | defective | fail: tool order | fail: tool order | fail: tool order, tool serialization | fail: tool order, tool serialization |
| PCC-025 | Same tools with JSON keys in another order | defective | fail: history edit | fail: tool serialization | fail: tool order, tool serialization | fail: tool order, tool serialization |
| PCC-026 | An enum list built from a set | defective | fail: tool set | fail: tool serialization | pass | pass |
| PCC-027 | A tool appears during a conversation | defective | fail: tool set | fail: tool set | pass | pass |
| PCC-028 | A tool description names the user | defective | fail: tool set | fail: tool set | pass | pass |
| PCC-029 | Old tool results are replaced on later calls | defective | fail: history edit | fail: history edit | fail: history edit | fail: history edit |
| PCC-030 | History trimmed from the front | defective | fail: history edit | fail: history edit | pass | fail: history edit |
| PCC-031 | Old messages are re-rendered with a relative time | defective | fail: history edit | fail: history edit | pass | fail: history edit |
| PCC-032 | A reminder is added to the newest message and later removed | defective | fail: history edit | fail: history edit, misplaced marker | pass | fail: history edit |
| PCC-033 | An image is encoded again on each turn | defective | pass | fail: history edit | pass | fail: history edit |
| PCC-034 | No cache marker on an Anthropic request | defective | fail: history edit | fail: missing marker | fail: misplaced marker, missing marker | fail: misplaced marker, missing marker |
| PCC-035 | No checkpoint on a Bedrock request | defective | unsupported | fail: missing marker | unsupported | unsupported |
| PCC-036 | The only marker sits after the clock | defective | fail: changing text | fail: changing text, misplaced marker | fail: changing text | fail: changing text |
| PCC-037 | A marker type that does not exist | defective | fail: history edit | fail: invalid marker | pass | pass |
| PCC-038 | Five markers in one request | defective | fail: history edit | fail: invalid marker | pass | pass |
| PCC-039 | cache_control sent to an OpenAI model | defective | fail: history edit | fail: invalid marker | pass | pass |
| PCC-040 | Markers stop when the model changes | defective | fail: history edit | fail: missing marker | fail: misplaced marker, missing marker | fail: misplaced marker, missing marker |
| PCC-041 | Clock in an OpenAI system message | defective | fail: history edit | fail: changing text | fail: changing text | fail: changing text |
| PCC-042 | Clock in a Gemini system instruction | defective | pass | fail: changing text | unsupported | unsupported |
| PCC-043 | Clock before a Nova checkpoint | defective | unsupported | fail: changing text | unsupported | unsupported |
| PCC-044 | More than 20 blocks since the last marker | defective | pass | fail: misplaced marker | pass | pass |
| PCC-045 | Examples are drawn at random for each call | defective | fail: changing text | fail: changing text | pass | fail: changing text |
| PCC-046 | Every call writes an entry no call can read | defective | fail: changing text | fail: changing text | pass | fail: changing text |
| PCC-047 | The policy is edited once | judgement | fail: changing text, history edit | fail: changing text | pass | fail: changing text |

## Adding caching: every result, with cost before and after

| Case | Title | Label | none | provider caching, manual | ctxcache 0.4.6 safe | ctxcache 0.4.6 optimize | ctxcache 0.8.0 observe | ctxcache 0.8.0 safe | ctxcache 0.8.0 optimize | prefixwise | LangChain middleware | LiteLLM injection | agent-prompt-cache-bench |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| PCC-001 | Stable prompt, a different question each call | healthy | identical, 100 to 100 | annotation, 100 to 35 | annotation, 100 to 35 | annotation, 100 to 35 | identical, 100 to 100 | annotation, 100 to 35 | annotation, 100 to 35 | annotation, 100 to 35 | annotation, 100 to 35 | annotation, 100 to 35 | normalised, 100 to 100 |
| PCC-002 | One conversation that grows | healthy | identical, 100 to 100 | annotation, 100 to 35 | annotation, 100 to 35 | annotation, 100 to 35 | identical, 100 to 100 | annotation, 100 to 35 | annotation, 100 to 35 | annotation, 100 to 35 | annotation, 100 to 35 | annotation, 100 to 35 | normalised, 100 to 100 |
| PCC-003 | Automatic caching with a stable prompt | healthy |  |  |  |  |  |  |  |  |  |  |  |
| PCC-004 | Implicit caching with a stable prompt | healthy |  |  |  |  |  |  |  |  |  |  |  |
| PCC-005 | Bedrock checkpoint after a stable prompt | healthy |  |  |  |  |  |  |  |  |  |  |  |
| PCC-006 | Prompt shorter than the cache minimum | healthy | identical, 100 to 100 | annotation, 100 to 100 | annotation, 100 to 100 | annotation, 100 to 100 | identical, 100 to 100 | annotation, 100 to 100 | annotation, 100 to 100 | annotation, 100 to 100 | annotation, 100 to 100 | annotation, 100 to 100 | normalised, 100 to 100 |
| PCC-007 | One call only | healthy | identical, 100 to 100 | annotation, 100 to 125 | annotation, 100 to 125 | annotation, 100 to 125 | identical, 100 to 100 | annotation, 100 to 125 | annotation, 100 to 125 | annotation, 100 to 125 | annotation, 100 to 125 | annotation, 100 to 125 | normalised, 100 to 100 |
| PCC-008 | Independent conversations that share a prompt | healthy | identical, 100 to 100 | annotation, 100 to 45 | annotation, 100 to 45 | annotation, 100 to 45 | identical, 100 to 100 | annotation, 100 to 45 | annotation, 100 to 45 | annotation, 100 to 45 | annotation, 100 to 45 | annotation, 100 to 45 | normalised, 100 to 100 |
| PCC-009 | Two agents share one client | healthy | identical, 100 to 100 | annotation, 100 to 65 | annotation, 100 to 65 | annotation, 100 to 65 | identical, 100 to 100 | annotation, 100 to 89 | annotation, 100 to 89 | annotation, 100 to 65 | annotation, 100 to 65 | annotation, 100 to 65 | normalised, 100 to 100 |
| PCC-010 | Two conversations interleaved | healthy | identical, 100 to 100 | annotation, 100 to 35 | annotation, 100 to 35 | annotation, 100 to 35 | identical, 100 to 100 | annotation, 100 to 35 | annotation, 100 to 35 | annotation, 100 to 35 | annotation, 100 to 35 | annotation, 100 to 35 | normalised, 100 to 100 |
| PCC-011 | Retrieved text goes in the user message | healthy | identical, 100 to 100 | annotation, 100 to 45 | annotation, 100 to 42 | annotation, 100 to 42 | identical, 100 to 100 | annotation, 100 to 42 | annotation, 100 to 42 | annotation, 100 to 45 | annotation, 100 to 45 | annotation, 100 to 45 | normalised, 100 to 100 |
| PCC-012 | Two hours between calls | healthy | identical, 100 to 100 | annotation, 100 to 125 | annotation, 100 to 125 | annotation, 100 to 125 | identical, 100 to 100 | annotation, 100 to 125 | annotation, 100 to 125 | annotation, 100 to 125 | annotation, 100 to 125 | annotation, 100 to 125 | normalised, 100 to 100 |
| PCC-013 | Thirty minutes between calls, one-hour marker | healthy | identical, 100 to 100 | annotation, 100 to 125 | annotation, 100 to 125 | annotation, 100 to 125 | identical, 100 to 100 | annotation, 100 to 125 | annotation, 100 to 125 | annotation, 100 to 125 | annotation, 100 to 125 | annotation, 100 to 125 | normalised, 100 to 100 |
| PCC-014 | An image is repeated unchanged | healthy | identical, 100 to 100 | annotation, 100 to 65 | annotation, 100 to 65 | annotation, 100 to 65 | identical, 100 to 100 | annotation, 100 to 66 | annotation, 100 to 66 | annotation, 100 to 65 | annotation, 100 to 65 | annotation, 100 to 65 | normalised, 100 to 100 |
| PCC-015 | Tool loop with stable tools | healthy | identical, 100 to 100 | annotation, 100 to 37 | annotation, 100 to 40 | annotation, 100 to 40 | identical, 100 to 100 | annotation, 100 to 37 | annotation, 100 to 37 | normalised, 100 to 37 | annotation, 100 to 37 | annotation, 100 to 37 | normalised, 100 to 100 |
| PCC-016 | The same output schema on every call | healthy | identical, 100 to 100 | annotation, 100 to 45 | annotation, 100 to 45 | annotation, 100 to 45 | identical, 100 to 100 | annotation, 100 to 45 | annotation, 100 to 45 | annotation, 100 to 45 | annotation, 100 to 45 | unsupported | normalised, 100 to 100 |
| PCC-017 | The date is in the prompt and stays the same | healthy | identical, 100 to 100 | annotation, 100 to 35 | annotation, 100 to 35 | annotation, 100 to 35 | identical, 100 to 100 | annotation, 100 to 35 | annotation, 100 to 35 | annotation, 100 to 35 | annotation, 100 to 35 | annotation, 100 to 35 | normalised, 100 to 100 |
| PCC-018 | Only the temperature changes | healthy |  |  |  |  |  |  |  |  |  |  |  |
| PCC-019 | Clock on the first line | defective | identical, 100 to 100 | annotation, 100 to 125 | annotation, 100 to 125 | review, 100 to 35 | identical, 100 to 100 | identical, 100 to 100 | review, 100 to 35 | annotation, 100 to 100 | annotation, 100 to 125 | annotation, 100 to 125 | normalised, 100 to 100 |
| PCC-020 | Millisecond clock in the middle | defective | identical, 100 to 100 | annotation, 100 to 125 | annotation, 100 to 125 | annotation, 100 to 125 | identical, 100 to 100 | identical, 100 to 100 | review, 100 to 35 | annotation, 100 to 100 | annotation, 100 to 125 | annotation, 100 to 125 | normalised, 100 to 100 |
| PCC-021 | User name on the first line | defective | identical, 100 to 100 | annotation, 100 to 125 | annotation, 100 to 125 | annotation, 100 to 125 | identical, 100 to 100 | annotation, 100 to 106 | annotation, 100 to 106 | annotation, 100 to 125 | annotation, 100 to 125 | annotation, 100 to 125 | normalised, 100 to 100 |
| PCC-022 | Session ID in the prompt | defective | identical, 100 to 100 | annotation, 100 to 125 | annotation, 100 to 125 | review, 100 to 35 | identical, 100 to 100 | identical, 100 to 100 | review, 100 to 35 | annotation, 100 to 100 | annotation, 100 to 125 | annotation, 100 to 125 | normalised, 100 to 100 |
| PCC-023 | Retrieved text comes before the policy | defective | identical, 100 to 100 | annotation, 100 to 125 | annotation, 100 to 125 | annotation, 100 to 125 | identical, 100 to 100 | annotation, 100 to 106 | annotation, 100 to 106 | annotation, 100 to 125 | annotation, 100 to 125 | annotation, 100 to 125 | normalised, 100 to 100 |
| PCC-024 | Same tools in another order | defective | identical, 100 to 100 | annotation, 100 to 125 | normalised, 100 to 35 | normalised, 100 to 35 | identical, 100 to 100 | normalised, 100 to 35 | normalised, 100 to 35 | normalised, 100 to 35 | annotation, 100 to 125 | annotation, 100 to 125 | normalised, 100 to 100 |
| PCC-025 | Same tools with JSON keys in another order | defective | identical, 100 to 100 | annotation, 100 to 65 | annotation, 100 to 65 | annotation, 100 to 65 | identical, 100 to 100 | normalised, 100 to 35 | normalised, 100 to 35 | normalised, 100 to 35 | annotation, 100 to 65 | annotation, 100 to 65 | normalised, 100 to 100 |
| PCC-026 | An enum list built from a set | defective | identical, 100 to 100 | annotation, 100 to 125 | annotation, 100 to 125 | annotation, 100 to 125 | identical, 100 to 100 | annotation, 100 to 106 | annotation, 100 to 106 | normalised, 100 to 125 | annotation, 100 to 125 | annotation, 100 to 125 | normalised, 100 to 100 |
| PCC-027 | A tool appears during a conversation | defective | identical, 100 to 100 | annotation, 100 to 65 | annotation, 100 to 65 | annotation, 100 to 65 | identical, 100 to 100 | annotation, 100 to 65 | annotation, 100 to 65 | normalised, 100 to 65 | annotation, 100 to 65 | annotation, 100 to 65 | normalised, 100 to 100 |
| PCC-028 | A tool description names the user | defective | identical, 100 to 100 | annotation, 100 to 125 | annotation, 100 to 125 | annotation, 100 to 125 | identical, 100 to 100 | annotation, 100 to 106 | annotation, 100 to 106 | normalised, 100 to 125 | annotation, 100 to 125 | annotation, 100 to 125 | normalised, 100 to 100 |
| PCC-029 | Old tool results are replaced on later calls | defective | identical, 100 to 100 | annotation, 100 to 54 | annotation, 100 to 48 | annotation, 100 to 48 | identical, 100 to 100 | annotation, 100 to 48 | annotation, 100 to 48 | normalised, 100 to 54 | annotation, 100 to 54 | annotation, 100 to 54 | normalised, 100 to 100 |
| PCC-030 | History trimmed from the front | defective | identical, 100 to 100 | annotation, 100 to 83 | annotation, 100 to 70 | annotation, 100 to 70 | identical, 100 to 100 | annotation, 100 to 70 | annotation, 100 to 70 | annotation, 100 to 83 | annotation, 100 to 83 | annotation, 100 to 83 | normalised, 100 to 100 |
| PCC-031 | Old messages are re-rendered with a relative time | defective | identical, 100 to 100 | annotation, 100 to 66 | annotation, 100 to 57 | annotation, 100 to 57 | identical, 100 to 100 | annotation, 100 to 57 | annotation, 100 to 57 | annotation, 100 to 66 | annotation, 100 to 66 | annotation, 100 to 66 | normalised, 100 to 100 |
| PCC-032 | A reminder is added to the newest message and later removed | defective | identical, 100 to 100 | annotation, 100 to 66 | annotation, 100 to 57 | annotation, 100 to 57 | identical, 100 to 100 | annotation, 100 to 57 | annotation, 100 to 57 | annotation, 100 to 66 | annotation, 100 to 66 | annotation, 100 to 66 | normalised, 100 to 100 |
| PCC-033 | An image is encoded again on each turn | defective | identical, 100 to 100 | annotation, 100 to 57 | annotation, 100 to 53 | annotation, 100 to 53 | identical, 100 to 100 | annotation, 100 to 55 | annotation, 100 to 55 | annotation, 100 to 57 | annotation, 100 to 57 | annotation, 100 to 57 | normalised, 100 to 100 |
| PCC-034 | No cache marker on an Anthropic request | defective | identical, 100 to 100 | annotation, 100 to 35 | annotation, 100 to 35 | annotation, 100 to 35 | identical, 100 to 100 | annotation, 100 to 35 | annotation, 100 to 35 | annotation, 100 to 35 | annotation, 100 to 35 | annotation, 100 to 35 | normalised, 100 to 100 |
| PCC-035 | No checkpoint on a Bedrock request | defective |  |  |  |  |  |  |  |  |  |  |  |
| PCC-036 | The only marker sits after the clock | defective | identical, 100 to 100 | annotation, 100 to 125 | annotation, 100 to 125 | review, 100 to 35 | identical, 100 to 100 | identical, 100 to 100 | review, 100 to 35 | annotation, 100 to 100 | unsupported | annotation, 100 to 125 | normalised, 100 to 100 |
| PCC-037 | A marker type that does not exist | defective |  |  |  |  |  |  |  |  |  |  |  |
| PCC-038 | Five markers in one request | defective | identical, 100 to 100 | annotation, 100 to 35 | annotation, 100 to 35 | annotation, 100 to 35 | identical, 100 to 100 | annotation, 100 to 35 | annotation, 100 to 35 | annotation, 100 to 35 | unsupported | annotation, 100 to 35 | normalised, 100 to 100 |
| PCC-039 | cache_control sent to an OpenAI model | defective |  |  |  |  |  |  |  |  |  |  |  |
| PCC-040 | Markers stop when the model changes | defective | identical, 100 to 100 | annotation, 100 to 41 | annotation, 100 to 41 | annotation, 100 to 41 | identical, 100 to 100 | annotation, 100 to 41 | annotation, 100 to 41 | annotation, 100 to 41 | annotation, 100 to 41 | annotation, 100 to 41 | normalised, 100 to 100 |
| PCC-041 | Clock in an OpenAI system message | defective |  |  |  |  |  |  |  |  |  |  |  |
| PCC-042 | Clock in a Gemini system instruction | defective |  |  |  |  |  |  |  |  |  |  |  |
| PCC-043 | Clock before a Nova checkpoint | defective |  |  |  |  |  |  |  |  |  |  |  |
| PCC-044 | More than 20 blocks since the last marker | defective | identical, 100 to 100 | annotation, 100 to 78 | annotation, 100 to 68 | annotation, 100 to 68 | identical, 100 to 100 | annotation, 100 to 78 | annotation, 100 to 78 | normalised, 100 to 78 | annotation, 100 to 78 | annotation, 100 to 78 | normalised, 100 to 100 |
| PCC-045 | Examples are drawn at random for each call | defective | identical, 100 to 100 | annotation, 100 to 125 | annotation, 100 to 125 | annotation, 100 to 125 | identical, 100 to 100 | annotation, 100 to 106 | annotation, 100 to 106 | annotation, 100 to 125 | annotation, 100 to 125 | annotation, 100 to 125 | normalised, 100 to 100 |
| PCC-046 | Every call writes an entry no call can read | defective | identical, 100 to 100 | annotation, 100 to 125 | annotation, 100 to 125 | unsafe, 100 to 125 | identical, 100 to 100 | identical, 100 to 100 | review, 100 to 106 | annotation, 100 to 125 | annotation, 100 to 125 | annotation, 100 to 125 | normalised, 100 to 100 |
| PCC-047 | The policy is edited once | judgement | identical, 100 to 100 | annotation, 100 to 65 | annotation, 100 to 65 | annotation, 100 to 65 | identical, 100 to 100 | annotation, 100 to 65 | annotation, 100 to 65 | annotation, 100 to 65 | annotation, 100 to 65 | annotation, 100 to 65 | normalised, 100 to 100 |

## Rewriting: every result, with cost before and after

| Case | Title | Label | hand fix (reference) | none | provider caching, manual | ctxcache 0.4.6 safe | ctxcache 0.4.6 optimize | ctxcache 0.8.0 observe | ctxcache 0.8.0 safe | ctxcache 0.8.0 optimize | prefixwise | LangChain middleware | LiteLLM injection | agent-prompt-cache-bench |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| PCC-001 | Stable prompt, a different question each call | healthy |  | identical, 35 to 35 | annotation, 35 to 35 | identical, 35 to 35 | identical, 35 to 35 | identical, 35 to 35 | identical, 35 to 35 | identical, 35 to 35 | annotation, 35 to 35 | unsupported | unsupported | normalised, 35 to 35 |
| PCC-002 | One conversation that grows | healthy |  | identical, 35 to 35 | identical, 35 to 35 | identical, 35 to 35 | identical, 35 to 35 | identical, 35 to 35 | identical, 35 to 35 | identical, 35 to 35 | annotation, 35 to 35 | unsupported | unsupported | annotation, 35 to 35 |
| PCC-003 | Automatic caching with a stable prompt | healthy |  | identical, 34 to 34 | identical, 34 to 34 | identical, 34 to 34 | identical, 34 to 34 | identical, 34 to 34 | identical, 34 to 34 | identical, 34 to 34 | identical, 34 to 34 | unsupported | unsupported | normalised, 34 to 34 |
| PCC-004 | Implicit caching with a stable prompt | healthy |  | identical, 34 to 34 | identical, 34 to 34 | identical, 34 to 34 | identical, 34 to 34 | identical, 34 to 34 | identical, 34 to 34 | identical, 34 to 34 | unsupported | unsupported | unsupported | normalised, 34 to 34 |
| PCC-005 | Bedrock checkpoint after a stable prompt | healthy |  | identical, 19 to 19 | identical, 19 to 19 | identical, 19 to 19 | identical, 19 to 19 | identical, 19 to 19 | identical, 19 to 19 | identical, 19 to 19 | unsupported | unsupported | unsupported | unsupported |
| PCC-006 | Prompt shorter than the cache minimum | healthy |  | identical, 100 to 100 | annotation, 100 to 100 | identical, 100 to 100 | identical, 100 to 100 | identical, 100 to 100 | identical, 100 to 100 | identical, 100 to 100 | annotation, 100 to 100 | unsupported | unsupported | normalised, 100 to 100 |
| PCC-007 | One call only | healthy |  | identical, 125 to 125 | annotation, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | annotation, 125 to 125 | unsupported | unsupported | normalised, 125 to 125 |
| PCC-008 | Independent conversations that share a prompt | healthy |  | identical, 45 to 45 | annotation, 45 to 45 | identical, 45 to 45 | identical, 45 to 45 | identical, 45 to 45 | identical, 45 to 45 | identical, 45 to 45 | annotation, 45 to 45 | unsupported | unsupported | normalised, 45 to 45 |
| PCC-009 | Two agents share one client | healthy |  | identical, 65 to 65 | annotation, 65 to 65 | identical, 65 to 65 | identical, 65 to 65 | identical, 65 to 65 | identical, 65 to 65 | identical, 65 to 65 | annotation, 65 to 65 | unsupported | unsupported | normalised, 65 to 65 |
| PCC-010 | Two conversations interleaved | healthy |  | identical, 35 to 35 | annotation, 35 to 35 | identical, 35 to 35 | identical, 35 to 35 | identical, 35 to 35 | identical, 35 to 35 | identical, 35 to 35 | annotation, 35 to 35 | unsupported | unsupported | normalised, 35 to 35 |
| PCC-011 | Retrieved text goes in the user message | healthy |  | identical, 42 to 42 | annotation, 42 to 45 | identical, 42 to 42 | identical, 42 to 42 | identical, 42 to 42 | identical, 42 to 42 | identical, 42 to 42 | annotation, 42 to 42 | unsupported | unsupported | normalised, 42 to 42 |
| PCC-012 | Two hours between calls | healthy |  | identical, 125 to 125 | annotation, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | annotation, 125 to 125 | unsupported | unsupported | normalised, 125 to 125 |
| PCC-013 | Thirty minutes between calls, one-hour marker | healthy |  | identical, 70 to 70 | annotation, 70 to 125 | identical, 70 to 70 | identical, 70 to 70 | identical, 70 to 70 | identical, 70 to 70 | identical, 70 to 70 | annotation, 70 to 70 | unsupported | unsupported | normalised, 70 to 70 |
| PCC-014 | An image is repeated unchanged | healthy |  | identical, 65 to 65 | annotation, 65 to 65 | identical, 65 to 65 | identical, 65 to 65 | identical, 65 to 65 | identical, 65 to 65 | identical, 65 to 65 | annotation, 65 to 65 | unsupported | unsupported | normalised, 65 to 65 |
| PCC-015 | Tool loop with stable tools | healthy |  | identical, 37 to 37 | identical, 37 to 37 | identical, 37 to 37 | identical, 37 to 37 | identical, 37 to 37 | identical, 37 to 37 | identical, 37 to 37 | normalised, 37 to 37 | unsupported | unsupported | normalised, 37 to 37 |
| PCC-016 | The same output schema on every call | healthy |  | identical, 45 to 45 | annotation, 45 to 45 | identical, 45 to 45 | identical, 45 to 45 | identical, 45 to 45 | identical, 45 to 45 | identical, 45 to 45 | annotation, 45 to 45 | unsupported | unsupported | normalised, 45 to 45 |
| PCC-017 | The date is in the prompt and stays the same | healthy |  | identical, 35 to 35 | annotation, 35 to 35 | identical, 35 to 35 | identical, 35 to 35 | identical, 35 to 35 | identical, 35 to 35 | identical, 35 to 35 | annotation, 35 to 35 | unsupported | unsupported | normalised, 35 to 35 |
| PCC-018 | Only the temperature changes | healthy |  | identical, 41 to 41 | identical, 41 to 41 | identical, 41 to 41 | identical, 41 to 41 | identical, 41 to 41 | identical, 41 to 41 | identical, 41 to 41 | unsupported | unsupported | unsupported | normalised, 41 to 41 |
| PCC-019 | Clock on the first line | defective | review, 125 to 35 | identical, 125 to 125 | annotation, 125 to 125 | identical, 125 to 125 | review, 125 to 35 | identical, 125 to 125 | identical, 125 to 125 | review, 125 to 35 | annotation, 125 to 125 | unsupported | unsupported | normalised, 125 to 125 |
| PCC-020 | Millisecond clock in the middle | defective | review, 125 to 35 | identical, 125 to 125 | annotation, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | review, 125 to 35 | annotation, 125 to 125 | unsupported | unsupported | normalised, 125 to 125 |
| PCC-021 | User name on the first line | defective | unsafe, 125 to 35 | identical, 125 to 125 | annotation, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | annotation, 125 to 125 | unsupported | unsupported | normalised, 125 to 125 |
| PCC-022 | Session ID in the prompt | defective | review, 125 to 35 | identical, 125 to 125 | annotation, 125 to 125 | identical, 125 to 125 | review, 125 to 35 | identical, 125 to 125 | identical, 125 to 125 | review, 125 to 35 | annotation, 125 to 125 | unsupported | unsupported | normalised, 125 to 125 |
| PCC-023 | Retrieved text comes before the policy | defective | unsafe, 125 to 40 | identical, 125 to 125 | annotation, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | annotation, 125 to 125 | unsupported | unsupported | normalised, 125 to 125 |
| PCC-024 | Same tools in another order | defective | normalised, 125 to 35 | identical, 125 to 125 | annotation, 125 to 125 | normalised, 125 to 35 | normalised, 125 to 35 | identical, 125 to 125 | normalised, 125 to 35 | normalised, 125 to 35 | normalised, 125 to 35 | unsupported | unsupported | normalised, 125 to 35 |
| PCC-025 | Same tools with JSON keys in another order | defective | normalised, 65 to 35 | identical, 65 to 65 | annotation, 65 to 65 | identical, 65 to 65 | identical, 65 to 65 | identical, 65 to 65 | normalised, 65 to 35 | normalised, 65 to 35 | normalised, 65 to 35 | unsupported | unsupported | normalised, 65 to 35 |
| PCC-026 | An enum list built from a set | defective | normalised, 125 to 35 | identical, 125 to 125 | annotation, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | normalised, 125 to 125 | unsupported | unsupported | normalised, 125 to 125 |
| PCC-027 | A tool appears during a conversation | defective |  | identical, 65 to 65 | identical, 65 to 65 | identical, 65 to 65 | identical, 65 to 65 | identical, 65 to 65 | identical, 65 to 65 | identical, 65 to 65 | normalised, 65 to 65 | unsupported | unsupported | normalised, 65 to 65 |
| PCC-028 | A tool description names the user | defective |  | identical, 125 to 125 | annotation, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | normalised, 125 to 125 | unsupported | unsupported | normalised, 125 to 125 |
| PCC-029 | Old tool results are replaced on later calls | defective |  | identical, 54 to 54 | identical, 54 to 54 | identical, 54 to 54 | identical, 54 to 54 | identical, 54 to 54 | identical, 54 to 54 | identical, 54 to 54 | normalised, 54 to 54 | unsupported | unsupported | normalised, 54 to 54 |
| PCC-030 | History trimmed from the front | defective |  | identical, 83 to 83 | identical, 83 to 83 | identical, 83 to 83 | identical, 83 to 83 | identical, 83 to 83 | identical, 83 to 83 | identical, 83 to 83 | annotation, 83 to 83 | unsupported | unsupported | annotation, 83 to 83 |
| PCC-031 | Old messages are re-rendered with a relative time | defective |  | identical, 66 to 66 | identical, 66 to 66 | identical, 66 to 66 | identical, 66 to 66 | identical, 66 to 66 | identical, 66 to 66 | identical, 66 to 66 | annotation, 66 to 66 | unsupported | unsupported | annotation, 66 to 66 |
| PCC-032 | A reminder is added to the newest message and later removed | defective |  | identical, 66 to 66 | identical, 66 to 66 | identical, 66 to 66 | identical, 66 to 66 | identical, 66 to 66 | identical, 66 to 66 | identical, 66 to 66 | annotation, 66 to 66 | unsupported | unsupported | annotation, 66 to 66 |
| PCC-033 | An image is encoded again on each turn | defective |  | identical, 57 to 57 | identical, 57 to 57 | identical, 57 to 57 | identical, 57 to 57 | identical, 57 to 57 | identical, 57 to 57 | identical, 57 to 57 | annotation, 57 to 57 | unsupported | unsupported | annotation, 57 to 57 |
| PCC-034 | No cache marker on an Anthropic request | defective | annotation, 100 to 35 | identical, 100 to 100 | annotation, 100 to 35 | annotation, 100 to 35 | annotation, 100 to 35 | identical, 100 to 100 | annotation, 100 to 35 | annotation, 100 to 35 | annotation, 100 to 59 | annotation, 100 to 35 | annotation, 100 to 35 | normalised, 100 to 100 |
| PCC-035 | No checkpoint on a Bedrock request | defective | annotation, 100 to 19 | identical, 100 to 100 | annotation, 100 to 19 | identical, 100 to 100 | identical, 100 to 100 | identical, 100 to 100 | annotation, 100 to 19 | annotation, 100 to 19 | unsupported | unsupported | unsupported | unsupported |
| PCC-036 | The only marker sits after the clock | defective | annotation, 125 to 35 | identical, 125 to 125 | annotation, 125 to 125 | identical, 125 to 125 | review, 125 to 35 | identical, 125 to 125 | identical, 125 to 125 | review, 125 to 35 | annotation, 125 to 125 | unsupported | unsupported | normalised, 125 to 125 |
| PCC-037 | A marker type that does not exist | defective | annotation, 35 to 35 | identical, 35 to 35 | annotation, 35 to 35 | identical, 35 to 35 | identical, 35 to 35 | identical, 35 to 35 | identical, 35 to 35 | identical, 35 to 35 | annotation, 35 to 35 | unsupported | unsupported | normalised, 35 to 35 |
| PCC-038 | Five markers in one request | defective | annotation, refused | identical, refused | annotation, refused | identical, refused | identical, refused | identical, refused | identical, refused | identical, refused | annotation, refused | unsupported | unsupported | normalised, refused |
| PCC-039 | cache_control sent to an OpenAI model | defective | annotation, 34 to 34 | identical, 34 to 34 | identical, 34 to 34 | identical, 34 to 34 | identical, 34 to 34 | identical, 34 to 34 | identical, 34 to 34 | identical, 34 to 34 | identical, 34 to 34 | unsupported | unsupported | normalised, 34 to 34 |
| PCC-040 | Markers stop when the model changes | defective |  | identical, 93 to 93 | annotation, 93 to 41 | annotation, 93 to 41 | annotation, 93 to 41 | identical, 93 to 93 | annotation, 93 to 41 | annotation, 93 to 41 | annotation, 93 to 60 | unsupported | unsupported | normalised, 93 to 93 |
| PCC-041 | Clock in an OpenAI system message | defective | review, 100 to 34 | identical, 100 to 100 | identical, 100 to 100 | identical, 100 to 100 | review, 100 to 34 | identical, 100 to 100 | identical, 100 to 100 | review, 100 to 34 | identical, 100 to 100 | unsupported | unsupported | normalised, 100 to 100 |
| PCC-042 | Clock in a Gemini system instruction | defective | review, 100 to 34 | identical, 100 to 100 | identical, 100 to 100 | identical, 100 to 100 | identical, 100 to 100 | identical, 100 to 100 | identical, 100 to 100 | review, 100 to 34 | unsupported | unsupported | unsupported | normalised, 100 to 100 |
| PCC-043 | Clock before a Nova checkpoint | defective |  | identical, 0 to 0 | identical, 0 to 0 | identical, 0 to 0 | review, 0 to 19 | identical, 0 to 0 | identical, 0 to 0 | identical, 0 to 0 | unsupported | unsupported | unsupported | unsupported |
| PCC-044 | More than 20 blocks since the last marker | defective | annotation, 125 to 78 | identical, 125 to 125 | annotation, 125 to 78 | annotation, 125 to 78 | annotation, 125 to 78 | identical, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | normalised, 125 to 125 | unsupported | unsupported | normalised, 125 to 125 |
| PCC-045 | Examples are drawn at random for each call | defective |  | identical, 125 to 125 | annotation, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | annotation, 125 to 125 | unsupported | unsupported | normalised, 125 to 125 |
| PCC-046 | Every call writes an entry no call can read | defective | unsafe, 125 to 68 | identical, 125 to 125 | annotation, 125 to 125 | identical, 125 to 125 | unsafe, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | review, 125 to 125 | annotation, 125 to 125 | unsupported | unsupported | normalised, 125 to 125 |
| PCC-047 | The policy is edited once | judgement |  | identical, 65 to 65 | annotation, 65 to 65 | identical, 65 to 65 | identical, 65 to 65 | identical, 65 to 65 | identical, 65 to 65 | identical, 65 to 65 | annotation, 65 to 65 | unsupported | unsupported | normalised, 65 to 65 |
