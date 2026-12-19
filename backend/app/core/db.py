"""PostgreSQL access helpers (psycopg 3, no ORM). The database is Supabase Postgres.

- get_conn(): a pooled connection (rows behave like dicts; close() returns it to the pool).
- conn_dep: FastAPI dependency, one connection per request, released afterwards.
- transaction(conn): `with transaction(conn): ...` commits or rolls back.
- connect(url): an unpooled connection (seeding a scratch database, tests, tooling).

The schema is NOT created here: it lives in supabase/migrations/ and is applied with
the Supabase CLI (`supabase db push`, `supabase migration up`, `supabase db reset`).

Placeholders: feature SQL uses `?` (positional) and `:name` (named); they are translated
to psycopg's `%s` / `%(name)s` by a small scanner that skips string literals, quoted
identifiers, comments and `::` casts, and literal `%` is escaped. Write PostgreSQL otherwise.
"""
import threading
from contextlib import contextmanager
from functools import lru_cache
from typing import Any, Callable, Dict, Iterable, Iterator, List, Mapping, Optional, Sequence
from urllib.parse import urlparse

import psycopg
from psycopg.types.numeric import FloatLoader
from psycopg_pool import ConnectionPool

from . import config

# Tables owned by the app: missing_tables() checks them, reset_database() empties them.
APP_TABLES = (
    "capsule_unlocks", "capsule_reactions", "capsule_comments", "capsules",
    "footprint_points", "footprint_imports",
    "chat_popup_messages", "chat_popups", "chat_messages", "reviews", "stamp_collections", "place_unlocks",
    "daily_picks", "daily_pick_runs", "places", "merchants",
    "friend_requests", "friendships", "sessions", "users", "schema_migrations",
)


# ---- rows ----------------------------------------------------------------------
class Row(dict):
    """A result row: a dict keyed by column name that also allows row[0]-style access."""

    __slots__ = ("_values",)

    def __init__(self, names: Sequence[str], values: Sequence[Any]) -> None:
        super().__init__(zip(names, values))
        self._values = tuple(values)

    def __getitem__(self, key: Any) -> Any:
        if isinstance(key, int):
            return self._values[key]
        return super().__getitem__(key)


def _row_factory(cursor: "psycopg.Cursor[Any]") -> Callable[[Sequence[Any]], Row]:
    names = [c.name for c in cursor.description or ()]
    return lambda values: Row(names, values)


# ---- placeholder translation ----------------------------------------------------
def _is_ident_start(ch: str) -> bool:
    return ch.isalpha() or ch == "_"


def _is_ident_char(ch: str) -> bool:
    return ch.isalnum() or ch == "_"


@lru_cache(maxsize=1024)
def translate_sql(sql: str) -> str:
    """sqlite3 paramstyle -> psycopg paramstyle (see module docstring)."""
    out: List[str] = []
    i, n = 0, len(sql)
    while i < n:
        ch = sql[i]
        if ch == "%":
            out.append("%%")
            i += 1
        elif ch in ("'", '"'):  # string literal / quoted identifier; '' and "" escape
            j = i + 1
            while j < n:
                if sql[j] == ch:
                    if j + 1 < n and sql[j + 1] == ch:
                        j += 2
                        continue
                    break
                j += 1
            out.append(sql[i:j + 1].replace("%", "%%"))
            i = j + 1
        elif sql.startswith("--", i):
            j = sql.find("\n", i)
            j = n if j == -1 else j
            out.append(sql[i:j].replace("%", "%%"))
            i = j
        elif sql.startswith("/*", i):
            j = sql.find("*/", i + 2)
            j = n if j == -1 else j + 2
            out.append(sql[i:j].replace("%", "%%"))
            i = j
        elif sql.startswith("::", i):  # type cast, not a named parameter
            out.append("::")
            i += 2
        elif ch == "?":
            out.append("%s")
            i += 1
        elif ch == ":" and i + 1 < n and _is_ident_start(sql[i + 1]):
            j = i + 1
            while j < n and _is_ident_char(sql[j]):
                j += 1
            out.append(f"%({sql[i + 1:j]})s")
            i = j
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _params(params: Any) -> Any:
    if params is None:
        return ()
    if isinstance(params, (list, tuple, dict)):
        return params
    return tuple(params)  # generators and other iterables


# ---- connections ------------------------------------------------------------------
class Connection:
    """Thin wrapper over a psycopg connection with the small API the code uses:
    execute / executemany / commit / rollback / close / in_transaction.

    A transaction starts implicitly at the first statement and is discarded (rolled
    back) by close() unless it was committed.
    """

    def __init__(self, raw: psycopg.Connection, release: Optional[Callable[[psycopg.Connection], None]] = None):
        self._raw = raw
        self._release = release
        self._closed = False

    @property
    def in_transaction(self) -> bool:
        return self._raw.info.transaction_status != psycopg.pq.TransactionStatus.IDLE

    def execute(self, sql: str, params: Any = None) -> "psycopg.Cursor[Row]":
        return self._raw.execute(translate_sql(sql), _params(params))

    def executemany(self, sql: str, seq_of_params: Iterable[Any]) -> "psycopg.Cursor[Row]":
        cur = self._raw.cursor()
        rows = [_params(p) for p in seq_of_params]
        if rows:
            cur.executemany(translate_sql(sql), rows)
        return cur

    def commit(self) -> None:
        self._raw.commit()

    def rollback(self) -> None:
        self._raw.rollback()

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            if not self._raw.closed:
                self._raw.rollback()  # never leak an open (uncommitted) transaction
        finally:
            # Always hand a pooled connection back, also one the server dropped: the pool
            # discards and replaces it. Skipping it would take one pool slot for good.
            if self._release is not None:
                self._release(self._raw)
            else:
                self._raw.close()


def _configure(raw: psycopg.Connection) -> None:
    # numeric (e.g. ROUND(AVG(x), 2)) -> float: JSON can't encode Decimal.
    raw.adapters.register_loader("numeric", FloatLoader)


def _connect_kwargs() -> Dict[str, Any]:
    # prepare_threshold=None: no server-side prepared statements, so the Supabase
    # transaction pooler (port 6543) works as well as the session pooler / direct host.
    return {"row_factory": _row_factory, "prepare_threshold": None, "connect_timeout": 10}


def connect(url: Optional[str] = None) -> Connection:
    """New unpooled connection to `url` (default: config.database_url())."""
    raw = psycopg.connect(url or config.database_url(), **_connect_kwargs())
    _configure(raw)
    return Connection(raw)


_pool = None
_pool_lock = threading.Lock()


def _get_pool():
    global _pool
    with _pool_lock:
        if _pool is None:
            _pool = ConnectionPool(
                config.database_url(),
                min_size=1,
                max_size=config.db_pool_size(),
                kwargs=_connect_kwargs(),
                configure=_configure,
                open=True,
                name="stratum",
            )
        return _pool


def close_pool() -> None:
    """Close every pooled connection (app shutdown, end of the test session)."""
    global _pool
    with _pool_lock:
        if _pool is not None:
            _pool.close()
            _pool = None


def get_conn() -> Connection:
    pool = _get_pool()
    return Connection(pool.getconn(), release=pool.putconn)


def conn_dep() -> Iterator[Connection]:
    """FastAPI dependency: `conn: Connection = Depends(conn_dep)`."""
    conn = get_conn()
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def transaction(conn: Connection) -> Iterator[Connection]:
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise


# ---- schema checks / reset ------------------------------------------------------------
def missing_tables(conn: Connection) -> List[str]:
    """App tables that do not exist yet (the migrations have not been applied)."""
    rows = conn.execute(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'"
    ).fetchall()
    present = {r["table_name"] for r in rows}
    conn.rollback()
    return [t for t in APP_TABLES if t not in present]


class DatabaseNotReady(RuntimeError):
    """The database is unreachable or lacks the schema; the message says what to do."""


def open_checked(url: str) -> Connection:
    """A new (unpooled) connection to `url` whose schema has every app table; raises
    DatabaseNotReady otherwise. Used by the server start-up and the seed command, so a
    misconfigured DATABASE_URL fails fast with a clear message instead of a pool timeout."""
    host = urlparse(url).hostname or "?"
    try:
        conn = connect(url)
    except Exception as exc:
        raise DatabaseNotReady(
            f"Cannot connect to the database at host {host!r}: {exc.__class__.__name__}. "
            "Set DATABASE_URL in .env (see .env.example), or start the local stack "
            "with `npx supabase start`."
        ) from None
    missing = missing_tables(conn)
    if missing:
        conn.close()
        raise DatabaseNotReady(
            "Database schema is missing tables (%s). Apply supabase/migrations/ first: "
            "`supabase db reset` (local) or `supabase db push` (linked project)." % ", ".join(missing)
        )
    return conn


def is_local_url(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return host in ("localhost", "127.0.0.1", "::1", "host.docker.internal")


def reset_database(conn: Connection, keep_usernames: Sequence[str] = ()) -> List[str]:
    """Delete every app row (seed --reset). Commits. The schema is kept.

    keep_usernames (seed --reset --keep-user): those accounts survive with what is theirs
    alone (sessions, footprints, capsules, chat messages, friendships among them); every
    other account goes with everything it owns (every foreign key to users cascades), and
    so do every place (with its reviews, unlocks and collections), every daily pick and the
    seed markers. Returns the kept usernames that exist."""
    if not keep_usernames:
        conn.execute(f"TRUNCATE {', '.join(APP_TABLES)} RESTART IDENTITY CASCADE")
        conn.commit()
        return []
    names = list(keep_usernames)
    marks = placeholders(len(names))
    kept = [r["username"] for r in conn.execute(
        f"SELECT username FROM users WHERE username IN ({marks}) ORDER BY username", names)]
    conn.execute(f"DELETE FROM users WHERE username IS NULL OR username NOT IN ({marks})", names)
    for table in ("places", "merchants", "daily_picks", "daily_pick_runs", "schema_migrations"):
        conn.execute(f"DELETE FROM {table}")
    conn.commit()
    return kept


def placeholders(n: int) -> str:
    """'?,?,?' for an `IN (...)` list of n values."""
    return ",".join("?" * n)


def update_by_id(conn: Connection, table: str, row_id: str, values: Mapping[str, Any]) -> None:
    """UPDATE table SET col = ?, ... WHERE id = ?. Does nothing when `values` is empty.
    The table and column names go into the SQL text: pass fixed, whitelisted names only."""
    if values:
        assignments = ", ".join(f"{col} = ?" for col in values)
        conn.execute(f"UPDATE {table} SET {assignments} WHERE id = ?", (*values.values(), row_id))


def row_to_dict(row: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    return dict(row) if row is not None else None


def rows_to_dicts(rows: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [dict(r) for r in rows]
