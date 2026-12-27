# Claims

Every number in `README.md` is listed here. PyPI uses that file as the long description (`readme = "README.md"` in `pyproject.toml`). The short PyPI description has no numbers.

Tags:

- **LIVE** — a provider call whose receipt is a file in this repo.
- **SIMULATED** (SIM in old rows) — published rules and prices. Not a provider bill.
- **LOCAL** — run on one machine with no provider.
- **PROJECTION** — a LIVE or SIM figure multiplied out. Not a second run. No current claim uses it.
- **MICROBENCH** — a local timing loop. Not a provider latency.

## Public claims that are wrong or unlabelled today

The README is corrected in 0.5.0. The Zenodo record is not yet.

| Claim | Where | Problem | Action |
|---|---|---|---|
| Nova Pro 75.6% saved | Public README, 0.4.6 | The receipt prices writes at $0.80 per million. AWS lists $0. At that price ctxcache made the session about 14 times dearer | Withdrawn in 0.5.0 |
| "42.0 percent net inference cost reduction" | [Zenodo record](https://doi.org/10.5281/zenodo.24462335) | SIMULATED, not labelled as such. Later replaced by 23.5% | A new version with an erratum is planned |
| "100 percent task completion equivalence", "0.00 MAE" | Same record | Measured on traces the project generated | Same |

**Why 42% became 23.5%.** `docs/REPORT.md` said 42.0% until 0.4.6. A price fix for gpt-4o then changed it to 23.5%. Both are SIMULATED, on 20 tasks and one workload shape, with a clock in every prompt. Neither is a saving anyone had. The four framework rows in that report are identical, because the simulator did not run the frameworks.

## New in the README, 0.5.0

| Claim | Label | Source and date | What it does not mean |
|---|---|---|---|
| 20 open-source agents, unmodified. Eight send no marker to Claude by default | SIMULATED provider, real agents | `realworld/results/2026-12-27/results.json`, and the source lines in `realworld/labels.json` | Not every version, model, or setting. OpenAI and Gemini models cache without markers |
| Aider's option does nothing on newer Claude models | LOCAL, read in the code | `aider/coders/base_coder.py:426`, 0.86.2 | Models up to Sonnet 4 work |
| CAMEL can send history in the wrong order | LOCAL, read in the code | `camel/models/base_model.py:539-578`, 0.2.90 | Only after two tool calls in a row |
| The documented option cut input cost by 72% to 77% in five frameworks | SIMULATED | Agno 100 to 28, LangChain, Pydantic AI and Strands 100 to 23, CAMEL 100 to 24. Same results file | Sessions of 7 calls |
| 25 of 30 defects, 1 false alarm in 30, with `--max-waste 10` | SIMULATED | `benchmark/blind-2/first_result.json` | Written by an AI agent of the same model family. Default settings: 22 of 30 and 0 |
| Timestamp at the end, marker on it: 96 at 40 calls. Marker before it: 10 | SIMULATED | `experiments/append-only/results.json`, Claude Sonnet 5.6 | One session shape. Rule from Anthropic's page, no live call |
| Text-to-SQL example: 123, then 122 with the clock moved, then 24 with the tables sorted and the history marked | SIMULATED | `examples/text-to-sql`, Claude Sonnet 5.6, 7 calls | One made-up agent |
| Gemini CLI can change the order of its skills on resume | LOCAL | 5 of 6 starts with an empty disk cache, 0.74.1 | Not seen in calm runs. No live Gemini call |

## From the lab and the benchmark

| Claim | Label | Source and date | Model, sample | What it does not mean |
|---|---|---|---|---|
| Haiku 5.5: 58% input cost saved (57% to 58%), hits 0 of 15 to 15 of 15 | LIVE | `bench/receipts/live/2026-12-24-claude-haiku-5-5.jsonl`. Prices from the [Claude pricing page](https://platform.claude.com/docs/en/about-claude/pricing), 2026-12-24 | Claude Haiku 5.5, 5 sessions of 4 calls | Through Claude Code, which set the markers. Output cost left out |
| Sonnet 5.6: 49% input cost saved (40% to 53%), hits **0 of 5** to 6 of 6 | LIVE | `bench/receipts/live/2026-12-24-claude-sonnet-5-6.jsonl`, same prices | Claude Sonnet 5.6, 3 sessions | The spending limit stopped one session a call early. An earlier summary said 0 of 6. That was wrong |
| 0% saved with no clock | LIVE | Same Haiku file, `static_prefix` | | |
| Simulator agrees with 235 of 235 live calls on hit or miss | LIVE and SIMULATED | `python bench/lab/validate_model.py bench/receipts/live/*.jsonl` | Two Claude models | Claude only. Hit or miss, not token counts |
| 125 broken, 45 healthy, 46 after the fix | SIMULATED | `examples/first-test`, Claude rules read 2026-12-25 | Claude Sonnet 5.6, 3 calls, about 2,400 tokens | One example. Longer sessions save more |
| About 25% extra for writes nobody reads | List price | 1.25 times input: [Anthropic](https://platform.claude.com/docs/en/build-with-claude/prompt-caching), [OpenAI](https://developers.openai.com/api/docs/guides/prompt-caching), 2026-12-25 | | One-hour writes on Claude cost 2 times input |
| Held-out: 10 of 10 defects, 1 false alarm on 5 | LOCAL | `conformance/results/2026-12-25-heldout-1/receipts.jsonl` | 15 cases | We wrote the cases |
| prefixwise 72, ctxcache `safe` 74, `optimize` 68, others 78 | SIMULATED | Same file, 12 common cases | | An average over test cases, not a forecast |

## Older claims, no longer in the README

| Claim | Tag | Source | Date | What it does not mean |
|---|---|---|---|---|
| Paid $0.95546138, uncached $2.22368850, saved $1.26822712 | LIVE | `bench/live/2026-11-12-broad.json` (`actual_usd`, `baseline_usd`, `saved_usd`). Also `docs/BENCH.md`. | 2026-11-12 | One Kimi K3 session (`us.moonshotai.kimi-k3`, GitHub Actions run `43269713464`). Not a monthly bill. Not the 42% table. |
| 2026-11-30 short-prompt pair: Nova Micro, Nova Lite, Nova Pro, and Kimi K3 cache-read on call 2; gpt-oss both calls $0.00014265; run cost $0.00525445 | LIVE | `bench/live/2026-11-30-model-proof.json`. Dollars from `src/ctxcache/data/providers.toml`. Also `docs/BENCH.md`. | 2026-11-30 | AWS CLI Converse calls, not `ctxcache.wrap`. Not a monthly bill. Not the 42% table. Kimi call 1 cost more than its uncached baseline because the write price is 1.25×. |
| Haiku 5.5, one new clock: safe $0.00124700, optimize $0.00035128, difference $0.00089572 | LIVE | `bench/live/2026-11-30-haiku-claude-code.json`. Prices from the Claude pricing page read that day. | 2026-11-30 | One call each. Claude Code set `cache_control`. The library moved the clock. The raw stdout is not in this repo. Not a monthly bill. Not the 42% table. |
| Sonnet 5.5 $0.0152880 vs $0.0062605, Opus 5.5 $0.0305200 vs $0.0124810, Fable 5.2 $0.0609920 vs $0.0244330, session $0.2850687 | LIVE | `bench/live/2026-12-01-claude-models.json` | 2026-12-01 | One fresh clock per model. Claude Code set `cache_control`. The library moved the timestamp. Codex rows in `bench/live/2026-12-01-codex-models.json` changed cached tokens by 0 and have no dollar figure. |
| Sonnet follow-up, both calls read 2,806, `ephemeral_5m_input_tokens` 0, pair cost $0.0084532 | LIVE | `bench/live/2026-12-01-sonnet-marker.json` | 2026-12-01 | The wrapper's 5-minute marker did not reach `claude -p`. The read is the CLI's 1-hour cache. Not a CtxCache saving. |
| Prompt caching cuts input cost and TTFT by up to 90% | none | `README.md` only. No measurement file in this repo. | none | Not a CtxCache result. Not LIVE and not SIM. |
| Pure Python on 3.11+, `tomli` on 3.10 | none | `pyproject.toml` `requires-python = ">=3.10"` and the `tomli` marker. | 2026-11-23 (PyPI 0.3.0) | The badge says 3.10+. The library is not 3.11-only. |
| Added latency under 2.0 ms at 50,000 tokens | MICROBENCH | `tests/test_perf.py` asserts p50 ≤ 2.0 ms and p99 ≤ 5.0 ms, GC disabled, 100 loops. | the commit that contains that test | A budget check. It does not record 0.66 ms. |
| p50 0.66 ms, p99 1.08 ms at 50,000 tokens | MICROBENCH | `docs/STATUS.md` (the NFR-1 note). The test does not freeze these two figures. | the day that status note was written | One machine, GC off. Not a guarantee on another host. |
| 15 cache-break causes | none | `src/ctxcache/data/breaks.yaml` has 15 `code` entries. | the file in this commit | A catalog size. Not a count of breaks seen in production. |
| 42.0% overall input-cost reduction, 4 frameworks × 2 providers, 20 tasks. Now 23.5% | SIM | `docs/REPORT.md` before 0.4.6, frozen 2026-10-19. Command: `python -m ctxcache.bench.runner --m4 --verify`. | 2026-10-19 | Simulator prices for Gemini 2.5 Flash and gpt-4o. Not the Kimi receipt. Not a forecast. |
| Read share 0.0% stock to 48.9% optimize, in that same report | SIM | `docs/REPORT.md` | 2026-10-19 | Session-average read share inside the simulator. Not 100% of tokens on a live provider. |
| Per-row reductions 40.5% (Gemini) and 42.1% (gpt-4o), stock $0.0156 / $0.3201, optimize $0.0093 / $0.1854 | SIM | `docs/REPORT.md` table | 2026-10-19 | The same frozen simulator run, split by provider. The four framework rows repeat the same dollars. |
| 0.00 points MAE on held-out sessions | SIM | `docs/REPORT.md` §3. Target in that file is ≤ 5.0 points. | 2026-10-19 | Fit to traces this repo generated. Not a forecast of a production bill. |
| Tool outputs over 2,000 tokens can be offloaded | none | `src/ctxcache/offload.py` `DEFAULT_OFFLOAD_THRESHOLD_TOKENS = 2000` | the file in this commit | A threshold in code. Not a measured saving. |
| Compaction payback \(k^* \approx 8.0\) calls | SIM | `docs/STATUS.md` milestone note. The formula is `src/ctxcache/compaction.py`. | the day that status note was written | A simulator mean on that milestone. Not a live-provider payback. |
| Optimize turns a 0% hit into 100% prefix reuse on later turns | none | `README.md` description of volatile relocation | none | Describes the intended layout change. The SIM read share in `docs/REPORT.md` is 48.9%, not 100% of input tokens. |
| 2 Nov 2026, two identical 1,699-token gpt-oss prompts, no cached-token field | LIVE | `docs/BENCH.md` rows `bedrock-gptoss-stable-1` and `bedrock-gptoss-stable-2` | 2026-11-02 | Those two calls. Savings on that model are $0 because the cache field was absent. |
| Nova Micro observe, second call: 3,601 cached input tokens and 6 uncached | LIVE | `docs/BENCH.md` row `bedrock-nova-wrap-read`. `docs/DECISIONS.md` D-19. | 2026-11-02 | Token counts only. `providers.toml` had no sourced price for this model when that page was written, so this row is not a dollar claim. |
| 13 invariants | none | `README.md` lists INV-01 through INV-13 | the file in this commit | The list exists. This page does not say each one has a passing test. |
| At most 4 breakpoints; 1-hour entries before 5-minute entries | none | `README.md` INV-11 | the file in this commit | A planner rule stated in the README. Not a measured saving. |

The video length (~81s) is the length of `docs/media/ctxcache-cost-proof.mp4`. It is not a benchmark.
