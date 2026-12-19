"""The stamp areas (docs/ARCHITECTURE.md §1 "Hidden gems & stamps"): circles defined in code.

Each circle holds the seeded places of its neighbourhoods (Ookayama & Jiyugaoka: 15,
Central Tokyo: the 13 in Shimokitazawa, Funabashi: 9, Kyoto: 31, Onomichi: 6). The
circles stay more than 2 * COLLECT_RADIUS_M apart, so a position is within collecting
range of at most one area (test_stamps.py checks both). Pure data, no SQL.
"""
from typing import Dict, List, Optional

from ...core.geo import haversine_m

COLLECT_RADIUS_M = 150  # within this distance of a stamp's place, the stamp is collected

# Fixed order: GET /stamps lists the areas like this. Ids are shared with the web client
# (stamps.area.<id> names in web/js/features/stamps/i18n.js).
STAMP_AREAS: List[Dict] = [
    # Ookayama station, Senzoku-ike and Jiyugaoka (Kuhonbutsu to Myofukuji).
    {"id": "ookayama_jiyugaoka", "name": "Ookayama & Jiyugaoka", "lat": 35.6063, "lng": 139.6760, "radius_m": 2000},
    # Shibuya, Shinjuku and Shimokitazawa (Hanegi Park on the western edge).
    {"id": "central_tokyo", "name": "Central Tokyo", "lat": 35.6780, "lng": 139.6880, "radius_m": 4500},
    # Funabashi, Nishi-Funabashi and the Sanbanze tidal flats.
    {"id": "funabashi", "name": "Funabashi", "lat": 35.6965, "lng": 139.9731, "radius_m": 4000},
    # Demachiyanagi, Nishijin and Fushimi Inari.
    {"id": "kyoto", "name": "Kyoto", "lat": 35.0035, "lng": 135.7590, "radius_m": 5500},
    # Mt. Senkoji, the shopping arcade and the ferry pier.
    {"id": "onomichi", "name": "Onomichi", "lat": 34.4095, "lng": 133.2030, "radius_m": 1500},
]


def area_by_id(area_id: str) -> Optional[Dict]:
    for area in STAMP_AREAS:
        if area["id"] == area_id:
            return area
    return None


def area_near(lat: float, lng: float, margin_m: float = COLLECT_RADIUS_M) -> Optional[Dict]:
    """The area whose circle, widened by margin_m, contains (lat, lng), or None.

    The default margin lets someone standing just outside an area still collect a
    stamp near its edge. The circles are far enough apart that at most one matches.
    """
    for area in STAMP_AREAS:
        if haversine_m(lat, lng, area["lat"], area["lng"]) <= area["radius_m"] + margin_m:
            return area
    return None
