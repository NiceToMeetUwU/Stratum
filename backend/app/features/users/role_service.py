"""Contextual role (local / traveler / merchant) — docs/ARCHITECTURE.md §1.

Other features call role_for() when they need to snapshot `author_role` on a review or
chat message; GET /me/context uses compute_context(). decide_role() is the pure rule.
"""
from typing import Any, Dict, Mapping, Optional, Tuple

from ...core.db import Connection
from ...core import config
from ...core.areas import area_label_for
from ...core.geo import haversine_m
from . import service


def decide_role(
    account_type: str, distance_from_home_m: Optional[float], frequent_days: int, curator: bool = False
) -> Tuple[str, str]:
    """Return (role, reason) following the rules in order. A curator (users.is_curator: the
    team accounts that recommend places) is a local everywhere."""
    if account_type == "merchant":
        return "merchant", "merchant"
    if curator:
        return "local", "curator"
    if distance_from_home_m is not None and distance_from_home_m <= config.HOME_RADIUS_M:
        return "local", "home"
    if frequent_days >= config.FREQUENT_MIN_DAYS:
        return "local", "frequent"
    return "traveler", "away"


def _distance_from_home(user: Mapping[str, Any], lat: float, lng: float) -> Optional[float]:
    if user["home_lat"] is None or user["home_lng"] is None:
        return None
    return haversine_m(lat, lng, user["home_lat"], user["home_lng"])


def _role(
    conn: Connection, user: Mapping[str, Any], lat: float, lng: float
) -> Tuple[str, str, Optional[float]]:
    """(role, reason, distance from home) for `user` (a users row) at (lat, lng)."""
    distance = None if user["account_type"] == "merchant" else _distance_from_home(user, lat, lng)
    curator = bool(user.get("is_curator"))
    role, reason = decide_role(user["account_type"], distance, 0, curator)
    if role == "traveler":  # only then can footprint days change it: skip the query otherwise
        days = service.count_footprint_days_near(conn, user["id"], lat, lng, config.FREQUENT_RADIUS_M)
        role, reason = decide_role(user["account_type"], distance, days, curator)
    return role, reason, distance


def compute_context(
    conn: Connection, user: Mapping[str, Any], lat: float, lng: float
) -> Dict[str, Any]:
    """Context dict (see docs/API.md) for `user` (a users row) at (lat, lng)."""
    role, reason, distance = _role(conn, user, lat, lng)
    return {
        "role": role,
        "reason": reason,
        "area_label": area_label_for(lat, lng),
        "distance_from_home_m": round(distance) if distance is not None else None,
        "home_label": user["home_label"],
    }


def role_for(conn: Connection, user: Mapping[str, Any], lat: float, lng: float) -> str:
    """Just the role string: 'local' | 'traveler' | 'merchant'."""
    return _role(conn, user, lat, lng)[0]
