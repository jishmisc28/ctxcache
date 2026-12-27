.PHONY: check test contract bench report format install

VENV ?= .venv
PYTHON ?= $(VENV)/bin/python
RUFF ?= $(VENV)/bin/ruff
MYPY ?= $(VENV)/bin/mypy
PYTEST ?= $(VENV)/bin/pytest

install:
	uv pip install -e ".[dev]"

format:
	$(RUFF) format src tests bench
	$(RUFF) check --fix src tests bench

check:
	$(PYTHON) scripts/build_provider_docs.py --check
	$(RUFF) check src tests bench
	$(RUFF) format --check src tests bench
	$(MYPY) --strict src/ctxcache
	$(PYTEST) -m "not contract" tests/

test:
	$(PYTEST) tests/

contract:
	$(PYTEST) -m contract tests/

bench:
	$(PYTHON) -m ctxcache.bench.runner --m0 --verify

report:
	$(PYTHON) -m ctxcache.bench.report
