"""discover feature: SQL + business logic (no HTTP here).

Places are returned as API-shaped dicts (docs/API.md "Place"); the review
summary (overall / local / traveler counts and averages) is aggregated in SQL.

Unlock on site (docs/ARCHITECTURE.md §1): a hidden gem is only revealed to a
viewer within HIDDEN_GEM_REVEAL_RADIUS_M of it or inside its approximate circle
(or to the merchant that owns it, or the member who added it). A signed-in account
keeps every gem it has revealed that way (place_unlocks), so it stays revealed from
anywhere. Which places are hidden gems (places.hidden_gem) is decided only by the
stamps feature's daily ranking (ARCHITECTURE §1 "Hidden gems & stamps"); nothing here
writes the flag except as 0 for a new place.
Every place-returning function applies that gate; a locked gem has no name,
description, tags, photo or merchant, and its lat/lng is an approximate centre.

Verified (ARCHITECTURE §1 "Local spots"): a shop's place always is; a local spot
(merchant_id NULL) is once one of its reviews has author_role 'local'. Computed in
_PLACE_SELECT on every read (VERIFIED_SQL), never stored.

Services never commit: the router wraps every write in `with transaction(conn):`.
"""
import json
import math
from datetime import datetime, timedelta, timezone
from typing import AbstractSet, Any, Dict, FrozenSet, Iterable, List, Mapping, Optional

from ...core import config
from ...core.areas import KNOWN_AREAS, area_label_for
from ...core.db import Connection, update_by_id
from ...core.geo import bbox_sql, haversine_m
from ...core.ids import new_id, now_iso, to_iso
from ...core.schemas import user_columns, user_public
from ...core.unlocks import approx_centre, in_approx_circle
from ..users import role_service

DEFAULT_RADIUS_M = 20_000  # same scale as HOME_RADIUS_M: the picks of your whole city
AREA_CELL_DEG = 0.1  # list_areas: places outside every known area are grouped in cells this size (~11 km)
_KNOWN_AREA_LABELS = frozenset(a["label"] for a in KNOWN_AREAS)

# Per-place review aggregates; averages rounded to 2 decimals (e.g. 4.67).
_REVIEW_STATS_SQL = """
    SELECT place_id,
           COUNT(*)                                                         AS rs_count,
           ROUND(AVG(rating), 2)                                            AS rs_avg,
           COUNT(*) FILTER (WHERE author_role = 'local')                    AS rs_local_count,
           ROUND(AVG(CASE WHEN author_role = 'local' THEN rating END), 2)   AS rs_local_avg,
           COUNT(*) FILTER (WHERE author_role = 'traveler')                 AS rs_traveler_count,
           ROUND(AVG(CASE WHEN author_role = 'traveler' THEN rating END), 2) AS rs_traveler_avg
      FROM reviews
     GROUP BY place_id
"""

# A shop's place, or a local spot with at least one review by a local (computed, never stored).
VERIFIED_SQL = (
    "(p.merchant_id IS NOT NULL OR EXISTS"
    " (SELECT 1 FROM reviews vr WHERE vr.place_id = p.id AND vr.author_role = 'local'))"
)

_PLACE_SELECT = f"""
    SELECT p.*, m.name AS m_name, m.category AS m_category, {user_columns("a", "a_")},
           {VERIFIED_SQL} AS verified,
           COALESCE(rs.rs_count, 0)          AS rs_count,          rs.rs_avg,
           COALESCE(rs.rs_local_count, 0)    AS rs_local_count,    rs.rs_local_avg,
           COALESCE(rs.rs_traveler_count, 0) AS rs_traveler_count, rs.rs_traveler_avg
      FROM places p
      LEFT JOIN merchants m ON m.id = p.merchant_id
      LEFT JOIN users a ON a.id = p.added_by_user_id
      LEFT JOIN ({_REVIEW_STATS_SQL}) rs ON rs.place_id = p.id
"""

# Events (category 'event') vanish once expires_at has passed; nothing else expires.
# Times are UTC ISO text, so the string comparison is a time comparison. Every query
# that shows places uses this (bind now_iso()).
LIVE_SQL = "(p.expires_at IS NULL OR p.expires_at > ?)"


def _merchant_select() -> str:
    """_MERCHANT_SELECT; its place_count (live places only) binds now_iso() first."""
    return _MERCHANT_SELECT.format(live=LIVE_SQL)


def event_expiry(days: int) -> str:
    """expires_at for an event that stays on the map `days` days from now."""
    return to_iso(datetime.now(timezone.utc) + timedelta(days=days))


_MERCHANT_SELECT = """
    SELECT m.*, (SELECT COUNT(*) FROM places p WHERE p.merchant_id = m.id AND {live}) AS place_count
      FROM merchants m
"""


# ---- unlock on site ------------------------------------------------------------
def is_revealed(
    row: Mapping[str, Any],
    lat: Optional[float],
    lng: Optional[float],
    viewer_merchant_id: Optional[str] = None,
    unlocked: AbstractSet[str] = frozenset(),
) -> bool:
    """Whether the viewer may see this place's details (row needs id/lat/lng/hidden_gem/merchant_id).

    Regular places are always revealed. A hidden gem is revealed to the merchant
    that owns it, and to anyone whose (lat, lng) is within HIDDEN_GEM_REVEAL_RADIUS_M
    of the place or inside the approximate circle a locked gem is shown with.
    Once an account has revealed a gem that way it stays revealed for that account
    from anywhere (`unlocked`: the viewer's place_unlocks, see core.unlocks).

    The circle check keeps the promise "walking into the circle reveals it": the
    centre is up to 0.75 * APPROX_RADIUS_M from the real spot, so parts of the
    circle lie up to ~700 m from it, outside the 500 m radius. The circle is
    public already, so revealing inside it leaks nothing.
    """
    if not row["hidden_gem"]:
        return True
    if viewer_merchant_id is not None and row["merchant_id"] == viewer_merchant_id:
        return True
    if row["id"] in unlocked:
        return True
    if lat is None or lng is None:
        return False
    if haversine_m(lat, lng, row["lat"], row["lng"]) <= config.HIDDEN_GEM_REVEAL_RADIUS_M:
        return True
    return in_approx_circle(row, lat, lng)


def newly_unlocked(
    places: Iterable[Mapping[str, Any]],
    unlocked: AbstractSet[str],
    viewer_merchant_id: Optional[str] = None,
) -> List[str]:
    """Ids of hidden gems these API places show revealed for the first time: not in
    `unlocked` already and not the viewer's own merchant's (those are always open). A local
    spot has no merchant (`merchant` is None), so it is never the viewer's own."""
    return [
        p["id"] for p in places
        if p["hidden_gem"] and not p["locked"] and p["id"] not in unlocked
        and (viewer_merchant_id is None or (p["merchant"] or {}).get("id") != viewer_merchant_id)
    ]


# ---- row -> API dict ---------------------------------------------------------
def place_from_row(
    row: Mapping[str, Any],
    lat: Optional[float] = None,
    lng: Optional[float] = None,
    viewer_merchant_id: Optional[str] = None,
    unlocked: AbstractSet[str] = frozenset(),
) -> Dict[str, Any]:
    """Build an API Place from a _PLACE_SELECT row, as seen by a viewer at (lat, lng).

    distance_m is relative to (lat, lng). A hidden gem the viewer has not
    revealed (is_revealed) is returned locked: details nulled, lat/lng moved to
    the approximate centre, and distance_m measured to that centre.
    """
    locked = not is_revealed(row, lat, lng, viewer_merchant_id, unlocked)
    if locked:
        p_lat, p_lng = approx_centre(row)
    else:
        p_lat, p_lng = row["lat"], row["lng"]
    distance = None if lat is None or lng is None else round(haversine_m(lat, lng, p_lat, p_lng))
    return {
        "id": row["id"],
        "name": None if locked else row["name"],
        "category": row["category"],
        "description": None if locked else row["description"],
        "lat": p_lat,
        "lng": p_lng,
        "area_label": row["area_label"],
        "hidden_gem": bool(row["hidden_gem"]),
        "tags": [] if locked else json.loads(row["tags"] or "[]"),
        "photo_url": None if locked else row["photo_url"],
        "merchant": None if locked or row["merchant_id"] is None else {
            "id": row["merchant_id"], "name": row["m_name"], "category": row["m_category"],
        },
        "added_by": None if locked or row["added_by_user_id"] is None else user_public(row, "a_"),
        "verified": bool(row["verified"]),
        "distance_m": distance,
        "locked": locked,
        "approx_radius_m": config.APPROX_RADIUS_M if locked else None,
        "expires_at": row["expires_at"],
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
        "edited_at": row["edited_at"],
    }


# ---- places ------------------------------------------------------------------
def list_places(
    conn: Connection,
    lat: Optional[float] = None,
    lng: Optional[float] = None,
    radius_m: float = DEFAULT_RADIUS_M,
    category: Optional[str] = None,
    hidden_gem: Optional[bool] = None,
    viewer_merchant_id: Optional[str] = None,
    unlocked: AbstractSet[str] = frozenset(),
) -> List[Dict[str, Any]]:
    """All places, or (with lat/lng) those within radius_m sorted by distance.

    Radius search = SQL bounding-box prefilter (uses idx_places_latlng),
    then an exact haversine check in Python. For locked hidden gems the check
    and the order use the approximate centre (never the real spot), which is
    at most APPROX_RADIUS_M from it, so the prefilter is widened by that much.
    """
    where: List[str] = [LIVE_SQL]
    params: List[Any] = [now_iso()]
    if category:
        where.append("p.category = ?")
        params.append(category)
    if hidden_gem is not None:
        where.append("p.hidden_gem = ?")
        params.append(1 if hidden_gem else 0)
    near = lat is not None and lng is not None
    if near:
        box_sql, box_params = bbox_sql(lat, lng, radius_m + config.APPROX_RADIUS_M, "p.lat", "p.lng")
        where.append(box_sql)
        params.extend(box_params)

    sql = _PLACE_SELECT
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY p.created_at DESC, p.id"
    places = [place_from_row(r, lat, lng, viewer_merchant_id, unlocked) for r in conn.execute(sql, params)]
    if not near:
        return places
    places = [p for p in places if p["distance_m"] <= radius_m]
    places.sort(key=lambda p: p["distance_m"])
    return places


def list_areas(
    conn: Connection,
    category: Optional[str] = None,
    hidden_gem: Optional[bool] = None,
) -> List[Dict[str, Any]]:
    """How many places each area has (most first), for the map's area markers.

    Viewer-independent: every point is the mean of public positions, and a hidden gem
    counts at its approximate centre (where GET /places shows it to a viewer far away),
    never at its real spot. Places outside every known area are grouped in
    AREA_CELL_DEG cells with label None, because their stored label is a coordinate.
    """
    where: List[str] = [LIVE_SQL]
    params: List[Any] = [now_iso()]
    if category:
        where.append("p.category = ?")
        params.append(category)
    if hidden_gem is not None:
        where.append("p.hidden_gem = ?")
        params.append(1 if hidden_gem else 0)
    sql = "SELECT p.id, p.lat, p.lng, p.hidden_gem, p.area_label FROM places p"
    if where:
        sql += " WHERE " + " AND ".join(where)

    groups: Dict[Any, Dict[str, Any]] = {}
    for row in conn.execute(sql, params):
        lat, lng = approx_centre(row) if row["hidden_gem"] else (row["lat"], row["lng"])
        label = row["area_label"] if row["area_label"] in _KNOWN_AREA_LABELS else None
        key = label if label is not None else (math.floor(lat / AREA_CELL_DEG), math.floor(lng / AREA_CELL_DEG))
        group = groups.setdefault(key, {"label": label, "lat": 0.0, "lng": 0.0, "count": 0})
        group["lat"] += lat
        group["lng"] += lng
        group["count"] += 1

    areas = [
        {"label": g["label"], "lat": round(g["lat"] / g["count"], 5),
         "lng": round(g["lng"] / g["count"], 5), "count": g["count"]}
        for g in groups.values()
    ]
    areas.sort(key=lambda a: (-a["count"], a["label"] is None, a["label"] or "", a["lat"], a["lng"]))
    return areas


def get_place(
    conn: Connection,
    place_id: str,
    lat: Optional[float] = None,
    lng: Optional[float] = None,
    viewer_merchant_id: Optional[str] = None,
    unlocked: AbstractSet[str] = frozenset(),
) -> Optional[Dict[str, Any]]:
    """One place as seen by a viewer at (lat, lng) (see place_from_row), or None (also
    for an event that has ended)."""
    row = conn.execute(_PLACE_SELECT + " WHERE p.id = ? AND " + LIVE_SQL, (place_id, now_iso())).fetchone()
    return place_from_row(row, lat, lng, viewer_merchant_id, unlocked) if row else None


def list_merchant_places(
    conn: Connection,
    merchant_id: str,
    lat: Optional[float] = None,
    lng: Optional[float] = None,
    viewer_merchant_id: Optional[str] = None,
    unlocked: AbstractSet[str] = frozenset(),
) -> List[Dict[str, Any]]:
    """A merchant's places, newest first, as seen by a viewer at (lat, lng).

    Pass viewer_merchant_id=merchant_id for the owner's own view (nothing locked).
    """
    rows = conn.execute(
        _PLACE_SELECT + " WHERE p.merchant_id = ? AND " + LIVE_SQL + " ORDER BY p.created_at DESC, p.id",
        (merchant_id, now_iso()),
    )
    return [place_from_row(r, lat, lng, viewer_merchant_id, unlocked) for r in rows]


def create_place(conn: Connection, merchant_id: str, data: Mapping[str, Any]) -> Dict[str, Any]:
    place_id = new_id("plc")
    conn.execute(
        "INSERT INTO places (id, merchant_id, name, category, description, lat, lng,"
        " area_label, hidden_gem, tags, photo_url, expires_at, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?)",
        (
            place_id, merchant_id, data["name"], data["category"], data["description"],
            data["lat"], data["lng"], area_label_for(data["lat"], data["lng"]),
            0,  # not a hidden gem until the daily ranking picks it
            json.dumps(list(data.get("tags") or []), ensure_ascii=False),
            _expiry_for(data), now_iso(),
        ),
    )
    return get_place(conn, place_id, viewer_merchant_id=merchant_id)


def _expiry_for(data: Mapping[str, Any]) -> Optional[str]:
    """expires_at of a new place: events get one (duration_days, validated in schemas)."""
    return event_expiry(data["duration_days"]) if data["category"] == "event" else None


# Columns a merchant may PATCH (whitelist keeps the dynamic UPDATE safe). duration_days
# becomes expires_at (the router allows it on events only).
_PATCHABLE = ("name", "category", "description", "lat", "lng", "tags", "expires_at")


def update_place(conn: Connection, place_id: str, updates: Mapping[str, Any]) -> Dict[str, Any]:
    """Apply a partial update; area_label is recomputed when the location moves.

    Returns the owner's view of the place: never locked (the merchant's own place, or the
    adder's own local spot).
    """
    values = {k: v for k, v in updates.items() if k in _PATCHABLE}
    if updates.get("duration_days") is not None:
        values["expires_at"] = event_expiry(updates["duration_days"])
    if "tags" in values:
        values["tags"] = json.dumps(list(values["tags"]), ensure_ascii=False)
    if "lat" in values or "lng" in values:
        current = conn.execute("SELECT lat, lng FROM places WHERE id = ?", (place_id,)).fetchone()
        lat = values.get("lat", current["lat"])
        lng = values.get("lng", current["lng"])
        values["area_label"] = area_label_for(lat, lng)
    update_by_id(conn, "places", place_id, values)
    row = conn.execute(_PLACE_SELECT + " WHERE p.id = ?", (place_id,)).fetchone()
    return place_from_row(row, viewer_merchant_id=row["merchant_id"], unlocked=frozenset([place_id]))


def delete_place(conn: Connection, place_id: str) -> None:
    # Reviews would cascade via the FK too; deleting them explicitly keeps the
    # behaviour obvious and independent of the schema's cascade rules.
    conn.execute("DELETE FROM reviews WHERE place_id = ?", (place_id,))
    conn.execute("DELETE FROM places WHERE id = ?", (place_id,))


# ---- merchants ---------------------------------------------------------------
def get_merchant(conn: Connection, merchant_id: str) -> Optional[Dict[str, Any]]:
    row = conn.execute(_merchant_select() + " WHERE m.id = ?", (now_iso(), merchant_id)).fetchone()
    return merchant_from_row(row) if row else None


def create_merchant_for_user(conn: Connection, user_id: str, data: Mapping[str, Any]) -> Optional[Dict[str, Any]]:
    """Turn a member account into a shop: account_type becomes 'merchant' and its merchants row is
    created. Returns the new Merchant, or None when the account is no longer a member (a second,
    concurrent join: the conditional UPDATE waits for the first and then matches no row). No commit."""
    updated = conn.execute(
        "UPDATE users SET account_type = 'merchant' WHERE id = ? AND account_type = 'member'", (user_id,)
    )
    if updated.rowcount != 1:
        return None
    merchant_id = new_id("m")
    conn.execute(
        "INSERT INTO merchants (id, owner_user_id, name, category, description, lat, lng,"
        " address, area_label, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, '', ?, ?)",
        (
            merchant_id, user_id, data["name"], data["category"], data.get("description") or "",
            data["lat"], data["lng"], area_label_for(data["lat"], data["lng"]), now_iso(),
        ),
    )
    return get_merchant(conn, merchant_id)


def get_merchant_by_owner(conn: Connection, user_id: str) -> Optional[Dict[str, Any]]:
    row = conn.execute(_merchant_select() + " WHERE m.owner_user_id = ?", (now_iso(), user_id)).fetchone()
    return merchant_from_row(row) if row else None


# ---- reviews -----------------------------------------------------------------
_REVIEW_SELECT = (
    "SELECT r.*, " + user_columns("u", "u_")
    + " FROM reviews r JOIN users u ON u.id = r.user_id"
)


def list_reviews(conn: Connection, place_id: str, role: str = "all") -> List[Dict[str, Any]]:
    """Reviews of a place, newest first; role = all | local | traveler."""
    sql, params = _REVIEW_SELECT + " WHERE r.place_id = ?", [place_id]
    if role != "all":
        sql += " AND r.author_role = ?"
        params.append(role)
    sql += " ORDER BY r.created_at DESC, r.seq DESC"
    return [review_from_row(r) for r in conn.execute(sql, params)]


def get_review(conn: Connection, review_id: str) -> Optional[Dict[str, Any]]:
    row = conn.execute(_REVIEW_SELECT + " WHERE r.id = ?", (review_id,)).fetchone()
    return review_from_row(row) if row else None


def get_my_review(conn: Connection, place_id: str, user_id: str) -> Optional[Dict[str, Any]]:
    """This person's review of the place (there is at most one), or None."""
    row = conn.execute(_REVIEW_SELECT + " WHERE r.place_id = ? AND r.user_id = ?", (place_id, user_id)).fetchone()
    return review_from_row(row) if row else None


class DuplicateReview(Exception):
    """The person already reviewed this place; `review_id` is that review."""

    def __init__(self, review_id: str):
        super().__init__(review_id)
        self.review_id = review_id


def review_role(conn: Connection, place_id: str, user: Mapping[str, Any]) -> Optional[str]:
    """The role `user` reviews this place with, or None if the place does not exist
    (or is an event that has ended).

    The role is relative to the PLACE's location, not to where the reviewer stands:
    'local' if the place is within HOME_RADIUS_M of their home or in an area they
    frequent (role_service rules), else 'traveler'; merchants are 'merchant'.
    So a Kyoto local can review Kyoto spots from anywhere, and a Tokyo resident
    reviewing a Kyoto spot from home is a traveler there.
    """
    place = conn.execute(
        "SELECT p.lat, p.lng FROM places p WHERE p.id = ? AND " + LIVE_SQL, (place_id, now_iso())
    ).fetchone()
    if place is None:
        return None
    return role_service.role_for(conn, user, place["lat"], place["lng"])


def create_review(
    conn: Connection,
    place_id: str,
    user: Mapping[str, Any],
    rating: int,
    body: str,
) -> Optional[Dict[str, Any]]:
    """Insert a review, or return None if the place does not exist. author_role is
    snapshotted from review_role() (place-relative). One review per person and place
    (unique index): a second one raises DuplicateReview."""
    author_role = review_role(conn, place_id, user)
    if author_role is None:
        return None
    review_id = new_id("rev")
    inserted = conn.execute(
        "INSERT INTO reviews (id, place_id, user_id, rating, body, author_role, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT (place_id, user_id) DO NOTHING RETURNING id",
        (review_id, place_id, user["id"], rating, body, author_role, now_iso()),
    ).fetchone()
    if inserted is None:
        raise DuplicateReview(get_my_review(conn, place_id, user["id"])["id"])
    return get_review(conn, review_id)


def update_review(conn: Connection, review_id: str, place_id: str, user: Mapping[str, Any],
                  updates: Mapping[str, Any]) -> Optional[Dict[str, Any]]:
    """Change rating / body of the author's own review; None if the place is gone (an
    ended event). author_role is recomputed (the role the author has now, like a new
    review) and edited_at set. An empty update changes nothing."""
    author_role = review_role(conn, place_id, user)
    if author_role is None:
        return None
    values = {k: updates[k] for k in ("rating", "body") if k in updates}
    if values:
        values["author_role"] = author_role
        values["edited_at"] = now_iso()
        update_by_id(conn, "reviews", review_id, values)
    return get_review(conn, review_id)


# ---- local spots ------------------------------------------------------------------
DUPLICATE_RADIUS_M = 50
# The 50 m rule (ARCHITECTURE §1 "Local spots"): a new (or moved) local spot must lie
# this close to where the user is. The web client mirrors it (discover/shared.js).
ADD_SPOT_RADIUS_M = 50


def within_reach(lat: float, lng: float, here_lat: float, here_lng: float) -> bool:
    """Whether a spot at (lat, lng) is within ADD_SPOT_RADIUS_M of the user at (here_lat, here_lng)."""
    return haversine_m(lat, lng, here_lat, here_lng) <= ADD_SPOT_RADIUS_M


def find_duplicate_place(conn: Connection, name: str, lat: float, lng: float) -> Optional[str]:
    """Id of a place with the same name (case-insensitive) within DUPLICATE_RADIUS_M, or None.
    An event that has ended does not count (it is gone from the map)."""
    clause, params = bbox_sql(lat, lng, DUPLICATE_RADIUS_M, "p.lat", "p.lng")
    rows = conn.execute(
        f"SELECT p.id, p.lat, p.lng FROM places p WHERE lower(p.name) = lower(?) AND {clause} AND {LIVE_SQL}",
        [name] + list(params) + [now_iso()],
    )
    for r in rows:
        if haversine_m(lat, lng, r["lat"], r["lng"]) <= DUPLICATE_RADIUS_M:
            return r["id"]
    return None


def create_local_spot(conn: Connection, user: Mapping[str, Any], data: Mapping[str, Any]) -> str:
    """Insert a place added by a member (no merchant, not a hidden gem until the daily ranking
    picks it); returns its id. The caller checks the 50 m rule and adds the first review."""
    place_id = new_id("plc")
    conn.execute(
        "INSERT INTO places (id, merchant_id, added_by_user_id, name, category, description, lat, lng,"
        " area_label, hidden_gem, tags, photo_url, expires_at, created_at)"
        " VALUES (?, NULL, ?, ?, ?, ?, ?, ?, ?, 0, '[]', NULL, ?, ?)",
        (place_id, user["id"], data["name"], data["category"], data.get("description", ""),
         data["lat"], data["lng"], area_label_for(data["lat"], data["lng"]), _expiry_for(data), now_iso()),
    )
    return place_id


def set_photo_url(conn: Connection, place_id: str, url: str) -> None:
    conn.execute("UPDATE places SET photo_url = ? WHERE id = ?", (url, place_id))


def own_spot_ids(conn: Connection, user_id: str) -> FrozenSet[str]:
    """Ids of the local spots this member added: always revealed to them, like a shop's own
    places to the shop, even on a day the ranking makes one a hidden gem."""
    rows = conn.execute("SELECT id FROM places WHERE added_by_user_id = ?", (user_id,))
    return frozenset(r["id"] for r in rows)


def place_source(conn: Connection, place_id: str) -> Optional[Dict[str, Any]]:
    """{"merchant_id", "added_by_user_id", "lat", "lng", "category", "photo_url"} of a place,
    or None if it does not exist."""
    row = conn.execute(
        "SELECT merchant_id, added_by_user_id, lat, lng, category, photo_url FROM places WHERE id = ?", (place_id,)
    ).fetchone()
    return dict(row) if row else None

