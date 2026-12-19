"""chat feature: SQL + business logic for the area chat rooms and the (deprecated) nearby
chat (docs/API.md "chat").

All functions take an open database connection (core.db.Connection); none of them know about HTTP or
WebSockets, and none of them commit (callers wrap writes in core.db.transaction).
Messages are returned as API-shaped dicts (ChatMessage).
"""
import math
import re
from typing import Any, Dict, List, Mapping, Optional, Tuple

from ...core.db import Connection
from ...core.areas import area_label_for
from ...core.geo import bbox_sql, haversine_m
from ...core.ids import new_id, now_iso
from ...core.schemas import user_columns, user_public
from ..users import role_service
from . import rooms

DEFAULT_RADIUS_M = 3000
DEFAULT_LIMIT = 50

_SELECT_MESSAGES = (
    "SELECT m.id, m.body, m.lat, m.lng, m.area_label, m.author_role, m.created_at, m.room_id, "
    + user_columns("u", "u_")
    + " FROM chat_messages m JOIN users u ON u.id = m.user_id"
)


# Chat is public (no sign-in needed to read it), so a message never shows exactly where
# its author stood: positions are snapped to a grid of POSITION_GRID_M (at most ~106 m
# off). New messages are stored snapped; rows stored unsnapped (older messages and the
# seed's) are snapped on the way out.
POSITION_GRID_M = 150.0
# A snapped point is at most half a cell diagonal (~0.71 x grid) from the real one.
_MAX_SNAP_OFFSET_M = POSITION_GRID_M * 0.75
_M_PER_DEG_LAT = 111_320.0


def coarse_position(lat: float, lng: float, grid_m: float = POSITION_GRID_M) -> Tuple[float, float]:
    """(lat, lng) snapped to the centre of its ~grid_m x grid_m cell (stable: snapping twice
    gives the same point)."""
    lat_step = grid_m / _M_PER_DEG_LAT
    c_lat = round(lat / lat_step) * lat_step
    lng_step = grid_m / (_M_PER_DEG_LAT * max(math.cos(math.radians(c_lat)), 0.01))
    c_lng = round(lng / lng_step) * lng_step
    c_lng = (c_lng + 180.0) % 360.0 - 180.0
    return round(max(-90.0, min(90.0, c_lat)), 6), round(c_lng, 6)


def distance_m(message: Mapping[str, Any], lat: float, lng: float) -> int:
    """Rounded distance in metres from (lat, lng) to a message."""
    return round(haversine_m(lat, lng, message["lat"], message["lng"]))


def with_distance(message: Mapping[str, Any], lat: float, lng: float) -> Dict[str, Any]:
    """Copy of an API message with distance_m relative to another viewer."""
    data = dict(message)
    data["distance_m"] = distance_m(message, lat, lng)
    return data


# area_label_for's fallback for places outside every known area: "lat, lng".
_COORDINATE_LABEL = re.compile(r"^-?\d+(\.\d+)?, -?\d+(\.\d+)?$")


def public_area_label(lat: float, lng: float) -> str:
    """A message's area label, from its published (snapped) position: a label computed from
    the exact position would give it away when it falls back to coordinates."""
    return area_label_for(*coarse_position(lat, lng))


def _to_api(row: Mapping[str, Any], viewer_lat: float, viewer_lng: float) -> Dict[str, Any]:
    c_lat, c_lng = coarse_position(row["lat"], row["lng"])
    area_label = row["area_label"]
    if _COORDINATE_LABEL.match(area_label):  # older rows: coordinates of the exact position
        area_label = area_label_for(c_lat, c_lng)
    return {
        "id": row["id"],
        "user": user_public(row, prefix="u_"),
        "body": row["body"],
        "author_role": row["author_role"],
        "area_label": area_label,
        # Rows from before rooms have no room_id: their room is that of the published point.
        "room_id": row["room_id"] or rooms.room_id_for(c_lat, c_lng),
        "lat": c_lat,
        "lng": c_lng,
        "distance_m": round(haversine_m(viewer_lat, viewer_lng, c_lat, c_lng)),
        "created_at": row["created_at"],
    }


def list_nearby(
    conn: Connection,
    lat: float,
    lng: float,
    radius_m: float = DEFAULT_RADIUS_M,
    limit: int = DEFAULT_LIMIT,
) -> List[Dict[str, Any]]:
    """The newest `limit` messages within radius_m of (lat, lng), returned oldest -> newest.

    The circle test uses each message's published (snapped) position, the one distance_m is
    measured to, like the WebSocket fan-out: a listed message is never farther than radius_m,
    and small radii reveal nothing more precise about rows stored before snapping. The box
    prefilter is widened by the largest snapping offset for those rows."""
    box_sql, box_params = bbox_sql(lat, lng, radius_m + _MAX_SNAP_OFFSET_M, "m.lat", "m.lng")
    rows = conn.execute(
        _SELECT_MESSAGES + " WHERE " + box_sql + " ORDER BY m.created_at DESC, m.seq DESC",
        box_params,
    )
    newest_first: List[Dict[str, Any]] = []
    for row in rows:
        message = _to_api(row, lat, lng)
        if haversine_m(lat, lng, message["lat"], message["lng"]) > radius_m:
            continue
        newest_first.append(message)
        if len(newest_first) >= limit:
            break
    newest_first.reverse()
    return newest_first


def list_room(
    conn: Connection,
    room_id: str,
    viewer_lat: float,
    viewer_lng: float,
    limit: int = DEFAULT_LIMIT,
) -> List[Dict[str, Any]]:
    """The newest `limit` messages of a room, returned oldest -> newest. room_id must be valid.

    Rows from before rooms (room_id NULL) are found in the room's bounding box and kept
    when their published point lies in the room."""
    min_lat, min_lng, max_lat, max_lng = rooms.search_box(room_id)
    rows = conn.execute(
        _SELECT_MESSAGES
        + " WHERE m.room_id = ? OR (m.room_id IS NULL AND m.lat BETWEEN ? AND ? AND m.lng BETWEEN ? AND ?)"
        + " ORDER BY m.created_at DESC, m.seq DESC",
        (room_id, min_lat, max_lat, min_lng, max_lng),
    )
    newest_first: List[Dict[str, Any]] = []
    for row in rows:
        message = _to_api(row, viewer_lat, viewer_lng)
        if message["room_id"] != room_id:
            continue
        newest_first.append(message)
        if len(newest_first) >= limit:
            break
    newest_first.reverse()
    return newest_first


def get_message(
    conn: Connection, message_id: str, viewer_lat: float, viewer_lng: float
) -> Optional[Dict[str, Any]]:
    row = conn.execute(_SELECT_MESSAGES + " WHERE m.id = ?", (message_id,)).fetchone()
    return _to_api(row, viewer_lat, viewer_lng) if row else None


def create_message(
    conn: Connection, user: Mapping[str, Any], body: str, lat: float, lng: float,
    room_id: Optional[str] = None, keep_room: bool = False,
) -> Dict[str, Any]:
    """Insert a message; author_role is snapshotted from the author's role at (lat, lng).
    The stored position is coarse_position(lat, lng); the role uses the exact position, the
    area label the snapped one (public_area_label).

    The room is the one for (lat, lng), keeping room_id (the client's current room) while
    the position is within rooms.HYSTERESIS_M of it. keep_room=True posts into room_id
    regardless of the position: only the prototype demo auto-reply uses it.

    The returned distance_m is relative to the author (0 up to ~106 m, from the snapping). Does NOT commit:
    the caller owns the transaction (`with transaction(conn): ...`).
    """
    message_id = new_id("msg")
    role = role_service.role_for(conn, user, lat, lng)
    if keep_room and room_id and rooms.room_by_id(room_id):
        room = room_id
    else:
        room = rooms.room_for(lat, lng, room_id)["id"]
    conn.execute(
        "INSERT INTO chat_messages (id, user_id, body, lat, lng, area_label, author_role, room_id, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (message_id, user["id"], body, *coarse_position(lat, lng), public_area_label(lat, lng), role, room,
         now_iso()),
    )
    return get_message(conn, message_id, lat, lng)


def find_demo_responders(
    conn: Connection,
    lat: float,
    lng: float,
    radius_m: float,
    exclude_user_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Seeded people who 'live' near (lat, lng): members whose home is within radius_m
    and merchants whose shop (or home, if no shop row) is within radius_m. Real accounts
    (auth_user_id set) never qualify: canned replies must not appear under their names.

    Each dict is a full users row plus `at_lat` / `at_lng` (where they would post from),
    sorted nearest first. Used only by the prototype demo auto-reply.
    """
    rows = conn.execute(
        "SELECT u.*, COALESCE(mc.lat, u.home_lat) AS at_lat, COALESCE(mc.lng, u.home_lng) AS at_lng"
        " FROM users u LEFT JOIN merchants mc ON mc.owner_user_id = u.id"
        " WHERE u.auth_user_id IS NULL AND COALESCE(mc.lat, u.home_lat) IS NOT NULL AND u.id != ?",
        (exclude_user_id or "",),
    )
    found = []
    for row in rows:
        d = haversine_m(lat, lng, row["at_lat"], row["at_lng"])
        if d <= radius_m:
            found.append((d, dict(row)))
    found.sort(key=lambda pair: pair[0])
    return [user for _, user in found]
