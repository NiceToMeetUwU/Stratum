"""Seed runner (docs/ARCHITECTURE.md §6): curated -> stamps.

curated adds the admin account and the places our first user group recommended, each with
the admin's review; stamps runs last and ranks today's stamps and hidden gems from them.
Both are idempotent row by row (fixed IDs), so seeding twice changes nothing and a
database that still has other accounts (seed --reset --keep-user) is filled all the same.

Seeding is its own step (`python -m backend.app.seed`, see cli.py); the server only
reads seed_status() on start-up and never writes seed data.

run_seed records SEED_CONTENT_VERSION (a row in public.schema_migrations, which only
holds seed markers; Supabase tracks schema migrations itself) and logs a warning when a
database with accounts lacks it, for example one that still has the old synthetic demo
cast: run `python -m backend.app.seed --reset` once.
"""
from typing import Literal

import logging

from ..core.db import Connection
from ..core.ids import now_iso
from ..core.seeding import table_is_empty
from ..features.stamps import seed as stamps_seed
from . import curated as curated_seed
from .places import PLACES as _CURATED_PLACES

log = logging.getLogger("stratum.seed")

SEEDS = (curated_seed, stamps_seed)

# Bump when the seed content changes in a way an existing database should pick up.
# "seed:curated-1" = the admin account and the first user group's 112 places (no demo cast).
# "seed:curated-2" = the same, with the other admins' ratings and 46 freely licensed photos.
SEED_CONTENT_VERSION = "seed:curated-2"


def _has_marker(conn: Connection) -> bool:
    return conn.execute(
        "SELECT 1 FROM schema_migrations WHERE version = ?", (SEED_CONTENT_VERSION,)
    ).fetchone() is not None


SeedStatus = Literal["empty", "current", "outdated"]

RESET_HINT = ("Run `python -m backend.app.seed --reset` once to rebuild it with the current "
              "seed data (this deletes every app row; --keep-user NAME keeps an account).")


def seed_status(conn: Connection) -> SeedStatus:
    """Read-only: "empty" (no users yet), "current" or "outdated" (older seed content)."""
    try:
        if table_is_empty(conn, "users"):
            return "empty"
        return "current" if _has_marker(conn) else "outdated"
    finally:
        conn.rollback()


def _only_curated_places(conn: Connection) -> bool:
    """True when every place is a curated one (or there is none): no older seed content."""
    ids = [p[0] for p in _CURATED_PLACES]
    marks = ",".join("?" * len(ids))
    return conn.execute(f"SELECT 1 FROM places WHERE id NOT IN ({marks}) LIMIT 1", ids).fetchone() is None


def run_seed(conn: Connection) -> bool:
    """Seed (row by row, existing rows are kept) and commit once. Returns False when the
    database holds content from an older seed version (a warning has been logged)."""
    try:
        fresh = _only_curated_places(conn)
        for module in SEEDS:
            module.seed(conn)
        if fresh:
            conn.execute(
                "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)"
                " ON CONFLICT (version) DO NOTHING",
                (SEED_CONTENT_VERSION, now_iso()),
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    if _has_marker(conn):
        return True
    log.warning(
        "This database was seeded by an older Stratum version, so it still has the old "
        "demo content (the synthetic cast). " + RESET_HINT
    )
    return False
