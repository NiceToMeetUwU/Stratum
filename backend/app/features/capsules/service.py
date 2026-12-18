"""capsules feature: unlock rules, visibility, SQL.

Unlock rule (docs/API.md): on site, i.e. distance <= unlock_radius_m OR inside the
capsule's approximate circle, AND (open_at is null or now >= open_at). Once a capsule
has been shown unlocked to an account it stays open for that account from anywhere
(capsule_unlocks, the author included); the router records new unlocks.
Visibility: your own capsules, friends' 'friends' / 'public' capsules, and anyone's
'public' capsule. Strangers' public capsules are only *listed* on request
(include_public) and within STRANGER_CAPSULE_RADIUS_M; a known id opens anywhere.
Unlock on site (ARCHITECTURE §1): someone else's capsule only shows an approximate
circle until the viewer is on site or has opened it before (see `visible_spot`).
Photos (photos.py): `has_photo` is always shown; the photo itself (a signed
Storage link in `photo_url`) only while unlocked, like the body.
Writes never commit: the router wraps them in `with transaction(conn):`.
"""
import logging
from datetime import datetime, timezone
from typing import AbstractSet, Any, Dict, FrozenSet, Iterable, List, Mapping, Optional, Tuple

from ...core.access import friend_ids_sql
from ...core.db import Connection
from ...core.areas import area_label_for
from ...core import storage
from ...core.config import (
    APPROX_RADIUS_M, CAPSULE_PHOTO_BUCKET, PHOTO_URL_TTL_S,
    STRANGER_CAPSULE_RADIUS_M, location_secret,
)
from ...core.geo import approximate_point, bbox_sql, haversine_m
from ...core.ids import new_id, now_iso, parse_iso
from ...core.schemas import user_columns, user_public
from .schemas import ALLOWED_EMOJI

log = logging.getLogger("stratum.capsules")

_FRIEND_IDS = friend_ids_sql(":viewer")
_SELECT_CAPSULE = (
    "SELECT c.*, " + user_columns("u", "u_") + ","
    " CASE WHEN c.user_id = :viewer THEN 'mine'"
    " WHEN c.user_id IN " + _FRIEND_IDS + " THEN 'friend' ELSE 'stranger' END AS relation"
    " FROM capsules c JOIN users u ON u.id = c.user_id"
)
# Rows the viewer may open: own, a friend's non-private capsule, or anyone's public one.
_VISIBLE_WHERE = (
    " WHERE (c.user_id = :viewer OR c.visibility = 'public'"
    " OR (c.visibility = 'friends' AND c.user_id IN " + _FRIEND_IDS + "))"
)
# Rows listed by default: own + friends' non-private capsules (no strangers).
_LISTED_WHERE = (
    " WHERE (c.user_id = :viewer OR (c.visibility IN ('friends', 'public')"
    " AND c.user_id IN " + _FRIEND_IDS + "))"
)


def utcnow() -> datetime:
    """Current UTC time. Tests monkeypatch this to time-travel."""
    return datetime.now(timezone.utc)


# ---- pure rule ---------------------------------------------------------------
def approx_centre(capsule: Mapping[str, Any]) -> Tuple[float, float]:
    """Centre of the approximate circle a far-away capsule is shown with (stable per id)."""
    return approximate_point(capsule["id"], capsule["lat"], capsule["lng"],
                             APPROX_RADIUS_M, location_secret())


def is_on_site(capsule: Mapping[str, Any], lat: float, lng: float, distance: Optional[float] = None) -> bool:
    """Within unlock_radius_m of the real spot, or inside the approximate circle.

    The circle counts so that walking into the big circle shown on the map opens the
    capsule right away, instead of revealing a second, smaller circle to look for.
    The circle is public already, so this leaks nothing.
    """
    if distance is None:
        distance = haversine_m(lat, lng, capsule["lat"], capsule["lng"])
    if distance <= capsule["unlock_radius_m"]:
        return True
    a_lat, a_lng = approx_centre(capsule)
    return haversine_m(lat, lng, a_lat, a_lng) <= APPROX_RADIUS_M


def evaluate_lock(
    capsule: Mapping[str, Any], lat: float, lng: float, now: datetime,
    unlocked: AbstractSet[str] = frozenset(),
) -> Dict[str, Any]:
    """Lock state of `capsule` (needs id, lat, lng, unlock_radius_m, open_at) for a viewer at (lat, lng).

    Returns {"distance_m": int, "is_unlocked": bool, "lock_reason": None|"too_far"|"not_yet"}.
    Capsules in `unlocked` (the viewer's capsule_unlocks) are open anywhere. Otherwise
    the viewer must be on site (is_on_site) and past open_at; when both fail,
    "too_far" wins (you have to get there first).
    """
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    distance = haversine_m(lat, lng, capsule["lat"], capsule["lng"])
    open_at = parse_iso(capsule["open_at"])
    if capsule["id"] in unlocked:
        reason = None
    elif not is_on_site(capsule, lat, lng, distance):
        reason = "too_far"
    elif open_at is not None and now < open_at:
        reason = "not_yet"
    else:
        reason = None
    return {"distance_m": round(distance), "is_unlocked": reason is None, "lock_reason": reason}


def visible_spot(
    capsule: Mapping[str, Any], viewer_id: str, lat: float, lng: float,
    unlocked: AbstractSet[str] = frozenset(),
) -> Dict[str, Any]:
    """Where the viewer at (lat, lng) may see `capsule` (needs id, user_id, lat, lng, unlock_radius_m).

    Returns {"lat", "lng", "approx_radius_m", "distance_m"}. Someone else's capsule
    keeps its approximate circle (centre stable per id, keyed by the server secret;
    approx_radius_m = APPROX_RADIUS_M; distance to that centre) until the viewer is on
    site (is_on_site: inside that circle or within unlock_radius_m) or has opened it
    before. So the map shows one circle, and walking into it opens the capsule.
    Otherwise the exact spot, approx_radius_m = None and distance_m = None (the
    caller uses the lock distance).
    """
    if capsule["user_id"] == viewer_id or capsule["id"] in unlocked or is_on_site(capsule, lat, lng):
        return {"lat": capsule["lat"], "lng": capsule["lng"], "approx_radius_m": None, "distance_m": None}
    a_lat, a_lng = approx_centre(capsule)
    return {
        "lat": a_lat,
        "lng": a_lng,
        "approx_radius_m": APPROX_RADIUS_M,
        "distance_m": round(haversine_m(lat, lng, a_lat, a_lng)),
    }


# ---- permanent unlocks ---------------------------------------------------------
def unlocked_capsule_ids(conn: Connection, user_id: str) -> FrozenSet[str]:
    """Capsules this account has opened on site before (permanent unlocks)."""
    rows = conn.execute("SELECT capsule_id FROM capsule_unlocks WHERE user_id = ?", (user_id,))
    return frozenset(r["capsule_id"] for r in rows)


def newly_unlocked(capsules: Iterable[Mapping[str, Any]], unlocked: AbstractSet[str]) -> List[str]:
    """Ids of API capsules shown unlocked now that are not remembered yet."""
    return [c["id"] for c in capsules if c["is_unlocked"] and c["id"] not in unlocked]


def record_unlocks(conn: Connection, user_id: str, capsule_ids: Iterable[str]) -> None:
    """Remember that this account opened these capsules (idempotent; caller commits)."""
    when = now_iso()
    conn.executemany(
        "INSERT INTO capsule_unlocks (user_id, capsule_id, unlocked_at) VALUES (?, ?, ?)"
        " ON CONFLICT (user_id, capsule_id) DO NOTHING",
        [(user_id, cid, when) for cid in capsule_ids],
    )


# ---- reads -------------------------------------------------------------------
def get_visible_capsule(conn: Connection, viewer_id: str, capsule_id: str) -> Optional[Dict[str, Any]]:
    row = conn.execute(
        _SELECT_CAPSULE + _VISIBLE_WHERE + " AND c.id = :id",
        {"viewer": viewer_id, "id": capsule_id},
    ).fetchone()
    return dict(row) if row else None


def list_visible_capsules(conn: Connection, viewer_id: str) -> List[Dict[str, Any]]:
    """Own capsules + friends' 'friends' / 'public' capsules (no strangers)."""
    rows = conn.execute(_SELECT_CAPSULE + _LISTED_WHERE, {"viewer": viewer_id})
    return [dict(r) for r in rows]


def list_stranger_public_capsules(
    conn: Connection, viewer_id: str, lat: float, lng: float,
    radius_m: float = STRANGER_CAPSULE_RADIUS_M,
) -> List[Dict[str, Any]]:
    """Strangers' 'public' capsules that can be within radius_m of (lat, lng).

    Candidates only: the radius applies to the distance the viewer is shown, which for a
    hidden spot is the distance to its approximate centre, never to the real spot
    (ARCHITECTURE §1). So the box is widened by APPROX_RADIUS_M (the centre is less than
    that from the spot) and summaries_for() makes the cut.
    """
    box_sql, box_params = bbox_sql(lat, lng, radius_m + APPROX_RADIUS_M, "c.lat", "c.lng")
    rows = conn.execute(
        "SELECT c.*, " + user_columns("u", "u_") + ", 'stranger' AS relation"
        " FROM capsules c JOIN users u ON u.id = c.user_id"
        " WHERE c.visibility = 'public' AND c.user_id != ?"
        " AND c.user_id NOT IN " + friend_ids_sql("?") +
        " AND " + box_sql,
        [viewer_id, viewer_id] + box_params,
    )
    return [dict(r) for r in rows]


def _placeholders(ids: List[str]) -> str:
    return ",".join("?" for _ in ids)


def comment_counts(conn: Connection, ids: List[str]) -> Dict[str, int]:
    if not ids:
        return {}
    rows = conn.execute(
        "SELECT capsule_id, COUNT(*) AS n FROM capsule_comments"
        f" WHERE capsule_id IN ({_placeholders(ids)}) GROUP BY capsule_id",
        ids,
    )
    return {r["capsule_id"]: r["n"] for r in rows}


def reaction_counts(conn: Connection, ids: List[str]) -> Dict[str, Dict[str, int]]:
    """{capsule_id: {emoji: count}}, emoji keys in ALLOWED_EMOJI order, zeros omitted."""
    if not ids:
        return {}
    raw: Dict[str, Dict[str, int]] = {}
    rows = conn.execute(
        "SELECT capsule_id, emoji, COUNT(*) AS n FROM capsule_reactions"
        f" WHERE capsule_id IN ({_placeholders(ids)}) GROUP BY capsule_id, emoji",
        ids,
    )
    for r in rows:
        raw.setdefault(r["capsule_id"], {})[r["emoji"]] = r["n"]
    return {cid: _ordered_counts(counts) for cid, counts in raw.items()}


def _ordered_counts(counts: Mapping[str, int]) -> Dict[str, int]:
    return {e: counts[e] for e in ALLOWED_EMOJI if counts.get(e)}


def my_reactions(conn: Connection, capsule_id: str, user_id: str) -> List[str]:
    mine = {r["emoji"] for r in conn.execute(
        "SELECT emoji FROM capsule_reactions WHERE capsule_id = ? AND user_id = ?",
        (capsule_id, user_id),
    )}
    return [e for e in ALLOWED_EMOJI if e in mine]


def list_comments(conn: Connection, capsule_id: str) -> List[Dict[str, Any]]:
    """Comments old -> new."""
    rows = conn.execute(
        "SELECT cm.id, cm.body, cm.created_at, " + user_columns("u", "u_") +
        " FROM capsule_comments cm JOIN users u ON u.id = cm.user_id"
        " WHERE cm.capsule_id = ? ORDER BY cm.created_at, cm.seq",
        (capsule_id,),
    )
    return [_comment_dict(r) for r in rows]


def _comment_dict(row: Mapping[str, Any]) -> Dict[str, Any]:
    return {
        "id": row["id"],
        "user": user_public(row, prefix="u_"),
        "body": row["body"],
        "created_at": row["created_at"],
    }


# ---- API objects -------------------------------------------------------------
def build_summary(
    row: Mapping[str, Any], viewer_id: str, lock: Mapping[str, Any], spot: Mapping[str, Any],
    n_comments: int, reactions: Mapping[str, int],
) -> Dict[str, Any]:
    """CapsuleSummary dict. `body` is hidden (null) unless unlocked.

    `spot` comes from visible_spot(): position and distance shown to the viewer
    (approximate while the real spot is still hidden); `lock` uses the real spot.
    """
    distance = spot["distance_m"] if spot["approx_radius_m"] is not None else lock["distance_m"]
    return {
        "id": row["id"],
        "user": user_public(row, prefix="u_"),
        "title": row["title"],
        "place_label": row["place_label"],
        "lat": spot["lat"],
        "lng": spot["lng"],
        "unlock_radius_m": int(round(row["unlock_radius_m"])),
        "visibility": row["visibility"],
        "approx_radius_m": spot["approx_radius_m"],
        "open_at": row["open_at"],
        "created_at": row["created_at"],
        "distance_m": distance,
        "is_unlocked": lock["is_unlocked"],
        "lock_reason": lock["lock_reason"],
        "is_mine": row["user_id"] == viewer_id,
        "relation": row["relation"],
        "comment_count": n_comments,
        "reaction_counts": dict(reactions),
        "body": row["body"] if lock["is_unlocked"] else None,
        "has_photo": bool(row.get("photo_path")),
    }


def summaries_for(
    conn: Connection, viewer_id: str, lat: float, lng: float, now: datetime,
    include_public: bool = False, unlocked: AbstractSet[str] = frozenset(),
) -> List[Dict[str, Any]]:
    """Capsules listed for the viewer, nearest first by the distance shown, so neither
    the order nor the radius reveals how far a hidden (approximate) spot really is.
    include_public adds strangers' public capsules shown within STRANGER_CAPSULE_RADIUS_M."""
    rows = list_visible_capsules(conn, viewer_id)
    strangers = list_stranger_public_capsules(conn, viewer_id, lat, lng) if include_public else []
    stranger_ids = {r["id"] for r in strangers}
    rows += strangers
    ids = [r["id"] for r in rows]
    n_comments = comment_counts(conn, ids)
    reactions = reaction_counts(conn, ids)
    out = [
        build_summary(r, viewer_id,
                      evaluate_lock(r, lat, lng, now, unlocked),
                      visible_spot(r, viewer_id, lat, lng, unlocked),
                      n_comments.get(r["id"], 0), reactions.get(r["id"], {}))
        for r in rows
    ]
    out = [c for c in out if c["id"] not in stranger_ids or c["distance_m"] <= STRANGER_CAPSULE_RADIUS_M]
    out.sort(key=lambda c: (c["distance_m"], c["created_at"]))
    return out


def detail_for(
    conn: Connection, row: Mapping[str, Any], viewer_id: str,
    lat: float, lng: float, now: datetime, unlocked: AbstractSet[str] = frozenset(),
) -> Dict[str, Any]:
    """CapsuleDetail dict; comments are [] while locked."""
    lock = evaluate_lock(row, lat, lng, now, unlocked)
    cid = row["id"]
    data = build_summary(
        row, viewer_id, lock, visible_spot(row, viewer_id, lat, lng, unlocked),
        comment_counts(conn, [cid]).get(cid, 0),
        reaction_counts(conn, [cid]).get(cid, {}),
    )
    data["comments"] = list_comments(conn, cid) if lock["is_unlocked"] else []
    data["my_reactions"] = my_reactions(conn, cid, viewer_id)
    data["photo_url"] = photo_url(row) if lock["is_unlocked"] else None
    return data


def photo_url(row: Mapping[str, Any]) -> Optional[str]:
    """Signed link to the capsule's photo, or None (no photo, or Storage unavailable:
    the capsule still opens, just without its picture)."""
    path = row.get("photo_path")
    if not path:
        return None
    try:
        return storage.signed_url(CAPSULE_PHOTO_BUCKET, path, PHOTO_URL_TTL_S)
    except storage.StorageError as exc:
        log.warning("Could not sign the photo of capsule %s: %s", row["id"], exc)
        return None


# ---- writes ------------------------------------------------------------------
def create_capsule(conn: Connection, user_id: str, data: Mapping[str, Any]) -> str:
    """Insert a capsule; place_label defaults to the area label. Returns the new id."""
    capsule_id = new_id("cap")
    place_label = data.get("place_label") or area_label_for(data["lat"], data["lng"])
    conn.execute(
        "INSERT INTO capsules (id, user_id, title, body, lat, lng, place_label,"
        " unlock_radius_m, visibility, open_at, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (capsule_id, user_id, data["title"], data["body"], data["lat"], data["lng"],
         place_label, data["unlock_radius_m"], data["visibility"], data.get("open_at"), now_iso()),
    )
    return capsule_id


def set_photo_path(conn: Connection, capsule_id: str, path: str) -> None:
    conn.execute("UPDATE capsules SET photo_path = ? WHERE id = ?", (path, capsule_id))


def delete_capsule(conn: Connection, capsule_id: str) -> None:
    """Delete a capsule; comments and reactions cascade."""
    conn.execute("DELETE FROM capsules WHERE id = ?", (capsule_id,))


def add_comment(conn: Connection, capsule_id: str, user: Mapping[str, Any], body: str) -> Dict[str, Any]:
    comment = {"id": new_id("cmt"), "body": body, "created_at": now_iso()}
    conn.execute(
        "INSERT INTO capsule_comments (id, capsule_id, user_id, body, created_at) VALUES (?, ?, ?, ?, ?)",
        (comment["id"], capsule_id, user["id"], body, comment["created_at"]),
    )
    comment["user"] = user_public(user)
    return {k: comment[k] for k in ("id", "user", "body", "created_at")}


def toggle_reaction(conn: Connection, capsule_id: str, user_id: str, emoji: str) -> bool:
    """Add the reaction if absent, remove it if present. Returns True if it is now on."""
    cur = conn.execute(
        "DELETE FROM capsule_reactions WHERE capsule_id = ? AND user_id = ? AND emoji = ?",
        (capsule_id, user_id, emoji),
    )
    if cur.rowcount:
        return False
    conn.execute(  # a concurrent toggle may have added it meanwhile: then it simply stays on
        "INSERT INTO capsule_reactions (capsule_id, user_id, emoji, created_at) VALUES (?, ?, ?, ?)"
        " ON CONFLICT (capsule_id, user_id, emoji) DO NOTHING",
        (capsule_id, user_id, emoji, now_iso()),
    )
    return True


def reaction_state(conn: Connection, capsule_id: str, user_id: str) -> Dict[str, Any]:
    """ReactionsOut dict: counts for the capsule + the viewer's own reactions."""
    return {
        "reaction_counts": reaction_counts(conn, [capsule_id]).get(capsule_id, {}),
        "my_reactions": my_reactions(conn, capsule_id, user_id),
    }


# ---- seed helper ---------------------------------------------------------------
def insert_rows(conn: Connection, table: str, columns: Iterable[str], rows: Iterable[tuple]) -> None:
    """Bulk insert used by seed.py (table/columns are trusted constants)."""
    cols = list(columns)
    conn.executemany(
        f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})",
        list(rows),
    )
