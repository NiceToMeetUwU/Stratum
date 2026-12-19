"""chat feature: area chat rooms (docs/API.md "chat", docs/design/chat-area-rooms.md).

A chat room is the ward or municipality that contains a position (Tokyo · Shinagawa,
Kyoto · Sakyo, Kamakura, ...). Where no area is known (the sea, places outside the
area file, abroad), the room is a geohash-5 cell (about 4.9 x 4.9 km).

The areas come from data/areas_jp.json, built by scripts/build_chat_areas.py from MLIT
N03 boundaries (simplified). They are loaded once per process and searched in memory:
a bounding-box scan, then a point-in-polygon test.

Room ids are stable: `room_jp_<municipality code>` and `room_g5_<geohash>`.
"""
import json
import math
import re
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ...core.areas import area_label_for

DATA_FILE = Path(__file__).parent / "data" / "areas_jp.json"
# Stay in the current room until this far outside it, so walking along a border does
# not flip the room back and forth.
HYSTERESIS_M = 300.0
# The simplified boundaries leave gaps of a few tens of metres between neighbours: a
# point in such a gap belongs to the nearest area within this distance.
NEAR_AREA_M = 150.0
CELL_PRECISION = 5

_M_PER_DEG = 111_320.0
_AREA_ID = re.compile(r"^room_jp_(\d{5})$")
_CELL_ID = re.compile(r"^room_g5_([0-9b-hjkmnp-z]{5})$")
_BASE32 = "0123456789bcdefghjkmnpqrstuvwxyz"

Ring = List[float]  # flat [lng, lat, lng, lat, ...]


class _Area:
    __slots__ = ("code", "names", "bbox", "polygons")

    def __init__(self, data: Dict[str, Any]) -> None:
        self.code: str = data["code"]
        self.names: Dict[str, str] = data["names"]
        self.bbox: Tuple[float, float, float, float] = tuple(data["bbox"])
        self.polygons: List[List[Ring]] = data["polygons"]

    @property
    def room_id(self) -> str:
        return "room_jp_" + self.code

    def in_bbox(self, lat: float, lng: float, slack_m: float = 0.0) -> bool:
        d_lat = slack_m / _M_PER_DEG
        d_lng = slack_m / (_M_PER_DEG * max(math.cos(math.radians(lat)), 0.01))
        x0, y0, x1, y1 = self.bbox
        return x0 - d_lng <= lng <= x1 + d_lng and y0 - d_lat <= lat <= y1 + d_lat

    def contains(self, lat: float, lng: float) -> bool:
        if not self.in_bbox(lat, lng):
            return False
        for polygon in self.polygons:
            if _in_ring(polygon[0], lat, lng) and not any(_in_ring(h, lat, lng) for h in polygon[1:]):
                return True
        return False

    def distance_m(self, lat: float, lng: float) -> float:
        """Metres from (lat, lng) to the area (0 inside it)."""
        if self.contains(lat, lng):
            return 0.0
        return min(_ring_distance_m(ring, lat, lng) for polygon in self.polygons for ring in polygon)


_areas: Optional[List[_Area]] = None
_by_code: Dict[str, _Area] = {}
_lock = threading.Lock()


def _load() -> List[_Area]:
    global _areas
    if _areas is None:
        with _lock:
            if _areas is None:
                data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
                areas = [_Area(a) for a in data["areas"]]
                _by_code.update((a.code, a) for a in areas)
                _areas = areas
    return _areas


# ---- geometry ----------------------------------------------------------------------------
def _in_ring(ring: Ring, lat: float, lng: float) -> bool:
    """Ray casting (even-odd) on a flat [lng, lat, ...] ring."""
    inside = False
    n = len(ring) // 2
    j = n - 1
    for i in range(n):
        xi, yi = ring[2 * i], ring[2 * i + 1]
        xj, yj = ring[2 * j], ring[2 * j + 1]
        if (yi > lat) != (yj > lat) and lng < (xj - xi) * (lat - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def _ring_distance_m(ring: Ring, lat: float, lng: float) -> float:
    """Metres from (lat, lng) to the nearest edge of a ring (local equirectangular projection)."""
    kx = _M_PER_DEG * math.cos(math.radians(lat))
    n = len(ring) // 2
    best = float("inf")
    for i in range(n):
        j = (i + 1) % n
        ax, ay = (ring[2 * i] - lng) * kx, (ring[2 * i + 1] - lat) * _M_PER_DEG
        bx, by = (ring[2 * j] - lng) * kx, (ring[2 * j + 1] - lat) * _M_PER_DEG
        dx, dy = bx - ax, by - ay
        length2 = dx * dx + dy * dy
        t = 0.0 if length2 == 0 else max(0.0, min(1.0, -(ax * dx + ay * dy) / length2))
        best = min(best, math.hypot(ax + t * dx, ay + t * dy))
    return best


# ---- geohash cells -------------------------------------------------------------------------
def _geohash(lat: float, lng: float, precision: int = CELL_PRECISION) -> str:
    lat_range, lng_range = [-90.0, 90.0], [-180.0, 180.0]
    bits, value, even, out = 0, 0, True, []
    while len(out) < precision:
        rng, coord = (lng_range, lng) if even else (lat_range, lat)
        mid = (rng[0] + rng[1]) / 2
        value <<= 1
        if coord >= mid:
            value |= 1
            rng[0] = mid
        else:
            rng[1] = mid
        even = not even
        bits += 1
        if bits == 5:
            out.append(_BASE32[value])
            bits, value = 0, 0
    return "".join(out)


def _cell_bounds(cell: str) -> Tuple[float, float, float, float]:
    """(min_lat, min_lng, max_lat, max_lng) of a geohash cell."""
    lat_range, lng_range = [-90.0, 90.0], [-180.0, 180.0]
    even = True
    for char in cell:
        value = _BASE32.index(char)
        for shift in range(4, -1, -1):
            rng = lng_range if even else lat_range
            mid = (rng[0] + rng[1]) / 2
            if value >> shift & 1:
                rng[0] = mid
            else:
                rng[1] = mid
            even = not even
    return lat_range[0], lng_range[0], lat_range[1], lng_range[1]


def _cell_room(cell: str) -> Dict[str, Any]:
    min_lat, min_lng, max_lat, max_lng = _cell_bounds(cell)
    # Named after a known area near the cell centre, else the centre itself (public: the
    # cell is already ~5 km wide).
    label = area_label_for((min_lat + max_lat) / 2, (min_lng + max_lng) / 2)
    return {"id": "room_g5_" + cell, "kind": "cell", "names": {"en": label, "ja": label, "zh-TW": label}}


def _in_cell(cell: str, lat: float, lng: float, slack_m: float) -> bool:
    min_lat, min_lng, max_lat, max_lng = _cell_bounds(cell)
    d_lat = slack_m / _M_PER_DEG
    d_lng = slack_m / (_M_PER_DEG * max(math.cos(math.radians(lat)), 0.01))
    return min_lat - d_lat <= lat <= max_lat + d_lat and min_lng - d_lng <= lng <= max_lng + d_lng


# ---- public API ------------------------------------------------------------------------------
def _area_room(area: _Area) -> Dict[str, Any]:
    return {"id": area.room_id, "kind": "area", "names": dict(area.names)}


def room_by_id(room_id: str) -> Optional[Dict[str, Any]]:
    """The ChatRoom for an id, or None if the id names no room."""
    _load()
    match = _AREA_ID.match(room_id or "")
    if match:
        area = _by_code.get(match.group(1))
        return _area_room(area) if area else None
    match = _CELL_ID.match(room_id or "")
    return _cell_room(match.group(1)) if match else None


def accepts(room_id: str, lat: float, lng: float, slack_m: float = HYSTERESIS_M) -> bool:
    """True if (lat, lng) is inside the room or at most slack_m outside it."""
    _load()
    match = _AREA_ID.match(room_id or "")
    if match:
        area = _by_code.get(match.group(1))
        return bool(area) and area.in_bbox(lat, lng, slack_m) and area.distance_m(lat, lng) <= slack_m
    match = _CELL_ID.match(room_id or "")
    return bool(match) and _in_cell(match.group(1), lat, lng, slack_m)


def room_for(lat: float, lng: float, current_room_id: Optional[str] = None) -> Dict[str, Any]:
    """The room for a position. A current room is kept while the position is within
    HYSTERESIS_M of it; otherwise the area containing the position, else the nearest area
    within NEAR_AREA_M (gaps between simplified borders), else the geohash cell."""
    if current_room_id and accepts(current_room_id, lat, lng):
        return room_by_id(current_room_id)
    areas = _load()
    for area in areas:
        if area.contains(lat, lng):
            return _area_room(area)
    near = [(area.distance_m(lat, lng), area) for area in areas if area.in_bbox(lat, lng, NEAR_AREA_M)]
    near = [pair for pair in near if pair[0] <= NEAR_AREA_M]
    if near:
        return _area_room(min(near, key=lambda pair: pair[0])[1])
    return _cell_room(_geohash(lat, lng))


def room_id_for(lat: float, lng: float) -> str:
    """The room id of a published message position (no hysteresis)."""
    return room_for(lat, lng)["id"]


def search_box(room_id: str) -> Tuple[float, float, float, float]:
    """(min_lat, min_lng, max_lat, max_lng) that holds every point of the room
    (including the NEAR_AREA_M margin). room_id must be valid."""
    _load()
    match = _AREA_ID.match(room_id)
    if match:
        area = _by_code[match.group(1)]
        x0, y0, x1, y1 = area.bbox
        d_lat = NEAR_AREA_M / _M_PER_DEG
        d_lng = NEAR_AREA_M / (_M_PER_DEG * max(math.cos(math.radians(max(abs(y0), abs(y1)))), 0.01))
        return y0 - d_lat, x0 - d_lng, y1 + d_lat, x1 + d_lng
    return _cell_bounds(_CELL_ID.match(room_id).group(1))

