"""The curated seed (ARCHITECTURE §6): the admin account and the places it recommends.

One account, `u_admin` ("Stratum", username "admin"), adds every place in places.py as a
local spot (merchant_id NULL, added_by_user_id = u_admin, no description) and writes one
review of each: the place's rating (4 or 5) and its one-line text. The admin is a curator
(users.is_curator, ARCHITECTURE §1 "Curators"), so role_service makes those reviews local
ones and every place is verified, wherever it is: the daily ranking can pick any of them.
It is also a developer account (the location simulator) and a demo account (no password:
only the Admin sign-in picker signs it in, when demo login is on).

The other admins (curator accounts, ARCHITECTURE §1 "Admins") rate the places too
(team_reviews): every curated place gets a rating from one of them, about one place in four
from two, so a place has 2 or 3 admin reviews. Those are ratings without text (4 or 5
stars): the seed never writes words in a real person's name. Who rates what is decided per
place from a hash, among whichever admin accounts exist; nothing in the repo names them.

Photos: a curated place with an entry in web/assets/places/credits.json (a freely licensed
photo, 1200 x 750 JPEG, credited to its author) gets photo_url /assets/places/<id>.jpg
(place_photos). Only a place whose photo_url is still empty is updated.

Idempotent row by row (fixed IDs, ON CONFLICT DO NOTHING), so it also fills a database
that still has other accounts (seed --reset --keep-user). Never commits.
"""
import hashlib
import json
from typing import List, Sequence

from ..core import config
from ..core.areas import area_label_for
from ..core.db import Connection, placeholders
from ..core.ids import new_id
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
    place_photos(conn)
    team_reviews(conn)


PHOTO_DIR = config.WEB_DIR / "assets" / "places"
CREDITS_FILE = PHOTO_DIR / "credits.json"


def photo_credits() -> dict:
    """place id -> {author, license, license_url, source_page, title} (credits.json)."""
    if not CREDITS_FILE.is_file():
        return {}
    return json.loads(CREDITS_FILE.read_text(encoding="utf-8"))


def photo_url(place_id: str) -> str:
    return f"/assets/places/{place_id}.jpg"


def place_photos(conn: Connection) -> int:
    """Set photo_url on the curated places that have a credited photo and none yet. Returns
    how many were set. Never commits."""
    curated = {p[0] for p in PLACES}
    ids = sorted(pid for pid in photo_credits() if pid in curated)
    rows = [(photo_url(pid), pid) for pid in ids]
    count = 0
    for url, pid in rows:
        count += conn.execute("UPDATE places SET photo_url = ? WHERE id = ? AND photo_url IS NULL", (url, pid)).rowcount
    return count


# About one place in THIRD_REVIEW_EVERY gets a second team rating (3 admin reviews in all).
THIRD_REVIEW_EVERY = 4


def _hash(*parts: str) -> int:
    return int(hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest(), 16)


def team_raters(place_id: str, team: Sequence[str]) -> List[str]:
    """Which of `team` (admin ids other than ADMIN_ID, sorted) rate this place: one, or two
    for about one place in THIRD_REVIEW_EVERY. Stable for the same team."""
    if not team:
        return []
    h = _hash(place_id)
    count = 2 if len(team) >= 2 and h % THIRD_REVIEW_EVERY == 0 else 1
    start = (h // THIRD_REVIEW_EVERY) % len(team)
    return [team[(start + i) % len(team)] for i in range(count)]


def team_rating(place_id: str, user_id: str, admin_rating: int) -> int:
    """4 or 5: usually the admin's own rating for the place, sometimes the other one."""
    return admin_rating if _hash(place_id, user_id) % 3 else 9 - admin_rating


def team_reviews(conn: Connection) -> int:
    """Ratings by the other admins on the curated places (see the module docstring). A place
    that already has a review by any admin other than ADMIN_ID is left alone, so running
    again, or after a new admin joins, never pushes a place past 3. Returns how many were
    added. Never commits."""
    admins = [dict(r) for r in conn.execute(
        "SELECT * FROM users WHERE is_curator AND account_type = 'member' AND id != ? ORDER BY id", (ADMIN_ID,))]
    if not admins:
        return 0
    by_id = {a["id"]: a for a in admins}
    team = sorted(by_id)
    marks = placeholders(len(team))
    rated = {r["place_id"] for r in conn.execute(
        f"SELECT DISTINCT place_id FROM reviews WHERE user_id IN ({marks})", team)}
    rows = []
    for pid, _, _, lat, lng, rating, _ in PLACES:
        if pid in rated:
            continue
        for user_id in team_raters(pid, team):
            role = role_service.role_for(conn, by_id[user_id], lat, lng)
            rows.append((new_id("rev"), pid, user_id, team_rating(pid, user_id, rating), "", role, CURATED_AT))
    insert_rows(conn, "reviews", ("id", "place_id", "user_id", "rating", "body", "author_role", "created_at"),
                rows, skip_existing=True)
    return len(rows)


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
