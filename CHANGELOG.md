# Changelog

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
