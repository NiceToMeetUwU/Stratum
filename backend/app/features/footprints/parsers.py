"""Location-history parsers (pure functions, no DB) — docs/API.md "Supported import formats".

    detect_format(data) -> 'google_semantic' | 'google_records' | 'google_device' | 'google_ios' | 'gpx'
    parse(data, date_from=None, date_to=None)
                        -> {"format": str, "points": [Point], "stats": {...}}
    from_points(points, fmt) -> the same, for points a client already picked
                        (POST /footprints/import "points" mode)

`data` is what the client sent: parsed JSON (dict / list) or a string
(GPX XML, or JSON text). Every Point is
    {"lat": float, "lng": float, "t": "2023-11-19T05:25:00.000Z",
     "kind": "visit" | "path", "place_name": str | None}
sorted by time. Unusable entries (missing / invalid coordinates or time) are
skipped and counted in stats["skipped"]. Unknown formats raise ValueError with
a user-facing English message (the router returns it as the 400 "detail").

Place-local time: dates derived from points use the same approximation as the
rest of the app, UTC + round(lng / 15) h (see utc_offset_hours / local_date).
"""
import json
import math
import re
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from ...core.geo import haversine_m
from ...core.ids import to_iso

FORMATS = ("google_semantic", "google_records", "google_device", "google_ios", "gpx")
MAX_POINTS = 200_000  # hard cap per import (router answers 400 above this)

UNKNOWN_FORMAT_MSG = (
    "Unrecognized file format. Please upload a Google Maps Timeline export as JSON"
    " (Timeline.json from your phone, Records.json from Takeout, or a monthly"
    " Semantic Location History file), or a GPX file."
)
NO_POINTS_MSG = ("The file has no usable location records (it may be empty, or every"
                 " entry is missing coordinates or a time).")
NO_POINTS_IN_RANGE_MSG = ("There are no usable location records in the selected date range."
                          " Please adjust the start or end date.")
TOO_MANY_MSG = (
    "The file is too large: at most {max:,} points can be imported (this file has {n:,})."
    " Choose a date range to import a single trip, or export a shorter time span."
)
DTD_MSG = "GPX files must not contain DOCTYPE or ENTITY declarations."
BAD_GPX_MSG = "The GPX file is malformed and could not be read ({error})."

# Android / iOS exports have no place names, only a semantic type.
_SEMANTIC_TYPE_NAMES = {
    "HOME": "Home", "INFERRED_HOME": "Home", "TYPE_HOME": "Home",
    "WORK": "Work", "INFERRED_WORK": "Work", "TYPE_WORK": "Work",
}

Point = Dict[str, Any]


# ---- low-level value parsing -------------------------------------------------
_E7_WRAP = 2 ** 32  # old Takeout bug: large E7 values must wrap to negative


def _e7(value: Any) -> Optional[float]:
    """latitudeE7 / longitudeE7 (int, float or numeric string) -> degrees."""
    try:
        n = int(float(value))
    except (TypeError, ValueError, OverflowError):  # also inf / 1e400 (json.loads accepts them)
        return None
    if n > 1_800_000_000:
        n -= _E7_WRAP
    return n / 1e7


_NUM = r"[-+]?\d+(?:\.\d+)?"
_PAIR_RE = re.compile(r"(" + _NUM + r")\s*°?\s*[,;\s]\s*(" + _NUM + r")\s*°?")


def _latlng_str(value: Any) -> Optional[Tuple[float, float]]:
    """'35.0116°, 135.7681°' / 'geo:35.0,135.7' / '35.0,135.7' -> (lat, lng)."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if text.lower().startswith("geo:"):
        text = text[4:].split(";")[0]  # geo URI may carry ';u=10'
    m = _PAIR_RE.search(text)
    return (float(m.group(1)), float(m.group(2))) if m else None


def _valid(lat: Optional[float], lng: Optional[float]) -> bool:
    if lat is None or lng is None:
        return False
    if not (math.isfinite(lat) and math.isfinite(lng)):
        return False
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        return False
    return not (lat == 0 and lng == 0)  # (0, 0) = "no fix" in practice


_ISO_RE = re.compile(
    r"^\s*(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2})(?:[.,](\d+))?)?)?"
    r"\s*(Z|z|[+-]\d{2}(?::?\d{2})?)?\s*$"
)


def parse_time(value: Any) -> Optional[datetime]:
    """ISO8601 (any offset / fraction length, naive = UTC) or epoch ms/s -> aware UTC."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)) or (isinstance(value, str) and re.fullmatch(r"\s*\d{9,14}\s*", value)):
        try:
            n = float(value)
        except ValueError:
            return None
        seconds = n / 1000 if n > 1e11 else n  # timestampMs vs epoch seconds
        try:
            return datetime.fromtimestamp(seconds, tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    if not isinstance(value, str):
        return None
    m = _ISO_RE.match(value)
    if not m:
        return None
    y, mo, d, hh, mm, ss, frac, tz = m.groups()
    micro = int((frac or "0")[:6].ljust(6, "0"))
    try:
        dt = datetime(int(y), int(mo), int(d), int(hh or 0), int(mm or 0), int(ss or 0), micro)
        if tz and tz not in ("Z", "z"):
            sign = 1 if tz[0] == "+" else -1
            digits = tz[1:].replace(":", "")
            offset = timedelta(hours=int(digits[:2]), minutes=int(digits[2:4] or 0))
            dt = dt - sign * offset  # may leave year 1..9999 -> OverflowError
    except (ValueError, OverflowError):
        return None
    return dt.replace(tzinfo=timezone.utc)


def _first(d: Any, *keys: str) -> Any:
    """First non-None value among keys of dict d (None if d is not a dict)."""
    if not isinstance(d, dict):
        return None
    for k in keys:
        if d.get(k) is not None:
            return d[k]
    return None


def _clean_name(value: Any) -> Optional[str]:
    if not isinstance(value, str):
        return None
    text = " ".join(value.split())
    return text[:200] or None


class _Collector:
    """Accumulates points + skipped count while a format walker runs."""

    def __init__(self) -> None:
        self.points: List[Tuple[datetime, Point]] = []
        self.skipped = 0

    def add(self, lat: Optional[float], lng: Optional[float], when: Optional[datetime],
            kind: str, place_name: Optional[str] = None) -> bool:
        if when is None or not _valid(lat, lng):
            self.skipped += 1
            return False
        self.points.append((when, {
            "lat": round(lat, 6), "lng": round(lng, 6), "t": to_iso(when),
            "kind": kind, "place_name": _clean_name(place_name) if kind == "visit" else None,
        }))
        return True


def _interpolate_times(coords: List[Tuple[float, float]], start: datetime, end: datetime) -> List[datetime]:
    """Spread start..end over a polyline proportionally to distance travelled."""
    if len(coords) == 1:
        return [start]
    legs = [haversine_m(*coords[i - 1], *coords[i]) for i in range(1, len(coords))]
    total = sum(legs)
    span = end - start
    times, walked = [start], 0.0
    for i, leg in enumerate(legs, start=1):
        walked += leg
        frac = walked / total if total > 0 else i / len(legs)
        times.append(start + span * frac)
    return times


# ---- format 1: google_semantic (Takeout "Semantic Location History") ---------
def _semantic_duration(obj: Dict) -> Tuple[Optional[datetime], Optional[datetime]]:
    dur = obj.get("duration") or {}
    start = parse_time(_first(dur, "startTimestamp", "startTimestampMs"))
    end = parse_time(_first(dur, "endTimestamp", "endTimestampMs"))
    return start, end or start


def _semantic_visit(visit: Dict, out: _Collector) -> None:
    loc = visit.get("location") or {}
    lat = _e7(loc.get("latitudeE7"))
    lng = _e7(loc.get("longitudeE7"))
    if lat is None or lng is None:  # some visits only carry the cluster center
        lat, lng = _e7(visit.get("centerLatE7")), _e7(visit.get("centerLngE7"))
    start, _ = _semantic_duration(visit)
    out.add(lat, lng, start, "visit", _first(loc, "name", "address"))


def _e7_pair(d: Any) -> Tuple[Optional[float], Optional[float]]:
    """(lat, lng) from {latE7,lngE7} or {latitudeE7,longitudeE7}."""
    if not isinstance(d, dict):
        return None, None
    return _e7(_first(d, "latE7", "latitudeE7")), _e7(_first(d, "lngE7", "longitudeE7"))


def _waypoints_with_times(seg: Dict, start: datetime, end: datetime, out: _Collector) -> List[Tuple]:
    """Road-snapped waypoints carry no time: spread start..end along the polyline."""
    coords = []
    for w in (seg.get("waypointPath") or {}).get("waypoints") or []:
        lat, lng = _e7_pair(w)
        if _valid(lat, lng):
            coords.append((lat, lng))
        else:
            out.skipped += 1
    if not coords:
        return []
    first, last = _e7_pair(seg.get("startLocation")), _e7_pair(seg.get("endLocation"))
    has_first = _valid(*first)
    poly = ([first] if has_first else []) + coords + ([last] if _valid(*last) else [])
    times = _interpolate_times(poly, start, end)
    inner = times[1:] if has_first else times
    return [(lat, lng, when) for (lat, lng), when in zip(coords, inner)]


def _semantic_activity(seg: Dict, out: _Collector) -> None:
    start, end = _semantic_duration(seg)
    if start is None:
        out.skipped += 1
        return
    raw = (seg.get("simplifiedRawPath") or {}).get("points") or []
    timed = [p for p in raw if isinstance(p, dict) and _first(p, "timestamp", "timestampMs") is not None]

    out.add(*_e7_pair(seg.get("startLocation")), start, "path")
    if timed:  # raw GPS samples carry their own timestamps: prefer them
        for p in timed:
            out.add(*_e7_pair(p), parse_time(_first(p, "timestamp", "timestampMs")), "path")
    else:
        for lat, lng, when in _waypoints_with_times(seg, start, end, out):
            out.add(lat, lng, when, "path")
    out.add(*_e7_pair(seg.get("endLocation")), end, "path")


def _parse_semantic(data: Dict, out: _Collector) -> None:
    for obj in data.get("timelineObjects") or []:
        if not isinstance(obj, dict):
            out.skipped += 1
        elif isinstance(obj.get("placeVisit"), dict):
            _semantic_visit(obj["placeVisit"], out)
        elif isinstance(obj.get("activitySegment"), dict):
            _semantic_activity(obj["activitySegment"], out)
        else:
            out.skipped += 1


# ---- format 2: google_records (Takeout Records.json) -------------------------
def _parse_records(data: Any, out: _Collector) -> None:
    items = data.get("locations") if isinstance(data, dict) else data
    for loc in items or []:
        if not isinstance(loc, dict):
            out.skipped += 1
            continue
        when = parse_time(_first(loc, "timestamp", "timestampMs"))
        out.add(_e7(loc.get("latitudeE7")), _e7(loc.get("longitudeE7")), when, "path")


# ---- format 3: google_device (Android on-device Timeline.json) ---------------
def _device_latlng(value: Any) -> Tuple[Optional[float], Optional[float]]:
    if isinstance(value, dict):
        value = _first(value, "latLng", "LatLng", "point")
    pair = _latlng_str(value)
    return pair if pair else (None, None)


def _visit_name(top: Dict) -> Optional[str]:
    return _first(top, "name") or _SEMANTIC_TYPE_NAMES.get(str(top.get("semanticType", "")).upper())


def _add_visit_and_activity(entry: Dict, start: Optional[datetime], end: Optional[datetime],
                            out: _Collector) -> bool:
    """Shared by the Android and iOS formats. Returns True if the entry had either part."""
    handled = False
    if isinstance(entry.get("visit"), dict):
        top = entry["visit"].get("topCandidate") or {}
        out.add(*_device_latlng(top.get("placeLocation")), start, "visit", _visit_name(top))
        handled = True
    if isinstance(entry.get("activity"), dict):
        act = entry["activity"]
        out.add(*_device_latlng(act.get("start")), start, "path")
        out.add(*_device_latlng(act.get("end")), end, "path")
        handled = True
    return handled


def _parse_device_segment(seg: Dict, out: _Collector) -> None:
    """One semantic segment. A segment may carry an activity summary AND its
    timelinePath: both are used (duplicates are removed in parse())."""
    start = parse_time(seg.get("startTime"))
    end = parse_time(seg.get("endTime")) or start
    handled = _add_visit_and_activity(seg, start, end, out)
    if isinstance(seg.get("timelinePath"), list):
        handled = True
        for p in seg["timelinePath"]:
            out.add(*_device_latlng(p.get("point") if isinstance(p, dict) else None),
                    parse_time(_first(p, "time")), "path")
    if not handled and "timelineMemory" not in seg:
        out.skipped += 1


def _parse_device(data: Dict, out: _Collector) -> None:
    for seg in data.get("semanticSegments") or []:
        if isinstance(seg, dict):
            _parse_device_segment(seg, out)
        else:
            out.skipped += 1
    for sig in data.get("rawSignals") or []:
        pos = sig.get("position") if isinstance(sig, dict) else None
        if isinstance(pos, dict):  # wifiScan / activityRecord signals carry no location
            out.add(*_device_latlng(pos), parse_time(pos.get("timestamp")), "path")


# ---- format 4: google_ios (iOS export: top-level array) ----------------------
def _ios_offset_time(start: datetime, point: Dict) -> Optional[datetime]:
    """start + durationMinutesOffsetFromStartTime; None (-> skipped) if unusable
    (not a number, NaN/inf, or out of the datetime range)."""
    try:
        minutes = float(point.get("durationMinutesOffsetFromStartTime", 0))
        if not math.isfinite(minutes):
            return None
        return start + timedelta(minutes=minutes)
    except (TypeError, ValueError, OverflowError):
        return None


def _parse_ios_entry(entry: Dict, out: _Collector) -> None:
    """One top-level entry. Like Android, an entry may carry an activity summary
    AND a timelinePath: both are used (duplicates are removed in parse())."""
    start = parse_time(entry.get("startTime"))
    end = parse_time(entry.get("endTime")) or start
    handled = _add_visit_and_activity(entry, start, end, out)
    if isinstance(entry.get("timelinePath"), list):
        handled = True
        for p in entry["timelinePath"]:
            if not isinstance(p, dict) or start is None:
                out.skipped += 1
                continue
            out.add(*_device_latlng(p.get("point")), _ios_offset_time(start, p), "path")
    if not handled and "timelineMemory" not in entry:
        out.skipped += 1


def _parse_ios(data: List, out: _Collector) -> None:
    for entry in data:
        if isinstance(entry, dict):
            _parse_ios_entry(entry, out)
        else:
            out.skipped += 1


# ---- format 5: gpx -----------------------------------------------------------
def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child_text(el: ET.Element, name: str) -> Optional[str]:
    for child in el:
        if _local(child.tag) == name:
            return (child.text or "").strip() or None
    return None


_DTD_RE = re.compile(r"<!\s*(?:DOCTYPE|ENTITY)", re.IGNORECASE)


def _reject_dtd(text: str) -> None:
    """No DTDs at all (avoids entity-expansion tricks). Scans the WHOLE document,
    case-insensitively, so padding with whitespace or comments cannot hide one."""
    if _DTD_RE.search(text):
        raise ValueError(DTD_MSG)


def _parse_gpx(text: str, out: _Collector) -> None:
    _reject_dtd(text)
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise ValueError(BAD_GPX_MSG.format(error=exc)) from None
    for el in root.iter():
        tag = _local(el.tag)
        if tag not in ("trkpt", "rtept", "wpt"):
            continue
        try:
            lat, lng = float(el.get("lat", "")), float(el.get("lon", ""))
        except ValueError:
            lat = lng = None
        kind = "visit" if tag == "wpt" else "path"
        name = _child_text(el, "name") if kind == "visit" else None
        out.add(lat, lng, parse_time(_child_text(el, "time")), kind, name)


# ---- detection + entry point -------------------------------------------------
def _coerce(data: Any) -> Any:
    """JSON text -> parsed JSON; GPX text and already-parsed JSON pass through."""
    if isinstance(data, (bytes, bytearray)):
        data = data.decode("utf-8-sig", errors="replace")
    if isinstance(data, str):
        text = data.lstrip("﻿ \t\r\n")
        if text.startswith("<"):
            return text
        try:
            return json.loads(text)
        except ValueError:
            raise ValueError(UNKNOWN_FORMAT_MSG) from None
    return data


def _looks_like_ios(items: List) -> bool:
    keys = ("visit", "activity", "timelinePath", "timelineMemory")
    return any(isinstance(e, dict) and "startTime" in e and any(k in e for k in keys) for e in items[:50])


def _looks_like_records(items: List) -> bool:
    return any(isinstance(e, dict) and "latitudeE7" in e for e in items[:50])


_GPX_ROOT_RE = re.compile(r"<(\w+:)?gpx[\s>/]")


def detect_format(data: Any) -> str:
    """Name of the format of `data`; raises ValueError (English message) if unknown."""
    data = _coerce(data)
    if isinstance(data, str):
        # Search the whole text: a long comment / whitespace prolog must not hide
        # the root element (DTDs are rejected later, in _parse_gpx).
        if _GPX_ROOT_RE.search(data):
            return "gpx"
    elif isinstance(data, dict):
        if isinstance(data.get("timelineObjects"), list):
            return "google_semantic"
        if isinstance(data.get("locations"), list):
            return "google_records"
        if isinstance(data.get("semanticSegments"), list) or isinstance(data.get("rawSignals"), list):
            return "google_device"
    elif isinstance(data, list):
        if _looks_like_ios(data):
            return "google_ios"
        if _looks_like_records(data):
            return "google_records"
    raise ValueError(UNKNOWN_FORMAT_MSG)


_PARSERS: Dict[str, Callable[[Any, _Collector], None]] = {
    "google_semantic": _parse_semantic,
    "google_records": _parse_records,
    "google_device": _parse_device,
    "google_ios": _parse_ios,
    "gpx": _parse_gpx,
}


def parse_client_time(value: Any) -> Optional[datetime]:
    """An ISO 8601 time that states its offset ('Z' or +hh:mm) -> aware UTC, else None.
    Points mode accepts only these: a naive time or an epoch number is ambiguous."""
    if not isinstance(value, str):
        return None
    m = _ISO_RE.match(value)
    if not m or not m.group(4) or not m.group(8):
        return None
    return parse_time(value)


def _same_as_previous(prev: Optional[Point], p: Point) -> bool:
    """Consecutive duplicate: same coords/kind/name. A path sample that did not move
    is redundant at any time; a visit is only a duplicate at the same time
    (returning to the same place another day is a real, separate visit)."""
    if prev is None:
        return False
    same_spot = (prev["lat"], prev["lng"], prev["kind"], prev["place_name"]) == \
        (p["lat"], p["lng"], p["kind"], p["place_name"])
    return same_spot and (p["kind"] == "path" or prev["t"] == p["t"])


def _dedupe(points: Iterable[Point]) -> List[Point]:
    """Drop exact duplicates (same time, coords, kind and name: e.g. an activity's
    end point repeated as the first sample of its timelinePath) and consecutive
    duplicates (see _same_as_previous)."""
    result: List[Point] = []
    seen = set()
    for p in points:
        key = (p["t"], p["lat"], p["lng"], p["kind"], p["place_name"])
        if key in seen or _same_as_previous(result[-1] if result else None, p):
            continue
        seen.add(key)
        result.append(p)
    return result


def compute_stats(fmt: str, points: List[Point], skipped: int) -> Dict[str, Any]:
    visits = sum(1 for p in points if p["kind"] == "visit")
    return {"detected_format": fmt, "points": len(points), "visits": visits,
            "paths": len(points) - visits, "skipped": skipped}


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


def mean_longitude(lngs: Iterable[float]) -> Optional[float]:
    """Mean longitude that copes with trips across the antimeridian
    (e.g. Fiji: 179.9 and -179.9 average to 180, not 0). None if empty."""
    values = list(lngs)
    if not values:
        return None
    lo, hi = min(values), max(values)
    if hi - lo <= 180:
        return sum(values) / len(values)
    shifted = sum(v + 360 if v < 0 else v for v in values) / len(values)
    return shifted - 360 if shifted > 180 else shifted


def _in_range(when: datetime, lng: float, date_from: Optional[date], date_to: Optional[date]) -> bool:
    day = local_date(when, lng)
    return (date_from is None or day >= date_from) and (date_to is None or day <= date_to)


def from_points(points: Iterable[Dict[str, Any]], fmt: str) -> Dict[str, Any]:
    """Points a client already picked (validated by schemas.PointIn) -> the same
    result as parse(): rounded, names cleaned, sorted, deduplicated, capped.
    Raises ValueError (English message) for no points or more than MAX_POINTS."""
    timed: List[Tuple[datetime, Point]] = []
    for p in points:
        when = parse_client_time(p["t"])
        if when is None or not _valid(p["lat"], p["lng"]):
            raise ValueError(f"Invalid point: {p!r}")  # schemas.PointIn rejects these first
        timed.append((when, {
            "lat": round(p["lat"], 6), "lng": round(p["lng"], 6), "t": to_iso(when), "kind": p["kind"],
            "place_name": _clean_name(p.get("place_name")) if p["kind"] == "visit" else None,
        }))
    timed.sort(key=lambda tp: (tp[0], tp[1]["kind"] != "visit"))
    result = _dedupe(p for _, p in timed)
    if not result:
        raise ValueError(NO_POINTS_MSG)
    if len(result) > MAX_POINTS:
        raise ValueError(TOO_MANY_MSG.format(max=MAX_POINTS, n=len(result)))
    return {"format": fmt, "points": result, "stats": compute_stats(fmt, result, 0)}


def parse(data: Any, date_from: Optional[date] = None, date_to: Optional[date] = None) -> Dict[str, Any]:
    """Detect + parse. Returns {"format", "points" (time-sorted), "stats"}.

    date_from / date_to (inclusive, local calendar dates) keep only one trip
    out of a multi-year export; the MAX_POINTS cap applies after this filter.
    Raises ValueError (English message) for unknown formats, empty results or
    more than MAX_POINTS points.
    """
    data = _coerce(data)
    fmt = detect_format(data)
    out = _Collector()
    _PARSERS[fmt](data, out)
    ranged = date_from is not None or date_to is not None
    if ranged:  # outside the chosen dates is not "skipped" (the data was fine)
        out.points = [tp for tp in out.points if _in_range(tp[0], tp[1]["lng"], date_from, date_to)]
    # Stable sort by time; at equal times a visit comes before the path leaving it.
    out.points.sort(key=lambda tp: (tp[0], tp[1]["kind"] != "visit"))
    points = _dedupe(p for _, p in out.points)
    if not points:
        raise ValueError(NO_POINTS_IN_RANGE_MSG if ranged else NO_POINTS_MSG)
    if len(points) > MAX_POINTS:
        raise ValueError(TOO_MANY_MSG.format(max=MAX_POINTS, n=len(points)))
    return {"format": fmt, "points": points, "stats": compute_stats(fmt, points, out.skipped)}
