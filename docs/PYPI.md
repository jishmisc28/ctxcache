# PyPI long description (draft)

**Out of date since 0.5.0.** `README.md` is the long description. Kept as a record.

Not uploaded. `pyproject.toml` still points `readme` at `README.md`. A human publishes to PyPI.

## Short description

Embeddable context engine that keeps an AI agent's prompt cache warm and proves it with measurements.

## Long description

CtxCache wraps an existing LLM client in-process. It records when a prompt-cache prefix breaks and can put a stable layout back. It is not a gateway.

Numbers are tagged in `docs/CLAIMS.md`.

LIVE, one Kimi K3 session on 2026-11-12: paid $0.95546138 against $2.22368850 uncached, saved $1.26822712. File: `bench/live/2026-11-12-broad.json`.

SIM, updated 2026-12-08: 23.5% input-cost reduction on 20 tasks, 4 frameworks, 2 providers (with OpenAI's real 0.50x cached-input rate). File: `docs/REPORT.md`. Held-out read-share error in that report is 0.00 points MAE. That is not a provider bill and not a forecast.

MICROBENCH: `tests/test_perf.py` checks safe-mode overhead at about 50,000 tokens against a 2 ms p50 budget.

Install: `pip install ctxcache`

Run with no API key: `ctxcache scenarios`
