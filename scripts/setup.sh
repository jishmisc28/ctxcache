#!/usr/bin/env bash
# Set up a virtual environment, run every check, and build the quick dashboard.
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -m venv .venv
.venv/bin/pip install --quiet -e ".[dev,sdks]"
.venv/bin/ruff check src tests bench
.venv/bin/mypy --strict src/ctxcache
.venv/bin/python -m pytest -q -m "not contract" tests/
.venv/bin/ctxcache lab run --quick --receipts bench/receipts
