"""SQLite summary ledger for session and call metrics."""

from __future__ import annotations

import os
import sqlite3
from decimal import Decimal
from pathlib import Path
from typing import Any


class Ledger:
    """Manages SQLite storage of session and call cache performance metrics."""

    def __init__(self, db_path: str | Path | None = None):
        if db_path is None:
            ctxcache_dir = os.environ.get("CTXCACHE_HOME", os.path.expanduser("~/.ctxcache"))
            self.db_path = Path(ctxcache_dir) / "ledger.sqlite"
        else:
            self.db_path = Path(db_path)

        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._get_connection() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY,
                    created_at REAL NOT NULL,
                    total_calls INTEGER NOT NULL DEFAULT 0,
                    total_input INTEGER NOT NULL DEFAULT 0,
                    total_read INTEGER NOT NULL DEFAULT 0,
                    total_write INTEGER NOT NULL DEFAULT 0,
                    total_uncached INTEGER NOT NULL DEFAULT 0,
                    total_output INTEGER NOT NULL DEFAULT 0,
                    cost_usd TEXT NOT NULL DEFAULT '0.0',
                    read_share REAL NOT NULL DEFAULT 0.0
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS calls (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    call_index INTEGER NOT NULL,
                    ts_start REAL NOT NULL,
                    ts_end REAL NOT NULL,
                    provider TEXT NOT NULL,
                    model TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    read_tokens INTEGER NOT NULL,
                    write_tokens INTEGER NOT NULL,
                    uncached_tokens INTEGER NOT NULL,
                    output_tokens INTEGER NOT NULL,
                    cost_usd TEXT NOT NULL,
                    breaks_count INTEGER NOT NULL DEFAULT 0,
                    usage_reported INTEGER NOT NULL DEFAULT 1,
                    priced INTEGER NOT NULL DEFAULT 1,
                    FOREIGN KEY(session_id) REFERENCES sessions(session_id)
                )
                """
            )
            cols = {row["name"] for row in conn.execute("PRAGMA table_info(calls)").fetchall()}
            if "usage_reported" not in cols:
                conn.execute(
                    "ALTER TABLE calls ADD COLUMN usage_reported INTEGER NOT NULL DEFAULT 1"
                )
            if "uncached_cost_usd" not in cols:
                # NULL on rows written before 0.5.0. Reports leave those rows out.
                conn.execute("ALTER TABLE calls ADD COLUMN uncached_cost_usd TEXT")
            if "ts_first_token" not in cols:
                conn.execute("ALTER TABLE calls ADD COLUMN ts_first_token REAL")
            if "priced" not in cols:
                conn.execute("ALTER TABLE calls ADD COLUMN priced INTEGER NOT NULL DEFAULT 1")
            conn.commit()

    def record_call(
        self,
        *,
        session_id: str,
        call_index: int,
        ts_start: float,
        ts_end: float,
        provider: str,
        model: str,
        mode: str,
        read_tokens: int,
        write_tokens: int,
        uncached_tokens: int,
        output_tokens: int,
        cost_usd: Decimal,
        breaks_count: int = 0,
        usage_reported: bool = True,
        priced: bool = True,
        uncached_cost_usd: Decimal | None = None,
        ts_first_token: float | None = None,
    ) -> None:
        """Record call summary into SQLite ledger without prompt content (INV-09)."""
        tot_in = read_tokens + write_tokens + uncached_tokens
        with self._get_connection() as conn:
            # Take the write lock before reading the session row. Without it two
            # processes can read the same total and one call goes missing.
            conn.execute("BEGIN IMMEDIATE")
            # 1. Insert call record
            conn.execute(
                """
                INSERT INTO calls (
                    session_id, call_index, ts_start, ts_end, provider, model, mode,
                    read_tokens, write_tokens, uncached_tokens, output_tokens, cost_usd,
                    breaks_count, usage_reported, priced, uncached_cost_usd, ts_first_token
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    call_index,
                    ts_start,
                    ts_end,
                    provider,
                    model,
                    mode,
                    read_tokens,
                    write_tokens,
                    uncached_tokens,
                    output_tokens,
                    str(cost_usd),
                    breaks_count,
                    1 if usage_reported else 0,
                    1 if priced else 0,
                    str(uncached_cost_usd) if uncached_cost_usd is not None and priced else None,
                    ts_first_token,
                ),
            )

            # 2. Update or insert session summary
            cur = conn.execute("SELECT * FROM sessions WHERE session_id = ?", (session_id,))
            row = cur.fetchone()
            if row is None:
                r_share = float(read_tokens) / tot_in if tot_in > 0 else 0.0
                conn.execute(
                    """
                    INSERT INTO sessions (
                        session_id, created_at, total_calls, total_input, total_read,
                        total_write, total_uncached, total_output, cost_usd, read_share
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        session_id,
                        ts_start,
                        1,
                        tot_in,
                        read_tokens,
                        write_tokens,
                        uncached_tokens,
                        output_tokens,
                        str(cost_usd),
                        r_share,
                    ),
                )
            else:
                new_calls = row["total_calls"] + 1
                new_input = row["total_input"] + tot_in
                new_read = row["total_read"] + read_tokens
                new_write = row["total_write"] + write_tokens
                new_uncached = row["total_uncached"] + uncached_tokens
                new_output = row["total_output"] + output_tokens
                new_cost = str(Decimal(row["cost_usd"]) + cost_usd)
                new_share = float(new_read) / new_input if new_input > 0 else 0.0

                conn.execute(
                    """
                    UPDATE sessions SET
                        total_calls = ?, total_input = ?, total_read = ?,
                        total_write = ?, total_uncached = ?, total_output = ?,
                        cost_usd = ?, read_share = ?
                    WHERE session_id = ?
                    """,
                    (
                        new_calls,
                        new_input,
                        new_read,
                        new_write,
                        new_uncached,
                        new_output,
                        new_cost,
                        new_share,
                        session_id,
                    ),
                )
            conn.commit()

    def list_sessions(self, limit: int = 50) -> list[dict[str, Any]]:
        """Most recent sessions first."""
        with self._get_connection() as conn:
            cur = conn.execute("SELECT * FROM sessions ORDER BY created_at DESC LIMIT ?", (limit,))
            return [dict(row) for row in cur.fetchall()]

    def list_calls(self, session_id: str) -> list[dict[str, Any]]:
        """Return stored call rows for a session. No prompt text is in this table."""
        with self._get_connection() as conn:
            cur = conn.execute(
                "SELECT * FROM calls WHERE session_id = ? ORDER BY call_index, id",
                (session_id,),
            )
            return [dict(row) for row in cur.fetchall()]

    def get_session_summary(self, session_id: str) -> dict[str, Any] | None:
        with self._get_connection() as conn:
            cur = conn.execute("SELECT * FROM sessions WHERE session_id = ?", (session_id,))
            row = cur.fetchone()
            if row is None:
                return None
            return dict(row)
