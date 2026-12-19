"""Demo seed runner. Order matters (docs/ARCHITECTURE.md §6):
users -> footprints -> discover -> capsules -> chat -> kanto (the second cast) -> stamps.
Every seed is idempotent; shared helpers live in core/seeding.py.
footprints must run before discover: review roles use the 'frequent place' rule,
which reads footprint_points. stamps runs last: it ranks today's stamps and hidden
gems from every seeded place and review.

Seeding is its own step (`python -m backend.app.seed`, see cli.py); the server only
reads seed_status() on start-up and never writes demo data.

Seeds only fill empty tables, so a database seeded by an older version keeps its
old demo content. run_seed records SEED_CONTENT_VERSION (a row in
public.schema_migrations, which now only holds seed markers; Supabase tracks schema
migrations itself) when it seeds a fresh database, and logs a warning when an
existing database lacks it: run `python -m backend.app.seed --reset` once.
"""
from typing import Literal

import logging

from ..core.db import Connection
from ..core.ids import now_iso
from ..core.seeding import table_is_empty
from ..features.capsules import seed as capsules_seed
from ..features.chat import seed as chat_seed
from ..features.discover import seed as discover_seed
from ..features.footprints import seed as footprints_seed
from ..features.stamps import seed as stamps_seed
from . import kanto as kanto_seed
from . import users as users_seed

log = logging.getLogger("stratum.seed")

# kanto_seed (the second cast) is additive and runs after the first cast: it fills its own fixed-ID
# rows even when the first cast's tables are already seeded, so existing databases pick it up
# without --reset. stamps_seed runs last: it ranks today's picks from every seeded place.
SEEDS = (users_seed, footprints_seed, discover_seed, capsules_seed, chat_seed, kanto_seed, stamps_seed)

# Bump when the demo content changes in a way an existing database should pick up.
# "seed:en-1" = English demo content + place-relative review roles.
# "seed:en-4" = shorter, more natural demo texts (descriptions, reviews, capsules, chat, bios).
# "seed:en-5" = review roles computed with the 20 km home radius.
SEED_CONTENT_VERSION = "seed:en-5"


def _has_marker(conn: Connection) -> bool:
    return conn.execute(
        "SELECT 1 FROM schema_migrations WHERE version = ?", (SEED_CONTENT_VERSION,)
    ).fetchone() is not None


SeedStatus = Literal["empty", "current", "outdated"]

RESET_HINT = ("Run `python -m backend.app.seed --reset` once to rebuild it with the current "
              "demo data (this deletes every app row).")


def seed_status(conn: Connection) -> SeedStatus:
    """Read-only: "empty" (no users yet), "current" or "outdated" (older demo content)."""
    try:
        if table_is_empty(conn, "users"):
            return "empty"
        return "current" if _has_marker(conn) else "outdated"
    finally:
        conn.rollback()


def run_seed(conn: Connection) -> bool:
    """Seed empty tables and commit once. Returns False when the database holds demo
    content from an older seed version (a warning has been logged)."""
    try:
        fresh = table_is_empty(conn, "users")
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
        "demo content (and review roles from the old rule). " + RESET_HINT
    )
    return False
