"""footprints feature: business logic + SQL (docs/API.md "footprints").

Visibility rule (used everywhere): a viewer sees ALL of their own imports and
their friends' imports with visibility='friends'. Never anyone else's.

Service functions never commit; the router wraps writes in core.db.transaction
and the seed runner commits once at the end.
"""
import sqlite3
from datetime import timedelta
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from ...core.db import rows_to_dicts
from ...core.geo import bbox_around, downsample, haversine_m
from ...core.ids import new_id, now_iso, parse_iso
from ...core.schemas import user_columns, user_public
from ..users import service as users_service

MAX_MEMORIES = 20
Bbox = Tuple[float, float, float, float]  # (min_lat, min_lng, max_lat, max_lng)

_IMPORT_SELECT = (
    "SELECT i.id, i.user_id, i.title, i.source, i.started_at, i.ended_at, i.point_count,"
    " i.visit_count, i.visibility, i.created_at, " + user_columns("u", "u_") +
    " FROM footprint_imports i JOIN users u ON u.id = i.user_id"
)
_IMPORT_FIELDS = ("id", "title", "source", "started_at", "ended_at", "point_count",
                  "visit_count", "visibility", "created_at")


def import_to_api(row: Any) -> Dict[str, Any]:
    """DB row (from _IMPORT_SELECT) -> FootprintImport dict."""
    data = {f: row[f] for f in _IMPORT_FIELDS}
    data["user"] = user_public(row, prefix="u_")
    return data


# ---- titles --------------------------------------------------------------------
def _local_date(iso: str, lng: float):
    """Approximate local calendar date: UTC shifted by round(lng / 15) h (same rule as users)."""
    return (parse_iso(iso) + timedelta(hours=round(lng / 15))).date()


def default_title(points: Sequence[Dict[str, Any]]) -> str:
    """'2023/11/18 – 11/20 的足跡' (same day: '2023/11/18 的足跡'; years differ: full dates)."""
    if not points:
        return "我的足跡"
    first, last = points[0], points[-1]
    start, end = _local_date(first["t"], first["lng"]), _local_date(last["t"], last["lng"])
    if start == end:
        return f"{start:%Y/%m/%d} 的足跡"
    if start.year == end.year:
        return f"{start:%Y/%m/%d} – {end:%m/%d} 的足跡"
    return f"{start:%Y/%m/%d} – {end:%Y/%m/%d} 的足跡"


# ---- imports CRUD -----------------------------------------------------------------
def create_import(
    conn: sqlite3.Connection,
    user_id: str,
    points: Sequence[Dict[str, Any]],
    *,
    source: str,
    title: Optional[str] = None,
    visibility: str = "friends",
    import_id: Optional[str] = None,
    created_at: Optional[str] = None,
) -> str:
    """Insert an import + its points (already sorted by time). Returns the import id."""
    imp_id = import_id or new_id("imp")
    visits = sum(1 for p in points if p["kind"] == "visit")
    conn.execute(
        "INSERT INTO footprint_imports (id, user_id, title, source, started_at, ended_at,"
        " point_count, visit_count, visibility, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (imp_id, user_id, title or default_title(points), source,
         points[0]["t"] if points else None, points[-1]["t"] if points else None,
         len(points), visits, visibility, created_at or now_iso()),
    )
    conn.executemany(
        "INSERT INTO footprint_points (import_id, user_id, lat, lng, recorded_at, kind, place_name)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        ((imp_id, user_id, p["lat"], p["lng"], p["t"], p["kind"], p.get("place_name")) for p in points),
    )
    return imp_id


def get_import(conn: sqlite3.Connection, import_id: str) -> Optional[Dict[str, Any]]:
    """FootprintImport dict + 'user_id' (owner), or None."""
    row = conn.execute(_IMPORT_SELECT + " WHERE i.id = ?", (import_id,)).fetchone()
    if row is None:
        return None
    data = import_to_api(row)
    data["user_id"] = row["user_id"]
    return data


def list_user_imports(conn: sqlite3.Connection, user_id: str) -> List[Dict[str, Any]]:
    """A user's own imports, newest trip first."""
    rows = conn.execute(
        _IMPORT_SELECT + " WHERE i.user_id = ? ORDER BY i.started_at DESC, i.created_at DESC",
        (user_id,),
    )
    return [import_to_api(r) for r in rows]


def update_import(conn: sqlite3.Connection, import_id: str, changes: Dict[str, Any]) -> None:
    """Apply {'title'?, 'visibility'?}; unknown keys are ignored."""
    allowed = {k: v for k, v in changes.items() if k in ("title", "visibility") and v is not None}
    if not allowed:
        return
    assignments = ", ".join(f"{k} = ?" for k in allowed)  # keys are whitelisted above
    conn.execute(f"UPDATE footprint_imports SET {assignments} WHERE id = ?", (*allowed.values(), import_id))


def delete_import(conn: sqlite3.Connection, import_id: str) -> None:
    conn.execute("DELETE FROM footprint_imports WHERE id = ?", (import_id,))  # points cascade


# ---- trails (GET /footprints) ----------------------------------------------------
def visible_user_ids(conn: sqlite3.Connection, viewer_id: str,
                     requested: Optional[Iterable[str]] = None) -> List[str]:
    """Viewer + friends, optionally narrowed to `requested` (unknown ids silently dropped)."""
    allowed = [viewer_id] + users_service.friend_ids(conn, viewer_id)
    if requested is None:
        return allowed
    wanted = set(requested)
    return [uid for uid in allowed if uid in wanted]


def _placeholders(n: int) -> str:
    return ",".join("?" * n)


def _bbox_sql(bbox: Optional[Bbox]) -> Tuple[str, List[float]]:
    """SQL fragment + params for a bbox filter; supports boxes crossing the antimeridian."""
    if bbox is None:
        return "", []
    min_lat, min_lng, max_lat, max_lng = bbox
    if min_lng <= max_lng:
        return " AND lat BETWEEN ? AND ? AND lng BETWEEN ? AND ?", [min_lat, max_lat, min_lng, max_lng]
    return " AND lat BETWEEN ? AND ? AND (lng >= ? OR lng <= ?)", [min_lat, max_lat, min_lng, max_lng]


def _points_by_import(conn: sqlite3.Connection, import_ids: List[str],
                      bbox: Optional[Bbox]) -> Dict[str, List[Dict[str, Any]]]:
    if not import_ids:
        return {}
    where, params = _bbox_sql(bbox)
    rows = conn.execute(
        "SELECT import_id, lat, lng, recorded_at, kind, place_name FROM footprint_points"
        f" WHERE import_id IN ({_placeholders(len(import_ids))}){where}"
        " ORDER BY import_id, recorded_at, id",
        (*import_ids, *params),
    )
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for r in rows:
        grouped.setdefault(r["import_id"], []).append({
            "lat": r["lat"], "lng": r["lng"], "t": r["recorded_at"],
            "kind": r["kind"], "place_name": r["place_name"],
        })
    return grouped


def list_trails(
    conn: sqlite3.Connection,
    viewer_id: str,
    user_ids: Optional[Iterable[str]] = None,
    bbox: Optional[Bbox] = None,
    max_points: int = 1500,
) -> List[Dict[str, Any]]:
    """Trails visible to viewer (see module docstring). Trails with no point in bbox are dropped."""
    owners = visible_user_ids(conn, viewer_id, user_ids)
    if not owners:
        return []
    rows = conn.execute(
        _IMPORT_SELECT +
        f" WHERE i.user_id IN ({_placeholders(len(owners))})"
        " AND (i.user_id = ? OR i.visibility = 'friends')"
        " ORDER BY i.started_at DESC, i.created_at DESC",
        (*owners, viewer_id),
    ).fetchall()
    points = _points_by_import(conn, [r["id"] for r in rows], bbox)
    trails = []
    for r in rows:
        pts = points.get(r["id"])
        if not pts:
            continue
        trail = import_to_api(r)
        trail["points"] = downsample(pts, max_points)  # keeps every visit
        trails.append(trail)
    return trails


# ---- nearby memories -----------------------------------------------------------
def nearby_memories(conn: sqlite3.Connection, viewer_id: str, lat: float, lng: float,
                    radius_m: float) -> List[Dict[str, Any]]:
    """Friends' (never own) visit points within radius_m, from 'friends' imports.

    One memory per (friend, place_name) — the latest — sorted by distance, max 20.
    Unnamed visits are grouped by ~10 m rounded coordinates instead of name.
    """
    min_lat, min_lng, max_lat, max_lng = bbox_around(lat, lng, radius_m)
    rows = conn.execute(
        "SELECT p.import_id, p.lat, p.lng, p.recorded_at, p.place_name, p.user_id,"
        " i.title AS import_title, " + user_columns("u", "u_") +
        " FROM footprint_points p"
        " JOIN footprint_imports i ON i.id = p.import_id"
        " JOIN friendships f ON f.user_id = ? AND f.friend_id = p.user_id"
        " JOIN users u ON u.id = p.user_id"
        " WHERE p.kind = 'visit' AND i.visibility = 'friends' AND p.user_id != ?"
        " AND p.lat BETWEEN ? AND ? AND p.lng BETWEEN ? AND ?",
        (viewer_id, viewer_id, min_lat, max_lat, min_lng, max_lng),
    )
    latest: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for r in rows:
        distance = haversine_m(lat, lng, r["lat"], r["lng"])
        if distance > radius_m:
            continue
        place_key = r["place_name"] or f"@{r['lat']:.4f},{r['lng']:.4f}"
        key = (r["user_id"], place_key)
        if key in latest and latest[key]["recorded_at"] >= r["recorded_at"]:
            continue
        latest[key] = {
            "user": user_public(r, prefix="u_"),
            "import_id": r["import_id"],
            "import_title": r["import_title"],
            "place_name": r["place_name"],
            "lat": r["lat"],
            "lng": r["lng"],
            "recorded_at": r["recorded_at"],
            "distance_m": round(distance),
        }
    memories = sorted(latest.values(), key=lambda m: (m["distance_m"], m["recorded_at"]))
    return memories[:MAX_MEMORIES]


def count_imports(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) FROM footprint_imports").fetchone()[0]


def list_points(conn: sqlite3.Connection, import_id: str) -> List[Dict[str, Any]]:
    """All stored points of one import in time order (tests / tooling)."""
    return rows_to_dicts(conn.execute(
        "SELECT lat, lng, recorded_at, kind, place_name FROM footprint_points"
        " WHERE import_id = ? ORDER BY recorded_at, id",
        (import_id,),
    ))
