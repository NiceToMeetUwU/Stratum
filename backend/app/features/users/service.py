"""users feature: SQL + business logic.

Transactions: functions here never call conn.commit(). Callers that write
(e.g. create_session) must wrap the call in `with core.db.transaction(conn):`.
"""
import hashlib
import math
import secrets
from datetime import timedelta
from typing import Any, Dict, List, Optional

from ...core.db import Connection, row_to_dict, rows_to_dicts
from ...core.geo import bbox_sql, haversine_m
from ...core.ids import new_id, now_iso, parse_iso
from ...core.security import session_cutoff_iso


def get_user(conn: Connection, user_id: str) -> Optional[Dict[str, Any]]:
    return row_to_dict(conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone())


def list_demo_accounts(conn: Connection) -> List[Dict[str, Any]]:
    """Seed users only (never real Supabase accounts), members first, then seed order."""
    return rows_to_dicts(conn.execute(
        "SELECT * FROM users WHERE auth_user_id IS NULL ORDER BY account_type = 'merchant', seq"
    ))


def get_demo_user(conn: Connection, user_id: str) -> Optional[Dict[str, Any]]:
    """A seed user by id; None for unknown ids and for real accounts."""
    return row_to_dict(conn.execute(
        "SELECT * FROM users WHERE id = ? AND auth_user_id IS NULL", (user_id,)
    ).fetchone())


# Avatar / colour for new accounts, picked from the account id so it stays stable.
NEW_AVATARS = ("🙂", "🐱", "🦊", "🐼", "🐧", "🌻", "🍀", "🌊", "⛰️", "🍙")
NEW_COLORS = ("#2563eb", "#db2777", "#059669", "#d97706", "#7c3aed", "#0891b2", "#dc2626", "#4d7c0f")


def get_or_create_account_user(conn: Connection, auth_user_id: str, display_name: str) -> Dict[str, Any]:
    """The profile linked to a Supabase account, created (member) on first login.

    Safe under concurrent first logins: the unique index on auth_user_id makes the
    second INSERT a no-op and both read the same row.
    """
    pick = int(hashlib.sha256(auth_user_id.encode("utf-8")).hexdigest(), 16)
    conn.execute(
        "INSERT INTO users (id, account_type, display_name, avatar, color, created_at, auth_user_id)"
        " VALUES (?, 'member', ?, ?, ?, ?, ?) ON CONFLICT (auth_user_id) DO NOTHING",
        (new_id("u"), display_name, NEW_AVATARS[pick % len(NEW_AVATARS)],
         NEW_COLORS[pick % len(NEW_COLORS)], now_iso(), auth_user_id),
    )
    return dict(conn.execute("SELECT * FROM users WHERE auth_user_id = ?", (auth_user_id,)).fetchone())


def delete_session(conn: Connection, token: str) -> None:
    conn.execute("DELETE FROM sessions WHERE token = ?", (token,))


def create_session(conn: Connection, user_id: str) -> str:
    """Insert a new opaque session token for user_id and return it (no commit)."""
    token = secrets.token_urlsafe(32)
    # Housekeeping: drop expired tokens so the table doesn't grow forever.
    conn.execute("DELETE FROM sessions WHERE created_at < ?", (session_cutoff_iso(),))
    conn.execute(
        "INSERT INTO sessions (token, user_id, created_at) VALUES (?, ?, ?)",
        (token, user_id, now_iso()),
    )
    return token


def list_friends(conn: Connection, user_id: str) -> List[Dict[str, Any]]:
    return rows_to_dicts(conn.execute(
        "SELECT u.* FROM friendships f JOIN users u ON u.id = f.friend_id"
        " WHERE f.user_id = ? ORDER BY f.seq",
        (user_id,),
    ))


def friend_ids(conn: Connection, user_id: str) -> List[str]:
    """IDs of a user's friends (handy for other features' visibility checks)."""
    rows = conn.execute("SELECT friend_id FROM friendships WHERE user_id = ?", (user_id,))
    return [r["friend_id"] for r in rows]


def count_footprint_days_near(
    conn: Connection, user_id: str, lat: float, lng: float, radius_m: float
) -> int:
    """Distinct local dates on which the user's own footprint points fall within radius_m.

    "Local" date = UTC time shifted by round(lng / 15) hours (solar-time approximation),
    so a Kyoto visit at 08:00 JST counts as that day, not the previous UTC day.
    Halves round up (floor(x + 0.5)), the same rule as footprints.parsers.utc_offset_hours
    and the frontend's Math.round; Python's round() would differ at e.g. 127.5 E.
    """
    box_sql, box_params = bbox_sql(lat, lng, radius_m)
    rows = conn.execute(
        "SELECT lat, lng, recorded_at FROM footprint_points WHERE user_id = ? AND " + box_sql,
        [user_id] + box_params,
    )
    offset = timedelta(hours=int(math.floor(lng / 15 + 0.5)))
    days = set()
    for r in rows:
        if haversine_m(lat, lng, r["lat"], r["lng"]) > radius_m:
            continue
        try:
            recorded = parse_iso(r["recorded_at"])
        except ValueError:
            continue  # tolerate a malformed imported timestamp
        if recorded is not None:
            days.add((recorded + offset).date())
    return len(days)
