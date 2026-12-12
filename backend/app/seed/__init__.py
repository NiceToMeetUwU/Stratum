"""Demo seed runner. Order matters (docs/ARCHITECTURE.md §6):
users -> discover -> footprints -> capsules -> chat. Every seed is idempotent.
"""
import sqlite3

from ..features.capsules import seed as capsules_seed
from ..features.chat import seed as chat_seed
from ..features.discover import seed as discover_seed
from ..features.footprints import seed as footprints_seed
from . import users as users_seed

SEEDS = (users_seed, discover_seed, footprints_seed, capsules_seed, chat_seed)


def run_seed(conn: sqlite3.Connection) -> None:
    try:
        for module in SEEDS:
            module.seed(conn)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
