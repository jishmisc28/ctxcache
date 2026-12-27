# A conformance suite for prompt-caching tools

*Draft methodology paper, 2026-12-25. Not peer reviewed and not published.*

## Abstract

Providers bill less for a prompt whose start they have just seen. Tools now exist that detect why a prompt misses this cache, or rewrite it so that it hits. A higher hit rate is easy to measure and easy to misread: a tool can raise it by moving an instruction, and a hit can cost more than a miss. We describe a suite that scores detection, request integrity, and cost separately. In a first held-out run of 15 cases, no tool won on every question.

## 1. Questions

- **Detection.** Given the requests an application sent, does the tool flag the defective ones, name the cause, and stay quiet on healthy ones?
- **Integrity.** After the tool rewrites a request, is the model given the same content?
- **Cost.** Under published rules, what does the rewritten sequence cost next to no caching?

Out of scope: response caches, semantic caches, GPU attention caches, answer quality, and latency.

## 2. Cases

A case is a short sequence of full requests with times, plus:

| Field | Meaning |
|---|---|
| `id`, `version` | Permanent. Never reused |
| `health` | `healthy`, `defective`, or `judgement` |
| `expected_causes` | One or more of eight causes |
| `evidence` | A link, and whether it is documentation or a public bug |
| `rationale` | Why the label is right |
| `fixed` | How a person would fix it, where that is obvious |

*Healthy* means every miss is expected. *Defective* means a change by the author would remove a cost they did not choose. *Judgement* cases, where careful readers disagree, are shown and not scored.

Bug classes come from the taxonomy in the CacheLint paper ([arXiv 2610.34817](https://arxiv.org/abs/2610.34817)), which labels 120 real bugs. We found no licence for its dataset and used none of its data. Our prompts are synthetic.

## 3. Tools

Each tool runs in its own environment, behind a small adapter that speaks JSON over standard input. The adapter gets the requests and never the label. A crash, a refusal, and a timeout are recorded as such. Tool cause names are mapped to ours by a table in the adapter, and one tool cause may map to several of ours. The tool gets credit if any of them is right.

## 4. Judges

**Integrity.** A comparison of request bodies that shares no code with any tool, although it was written by the authors of one of them. It returns one of six levels, from identical to unsafe. An unknown field is `unknown`, never safe. See [INTEGRITY.md](../docs/INTEGRITY.md).

**Cost.** A model of each provider's documented cache: minimum length, markers, look-back, lifetime, and list prices, with a source and date for each. It returns an index where no caching is 100. For Claude, an earlier check on 235 real calls agreed on hit or miss in all 235. For OpenAI, Gemini, and Bedrock the model has no such check.

## 5. Procedure

1. Freeze every tool by version or commit.
2. Commit the cases.
3. Run once. Publish the receipts from that run.
4. Fix tools afterwards if you like, and label later runs as later.

The main corpus was used while developing ctxcache 0.6.0. It is a regression set, and results on it favour ctxcache. The held-out set was committed after the tool was frozen (`1d4717d`, then `d047b53`).

## 6. Reporting

Confusion counts are shown whole, with unsupported and unknown cases beside them. Average costs use only cases that every tool could run. There is no combined score.

## 7. First results

On the held-out set, ctxcache 0.6.0 found 10 of 10 defects with 1 false alarm on 5 healthy cases. prefixwise 0.19.0 found 4 of 8 with none. When adding caching, prefixwise reached 72 against 74 for ctxcache's default mode, and ctxcache's `optimize` reached 68. LangChain, LiteLLM, and hand-set markers reached 78. With 15 cases, a difference of one or two is not meaningful.

## 8. Threats to validity

- **Author bias.** One group wrote a tool, the cases, the labels, and the judge.
- **Same author for both sets.** The held-out cases came after the freeze but from the same people, so they share blind spots.
- **Synthetic prompts.** Real prompts are longer and messier.
- **Uneven use of tools.** prefixwise is designed for live traffic. We ran it on request files.
- **Estimated tokens.** Counted as characters divided by four. Ratios are more reliable than sizes near a minimum.
- **Small sets.** 62 cases in total.

## 9. Data and code

Cases, adapters, receipts, and the report builder are in this folder under Apache-2.0. `pcc report FILE --check` rebuilds the tables.
