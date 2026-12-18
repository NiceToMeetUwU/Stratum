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

Friends' memories around An's home (preset home_shimokita):
- Jay "Tokyo layover, winter 2024" (2024-12-14..15): Shimokitazawa, an evening in
  Shinjuku, a late-night walk to Yoyogi-Uehara (where he left cap_jay_uehara).
- Mika "Cherry blossoms in Tokyo with An, 2025" (2025-04-05..06): Shimokitazawa, the
  Kitazawagawa Ryokudo cherry path, Yoyogi-Uehara, Yoyogi Park (she left cap_mika_shimokita).
- An "Kyoto with Mika, autumn 2025" (2025-10-25..27): Demachiyanagi, Nishijin, a slow last
  morning by the Kamo. They ran out of time for Fushimi Inari, so An has NO points within
  1500 m of preset kyoto_fushimi: in the live demo, Jay's Fushimi capsule is her first find.
  Only 3 days, so An stays a traveler everywhere in Kyoto (frequent rule needs 4). Jay and Mika have 2 Tokyo days each, so they stay travelers in Tokyo.
"""
import logging
import random
from datetime import date
from typing import Any, Optional

from ...core.db import Connection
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
JAY_TOKYO = "imp_jay_tokyo2024"
MIKA_TOKYO = "imp_mika_tokyo2025"
AN_KYOTO = "imp_an_kyoto2025"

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

# ---- Jay and Mika visit An in Tokyo ---------------------------------------------------
# Shops and the guesthouse are fictional; stations, streets and parks are real.
FRIENDS_TOKYO_SPOTS = {
    **TOKYO_SPOTS,
    "guesthouse": ("A tiny guesthouse in Shimokitazawa", 35.6606, 139.6702),
    "izakaya": ("A lantern-lit izakaya near the station", 35.6608, 139.6694),
    "higashi_st": ("Higashi-Kitazawa Station", 35.6663, 139.6731),
    "uehara_st": ("Yoyogi-Uehara Station", 35.6689, 139.6795),
    "shinjuku_st": ("Shinjuku Station", 35.6896, 139.7006),
    "omoide": ("Omoide Yokocho", 35.6930, 139.6997),
    "goldengai": ("Shinjuku Golden Gai", 35.6940, 139.7047),
    "ryokudo": ("Kitazawagawa Ryokudo (cherry blossom path)", 35.6544, 139.6687),
}
# Odakyu line, Shimokitazawa -> Shinjuku, roughly (station by station).
ODAKYU_EAST = [(35.6663, 139.6731), (35.6689, 139.6795), (35.6694, 139.6855),
               (35.6785, 139.6935), (35.6832, 139.6985)]
TO_UEHARA = [(35.6630, 139.6715), (35.6663, 139.6731)]  # on foot along the tracks

JAY_TOKYO_PLANS = {
    # Day 1: drop the bags, Shimokita in the afternoon, Shinjuku at night, then too wired
    # to sleep: a late walk to Yoyogi-Uehara (cap_jay_uehara, 23:58 JST).
    "arrive": [("shimo_st", 10), ("walk", 6, None), ("guesthouse", 30), ("walk", 8, None),
               ("records", 40), ("walk", 12, [(35.6625, 139.6660)]), ("bonus", 50),
               ("walk", 12, [(35.6625, 139.6665)]), ("shimo_st", 5), ("train", 12, ODAKYU_EAST),
               ("shinjuku_st", 10), ("walk", 8, None), ("omoide", 80),
               ("walk", 12, [(35.6935, 139.7020)]), ("goldengai", 180),
               ("walk", 15, [(35.6915, 139.7025)]), ("shinjuku_st", 5),
               ("train", 12, list(reversed(ODAKYU_EAST))), ("shimo_st", 5), ("walk", 6, None),
               ("guesthouse", 70), ("walk", 25, TO_UEHARA), ("uehara_st", 40),
               ("walk", 25, list(reversed(TO_UEHARA))), ("guesthouse", 5)],
    # Day 2: breakfast at An's favourite café, then off to the airport via Shibuya.
    "leave": [("guesthouse", 10), ("walk", 8, None), ("cafe", 70), ("walk", 10, None),
              ("shimo_st", 5), ("train", 8, LINE_EAST), ("shibuya_st", 10)],
}
JAY_TOKYO_DAYS = [(2024, 12, 14, "arrive", "13:20"), (2024, 12, 15, "leave", "09:40")]

MIKA_TOKYO_PLANS = {
    # Day 1: off the train from Kyoto (after her morning on the Kamo delta), a play, an izakaya.
    "arrive": [("shimo_st", 10), ("walk", 12, [(35.6625, 139.6660)]), ("bonus", 50),
               ("walk", 10, [(35.6625, 139.6665)]), ("records", 40), ("walk", 8, None),
               ("honda", 120), ("walk", 6, None), ("izakaya", 110)],
    # Day 2: the cherry path, Yoyogi-Uehara (cap_jay_uehara), hanami in Yoyogi Park,
    # back to Shimokitazawa (cap_mika_shimokita, 16:10 JST) and the train home.
    "hanami": [("cafe", 40), ("walk", 15, [(35.6575, 139.6668)]), ("ryokudo", 60),
               ("walk", 35, [(35.6580, 139.6705), (35.6630, 139.6722), (35.6663, 139.6731)]),
               ("uehara_st", 15), ("walk", 25, [(35.6700, 139.6870)]), ("yoyogi", 200),
               ("walk", 35, [(35.6700, 139.6870), (35.6663, 139.6731)]), ("shimo_st", 10)],
}
MIKA_TOKYO_DAYS = [(2025, 4, 5, "arrive", "15:50"), (2025, 4, 6, "hanami", "08:40")]

# ---- An visits Mika in Kyoto --------------------------------------------------------
AN_KYOTO_SPOTS = {
    "kyoto_st": ("Kyoto Station", 34.9858, 135.7588),
    "demachi_st": ("Demachiyanagi Station", 35.0307, 135.7732),
    "delta": ("Kamo River delta (turtle stepping stones)", 35.0296, 135.7718),
    "kamo_cafe": ("Kamo Pour-Over Coffee", 35.0295, 135.7712),
    "futaba": ("Demachi Futaba", 35.0301, 135.7696),
    "shimogamo": ("Shimogamo Shrine (Tadasu no Mori)", 35.0390, 135.7728),
    "masugata": ("Demachi Masugata Shopping Street", 35.0297, 135.7680),
    "orimono": ("Nishijin Textile Center", 35.0306, 135.7506),
    "sabo": ("Nishijin Machiya Tea House", 35.0338, 135.7478),
    "kamishichiken": ("Kamishichiken", 35.0299, 135.7368),
    "kitano": ("Kitano Tenmangu", 35.0313, 135.7351),
    "funaoka": ("Funaoka Onsen", 35.0389, 135.7440),
}
# Karasuma subway north to Imadegawa, then the bus east to Demachiyanagi. Deliberately stays
# well away from Fushimi (the Keihan / JR Nara lines pass within 1.5 km of preset kyoto_fushimi).
STATION_TO_DEMACHI = [(35.0037, 135.7597), (35.0170, 135.7597), (35.0295, 135.7595), (35.0298, 135.7650)]
AN_KYOTO_PLANS = {
    # Day 1: arrive, turtle stones, coffee, mame-mochi, Shimogamo, then doing nothing on the delta.
    "demachi": [("kyoto_st", 15), ("subway", 25, STATION_TO_DEMACHI), ("demachi_st", 10), ("walk", 5, None),
                ("delta", 45), ("walk", 4, None), ("kamo_cafe", 40), ("walk", 8, None), ("futaba", 25),
                ("walk", 25, [(35.0330, 135.7712), (35.0370, 135.7725)]), ("shimogamo", 60),
                ("walk", 18, [(35.0340, 135.7725)]), ("delta", 40)],
    # Day 2: Mika's Nishijin (cap_mika_nishijin is a short walk from the tea house).
    "nishijin": [("masugata", 10), ("bus", 20, IMADEGAWA_ST), ("orimono", 60), ("walk", 10, None),
                 ("sabo", 70), ("walk", 15, [(35.0320, 135.7420)]), ("kamishichiken", 25),
                 ("walk", 6, None), ("kitano", 50), ("walk", 20, [(35.0350, 135.7400)]),
                 ("funaoka", 70), ("bus", 25, list(reversed(IMADEGAWA_ST))), ("masugata", 5)],
    # Day 3: the plan was Fushimi Inari, but a slow morning by the Kamo ran long and they ran
    # out of time: coffee, the delta, Shimogamo, then straight to Kyoto Station for the train.
    "slow": [("kamo_cafe", 60), ("walk", 6, None), ("delta", 40), ("walk", 20, [(35.0340, 135.7725)]),
             ("shimogamo", 50), ("walk", 15, [(35.0340, 135.7725)]), ("demachi_st", 10),
             ("subway", 25, list(reversed(STATION_TO_DEMACHI))), ("kyoto_st", 20)],
}
AN_KYOTO_DAYS = [(2025, 10, 25, "demachi", "10:40"), (2025, 10, 26, "nishijin", "10:00"),
                 (2025, 10, 27, "slow", "09:00")]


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


def seed(conn: Connection) -> None:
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

    service.create_import(conn, "u_jay",
                          _points_from_plans(JAY_TOKYO_DAYS, JAY_TOKYO_PLANS, FRIENDS_TOKYO_SPOTS, 2024),
                          source="seed", title="Tokyo layover, winter 2024", visibility="friends",
                          import_id=JAY_TOKYO, created_at="2024-12-21T11:00:00Z")

    service.create_import(conn, "u_mika",
                          _points_from_plans(MIKA_TOKYO_DAYS, MIKA_TOKYO_PLANS, FRIENDS_TOKYO_SPOTS, 2025),
                          source="seed", title="Cherry blossoms in Tokyo with An, 2025", visibility="friends",
                          import_id=MIKA_TOKYO, created_at="2025-04-09T12:00:00Z")

    service.create_import(conn, "u_an",
                          _points_from_plans(AN_KYOTO_DAYS, AN_KYOTO_PLANS, AN_KYOTO_SPOTS, 1025),
                          source="seed", title="Kyoto with Mika, autumn 2025", visibility="friends",
                          import_id=AN_KYOTO, created_at="2025-11-02T10:00:00Z")
