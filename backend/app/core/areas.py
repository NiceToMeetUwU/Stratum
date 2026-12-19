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
    {"label": "Tokyo · Shimokitazawa", "lat": 35.6618, "lng": 139.6675},
    {"label": "Tokyo · Shibuya", "lat": 35.6595, "lng": 139.7005},
    {"label": "Tokyo · Shinjuku", "lat": 35.6909, "lng": 139.7003},
    {"label": "Tokyo · Kichijoji", "lat": 35.7030, "lng": 139.5795},
    {"label": "Kyoto · Demachiyanagi", "lat": 35.0300, "lng": 135.7720},
    {"label": "Kyoto · Gion", "lat": 35.0037, "lng": 135.7788},
    {"label": "Kyoto · Fushimi Inari", "lat": 34.9671, "lng": 135.7727},
    {"label": "Kyoto · Nishijin", "lat": 35.0335, "lng": 135.7475},
    {"label": "Kyoto · Arashiyama", "lat": 35.0094, "lng": 135.6668},
    {"label": "Kyoto · Ginkakuji", "lat": 35.0270, "lng": 135.7982},
    {"label": "Kyoto Station", "lat": 34.9858, "lng": 135.7588},
    {"label": "Osaka · Namba", "lat": 34.6655, "lng": 135.5013},
    {"label": "Osaka · Umeda", "lat": 34.7025, "lng": 135.4959},
    {"label": "Onomichi", "lat": 34.4090, "lng": 133.2050},
    {"label": "Taipei", "lat": 25.0330, "lng": 121.5654},
    {"label": "Tokyo · Ookayama", "lat": 35.6074, "lng": 139.6857},
    {"label": "Tokyo · Senzoku-ike", "lat": 35.6016, "lng": 139.6902},
    {"label": "Tokyo · Jiyugaoka", "lat": 35.6077, "lng": 139.6684},
    {"label": "Tokyo · Ochanomizu", "lat": 35.6996, "lng": 139.7650},
    {"label": "Funabashi", "lat": 35.7013, "lng": 139.9854},
    {"label": "Funabashi · Nishi-Funabashi", "lat": 35.7075, "lng": 139.9590},
    {"label": "Kamakura", "lat": 35.3192, "lng": 139.5467},
    {"label": "Hakone", "lat": 35.2328, "lng": 139.1067},
    {"label": "Hakone · Lake Ashi", "lat": 35.2047, "lng": 139.0254},
    {"label": "Kanazawa", "lat": 36.5613, "lng": 136.6562},
    {"label": "Sapporo", "lat": 43.0618, "lng": 141.3545},
    {"label": "Tokyo · Futako-Tamagawa", "lat": 35.6115, "lng": 139.6268},
    {"label": "Tokyo · Ueno", "lat": 35.7141, "lng": 139.7774},
    {"label": "Tokyo · Asakusa", "lat": 35.7110, "lng": 139.7966},
    {"label": "Tokyo · Odaiba", "lat": 35.6267, "lng": 139.7750},
    {"label": "Tokyo · Jinbocho", "lat": 35.6959, "lng": 139.7577},
    {"label": "Tokyo · Ebisu", "lat": 35.6467, "lng": 139.7101},
    {"label": "Tokyo · Nakanobu", "lat": 35.6059, "lng": 139.7128},
]

# Location-simulator presets (docs/ARCHITECTURE.md §6). IDs are shared with the frontend.
# One per stamp area at least; the first is the app's default position (web/js/main.js).
PRESETS: List[Dict] = [
    {"id": "tokyo_ookayama", "label": "Tokyo · Ookayama", "lat": 35.6074, "lng": 139.6857},
    {"id": "tokyo_jiyugaoka", "label": "Tokyo · Jiyugaoka", "lat": 35.6077, "lng": 139.6684},
    {"id": "tokyo_shibuya", "label": "Tokyo · Shibuya", "lat": 35.6595, "lng": 139.7005},
    {"id": "funabashi", "label": "Funabashi · station", "lat": 35.7013, "lng": 139.9854},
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
