# Benchmark results

**0.8.0 and 0.6.0 below are working names of what was released as 0.5.0.** 0.6.0 was an earlier state of the code.

**Newest results, 2026-12-27, ctxcache 0.8.0.** The tables below are from 0.6.0. We ran every case again:

- Main corpus: 28 of 28 defects, 0 of 17 false alarms. Held-out cases: 10 of 10, 0 of 5. Neither is blind any more.
- **This rerun first showed 23 of 28.** A new rule had hidden small history edits. It was fixed before these numbers.
- Blind sets written by other agents: 25 of 30 defects and 1 false alarm in 30, with `--max-waste 10`. [Details](REAL_AGENTS.md#false-alarms)
- Costs of adding caching are the same as before, within 1 point.


**We wrote ctxcache, the cases, and the judge.** Read these results with that in mind. The suite is a separate package in [`conformance/`](../conformance/README.md), it runs without ctxcache, and every table is rebuilt from raw receipts.

Run 2026-12-25. ctxcache 0.6.0 and 0.4.6, prefixwise 0.19.0, langchain-anthropic 1.9.3, LiteLLM 1.115.1, agent-prompt-cache-bench `59623de`. All results are SIMULATED or LOCAL. No provider was called.

## 1. Finding defects

The fair test is the second one. Its 15 cases were written after the code was frozen, and this is the first run.

| | Main corpus: defects found | False alarms | Held-out: defects found | False alarms |
|---|---:|---:|---:|---:|
| ctxcache 0.6.0 | 28 of 28 | 0 of 17 | 10 of 10 | **1 of 5** |
| ctxcache 0.4.6 | 23 of 26 | 10 of 17 | 6 of 8 | 4 of 5 |
| prefixwise | 10 of 25 | 0 of 15 | 4 of 8 | **0 of 5** |
| prefixwise strict | 18 of 25 | 3 of 15 | 6 of 8 | 3 of 5 |

- The main corpus was used to improve ctxcache 0.6.0, so 28 of 28 is what you would expect, not evidence.
- The held-out false alarm (PCC-114) has been fixed since. A rerun gives 0 of 5, and that rerun is no longer held-out evidence.
- Totals differ because tools do not support every case. Unsupported cases are left out and counted in the scorecard.
- prefixwise is built for live traffic through its proxy. We ran it on request files, one of the ways it offers. Its default setting is meant to stay quiet when unsure.

## 2. Adding caching to an app that has none

Input cost, where no caching is 100. Lower is better. Only cases that every tool could run.

| | Main corpus, 34 cases | Held-out, 12 cases |
|---|---:|---:|
| ctxcache 0.6.0 `optimize` | 67 | 68 |
| prefixwise | 77 | 72 |
| ctxcache 0.6.0 `safe` (default) | 73 | 74 |
| ctxcache 0.4.6 `safe` | 78 | 79 |
| Provider caching set by hand | 82 | 78 |
| LangChain middleware | 82 | 78 |
| LiteLLM injection | 82 | 78 |
| No caching, or agent-prompt-cache-bench | 100 | 100 |

**On the held-out cases prefixwise beat ctxcache's default mode.** `optimize` cost less, because it moves text, which needs a human look.

These are averages over test cases, many of them broken on purpose. They are not what your app will save. A stable prompt gets the same result from all of these tools.

## 3. Keeping the request intact

No tool lost or changed content, with one exception: **ctxcache 0.4.6 `optimize` dropped system text in PCC-046.** 0.6.0 does not.

## 4. Pricing a usage record

ctxcache 0.6.0 and LiteLLM priced 8 of 8 correctly. ctxcache 0.4.6 priced 2 and had no price for the models in the other 6.

## 5. Unmodified apps

ctxcache 0.6.0 and prefixwise both judged the stable apps healthy and caught the clock and the missing marker. With a user name in the prompt, ctxcache failed the app and prefixwise passed it. prefixwise's mock provider ran the app's money-sending tool by default. ctxcache runs tools only with `--call-tools`.

## When another tool is the better choice

- **LangChain with a stable prompt:** use its middleware.
- **Already on LiteLLM:** use its injection.
- **Live traffic, any language, or a self-hosted model:** use prefixwise.
- **One prompt, one team:** fix it by hand.

## Reproduce

```bash
cd conformance
./setup_tools.sh
pip install -e .
pcc run --systems systems.toml --out results/mine
pcc report results/2026-12-25-v1/receipts.jsonl --check
pcc report results/2026-12-25-heldout-1/receipts.jsonl --check
```

Scorecards: [main](../conformance/results/2026-12-25-v1/scorecard.md), [held-out, first run](../conformance/results/2026-12-25-heldout-1/scorecard.md), [held-out after the fix](../conformance/results/2026-12-25-heldout-1-after-fix/scorecard.md). For 0.8.0: [main](../conformance/results/2026-12-27-v1/scorecard.md), [held-out](../conformance/results/2026-12-27-heldout-1-again/scorecard.md).

The older lab, which includes the live Claude calls, is in [LAB_FINDINGS.md](LAB_FINDINGS.md).
