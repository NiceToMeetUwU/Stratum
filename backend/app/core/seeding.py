"""Helpers shared by the seeds (backend/app/seed/ and features/stamps/seed.py, ARCHITECTURE §6).

Seeds insert their rows directly, with fixed IDs and dates, never commit (run_seed()
commits once) and stay idempotent. Table and column names passed here are constants from
the seed modules, never user input.
"""
from typing import Any, Iterable, Sequence

from .db import Connection


def table_is_empty(conn: Connection, table: str) -> bool:
    """No rows in `table` yet (seed_status uses it for "empty")."""
    return conn.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone() is None


def insert_rows(conn: Connection, table: str, columns: Sequence[str], rows: Iterable[Sequence[Any]],
                skip_existing: bool = False) -> None:
    """Bulk INSERT of `rows` (tuples in `columns` order). skip_existing adds ON CONFLICT DO
    NOTHING, so a seed can run again and add only the rows that are missing."""
    sql = f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({', '.join('?' for _ in columns)})"
    if skip_existing:
        sql += " ON CONFLICT DO NOTHING"
    conn.executemany(sql, list(rows))

