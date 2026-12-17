"""footprints feature: demo seed (ARCHITECTURE §6 story). Idempotent: skips if any import exists.

Never commits: run_seed() commits once after every feature has seeded.

Demo beats:
- Jay u_jay: "Kyoto in autumn, 2023" imported from
  samples/google-timeline/jay_kyoto_2023_semantic.json THROUGH the real parser
  -> friends see his 2023 trail and get "nearby memories" in Kyoto.
- An u_an: "Everyday Tokyo" (2026, 24 days around Shimokitazawa / Shibuya / Kichijoji
  -> she is a 'frequent' local in Kichijoji) + "Onomichi's hillside lanes, summer 2025"
  from samples/google-timeline/sample_route.gpx.
- Mika u_mika: everyday Kyoto walks (Demachiyanagi / Kamo River / Nishijin).
- Leo u_leo: one PRIVATE import (Kobe) that must never be visible to anyone else.
"""
import logging
import random
import sqlite3
from datetime import date
from typing import Any, Optional

from ...core import config
from . import parsers, service
from .routes import day_points

log = logging.getLogger("stratum.footprints.seed")
SAMPLES_DIR = config.BASE_DIR / "samples" / "google-timeline"

# Fixed import ids (handy in tests and for other features' demo links).
JAY_KYOTO = "imp_jay_kyoto2023"
AN_TOKYO = "imp_an_tokyo2026"
AN_ONOMICHI = "imp_an_onomichi25"
MIKA_KYOTO = "imp_mika_kyoto"
LEO_PRIVATE = "imp_leo_kobe_priv"

# ---- An: everyday Tokyo -------------------------------------------------------
TOKYO_SPOTS = {
    "shimo_st": ("Shimokitazawa Station", 35.6613, 139.6680),
    "cafe": ("The little café down the alley", 35.6600, 139.6660),
    "records": ("Shimokita Vintage & Vinyl", 35.6609, 139.6686),
    "bonus": ("BONUS TRACK", 35.6638, 139.6633),
    "honda": ("Honda Theater", 35.6625, 139.6695),
    "shibuya_st": ("Shibuya Station", 35.6580, 139.7016),
    "scramble": ("Shibuya Scramble Crossing", 35.6595, 139.7005),
    "miyashita": ("MIYASHITA PARK", 35.6623, 139.7020),
    "okushibu": ("The tiny bookshop in Oku-Shibuya", 35.6640, 139.6950),
    "yoyogi": ("Yoyogi Park", 35.6717, 139.6949),
    "kichi_st": ("Kichijoji Station", 35.7030, 139.5798),
    "sunroad": ("Kichijoji Sun Road arcade", 35.7050, 139.5795),
    "harmonica": ("Harmonica Yokocho", 35.7038, 139.5803),
    "inokashira": ("Inokashira Park", 35.6997, 139.5735),
}
# Keio Inokashira line, roughly (station by station).
LINE_EAST = [(35.6605, 139.6735), (35.6584, 139.6843), (35.6574, 139.6935)]
LINE_WEST = [(35.6687, 139.6505), (35.6762, 139.6425), (35.6830, 139.6200),
             (35.6880, 139.5995), (35.6967, 139.5850), (35.7000, 139.5800)]

TOKYO_PLANS = {
    "shimokita": [("shimo_st", 10), ("walk", 6, None), ("cafe", 60), ("walk", 8, None),
                  ("records", 40), ("walk", 12, [(35.6625, 139.6660)]), ("bonus", 45),
                  ("walk", 15, [(35.6630, 139.6670)]), ("honda", 120)],
    "shibuya": [("shimo_st", 5), ("train", 8, LINE_EAST), ("shibuya_st", 5), ("walk", 4, None),
                ("scramble", 10), ("walk", 6, None), ("miyashita", 60), ("walk", 15, [(35.6630, 139.6985)]),
                ("okushibu", 40), ("walk", 15, [(35.6680, 139.6960)]), ("yoyogi", 70),
                ("walk", 45, [(35.6680, 139.6850), (35.6640, 139.6760)]), ("shimo_st", 5)],
    "kichijoji": [("shimo_st", 5), ("train", 22, LINE_WEST), ("kichi_st", 5), ("walk", 5, None),
                  ("sunroad", 30), ("walk", 5, None), ("harmonica", 60), ("walk", 12, [(35.7010, 139.5790)]),
                  ("inokashira", 90), ("walk", 10, [(35.7010, 139.5790)]), ("kichi_st", 5),
                  ("train", 22, list(reversed(LINE_WEST))), ("shimo_st", 5)],
}
# (month, day, plan, start time JST) — 24 distinct days in 2026, 7 of them in Kichijoji.
TOKYO_DAYS = [
    (1, 10, "shimokita", "11:00"), (1, 24, "kichijoji", "10:30"), (2, 7, "shibuya", "13:00"),
    (2, 21, "kichijoji", "11:00"), (3, 7, "shimokita", "12:00"), (3, 21, "shibuya", "14:00"),
    (4, 4, "kichijoji", "10:00"), (4, 18, "shimokita", "15:00"), (5, 2, "shibuya", "12:30"),
    (5, 16, "kichijoji", "11:30"), (5, 30, "shimokita", "13:30"), (6, 13, "shibuya", "11:00"),
    (6, 27, "kichijoji", "10:30"), (7, 11, "shimokita", "16:00"), (7, 25, "shibuya", "17:00"),
    (8, 8, "shimokita", "18:00"), (8, 22, "kichijoji", "09:30"), (9, 5, "shibuya", "13:00"),
    (9, 19, "shimokita", "12:00"), (10, 3, "kichijoji", "11:00"), (10, 17, "shibuya", "14:30"),
    (10, 31, "shimokita", "19:00"), (11, 14, "shibuya", "12:00"), (11, 28, "shimokita", "11:30"),
]

# ---- Mika: everyday Kyoto walks ------------------------------------------------------
KYOTO_SPOTS = {
    "delta": ("Kamo River delta", 35.0300, 135.7718),
    "kamo_cafe": ("Kamo Pour-Over Coffee", 35.0295, 135.7712),
    "aoi": ("Aoi Bridge · Kamo riverbank", 35.0350, 135.7702),
    "tadasu": ("Tadasu no Mori forest", 35.0360, 135.7727),
    "masugata": ("Demachi Masugata Shopping Street", 35.0297, 135.7680),
    "orimono": ("Nishijin Textile Center", 35.0306, 135.7506),
    "sabo": ("Nishijin Machiya Tea House", 35.0338, 135.7478),
    "funaoka": ("Funaoka Onsen", 35.0389, 135.7440),
    "kitano": ("Kitano Tenmangu", 35.0313, 135.7351),
}
IMADEGAWA_ST = [(35.0298, 135.7650), (35.0300, 135.7590), (35.0302, 135.7530)]
KYOTO_PLANS = {
    "kamo": [("delta", 30), ("walk", 4, None), ("kamo_cafe", 40), ("walk", 12, [(35.0320, 135.7708)]),
             ("aoi", 20), ("walk", 8, None), ("tadasu", 30), ("walk", 12, [(35.0325, 135.7724)]), ("delta", 10)],
    "nishijin": [("masugata", 20), ("walk", 35, IMADEGAWA_ST), ("orimono", 40), ("walk", 8, None),
                 ("sabo", 60), ("walk", 15, [(35.0365, 135.7460)]), ("funaoka", 50),
                 ("walk", 20, [(35.0350, 135.7380)]), ("kitano", 40)],
}
KYOTO_DAYS = [
    (2025, 3, 15, "kamo", "08:00"), (2025, 4, 5, "kamo", "09:30"), (2025, 5, 10, "nishijin", "13:00"),
    (2025, 6, 21, "kamo", "07:30"), (2025, 8, 16, "kamo", "18:00"), (2025, 9, 27, "nishijin", "14:00"),
    (2025, 11, 22, "kamo", "08:30"), (2026, 1, 3, "nishijin", "11:00"), (2026, 3, 28, "kamo", "09:00"),
    (2026, 5, 16, "nishijin", "13:30"), (2026, 9, 12, "kamo", "17:30"), (2026, 11, 7, "nishijin", "12:00"),
]

# ---- Leo: a private Kobe walk -------------------------------------------------------
KOBE_SPOTS = {
    "sannomiya": ("Sannomiya Station", 34.6946, 135.1955),
    "kitano": ("Kitano Ijinkan quarter", 34.6990, 135.1905),
    "nankin": ("Nankinmachi Chinatown", 34.6880, 135.1880),
    "meriken": ("Meriken Park", 34.6820, 135.1880),
}
KOBE_PLAN = [("sannomiya", 10), ("walk", 20, [(34.6975, 135.1940)]), ("kitano", 60),
             ("walk", 25, [(34.6950, 135.1900), (34.6900, 135.1890)]), ("nankin", 50),
             ("walk", 12, None), ("meriken", 40)]


def _points_from_plans(days, plans, spots, seed: int):
    rng = random.Random(seed)
    points = []
    for *ymd, plan_key, start in days:
        points.extend(day_points(date(*ymd), start, plans[plan_key], spots, rng=rng))
    return points


def _sample_points(filename: str) -> Optional[Any]:
    """Parse a file from samples/google-timeline with the real parser (None if missing)."""
    path = SAMPLES_DIR / filename
    if not path.is_file():
        log.warning("footprints seed: %s not found, skipping", path)
        return None
    return parsers.parse(path.read_text(encoding="utf-8"))["points"]


def seed(conn: sqlite3.Connection) -> None:
    if service.count_imports(conn):
        return  # already seeded (or users imported their own)

    jay = _sample_points("jay_kyoto_2023_semantic.json")
    if jay:
        service.create_import(conn, "u_jay", jay, source="google_semantic", title="Kyoto in autumn, 2023",
                              visibility="friends", import_id=JAY_KYOTO, created_at="2026-10-30T12:00:00Z")

    tokyo_days = [(2026, m, d, plan, start) for m, d, plan, start in TOKYO_DAYS]
    service.create_import(conn, "u_an", _points_from_plans(tokyo_days, TOKYO_PLANS, TOKYO_SPOTS, 2026),
                          source="seed", title="Everyday Tokyo", visibility="friends",
                          import_id=AN_TOKYO, created_at="2026-11-30T13:00:00Z")

    onomichi = _sample_points("sample_route.gpx")
    if onomichi:
        service.create_import(conn, "u_an", onomichi, source="gpx", title="Onomichi's hillside lanes, summer 2025",
                              visibility="friends", import_id=AN_ONOMICHI, created_at="2025-08-20T10:00:00Z")

    service.create_import(conn, "u_mika", _points_from_plans(KYOTO_DAYS, KYOTO_PLANS, KYOTO_SPOTS, 39),
                          source="seed", title="Everyday walks in Kyoto", visibility="friends",
                          import_id=MIKA_KYOTO, created_at="2026-11-15T09:00:00Z")

    leo = _points_from_plans([(2024, 9, 14, "kobe", "13:00")], {"kobe": KOBE_PLAN}, KOBE_SPOTS, 7)
    service.create_import(conn, "u_leo", leo, source="seed", title="A quiet Kobe stroll (just for me)",
                          visibility="private", import_id=LEO_PRIVATE, created_at="2024-09-20T09:00:00Z")
