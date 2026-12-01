# Claims

Every number in `README.md` is listed here. PyPI uses that file as the long description (`readme = "README.md"` in `pyproject.toml`). The short PyPI description has no numbers.

Tags:

- **LIVE** — a provider call whose receipt is a file in this repo.
- **SIM** — the offline simulator. Not a provider bill.
- **PROJECTION** — a LIVE or SIM figure multiplied out. Not a second run.
- **MICROBENCH** — a local timing loop. Not a provider latency.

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
| 42.0% overall input-cost reduction, 4 frameworks × 2 providers, 20 tasks | SIM | `docs/REPORT.md`, frozen 2026-10-19. Command: `python -m ctxcache.bench.runner --m4 --verify`. | 2026-10-19 | Simulator prices for Gemini 2.5 Flash and gpt-4o. Not the Kimi receipt. Not a forecast. |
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
