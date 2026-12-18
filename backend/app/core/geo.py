"""Geometry helpers (pure functions)."""
import hashlib
import hmac
import math
from datetime import date, datetime, timedelta
from typing import Any, Callable, List, Optional, Sequence, Tuple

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



def utc_offset_hours(lng: float) -> int:
    """Approximate UTC offset of a place: round(lng / 15) h, rounding halves up like
    JavaScript's Math.round (Python's round() would send 127.5 E to +8, JS to +9).
    The single rule for place-local dates on both backend and frontend
    (web/js/features/footprints/format.js)."""
    return int(math.floor(lng / 15 + 0.5))


def local_date(when: datetime, lng: Optional[float] = None, offset_hours: Optional[int] = None) -> date:
    """Approximate local calendar date at the place: UTC + utc_offset_hours(lng),
    or UTC + offset_hours when given (e.g. an import's mean offset)."""
    hours = offset_hours if offset_hours is not None else utc_offset_hours(lng or 0.0)
    try:
        return (when + timedelta(hours=hours)).date()
    except OverflowError:  # within hours of year 1 / 9999
        return when.date()


def offset_point(lat: float, lng: float, distance_m: float, bearing_rad: float) -> Tuple[float, float]:
    """The point `distance_m` away from (lat, lng) at `bearing_rad` (0 = north), on the sphere."""
    d = distance_m / EARTH_RADIUS_M
    p1, l1 = math.radians(lat), math.radians(lng)
    p2 = math.asin(math.sin(p1) * math.cos(d) + math.cos(p1) * math.sin(d) * math.cos(bearing_rad))
    l2 = l1 + math.atan2(math.sin(bearing_rad) * math.sin(d) * math.cos(p1),
                         math.cos(d) - math.sin(p1) * math.sin(p2))
    lng2 = (math.degrees(l2) + 540.0) % 360.0 - 180.0
    return math.degrees(p2), lng2


def approximate_point(key: str, lat: float, lng: float, radius_m: float, secret: bytes) -> Tuple[float, float]:
    """Centre of a circle of `radius_m` that contains (lat, lng), for showing a locked spot.

    The offset (25-75 % of the radius, any direction) comes from an HMAC of `key`
    (e.g. the row id) with a server secret: stable across requests, so averaging
    many answers does not converge on the real spot, and not computable by clients.
    Pass core.config.location_secret() as `secret`.
    """
    digest = hmac.new(secret, key.encode("utf-8"), hashlib.sha256).digest()
    frac_dist = int.from_bytes(digest[:4], "big") / 0xFFFFFFFF
    frac_angle = int.from_bytes(digest[4:8], "big") / 0xFFFFFFFF
    return offset_point(lat, lng, radius_m * (0.25 + 0.5 * frac_dist), 2 * math.pi * frac_angle)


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
