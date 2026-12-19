"""stamps feature: seed step (runs last, after every place and review is seeded).

Ranks today's daily picks from the seeded places, so a freshly seeded database already
has its stamps and hidden gems (docs/ARCHITECTURE.md §1 "Hidden gems & stamps"); the
seeded places' own hidden_gem values are only a starting state. When today is ranked
already, it only makes places.hidden_gem match today's picks again (a seed that added
places to an existing database may have flagged some). Idempotent; never commits.
"""
from ...core.db import Connection
from . import service


def seed(conn: Connection) -> None:
    if not service.ensure_today(conn):
        service.apply_hidden_gems(conn, service.current_day())
