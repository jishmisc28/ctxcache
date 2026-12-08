# Changelog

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
