"""stamps feature: SQL + business logic (no HTTP here; docs/API.md "stamps").

Daily picks (docs/ARCHITECTURE.md §1 "Hidden gems & stamps: daily ranking rule"): once a
day, at 00:00 Japan time (JST, UTC+9), every stamp area's places are ranked
(scoring.pick_stamps) and the picks are stored in daily_picks, with a daily_pick_runs
row for the day. That day's picks are the areas' stamps AND the app's hidden gems:
places.hidden_gem is 1 for exactly them and 0 for every other place. ensure_today()
does it for the current JST day if nobody has yet: the server calls it at start-up,
from a timer at each midnight (daily.py), and before the stamps and discover endpoints
(router.ensure_daily_picks), so a server that slept over midnight is right on its first
request. Inserting the run row first (ON CONFLICT DO NOTHING) makes it safe to call
twice at once: the second caller waits for the first one's commit and then does nothing.

The candidates are the reviewed places in the area: the places whose spot lies inside
the area's circle (_CANDIDATES_SQL with a bbox prefilter, then a haversine check) and
that have at least one review (local or traveler): a gem is earned through reviews.
Except events: they are temporary (expires_at set), so they never become stamps; and
except unverified local spots (ARCHITECTURE §1 "Local spots": added by a member,
merchant_id NULL, and no review by a local yet). That query is the one place to narrow
the rule.

daily_picks is an audit record: it copies each pick's name and category and has no
foreign key to places, so past days stay readable after a place is deleted. A deleted
place simply drops out of stamp_set (the join).

Collections are stored too (stamp_collections, one row per account and place).
Progress counts the collected places that are in the area's stamp set of the day AND were
collected during the place's current stint in the set (stints(): the unbroken run of
ranked days that ends today; a day nobody ranked does not break it). So a collected
place that drops out of the set (new reviews, a better place) stops counting, and its
replacement starts uncollected: a full area can drop to 5 of 6 and needs the new stamp.
A place that comes back later is a new stamp too: its old row (kept) no longer counts,
and collecting it again moves the row's collected_at into the new stint. Uncollected
stamps are never named by this feature: callers only get a count of them.

Collecting a stamp (a hidden gem) also records its permanent unlock (core.unlocks): 150 m
is inside the 500 m reveal radius, so Discover would reveal it on the spot too.

Services never commit: the router wraps every write in `with transaction(conn):`.
"""
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Mapping, Optional

from ...core.db import Connection, placeholders
from ...core.geo import bbox_sql, haversine_m
from ...core.ids import now_iso
from ...core.unlocks import record_unlocks
from . import areas
from .scoring import pick_stamps, score_of

# Every stamp area is in Japan, and Japan has no daylight saving time: a fixed offset is
# exact (and needs no tz database, which Windows lacks without the tzdata package).
JST = timezone(timedelta(hours=9), "JST")


def jst_day(now: datetime) -> str:
    """The date in Japan ('YYYY-MM-DD') at the aware datetime `now`."""
    return now.astimezone(JST).strftime("%Y-%m-%d")


def current_day() -> str:
    """Today's date in Japan: the day whose picks are in use right now."""
    return jst_day(datetime.now(timezone.utc))


def seconds_until_next_day(now: datetime) -> float:
    """Seconds from the aware datetime `now` to the next 00:00 in Japan."""
    local = now.astimezone(JST)
    midnight = (local + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return (midnight - local).total_seconds()


# Stamp candidates with what the score needs (per-role review counts and rating sums).
# Stored reviews are only 'local' or 'traveler' (merchants cannot review), and a place
# needs at least one (HAVING). A local spot counts only once verified: the same rule as
# Discover's `verified` (written out here, features never import each other).
_CANDIDATES_SQL = """
    SELECT p.id, p.name, p.category, p.lat, p.lng,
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
    HAVING COUNT(r.id) > 0
"""

_COLLECTED_SQL = """
    SELECT c.place_id, c.collected_at, p.name, p.category
      FROM stamp_collections c
      JOIN places p ON p.id = c.place_id
     WHERE c.user_id = ?
"""


def candidates(conn: Connection, area: Mapping[str, Any]) -> List[Dict[str, Any]]:
    """Every candidate inside the area's circle (reviewed, no event, no unverified local
    spot), with its review counts and rating sums."""
    in_box, params = bbox_sql(area["lat"], area["lng"], area["radius_m"], "p.lat", "p.lng")
    rows = conn.execute(_CANDIDATES_SQL.format(in_box=in_box), params)
    return [
        dict(r) for r in rows
        if haversine_m(area["lat"], area["lng"], r["lat"], r["lng"]) <= area["radius_m"]
    ]


def compute_picks(conn: Connection, area: Mapping[str, Any]) -> List[Dict[str, Any]]:
    """The area's picks from the current places and reviews (candidate rows, in pick order).
    Only the daily ranking uses this; everything else reads the stored picks (stamp_set)."""
    return pick_stamps(candidates(conn, area))


def store_area_picks(conn: Connection, day: str, area: Mapping[str, Any]) -> List[Dict[str, Any]]:
    """Rank the area now and store the result as its picks of `day` (replacing any). The
    day's run row must exist. Returns the picks. Never commits."""
    picks = compute_picks(conn, area)
    when = now_iso()
    conn.execute("DELETE FROM daily_picks WHERE day = ? AND area_id = ?", (day, area["id"]))
    for rank, place in enumerate(picks, start=1):
        conn.execute(
            "INSERT INTO daily_picks (day, area_id, place_id, place_name, category, rank, score,"
            " local_count, traveler_count, computed_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (day, area["id"], place["id"], place["name"], place["category"], rank, score_of(place),
             place["local_count"], place["traveler_count"], when),
        )
    return picks


def apply_hidden_gems(conn: Connection, day: str) -> None:
    """Make places.hidden_gem 1 for exactly the picks of `day` and 0 for every other place.
    Never commits."""
    picked = "SELECT place_id FROM daily_picks WHERE day = ?"
    conn.execute(f"UPDATE places SET hidden_gem = 0 WHERE hidden_gem <> 0 AND id NOT IN ({picked})", (day,))
    conn.execute(f"UPDATE places SET hidden_gem = 1 WHERE hidden_gem <> 1 AND id IN ({picked})", (day,))


def ensure_today(conn: Connection, now: Optional[datetime] = None) -> bool:
    """Rank the day of `now` (default: now) if nobody has: store every area's picks and make
    them the hidden gems. Returns True when this call did it. Never commits.

    Idempotent and safe to run concurrently: the run row is inserted first, ON CONFLICT DO
    NOTHING, so a second transaction waits for the first one's commit and then skips. A
    database without places (not seeded yet) records no run, so seeding it later still
    gets its picks on the next check.
    """
    day = jst_day(now) if now is not None else current_day()
    if conn.execute("SELECT 1 FROM daily_pick_runs WHERE day = ?", (day,)).fetchone() is not None:
        return False
    if conn.execute("SELECT 1 FROM places LIMIT 1").fetchone() is None:
        return False
    inserted = conn.execute(
        "INSERT INTO daily_pick_runs (day, computed_at) VALUES (?, ?) ON CONFLICT (day) DO NOTHING RETURNING day",
        (day, now_iso()),
    ).fetchone()
    if inserted is None:
        return False
    for area in areas.STAMP_AREAS:
        store_area_picks(conn, day, area)
    apply_hidden_gems(conn, day)
    return True


_STAMP_SET_SQL = """
    SELECT p.id, p.name, p.category, p.lat, p.lng, p.hidden_gem
      FROM daily_picks d
      JOIN places p ON p.id = d.place_id
     WHERE d.day = ? AND d.area_id = ?
     ORDER BY d.rank
"""


def stamp_set(conn: Connection, area: Mapping[str, Any], day: Optional[str] = None) -> List[Dict[str, Any]]:
    """The area's stamps of `day` (default: today in Japan), in pick order, from the stored
    picks. Never send these to a client."""
    return [dict(r) for r in conn.execute(_STAMP_SET_SQL, (day or current_day(), area["id"]))]


# The first day of each place's current stint: its picks from the last ranked day on which
# it was not picked (or from the beginning) up to `day`. Days compare as 'YYYY-MM-DD' text.
_STINT_SQL = """
    SELECT d.place_id, MIN(d.day) AS since
      FROM daily_picks d
     WHERE d.day <= ? AND d.place_id IN ({ids})
       AND d.day > COALESCE((
             SELECT MAX(r.day) FROM daily_pick_runs r
              WHERE r.day <= ?
                AND NOT EXISTS (SELECT 1 FROM daily_picks x WHERE x.day = r.day AND x.place_id = d.place_id)
           ), '')
     GROUP BY d.place_id
"""


def day_start_utc(day: str) -> str:
    """00:00 Japan time of `day` ('YYYY-MM-DD') as a UTC timestamp in the stored format."""
    start = datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=JST).astimezone(timezone.utc)
    return start.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def stints(conn: Connection, place_ids: Iterable[str], day: Optional[str] = None) -> Dict[str, str]:
    """{place_id: when its current stint began (UTC timestamp)} for the places picked on `day`
    (default: today in Japan). A collection counts only if it is not older than this."""
    ids = list(place_ids)
    if not ids:
        return {}
    day = day or current_day()
    rows = conn.execute(_STINT_SQL.format(ids=placeholders(len(ids))), [day, *ids, day])
    return {r["place_id"]: day_start_utc(r["since"]) for r in rows}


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


def _counts(stamp: Mapping[str, Any], collected: Mapping[str, Mapping[str, Any]],
            since: Mapping[str, str]) -> bool:
    """Whether this account's collection of `stamp` counts: made during its current stint."""
    row = collected.get(stamp["id"])
    return row is not None and row["collected_at"] >= since.get(stamp["id"], "")


def _progress(area: Mapping[str, Any], stamps: List[Mapping[str, Any]],
              collected: Mapping[str, Mapping[str, Any]], since: Mapping[str, str]) -> Dict[str, Any]:
    """API StampArea: the area, how many stamps it has, and the collected ones (oldest first).
    A collection from an earlier stint of the place does not count (stints())."""
    mine = sorted((dict(collected[s["id"]]) for s in stamps if _counts(s, collected, since)),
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
    day = current_day()
    sets = [(area, stamp_set(conn, area, day)) for area in areas.STAMP_AREAS]
    since = stints(conn, [s["id"] for _, stamps in sets for s in stamps], day)
    return [_progress(area, stamps, collected, since) for area, stamps in sets]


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
    since = stints(conn, [s["id"] for s in stamps])
    for stamp in in_range:
        # New, or collected in an earlier stint of the place: (re)collect it now.
        inserted = conn.execute(
            "INSERT INTO stamp_collections (user_id, place_id, area_id, collected_at) VALUES (?, ?, ?, ?)"
            " ON CONFLICT (user_id, place_id) DO UPDATE"
            " SET collected_at = EXCLUDED.collected_at, area_id = EXCLUDED.area_id"
            " WHERE stamp_collections.collected_at < ? RETURNING place_id",
            (user_id, stamp["id"], area["id"], when, since.get(stamp["id"], "")),
        ).fetchone()
        if inserted is not None:
            new_ids.append(stamp["id"])
    gems = [s["id"] for s in in_range if s["hidden_gem"] and s["id"] in new_ids]
    if gems:
        record_unlocks(conn, "place", user_id, gems)
    collected = _collected(conn, user_id, [s["id"] for s in stamps])
    return {
        "collected": [collected[place_id] for place_id in new_ids],
        "area": _progress(area, stamps, collected, since),
    }
