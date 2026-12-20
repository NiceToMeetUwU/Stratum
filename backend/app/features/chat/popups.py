"""chat feature: SQL + rules for pop-up chats (docs/API.md "Pop-up chats").

A pop-up chat is a small chat a signed-in user opens where they stand, for 15, 30 or 60
minutes, 2 hours or 12 hours. It is stored at the creator's position snapped to the chat
grid (service.coarse_position); its messages store no position. A message may carry one
photo (photos.py; photo_path, an object in the chat-photos bucket). An ended pop-up
(expires_at in the past) is deleted with its messages (ON DELETE CASCADE); the deleting
functions return the photo paths, which the router removes from Storage after the commit.

Like service.py: every function takes an open connection and none of them commit
(the router wraps writes in core.db.transaction). member_count comes from the WebSocket
manager, so the router adds it to the API dicts returned here.
"""
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Mapping, Optional

from ...core.db import Connection
from ...core.geo import bbox_sql, haversine_m
from ...core.ids import new_id, now_iso, to_iso
from ...core.schemas import user_columns, user_public
from ..users import role_service
from .service import coarse_position

TOPIC_MAX_CHARS = 40
DURATIONS_MIN = (15, 30, 60, 120, 720)  # minutes: up to 12 hours
MAX_MESSAGES = 200  # GET /chat/popups/{id} returns the newest ones
POST_RADIUS_M = 1000.0  # you can post in a pop-up chat within this distance of its point
DEFAULT_LIST_RADIUS_M = 5000
MAX_LIST_RADIUS_M = 20000

_SELECT_POPUPS = (
    "SELECT p.id, p.topic, p.lat, p.lng, p.creator_role, p.is_event, p.created_at, p.expires_at, "
    + user_columns("u", "u_")
    + " FROM chat_popups p JOIN users u ON u.id = p.creator_id"
)
_SELECT_MESSAGES = (
    "SELECT m.id, m.popup_id, m.body, m.photo_path, m.author_role, m.created_at, "
    + user_columns("u", "u_")
    + " FROM chat_popup_messages m JOIN users u ON u.id = m.user_id"
)


def can_post_from(popup: Mapping[str, Any], lat: float, lng: float) -> bool:
    return haversine_m(lat, lng, popup["lat"], popup["lng"]) <= POST_RADIUS_M


def _popup_to_api(row: Mapping[str, Any], viewer_lat: float, viewer_lng: float) -> Dict[str, Any]:
    popup = {
        "id": row["id"],
        "topic": row["topic"],
        "creator": user_public(row, prefix="u_"),
        "creator_role": row["creator_role"],
        "is_event": bool(row["is_event"]),
        "lat": row["lat"],
        "lng": row["lng"],
        "created_at": row["created_at"],
        "expires_at": row["expires_at"],
        "member_count": 0,  # filled in by the router from the WebSocket manager
    }
    popup["distance_m"] = round(haversine_m(viewer_lat, viewer_lng, row["lat"], row["lng"]))
    popup["can_post"] = can_post_from(popup, viewer_lat, viewer_lng)
    return popup


def _message_to_api(row: Mapping[str, Any]) -> Dict[str, Any]:
    return {
        "id": row["id"],
        "popup_id": row["popup_id"],
        "user": user_public(row, prefix="u_"),
        "body": row["body"],
        "photo_path": row["photo_path"],  # internal: the router swaps it for a signed photo_url
        "author_role": row["author_role"],
        "created_at": row["created_at"],
    }


# ---- ending ------------------------------------------------------------------------
def _photo_paths(conn: Connection, popup_ids: List[str]) -> List[str]:
    if not popup_ids:
        return []
    marks = ", ".join("?" for _ in popup_ids)
    rows = conn.execute(
        "SELECT photo_path FROM chat_popup_messages WHERE photo_path IS NOT NULL AND popup_id IN (" + marks + ")",
        popup_ids)
    return [r["photo_path"] for r in rows]


def delete_ended(conn: Connection) -> List[Dict[str, Any]]:
    """Delete every pop-up whose time is up (with its messages). Returns [{id, lat, lng,
    photo_paths}] of the deleted ones, so callers can tell the sockets and clean Storage."""
    now = now_iso()
    ended = [dict(r) for r in conn.execute(
        "SELECT id, lat, lng FROM chat_popups WHERE expires_at <= ?", (now,))]
    if ended:
        paths = conn.execute(
            "SELECT m.popup_id, m.photo_path FROM chat_popup_messages m JOIN chat_popups p ON p.id = m.popup_id"
            " WHERE p.expires_at <= ? AND m.photo_path IS NOT NULL", (now,)).fetchall()
        by_popup: Dict[str, List[str]] = {}
        for r in paths:
            by_popup.setdefault(r["popup_id"], []).append(r["photo_path"])
        for popup in ended:
            popup["photo_paths"] = by_popup.get(popup["id"], [])
        conn.execute("DELETE FROM chat_popups WHERE expires_at <= ?", (now,))
    return ended


def delete_popup(conn: Connection, popup_id: str) -> List[str]:
    """Delete one pop-up (with its messages). Returns the photo paths its messages had."""
    paths = _photo_paths(conn, [popup_id])
    conn.execute("DELETE FROM chat_popups WHERE id = ?", (popup_id,))
    return paths


def active_popups(conn: Connection) -> List[Dict[str, Any]]:
    """[{id, expires_at}] of every pop-up that has not ended (to re-arm end timers)."""
    return [dict(r) for r in conn.execute(
        "SELECT id, expires_at FROM chat_popups WHERE expires_at > ?", (now_iso(),))]


# ---- pop-ups ------------------------------------------------------------------------
def active_popup_row(conn: Connection, popup_id: str) -> Optional[Mapping[str, Any]]:
    """The pop-up's row (with creator columns) if it exists and has not ended."""
    return conn.execute(
        _SELECT_POPUPS + " WHERE p.id = ? AND p.expires_at > ?", (popup_id, now_iso())
    ).fetchone()


def get_popup(conn: Connection, popup_id: str, viewer_lat: float, viewer_lng: float) -> Optional[Dict[str, Any]]:
    row = active_popup_row(conn, popup_id)
    return _popup_to_api(row, viewer_lat, viewer_lng) if row else None


def creator_of(conn: Connection, popup_id: str) -> Optional[str]:
    row = conn.execute(
        "SELECT creator_id FROM chat_popups WHERE id = ? AND expires_at > ?", (popup_id, now_iso())
    ).fetchone()
    return row["creator_id"] if row else None


def active_popup_id_of(conn: Connection, user_id: str) -> Optional[str]:
    """The id of the user's active pop-up chat, if any (at most one)."""
    row = conn.execute(
        "SELECT id FROM chat_popups WHERE creator_id = ? AND expires_at > ? ORDER BY created_at DESC",
        (user_id, now_iso()),
    ).fetchone()
    return row["id"] if row else None


def list_popups(
    conn: Connection, lat: float, lng: float, radius_m: float = DEFAULT_LIST_RADIUS_M
) -> List[Dict[str, Any]]:
    """Active pop-ups whose point is within radius_m of (lat, lng), newest first."""
    box_sql, box_params = bbox_sql(lat, lng, radius_m, "p.lat", "p.lng")
    rows = conn.execute(
        _SELECT_POPUPS + " WHERE p.expires_at > ? AND " + box_sql + " ORDER BY p.created_at DESC, p.id",
        [now_iso()] + box_params,
    )
    out = []
    for row in rows:
        popup = _popup_to_api(row, lat, lng)
        if popup["distance_m"] <= radius_m:
            out.append(popup)
    return out


def create_popup(
    conn: Connection, user: Mapping[str, Any], topic: str, duration_min: int, lat: float, lng: float
) -> Dict[str, Any]:
    """Insert a pop-up at coarse_position(lat, lng); creator_role is the role at the exact
    position. The caller checks that the user has no active pop-up. Does NOT commit."""
    popup_id = new_id("pop")
    now = datetime.now(timezone.utc)
    c_lat, c_lng = coarse_position(lat, lng)
    conn.execute(
        "INSERT INTO chat_popups (id, creator_id, topic, lat, lng, creator_role, is_event, created_at, expires_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (popup_id, user["id"], topic, c_lat, c_lng, role_service.role_for(conn, user, lat, lng),
         1 if user["account_type"] == "merchant" else 0,
         to_iso(now), to_iso(now + timedelta(minutes=duration_min))),
    )
    return get_popup(conn, popup_id, lat, lng)


# ---- messages -----------------------------------------------------------------------
def list_messages(conn: Connection, popup_id: str) -> List[Dict[str, Any]]:
    """The newest MAX_MESSAGES messages of a pop-up, oldest first (a pop-up can live 12 hours)."""
    rows = conn.execute(
        _SELECT_MESSAGES + " WHERE m.popup_id = ? ORDER BY m.created_at DESC, m.seq DESC LIMIT ?",
        (popup_id, MAX_MESSAGES)).fetchall()
    return [_message_to_api(r) for r in reversed(rows)]


def new_message_id() -> str:
    return new_id("pmsg")


def create_message(
    conn: Connection, popup_id: str, user: Mapping[str, Any], body: str, lat: float, lng: float,
    message_id: Optional[str] = None, photo_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Insert a message (body may be "" when it has a photo); author_role is the sender's
    role at (lat, lng), which is not stored. The caller checks that the pop-up is active and
    the sender close enough, and uploads the photo. Does NOT commit."""
    message_id = message_id or new_message_id()
    conn.execute(
        "INSERT INTO chat_popup_messages (id, popup_id, user_id, body, photo_path, author_role, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (message_id, popup_id, user["id"], body, photo_path, role_service.role_for(conn, user, lat, lng),
         now_iso()),
    )
    row = conn.execute(_SELECT_MESSAGES + " WHERE m.id = ?", (message_id,)).fetchone()
    return _message_to_api(row)
