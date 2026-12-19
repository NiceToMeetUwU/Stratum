"""Helpers shared by the demo seeds: the features' seed.py files and backend/app/seed/
(ARCHITECTURE §6).

Most seeds insert their rows directly, with fixed IDs and dates; footprint imports go
through the footprints service instead. Seeds never commit (run_seed() commits once) and
stay idempotent. Table and column names passed here are constants from the seed
modules, never user input.
"""
from typing import Any, Dict, Iterable, Sequence

from .db import Connection

# created_at of seeded rows that have no date of their own in the demo story.
SEED_CREATED_AT = "2023-01-01T00:00:00Z"


def table_is_empty(conn: Connection, table: str) -> bool:
    """The first cast's guard: its seeds only fill tables that have no rows yet."""
    return conn.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone() is None


def insert_rows(conn: Connection, table: str, columns: Sequence[str], rows: Iterable[Sequence[Any]],
                skip_existing: bool = False) -> None:
    """Bulk INSERT of `rows` (tuples in `columns` order). skip_existing adds ON CONFLICT DO
    NOTHING, for the additive second cast (backend/app/seed/kanto/)."""
    sql = f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({', '.join('?' for _ in columns)})"
    if skip_existing:
        sql += " ON CONFLICT DO NOTHING"
    conn.executemany(sql, list(rows))


def users_by_id(conn: Connection) -> Dict[str, Dict[str, Any]]:
    """Every user row by id (seeds hand them to role_service.role_for)."""
    return {r["id"]: dict(r) for r in conn.execute("SELECT * FROM users")}
