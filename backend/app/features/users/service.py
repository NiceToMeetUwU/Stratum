"""users feature: SQL + business logic.

Transactions: functions here never call conn.commit(). Callers that write
(e.g. create_session) must wrap the call in `with core.db.transaction(conn):`.
"""
import hashlib
import secrets
from typing import Any, Dict, List, Mapping, Optional

from ...core.access import friend_ids_sql
from ...core.db import Connection, row_to_dict, rows_to_dicts, update_by_id
from ...core.geo import bbox_sql, haversine_m, local_date, utc_offset_hours
from ...core.ids import new_id, now_iso, parse_iso
from ...core.schemas import user_public
from ...core.security import hash_token, session_cutoff_iso


def get_user(conn: Connection, user_id: str) -> Optional[Dict[str, Any]]:
    return row_to_dict(conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone())


def list_demo_accounts(conn: Connection) -> List[Dict[str, Any]]:
    """Seed users only (no password_hash, never real accounts), members first, then seed order."""
    return rows_to_dicts(conn.execute(
        "SELECT * FROM users WHERE password_hash IS NULL ORDER BY account_type = 'merchant', seq"
    ))


def get_demo_user(conn: Connection, user_id: str) -> Optional[Dict[str, Any]]:
    """A seed user by id; None for unknown ids and for real accounts."""
    return row_to_dict(conn.execute(
        "SELECT * FROM users WHERE id = ? AND password_hash IS NULL", (user_id,)
    ).fetchone())


# ---- username accounts ------------------------------------------------------------
# Avatar / colour for new accounts, picked from the account id so it stays stable.
NEW_AVATARS = ("🙂", "🐱", "🦊", "🐼", "🐧", "🌻", "🍀", "🌊", "⛰️", "🍙")
NEW_COLORS = ("#2563eb", "#db2777", "#059669", "#d97706", "#7c3aed", "#0891b2", "#dc2626", "#4d7c0f")


def get_user_by_username(conn: Connection, username: str) -> Optional[Dict[str, Any]]:
    """The account with this (already normalized, usernames.normalize_username) username."""
    return row_to_dict(conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone())


def create_account_user(conn: Connection, username: str, password_hash: str,
                        display_name: str, is_shop_owner: bool = False) -> Optional[Dict[str, Any]]:
    """A new member account; None when the (normalized) username is taken. Safe under
    concurrent sign-ups: the unique index on username turns the second INSERT into a no-op.
    No commit."""
    user_id = new_id("u")
    pick = int(hashlib.sha256(user_id.encode("utf-8")).hexdigest(), 16)
    row = conn.execute(
        "INSERT INTO users (id, account_type, display_name, avatar, color, created_at, username, password_hash,"
        " is_shop_owner) VALUES (?, 'member', ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (username) DO NOTHING RETURNING *",
        (user_id, display_name, NEW_AVATARS[pick % len(NEW_AVATARS)],
         NEW_COLORS[pick % len(NEW_COLORS)], now_iso(), username, password_hash, int(is_shop_owner)),
    ).fetchone()
    return row_to_dict(row)


def delete_session(conn: Connection, token: str) -> None:
    conn.execute("DELETE FROM sessions WHERE token = ?", (hash_token(token),))


# ---- profile -------------------------------------------------------------------
_PROFILE_COLUMNS = ("display_name", "avatar", "color", "bio", "home_label", "home_lat", "home_lng",
                    "is_shop_owner")


def update_profile(conn: Connection, user_id: str, changes: Mapping[str, Any]) -> Dict[str, Any]:
    """Set the given profile columns (keys of _PROFILE_COLUMNS only); returns the row."""
    update_by_id(conn, "users", user_id, {c: changes[c] for c in _PROFILE_COLUMNS if c in changes})
    return get_user(conn, user_id)


# ---- friends ----------------------------------------------------------------------
def search_users(conn: Connection, viewer_id: str, query: str, limit: int = 20) -> List[Dict[str, Any]]:
    """Users whose display name contains `query` (case-insensitive), never the viewer,
    each with "friendship": friend | outgoing | incoming | none."""
    pattern = "%" + query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    rows = conn.execute(
        "SELECT u.*,"
        f" CASE WHEN u.id IN {friend_ids_sql(':viewer')} THEN 'friend'"
        " WHEN EXISTS (SELECT 1 FROM friend_requests r WHERE r.from_user_id = :viewer AND r.to_user_id = u.id) THEN 'outgoing'"
        " WHEN EXISTS (SELECT 1 FROM friend_requests r WHERE r.from_user_id = u.id AND r.to_user_id = :viewer) THEN 'incoming'"
        " ELSE 'none' END AS friendship"
        " FROM users u WHERE u.id <> :viewer AND u.display_name ILIKE :pattern"
        " ORDER BY lower(u.display_name), u.seq LIMIT :limit",
        {"viewer": viewer_id, "pattern": pattern, "limit": limit},
    )
    return rows_to_dicts(rows)


def has_request(conn: Connection, from_id: str, to_id: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM friend_requests WHERE from_user_id = ? AND to_user_id = ?", (from_id, to_id)
    ).fetchone() is not None


def friend_requests(conn: Connection, user_id: str) -> Dict[str, List[Dict[str, Any]]]:
    """{"incoming": [...], "outgoing": [...]}, each item {"user": UserPublic, "created_at"},
    newest first."""
    def load(where: str, other: str) -> List[Dict[str, Any]]:
        rows = conn.execute(
            f"SELECT u.*, r.created_at AS request_created_at FROM friend_requests r"
            f" JOIN users u ON u.id = r.{other} WHERE r.{where} = ? ORDER BY r.created_at DESC",
            (user_id,),
        )
        return [{"user": user_public(r), "created_at": r["request_created_at"]} for r in rows]
    return {"incoming": load("to_user_id", "from_user_id"), "outgoing": load("from_user_id", "to_user_id")}


def add_request(conn: Connection, from_id: str, to_id: str) -> None:
    conn.execute(
        "INSERT INTO friend_requests (from_user_id, to_user_id, created_at) VALUES (?, ?, ?)"
        " ON CONFLICT (from_user_id, to_user_id) DO NOTHING",
        (from_id, to_id, now_iso()),
    )


def delete_requests_between(conn: Connection, a: str, b: str) -> int:
    """Remove pending requests in either direction; returns how many were removed."""
    cur = conn.execute(
        "DELETE FROM friend_requests WHERE (from_user_id = ? AND to_user_id = ?)"
        " OR (from_user_id = ? AND to_user_id = ?)",
        (a, b, b, a),
    )
    return cur.rowcount


def make_friends(conn: Connection, a: str, b: str) -> None:
    """Friendship in both directions (idempotent) and no pending requests left."""
    delete_requests_between(conn, a, b)
    when = now_iso()
    conn.executemany(
        "INSERT INTO friendships (user_id, friend_id, created_at) VALUES (?, ?, ?)"
        " ON CONFLICT (user_id, friend_id) DO NOTHING",
        [(a, b, when), (b, a, when)],
    )


def befriend_admins(conn: Connection, user_id: str) -> List[str]:
    """Make user_id a friend of every admin (a curator account, ARCHITECTURE §1 "Admins")
    other than itself; returns their ids. New accounts get this at sign-up. No commit."""
    admins = [r["id"] for r in conn.execute(
        "SELECT id FROM users WHERE is_curator AND id != ? ORDER BY id", (user_id,))]
    for admin_id in admins:
        make_friends(conn, user_id, admin_id)
    return admins


def remove_friend(conn: Connection, a: str, b: str) -> int:
    cur = conn.execute(
        "DELETE FROM friendships WHERE (user_id = ? AND friend_id = ?) OR (user_id = ? AND friend_id = ?)",
        (a, b, b, a),
    )
    return cur.rowcount


def create_session(conn: Connection, user_id: str) -> str:
    """Create a session for user_id and return its token (no commit). Only the token's
    hash is stored (core.security.hash_token)."""
    token = secrets.token_urlsafe(32)
    # Housekeeping: drop expired tokens so the table doesn't grow forever.
    conn.execute("DELETE FROM sessions WHERE created_at < ?", (session_cutoff_iso(),))
    conn.execute(
        "INSERT INTO sessions (token, user_id, created_at) VALUES (?, ?, ?)",
        (hash_token(token), user_id, now_iso()),
    )
    return token


def list_friends(conn: Connection, user_id: str) -> List[Dict[str, Any]]:
    return rows_to_dicts(conn.execute(
        "SELECT u.* FROM friendships f JOIN users u ON u.id = f.friend_id"
        " WHERE f.user_id = ? ORDER BY f.seq",
        (user_id,),
    ))


def count_footprint_days_near(
    conn: Connection, user_id: str, lat: float, lng: float, radius_m: float
) -> int:
    """Distinct local dates on which the user's own footprint points fall within radius_m.

    "Local" date = core.geo.local_date at the place's offset (the app-wide rule), so a
    Kyoto visit at 08:00 JST counts as that day, not the previous UTC day.
    """
    box_sql, box_params = bbox_sql(lat, lng, radius_m)
    rows = conn.execute(
        "SELECT lat, lng, recorded_at FROM footprint_points WHERE user_id = ? AND " + box_sql,
        [user_id] + box_params,
    )
    offset = utc_offset_hours(lng)
    days = set()
    for r in rows:
        if haversine_m(lat, lng, r["lat"], r["lng"]) > radius_m:
            continue
        try:
            recorded = parse_iso(r["recorded_at"])
        except ValueError:
            continue  # tolerate a malformed imported timestamp
        if recorded is not None:
            days.add(local_date(recorded, offset_hours=offset))
    return len(days)
