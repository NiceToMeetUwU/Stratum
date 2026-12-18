"""footprints feature: business logic + SQL (docs/API.md "footprints").

Visibility rule (used everywhere): a viewer sees ALL of their own imports and
their friends' imports with visibility='friends'. Never anyone else's.

Service functions never commit; the router wraps writes in core.db.transaction
and the seed runner commits once at the end.

Place-local dates: every footprint date uses UTC + round(lng / 15) h
(parsers.utc_offset_hours). A whole import uses the offset of the mean
longitude of its points, exposed as FootprintImport.utc_offset_hours so
clients can format started_at..ended_at without loading points.
"""
import sqlite3
from datetime import date
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from ...core import config
from ...core.areas import area_label_for
from ...core.db import rows_to_dicts
from ...core.geo import bbox_sql, downsample, haversine_m
from ...core.ids import new_id, now_iso, parse_iso
from ...core.schemas import user_columns, user_public
from ..users import service as users_service
from .parsers import local_date, mean_longitude, utc_offset_hours

MAX_MEMORIES = 20
Bbox = Tuple[float, float, float, float]  # (min_lat, min_lng, max_lat, max_lng)
Position = Tuple[float, float]  # (lat, lng) of the viewer

_IMPORT_SELECT = (
    "SELECT i.id, i.user_id, i.title, i.source, i.started_at, i.ended_at, i.point_count,"
    " i.visit_count, i.visibility, i.created_at, " + user_columns("u", "u_") +
    " FROM footprint_imports i JOIN users u ON u.id = i.user_id"
)
_IMPORT_FIELDS = ("id", "title", "source", "started_at", "ended_at", "point_count",
                  "visit_count", "visibility", "created_at")


def import_to_api(row: Any, utc_offset: int = 0) -> Dict[str, Any]:
    """DB row (from _IMPORT_SELECT) + its utc offset (see import_offsets) -> FootprintImport dict."""
    data = {f: row[f] for f in _IMPORT_FIELDS}
    data["utc_offset_hours"] = utc_offset
    data["user"] = user_public(row, prefix="u_")
    return data


def import_offsets(conn: sqlite3.Connection, import_ids: Sequence[str]) -> Dict[str, int]:
    """{import_id: utc_offset_hours of the mean longitude of its points} (0 if no points).

    Same result as parsers.mean_longitude, computed in SQL (index on import_id):
    if the points span more than 180 degrees of longitude, average them on 0..360.
    """
    if not import_ids:
        return {}
    rows = conn.execute(
        "SELECT import_id, MIN(lng) AS lo, MAX(lng) AS hi, AVG(lng) AS mean,"
        " AVG(CASE WHEN lng < 0 THEN lng + 360 ELSE lng END) AS mean360"
        f" FROM footprint_points WHERE import_id IN ({_placeholders(len(import_ids))})"
        " GROUP BY import_id",
        tuple(import_ids),
    )
    offsets = {}
    for r in rows:
        mean = r["mean"]
        if r["hi"] - r["lo"] > 180:
            mean = r["mean360"] - 360 if r["mean360"] > 180 else r["mean360"]
        offsets[r["import_id"]] = utc_offset_hours(mean)
    return {imp_id: offsets.get(imp_id, 0) for imp_id in import_ids}


def _rows_to_api(conn: sqlite3.Connection, rows: Sequence[Any]) -> List[Dict[str, Any]]:
    offsets = import_offsets(conn, [r["id"] for r in rows])
    return [import_to_api(r, offsets[r["id"]]) for r in rows]


# ---- titles --------------------------------------------------------------------
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _md(day: date) -> str:
    return f"{_MONTHS[day.month - 1]} {day.day}"


def default_title(points: Sequence[Dict[str, Any]], utc_offset: Optional[int] = None) -> str:
    """Date-based English title, in the place's local dates (offset of the mean longitude
    unless `utc_offset` is given):

        'Footprints · Nov 19, 2023'               (one day)
        'Footprints · Nov 18–20, 2023'            (same month)
        'Footprints · Nov 28 – Dec 2, 2023'       (same year)
        'Footprints · Dec 30, 2023 – Jan 2, 2024' (years differ)
        'My footprints'                           (no points)
    """
    if not points:
        return "My footprints"
    if utc_offset is None:
        utc_offset = utc_offset_hours(mean_longitude(p["lng"] for p in points) or 0.0)
    start = local_date(parse_iso(points[0]["t"]), offset_hours=utc_offset)
    end = local_date(parse_iso(points[-1]["t"]), offset_hours=utc_offset)
    if start == end:
        span = f"{_md(start)}, {start.year}"
    elif (start.year, start.month) == (end.year, end.month):
        span = f"{_md(start)}–{end.day}, {start.year}"
    elif start.year == end.year:
        span = f"{_md(start)} – {_md(end)}, {start.year}"
    else:
        span = f"{_md(start)}, {start.year} – {_md(end)}, {end.year}"
    return f"Footprints · {span}"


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
    data = import_to_api(row, import_offsets(conn, [import_id])[import_id])
    data["user_id"] = row["user_id"]
    return data


def list_user_imports(conn: sqlite3.Connection, user_id: str) -> List[Dict[str, Any]]:
    """A user's own imports, newest trip first."""
    rows = conn.execute(
        _IMPORT_SELECT + " WHERE i.user_id = ? ORDER BY i.started_at DESC, i.created_at DESC",
        (user_id,),
    ).fetchall()
    return _rows_to_api(conn, rows)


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


def _point_to_api(r: Any) -> Dict[str, Any]:
    return {"lat": r["lat"], "lng": r["lng"], "t": r["recorded_at"],
            "kind": r["kind"], "place_name": r["place_name"]}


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
        grouped.setdefault(r["import_id"], []).append(_point_to_api(r))
    return grouped


class _Withheld:
    """Running count / sums of the withheld points of one trail, for hidden_point_count + hint."""

    __slots__ = ("count", "sum_lat", "sum_lng", "sum_lng360", "lo", "hi")

    def __init__(self) -> None:
        self.count, self.sum_lat, self.sum_lng, self.sum_lng360 = 0, 0.0, 0.0, 0.0
        self.lo, self.hi = 180.0, -180.0

    def add_point(self, lat: float, lng: float) -> None:
        self.add(1, lat, lng, lng + 360 if lng < 0 else lng, lng, lng)

    def add(self, count: int, sum_lat: float, sum_lng: float, sum_lng360: float,
            lo: float, hi: float) -> None:
        self.count += count
        self.sum_lat += sum_lat
        self.sum_lng += sum_lng
        self.sum_lng360 += sum_lng360
        self.lo, self.hi = min(self.lo, lo), max(self.hi, hi)

    def hint(self) -> Optional[Dict[str, Any]]:
        """Mean of the withheld points rounded to HINT_GRID_DEG (never the exact spot)."""
        if not self.count:
            return None
        lat = self.sum_lat / self.count
        lng = self.sum_lng / self.count
        if self.hi - self.lo > 180:  # spans the antimeridian: average on 0..360 (like import_offsets)
            lng = self.sum_lng360 / self.count
        lat, lng = _snap(lat), _snap(lng)
        if lng > 180:
            lng = round(lng - 360, 6)
        return {"lat": lat, "lng": lng, "area_label": area_label_for(lat, lng)}


def _snap(value: float) -> float:
    grid = config.HINT_GRID_DEG
    return round(round(value / grid) * grid, 6)


def _in_bbox(bbox: Optional[Bbox], lat: float, lng: float) -> bool:
    """Same containment as _bbox_sql (a box with min_lng > max_lng crosses the antimeridian)."""
    if bbox is None:
        return True
    min_lat, min_lng, max_lat, max_lng = bbox
    if not min_lat <= lat <= max_lat:
        return False
    if min_lng <= max_lng:
        return min_lng <= lng <= max_lng
    return lng >= min_lng or lng <= max_lng


def _friend_points(conn: sqlite3.Connection, import_ids: List[str], bbox: Optional[Bbox],
                   position: Optional[Position]) -> Tuple[Dict[str, List[Dict[str, Any]]], Dict[str, _Withheld]]:
    """Friends' points split into returned (within the reveal radius AND in bbox) and withheld.

    Withheld points are counted over the WHOLE trail, ignoring bbox: otherwise a client
    could shrink the box until hidden_point_count / hint located them exactly.
    Each point is read once: the reveal circle's bounding box selects the candidate
    rows (re-checked with haversine), and the points outside it are only aggregated in SQL.
    """
    returned: Dict[str, List[Dict[str, Any]]] = {}
    withheld: Dict[str, _Withheld] = {}
    if not import_ids:
        return returned, withheld
    ids_sql = f"import_id IN ({_placeholders(len(import_ids))})"
    outside_sql, outside_params = "", []
    if position is not None:
        lat, lng = position
        radius = config.FRIEND_TRAIL_REVEAL_RADIUS_M
        near_sql, near_params = bbox_sql(lat, lng, radius)
        rows = conn.execute(
            "SELECT import_id, lat, lng, recorded_at, kind, place_name FROM footprint_points"
            f" WHERE {ids_sql} AND {near_sql}"
            " ORDER BY import_id, recorded_at, id",
            (*import_ids, *near_params),
        )
        for r in rows:
            if haversine_m(lat, lng, r["lat"], r["lng"]) > radius:
                withheld.setdefault(r["import_id"], _Withheld()).add_point(r["lat"], r["lng"])
            elif _in_bbox(bbox, r["lat"], r["lng"]):
                returned.setdefault(r["import_id"], []).append(_point_to_api(r))
        outside_sql, outside_params = f" AND NOT ({near_sql})", near_params
    rows = conn.execute(
        "SELECT import_id, COUNT(*) AS n, SUM(lat) AS sum_lat, SUM(lng) AS sum_lng,"
        " SUM(CASE WHEN lng < 0 THEN lng + 360 ELSE lng END) AS sum_lng360,"
        " MIN(lng) AS lo, MAX(lng) AS hi FROM footprint_points"
        f" WHERE {ids_sql}{outside_sql} GROUP BY import_id",
        (*import_ids, *outside_params),
    )
    for r in rows:
        withheld.setdefault(r["import_id"], _Withheld()).add(
            r["n"], r["sum_lat"], r["sum_lng"], r["sum_lng360"], r["lo"], r["hi"])
    return returned, withheld


def list_trails(
    conn: sqlite3.Connection,
    viewer_id: str,
    user_ids: Optional[Iterable[str]] = None,
    bbox: Optional[Bbox] = None,
    max_points: int = 1500,
    position: Optional[Position] = None,
) -> List[Dict[str, Any]]:
    """Trails visible to viewer (see module docstring).

    Unlock on site (ARCHITECTURE §1): friends' points are only returned within
    FRIEND_TRAIL_REVEAL_RADIUS_M of `position` (none without it); the others, over the
    whole trail (bbox ignored), are withheld and summarized as hidden_point_count + a
    coarse hint. Own trails are never gated. A trail is dropped when it has no returned
    point in bbox and no hint inside bbox.
    """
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
    points = _points_by_import(conn, [r["id"] for r in rows if r["user_id"] == viewer_id], bbox)
    friend_points, withheld = _friend_points(
        conn, [r["id"] for r in rows if r["user_id"] != viewer_id], bbox, position)
    points.update(friend_points)
    hints = {imp_id: w.hint() for imp_id, w in withheld.items()}

    def included(imp_id: str) -> bool:
        hint = hints.get(imp_id)
        return bool(points.get(imp_id)) or (hint is not None and _in_bbox(bbox, hint["lat"], hint["lng"]))

    rows = [r for r in rows if included(r["id"])]
    trails = _rows_to_api(conn, rows)
    for trail in trails:
        trail["points"] = downsample(points.get(trail["id"], []), max_points)  # keeps every visit
        hidden = withheld.get(trail["id"])
        trail["hidden_point_count"] = hidden.count if hidden else 0
        trail["hint"] = hints.get(trail["id"])
    return trails


# ---- nearby memories -----------------------------------------------------------
def nearby_memories(conn: sqlite3.Connection, viewer_id: str, lat: float, lng: float,
                    radius_m: float) -> List[Dict[str, Any]]:
    """Friends' (never own) visit points within radius_m, from 'friends' imports.

    One memory per (friend, place_name) — the latest — sorted by distance, max 20.
    Unnamed visits are grouped by ~10 m rounded coordinates instead of name.
    """
    box_sql, box_params = bbox_sql(lat, lng, radius_m, "p.lat", "p.lng")
    rows = conn.execute(
        "SELECT p.import_id, p.lat, p.lng, p.recorded_at, p.place_name, p.user_id,"
        " i.title AS import_title, " + user_columns("u", "u_") +
        " FROM footprint_points p"
        " JOIN footprint_imports i ON i.id = p.import_id"
        " JOIN friendships f ON f.user_id = ? AND f.friend_id = p.user_id"
        " JOIN users u ON u.id = p.user_id"
        " WHERE p.kind = 'visit' AND i.visibility = 'friends' AND p.user_id != ?"
        " AND " + box_sql,
        [viewer_id, viewer_id] + box_params,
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
