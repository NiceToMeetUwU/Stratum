"""Known area labels + location-simulator presets.

area_label_for() is a tiny offline reverse-geocoder for the prototype: it names
the nearest known area within AREA_MATCH_RADIUS_M, else returns "lat, lng".
A real reverse-geocoding service can replace it later with the same signature.
"""
from typing import Dict, List

from .geo import haversine_m

AREA_MATCH_RADIUS_M = 6000

# Approximate area centers. Order does not matter; the nearest match wins.
KNOWN_AREAS: List[Dict] = [
    {"label": "東京・下北沢", "lat": 35.6618, "lng": 139.6675},
    {"label": "東京・渋谷", "lat": 35.6595, "lng": 139.7005},
    {"label": "東京・新宿", "lat": 35.6909, "lng": 139.7003},
    {"label": "東京・吉祥寺", "lat": 35.7030, "lng": 139.5795},
    {"label": "京都・出町柳", "lat": 35.0300, "lng": 135.7720},
    {"label": "京都・祇園", "lat": 35.0037, "lng": 135.7788},
    {"label": "京都・伏見稻荷", "lat": 34.9671, "lng": 135.7727},
    {"label": "京都・西陣", "lat": 35.0335, "lng": 135.7475},
    {"label": "京都・嵐山", "lat": 35.0094, "lng": 135.6668},
    {"label": "京都・銀閣寺", "lat": 35.0270, "lng": 135.7982},
    {"label": "京都車站", "lat": 34.9858, "lng": 135.7588},
    {"label": "大阪・難波", "lat": 34.6655, "lng": 135.5013},
    {"label": "大阪・梅田", "lat": 34.7025, "lng": 135.4959},
    {"label": "尾道", "lat": 34.4090, "lng": 133.2050},
    {"label": "台北", "lat": 25.0330, "lng": 121.5654},
]

# Location-simulator presets (docs/ARCHITECTURE.md §6). IDs are shared with the frontend.
PRESETS: List[Dict] = [
    {"id": "home_shimokita", "label": "🏠 下北沢（小安的家）", "lat": 35.6618, "lng": 139.6675},
    {"id": "kyoto_demachi", "label": "京都・出町柳", "lat": 35.0300, "lng": 135.7720},
    {"id": "kyoto_fushimi", "label": "京都・伏見稻荷", "lat": 34.9671, "lng": 135.7727},
    {"id": "kyoto_nishijin", "label": "京都・西陣", "lat": 35.0335, "lng": 135.7475},
    {"id": "onomichi", "label": "尾道・千光寺坂道", "lat": 34.4090, "lng": 133.2050},
]


def area_label_for(lat: float, lng: float) -> str:
    best_label, best_d = None, float("inf")
    for area in KNOWN_AREAS:
        d = haversine_m(lat, lng, area["lat"], area["lng"])
        if d < best_d:
            best_label, best_d = area["label"], d
    if best_label is not None and best_d <= AREA_MATCH_RADIUS_M:
        return best_label
    return f"{lat:.3f}, {lng:.3f}"


def preset_by_id(preset_id: str) -> Dict:
    """Return a preset dict; raises KeyError if unknown (handy in seeds/tests)."""
    for p in PRESETS:
        if p["id"] == preset_id:
            return p
    raise KeyError(preset_id)
