"""SQLite access helpers (stdlib sqlite3, no ORM).

- get_conn(): new connection (Row factory, foreign keys on).
- conn_dep: FastAPI dependency, one connection per request, closed afterwards.
- migrate(conn): apply backend/app/db/migrations/*.sql in filename order, once each.
- transaction(conn): `with transaction(conn): ...` commits or rolls back.
"""
import sqlite3
from contextlib import contextmanager
from typing import Any, Dict, Iterable, Iterator, List, Optional

from . import config
from .ids import now_iso


def get_conn() -> sqlite3.Connection:
    path = config.db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    # check_same_thread=False: FastAPI may run a dependency's setup and teardown
    # on different threadpool threads; each request still owns its connection.
    conn = sqlite3.connect(str(path), timeout=10, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def conn_dep() -> Iterator[sqlite3.Connection]:
    """FastAPI dependency: `conn: sqlite3.Connection = Depends(conn_dep)`."""
    conn = get_conn()
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def migrate(conn: sqlite3.Connection) -> List[str]:
    """Apply pending migrations; returns the versions applied in this call."""
    conn.execute("PRAGMA journal_mode = WAL")  # readers don't block the writer (chat WS)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        " version TEXT PRIMARY KEY, applied_at TEXT NOT NULL)"
    )
    done = {r["version"] for r in conn.execute("SELECT version FROM schema_migrations")}
    applied = []
    for path in sorted(config.MIGRATIONS_DIR.glob("*.sql")):
        if path.name in done:
            continue
        conn.executescript(path.read_text(encoding="utf-8"))
        conn.execute(
            "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
            (path.name, now_iso()),
        )
        conn.commit()
        applied.append(path.name)
    return applied


def delete_database() -> None:
    """Remove the DB file (and WAL side files). Used when STRATUM_RESET_DB=1."""
    base = config.db_path()
    for suffix in ("", "-wal", "-shm", "-journal"):
        p = base.with_name(base.name + suffix)
        if p.exists():
            p.unlink()


def row_to_dict(row: Optional[sqlite3.Row]) -> Optional[Dict[str, Any]]:
    return dict(row) if row is not None else None


def rows_to_dicts(rows: Iterable[sqlite3.Row]) -> List[Dict[str, Any]]:
    return [dict(r) for r in rows]
