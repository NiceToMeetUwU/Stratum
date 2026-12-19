"""The curated seed (ARCHITECTURE §6): the admin account and the places it recommends.

One account, `u_admin` ("Stratum", username "admin"), adds every place in places.py as a
local spot (merchant_id NULL, added_by_user_id = u_admin, no description) and writes one
review of each: the place's rating (4 or 5) and its one-line text. The admin is a curator
(users.is_curator, ARCHITECTURE §1 "Curators"), so role_service makes those reviews local
ones and every place is verified, wherever it is: the daily ranking can pick any of them.
It is also a developer account (the location simulator) and a demo account (no password:
only the Admin sign-in picker signs it in, when demo login is on).

Idempotent row by row (fixed IDs, ON CONFLICT DO NOTHING), so it also fills a database
that still has other accounts (seed --reset --keep-user). Never commits.
"""
from typing import List, Sequence

from ..core.areas import area_label_for
from ..core.db import Connection, placeholders
from ..core.seeding import insert_rows
from ..features.users import role_service
from ..features.users.service import make_friends
from .places import PLACES

ADMIN_ID = "u_admin"
# The places and reviews of the first curated list were collected on this day.
CURATED_AT = "2026-12-19T00:00:00.000Z"

ADMIN = {
    "id": ADMIN_ID, "account_type": "member", "display_name": "Stratum", "avatar": "🧭",
    "color": "#0f766e", "home_label": "Tokyo · Ookayama", "home_lat": 35.6048, "home_lng": 139.6839,
    "bio": "Places our first user group loves.", "created_at": CURATED_AT, "username": "admin",
    "is_developer": True, "is_curator": True,
}


def review_id(place_id: str) -> str:
    """The admin's review of a curated place: rev_<place slug>."""
    return "rev_" + place_id[len("plc_"):]


def seed(conn: Connection) -> None:
    insert_rows(conn, "users", tuple(ADMIN), [tuple(ADMIN.values())], skip_existing=True)
    admin = dict(conn.execute("SELECT * FROM users WHERE id = ?", (ADMIN_ID,)).fetchone())
    insert_rows(
        conn, "places",
        ("id", "merchant_id", "added_by_user_id", "name", "category", "description", "lat", "lng",
         "area_label", "hidden_gem", "tags", "photo_url", "expires_at", "created_at"),
        [(pid, None, ADMIN_ID, name, category, "", lat, lng, area_label_for(lat, lng), 0, "[]", None, None,
          CURATED_AT) for pid, name, category, lat, lng, _, _ in PLACES],
        skip_existing=True,
    )
    insert_rows(
        conn, "reviews",
        ("id", "place_id", "user_id", "rating", "body", "author_role", "created_at"),
        [(review_id(pid), pid, ADMIN_ID, rating, text, role_service.role_for(conn, admin, lat, lng), CURATED_AT)
         for pid, _, _, lat, lng, rating, text in PLACES],
        skip_existing=True,
    )


def make_admins(conn: Connection, usernames: Sequence[str]) -> List[str]:
    """Make existing accounts admins (seed --admin NAME, ARCHITECTURE §1 "Admins"): developer
    (the location simulator) and curator (a local everywhere), and a friend of every other
    account, as sign-up makes every new account a friend of the admins. `usernames` are
    stored (normalized) usernames. Returns the ones that exist. Never commits."""
    if not usernames:
        return []
    marks = placeholders(len(usernames))
    rows = conn.execute(
        f"UPDATE users SET is_developer = TRUE, is_curator = TRUE WHERE username IN ({marks}) RETURNING id, username",
        list(usernames),
    ).fetchall()
    everyone = [r["id"] for r in conn.execute("SELECT id FROM users ORDER BY id")]
    for admin in rows:
        for other in everyone:
            if other != admin["id"]:
                make_friends(conn, admin["id"], other)
    return sorted(r["username"] for r in rows)
