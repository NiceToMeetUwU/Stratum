"""users feature: SQL + business logic."""
import secrets
import sqlite3
from datetime import timedelta
from typing import Any, Dict, List, Optional

from ...core.db import row_to_dict, rows_to_dicts
from ...core.geo import bbox_around, haversine_m
from ...core.ids import now_iso, parse_iso


def get_user(conn: sqlite3.Connection, user_id: str) -> Optional[Dict[str, Any]]:
    return row_to_dict(conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone())


def list_demo_accounts(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    """All users, members first, then in insertion (seed) order."""
    return rows_to_dicts(conn.execute(
        "SELECT * FROM users ORDER BY account_type = 'merchant', rowid"
    ))


def create_session(conn: sqlite3.Connection, user_id: str) -> str:
    token = secrets.token_urlsafe(32)
    conn.execute(
        "INSERT INTO sessions (token, user_id, created_at) VALUES (?, ?, ?)",
        (token, user_id, now_iso()),
    )
    conn.commit()
    return token


def list_friends(conn: sqlite3.Connection, user_id: str) -> List[Dict[str, Any]]:
    return rows_to_dicts(conn.execute(
        "SELECT u.* FROM friendships f JOIN users u ON u.id = f.friend_id"
        " WHERE f.user_id = ? ORDER BY f.rowid",
        (user_id,),
    ))


def friend_ids(conn: sqlite3.Connection, user_id: str) -> List[str]:
    """IDs of a user's friends (handy for other features' visibility checks)."""
    rows = conn.execute("SELECT friend_id FROM friendships WHERE user_id = ?", (user_id,))
    return [r["friend_id"] for r in rows]


def count_footprint_days_near(
    conn: sqlite3.Connection, user_id: str, lat: float, lng: float, radius_m: float
) -> int:
    """Distinct local dates on which the user's own footprint points fall within radius_m.

    "Local" date = UTC time shifted by round(lng / 15) hours (solar-time approximation),
    so a Kyoto visit at 08:00 JST counts as that day, not the previous UTC day.
    """
    min_lat, min_lng, max_lat, max_lng = bbox_around(lat, lng, radius_m)
    rows = conn.execute(
        "SELECT lat, lng, recorded_at FROM footprint_points"
        " WHERE user_id = ? AND lat BETWEEN ? AND ? AND lng BETWEEN ? AND ?",
        (user_id, min_lat, max_lat, min_lng, max_lng),
    )
    offset = timedelta(hours=round(lng / 15))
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
