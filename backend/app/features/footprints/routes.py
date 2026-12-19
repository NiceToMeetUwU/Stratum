"""Tiny day-route builder for seed data (pure functions, no DB).

A day plan alternates stops and legs:

    [("shimo_st", 10), ("walk", 15, VIA), ("cafe", 60), ...]

- stop = (spot_key, stay_minutes)          -> one 'visit' point at arrival time
- leg  = (label, travel_minutes, via|None) -> 'path' points every ~step_m along
         current stop -> via... -> next stop, spread evenly over travel_minutes
"""
import random
from datetime import date, datetime, timedelta, timezone
from typing import Dict, List, Optional, Sequence, Tuple

from ...core.geo import haversine_m
from ...core.ids import to_iso

LatLng = Tuple[float, float]
Spot = Tuple[str, float, float]  # (place_name, lat, lng)


def densify(poly: Sequence[LatLng], step_m: float) -> List[LatLng]:
    """Polyline with extra vertices so that no gap exceeds ~step_m (endpoints kept)."""
    out = [poly[0]]
    for a, b in zip(poly, poly[1:]):
        n = max(1, int(haversine_m(*a, *b) // step_m))
        out.extend((a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n) for k in range(1, n + 1))
    return out


def day_points(
    day: date,
    start_hhmm: str,
    plan: Sequence[tuple],
    spots: Dict[str, Spot],
    utc_offset_h: int = 9,
    rng: Optional[random.Random] = None,
    step_m: float = 250,
) -> List[Dict]:
    """Expand a day plan into API-style points ({lat,lng,t,kind,place_name}) in time order."""
    rng = rng or random.Random(0)
    tz = timezone(timedelta(hours=utc_offset_h))
    hh, mm = map(int, start_hhmm.split(":"))
    now = datetime(day.year, day.month, day.day, hh, mm, tzinfo=tz)
    points: List[Dict] = []
    stops = [item for item in plan if len(item) == 2]
    stop_index = 0
    for item in plan:
        if len(item) == 2:  # stop
            name, lat, lng = spots[item[0]]
            points.append({"lat": lat, "lng": lng, "t": to_iso(now), "kind": "visit", "place_name": name})
            now += timedelta(minutes=item[1])
            stop_index += 1
            continue
        _, minutes, via = item  # leg: from previous stop to the next one
        here, there = spots[stops[stop_index - 1][0]], spots[stops[stop_index][0]]
        poly = [(here[1], here[2])] + list(via or []) + [(there[1], there[2])]
        inner = densify(poly, step_m)[1:-1]
        for i, (lat, lng) in enumerate(inner, start=1):
            t = now + timedelta(minutes=minutes * i / (len(inner) + 1))
            points.append({
                "lat": round(lat + rng.uniform(-0.00008, 0.00008), 6),
                "lng": round(lng + rng.uniform(-0.00008, 0.00008), 6),
                "t": to_iso(t), "kind": "path", "place_name": None,
            })
        now += timedelta(minutes=minutes)
    return points


def trip_points(days: Sequence[tuple], plans: Dict[str, Sequence[tuple]], spots: Dict[str, Spot],
                rng_seed: int) -> List[Dict]:
    """Points for several days, each (year, month, day, plan_key, start_hhmm), drawn from one
    random.Random(rng_seed) so a seeded trip is the same on every run."""
    rng = random.Random(rng_seed)
    points: List[Dict] = []
    for *ymd, plan_key, start in days:
        points.extend(day_points(date(*ymd), start, plans[plan_key], spots, rng=rng))
    return points
