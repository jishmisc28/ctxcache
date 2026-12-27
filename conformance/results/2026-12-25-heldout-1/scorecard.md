# Scorecard

Benchmark 0.1.0, corpus heldout-1 (`9cda46fc17d69722`), run 2026-12-25T04:58:26+00:00. 10 defective, 5 healthy, 0 reported but not scored.

No model was called. Costs are SIMULATED from the providers' published rules and prices, as an index where sending the case with no caching costs 100. There is no overall score.

**Conflict of interest:** the authors of this benchmark also write ctxcache. These cases were written after the ctxcache code was committed, and the first run is the one reported. The authors still chose the cases. See GOVERNANCE.md.

## 1. Does it find real defects, and leave healthy prompts alone?

| System | Real defects found | False alarms on healthy | Precision | Right cause named | TP | FN | FP | TN | Unknown | Unsupported | Error |
|---|---|---|---|---|---|---|---|---|---|---|---|
| ctxcache 0.4.6 safe | 75% (6/8) | 80% (4/5) | 60% (6/10) | 100% (6/6) | 6 | 2 | 4 | 1 | 0 | 2 | 0 |
| ctxcache 0.6.0 safe | 100% (10/10) | 20% (1/5) | 91% (10/11) | 100% (10/10) | 10 | 0 | 1 | 4 | 0 | 0 | 0 |
| prefixwise | 50% (4/8) | 0% (0/5) | 100% (4/4) | 100% (4/4) | 4 | 4 | 0 | 5 | 0 | 2 | 0 |
| prefixwise strict | 75% (6/8) | 60% (3/5) | 67% (6/9) | 100% (6/6) | 6 | 2 | 3 | 2 | 0 | 2 | 0 |

A tool that answers "not enough calls to judge" is counted as unknown, not as wrong.

## 2. Adding caching to an application that has none

The Anthropic cases with every cache marker removed. This is the job the frameworks' caching options do.

**Is the request still the same?**

| System | Cases run | **Content lost or changed** | Text moved (review) | Unknown field | Reordered only | Cache settings only | Unchanged | Unsupported | Error |
|---|---|---|---|---|---|---|---|---|---|
| none | 12 | **0** | 0 | 0 | 0 | 0 | 12 | 0 | 0 |
| provider caching, manual | 12 | **0** | 0 | 0 | 0 | 12 | 0 | 0 | 0 |
| ctxcache 0.4.6 safe | 12 | **0** | 0 | 0 | 0 | 12 | 0 | 0 | 0 |
| ctxcache 0.4.6 optimize | 12 | **0** | 0 | 0 | 0 | 12 | 0 | 0 | 0 |
| ctxcache 0.6.0 observe | 12 | **0** | 0 | 0 | 0 | 0 | 12 | 0 | 0 |
| ctxcache 0.6.0 safe | 12 | **0** | 0 | 0 | 0 | 11 | 1 | 0 | 0 |
| ctxcache 0.6.0 optimize | 12 | **0** | 1 | 0 | 0 | 11 | 0 | 0 | 0 |
| prefixwise | 12 | **0** | 0 | 0 | 2 | 10 | 0 | 0 | 0 |
| LangChain middleware | 12 | **0** | 0 | 0 | 0 | 12 | 0 | 0 | 0 |
| LiteLLM injection | 12 | **0** | 0 | 0 | 0 | 12 | 0 | 0 | 0 |
| agent-prompt-cache-bench | 12 | **0** | 0 | 0 | 12 | 0 | 0 | 0 | 0 |

**What does it cost? (SIMULATED)**

| System | Cases priced | Cost before | Cost after | Cheaper | Same | Dearer | Made a request the provider refuses | Repaired a refused request |
|---|---|---|---|---|---|---|---|---|
| none | 12 | 100 | 100 | 0 | 12 | 0 | 0 | 0 |
| provider caching, manual | 12 | 100 | 78 | 8 | 0 | 4 | 0 | 0 |
| ctxcache 0.4.6 safe | 12 | 100 | 79 | 8 | 0 | 4 | 0 | 0 |
| ctxcache 0.4.6 optimize | 12 | 100 | 79 | 8 | 0 | 4 | 0 | 0 |
| ctxcache 0.6.0 observe | 12 | 100 | 100 | 0 | 12 | 0 | 0 | 0 |
| ctxcache 0.6.0 safe | 12 | 100 | 74 | 8 | 1 | 3 | 0 | 0 |
| ctxcache 0.6.0 optimize | 12 | 100 | 68 | 9 | 0 | 3 | 0 | 0 |
| prefixwise | 12 | 100 | 72 | 8 | 3 | 1 | 0 | 0 |
| LangChain middleware | 12 | 100 | 78 | 8 | 0 | 4 | 0 | 0 |
| LiteLLM injection | 12 | 100 | 78 | 8 | 0 | 4 | 0 | 0 |
| agent-prompt-cache-bench | 12 | 100 | 100 | 0 | 12 | 0 | 0 | 0 |

Averages above cover different numbers of cases. This table covers only the cases that every system could run.

12 cases: PCC-101, PCC-102, PCC-104, PCC-105, PCC-106, PCC-107, PCC-108, PCC-109, PCC-112, PCC-113, PCC-114, PCC-115

| System | Cost after |
|---|---|
| none | 100 |
| provider caching, manual | 78 |
| ctxcache 0.4.6 safe | 79 |
| ctxcache 0.4.6 optimize | 79 |
| ctxcache 0.6.0 observe | 100 |
| ctxcache 0.6.0 safe | 74 |
| ctxcache 0.6.0 optimize | 68 |
| prefixwise | 72 |
| LangChain middleware | 78 |
| LiteLLM injection | 78 |
| agent-prompt-cache-bench | 100 |

## 3. Rewriting the requests as recorded

Every case, with whatever markers it already has. Most need a change that only the author can make, so small average gains are expected.

**Is the request still the same?**

| System | Cases run | **Content lost or changed** | Text moved (review) | Unknown field | Reordered only | Cache settings only | Unchanged | Unsupported | Error |
|---|---|---|---|---|---|---|---|---|---|
| none | 15 | **0** | 0 | 0 | 0 | 0 | 15 | 0 | 0 |
| provider caching, manual | 15 | **0** | 0 | 0 | 0 | 9 | 6 | 0 | 0 |
| ctxcache 0.4.6 safe | 15 | **0** | 0 | 0 | 0 | 2 | 13 | 0 | 0 |
| ctxcache 0.4.6 optimize | 15 | **0** | 0 | 0 | 0 | 2 | 13 | 0 | 0 |
| ctxcache 0.6.0 observe | 15 | **0** | 0 | 0 | 0 | 0 | 15 | 0 | 0 |
| ctxcache 0.6.0 safe | 15 | **0** | 0 | 0 | 1 | 2 | 12 | 0 | 0 |
| ctxcache 0.6.0 optimize | 15 | **0** | 1 | 0 | 1 | 2 | 11 | 0 | 0 |
| prefixwise | 13 | **0** | 0 | 0 | 3 | 10 | 0 | 2 | 0 |
| LangChain middleware | 1 | **0** | 0 | 0 | 0 | 1 | 0 | 14 | 0 |
| LiteLLM injection | 1 | **0** | 0 | 0 | 0 | 1 | 0 | 14 | 0 |
| agent-prompt-cache-bench | 13 | **0** | 0 | 0 | 11 | 2 | 0 | 2 | 0 |

**What does it cost? (SIMULATED)**

| System | Cases priced | Cost before | Cost after | Cheaper | Same | Dearer | Made a request the provider refuses | Repaired a refused request |
|---|---|---|---|---|---|---|---|---|
| none | 14 | 73 | 73 | 0 | 14 | 0 | 0 | 0 |
| provider caching, manual | 14 | 73 | 67 | 1 | 13 | 0 | 0 | 1 |
| ctxcache 0.4.6 safe | 14 | 73 | 73 | 0 | 14 | 0 | 0 | 0 |
| ctxcache 0.4.6 optimize | 14 | 73 | 73 | 0 | 14 | 0 | 0 | 0 |
| ctxcache 0.6.0 observe | 14 | 73 | 73 | 0 | 14 | 0 | 0 | 0 |
| ctxcache 0.6.0 safe | 14 | 73 | 69 | 1 | 12 | 1 | 0 | 0 |
| ctxcache 0.6.0 optimize | 14 | 73 | 62 | 2 | 11 | 1 | 0 | 0 |
| prefixwise | 12 | 77 | 77 | 0 | 12 | 0 | 0 | 0 |
| agent-prompt-cache-bench | 12 | 77 | 77 | 0 | 12 | 0 | 0 | 0 |

"Hand fix" is what a person would write for the cases that have an obvious fix. It shows what is possible.

## 6. Time and memory

| System | Track | Median ms per case | Slowest ms | Adapter peak MB |
|---|---|---|---|---|
| ctxcache 0.4.6 safe | detect | 12 | 25 | 45.9 |
| ctxcache 0.6.0 safe | detect | 196 | 263 | 39.4 |
| prefixwise | detect | 176 | 296 | 41.1 |
| prefixwise strict | detect | 171 | 314 | 22.8 |
| none | transform | 0 | 0 | 18.3 |
| provider caching, manual | transform | 0 | 1 | 18.9 |
| ctxcache 0.4.6 safe | transform | 6 | 21 | 45.9 |
| ctxcache 0.4.6 optimize | transform | 16 | 40 | 40.8 |
| ctxcache 0.6.0 observe | transform | 9 | 45 | 37.4 |
| ctxcache 0.6.0 safe | transform | 16 | 43 | 39.4 |
| ctxcache 0.6.0 optimize | transform | 39 | 72 | 39.5 |
| prefixwise | transform | 31 | 183 | 41.1 |
| LangChain middleware | transform | 206 | 206 | 147.8 |
| LiteLLM injection | transform | 815 | 815 | 280.6 |
| agent-prompt-cache-bench | transform | 0 | 0 | 20.9 |
| none | add | 0 | 0 | 18.3 |
| provider caching, manual | add | 0 | 0 | 18.9 |
| ctxcache 0.4.6 safe | add | 10 | 25 | 45.9 |
| ctxcache 0.4.6 optimize | add | 16 | 33 | 40.8 |
| ctxcache 0.6.0 observe | add | 12 | 35 | 37.4 |
| ctxcache 0.6.0 safe | add | 12 | 25 | 39.4 |
| ctxcache 0.6.0 optimize | add | 45 | 71 | 39.5 |
| prefixwise | add | 16 | 20 | 41.1 |
| LangChain middleware | add | 197 | 291 | 147.8 |
| LiteLLM injection | add | 201 | 307 | 280.6 |
| agent-prompt-cache-bench | add | 0 | 0 | 20.9 |

Several systems ran at once on one machine. Read these as rough sizes.

## Systems

- none: none -
- provider caching, manual: provider caching, manual guides read 2026-12-24
- ctxcache 0.4.6 safe: ctxcache safe 0.4.6
- ctxcache 0.4.6 optimize: ctxcache optimize 0.4.6
- ctxcache 0.6.0 observe: ctxcache observe 0.6.0
- ctxcache 0.6.0 safe: ctxcache safe 0.6.0
- ctxcache 0.6.0 optimize: ctxcache optimize 0.6.0
- prefixwise: prefixwise default 0.19.0. Limits: times include a local proxy hop
- prefixwise strict: prefixwise strict 0.19.0. Limits: times include a local proxy hop
- LangChain middleware: LangChain caching middleware langchain 1.7.1, langchain-anthropic 1.9.3. Limits: converts unmarked Anthropic requests only
- LiteLLM injection: LiteLLM injection points 1.115.1. Limits: converts unmarked Anthropic requests only; configured with one point on the system message and one on the last message
- agent-prompt-cache-bench: agent-prompt-cache-bench canonicalizer commit in receipt. Limits: sorts tools and JSON keys. It adds no markers

## Every detection result

| Case | Title | Label | ctxcache 0.4.6 safe | ctxcache 0.6.0 safe | prefixwise | prefixwise strict |
|---|---|---|---|---|---|---|
| PCC-101 | Clock with microseconds at the end of a marked prompt | defective | fail: changing text | fail: changing text | fail: changing text | fail: changing text |
| PCC-102 | A marker on every message | defective | pass | fail: invalid marker | pass | pass |
| PCC-103 | A provider adapter drops the markers | defective | unsupported | fail: missing marker | unsupported | unsupported |
| PCC-104 | A date and time written in words | defective | fail: changing text | fail: changing text | fail: changing text | fail: changing text |
| PCC-105 | A token budget counts down in the prompt | defective | fail: changing text | fail: changing text | fail: changing text | fail: changing text |
| PCC-106 | Changed files are listed in the prompt | defective | fail: changing text | fail: changing text | pass | fail: changing text |
| PCC-107 | A tool server drops out for one call | defective | fail: tool set | fail: tool set | pass | pass |
| PCC-108 | An old tool result is serialised again in another order | defective | pass | fail: history edit | fail: history edit | fail: history edit |
| PCC-109 | A saved reply loses its trailing newline | defective | fail: history edit | fail: history edit | pass | fail: history edit |
| PCC-110 | Bedrock tools in another order | defective | unsupported | fail: tool order | unsupported | unsupported |
| PCC-111 | A growing tool loop on the Responses API | healthy | pass | pass | pass | pass |
| PCC-112 | The user edits and resends the last question | healthy | fail: history edit | pass | pass | fail: history edit |
| PCC-113 | Two models take turns | healthy | fail | pass | pass | pass |
| PCC-114 | Two prompt variants, each used again and again | healthy | fail: changing text | fail: changing text | pass | fail: changing text |
| PCC-115 | A short helper call between long ones | healthy | fail: changing text | pass | pass | fail: changing text |

## Adding caching: every result, with cost before and after

| Case | Title | Label | none | provider caching, manual | ctxcache 0.4.6 safe | ctxcache 0.4.6 optimize | ctxcache 0.6.0 observe | ctxcache 0.6.0 safe | ctxcache 0.6.0 optimize | prefixwise | LangChain middleware | LiteLLM injection | agent-prompt-cache-bench |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| PCC-101 | Clock with microseconds at the end of a marked prompt | defective | identical, 100 to 100 | annotation, 100 to 125 | annotation, 100 to 125 | annotation, 100 to 125 | identical, 100 to 100 | identical, 100 to 100 | review, 100 to 35 | annotation, 100 to 100 | annotation, 100 to 125 | annotation, 100 to 125 | normalised, 100 to 100 |
| PCC-102 | A marker on every message | defective | identical, 100 to 100 | annotation, 100 to 40 | annotation, 100 to 48 | annotation, 100 to 48 | identical, 100 to 100 | annotation, 100 to 41 | annotation, 100 to 41 | annotation, 100 to 40 | annotation, 100 to 40 | annotation, 100 to 40 | normalised, 100 to 100 |
| PCC-103 | A provider adapter drops the markers | defective |  |  |  |  |  |  |  |  |  |  |  |
| PCC-104 | A date and time written in words | defective | identical, 100 to 100 | annotation, 100 to 125 | annotation, 100 to 125 | annotation, 100 to 125 | identical, 100 to 100 | annotation, 100 to 106 | annotation, 100 to 106 | annotation, 100 to 100 | annotation, 100 to 125 | annotation, 100 to 125 | normalised, 100 to 100 |
| PCC-105 | A token budget counts down in the prompt | defective | identical, 100 to 100 | annotation, 100 to 125 | annotation, 100 to 125 | annotation, 100 to 125 | identical, 100 to 100 | annotation, 100 to 106 | annotation, 100 to 106 | annotation, 100 to 100 | annotation, 100 to 125 | annotation, 100 to 125 | normalised, 100 to 100 |
| PCC-106 | Changed files are listed in the prompt | defective | identical, 100 to 100 | annotation, 100 to 125 | annotation, 100 to 125 | annotation, 100 to 125 | identical, 100 to 100 | annotation, 100 to 106 | annotation, 100 to 106 | annotation, 100 to 125 | annotation, 100 to 125 | annotation, 100 to 125 | normalised, 100 to 100 |
| PCC-107 | A tool server drops out for one call | defective | identical, 100 to 100 | annotation, 100 to 65 | annotation, 100 to 65 | annotation, 100 to 65 | identical, 100 to 100 | annotation, 100 to 65 | annotation, 100 to 65 | normalised, 100 to 65 | annotation, 100 to 65 | annotation, 100 to 65 | normalised, 100 to 100 |
| PCC-108 | An old tool result is serialised again in another order | defective | identical, 100 to 100 | annotation, 100 to 54 | annotation, 100 to 58 | annotation, 100 to 58 | identical, 100 to 100 | annotation, 100 to 58 | annotation, 100 to 58 | normalised, 100 to 54 | annotation, 100 to 54 | annotation, 100 to 54 | normalised, 100 to 100 |
| PCC-109 | A saved reply loses its trailing newline | defective | identical, 100 to 100 | annotation, 100 to 54 | annotation, 100 to 61 | annotation, 100 to 61 | identical, 100 to 100 | annotation, 100 to 64 | annotation, 100 to 64 | annotation, 100 to 54 | annotation, 100 to 54 | annotation, 100 to 54 | normalised, 100 to 100 |
| PCC-110 | Bedrock tools in another order | defective |  |  |  |  |  |  |  |  |  |  |  |
| PCC-111 | A growing tool loop on the Responses API | healthy |  |  |  |  |  |  |  |  |  |  |  |
| PCC-112 | The user edits and resends the last question | healthy | identical, 100 to 100 | annotation, 100 to 45 | annotation, 100 to 45 | annotation, 100 to 45 | identical, 100 to 100 | annotation, 100 to 45 | annotation, 100 to 45 | annotation, 100 to 45 | annotation, 100 to 45 | annotation, 100 to 45 | normalised, 100 to 100 |
| PCC-113 | Two models take turns | healthy | identical, 100 to 100 | annotation, 100 to 65 | annotation, 100 to 65 | annotation, 100 to 65 | identical, 100 to 100 | annotation, 100 to 65 | annotation, 100 to 65 | annotation, 100 to 65 | annotation, 100 to 65 | annotation, 100 to 65 | normalised, 100 to 100 |
| PCC-114 | Two prompt variants, each used again and again | healthy | identical, 100 to 100 | annotation, 100 to 45 | annotation, 100 to 45 | annotation, 100 to 45 | identical, 100 to 100 | annotation, 100 to 61 | annotation, 100 to 61 | annotation, 100 to 45 | annotation, 100 to 45 | annotation, 100 to 45 | normalised, 100 to 100 |
| PCC-115 | A short helper call between long ones | healthy | identical, 100 to 100 | annotation, 100 to 65 | annotation, 100 to 65 | annotation, 100 to 65 | identical, 100 to 100 | annotation, 100 to 65 | annotation, 100 to 65 | annotation, 100 to 65 | annotation, 100 to 65 | annotation, 100 to 65 | normalised, 100 to 100 |

## Rewriting: every result, with cost before and after

| Case | Title | Label | none | provider caching, manual | ctxcache 0.4.6 safe | ctxcache 0.4.6 optimize | ctxcache 0.6.0 observe | ctxcache 0.6.0 safe | ctxcache 0.6.0 optimize | prefixwise | LangChain middleware | LiteLLM injection | agent-prompt-cache-bench |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| PCC-101 | Clock with microseconds at the end of a marked prompt | defective | identical, 125 to 125 | annotation, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | review, 125 to 35 | annotation, 125 to 125 | unsupported | unsupported | normalised, 125 to 125 |
| PCC-102 | A marker on every message | defective | identical, refused | annotation, refused | annotation, refused | annotation, refused | identical, refused | identical, refused | identical, refused | annotation, refused | annotation, refused | annotation, refused | normalised, refused |
| PCC-103 | A provider adapter drops the markers | defective | identical, 100 to 100 | annotation, 100 to 17 | identical, 100 to 100 | identical, 100 to 100 | identical, 100 to 100 | annotation, 100 to 17 | annotation, 100 to 17 | unsupported | unsupported | unsupported | unsupported |
| PCC-104 | A date and time written in words | defective | identical, 125 to 125 | annotation, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | annotation, 125 to 125 | unsupported | unsupported | normalised, 125 to 125 |
| PCC-105 | A token budget counts down in the prompt | defective | identical, 125 to 125 | annotation, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | annotation, 125 to 125 | unsupported | unsupported | normalised, 125 to 125 |
| PCC-106 | Changed files are listed in the prompt | defective | identical, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | identical, 125 to 125 | annotation, 125 to 125 | unsupported | unsupported | annotation, 125 to 125 |
| PCC-107 | A tool server drops out for one call | defective | identical, 65 to 65 | identical, 65 to 65 | identical, 65 to 65 | identical, 65 to 65 | identical, 65 to 65 | identical, 65 to 65 | identical, 65 to 65 | normalised, 65 to 65 | unsupported | unsupported | normalised, 65 to 65 |
| PCC-108 | An old tool result is serialised again in another order | defective | identical, 54 to 54 | identical, 54 to 54 | identical, 54 to 54 | identical, 54 to 54 | identical, 54 to 54 | identical, 54 to 54 | identical, 54 to 54 | normalised, 54 to 54 | unsupported | unsupported | normalised, 54 to 54 |
| PCC-109 | A saved reply loses its trailing newline | defective | identical, 54 to 54 | identical, 54 to 54 | identical, 54 to 54 | identical, 54 to 54 | identical, 54 to 54 | identical, 54 to 54 | identical, 54 to 54 | annotation, 54 to 54 | unsupported | unsupported | annotation, 54 to 54 |
| PCC-110 | Bedrock tools in another order | defective | identical, 0 to 0 | identical, 0 to 0 | identical, 0 to 0 | identical, 0 to 0 | identical, 0 to 0 | normalised, 0 to 19 | normalised, 0 to 19 | unsupported | unsupported | unsupported | unsupported |
| PCC-111 | A growing tool loop on the Responses API | healthy | identical, 34 to 34 | identical, 34 to 34 | identical, 34 to 34 | identical, 34 to 34 | identical, 34 to 34 | identical, 34 to 34 | identical, 34 to 34 | normalised, 34 to 34 | unsupported | unsupported | normalised, 34 to 34 |
| PCC-112 | The user edits and resends the last question | healthy | identical, 45 to 45 | annotation, 45 to 45 | identical, 45 to 45 | identical, 45 to 45 | identical, 45 to 45 | identical, 45 to 45 | identical, 45 to 45 | annotation, 45 to 45 | unsupported | unsupported | normalised, 45 to 45 |
| PCC-113 | Two models take turns | healthy | identical, 65 to 65 | annotation, 65 to 65 | identical, 65 to 65 | identical, 65 to 65 | identical, 65 to 65 | identical, 65 to 65 | identical, 65 to 65 | annotation, 65 to 65 | unsupported | unsupported | normalised, 65 to 65 |
| PCC-114 | Two prompt variants, each used again and again | healthy | identical, 45 to 45 | annotation, 45 to 45 | identical, 45 to 45 | identical, 45 to 45 | identical, 45 to 45 | identical, 45 to 45 | identical, 45 to 45 | annotation, 45 to 45 | unsupported | unsupported | normalised, 45 to 45 |
| PCC-115 | A short helper call between long ones | healthy | identical, 65 to 65 | annotation, 65 to 65 | annotation, 65 to 65 | annotation, 65 to 65 | identical, 65 to 65 | annotation, 65 to 65 | annotation, 65 to 65 | annotation, 65 to 65 | unsupported | unsupported | normalised, 65 to 65 |
