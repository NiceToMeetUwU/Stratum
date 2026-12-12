"""Geometry helpers (pure functions)."""
import math
from typing import Any, Callable, List, Sequence, Tuple

EARTH_RADIUS_M = 6371008.8
_M_PER_DEG_LAT = 111320.0


def haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance in metres."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(a)))


def bbox_around(lat: float, lng: float, radius_m: float) -> Tuple[float, float, float, float]:
    """(min_lat, min_lng, max_lat, max_lng) enclosing a circle.

    Use it as a cheap SQL prefilter (`lat BETWEEN ? AND ? AND lng BETWEEN ? AND ?`),
    then filter exactly with haversine_m.
    """
    dlat = radius_m / _M_PER_DEG_LAT
    cos_lat = max(math.cos(math.radians(lat)), 1e-6)
    dlng = min(radius_m / (_M_PER_DEG_LAT * cos_lat), 180.0)
    return (lat - dlat, lng - dlng, lat + dlat, lng + dlng)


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
