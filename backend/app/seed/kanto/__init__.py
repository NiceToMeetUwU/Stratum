"""Second demo cast: Ookayama, Jiyugaoka and Funabashi (ARCHITECTURE §6 "Second cast").

Eight members and three merchants whose content comes from docs/research/areas/, plus their
trips to Kyoto, Onomichi, Kamakura, Hakone, Kanazawa and Sapporo.

Unlike the first cast's seeds (which skip non-empty tables), this pack is additive: it runs
after them and inserts its own fixed-ID rows when u_tomas does not exist yet. So
`python -m backend.app.seed` adds it to a database that already holds the first cast
(no --reset needed) and is a no-op afterwards. places_funabashi (added later) runs every time and
skips rows that exist, so databases seeded before it existed pick it up the same way.
Never commits (run_seed commits once).
Order matters: people -> trails -> places (review roles read footprints) -> capsules -> chat.
"""
from ...core.db import Connection
from . import capsules, chat, people, places, places_funabashi, trails

MARKER_USER = "u_tomas"


def seed(conn: Connection) -> None:
    if not conn.execute("SELECT 1 FROM users WHERE id = ?", (MARKER_USER,)).fetchone():
        for module in (people, trails, places, capsules, chat):
            module.seed(conn)
    places_funabashi.seed(conn)  # additive on its own: reaches databases seeded before it existed
