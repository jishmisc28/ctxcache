# Changelog

## 0.5.1

Documentation only. The code behaves as in 0.5.0.

- New README: install, first run, how to read the result, and every option in one place, with two diagrams.
- The pages that compared ctxcache with similar tools are gone. The benchmark no longer includes one of the tools it ran.

## 0.5.0

Everything since 0.4.6. While it was being built, parts of this version were called 0.6.0 and 0.8.0. Some recorded results carry those names.

If you use `optimize`: lines that also contain an instruction are no longer moved, so some prompts that used to hit the cache will not until you put the clock on its own line. This is deliberate.

**Added**

- `ctxcache test`: tells you whether your app's prompt cache works, with no key and no code change. Python, Node, saved requests, or a function.
- `ctxcache verify`: tells you whether a caching tool, any tool, changed your requests.
- `ctxcache test` splits the input cost of a whole session by cause. The parts add up to the total. New causes: an entry that expired in a pause, sub-agents started side by side, a turn longer than the lookback window, a changed setting, the conversation sent again under another prompt, a shortened history, and entries nobody read.
- For each cause with a safe change, the test applies it to your own requests, prices the session again, and compares the content. It also says when a change does not pay.
- `--script FILE` answers with replies you write, so an unmodified agent runs a whole session without a key. Works for Anthropic, OpenAI Chat and Responses, Gemini, and Bedrock Converse.
- `--max-waste PERCENT` fails a CI step when too much of the cost could have been avoided.
- `realworld/`: 20 open-source agents, pinned, run with one command. [What we found](docs/REAL_AGENTS.md)
- Price for Gemini 3.8 Flash.
- `ctxcache providers`: the rules this version works from, with source, date, and confidence.
- `conformance/`: a separate suite that tests ctxcache and other tools on the same cases.
- Prices for Gemini 4 models.
- Markers follow how the prompt is used: none on text that keeps changing, 1 hour when calls are more than 5 minutes apart, and growing conversations are marked.
- Explicit breakpoints for GPT-5.6 and later, and `cachePoint` for Amazon Nova.
- Direct support for boto3 `converse` and `converse_stream`, Gemini `system_instruction` and streaming, OpenAI's developer role, and Responses `instructions`.
- `ctxcache lab`: benchmark, dashboard, cost calculator, model table, and live runs with a spending limit.
- Prices for 29 more models.
- `ctxcache report` shows what the calls would have cost without caching.
- `examples/text-to-sql`: an agent whose cache stays broken after its clock is fixed.
- [Does moving the timestamp to the end fix the cache?](docs/TIMESTAMP_AT_THE_END.md), with an experiment you can rerun.
- [Why is my prompt cache not working?](docs/PROMPT_CACHE_NOT_WORKING.md)

**Fixed**

- A tool result written once as text and once as a one-item list was reported as `history_rewritten`. Found on mini-swe-agent.
- Tool calls in OpenAI histories were missing from the token counts.
- A run of parallel tool calls now counts as one lookback position, as Anthropic documents.
- On Claude, a change of thinking, effort, or tool choice, and the first image, now lose the cached messages.
- A new conversation that starts with other tools was reported as a changed tool list.
- One edited word in a long old message was counted as new text, so its waste showed as zero.
- `verify` called a correctly moved clock lost content when the clock was an ISO time.
- With `--max-waste`, an unused script step now fails the check. It used to pass on a shortened session.
- Independent questions, new conversations, sub-agents, and one-off calls were reported as `history_rewritten`, and `ctxcache check` failed on them.
- `optimize` moved text even when a cache hit costs more than a miss (Amazon Nova), or when the prompt was too short to cache.
- Two prompt variants used in turn were reported as a broken cache.
- GPT-6.2 and later put top-level `instructions` after the input. The simulator now knows, and `ctxcache test` warns about it.
- The mock Anthropic provider gave cache hits to requests without markers.
- Clocks with fractions of a second were only partly recognised.

**Changed**

- A loss that is rare and worth under 5% of the input cost is shown as minor and does not fail the check.
- A history that was summarised is shown as a cost, and not as a defect.
- `safe` restores the first JSON key order of a tool that is otherwise equal.
- Removed the `unsorted_json_dumps` rule from `ctxcache doctor`. It was wrong in 40 of 40 sampled findings.
- A `prompt_cache_key` you set yourself is kept.
- The ledger has two new columns. Old ledgers are upgraded when opened.
- Running the tests no longer rewrites `docs/REPORT.md`.

**Fixed: what the model receives**

- `safe` could drop or duplicate tools that have no name, such as `web_search`.
- `optimize` could move an instruction out of the system prompt when it mentioned a date, `main`, a commit, or a session.
- A repeated question got the time from the first time it was asked, and a tool loop kept the time from when it started.
- Two long messages that differed only in the middle had the same fingerprint, so rewritten history went unnoticed.
- `ctxcache.session()` was ignored and `ctxcache.volatile()` text was dropped.
- Text blocks added to a list-shaped message had no `type`, which Anthropic rejects.
- `with client.messages.create(stream=True) as s` did not work.

**Fixed: cost**

- A cache write that nobody read was shown as zero savings. It is now shown as a loss.
- OpenAI cache writes, Gemini thinking tokens, long-prompt prices, and dated model names are priced correctly.
- The README said Nova Pro saved 75.6%. That compared a price for writes that AWS does not charge. It is removed. See `docs/LAB_FINDINGS.md`.

## 0.4.6rc1 (release candidate)

- Fixed 9 audit bugs reported by Artur Onysko (`@resonance-null`) in commit `d440399`: Anthropic 5m vs 1h cache-write pricing (`ephemeral_5m_input_tokens` / `ephemeral_1h_input_tokens`), OpenAI Responses API detection and usage parsing, sync/async Anthropic streaming usage accumulation across `message_start` and `message_delta`, per-`session_id` `PrefixGuard` isolation, `cache_control.ttl` expiry reporting (`ttl_expired`), non-mutating `observe` mode `system_changed` logging, compaction payback first-continuation write accounting, native `record=True` trace replay, and `CTXCACHE_TRACE_DIR` support in `ctxcache report --session`.
- Fixed `ctxcache doctor` false positives: `unstable_tool_order` now fires only when a set is passed into `tools=` (not membership checks), and `volatile_in_system_prompt` distinguishes date-only `strftime`/`today` calls (`low`, at most one miss/day) from per-call timestamps (`high`).
- Added live and official provider `docs-example` response fixtures under `tests/fixtures/real/` locked by `tests/test_real_provider_fixtures.py` and `scripts/live_capture_check.py`. Amazon Nova Pro on Bedrock Converse (non-streaming, sync streaming, and async streaming) is verified live. OpenAI Chat Completions and Responses are tested against documented response examples, not yet against live calls.

## 0.4.4

- Added `ctxcache doctor [path]` static AST scanner for clocks in system prompts, unstable tool ordering, and `json.dumps` without `sort_keys=True` (no API key required).
- Fixed `ctxcache.integrations.openai_agents.set_default_openai_client` to forward the wrapped client to `agents.set_default_openai_client`.
- Fixed `CtxCacheMiddleware` (LangGraph) to persist restored first-seen tool order back into `state["tools"]` and removed the inaccurate `cache_control` docstring claim.
- Replaced retired `claude-3-5-sonnet-20241022` model IDs with `claude-sonnet-4-5`, added current Anthropic model pricing entries, and locked README examples to CI tests.
- Removed internal planning folders and root HTML exports from the public repository and tightened the README to lead with `ctxcache doctor .` and live clock-move results.

## 0.4.3

- `__version__` matches the package version.
- The README leads with install and demo. Measurements that did not go through the wrapper are in their own section. The 42% figure stays in the SIM section.
- An accounting error after the provider answers is logged and does not raise.
- OpenAI `prompt_cache_key` is sent only when the caller passes `session_id`.

## 0.4.2

- `safe` and `optimize` write one Anthropic `cache_control` marker on the system block. The system text stays the same. `observe` does not write it.
- README records the Sonnet, Opus, and Fable clock prices, and the Codex runs where a clock left the cached-token count unchanged.

## 0.4.1

- Anthropic `input_tokens` is the uncached tail. A cache read no longer raises after the provider has answered.
- A recording error on a normal call returns the provider response.
- `safe` mode does not write Anthropic `cache_control`. The README says so.
- The README records the one Haiku clock comparison from 2026-11-30.

## 0.4.0

- `ctxcache demo` runs offline: three named cache breaks, a simulator price, then the fix.
- `ctxcache check` fails when a local run records a user-caused prefix break. An empty run fails unless `--allow-empty`.
- `ctxcache report` prints one row per turn from the ledger.
- README numbers are tagged in `docs/CLAIMS.md`. Limits are in `docs/LIMITS.md`.
