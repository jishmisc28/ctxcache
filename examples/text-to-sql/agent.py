"""A small text-to-SQL agent. It runs on SQLite, so you need no warehouse and no key.

    pip install ctxcache anthropic
    ctxcache test --script session.json -- python agent.py             # never hits the cache
    ctxcache test --script session.json -- python agent.py --no-clock  # still never does
    ctxcache test --script session.json -- python agent.py --fixed     # every repeat call does

Two habits break its cache. The prompt starts with a clock, and the table list comes back
in any order, as it may from an INFORMATION_SCHEMA query without ORDER BY.
"""

import random
import sqlite3
import sys
from datetime import datetime, timezone

from anthropic import Anthropic

FIXED = "--fixed" in sys.argv
CLOCK_ON_TOP = not FIXED and "--no-clock" not in sys.argv
TABLES = """orders customers payments refunds products shipments invoices stores suppliers
    returns coupons carts""".split()
COLUMNS = "id customer_id status amount_usd currency region created_at updated_at".split()
QUESTIONS = [
    "What was our revenue by region?",
    "Only the west, please.",
    "How many orders were refunded?",
]
TOOLS = [
    {
        "name": "run_sql",
        "description": "Run one read-only SQL query and return the rows.",
        "input_schema": {
            "type": "object",
            "properties": {"sql": {"type": "string"}},
            "required": ["sql"],
        },
    }
]


def warehouse() -> sqlite3.Connection:
    db = sqlite3.connect(":memory:")
    for table in TABLES:
        db.execute(f"CREATE TABLE {table} ({', '.join(COLUMNS)})")
    rows = [(n, n, "paid", 20 * n, "USD", ["west", "east"][n % 2], "", "") for n in range(1, 9)]
    db.executemany("INSERT INTO orders VALUES (?,?,?,?,?,?,?,?)", rows)
    return db


def schema_text() -> str:
    """What the agent knows about the warehouse, read again on every call."""
    tables = list(TABLES)
    random.shuffle(tables)  # no ORDER BY: the database promises no order
    if FIXED:
        tables.sort()
    lines = []
    for table in tables:
        lines.append(f"TABLE {table}")
        lines += [
            f"  {column}: the {column.replace('_', ' ')} of a row in {table}, never null"
            for column in COLUMNS
        ]
    return "\n".join(lines)


def system_prompt() -> list[dict]:
    text = f"Write SQL for this warehouse. Use only these tables.\n{schema_text()}"
    if CLOCK_ON_TOP:
        text = f"Current time: {datetime.now(timezone.utc).isoformat()}\n{text}"
    return [{"type": "text", "text": text, "cache_control": {"type": "ephemeral"}}]


def run_sql(db: sqlite3.Connection, sql: str) -> str:
    try:
        return str(db.execute(sql).fetchall())
    except sqlite3.Error as error:
        return f"SQL error: {error}"


def user_message(blocks: list[dict]) -> dict:
    """Without a clock on top, the time travels with each new message and stays in the history."""
    if not CLOCK_ON_TOP:
        now = datetime.now(timezone.utc).isoformat()
        blocks = [*blocks, {"type": "text", "text": f"Current time: {now}"}]
    return {"role": "user", "content": blocks}


def with_marker(history: list[dict]) -> list[dict]:
    """Also cache the conversation so far. Changes a copy, so old messages stay as they were."""
    if not FIXED:
        return history
    *old, newest = history
    *blocks, last = newest["content"]
    last = {**last, "cache_control": {"type": "ephemeral"}}
    return [*old, {**newest, "content": [*blocks, last]}]


def main() -> None:
    client, db, history = Anthropic(), warehouse(), []
    for question in QUESTIONS:
        history.append(user_message([{"type": "text", "text": question}]))
        while True:
            reply = client.messages.create(
                model="claude-sonnet-5-6",
                max_tokens=1000,
                system=system_prompt(),
                tools=TOOLS,
                messages=with_marker(history),
            )
            history.append({"role": "assistant", "content": reply.content})
            calls = [block for block in reply.content if block.type == "tool_use"]
            if not calls:
                print(reply.content[0].text)
                break
            results = [
                {"type": "tool_result", "tool_use_id": c.id, "content": run_sql(db, c.input["sql"])}
                for c in calls
            ]
            history.append(user_message(results))


main()
