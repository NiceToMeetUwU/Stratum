"""Generate a year of An's life as an Android on-device Timeline export.

Test data for finding trips in a whole history (docs/design/trip-import.md). Writes:
  samples/google-timeline/sample_year_device_timeline.json   google_device format
  samples/google-timeline/sample_year_expected_trips.json    what a trip finder should report

Deterministic: a fixed random seed. Places are real landmarks or made-up spots
next to them. Times carry the local offset (+09:00 Japan, +08:00 Taiwan).
The story follows ARCHITECTURE §6 (An lives in Shimokitazawa; Kyoto with Mika on
Oct 25-27 2025 without Fushimi; Onomichi in August 2025; Jay lives in Taipei).

Usage: python scripts/gen_sample_year.py
"""
import hashlib
import json
import math
import random
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple, Union

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "samples" / "google-timeline"
TIMELINE_FILE = OUT_DIR / "sample_year_device_timeline.json"
EXPECTED_FILE = OUT_DIR / "sample_year_expected_trips.json"

SEED = 2025
YEAR = 2025
JST = timezone(timedelta(hours=9))
TPE = timezone(timedelta(hours=8))
SPIKE_RATE = 0.03          # share of ground moves that get one GPS spike
PATH_JITTER_DEG = 0.00012  # about 13 m of GPS noise on path samples

LatLng = Tuple[float, float]

# ---- places --------------------------------------------------------------------
P: Dict[str, LatLng] = {
    # Tokyo routine
    "home": (35.6620, 139.6672),
    "shimokita_stn": (35.6614, 139.6680),
    "ikenoue": (35.6614, 139.6735),
    "komaba": (35.6588, 139.6845),
    "shinsen": (35.6574, 139.6936),
    "shibuya_stn": (35.6580, 139.7016),
    "office": (35.6595, 139.7040),
    "lunch": (35.6610, 139.6990),
    "ikejiri": (35.6505, 139.6845),
    "sangenjaya": (35.6436, 139.6699),
    "gym": (35.6440, 139.6712),
    "home_walk_mid": (35.6530, 139.6690),
    "supermarket": (35.6631, 139.6655),
    "cafe_shimokita": (35.6605, 139.6668),
    "meidaimae": (35.6686, 139.6503),
    "kugayama": (35.6855, 139.5996),
    "kichijoji_stn": (35.7030, 139.5795),
    "inokashira_park": (35.6997, 139.5733),
    "kichijoji_cafe": (35.7040, 139.5790),
    "shinjuku": (35.6896, 139.7006),
    "yoyogi_uehara": (35.6697, 139.6789),
    # Tokyo transport
    "ebisu": (35.6467, 139.7101),
    "meguro": (35.6339, 139.7157),
    "gotanda": (35.6262, 139.7235),
    "shinagawa": (35.6285, 139.7387),
    "tokyo_stn": (35.6812, 139.7671),
    "kamata": (35.5605, 139.7238),
    "haneda": (35.5440, 139.7690),
    "setagaya_ic": (35.6270, 139.6180),
    "yokohama_aoba": (35.5340, 139.5230),
    "ebina_sa": (35.4430, 139.3940),
    "shin_yokohama": (35.5075, 139.6176),
    "shizuoka": (34.9715, 138.3889),
    "hamamatsu": (34.7038, 137.7350),
    "nagoya": (35.1709, 136.8815),
    "kyoto_stn": (34.9858, 135.7588),
    "shin_osaka": (34.7335, 135.5002),
    "shin_kobe": (34.7066, 135.1955),
    "himeji": (34.8270, 134.6906),
    "okayama": (34.6660, 133.9177),
    "fukuyama": (34.4893, 133.3622),
    # Hakone
    "seijogakuen": (35.6403, 139.5995),
    "machida": (35.5420, 139.4455),
    "hon_atsugi": (35.4392, 139.3646),
    "odawara": (35.2564, 139.1552),
    "hakone_yumoto": (35.2325, 139.1056),
    "yumoto_soba": (35.2330, 139.1040),
    "gora": (35.2504, 139.0473),
    "owakudani": (35.2425, 139.0213),
    "gora_ryokan": (35.2490, 139.0490),
    "moto_hakone": (35.2030, 139.0250),
    "hakone_shrine": (35.2050, 139.0228),
    # Kamakura
    "yamato": (35.4692, 139.4614),
    "fujisawa": (35.3389, 139.4875),
    "enoshima": (35.3009, 139.4805),
    "shichirigahama": (35.3065, 139.5114),
    "hase": (35.3117, 139.5340),
    "hasedera": (35.3125, 139.5332),
    "kotokuin": (35.3167, 139.5357),
    "yuigahama": (35.3110, 139.5420),
    "komachi_dori": (35.3205, 139.5525),
    "hachimangu": (35.3260, 139.5563),
    "kamakura_stn": (35.3190, 139.5505),
    "ofuna": (35.3540, 139.5310),
    "totsuka": (35.4011, 139.5339),
    "yokohama": (35.4660, 139.6223),
    "musashi_kosugi": (35.5765, 139.6597),
    # Makuhari
    "shin_kiba": (35.6458, 139.8270),
    "maihama": (35.6365, 139.8838),
    "kaihin_makuhari": (35.6487, 140.0415),
    "makuhari_messe": (35.6480, 140.0350),
    # Osaka
    "umeda_stn": (34.7025, 135.4959),
    "client_office": (34.7040, 135.4975),
    "osaka_izakaya": (34.7050, 135.4990),
    "osaka_hotel": (34.7006, 135.4980),
    # Onomichi
    "onomichi_stn": (34.4040, 133.1935),
    "onomichi_guesthouse": (34.4085, 133.2010),
    "onomichi_ramen": (34.4088, 133.2000),
    "onomichi_ferry": (34.4060, 133.2000),
    "mukaishima_pier": (34.3985, 133.2000),
    "mukaishima_cafe": (34.3920, 133.2040),
    "innoshima": (34.3260, 133.1820),
    "setoda": (34.3070, 133.0920),
    "kosanji": (34.3050, 133.0870),
    "hondori": (34.4075, 133.1990),
    "senkoji_park": (34.4110, 133.2050),
    "senkoji": (34.4093, 133.2040),
    "cat_alley": (34.4100, 133.2030),
    "slope_books": (34.4092, 133.2025),
    # Kyoto
    "shijo": (35.0037, 135.7597),
    "marutamachi": (35.0172, 135.7597),
    "imadegawa": (35.0294, 135.7594),
    "mika_home": (35.0300, 135.7720),
    "demachi_futaba": (35.0301, 135.7690),
    "kamo_turtles": (35.0303, 135.7715),
    "kamo_coffee": (35.0315, 135.7730),
    "demachi_dinner": (35.0290, 135.7700),
    "kyoto_guesthouse": (35.0312, 135.7695),
    "imadegawa_horikawa": (35.0300, 135.7510),
    "nishijin_lanes": (35.0329, 135.7468),
    "nishijin_teahouse": (35.0335, 135.7475),
    "kitano_tenmangu": (35.0312, 135.7351),
    "imamiya": (35.0436, 135.7432),
    # Taipei
    "air_1": (34.0000, 136.5000),
    "air_2": (31.5000, 131.5000),
    "air_3": (28.5000, 127.5000),
    "air_4": (26.0000, 123.5000),
    "songshan_airport": (25.0697, 121.5520),
    "zhongxiao_fuxing": (25.0416, 121.5437),
    "jay_home": (25.0260, 121.5430),
    "yongkang": (25.0330, 121.5297),
    "taipei_hotel": (25.0335, 121.5400),
    "taipei_101": (25.0340, 121.5645),
    "elephant_mountain": (25.0273, 121.5760),
    "raohe": (25.0510, 121.5775),
    "jiufen": (25.1092, 121.8448),
}
SEMANTIC = {"home": "HOME", "office": "WORK"}
PROFILE_HOME = (35.6618, 139.6675)  # An's Stratum profile home (users seed)

Stop = Union[str, LatLng]


def haversine_m(a: LatLng, b: LatLng) -> float:
    lat1, lng1, lat2, lng2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = (math.sin((lat2 - lat1) / 2) ** 2
         + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2)
    return 2 * 6371000 * math.asin(math.sqrt(h))


def tz_for(lng: float) -> timezone:
    return TPE if lng < 123.0 else JST


def fmt_time(when: datetime, lng: float) -> str:
    return when.astimezone(tz_for(lng)).isoformat(timespec="milliseconds")


def fmt_latlng(p: LatLng) -> str:
    return "%.7f°, %.7f°" % p


def place_id(key: str) -> str:
    return "ChIJ" + hashlib.md5(("stratum-sample:" + key).encode()).hexdigest()[:23]


# ---- timeline builder ------------------------------------------------------------
class Timeline:
    """Appends Android semanticSegments while walking through An's year."""

    def __init__(self, rng: random.Random) -> None:
        self.rng = rng
        self.segments: List[Dict] = []
        self.raw_signals: List[Dict] = []
        self.t: Optional[datetime] = None
        self.here = "home"
        self.spikes = 0

    def _offsets(self, start: datetime, end: datetime, a: LatLng, b: LatLng) -> Dict:
        return {
            "startTime": fmt_time(start, a[1]),
            "endTime": fmt_time(end, b[1]),
            "startTimeTimezoneUtcOffsetMinutes": int(tz_for(a[1]).utcoffset(None).total_seconds() // 60),
            "endTimeTimezoneUtcOffsetMinutes": int(tz_for(b[1]).utcoffset(None).total_seconds() // 60),
        }

    def stay(self, until: datetime) -> None:
        """Stay at the current place until `until` (one visit segment)."""
        if self.t is None:
            self.t = until
            return
        if until <= self.t:  # already later than planned: no visit, keep the clock
            return
        where = P[self.here]
        seg = self._offsets(self.t, until, where, where)
        seg["visit"] = {
            "hierarchyLevel": 0,
            "probability": round(self.rng.uniform(0.7, 0.98), 6),
            "topCandidate": {
                "placeId": place_id(self.here),
                "semanticType": SEMANTIC.get(self.here, "UNKNOWN"),
                "probability": round(self.rng.uniform(0.5, 0.95), 6),
                "placeLocation": {"latLng": fmt_latlng(where)},
            },
        }
        self.segments.append(seg)
        self.t = until

    def move(self, stops: Sequence[str], minutes: float, mode: str, step_min: float = 3,
             spikes: bool = True) -> None:
        """Travel from the current place through `stops` (the last one is the destination)."""
        coords = [P[self.here]] + [P[s] for s in stops]
        start = self.t
        end = start + timedelta(minutes=minutes)
        legs = [haversine_m(coords[i - 1], coords[i]) for i in range(1, len(coords))]
        total = sum(legs) or 1.0
        seg = self._offsets(start, end, coords[0], coords[-1])
        seg["activity"] = {
            "start": {"latLng": fmt_latlng(coords[0])},
            "end": {"latLng": fmt_latlng(coords[-1])},
            "distanceMeters": round(total, 1),
            "probability": round(self.rng.uniform(0.8, 0.99), 6),
            "topCandidate": {"type": mode, "probability": round(self.rng.uniform(0.6, 0.95), 6)},
        }
        self.segments.append(seg)

        n = max(2, int(minutes / step_min) + 1)
        path = []
        for i in range(n):
            frac = i / (n - 1)
            lat, lng = _along(coords, legs, total, frac)
            if 0 < i < n - 1 and mode != "FLYING":
                lat += self.rng.uniform(-PATH_JITTER_DEG, PATH_JITTER_DEG)
                lng += self.rng.uniform(-PATH_JITTER_DEG, PATH_JITTER_DEG)
            path.append([lat, lng, start + (end - start) * frac])
        if spikes and mode != "FLYING" and n >= 4 and self.rng.random() < SPIKE_RATE:
            i = self.rng.randrange(1, n - 1)
            angle = self.rng.uniform(0, 2 * math.pi)
            dist = self.rng.uniform(0.4, 1.2)
            path[i][0] += dist * math.sin(angle)
            path[i][1] += dist * math.cos(angle)
            self.spikes += 1
        tpath = self._offsets(start, end, coords[0], coords[-1])
        del tpath["startTimeTimezoneUtcOffsetMinutes"], tpath["endTimeTimezoneUtcOffsetMinutes"]
        tpath["timelinePath"] = [
            {"point": fmt_latlng((lat, lng)), "time": fmt_time(when, lng)} for lat, lng, when in path
        ]
        self.segments.append(tpath)
        self.t = end
        self.here = stops[-1]

    def gap(self, until: datetime, resume_at: str) -> None:
        """No data until `until` (phone off / location off); then we are at `resume_at`."""
        self.t = until
        self.here = resume_at

    def night_signals(self, night_of: date) -> None:
        """A few raw Wi-Fi positions at home during the night (jitter of tens of metres)."""
        for _ in range(self.rng.randint(2, 3)):
            when = at(night_of + timedelta(days=1), self.rng.randint(1, 4), self.rng.randint(0, 59))
            lat = P["home"][0] + self.rng.uniform(-0.0004, 0.0004)
            lng = P["home"][1] + self.rng.uniform(-0.0004, 0.0004)
            self.raw_signals.append({"position": {
                "LatLng": fmt_latlng((lat, lng)),
                "accuracyMeters": self.rng.randint(12, 60),
                "altitudeMeters": 38.0,
                "source": "WIFI",
                "timestamp": fmt_time(when, lng),
                "speedMetersPerSecond": 0.0,
            }})


def _along(coords: List[LatLng], legs: List[float], total: float, frac: float) -> LatLng:
    target = frac * total
    for i, leg in enumerate(legs):
        if target <= leg or i == len(legs) - 1:
            f = 0.0 if leg == 0 else min(1.0, target / leg)
            a, b = coords[i], coords[i + 1]
            return a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f
        target -= leg
    return coords[-1]


def at(day: date, hour: int, minute: int = 0, tz: timezone = JST) -> datetime:
    return datetime.combine(day, time(hour, minute), tzinfo=tz)


def jitter(rng: random.Random, when: datetime, minutes: int) -> datetime:
    return when + timedelta(minutes=rng.randint(-minutes, minutes))


# ---- everyday plans ------------------------------------------------------------------
INOKASHIRA_TO_SHIBUYA = ["ikenoue", "komaba", "shinsen", "shibuya_stn"]
INOKASHIRA_TO_SHIMOKITA = ["shinsen", "komaba", "ikenoue", "shimokita_stn"]
YAMANOTE_TO_SHINAGAWA = ["ebisu", "meguro", "gotanda", "shinagawa"]
YAMANOTE_TO_SHIBUYA = ["gotanda", "meguro", "ebisu", "shibuya_stn"]
TOKAIDO_WEST = ["shin_yokohama", "shizuoka", "hamamatsu", "nagoya", "kyoto_stn", "shin_osaka"]


def home_to_shibuya(tl: Timeline) -> None:
    tl.move(["shimokita_stn"], 6, "WALKING", 2)
    tl.move(INOKASHIRA_TO_SHIBUYA, 9, "IN_TRAIN", 3)


def shibuya_to_home(tl: Timeline) -> None:
    tl.move(INOKASHIRA_TO_SHIMOKITA, 9, "IN_TRAIN", 3)
    tl.move(["home"], 6, "WALKING", 2)


def workday(tl: Timeline, day: date) -> None:
    rng = tl.rng
    tl.stay(jitter(rng, at(day, 8, 20), 12))
    home_to_shibuya(tl)
    tl.move(["office"], 7, "WALKING", 2)
    if rng.random() < 0.6:
        tl.stay(jitter(rng, at(day, 12, 5), 5))
        tl.move(["lunch"], 6, "WALKING", 2)
        tl.stay(jitter(rng, at(day, 12, 50), 5))
        tl.move(["office"], 6, "WALKING", 2)
    tl.stay(at(day, 18, 20) + timedelta(minutes=rng.randint(0, 80)))
    tl.move(["shibuya_stn"], 7, "WALKING", 2)
    if day.weekday() in (1, 3) and rng.random() < 0.85:  # gym on Tuesdays and Thursdays
        tl.move(["ikejiri", "sangenjaya"], 6, "IN_SUBWAY", 2)
        tl.move(["gym"], 4, "WALKING", 2)
        tl.stay(tl.t + timedelta(minutes=rng.randint(65, 90)))
        tl.move(["home_walk_mid", "home"], 28, "WALKING", 3)
    else:
        shibuya_to_home(tl)


def saturday(tl: Timeline, day: date) -> None:
    rng = tl.rng
    tl.stay(at(day, 10, 30) + timedelta(minutes=rng.randint(0, 60)))
    if rng.random() < 0.45:  # Kichijoji: park and a cafe
        tl.move(["shimokita_stn"], 6, "WALKING", 2)
        tl.move(["meidaimae", "kugayama", "kichijoji_stn"], 16, "IN_TRAIN", 3)
        tl.move(["inokashira_park"], 10, "WALKING", 2)
        tl.stay(tl.t + timedelta(minutes=rng.randint(60, 110)))
        tl.move(["kichijoji_cafe"], 12, "WALKING", 2)
        tl.stay(tl.t + timedelta(minutes=rng.randint(50, 90)))
        tl.move(["kichijoji_stn"], 6, "WALKING", 2)
        tl.move(["kugayama", "meidaimae", "shimokita_stn"], 16, "IN_TRAIN", 3)
        tl.move(["home"], 6, "WALKING", 2)
    else:
        tl.move(["cafe_shimokita"], 5, "WALKING", 2)
        tl.stay(tl.t + timedelta(minutes=rng.randint(60, 120)))
        tl.move(["supermarket"], 8, "WALKING", 2)
        tl.stay(tl.t + timedelta(minutes=rng.randint(20, 40)))
        tl.move(["home"], 5, "WALKING", 2)


def sunday(tl: Timeline, day: date) -> None:
    rng = tl.rng
    tl.stay(at(day, 11, 0) + timedelta(minutes=rng.randint(0, 60)))
    if rng.random() < 0.25:  # shopping in Shinjuku
        tl.move(["shimokita_stn"], 6, "WALKING", 2)
        tl.move(["yoyogi_uehara", "shinjuku"], 9, "IN_TRAIN", 3)
        tl.stay(tl.t + timedelta(minutes=rng.randint(120, 200)))
        tl.move(["yoyogi_uehara", "shimokita_stn"], 9, "IN_TRAIN", 3)
        tl.move(["home"], 6, "WALKING", 2)
    else:
        tl.move(["supermarket"], 5, "WALKING", 2)
        tl.stay(tl.t + timedelta(minutes=rng.randint(25, 45)))
        tl.move(["home"], 5, "WALKING", 2)


# ---- trips ----------------------------------------------------------------------
def hakone(tl: Timeline, day: date) -> None:
    """Sat-Sun onsen weekend: Odakyu to Hakone-Yumoto, a night in Gora."""
    tl.stay(at(day, 9, 0))
    tl.move(["shimokita_stn"], 6, "WALKING", 2)
    tl.move(["seijogakuen", "machida", "hon_atsugi", "odawara", "hakone_yumoto"], 95, "IN_TRAIN", 5)
    tl.move(["yumoto_soba"], 4, "WALKING", 2)
    tl.stay(at(day, 12, 0))
    tl.move(["gora"], 50, "IN_TRAIN", 5)
    tl.move(["owakudani"], 30, "IN_TRAM", 5)
    tl.stay(at(day, 14, 30))
    tl.move(["gora"], 30, "IN_TRAM", 5)
    tl.move(["gora_ryokan"], 8, "WALKING", 2)
    nxt = day + timedelta(days=1)
    tl.stay(at(nxt, 10, 0))
    tl.move(["moto_hakone"], 40, "IN_BUS", 5)
    tl.move(["hakone_shrine"], 8, "WALKING", 2)
    tl.stay(at(nxt, 12, 0))
    tl.move(["moto_hakone", "hakone_yumoto"], 45, "IN_BUS", 5)
    tl.move(["odawara", "hon_atsugi", "machida", "seijogakuen", "shimokita_stn"], 95, "IN_TRAIN", 5)
    tl.move(["home"], 6, "WALKING", 2)


def osaka(tl: Timeline, day: date) -> None:
    """Thu-Fri business trip: Shinkansen from Shinagawa, a night in Umeda."""
    rng = tl.rng
    tl.stay(at(day, 6, 40))
    home_to_shibuya(tl)
    tl.move(YAMANOTE_TO_SHINAGAWA, 14, "IN_TRAIN", 3)
    tl.stay(at(day, 7, 20))
    tl.move(TOKAIDO_WEST, 145, "IN_TRAIN", 6)
    tl.move(["umeda_stn"], 12, "IN_SUBWAY", 3)
    tl.move(["client_office"], 6, "WALKING", 2)
    tl.stay(at(day, 18, 30) + timedelta(minutes=rng.randint(0, 40)))
    tl.move(["osaka_izakaya"], 5, "WALKING", 2)
    tl.stay(tl.t + timedelta(minutes=rng.randint(90, 140)))
    tl.move(["osaka_hotel"], 8, "WALKING", 2)
    nxt = day + timedelta(days=1)
    tl.stay(at(nxt, 8, 30))
    tl.move(["client_office"], 8, "WALKING", 2)
    tl.stay(at(nxt, 15, 0))
    tl.move(["umeda_stn"], 6, "WALKING", 2)
    tl.move(["shin_osaka"], 12, "IN_SUBWAY", 3)
    tl.move(list(reversed(TOKAIDO_WEST[:-1])) + ["shinagawa"], 145, "IN_TRAIN", 6)
    tl.move(YAMANOTE_TO_SHIBUYA, 14, "IN_TRAIN", 3)
    shibuya_to_home(tl)


def ebina_drive(tl: Timeline, day: date) -> None:
    """Not a trip: drop a friend at Ebina service area, about 35 min beyond 30 km."""
    tl.stay(at(day, 13, 0))
    tl.move(["setagaya_ic", "yokohama_aoba", "ebina_sa"], 50, "IN_PASSENGER_VEHICLE", 4)
    tl.stay(tl.t + timedelta(minutes=25))
    tl.move(["yokohama_aoba", "setagaya_ic", "home"], 50, "IN_PASSENGER_VEHICLE", 4)


def kamakura(tl: Timeline, day: date) -> None:
    """Saturday day trip: Odakyu and the Enoden there, JR back."""
    tl.stay(at(day, 8, 30))
    tl.move(["shimokita_stn"], 6, "WALKING", 2)
    tl.move(["seijogakuen", "machida", "yamato", "fujisawa"], 70, "IN_TRAIN", 5)
    tl.move(["enoshima", "shichirigahama", "hase"], 35, "IN_TRAIN", 4)
    tl.move(["hasedera"], 8, "WALKING", 2)
    tl.stay(at(day, 11, 15))
    tl.move(["kotokuin"], 12, "WALKING", 2)
    tl.stay(at(day, 12, 15))
    tl.move(["yuigahama"], 15, "WALKING", 2)
    tl.stay(at(day, 14, 0))
    tl.move(["komachi_dori"], 25, "WALKING", 3)
    tl.stay(at(day, 15, 30))
    tl.move(["hachimangu"], 10, "WALKING", 2)
    tl.stay(at(day, 16, 45))
    tl.move(["kamakura_stn"], 15, "WALKING", 2)
    tl.move(["ofuna", "totsuka", "yokohama", "musashi_kosugi", "shibuya_stn"], 60, "IN_TRAIN", 5)
    shibuya_to_home(tl)


def makuhari(tl: Timeline, day: date) -> None:
    """Saturday evening concert at Makuhari Messe (about 33 km): a short day trip."""
    tl.stay(at(day, 15, 30))
    home_to_shibuya(tl)
    tl.move(["tokyo_stn"], 30, "IN_TRAIN", 4)
    tl.move(["shin_kiba", "maihama", "kaihin_makuhari"], 35, "IN_TRAIN", 4)
    tl.move(["makuhari_messe"], 10, "WALKING", 2)
    tl.stay(at(day, 21, 0))
    tl.move(["kaihin_makuhari"], 12, "WALKING", 2)
    tl.move(["maihama", "shin_kiba", "tokyo_stn"], 35, "IN_TRAIN", 4)
    tl.move(["shibuya_stn"], 30, "IN_TRAIN", 4)
    shibuya_to_home(tl)


def onomichi(tl: Timeline, day: date) -> None:
    """Sun-Wed: Shinkansen to Fukuyama, Shimanami cycling, the Senkoji walk."""
    tl.stay(at(day, 7, 0))
    home_to_shibuya(tl)
    tl.move(YAMANOTE_TO_SHINAGAWA, 14, "IN_TRAIN", 3)
    tl.move(TOKAIDO_WEST + ["shin_kobe", "himeji", "okayama", "fukuyama"], 220, "IN_TRAIN", 6)
    tl.move(["onomichi_stn"], 20, "IN_TRAIN", 4)
    tl.move(["onomichi_guesthouse"], 10, "WALKING", 2)
    tl.stay(at(day, 12, 10))
    tl.move(["onomichi_ramen"], 4, "WALKING", 2)
    tl.stay(at(day, 13, 10))
    tl.move(["onomichi_ferry"], 6, "WALKING", 2)
    tl.move(["mukaishima_pier"], 5, "IN_FERRY", 1)
    tl.move(["mukaishima_cafe"], 12, "WALKING", 2)
    tl.stay(at(day, 16, 30))
    tl.move(["mukaishima_pier"], 12, "WALKING", 2)
    tl.move(["onomichi_ferry"], 5, "IN_FERRY", 1)
    tl.move(["onomichi_guesthouse"], 8, "WALKING", 2)
    d2 = day + timedelta(days=1)
    tl.stay(at(d2, 8, 30))
    tl.move(["onomichi_ferry"], 8, "WALKING", 2)
    tl.move(["mukaishima_pier"], 5, "IN_FERRY", 1)
    tl.move(["innoshima", "setoda"], 170, "CYCLING", 5)
    tl.move(["kosanji"], 8, "WALKING", 2)
    tl.stay(at(d2, 14, 30))
    tl.move(["onomichi_ferry"], 40, "IN_FERRY", 5)
    tl.move(["onomichi_guesthouse"], 8, "WALKING", 2)
    d3 = day + timedelta(days=2)
    tl.stay(at(d3, 9, 30))
    tl.move(["hondori"], 6, "WALKING", 2)
    tl.stay(at(d3, 10, 30))
    tl.move(["senkoji_park"], 25, "WALKING", 3)
    tl.stay(at(d3, 11, 30))
    tl.move(["senkoji"], 8, "WALKING", 2)
    tl.stay(at(d3, 12, 15))
    tl.move(["cat_alley"], 8, "WALKING", 2)
    tl.stay(at(d3, 13, 0))
    tl.move(["slope_books"], 5, "WALKING", 2)
    tl.stay(at(d3, 14, 30))
    tl.move(["onomichi_guesthouse"], 10, "WALKING", 2)
    d4 = day + timedelta(days=3)
    tl.stay(at(d4, 9, 0))
    tl.move(["onomichi_stn"], 10, "WALKING", 2)
    tl.move(["fukuyama"], 20, "IN_TRAIN", 4)
    back = ["okayama", "himeji", "shin_kobe", "shin_osaka", "kyoto_stn", "nagoya", "hamamatsu",
            "shizuoka", "shin_yokohama", "shinagawa"]
    tl.move(back, 220, "IN_TRAIN", 6)
    tl.move(YAMANOTE_TO_SHIBUYA, 14, "IN_TRAIN", 3)
    shibuya_to_home(tl)


def kyoto(tl: Timeline, day: date) -> None:
    """Sat-Mon with Mika: Demachiyanagi and Nishijin, no Fushimi. The phone dies on
    the second afternoon and records nothing until the next morning."""
    tl.stay(at(day, 7, 0))
    home_to_shibuya(tl)
    tl.move(YAMANOTE_TO_SHINAGAWA, 14, "IN_TRAIN", 3)
    tl.move(TOKAIDO_WEST[:-1], 135, "IN_TRAIN", 6)
    tl.move(["shijo", "marutamachi", "imadegawa"], 12, "IN_SUBWAY", 3)
    tl.move(["mika_home"], 16, "WALKING", 2)
    tl.stay(at(day, 11, 30))
    tl.move(["demachi_futaba"], 6, "WALKING", 2)
    tl.stay(at(day, 12, 0))
    tl.move(["kamo_turtles"], 5, "WALKING", 2)
    tl.stay(at(day, 13, 30))
    tl.move(["kamo_coffee"], 6, "WALKING", 2)
    tl.stay(at(day, 15, 0))
    tl.move(["mika_home"], 6, "WALKING", 2)
    tl.stay(at(day, 18, 30))
    tl.move(["demachi_dinner"], 6, "WALKING", 2)
    tl.stay(at(day, 20, 30))
    tl.move(["kyoto_guesthouse"], 5, "WALKING", 2)
    d2 = day + timedelta(days=1)
    tl.stay(at(d2, 9, 0))
    tl.move(["imadegawa_horikawa"], 20, "IN_BUS", 3)
    tl.move(["nishijin_lanes"], 8, "WALKING", 2)
    tl.stay(at(d2, 10, 30))
    tl.move(["nishijin_teahouse"], 3, "WALKING", 1)
    tl.stay(at(d2, 11, 45))
    tl.move(["kitano_tenmangu"], 15, "WALKING", 2)
    tl.stay(at(d2, 13, 15))
    tl.move(["imamiya"], 20, "WALKING", 2)
    tl.stay(at(d2, 15, 0))
    tl.gap(at(day + timedelta(days=2), 9, 30), "kyoto_guesthouse")  # phone died
    d3 = day + timedelta(days=2)
    tl.stay(at(d3, 10, 0))
    tl.move(["imadegawa"], 12, "WALKING", 2)
    tl.move(["marutamachi", "shijo", "kyoto_stn"], 12, "IN_SUBWAY", 3)
    tl.stay(at(d3, 10, 45))
    tl.move(["nagoya", "hamamatsu", "shizuoka", "shin_yokohama", "shinagawa"], 135, "IN_TRAIN", 6)
    tl.move(YAMANOTE_TO_SHIBUYA, 14, "IN_TRAIN", 3)
    shibuya_to_home(tl)


def taipei(tl: Timeline, day: date) -> None:
    """Fri-Mon visiting Jay: Haneda to Songshan and back, Jiufen on Sunday."""
    tl.stay(at(day, 6, 0))
    home_to_shibuya(tl)
    tl.move(YAMANOTE_TO_SHINAGAWA, 14, "IN_TRAIN", 3)
    tl.move(["kamata", "haneda"], 22, "IN_TRAIN", 3)
    tl.stay(at(day, 8, 55))
    tl.move(["air_1", "air_2", "air_3", "air_4", "songshan_airport"], 220, "FLYING", 10)
    tl.stay(at(day, 12, 15, TPE))
    tl.move(["zhongxiao_fuxing", "jay_home"], 30, "IN_SUBWAY", 3)
    tl.stay(at(day, 16, 30, TPE))
    tl.move(["yongkang"], 18, "WALKING", 2)
    tl.stay(at(day, 19, 30, TPE))
    tl.move(["taipei_hotel"], 14, "WALKING", 2)
    d2 = day + timedelta(days=1)
    tl.stay(at(d2, 10, 0, TPE))
    tl.move(["taipei_101"], 25, "IN_SUBWAY", 3)
    tl.stay(at(d2, 12, 30, TPE))
    tl.move(["elephant_mountain"], 20, "WALKING", 2)
    tl.stay(at(d2, 15, 0, TPE))
    tl.move(["raohe"], 30, "IN_SUBWAY", 3)
    tl.stay(at(d2, 20, 0, TPE))
    tl.move(["taipei_hotel"], 30, "IN_SUBWAY", 3)
    d3 = day + timedelta(days=2)
    tl.stay(at(d3, 9, 30, TPE))
    tl.move(["jiufen"], 75, "IN_BUS", 5)
    tl.stay(at(d3, 15, 0, TPE))
    tl.move(["taipei_hotel"], 75, "IN_BUS", 5)
    d4 = day + timedelta(days=3)
    tl.stay(at(d4, 9, 30, TPE))
    tl.move(["jay_home"], 10, "IN_PASSENGER_VEHICLE", 3)
    tl.stay(at(d4, 10, 30, TPE))
    tl.move(["zhongxiao_fuxing", "songshan_airport"], 30, "IN_SUBWAY", 3)
    tl.stay(at(d4, 12, 10, TPE))
    tl.move(["air_4", "air_3", "air_2", "air_1", "haneda"], 190, "FLYING", 10)
    tl.stay(at(d4, 16, 45))
    tl.move(["kamata", "shinagawa"], 22, "IN_TRAIN", 3)
    tl.move(YAMANOTE_TO_SHIBUYA, 14, "IN_TRAIN", 3)
    shibuya_to_home(tl)


# ---- the year -------------------------------------------------------------------
def second_thursday(year: int, month: int) -> date:
    d = date(year, month, 1)
    first_thu = d + timedelta(days=(3 - d.weekday()) % 7)
    return first_thu + timedelta(days=7)


OSAKA_MONTHS = (2, 3, 4, 5, 6, 7, 9, 11)
TRIPS = {  # start date -> (plan, days, expected)
    date(2025, 2, 22): (hakone, 2, {"label": "Hakone onsen weekend", "kind": "overnight", "recurring": False}),
    date(2025, 5, 17): (kamakura, 1, {"label": "Kamakura day trip", "kind": "day_trip", "recurring": False}),
    date(2025, 6, 14): (makuhari, 1, {"label": "Concert at Makuhari Messe", "kind": "day_trip", "recurring": False,
                                      "note": "borderline: about 4.5 h beyond 30 km"}),
    date(2025, 8, 10): (onomichi, 4, {"label": "Onomichi and the Shimanami Kaido", "kind": "overnight",
                                      "recurring": False}),
    date(2025, 10, 25): (kyoto, 3, {"label": "Kyoto with Mika", "kind": "overnight", "recurring": False,
                                    "note": "no data from Oct 26 15:00 to Oct 27 09:30 (phone died)"}),
    date(2025, 12, 5): (taipei, 4, {"label": "Taipei with Jay", "kind": "overnight", "recurring": False,
                                    "note": "two flights: the in-air points should be dropped"}),
}
for _m in OSAKA_MONTHS:
    TRIPS[second_thursday(YEAR, _m)] = (osaka, 2, {"label": "Osaka business trip", "kind": "overnight",
                                                   "recurring": True})
NOT_TRIPS = {date(2025, 3, 30): ebina_drive}
HOLIDAYS = {date(2025, 1, d) for d in (1, 2, 3, 13)} | {
    date(2025, 2, 11), date(2025, 2, 24), date(2025, 3, 20), date(2025, 4, 29), date(2025, 5, 5),
    date(2025, 5, 6), date(2025, 7, 21), date(2025, 8, 11), date(2025, 8, 14), date(2025, 8, 15),
    date(2025, 9, 15), date(2025, 9, 23), date(2025, 10, 13), date(2025, 11, 3), date(2025, 11, 24),
    date(2025, 12, 29), date(2025, 12, 30), date(2025, 12, 31),
}


def build() -> Tuple[Dict, Dict]:
    rng = random.Random(SEED)
    tl = Timeline(rng)
    tl.t = at(date(YEAR, 1, 1), 0, 0)
    expected = []
    day = date(YEAR, 1, 1)
    end = date(YEAR, 12, 31)
    while day <= end:
        if day in TRIPS:
            plan, days, info = TRIPS[day]
            plan(tl, day)
            last = day + timedelta(days=days - 1)
            expected.append(dict(info, start=day.isoformat(), end=last.isoformat()))
            day = last + timedelta(days=1)
            continue
        if day in NOT_TRIPS:
            NOT_TRIPS[day](tl, day)
        elif day.weekday() == 5:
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
    expected.sort(key=lambda e: e["start"])
    answer = {
        "about": ("Expected result of finding trips in sample_year_device_timeline.json "
                  "(docs/design/trip-import.md). Dates are local calendar dates."),
        "home": {"lat": PROFILE_HOME[0], "lng": PROFILE_HOME[1], "source": "Stratum profile of u_an"},
        "trips": expected,
        "not_trips": [
            {"label": "Weekday commute Shimokitazawa - Shibuya and the gym in Sangenjaya", "why": "routine"},
            {"label": "Saturdays in Kichijoji, Sundays in Shinjuku", "why": "within 30 km of home"},
            {"label": "Drive to Ebina service area", "date": "2025-03-30",
             "why": "only about 35 minutes beyond 30 km"},
        ],
        "noise": {"gps_spikes": tl.spikes, "flights": 2,
                  "data_gap": "2025-10-26 15:00 to 2025-10-27 09:30 JST, during the Kyoto trip",
                  "night_wifi_jitter": "a few raw positions at home on about a quarter of nights"},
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
