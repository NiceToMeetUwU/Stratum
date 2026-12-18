"""Generate a second year of An's life (2026) as an Android on-device Timeline export.

Same person and weekly routine as gen_sample_year.py, but different trips, chosen to
see how trips look on a map (docs/design/trip-import.md, "Legs"): city walks that
follow streets, subway changes, a cable car, a hike, a road trip, ferries, a bike
loop, flights, and some travel modes that Google gets wrong. Writes:
  samples/google-timeline/sample_2026_device_timeline.json   google_device format
  samples/google-timeline/sample_2026_expected_trips.json    what a trip finder should report

Deterministic: a fixed random seed. Places are real landmarks or spots next to them;
streets are a made-up grid, not real roads.

Usage: python scripts/gen_sample_2026.py
"""
import json
import math
import random
from datetime import date, timedelta
from pathlib import Path
from typing import Callable, Dict, List, Sequence, Tuple

from gen_sample_year import (P, PROFILE_HOME, YAMANOTE_TO_SHIBUYA, YAMANOTE_TO_SHINAGAWA, Timeline,
                             at, fmt_latlng, haversine_m, home_to_shibuya, place_id, saturday,
                             shibuya_to_home, sunday, workday)

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "samples" / "google-timeline"
TIMELINE_FILE = OUT_DIR / "sample_2026_device_timeline.json"
EXPECTED_FILE = OUT_DIR / "sample_2026_expected_trips.json"

SEED = 2026
YEAR = 2026
LatLng = Tuple[float, float]

P.update({
    # Tokyo transport
    "omotesando": (35.6652, 139.7123),
    "ginza": (35.6717, 139.7640),
    "otemachi": (35.6847, 139.7660),
    "nishi_nippori": (35.7320, 139.7668),
    "kita_senju": (35.7497, 139.8048),
    "kita_senju_tobu": (35.7518, 139.8060),
    "ueno": (35.7138, 139.7773),
    # Kanazawa
    "omiya": (35.9064, 139.6239),
    "takasaki": (36.3225, 139.0128),
    "karuizawa": (36.3427, 138.6352),
    "nagano": (36.6431, 138.1890),
    "iiyama": (36.8450, 138.3580),
    "joetsu_myoko": (37.0886, 138.2511),
    "itoigawa": (37.0435, 137.8617),
    "kurobe": (36.8730, 137.4470),
    "toyama": (36.7013, 137.2133),
    "kanazawa_stn": (36.5780, 136.6480),
    "omicho": (36.5716, 136.6566),
    "higashi_chaya": (36.5726, 136.6662),
    "kazuemachi": (36.5700, 136.6640),
    "kenrokuen": (36.5621, 136.6627),
    "museum21": (36.5608, 136.6582),
    "korinbo_hotel": (36.5620, 136.6530),
    "nagamachi": (36.5626, 136.6505),
    # Takao
    "chofu": (35.6520, 139.5440),
    "fuchu": (35.6720, 139.4800),
    "kitano": (35.6492, 139.3810),
    "takaosanguchi": (35.6323, 139.2700),
    "kiyotaki": (35.6318, 139.2680),
    "takaosan_stn": (35.6283, 139.2600),
    "yakuoin": (35.6262, 139.2500),
    "takao_summit": (35.6251, 139.2437),
    "momijidai": (35.6247, 139.2390),
    "biwa_falls": (35.6300, 139.2560),
    "takao_onsen": (35.6330, 139.2715),
    # Seoul
    "gimpo": (37.5587, 126.7945),
    "magok": (37.5600, 126.8250),
    "yeouido_stn": (37.5216, 126.9243),
    "gwanghwamun": (37.5716, 126.9768),
    "jongno3ga": (37.5714, 126.9918),
    "insadong_hotel": (37.5740, 126.9850),
    "insadong_st": (37.5745, 126.9860),
    "gyeongbokgung": (37.5796, 126.9770),
    "bukchon": (37.5826, 126.9830),
    "samcheong_cafe": (37.5850, 126.9810),
    "chungmuro": (37.5612, 126.9942),
    "chungmuro_l4": (37.5608, 126.9930),
    "myeongdong_stn": (37.5609, 126.9863),
    "myeongdong_st": (37.5636, 126.9827),
    "namsan_cable_base": (37.5580, 126.9830),
    "namsan_top": (37.5527, 126.9862),
    "nseoul_tower": (37.5512, 126.9882),
    "seoul_stn": (37.5547, 126.9707),
    "seoul_stn_arex": (37.5560, 126.9690),
    "hongik_stn": (37.5577, 126.9245),
    "hongdae": (37.5520, 126.9220),
    "hongdae_dinner": (37.5555, 126.9235),
    "yeouinaru": (37.5271, 126.9326),
    "hangang_bikes": (37.5284, 126.9340),
    "banpo": (37.5110, 126.9960),
    "gwangjang": (37.5700, 127.0099),
    "changdeokgung": (37.5794, 126.9910),
    "ikseondong": (37.5740, 126.9895),
    "ddp": (37.5665, 127.0092),
    # Hokkaido
    "new_chitose": (42.7875, 141.6810),
    "chitose_rental": (42.8000, 141.6650),
    "sapporo_odori": (43.0605, 141.3540),
    "sapporo_clock": (43.0625, 141.3536),
    "sapporo_ramen": (43.0560, 141.3530),
    "sapporo_hotel": (43.0580, 141.3500),
    "susukino": (43.0550, 141.3530),
    "otaru_canal": (43.1990, 141.0022),
    "sakaimachi": (43.1935, 141.0060),
    "farm_tomita": (43.4180, 142.4270),
    "shikisai": (43.5320, 142.4530),
    "blue_pond": (43.4929, 142.6141),
    "shirahige": (43.4820, 142.6400),
    "furano_hotel": (43.3420, 142.3900),
    "biei_town": (43.5885, 142.4670),
    "ken_mary": (43.6020, 142.4430),
    "seven_stars": (43.6230, 142.4180),
    "asahiyama_zoo": (43.7687, 142.4800),
    "asahikawa_hotel": (43.7630, 142.3580),
    "asahikawa_dinner": (43.7660, 142.3610),
    "asahikawa_airport": (43.6708, 142.4475),
    # Okinawa
    "naha_airport": (26.2060, 127.6510),
    "akamine": (26.1932, 127.6600),
    "asahibashi": (26.2140, 127.6730),
    "kenchomae": (26.2142, 127.6790),
    "naha_hotel": (26.2135, 127.6840),
    "kokusai_mid": (26.2160, 127.6885),
    "makishi_market": (26.2140, 127.6900),
    "tsuboya": (26.2125, 127.6930),
    "shuri_stn": (26.2190, 127.7240),
    "shuri_castle": (26.2170, 127.7195),
    "ishigaki_airport": (24.3964, 124.2450),
    "ishigaki_port": (24.3380, 124.1560),
    "ishigaki_hotel": (24.3400, 124.1590),
    "ishigaki_market": (24.3395, 124.1570),
    "taketomi_port": (24.3368, 124.0961),
    "taketomi_bikes": (24.3300, 124.0900),
    "taketomi_village": (24.3285, 124.0870),
    "kondoi": (24.3220, 124.0790),
    "kaiji": (24.3250, 124.0765),
    "kabira": (24.4560, 124.1440),
    "tamatorizaki": (24.4700, 124.2280),
    "hirakubo": (24.6070, 124.3150),
    # Nikko
    "kasukabe": (35.9752, 139.7527),
    "tobu_dobutsu": (36.0256, 139.7180),
    "shin_tochigi": (36.3890, 139.7290),
    "shin_kanuma": (36.5640, 139.7450),
    "shimo_imaichi": (36.7310, 139.6870),
    "tobu_nikko": (36.7477, 139.6187),
    "shinkyo": (36.7535, 139.6038),
    "toshogu": (36.7581, 139.5988),
    "futarasan": (36.7590, 139.5940),
    "nikko_bus": (36.7540, 139.6020),
    "chuzenji_bus": (36.7389, 139.5017),
    "kegon": (36.7385, 139.5025),
    "chuzenji_ryokan": (36.7395, 139.4900),
    "ryuzu": (36.7653, 139.4925),
    "yudaki": (36.7980, 139.4250),
    "yumoto_bus": (36.8010, 139.4240),
    "nikko_lunch": (36.7480, 139.6170),
})

_seq = [0]


def via(*points: LatLng) -> List[str]:
    """Register unnamed route points (never a stop) and return their keys."""
    keys = []
    for p in points:
        _seq[0] += 1
        key = "wp%05d" % _seq[0]
        P[key] = p
        keys.append(key)
    return keys


def streets(rng: random.Random, a: LatLng, b: LatLng, block: float) -> List[LatLng]:
    """Corners of a walk on a street grid from a to b, blocks of about `block` metres."""
    m_lat = 111320.0
    m_lng = 111320.0 * math.cos(math.radians(a[0]))
    lat, lng = a
    out = []
    for _ in range(200):
        dy = (b[0] - lat) * m_lat
        dx = (b[1] - lng) * m_lng
        if math.hypot(dx, dy) < block * 1.3:
            break
        step = rng.uniform(0.6, 1.4) * block
        if rng.random() < abs(dy) / (abs(dx) + abs(dy)):
            lat += math.copysign(min(abs(dy), step), dy) / m_lat
        else:
            lng += math.copysign(min(abs(dx), step), dx) / m_lng
        out.append((lat, lng))
    return out


def zigzag(a: LatLng, b: LatLng, turns: int, amp_m: float) -> List[LatLng]:
    """Switchbacks between a and b: points swinging left and right of the straight line."""
    m_lat = 111320.0
    m_lng = 111320.0 * math.cos(math.radians(a[0]))
    dx = (b[1] - a[1]) * m_lng
    dy = (b[0] - a[0]) * m_lat
    length = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / length, dx / length
    out = []
    for i in range(1, turns + 1):
        f = i / (turns + 1)
        side = amp_m if i % 2 else -amp_m
        out.append((a[0] + (b[0] - a[0]) * f + ny * side / m_lat,
                    a[1] + (b[1] - a[1]) * f + nx * side / m_lng))
    return out


def length_m(tl: Timeline, keys: Sequence[str]) -> float:
    coords = [P[tl.here]] + [P[k] for k in keys]
    return sum(haversine_m(coords[i - 1], coords[i]) for i in range(1, len(coords)))


def go(tl: Timeline, keys: Sequence[str], mode: str, kmh: float, step: float) -> None:
    """Move through `keys` at about `kmh` (the time follows from the route length)."""
    minutes = max(2.0, length_m(tl, keys) / (kmh * 1000 / 60))
    tl.move(list(keys), minutes, mode, step)


def walk(tl: Timeline, stops: Sequence[str], block: float = 160, mode: str = "WALKING",
         kmh: float = 4.2) -> None:
    """Walk to each stop in turn along a street grid."""
    keys: List[str] = []
    here = P[tl.here]
    for s in stops:
        keys += via(*streets(tl.rng, here, P[s], block))
        keys.append(s)
        here = P[s]
    go(tl, keys, mode, kmh, 1)


def cycle(tl: Timeline, stops: Sequence[str], block: float = 120) -> None:
    walk(tl, stops, block, "CYCLING", 12)


def linger(tl: Timeline, minutes: int) -> None:
    tl.stay(tl.t + timedelta(minutes=minutes + tl.rng.randint(-5, 5)))


def fly(tl: Timeline, route: Sequence[LatLng], dest: str, minutes: float) -> None:
    tl.move(via(*route) + [dest], minutes, "FLYING", 10)


def to_haneda(tl: Timeline) -> None:
    home_to_shibuya(tl)
    tl.move(YAMANOTE_TO_SHINAGAWA, 14, "IN_TRAIN", 3)
    tl.move(["kamata", "haneda"], 22, "IN_TRAIN", 3)


def haneda_home(tl: Timeline) -> None:
    tl.move(["kamata", "shinagawa"], 22, "IN_TRAIN", 3)
    tl.move(YAMANOTE_TO_SHIBUYA, 14, "IN_TRAIN", 3)
    shibuya_to_home(tl)


# ---- trips ----------------------------------------------------------------------
def kanazawa(tl: Timeline, day: date) -> None:
    """Sat-Sun: Hokuriku Shinkansen, then a walking weekend between markets and gardens."""
    tl.stay(at(day, 7, 0))
    home_to_shibuya(tl)
    tl.move(["omotesando", "ginza", "tokyo_stn"], 24, "IN_SUBWAY", 3)
    linger(tl, 20)
    tl.move(["ueno", "omiya", "takasaki", "karuizawa", "nagano", "iiyama", "joetsu_myoko", "itoigawa",
             "kurobe", "toyama", "kanazawa_stn"], 155, "IN_TRAIN", 6)
    walk(tl, ["omicho"])
    linger(tl, 60)
    walk(tl, ["higashi_chaya"], 120)
    linger(tl, 75)
    walk(tl, ["kazuemachi"], 100)
    linger(tl, 20)
    tl.move(via((36.5672, 136.6600)) + ["kenrokuen"], 10, "IN_BUS", 2)
    linger(tl, 90)
    walk(tl, ["museum21"], 120)
    linger(tl, 80)
    walk(tl, ["korinbo_hotel"])
    d2 = day + timedelta(days=1)
    tl.stay(at(d2, 9, 0))
    walk(tl, ["nagamachi"], 90)
    linger(tl, 60)
    walk(tl, ["omicho"])
    linger(tl, 50)
    tl.move(via((36.5745, 136.6520)) + ["kanazawa_stn"], 10, "IN_BUS", 2)
    tl.stay(at(d2, 13, 30))
    tl.move(["toyama", "kurobe", "itoigawa", "joetsu_myoko", "iiyama", "nagano", "karuizawa", "takasaki",
             "omiya", "ueno", "tokyo_stn"], 155, "IN_TRAIN", 6)
    tl.move(["ginza", "omotesando", "shibuya_stn"], 24, "IN_SUBWAY", 3)
    shibuya_to_home(tl)


def takao(tl: Timeline, day: date) -> None:
    """Saturday hike: Keio line, cable car up, trail 1 to the summit, trail 6 down a valley."""
    tl.stay(at(day, 8, 30))
    walk(tl, ["shimokita_stn"])
    tl.move(["meidaimae"], 4, "IN_TRAIN", 2)
    tl.move(["chofu", "fuchu", "kitano", "takaosanguchi"], 48, "IN_TRAIN", 4)
    walk(tl, ["kiyotaki"])
    tl.move(["takaosan_stn"], 6, "IN_CABLECAR", 1)
    go(tl, via(*zigzag(P["takaosan_stn"], P["yakuoin"], 4, 120)) + ["yakuoin"], "HIKING", 2.5, 1)
    linger(tl, 25)
    go(tl, via(*zigzag(P["yakuoin"], P["takao_summit"], 6, 90)) + ["takao_summit"], "HIKING", 2.0, 1)
    linger(tl, 60)
    go(tl, ["momijidai"], "HIKING", 3, 1)
    linger(tl, 20)
    valley = zigzag(P["momijidai"], P["biwa_falls"], 9, 140)
    go(tl, via(*valley) + ["biwa_falls"], "HIKING", 2.6, 1)
    linger(tl, 15)
    go(tl, via(*zigzag(P["biwa_falls"], P["takaosanguchi"], 5, 80)) + ["takao_onsen"], "WALKING", 3.5, 1)
    linger(tl, 90)
    walk(tl, ["takaosanguchi"])
    tl.move(["kitano", "fuchu", "chofu", "meidaimae"], 48, "IN_TRAIN", 4)
    tl.move(["shimokita_stn"], 4, "IN_TRAIN", 2)
    walk(tl, ["home"])


def seoul(tl: Timeline, day: date) -> None:
    """Golden Week, five days: subway changes, palace lanes, a cable car, a bike by the river."""
    tl.stay(at(day, 6, 30))
    to_haneda(tl)
    tl.stay(at(day, 9, 10))
    fly(tl, [(35.0, 135.6), (35.4, 132.0), (36.6, 128.6)], "gimpo", 135)
    linger(tl, 40)
    tl.move(["magok", "yeouido_stn", "gwanghwamun", "jongno3ga"], 40, "IN_SUBWAY", 3)
    walk(tl, ["insadong_hotel"], 90)
    linger(tl, 50)
    walk(tl, ["insadong_st"], 60)
    linger(tl, 70)
    walk(tl, ["gyeongbokgung"], 110)
    linger(tl, 100)
    walk(tl, ["bukchon"], 70)
    linger(tl, 60)
    walk(tl, ["samcheong_cafe"], 60)
    linger(tl, 50)
    walk(tl, ["insadong_hotel"], 90)

    d2 = day + timedelta(days=1)
    tl.stay(at(d2, 9, 30))
    walk(tl, ["jongno3ga"], 80)
    tl.move(["chungmuro"], 6, "IN_SUBWAY", 2)                 # line 3
    walk(tl, ["chungmuro_l4"], 60)                            # change to line 4
    tl.move(["myeongdong_stn"], 4, "IN_SUBWAY", 2)
    walk(tl, ["myeongdong_st"], 70)
    linger(tl, 90)
    walk(tl, ["namsan_cable_base"], 80)
    tl.move(["namsan_top"], 6, "IN_CABLECAR", 1)
    walk(tl, ["nseoul_tower"], 80)
    linger(tl, 70)
    walk(tl, ["namsan_top"], 80)
    tl.move(["namsan_cable_base"], 6, "IN_CABLECAR", 1)
    walk(tl, ["myeongdong_stn"], 80)
    tl.move(["seoul_stn"], 6, "IN_SUBWAY", 2)                 # line 4
    walk(tl, ["seoul_stn_arex"], 70)                          # change to the airport railroad
    tl.move(["hongik_stn"], 9, "IN_TRAIN", 3)
    walk(tl, ["hongdae"], 70)
    linger(tl, 120)
    walk(tl, ["hongdae_dinner"], 60)
    linger(tl, 90)
    tl.move(via((37.5560, 126.9500), (37.5650, 126.9780)) + ["insadong_hotel"], 30, "IN_PASSENGER_VEHICLE", 3)

    d3 = day + timedelta(days=2)
    tl.stay(at(d3, 9, 30))
    walk(tl, ["jongno3ga"], 80)
    tl.move(["gwanghwamun", "yeouido_stn", "yeouinaru"], 22, "IN_SUBWAY", 3)
    walk(tl, ["hangang_bikes"])
    tl.move(via((37.5240, 126.9450), (37.5200, 126.9560), (37.5170, 126.9680), (37.5140, 126.9810))
            + ["banpo"], 42, "CYCLING", 2)
    linger(tl, 60)
    tl.move(via((37.5140, 126.9810), (37.5170, 126.9680), (37.5200, 126.9560), (37.5240, 126.9450))
            + ["hangang_bikes"], 42, "CYCLING", 2)
    walk(tl, ["yeouinaru"])
    tl.move(["yeouido_stn", "gwanghwamun", "jongno3ga"], 22, "IN_SUBWAY", 3)
    walk(tl, ["gwangjang"], 120)
    linger(tl, 90)
    walk(tl, ["insadong_hotel"], 120)

    d4 = day + timedelta(days=3)
    tl.stay(at(d4, 10, 0))
    walk(tl, ["changdeokgung"], 80)
    linger(tl, 120)
    walk(tl, ["ikseondong"], 50)
    linger(tl, 90)
    walk(tl, ["ddp"], 110)
    linger(tl, 60)
    walk(tl, ["insadong_hotel"], 120)

    d5 = day + timedelta(days=4)
    tl.stay(at(d5, 9, 30))
    walk(tl, ["jongno3ga"], 80)
    tl.move(["gwanghwamun", "yeouido_stn", "magok", "gimpo"], 42, "IN_SUBWAY", 3)
    tl.stay(at(d5, 12, 40))
    fly(tl, [(36.6, 128.6), (35.4, 132.0), (35.0, 135.6)], "haneda", 130)
    linger(tl, 30)
    haneda_home(tl)


def hokkaido(tl: Timeline, day: date) -> None:
    """Four days by rental car: Sapporo and Otaru, the Furano and Biei hills, Asahikawa."""
    def drive(route: Sequence[LatLng], dest: str, minutes: float) -> None:
        tl.move(via(*route) + [dest], minutes, "IN_PASSENGER_VEHICLE", 3)

    tl.stay(at(day, 6, 0))
    to_haneda(tl)
    tl.stay(at(day, 8, 0))
    fly(tl, [(36.5, 140.2), (38.5, 140.9), (40.8, 141.3)], "new_chitose", 95)
    linger(tl, 25)
    walk(tl, ["chitose_rental"], 200)
    linger(tl, 20)
    drive([(42.88, 141.58), (42.98, 141.47), (43.04, 141.40)], "sapporo_odori", 60)
    linger(tl, 40)
    walk(tl, ["sapporo_clock"], 100)
    linger(tl, 20)
    walk(tl, ["sapporo_ramen"], 100)
    linger(tl, 45)
    drive([(43.10, 141.30), (43.13, 141.22), (43.165, 141.13), (43.185, 141.06)], "otaru_canal", 55)
    walk(tl, ["sakaimachi"], 120)
    linger(tl, 120)
    walk(tl, ["otaru_canal"], 120)
    drive([(43.185, 141.06), (43.165, 141.13), (43.13, 141.22), (43.10, 141.30)], "sapporo_hotel", 60)
    walk(tl, ["susukino"], 100)
    linger(tl, 90)
    walk(tl, ["sapporo_hotel"], 100)

    d2 = day + timedelta(days=1)
    tl.stay(at(d2, 8, 30))
    drive([(43.10, 141.55), (43.196, 141.776), (43.245, 141.875), (43.40, 141.88), (43.557, 141.904),
           (43.50, 142.10), (43.42, 142.25), (43.36, 142.38)], "farm_tomita", 160)
    linger(tl, 90)
    drive([(43.46, 142.44)], "shikisai", 35)
    linger(tl, 60)
    drive([(43.52, 142.55)], "blue_pond", 25)
    linger(tl, 40)
    drive([], "shirahige", 10)
    linger(tl, 20)
    drive([(43.45, 142.55), (43.40, 142.45)], "furano_hotel", 50)

    d3 = day + timedelta(days=2)
    tl.stay(at(d3, 9, 0))
    drive([(43.42, 142.42), (43.50, 142.45)], "biei_town", 40)
    walk(tl, ["biei_town"])
    linger(tl, 40)
    drive([], "ken_mary", 8)
    linger(tl, 15)
    drive([(43.615, 142.430)], "seven_stars", 10)
    linger(tl, 15)
    drive([(43.66, 142.43), (43.72, 142.45)], "asahiyama_zoo", 45)
    linger(tl, 150)
    drive([(43.765, 142.42)], "asahikawa_hotel", 20)
    walk(tl, ["asahikawa_dinner"], 120)
    linger(tl, 80)
    walk(tl, ["asahikawa_hotel"], 120)

    d4 = day + timedelta(days=3)
    tl.stay(at(d4, 10, 0))
    drive([(43.72, 142.40)], "asahikawa_airport", 40)
    tl.stay(at(d4, 13, 30))
    fly(tl, [(42.0, 141.5), (40.0, 141.0), (37.5, 140.4)], "haneda", 105)
    linger(tl, 25)
    haneda_home(tl)


def okinawa(tl: Timeline, day: date) -> None:
    """Silver Week: Naha by monorail, a hop to Ishigaki, a ferry and bikes on Taketomi,
    a glass-bottom boat that comes back where it started."""
    tl.stay(at(day, 6, 30))
    to_haneda(tl)
    tl.stay(at(day, 9, 30))
    fly(tl, [(33.8, 136.0), (30.8, 131.8), (27.9, 128.6)], "naha_airport", 165)
    linger(tl, 20)
    tl.move(["akamine", "asahibashi", "kenchomae"], 15, "IN_TRAIN", 2)
    walk(tl, ["naha_hotel"], 120)
    linger(tl, 30)
    walk(tl, ["kokusai_mid"], 100)
    linger(tl, 40)
    walk(tl, ["makishi_market"], 80)
    linger(tl, 60)
    walk(tl, ["tsuboya"], 80)
    linger(tl, 40)
    walk(tl, ["naha_hotel"], 120)

    d2 = day + timedelta(days=1)
    tl.stay(at(d2, 9, 0))
    walk(tl, ["kenchomae"], 120)
    tl.move(via((26.2170, 127.6960), (26.2230, 127.7100)) + ["shuri_stn"], 18, "IN_TRAIN", 2)
    walk(tl, ["shuri_castle"], 100)
    linger(tl, 120)
    walk(tl, ["shuri_stn"], 100)
    tl.move(via((26.2230, 127.7100), (26.2170, 127.6960)) + ["asahibashi", "akamine", "naha_airport"],
            30, "IN_TRAIN", 3)
    tl.stay(at(d2, 14, 30))
    fly(tl, [(25.6, 126.5), (24.9, 125.3)], "ishigaki_airport", 60)
    linger(tl, 20)
    tl.move(via((24.37, 124.22), (24.35, 124.18)) + ["ishigaki_port"], 40, "IN_BUS", 3)
    walk(tl, ["ishigaki_hotel"], 100)
    linger(tl, 40)
    walk(tl, ["ishigaki_market"], 80)
    linger(tl, 80)
    walk(tl, ["ishigaki_hotel"], 80)

    d3 = day + timedelta(days=2)
    tl.stay(at(d3, 9, 0))
    walk(tl, ["ishigaki_port"], 100)
    linger(tl, 15)
    tl.move(via((24.3370, 124.1250)) + ["taketomi_port"], 15, "IN_FERRY", 1)
    walk(tl, ["taketomi_bikes"], 150)
    linger(tl, 10)
    cycle(tl, ["taketomi_village"], 70)
    linger(tl, 40)
    cycle(tl, ["kondoi"], 120)
    linger(tl, 90)
    cycle(tl, ["kaiji"], 120)
    linger(tl, 40)
    cycle(tl, ["taketomi_village"], 90)
    linger(tl, 50)
    cycle(tl, ["taketomi_bikes"], 70)
    walk(tl, ["taketomi_port"], 150)
    linger(tl, 15)
    tl.move(via((24.3370, 124.1250)) + ["ishigaki_port"], 15, "IN_FERRY", 1)
    walk(tl, ["ishigaki_hotel"], 100)

    d4 = day + timedelta(days=3)
    tl.stay(at(d4, 9, 0))
    tl.move(via((24.38, 124.15), (24.42, 124.13)) + ["kabira"], 40, "IN_PASSENGER_VEHICLE", 3)
    linger(tl, 20)
    tl.move(via((24.4600, 124.1420), (24.4620, 124.1380), (24.4590, 124.1400)) + ["kabira"],
            30, "IN_FERRY", 2)  # glass-bottom boat: out and back to the same pier
    linger(tl, 40)
    tl.move(via((24.46, 124.18)) + ["tamatorizaki"], 35, "IN_PASSENGER_VEHICLE", 3)
    linger(tl, 30)
    tl.move(via((24.53, 124.26)) + ["hirakubo"], 45, "IN_PASSENGER_VEHICLE", 3)
    linger(tl, 40)
    tl.move(via((24.53, 124.26), (24.42, 124.22), (24.37, 124.18)) + ["ishigaki_hotel"],
            70, "IN_PASSENGER_VEHICLE", 3)

    d5 = day + timedelta(days=4)
    tl.stay(at(d5, 10, 0))
    tl.move(via((24.35, 124.18), (24.37, 124.22)) + ["ishigaki_airport"], 40, "IN_BUS", 3)
    tl.stay(at(d5, 13, 0))
    fly(tl, [(25.8, 127.5), (28.6, 131.0), (32.0, 135.0), (34.6, 138.6)], "haneda", 180)
    linger(tl, 30)
    haneda_home(tl)


def nikko(tl: Timeline, day: date) -> None:
    """Sat-Sun with travel modes Google gets wrong: a station change recorded as train,
    a short walk recorded as a car, the bus up the Irohazaka hairpins recorded as walking
    (slow traffic), and a walk with no type at all."""
    tl.stay(at(day, 7, 0))
    walk(tl, ["shimokita_stn"])
    tl.move(["yoyogi_uehara"], 4, "IN_TRAIN", 2)
    tl.move(["omotesando", "otemachi", "nishi_nippori", "kita_senju"], 38, "IN_SUBWAY", 3)
    tl.move(["kita_senju_tobu"], 6, "IN_TRAIN", 1)            # wrong: a walk to the Tobu platform
    linger(tl, 12)
    tl.move(["kasukabe", "tobu_dobutsu", "shin_tochigi", "shin_kanuma", "shimo_imaichi", "tobu_nikko"],
            110, "IN_TRAIN", 5)
    walk(tl, ["shinkyo"], 150)
    linger(tl, 20)
    walk(tl, ["toshogu"], 120)
    linger(tl, 100)
    tl.move(via((36.7588, 139.5965)) + ["futarasan"], 10, "IN_PASSENGER_VEHICLE", 1)  # wrong: on foot
    linger(tl, 30)
    walk(tl, ["nikko_bus"], 150)
    linger(tl, 10)
    up = [(36.7470, 139.5800), (36.7420, 139.5600)] + zigzag((36.7420, 139.5600), (36.7350, 139.5200), 10, 350)
    tl.move(via(*up) + ["chuzenji_bus"], 50, "WALKING", 2)  # wrong: the bus in slow traffic
    walk(tl, ["kegon"], 80)
    linger(tl, 40)
    walk(tl, ["chuzenji_ryokan"], 150, "UNKNOWN_ACTIVITY_TYPE")

    d2 = day + timedelta(days=1)
    tl.stay(at(d2, 8, 30))
    tl.move(via((36.7500, 139.4850)) + ["ryuzu"], 15, "IN_BUS", 2)
    linger(tl, 20)
    marsh = [(36.7700, 139.4800), (36.7780, 139.4650), (36.7830, 139.4500), (36.7900, 139.4380)]
    trail: List[LatLng] = []
    prev = P["ryuzu"]
    for p in marsh + [P["yudaki"]]:
        trail += zigzag(prev, p, 3, 60) + [p]
        prev = p
    go(tl, via(*trail[:-1]) + ["yudaki"], "HIKING", 2.8, 1)
    linger(tl, 30)
    walk(tl, ["yumoto_bus"], 150)
    linger(tl, 15)
    down = [(36.7700, 139.4700), (36.7389, 139.5017)] + zigzag((36.7350, 139.5200), (36.7420, 139.5600), 10, 350)
    tl.move(via(*down, (36.7470, 139.5800)) + ["tobu_nikko"], 80, "IN_BUS", 3)
    walk(tl, ["nikko_lunch"], 80)
    linger(tl, 60)
    walk(tl, ["tobu_nikko"], 80)
    tl.move(["shimo_imaichi", "shin_kanuma", "shin_tochigi", "tobu_dobutsu", "kasukabe", "kita_senju_tobu"],
            110, "IN_TRAIN", 5)
    walk(tl, ["kita_senju"], 60)
    tl.move(["nishi_nippori", "otemachi", "omotesando", "yoyogi_uehara"], 38, "IN_SUBWAY", 3)
    tl.move(["shimokita_stn"], 4, "IN_TRAIN", 2)
    walk(tl, ["home"])


# ---- the year -------------------------------------------------------------------
Plan = Callable[[Timeline, date], None]
TRIPS: Dict[date, Tuple[Plan, int, Dict]] = {  # start date -> (plan, days, expected)
    date(2026, 1, 17): (kanazawa, 2, {"label": "Kanazawa weekend", "kind": "overnight", "recurring": False,
                                      "look_for": "a train arc, then a dense web of walks between stops"}),
    date(2026, 3, 14): (takao, 1, {"label": "Hike on Mt Takao", "kind": "day_trip", "recurring": False,
                                   "look_for": "switchbacks on foot (HIKING), a short cable-car arc"}),
    date(2026, 4, 29): (seoul, 5, {"label": "Seoul in Golden Week", "kind": "overnight", "recurring": False,
                                   "look_for": "subway changes joined into one arc, a bike ride along the river, "
                                               "a taxi; times shown as UTC+8 by the place-local rule"}),
    date(2026, 7, 18): (hokkaido, 4, {"label": "Hokkaido road trip", "kind": "overnight", "recurring": False,
                                      "look_for": "long car arcs between short walks"}),
    date(2026, 9, 19): (okinawa, 5, {"label": "Okinawa and Ishigaki", "kind": "overnight", "recurring": False,
                                     "look_for": "monorail, three flights, ferries, a bike loop on Taketomi; "
                                                 "the glass-bottom boat comes back to its pier, so no arc"}),
    date(2026, 11, 7): (nikko, 2, {"label": "Nikko in autumn", "kind": "overnight", "recurring": False,
                                   "look_for": "Google's wrong modes: the Irohazaka bus drawn as a walk, "
                                               "a short walk drawn as a car arc, a station change inside the train"}),
}
HOLIDAYS = {date(2026, 1, d) for d in (1, 2, 3, 12)} | {
    date(2026, 2, 11), date(2026, 2, 23), date(2026, 3, 20), date(2026, 4, 29), date(2026, 5, 4),
    date(2026, 5, 5), date(2026, 5, 6), date(2026, 7, 20), date(2026, 8, 11), date(2026, 9, 21),
    date(2026, 9, 22), date(2026, 9, 23), date(2026, 10, 12), date(2026, 11, 3), date(2026, 11, 23),
    date(2026, 12, 29), date(2026, 12, 30), date(2026, 12, 31),
}


def build() -> Tuple[Dict, Dict]:
    rng = random.Random(SEED)
    tl = Timeline(rng)
    tl.t = at(date(YEAR, 1, 1), 0, 0)
    expected = []
    day = date(YEAR, 1, 1)
    while day <= date(YEAR, 12, 31):
        if day in TRIPS:
            plan, days, info = TRIPS[day]
            plan(tl, day)
            last = day + timedelta(days=days - 1)
            expected.append(dict(info, start=day.isoformat(), end=last.isoformat()))
            day = last + timedelta(days=1)
            continue
        if day.weekday() == 5:
            saturday(tl, day)
        elif day.weekday() == 6 or day in HOLIDAYS:
            sunday(tl, day)
        else:
            workday(tl, day)
        if rng.random() < 0.25:
            tl.night_signals(day)
        day += timedelta(days=1)
    tl.stay(at(date(YEAR + 1, 1, 1), 0, 0))

    timeline = {
        "semanticSegments": tl.segments,
        "rawSignals": tl.raw_signals,
        "userLocationProfile": {"frequentPlaces": [
            {"placeId": place_id("home"), "placeLocation": fmt_latlng(P["home"]), "label": "HOME"},
            {"placeId": place_id("office"), "placeLocation": fmt_latlng(P["office"]), "label": "WORK"},
        ]},
    }
    answer = {
        "about": ("Expected result of finding trips in sample_2026_device_timeline.json "
                  "(docs/design/trip-import.md). Dates are local calendar dates. 'look_for' says "
                  "what each trip is there to show on the map."),
        "home": {"lat": PROFILE_HOME[0], "lng": PROFILE_HOME[1], "source": "Stratum profile of u_an"},
        "trips": sorted(expected, key=lambda e: e["start"]),
        "not_trips": [
            {"label": "Weekday commute Shimokitazawa - Shibuya and the gym in Sangenjaya", "why": "routine"},
            {"label": "Saturdays in Kichijoji, Sundays in Shinjuku", "why": "within 30 km of home"},
        ],
        "noise": {"gps_spikes": tl.spikes, "flights": 7},
    }
    return timeline, answer


def main() -> None:
    timeline, answer = build()
    TIMELINE_FILE.write_bytes(json.dumps(timeline, ensure_ascii=False, indent=1).encode("utf-8") + b"\n")
    EXPECTED_FILE.write_bytes(json.dumps(answer, ensure_ascii=False, indent=1).encode("utf-8") + b"\n")
    print("segments %d, raw signals %d, gps spikes %d, trips %d, %.1f MB" % (
        len(timeline["semanticSegments"]), len(timeline["rawSignals"]), answer["noise"]["gps_spikes"],
        len(answer["trips"]), TIMELINE_FILE.stat().st_size / 1e6))


if __name__ == "__main__":
    main()
