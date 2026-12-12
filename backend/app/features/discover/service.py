"""discover feature: SQL + business logic (no HTTP here).

Places are returned as API-shaped dicts (docs/API.md "Place"); the review
summary (overall / local / traveler counts and averages) is aggregated in SQL.
"""
import json
import sqlite3
from typing import Any, Dict, List, Mapping, Optional

from ...core.areas import area_label_for
from ...core.geo import bbox_around, haversine_m
from ...core.ids import new_id, now_iso
from ...core.schemas import user_columns, user_public
from ..users import role_service

CATEGORIES = ("food", "cafe", "nature", "culture", "shop", "nightlife", "stay", "other")
DEFAULT_RADIUS_M = 8000
LOCAL_REVIEW_MAX_M = 10_000  # a 'local' review must be written within this distance of the place

# Per-place review aggregates; averages rounded to 2 decimals (e.g. 4.67).
_REVIEW_STATS_SQL = """
    SELECT place_id,
           COUNT(*)                                                         AS rs_count,
           ROUND(AVG(rating), 2)                                            AS rs_avg,
           SUM(author_role = 'local')                                       AS rs_local_count,
           ROUND(AVG(CASE WHEN author_role = 'local' THEN rating END), 2)   AS rs_local_avg,
           SUM(author_role = 'traveler')                                    AS rs_traveler_count,
           ROUND(AVG(CASE WHEN author_role = 'traveler' THEN rating END), 2) AS rs_traveler_avg
      FROM reviews
     GROUP BY place_id
"""

_PLACE_SELECT = f"""
    SELECT p.*, m.name AS m_name, m.category AS m_category,
           COALESCE(rs.rs_count, 0)          AS rs_count,          rs.rs_avg,
           COALESCE(rs.rs_local_count, 0)    AS rs_local_count,    rs.rs_local_avg,
           COALESCE(rs.rs_traveler_count, 0) AS rs_traveler_count, rs.rs_traveler_avg
      FROM places p
      JOIN merchants m ON m.id = p.merchant_id
      LEFT JOIN ({_REVIEW_STATS_SQL}) rs ON rs.place_id = p.id
"""

_MERCHANT_SELECT = """
    SELECT m.*, (SELECT COUNT(*) FROM places p WHERE p.merchant_id = m.id) AS place_count
      FROM merchants m
"""


# ---- row -> API dict ---------------------------------------------------------
def _distance(row: Mapping[str, Any], lat: Optional[float], lng: Optional[float]) -> Optional[int]:
    if lat is None or lng is None:
        return None
    return round(haversine_m(lat, lng, row["lat"], row["lng"]))


def place_from_row(
    row: Mapping[str, Any], lat: Optional[float] = None, lng: Optional[float] = None
) -> Dict[str, Any]:
    """Build an API Place from a _PLACE_SELECT row; distance_m is relative to (lat, lng)."""
    return {
        "id": row["id"],
        "name": row["name"],
        "category": row["category"],
        "description": row["description"],
        "lat": row["lat"],
        "lng": row["lng"],
        "area_label": row["area_label"],
        "hidden_gem": bool(row["hidden_gem"]),
        "tags": json.loads(row["tags"] or "[]"),
        "photo_url": row["photo_url"],
        "merchant": {"id": row["merchant_id"], "name": row["m_name"], "category": row["m_category"]},
        "distance_m": _distance(row, lat, lng),
        "review_summary": {
            "count": row["rs_count"],
            "avg_rating": row["rs_avg"],
            "local_count": row["rs_local_count"],
            "local_avg": row["rs_local_avg"],
            "traveler_count": row["rs_traveler_count"],
            "traveler_avg": row["rs_traveler_avg"],
        },
        "created_at": row["created_at"],
    }


def merchant_from_row(row: Mapping[str, Any]) -> Dict[str, Any]:
    keys = ("id", "owner_user_id", "name", "category", "description",
            "lat", "lng", "address", "area_label", "place_count")
    return {k: row[k] for k in keys}


def review_from_row(row: Mapping[str, Any]) -> Dict[str, Any]:
    return {
        "id": row["id"],
        "place_id": row["place_id"],
        "user": user_public(row, prefix="u_"),
        "rating": row["rating"],
        "body": row["body"],
        "author_role": row["author_role"],
        "created_at": row["created_at"],
    }


# ---- places ------------------------------------------------------------------
def list_places(
    conn: sqlite3.Connection,
    lat: Optional[float] = None,
    lng: Optional[float] = None,
    radius_m: float = DEFAULT_RADIUS_M,
    category: Optional[str] = None,
    hidden_gem: Optional[bool] = None,
) -> List[Dict[str, Any]]:
    """All places, or (with lat/lng) those within radius_m sorted by distance.

    Radius search = SQL bounding-box prefilter (uses idx_places_latlng),
    then an exact haversine check in Python.
    """
    where: List[str] = []
    params: List[Any] = []
    if category:
        where.append("p.category = ?")
        params.append(category)
    if hidden_gem is not None:
        where.append("p.hidden_gem = ?")
        params.append(1 if hidden_gem else 0)
    near = lat is not None and lng is not None
    if near:
        min_lat, min_lng, max_lat, max_lng = bbox_around(lat, lng, radius_m)
        where.append("p.lat BETWEEN ? AND ? AND p.lng BETWEEN ? AND ?")
        params.extend([min_lat, max_lat, min_lng, max_lng])

    sql = _PLACE_SELECT
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY p.created_at DESC, p.id"
    places = [place_from_row(r, lat, lng) for r in conn.execute(sql, params)]
    if not near:
        return places
    places = [p for p in places if p["distance_m"] <= radius_m]
    places.sort(key=lambda p: p["distance_m"])
    return places


def get_place(
    conn: sqlite3.Connection, place_id: str, lat: Optional[float] = None, lng: Optional[float] = None
) -> Optional[Dict[str, Any]]:
    row = conn.execute(_PLACE_SELECT + " WHERE p.id = ?", (place_id,)).fetchone()
    return place_from_row(row, lat, lng) if row else None


def list_merchant_places(conn: sqlite3.Connection, merchant_id: str) -> List[Dict[str, Any]]:
    """A merchant's places, newest first (no distance)."""
    rows = conn.execute(
        _PLACE_SELECT + " WHERE p.merchant_id = ? ORDER BY p.created_at DESC, p.id",
        (merchant_id,),
    )
    return [place_from_row(r) for r in rows]


def create_place(conn: sqlite3.Connection, merchant_id: str, data: Mapping[str, Any]) -> Dict[str, Any]:
    place_id = new_id("plc")
    conn.execute(
        "INSERT INTO places (id, merchant_id, name, category, description, lat, lng,"
        " area_label, hidden_gem, tags, photo_url, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?)",
        (
            place_id, merchant_id, data["name"], data["category"], data["description"],
            data["lat"], data["lng"], area_label_for(data["lat"], data["lng"]),
            1 if data.get("hidden_gem") else 0,
            json.dumps(list(data.get("tags") or []), ensure_ascii=False),
            now_iso(),
        ),
    )
    conn.commit()
    return get_place(conn, place_id)


# Columns a merchant may PATCH (whitelist keeps the dynamic UPDATE safe).
_PATCHABLE = ("name", "category", "description", "lat", "lng", "hidden_gem", "tags")


def update_place(conn: sqlite3.Connection, place_id: str, updates: Mapping[str, Any]) -> Dict[str, Any]:
    """Apply a partial update; area_label is recomputed when the location moves."""
    values = {k: v for k, v in updates.items() if k in _PATCHABLE}
    if "hidden_gem" in values:
        values["hidden_gem"] = 1 if values["hidden_gem"] else 0
    if "tags" in values:
        values["tags"] = json.dumps(list(values["tags"]), ensure_ascii=False)
    if "lat" in values or "lng" in values:
        current = conn.execute("SELECT lat, lng FROM places WHERE id = ?", (place_id,)).fetchone()
        lat = values.get("lat", current["lat"])
        lng = values.get("lng", current["lng"])
        values["area_label"] = area_label_for(lat, lng)
    if values:
        assignments = ", ".join(f"{col} = ?" for col in values)
        conn.execute(
            f"UPDATE places SET {assignments} WHERE id = ?", (*values.values(), place_id)
        )
        conn.commit()
    return get_place(conn, place_id)


def delete_place(conn: sqlite3.Connection, place_id: str) -> None:
    # Reviews would cascade via the FK too; deleting them explicitly keeps the
    # behaviour obvious and independent of PRAGMA foreign_keys.
    conn.execute("DELETE FROM reviews WHERE place_id = ?", (place_id,))
    conn.execute("DELETE FROM places WHERE id = ?", (place_id,))
    conn.commit()


# ---- merchants ---------------------------------------------------------------
def get_merchant(conn: sqlite3.Connection, merchant_id: str) -> Optional[Dict[str, Any]]:
    row = conn.execute(_MERCHANT_SELECT + " WHERE m.id = ?", (merchant_id,)).fetchone()
    return merchant_from_row(row) if row else None


def get_merchant_by_owner(conn: sqlite3.Connection, user_id: str) -> Optional[Dict[str, Any]]:
    row = conn.execute(_MERCHANT_SELECT + " WHERE m.owner_user_id = ?", (user_id,)).fetchone()
    return merchant_from_row(row) if row else None


def place_merchant_id(conn: sqlite3.Connection, place_id: str) -> Optional[str]:
    """Owner merchant id of a place, or None if the place does not exist."""
    row = conn.execute("SELECT merchant_id FROM places WHERE id = ?", (place_id,)).fetchone()
    return row["merchant_id"] if row else None


# ---- reviews -----------------------------------------------------------------
_REVIEW_SELECT = (
    "SELECT r.*, " + user_columns("u", "u_")
    + " FROM reviews r JOIN users u ON u.id = r.user_id"
)


def list_reviews(conn: sqlite3.Connection, place_id: str, role: str = "all") -> List[Dict[str, Any]]:
    """Reviews of a place, newest first; role = all | local | traveler."""
    sql, params = _REVIEW_SELECT + " WHERE r.place_id = ?", [place_id]
    if role != "all":
        sql += " AND r.author_role = ?"
        params.append(role)
    sql += " ORDER BY r.created_at DESC, r.rowid DESC"
    return [review_from_row(r) for r in conn.execute(sql, params)]


def get_review(conn: sqlite3.Connection, review_id: str) -> Optional[Dict[str, Any]]:
    row = conn.execute(_REVIEW_SELECT + " WHERE r.id = ?", (review_id,)).fetchone()
    return review_from_row(row) if row else None


def review_role(
    conn: sqlite3.Connection, place_id: str, user: Mapping[str, Any], lat: float, lng: float
) -> str:
    """Role at the reviewer's (lat, lng), but 'local' only counts near the place:
    a local writing from more than LOCAL_REVIEW_MAX_M away (e.g. a Tokyo resident
    at home reviewing a Kyoto spot) is not a local *of that place* -> 'traveler'.
    Keeps the local/traveler review stats about the place's own area."""
    role = role_service.role_for(conn, user, lat, lng)
    if role != "local":
        return role
    place = conn.execute("SELECT lat, lng FROM places WHERE id = ?", (place_id,)).fetchone()
    if place is not None and haversine_m(lat, lng, place["lat"], place["lng"]) > LOCAL_REVIEW_MAX_M:
        return "traveler"
    return role


def create_review(
    conn: sqlite3.Connection,
    place_id: str,
    user: Mapping[str, Any],
    rating: int,
    body: str,
    lat: float,
    lng: float,
) -> Dict[str, Any]:
    """Insert a review; author_role is snapshotted from the user's role at (lat, lng)."""
    author_role = review_role(conn, place_id, user, lat, lng)
    review_id = new_id("rev")
    conn.execute(
        "INSERT INTO reviews (id, place_id, user_id, rating, body, author_role, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (review_id, place_id, user["id"], rating, body, author_role, now_iso()),
    )
    conn.commit()
    return get_review(conn, review_id)


def place_exists(conn: sqlite3.Connection, place_id: str) -> bool:
    return conn.execute("SELECT 1 FROM places WHERE id = ?", (place_id,)).fetchone() is not None
