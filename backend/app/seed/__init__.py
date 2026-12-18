"""Demo seed runner. Order matters (docs/ARCHITECTURE.md §6):
users -> footprints -> discover -> capsules -> chat. Every seed is idempotent.
footprints must run before discover: review roles use the 'frequent place' rule,
which reads footprint_points.

Seeds only fill empty tables, so a database seeded by an older version keeps its
old demo content. run_seed records SEED_CONTENT_VERSION (a row in
schema_migrations) when it seeds a fresh database, and logs a warning on start-up
when an existing database lacks it: restart once with STRATUM_RESET_DB=1.
"""
import logging
import sqlite3

from ..core.ids import now_iso
from ..features.capsules import seed as capsules_seed
from ..features.chat import seed as chat_seed
from ..features.discover import seed as discover_seed
from ..features.footprints import seed as footprints_seed
from . import users as users_seed

log = logging.getLogger("stratum.seed")

SEEDS = (users_seed, footprints_seed, discover_seed, capsules_seed, chat_seed)

# Bump when the demo content changes in a way an existing database should pick up.
# "seed:en-1" = English demo content + place-relative review roles.
SEED_CONTENT_VERSION = "seed:en-3"


def _has_marker(conn: sqlite3.Connection) -> bool:
    return conn.execute(
        "SELECT 1 FROM schema_migrations WHERE version = ?", (SEED_CONTENT_VERSION,)
    ).fetchone() is not None


def run_seed(conn: sqlite3.Connection) -> bool:
    """Seed empty tables and commit once. Returns False when the database holds demo
    content from an older seed version (a warning has been logged)."""
    try:
        fresh = conn.execute("SELECT 1 FROM users LIMIT 1").fetchone() is None
        for module in SEEDS:
            module.seed(conn)
        if fresh:
            conn.execute(
                "INSERT OR IGNORE INTO schema_migrations (version, applied_at) VALUES (?, ?)",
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
        "demo content (and review roles from the old rule). Restart once with "
        "STRATUM_RESET_DB=1 to rebuild it with the current English demo data "
        "(this deletes the local database)."
    )
    return False
