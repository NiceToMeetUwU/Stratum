"""stamps feature: SQL + business logic (no HTTP here; docs/API.md "stamps").

An area's stamps are computed from the current places and reviews on every call
(scoring.pick_stamps), never stored. The candidates are every place in the area: the
places whose spot lies inside the area's circle (_CANDIDATES_SQL with a bbox prefilter,
then a haversine check), except events: they are temporary (expires_at set), so they
never become stamps; and except unverified local spots (ARCHITECTURE §1 "Local spots":
added by a member, merchant_id NULL, and no review by a local yet). That WHERE clause is
the one place to narrow the rule.

Only collections are stored (stamp_collections, one row per account and place).
Progress counts the collected places that are in the area's current stamp set, so a
collected place that drops out of the set (new reviews, a better place) stops counting
while its row is kept. Uncollected stamps are never described: callers only get a
count of them.

Collecting a hidden gem also records its permanent unlock (core.unlocks): 150 m is
inside the 500 m reveal radius, so Discover would reveal it on the spot too.

Services never commit: the router wraps every write in `with transaction(conn):`.
"""
from typing import Any, Dict, Iterable, List, Mapping, Optional

from ...core.db import Connection, placeholders
from ...core.geo import bbox_sql, haversine_m
from ...core.ids import now_iso
from ...core.unlocks import record_unlocks
from . import areas
from .scoring import pick_stamps

# Stamp candidates with what the score needs (per-role review counts and rating sums).
# Stored reviews are only 'local' or 'traveler' (merchants cannot review). A local spot
# counts only once verified: the same rule as Discover's `verified` (written out here,
# features never import each other).
_CANDIDATES_SQL = """
    SELECT p.id, p.category, p.lat, p.lng, p.hidden_gem,
           COUNT(r.id) FILTER (WHERE r.author_role = 'local')                AS local_count,
           COALESCE(SUM(r.rating) FILTER (WHERE r.author_role = 'local'), 0) AS local_sum,
           COUNT(r.id) FILTER (WHERE r.author_role = 'traveler')                AS traveler_count,
           COALESCE(SUM(r.rating) FILTER (WHERE r.author_role = 'traveler'), 0) AS traveler_sum
      FROM places p
      LEFT JOIN reviews r ON r.place_id = p.id
     WHERE {in_box} AND p.expires_at IS NULL
       AND (p.merchant_id IS NOT NULL OR EXISTS
            (SELECT 1 FROM reviews vr WHERE vr.place_id = p.id AND vr.author_role = 'local'))
     GROUP BY p.id
"""

_COLLECTED_SQL = """
    SELECT c.place_id, c.collected_at, p.name, p.category
      FROM stamp_collections c
      JOIN places p ON p.id = c.place_id
     WHERE c.user_id = ?
"""


def candidates(conn: Connection, area: Mapping[str, Any]) -> List[Dict[str, Any]]:
    """Every place inside the area's circle, with its review counts and rating sums."""
    in_box, params = bbox_sql(area["lat"], area["lng"], area["radius_m"], "p.lat", "p.lng")
    rows = conn.execute(_CANDIDATES_SQL.format(in_box=in_box), params)
    return [
        dict(r) for r in rows
        if haversine_m(area["lat"], area["lng"], r["lat"], r["lng"]) <= area["radius_m"]
    ]


def stamp_set(conn: Connection, area: Mapping[str, Any]) -> List[Dict[str, Any]]:
    """The area's current stamps (candidate rows, in pick order). Never send these to a client."""
    return pick_stamps(candidates(conn, area))


def _collected(conn: Connection, user_id: str, place_ids: Optional[Iterable[str]] = None) -> Dict[str, Dict[str, Any]]:
    """{place_id: CollectedStamp} of this account, optionally only for `place_ids`."""
    sql, params = _COLLECTED_SQL, [user_id]
    if place_ids is not None:
        ids = list(place_ids)
        if not ids:
            return {}
        sql += f" AND c.place_id IN ({placeholders(len(ids))})"
        params.extend(ids)
    return {
        r["place_id"]: {"place_id": r["place_id"], "name": r["name"], "category": r["category"],
                        "collected_at": r["collected_at"]}
        for r in conn.execute(sql, params)
    }


def _progress(area: Mapping[str, Any], stamps: List[Mapping[str, Any]],
              collected: Mapping[str, Mapping[str, Any]]) -> Dict[str, Any]:
    """API StampArea: the area, how many stamps it has, and the collected ones (oldest first)."""
    mine = sorted((dict(collected[s["id"]]) for s in stamps if s["id"] in collected),
                  key=lambda c: (c["collected_at"], c["place_id"]))
    complete = bool(stamps) and len(mine) == len(stamps)
    return {
        "id": area["id"], "name": area["name"], "lat": area["lat"], "lng": area["lng"],
        "radius_m": area["radius_m"],
        "total": len(stamps),
        "collected_count": len(mine),
        "complete": complete,
        "completed_at": mine[-1]["collected_at"] if complete else None,
        "stamps": mine,
    }


def list_progress(conn: Connection, user_id: str) -> List[Dict[str, Any]]:
    """Every area (STAMP_AREAS order) with this account's progress."""
    collected = _collected(conn, user_id)
    return [_progress(area, stamp_set(conn, area), collected) for area in areas.STAMP_AREAS]


def collect_nearby(conn: Connection, user_id: str, lat: float, lng: float) -> Dict[str, Any]:
    """Collect every stamp within areas.COLLECT_RADIUS_M of (lat, lng) for this account.

    Returns {"collected": CollectedStamp[] (new in this call), "area": StampArea | None}
    for the area near the position (area_near). Writes stamp_collections and, for hidden
    gems, place_unlocks; idempotent. Never commits.
    """
    area = areas.area_near(lat, lng)
    if area is None:
        return {"collected": [], "area": None}
    stamps = stamp_set(conn, area)
    in_range = [s for s in stamps if haversine_m(lat, lng, s["lat"], s["lng"]) <= areas.COLLECT_RADIUS_M]
    new_ids: List[str] = []
    when = now_iso()
    for stamp in in_range:
        inserted = conn.execute(
            "INSERT INTO stamp_collections (user_id, place_id, area_id, collected_at) VALUES (?, ?, ?, ?)"
            " ON CONFLICT (user_id, place_id) DO NOTHING RETURNING place_id",
            (user_id, stamp["id"], area["id"], when),
        ).fetchone()
        if inserted is not None:
            new_ids.append(stamp["id"])
    gems = [s["id"] for s in in_range if s["hidden_gem"] and s["id"] in new_ids]
    if gems:
        record_unlocks(conn, "place", user_id, gems)
    collected = _collected(conn, user_id, [s["id"] for s in stamps])
    return {
        "collected": [collected[place_id] for place_id in new_ids],
        "area": _progress(area, stamps, collected),
    }
