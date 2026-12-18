"""Unlock on site, shared by hidden gems (discover) and capsules (ARCHITECTURE §1).

A hidden item is shown as an approximate circle until the viewer is on site. The
circle's centre is stable per id and keyed by the server secret, and walking into
the circle always counts as on site. An account keeps every item it has opened
that way (`place_unlocks` / `capsule_unlocks`), so the item stays open from
anywhere. The features keep their own rules (who may see what, which radius);
this module holds the parts both share. Writes never commit: the caller wraps
record_unlocks in `with transaction(conn):`.
"""
from typing import Any, FrozenSet, Iterable, Mapping, Tuple

from . import config
from .db import Connection
from .geo import approximate_point, haversine_m
from .ids import now_iso

# kind -> (table, id column). Fixed names keep the SQL below safe.
_TABLES = {"place": ("place_unlocks", "place_id"), "capsule": ("capsule_unlocks", "capsule_id")}


def approx_centre(item: Mapping[str, Any]) -> Tuple[float, float]:
    """Centre of the approximate circle `item` (needs id, lat, lng) is shown with while hidden."""
    return approximate_point(item["id"], item["lat"], item["lng"], config.APPROX_RADIUS_M,
                             config.location_secret())


def in_approx_circle(item: Mapping[str, Any], lat: float, lng: float) -> bool:
    """Whether (lat, lng) lies inside the approximate circle of `item`."""
    a_lat, a_lng = approx_centre(item)
    return haversine_m(lat, lng, a_lat, a_lng) <= config.APPROX_RADIUS_M


def unlocked_ids(conn: Connection, kind: str, user_id: str) -> FrozenSet[str]:
    """Ids of the places or capsules (`kind`) this account has opened on site before."""
    table, column = _TABLES[kind]
    rows = conn.execute(f"SELECT {column} FROM {table} WHERE user_id = ?", (user_id,))
    return frozenset(r[column] for r in rows)


def record_unlocks(conn: Connection, kind: str, user_id: str, ids: Iterable[str]) -> None:
    """Remember that this account opened these places or capsules (idempotent; caller commits)."""
    table, column = _TABLES[kind]
    when = now_iso()
    conn.executemany(
        f"INSERT INTO {table} (user_id, {column}, unlocked_at) VALUES (?, ?, ?)"
        f" ON CONFLICT (user_id, {column}) DO NOTHING",
        [(user_id, item_id, when) for item_id in ids],
    )
