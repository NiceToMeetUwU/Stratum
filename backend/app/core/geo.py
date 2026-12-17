"""Geometry helpers (pure functions)."""
import math
from typing import Any, Callable, List, Sequence, Tuple

EARTH_RADIUS_M = 6371008.8
# Safety margin so the rectangular SQL prefilter always contains the exact circle
# (float error, and the latitude where a circle's longitude span is widest).
_BBOX_MARGIN = 1.001


def haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance in metres."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(a)))


def bbox_around(lat: float, lng: float, radius_m: float) -> Tuple[float, float, float, float]:
    """(min_lat, min_lng, max_lat, max_lng) that fully contains the haversine circle.

    Uses the same sphere as haversine_m, takes the longitude span at the circle's
    highest-|lat| edge (where it is widest), and adds a small margin. Longitudes may
    fall outside [-180, 180]; use bbox_sql() to turn this into a SQL prefilter that
    handles the antimeridian. Always re-check candidates with haversine_m.
    """
    dlat = math.degrees(radius_m / EARTH_RADIUS_M) * _BBOX_MARGIN
    edge_lat = min(abs(lat) + dlat, 90.0)
    cos_edge = math.cos(math.radians(edge_lat))
    if edge_lat >= 89.9 or cos_edge <= 1e-9:
        dlng = 180.0  # circle touches a pole: every longitude is possible
    else:
        dlng = min(math.degrees(radius_m / (EARTH_RADIUS_M * cos_edge)) * _BBOX_MARGIN, 180.0)
    return (max(lat - dlat, -90.0), lng - dlng, min(lat + dlat, 90.0), lng + dlng)


def bbox_sql(
    lat: float, lng: float, radius_m: float, lat_col: str = "lat", lng_col: str = "lng"
) -> Tuple[str, List[float]]:
    """SQL prefilter `(fragment, params)` for points within radius_m of (lat, lng).

    Example: `sql, params = bbox_sql(lat, lng, r, "p.lat", "p.lng")`, then
    `WHERE ... AND {sql}`. Wraps correctly across the +/-180 meridian.
    Column names are interpolated, so only pass trusted identifiers.
    """
    min_lat, min_lng, max_lat, max_lng = bbox_around(lat, lng, radius_m)
    lat_part = f"{lat_col} BETWEEN ? AND ?"
    if max_lng - min_lng >= 360.0:
        return lat_part, [min_lat, max_lat]
    if min_lng < -180.0:  # e.g. -185..-170 -> lng >= 175 OR lng <= -170
        return (f"{lat_part} AND ({lng_col} >= ? OR {lng_col} <= ?)",
                [min_lat, max_lat, min_lng + 360.0, max_lng])
    if max_lng > 180.0:  # e.g. 170..185 -> lng >= 170 OR lng <= -175
        return (f"{lat_part} AND ({lng_col} >= ? OR {lng_col} <= ?)",
                [min_lat, max_lat, min_lng, max_lng - 360.0])
    return f"{lat_part} AND {lng_col} BETWEEN ? AND ?", [min_lat, max_lat, min_lng, max_lng]


def _is_visit(p: Any) -> bool:
    return isinstance(p, dict) and p.get("kind") == "visit"


def downsample(
    points: Sequence[Any],
    max_points: int,
    keep: Callable[[Any], bool] = _is_visit,
) -> List[Any]:
    """Evenly thin `points` to about `max_points`, preserving order.

    Points where keep(p) is true (default: kind == 'visit') are always kept,
    even if that alone exceeds max_points. First and last of the remaining
    points are kept when budget allows.
    """
    if max_points <= 0 or len(points) <= max_points:
        return list(points)
    kept = {i for i, p in enumerate(points) if keep(p)}
    others = [i for i in range(len(points)) if i not in kept]
    budget = max_points - len(kept)
    if budget > 0 and others:
        if budget == 1:
            kept.add(others[0])
        else:
            step = (len(others) - 1) / (budget - 1)
            kept.update(others[round(k * step)] for k in range(budget))
    return [points[i] for i in sorted(kept)]
