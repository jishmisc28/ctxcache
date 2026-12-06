"""Built-in example payloads for CtxCache quickstarts and demos.

``LONG_SYSTEM`` is a ~2,400-token stable system prompt that exceeds every
major provider's minimum prompt-cache prefix length (1,024 to 2,048 tokens).
"""

from __future__ import annotations

_SECTION = (
    "SQL & Operations Agent Policy: Always inspect schema metadata before writing "
    "queries. Never issue destructive DDL or DML statements (DROP, TRUNCATE, DELETE, "
    "UPDATE) without explicit human approval. Prefer explicit column lists over "
    "SELECT *, bound every analytical scan with partition filters on event_date, "
    "and format currency values in exact decimal precision. When summarizing "
    "reconciliation exceptions, cite the source table, primary key, expected amount, "
    "actual amount, and variance in cents. Keep answers concise, factual, and free "
    "of filler. Escalate SLA breaches older than 60 minutes to the owning queue.\n"
)

LONG_SYSTEM: str = (
    "You are a concise SQL and operations control assistant.\n\n"
    + "".join(f"Rule {i:02d}: {_SECTION}" for i in range(1, 31))
)

__all__ = ["LONG_SYSTEM"]
