"""footprints feature: parsers (pure) + every endpoint in docs/API.md "footprints".

The endpoint tests make their own people (make_user, befriend) and trips (POST
/footprints/import, mostly in points mode); nothing here relies on seeded footprints.
"""
import json
from pathlib import Path

import pytest

from backend.app.core import config
from backend.app.core.geo import haversine_m
from backend.app.features.footprints import parsers, service
from backend.app.features.users import service as users_service
from conftest import API, FUNABASHI, OOKAYAMA, SHIBUYA, context

FOOTPRINTS = f"{API}/footprints"
SAMPLES = Path(__file__).resolve().parents[2] / "samples" / "google-timeline"
# The Semantic Location History sample: three days in Kyoto, Nov 18-20, 2023 (samples/README.md).
(SEMANTIC_SAMPLE,) = (p.name for p in SAMPLES.glob("*_semantic.json"))
GION = (35.0037, 135.7788)
ARASHIYAMA = (35.0094, 135.6668)
TOKYO = (OOKAYAMA["lat"], OOKAYAMA["lng"])         # the test people's home
FAR_EAST = (FUNABASHI["lat"], FUNABASHI["lng"])    # ~29 km from home: outside the home radius
DOWNTOWN = (SHIBUYA["lat"], SHIBUYA["lng"])
FRIEND_COLOR = "#ea580c"
IMPORT_KEYS = {"id", "user", "title", "source", "started_at", "ended_at", "point_count",
               "visit_count", "visibility", "created_at", "utc_offset_hours"}
TRAIL_KEYS = IMPORT_KEYS | {"points", "hidden_point_count", "hint"}
USER_KEYS = {"id", "display_name", "avatar", "color", "account_type"}
POINT_KEYS = {"lat", "lng", "t", "kind", "place_name"}


# ---- helpers -------------------------------------------------------------------------
def sample(name):
    text = (SAMPLES / name).read_text(encoding="utf-8")
    return text if name.endswith(".gpx") else json.loads(text)


def gpx(wpts=(), trkpts=()):
    """Tiny GPX document. wpts: (lat, lng, iso, name); trkpts: (lat, lng, iso|None)."""
    parts = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<gpx version="1.1" creator="test" xmlns="http://www.topografix.com/GPX/1/1">']
    for lat, lng, t, name in wpts:
        parts.append(f'<wpt lat="{lat}" lon="{lng}"><time>{t}</time><name>{name}</name></wpt>')
    parts.append("<trk><trkseg>")
    for lat, lng, t in trkpts:
        time_el = f"<time>{t}</time>" if t else ""
        parts.append(f'<trkpt lat="{lat}" lon="{lng}">{time_el}</trkpt>')
    parts.append("</trkseg></trk></gpx>")
    return "\n".join(parts)


def records(*locs):
    return {"locations": list(locs)}


def trails(client, headers, **params):
    res = client.get(FOOTPRINTS, params=params, headers=headers)
    assert res.status_code == 200, res.text
    return res.json()["trails"]


def at(position):
    """(lat, lng) -> query params for GET /footprints."""
    return {"lat": position[0], "lng": position[1]}


def trail_by_id(result, import_id):
    return next((t for t in result if t["id"] == import_id), None)


def walk(position, day="2024-05-05", n=4, name="Test spot"):
    """A short walk in points mode: a visit at `position` at 03:00Z on `day`, then n - 1
    path points ~110 m apart to the north, ten minutes apart (n <= 6)."""
    lat, lng = position
    points = [pt(lat, lng, f"{day}T03:00:00Z", "visit", name)]
    points += [pt(round(lat + i * 0.001, 6), lng, f"{day}T03:{i}0:00Z") for i in range(1, n)]
    return points


@pytest.fixture
def make_import(client, db):
    """make_import(user, data, expect=201, **body) -> response JSON of POST /footprints/import
    as `user` (a make_user dict); data=None is points mode. Deleted after the test."""
    created = []

    def _make(user, data, expect=201, **body):
        payload = dict(body) if data is None else {"data": data, **body}  # None: points mode
        res = client.post(f"{FOOTPRINTS}/import", json=payload, headers=user["headers"])
        assert res.status_code == expect, res.text
        if expect == 201:
            created.append(res.json()["import"]["id"])
        return res.json()

    yield _make
    db.rollback()
    for imp_id in created:
        db.execute("DELETE FROM footprint_imports WHERE id = ?", (imp_id,))
    db.commit()


@pytest.fixture
def make_trip(make_import):
    """make_trip(user, points, **body) -> the new import (points mode, source gpx)."""
    def _make(user, points, **body):
        return make_import(user, None, points=points, source=body.pop("source", "gpx"), **body)["import"]
    return _make


@pytest.fixture
def me(make_user):
    """The viewer: a member who lives in Tokyo (Ookayama)."""
    return make_user("Viewer", home=TOKYO)


@pytest.fixture
def friend(make_user, befriend, me):
    user = make_user("Friend", home=TOKYO, color=FRIEND_COLOR)
    befriend(me["id"], user["id"])
    return user


@pytest.fixture
def friend2(make_user, befriend, me):
    user = make_user("Second friend", home=TOKYO)
    befriend(me["id"], user["id"])
    return user


@pytest.fixture
def stranger(make_user):
    """Nobody's friend."""
    return make_user("Stranger", home=TOKYO)


@pytest.fixture
def friend_kyoto(make_import, friend):
    """The friend's three days in Kyoto (the Semantic Location History sample), visible to friends."""
    return make_import(friend, sample(SEMANTIC_SAMPLE), title="Kyoto in autumn")["import"]


# =============================================================================
# parsers.py (pure functions)
# =============================================================================
@pytest.mark.parametrize("name,fmt", [
    (SEMANTIC_SAMPLE, "google_semantic"),
    ("sample_records.json", "google_records"),
    ("sample_device_timeline.json", "google_device"),
    ("sample_ios_timeline.json", "google_ios"),
    ("sample_route.gpx", "gpx"),
])
def test_samples_detect_and_parse(name, fmt):
    data = sample(name)
    assert parsers.detect_format(data) == fmt
    result = parsers.parse(data)
    points, stats = result["points"], result["stats"]
    assert result["format"] == fmt and stats["detected_format"] == fmt
    assert stats["points"] == len(points) > 5
    assert stats["visits"] + stats["paths"] == stats["points"]
    assert stats["skipped"] == 0
    times = [p["t"] for p in points]
    assert times == sorted(times)
    for p in points:
        assert set(p) == POINT_KEYS
        assert p["t"].endswith("Z")
        assert -90 <= p["lat"] <= 90 and -180 <= p["lng"] <= 180
        assert p["kind"] in ("visit", "path")
        if p["kind"] == "path":
            assert p["place_name"] is None


def test_semantic_sample_parses_the_whole_trip():
    points = parsers.parse(sample(SEMANTIC_SAMPLE))["points"]
    names = [p["place_name"] for p in points if p["kind"] == "visit"]
    for expected in ("Kyoto Station", "Fushimi Inari Taisha", "Senbon Torii", "Tofuku-ji (Tsutenkyo Bridge)",
                     "Kiyomizu-dera", "Hanamikoji Street", "Yasaka Shrine", "Shimogamo Shrine (Tadasu no Mori)",
                     "Nishiki Market", "Arashiyama Bamboo Grove", "Togetsukyo Bridge"):
        assert expected in names
    inari = next(p for p in points if p["place_name"] == "Fushimi Inari Taisha")
    assert inari["t"].startswith("2023-11-19")  # 14:25 JST
    assert points[0]["t"].startswith("2023-11-18") and points[-1]["t"].startswith("2023-11-20")
    # walking segments are dense enough to draw: no jump > 2.5 km between consecutive points
    for a, b in zip(points, points[1:]):
        assert haversine_m(a["lat"], a["lng"], b["lat"], b["lng"]) < 2500


@pytest.mark.parametrize("data", [
    {"foo": 1}, [], [1, 2, 3], "hello world", "<html><body/></html>", {"timelineObjects": "nope"}, 42,
])
def test_unknown_format_raises_clear_english_message(data):
    with pytest.raises(ValueError) as exc:
        parsers.parse(data)
    assert "Unrecognized file format" in str(exc.value)


def test_json_text_is_accepted():
    data = records({"latitudeE7": 350000000, "longitudeE7": 1357000000, "timestamp": "2024-01-01T00:00:00Z"})
    assert parsers.parse(json.dumps(data))["format"] == "google_records"
    assert parsers.parse("﻿" + json.dumps(data))["stats"]["points"] == 1  # BOM tolerated


@pytest.mark.parametrize("value,expected", [
    ("2023-11-19T05:25:00Z", "2023-11-19T05:25:00.000Z"),
    ("2023-11-19T14:25:00+09:00", "2023-11-19T05:25:00.000Z"),
    ("2023-11-19T14:25:00.123456789+0900", "2023-11-19T05:25:00.123Z"),
    ("2023-11-18T21:25:00-08:00", "2023-11-19T05:25:00.000Z"),
    ("2023-11-19T05:25:00", "2023-11-19T05:25:00.000Z"),          # naive = UTC
    ("2023-11-19 05:25", "2023-11-19T05:25:00.000Z"),
    ("1700371500000", "2023-11-19T05:25:00.000Z"),                # timestampMs string
    (1700371500000, "2023-11-19T05:25:00.000Z"),
    (1700371500, "2023-11-19T05:25:00.000Z"),                     # epoch seconds
])
def test_parse_time_variants(value, expected):
    from backend.app.core.ids import to_iso
    assert to_iso(parsers.parse_time(value)) == expected


@pytest.mark.parametrize("value", [None, "", "yesterday", "2023-13-40T00:00:00Z", True, {"a": 1},
                                   "0001-01-01T00:00:00+01:00", "9999-12-31T23:59:59-01:00"])  # out of range in UTC
def test_parse_time_invalid(value):
    assert parsers.parse_time(value) is None


def test_records_e7_timestamps_and_skips():
    data = records(
        {"latitudeE7": 349671000, "longitudeE7": 1357727000, "timestampMs": "1700371500000"},
        {"latitudeE7": "349672000", "longitudeE7": "1357728000", "timestamp": "2023-11-19T14:26:00+09:00"},
        {"latitudeE7": 349673000, "timestamp": "2023-11-19T05:27:00Z"},            # no longitude
        {"latitudeE7": 349674000, "longitudeE7": 1357729000},                       # no time
        {"latitudeE7": 950000000, "longitudeE7": 1357729000, "timestamp": "2023-11-19T05:28:00Z"},  # lat > 90
        {"latitudeE7": 0, "longitudeE7": 0, "timestamp": "2023-11-19T05:29:00Z"},  # null island
        "garbage",
    )
    result = parsers.parse(data)
    assert result["stats"] == {"detected_format": "google_records", "points": 2, "visits": 0,
                               "paths": 2, "skipped": 5}
    first, second = result["points"]
    assert (first["lat"], first["lng"], first["t"]) == (34.9671, 135.7727, "2023-11-19T05:25:00.000Z")
    assert second["t"] == "2023-11-19T05:26:00.000Z"


@pytest.mark.parametrize("bad", [float("inf"), float("-inf"), "1e400", float("nan")])
def test_records_skip_a_non_finite_e7(bad):
    """json.loads accepts Infinity and 1e400: such a coordinate skips the point (it raised
    OverflowError, a 500 for the upload), like the browser parser does."""
    data = records(
        {"latitudeE7": bad, "longitudeE7": 1357727000, "timestamp": "2023-11-19T05:25:00Z"},
        {"latitudeE7": 349671000, "longitudeE7": 1357727000, "timestamp": "2023-11-19T05:26:00Z"},
    )
    stats = parsers.parse(data)["stats"]
    assert (stats["points"], stats["skipped"]) == (1, 1)


def test_records_e7_wraparound_and_bare_list():
    # Old Takeout bug: negative coordinates stored as unsigned 32-bit ints.
    wrapped_lng = 2 ** 32 - 1222000000  # -122.2
    data = [{"latitudeE7": 377000000, "longitudeE7": wrapped_lng, "timestamp": "2020-01-01T00:00:00Z"}]
    assert parsers.detect_format(data) == "google_records"
    point = parsers.parse(data)["points"][0]
    assert point["lng"] == pytest.approx(-122.2)


def test_records_sorted_and_consecutive_duplicates_removed():
    data = records(
        {"latitudeE7": 350000000, "longitudeE7": 1357000000, "timestamp": "2024-01-01T00:03:00Z"},
        {"latitudeE7": 350000000, "longitudeE7": 1357000000, "timestamp": "2024-01-01T00:01:00Z"},
        {"latitudeE7": 350010000, "longitudeE7": 1357000000, "timestamp": "2024-01-01T00:02:00Z"},
        {"latitudeE7": 350010000, "longitudeE7": 1357000000, "timestamp": "2024-01-01T00:02:30Z"},
    )
    points = parsers.parse(data)["points"]
    assert [p["t"][11:19] for p in points] == ["00:01:00", "00:02:00", "00:03:00"]
    assert parsers.parse(data)["stats"]["skipped"] == 0  # duplicates are merged, not "skipped"


def test_semantic_visits_waypoints_and_raw_path():
    data = {"timelineObjects": [
        {"placeVisit": {"location": {"latitudeE7": 349671000, "longitudeE7": 1357727000, "name": "Fushimi Inari Taisha"},
                        "duration": {"startTimestamp": "2023-11-19T05:25:00Z", "endTimestamp": "2023-11-19T05:50:00Z"}}},
        {"activitySegment": {
            "startLocation": {"latitudeE7": 349671000, "longitudeE7": 1357727000},
            "endLocation": {"latitudeE7": 349671000, "longitudeE7": 1357827000},
            "duration": {"startTimestampMs": "1700373000000", "endTimestampMs": "1700373600000"},  # 05:50 -> 06:00
            "waypointPath": {"waypoints": [{"latE7": 349671000, "lngE7": 1357777000}, {"latE7": 999999999, "lngE7": 0}]},
        }},
        {"activitySegment": {
            "startLocation": {"latitudeE7": 349671000, "longitudeE7": 1357827000},
            "endLocation": {"latitudeE7": 349700000, "longitudeE7": 1357827000},
            "duration": {"startTimestamp": "2023-11-19T06:00:00Z", "endTimestamp": "2023-11-19T06:10:00Z"},
            "waypointPath": {"waypoints": [{"latE7": 1, "lngE7": 1}]},  # ignored: raw path wins
            "simplifiedRawPath": {"points": [{"latE7": 349685000, "lngE7": 1357827000,
                                              "timestamp": "2023-11-19T06:05:00Z"}]},
        }},
        {"placeVisit": {"centerLatE7": 349700000, "centerLngE7": 1357827000, "location": {"address": "1-2-3 Somewhere Street"},
                        "duration": {"startTimestamp": "2023-11-19T06:10:00Z"}}},
        {"placeVisit": {"location": {"latitudeE7": 349700000, "longitudeE7": 1357827000}}},  # no time
        {"somethingElse": {}},
    ]}
    result = parsers.parse(data)
    pts = result["points"]
    assert result["stats"]["skipped"] == 3  # bad waypoint, visit without time, unknown object
    visits = [p for p in pts if p["kind"] == "visit"]
    assert [v["place_name"] for v in visits] == ["Fushimi Inari Taisha", "1-2-3 Somewhere Street"]  # name, else address
    assert visits[1]["lat"] == pytest.approx(34.97)  # center fallback
    # waypoint halfway along the segment gets the interpolated time 05:55
    mid = next(p for p in pts if p["lng"] == pytest.approx(135.7777))
    assert mid["t"] == "2023-11-19T05:55:00.000Z" and mid["kind"] == "path"
    raw = next(p for p in pts if p["lat"] == pytest.approx(34.9685))
    assert raw["t"] == "2023-11-19T06:05:00.000Z"
    assert not any(p["lat"] == pytest.approx(1e-7) for p in pts)


def test_device_format_degree_strings_and_offsets():
    data = {"semanticSegments": [
        {"startTime": "2024-10-12T10:00:00.000+09:00", "endTime": "2024-10-12T10:30:00.000+09:00",
         "visit": {"topCandidate": {"semanticType": "INFERRED_HOME", "placeLocation": {"latLng": "35.0300000°, 135.7720000°"}}}},
        {"startTime": "2024-10-12T10:30:00.000+09:00", "endTime": "2024-10-12T10:50:00.000+09:00",
         "activity": {"start": {"latLng": "35.0300°, 135.7720°"}, "end": {"latLng": "35.0313°, 135.7351°"}}},
        {"startTime": "2024-10-12T10:30:00.000+09:00", "endTime": "2024-10-12T10:50:00.000+09:00",
         "timelinePath": [{"point": "35.0305°, 135.7600°", "time": "2024-10-12T10:40:00.000+09:00"},
                          {"point": "not a point", "time": "2024-10-12T10:41:00.000+09:00"}]},
        {"startTime": "2024-10-12T10:50:00.000+09:00",
         "visit": {"topCandidate": {"semanticType": "UNKNOWN", "placeLocation": {"latLng": "35.0313°, 135.7351°"}}}},
    ], "rawSignals": [
        {"position": {"LatLng": "35.0320°, 135.7360°", "timestamp": "2024-10-12T02:00:00Z"}},
        {"wifiScan": {"devicesRecords": []}},
    ]}
    result = parsers.parse(data)
    assert result["format"] == "google_device"
    assert result["stats"]["skipped"] == 1
    visits = [p for p in result["points"] if p["kind"] == "visit"]
    assert visits[0] == {"lat": 35.03, "lng": 135.772, "t": "2024-10-12T01:00:00.000Z",
                         "kind": "visit", "place_name": "Home"}
    assert visits[1]["place_name"] is None
    assert result["points"][-1]["t"] == "2024-10-12T02:00:00.000Z"  # raw signal


def test_device_activity_and_timeline_path_in_one_segment_are_both_used():
    # Newer Android exports put the activity summary AND its timelinePath in one segment.
    data = {"semanticSegments": [
        {"startTime": "2024-10-12T10:30:00.000+09:00", "endTime": "2024-10-12T10:50:00.000+09:00",
         "activity": {"start": {"latLng": "35.0300°, 135.7720°"}, "end": {"latLng": "35.0313°, 135.7351°"}},
         "timelinePath": [{"point": "35.0300°, 135.7720°", "time": "2024-10-12T10:30:00.000+09:00"},  # = activity start
                          {"point": "35.0305°, 135.7600°", "time": "2024-10-12T10:40:00.000+09:00"},
                          {"point": "35.0313°, 135.7351°", "time": "2024-10-12T10:50:00.000+09:00"}]},  # = activity end
    ]}
    result = parsers.parse(data)
    pts = result["points"]
    assert [(p["lat"], p["lng"], p["t"][11:16]) for p in pts] == [
        (35.03, 135.772, "01:30"), (35.0305, 135.76, "01:40"), (35.0313, 135.7351, "01:50")]  # deduped
    assert result["stats"] == {"detected_format": "google_device", "points": 3, "visits": 0, "paths": 3, "skipped": 0}


@pytest.mark.parametrize("evil", [
    "1" * 100_000,                              # quadratic backtracking in the pair pattern
    "1" * 50_000 + "." + "1" * 50_000,
    "35.0300°, 135.7720°" + " " * 100_000,      # strip() would hide this one: checked before
])
def test_device_long_coordinate_strings_are_skipped_quickly(evil):
    """A huge latLng string must not run the coordinate regex: it backtracks quadratically,
    and Python's re holds the GIL, so it froze the whole server (seconds at 12k digits)."""
    import time
    data = {"semanticSegments": [
        {"startTime": "2024-10-12T10:00:00.000+09:00", "endTime": "2024-10-12T10:30:00.000+09:00",
         "visit": {"topCandidate": {"placeLocation": {"latLng": evil}}}},
        {"startTime": "2024-10-12T10:30:00.000+09:00",
         "visit": {"topCandidate": {"placeLocation": {"latLng": "35.0313°, 135.7351°"}}}},
    ]}
    started = time.perf_counter()
    result = parsers.parse(data)
    assert time.perf_counter() - started < 0.5
    assert result["stats"]["points"] == 1 and result["stats"]["skipped"] == 1


@pytest.mark.parametrize("value", [
    "2023-11-19" + " " * 100_000 + "x",         # quadratic in the ISO pattern's \s* runs
    "2023-11-19T05:25:00Z" + " " * 100,          # valid, but longer than any real time value
    " " * 100 + "1700371500000",
])
def test_parse_time_rejects_long_strings_quickly(value):
    import time
    started = time.perf_counter()
    assert parsers.parse_time(value) is None
    assert parsers.parse_client_time(value) is None
    assert time.perf_counter() - started < 0.5


def test_device_raw_signals_only_is_detected():
    data = {"rawSignals": [{"position": {"LatLng": "35.03°, 135.77°", "timestamp": "2024-10-12T02:00:00Z"}}]}
    assert parsers.detect_format(data) == "google_device"


def test_ios_geo_strings_and_minute_offsets():
    data = [
        {"startTime": "2024-04-03T09:40:00.000+09:00", "endTime": "2024-04-03T10:40:00.000+09:00",
         "visit": {"topCandidate": {"placeLocation": "geo:35.011000,135.794300"}}},
        {"startTime": "2024-04-03T10:40:00.000+09:00", "endTime": "2024-04-03T10:55:00.000+09:00",
         "activity": {"start": "geo:35.011000,135.794300", "end": "geo:35.009600,135.790000"}},
        {"startTime": "2024-04-03T10:40:00.000+09:00", "endTime": "2024-04-03T10:55:00.000+09:00",
         "timelinePath": [{"point": "geo:35.0105,135.7920", "durationMinutesOffsetFromStartTime": "5"},
                          {"point": "geo:35.0100,135.7910", "durationMinutesOffsetFromStartTime": "oops"}]},
        {"startTime": "2024-04-03T09:40:00.000+09:00", "timelineMemory": {"destinations": []}},
    ]
    result = parsers.parse(data)
    assert result["format"] == "google_ios"
    assert result["stats"]["skipped"] == 1
    assert result["points"][0]["t"] == "2024-04-03T00:40:00.000Z"
    path = next(p for p in result["points"] if p["lat"] == pytest.approx(35.0105))
    assert path["t"] == "2024-04-03T01:45:00.000Z"


def test_ios_activity_and_timeline_path_in_one_entry_are_both_used():
    data = [
        {"startTime": "2024-04-03T10:40:00.000+09:00", "endTime": "2024-04-03T10:55:00.000+09:00",
         "activity": {"start": "geo:35.011000,135.794300", "end": "geo:35.009600,135.790000"},
         "timelinePath": [{"point": "geo:35.011000,135.794300", "durationMinutesOffsetFromStartTime": "0"},
                          {"point": "geo:35.010500,135.792000", "durationMinutesOffsetFromStartTime": "5"},
                          {"point": "geo:35.010000,135.791000", "durationMinutesOffsetFromStartTime": "10"}]},
    ]
    result = parsers.parse(data)
    assert result["format"] == "google_ios"
    pts = result["points"]
    assert [(p["lat"], p["lng"], p["t"][11:16]) for p in pts] == [
        (35.011, 135.7943, "01:40"),   # activity start == first path sample: kept once
        (35.0105, 135.792, "01:45"),
        (35.01, 135.791, "01:50"),
        (35.0096, 135.79, "01:55"),    # activity end
    ]
    assert result["stats"]["skipped"] == 0 and result["stats"]["paths"] == 4


def test_ios_visit_semantic_type_names_are_english():
    data = [{"startTime": "2024-04-03T09:40:00.000+09:00",
             "visit": {"topCandidate": {"semanticType": "Inferred Work", "placeLocation": "geo:35.0,135.7"}}},
            {"startTime": "2024-04-03T19:40:00.000+09:00",
             "visit": {"topCandidate": {"semanticType": "HOME", "placeLocation": "geo:35.1,135.7"}}}]
    assert [p["place_name"] for p in parsers.parse(data)["points"]] == [None, "Home"]


@pytest.mark.parametrize("bad_offset", ["nan", "inf", "1e12", None])
def test_ios_unusable_minute_offsets_are_skipped(bad_offset):
    data = [{"startTime": "2024-04-03T10:40:00.000+09:00", "endTime": "2024-04-03T10:55:00.000+09:00",
             "timelinePath": [{"point": "geo:35.0105,135.7920", "durationMinutesOffsetFromStartTime": "5"},
                              {"point": "geo:35.0100,135.7910", "durationMinutesOffsetFromStartTime": bad_offset}]}]
    result = parsers.parse(data)
    assert result["stats"]["points"] == 1 and result["stats"]["skipped"] == 1


def test_records_out_of_range_timestamp_is_skipped():
    data = records(
        {"latitudeE7": 350000000, "longitudeE7": 1357000000, "timestamp": "0001-01-01T00:00:00+01:00"},
        {"latitudeE7": 350010000, "longitudeE7": 1357000000, "timestamp": "2024-01-01T00:00:00Z"},
    )
    assert parsers.parse(data)["stats"]["skipped"] == 1


def test_gpx_waypoints_tracks_and_missing_time():
    doc = gpx(
        wpts=[(34.4099, 133.2014, "2025-08-12T07:25:00Z", "Senkoji")],
        trkpts=[(34.4046, 133.1953, "2025-08-12T06:00:00Z"), (34.4050, 133.1960, None),
                (34.4060, 133.1975, "2025-08-12T15:10:00+09:00")],
    )
    result = parsers.parse(doc)
    assert result["stats"] == {"detected_format": "gpx", "points": 3, "visits": 1, "paths": 2, "skipped": 1}
    assert result["points"][-1] == {"lat": 34.4099, "lng": 133.2014, "t": "2025-08-12T07:25:00.000Z",
                                    "kind": "visit", "place_name": "Senkoji"}


def test_gpx_rejects_doctype_and_malformed_xml():
    evil = '<?xml version="1.0"?><!DOCTYPE gpx [<!ENTITY a "aaaa">]><gpx><wpt lat="1" lon="1"/></gpx>'
    with pytest.raises(ValueError, match="DOCTYPE"):
        parsers.parse(evil)
    with pytest.raises(ValueError, match="GPX file is malformed"):
        parsers.parse('<gpx version="1.1"><trk><trkseg><trkpt lat="1"></gpx>')


@pytest.mark.parametrize("padding", [
    " " * 5000,                                         # > 4 KB of whitespace
    "\n".join(["<!-- " + "x" * 70 + " -->"] * 80),     # > 4 KB of comments
])
@pytest.mark.parametrize("dtd", [
    '<!DOCTYPE gpx [<!ENTITY a "aaaa">]>',
    '<!doctype gpx>',                                   # case-insensitive
    '<!-- --><!ENTITY a "x">',
])
def test_gpx_rejects_dtd_hidden_after_long_prolog(padding, dtd):
    doc = gpx(trkpts=[(35.0, 135.7, "2024-01-01T00:00:00Z")])
    head, rest = doc.split("\n", 1)  # keep the XML declaration first
    evil = head + "\n" + padding + "\n" + dtd + "\n" + rest
    assert len(evil.split("<gpx", 1)[0]) > 4096
    assert parsers.detect_format(evil) == "gpx"  # the root is found past the first 4 KB
    with pytest.raises(ValueError, match="DOCTYPE or ENTITY"):
        parsers.parse(evil)


def test_gpx_entity_anywhere_in_document_is_rejected():
    doc = gpx(trkpts=[(35.0, 135.7, "2024-01-01T00:00:00Z")])
    evil = doc.replace("</gpx>", "<!-- " + "y" * 6000 + " --><!ENTITY late 'x'></gpx>")
    with pytest.raises(ValueError, match="DOCTYPE or ENTITY"):
        parsers.parse(evil)


def test_gpx_after_long_comment_prolog_still_parses():
    doc = gpx(trkpts=[(35.0, 135.7, "2024-01-01T00:00:00Z")])
    head, rest = doc.split("\n", 1)
    padded = head + "\n" + "<!-- " + "z" * 6000 + " -->\n" + rest
    assert parsers.parse(padded)["stats"]["points"] == 1


def test_empty_result_raises():
    with pytest.raises(ValueError, match="no usable location records"):
        parsers.parse(records())
    with pytest.raises(ValueError, match="no usable location records"):
        parsers.parse(records({"latitudeE7": 1, "longitudeE7": 2}))


def test_too_many_points_raises(monkeypatch):
    monkeypatch.setattr(parsers, "MAX_POINTS", 3)
    locs = [{"latitudeE7": 350000000 + i * 1000, "longitudeE7": 1357000000,
             "timestamp": f"2024-01-01T00:0{i}:00Z"} for i in range(5)]
    with pytest.raises(ValueError, match="at most 3 points"):
        parsers.parse(records(*locs))


def pt(lat, lng, t, kind="path", place_name=None):
    """A point as the web client sends it in points mode."""
    p = {"lat": lat, "lng": lng, "t": t, "kind": kind}
    if place_name is not None:
        p["place_name"] = place_name
    return p


def test_from_points_rounds_sorts_dedupes_and_cleans_names():
    result = parsers.from_points([
        pt(35.00000049, 135.7, "2024-03-01T12:00:00+09:00"),                       # 03:00Z
        pt(35.01, 135.71, "2024-03-01T02:00:00Z", "visit", "  Kyoto   Station "),
        pt(35.01, 135.71, "2024-03-01T02:00:00.000Z", "visit", "Kyoto Station"),    # exact duplicate
        pt(35.02, 135.72, "2024-03-01T02:00:00Z", "path", "dropped for paths"),
    ], "google_ios")
    assert result["format"] == "google_ios"
    assert [(p["t"], p["kind"], p["place_name"]) for p in result["points"]] == [
        ("2024-03-01T02:00:00.000Z", "visit", "Kyoto Station"),  # a visit before a path at the same time
        ("2024-03-01T02:00:00.000Z", "path", None),
        ("2024-03-01T03:00:00.000Z", "path", None),
    ]
    assert result["points"][2]["lat"] == 35.0
    assert result["stats"] == {"detected_format": "google_ios", "points": 3, "visits": 1, "paths": 2, "skipped": 0}


def test_from_points_cap(monkeypatch):
    monkeypatch.setattr(parsers, "MAX_POINTS", 2)
    pts = [pt(35.0, 135.7 + i / 1000, f"2024-01-01T00:0{i}:00Z") for i in range(3)]
    with pytest.raises(ValueError, match="at most 2 points"):
        parsers.from_points(pts, "gpx")


@pytest.mark.parametrize("value,ok", [
    ("2024-03-01T02:00:00Z", True), ("2024-03-01T11:00:00.123+09:00", True), ("2024-03-01T11:00:00+0900", True),
    ("2024-03-01T02:00:00", False), ("2024-03-01", False), ("1709258400000", False), (1709258400000, False),
    ("2024-02-30T02:00:00Z", False), ("", False), (None, False),
])
def test_parse_client_time_needs_an_offset(value, ok):
    assert (parsers.parse_client_time(value) is not None) is ok


@pytest.mark.parametrize("points,expected", [
    ([{"t": "2023-11-18T04:20:00Z", "lng": 135.76}, {"t": "2023-11-20T08:35:00Z", "lng": 135.76}],
     "Footprints · Nov 18–20, 2023"),
    ([{"t": "2023-11-18T16:00:00Z", "lng": 135.76}, {"t": "2023-11-19T10:00:00Z", "lng": 135.76}],
     "Footprints · Nov 19, 2023"),  # 01:00 JST and 19:00 JST: same local day
    ([{"t": "2023-11-28T03:00:00Z", "lng": 135.76}, {"t": "2023-12-02T03:00:00Z", "lng": 135.76}],
     "Footprints · Nov 28 – Dec 2, 2023"),
    ([{"t": "2023-12-30T03:00:00Z", "lng": 139.7}, {"t": "2024-01-02T03:00:00Z", "lng": 139.7}],
     "Footprints · Dec 30, 2023 – Jan 2, 2024"),
    ([{"t": "2024-03-01T06:00:00Z", "lng": -122.4}, {"t": "2024-03-01T07:00:00Z", "lng": -122.4}],
     "Footprints · Feb 29, 2024"),  # 22:00 / 23:00 the evening before in San Francisco
    ([], "My footprints"),
])
def test_default_title(points, expected):
    assert service.default_title(points) == expected


def test_default_title_uses_one_offset_for_the_whole_trip():
    # Mean longitude 127.5 -> +9 (halves round up, like JS Math.round); the per-point
    # offsets (+8 at 120 E, +9 at 135 E) are NOT mixed, so title and list range agree.
    points = [{"t": "2024-05-01T15:30:00Z", "lng": 120.0}, {"t": "2024-05-02T15:30:00Z", "lng": 135.0}]
    assert service.default_title(points) == "Footprints · May 2–3, 2024"
    assert service.default_title(points, utc_offset=0) == "Footprints · May 1–2, 2024"


@pytest.mark.parametrize("lng,expected", [
    (135.76, 9), (139.7, 9), (-122.4, -8), (0.0, 0), (7.5, 1), (-7.5, 0), (127.5, 9), (180.0, 12), (-180.0, -12),
])
def test_utc_offset_hours_matches_js_math_round(lng, expected):
    assert parsers.utc_offset_hours(lng) == expected


@pytest.mark.parametrize("lngs,expected", [
    ([135.0, 136.0], 135.5),
    ([179.0, -179.0], 180.0),       # across the antimeridian: not 0
    ([178.0, 179.0, -177.0], 180.0),
    ([], None),
])
def test_mean_longitude(lngs, expected):
    result = parsers.mean_longitude(lngs)
    assert result == (pytest.approx(expected) if expected is not None else None)


# =============================================================================
# endpoints
# =============================================================================
# ---- footprints and the role rule (ARCHITECTURE §1) --------------------------------
def test_home_radius_wins_and_trip_days_still_count(client, db, me, add_trip):
    """Inside the home radius the context says reason=home; footprint days there are
    still counted, and would make the person a 'frequent' local on their own."""
    spot = (35.6077, 139.6684)  # Jiyugaoka, ~1.6 km from home
    add_trip(me["id"], *spot, [f"2026-01-0{d}T03:00:00Z" for d in range(1, 8)])
    ctx = context(client, me["headers"], *spot)
    assert (ctx["role"], ctx["reason"]) == ("local", "home")
    days = users_service.count_footprint_days_near(db, me["id"], *spot, config.FREQUENT_RADIUS_M)
    assert days == 7 >= config.FREQUENT_MIN_DAYS


@pytest.mark.parametrize("days", [1, 2, config.FREQUENT_MIN_DAYS - 1])
def test_a_short_trip_keeps_a_traveler_away(client, me, make_trip, days):
    """Fewer than FREQUENT_MIN_DAYS days of footprints far from home: still a traveler there."""
    points = [p for d in range(1, days + 1) for p in walk(FAR_EAST, day=f"2025-10-2{d}")]
    make_trip(me, points)
    ctx = context(client, me["headers"], *FAR_EAST)
    assert ctx["distance_from_home_m"] > config.HOME_RADIUS_M
    assert (ctx["role"], ctx["reason"]) == ("traveler", "away")


@pytest.mark.parametrize("home", [GION, None])
def test_a_two_day_trip_keeps_a_visitor_a_traveler_on_every_spot(client, make_user, make_trip, home):
    visitor = make_user("Visitor from afar", home=home)
    spots = [DOWNTOWN, (35.6618, 139.6675), (35.6717, 139.6949), (35.6930, 139.6997)]
    points = [pt(lat, lng, f"2024-12-1{4 + i // 2}T0{3 + i}:00:00Z", "visit", f"Stop {i + 1}")
              for i, (lat, lng) in enumerate(spots)]
    make_trip(visitor, points)
    for lat, lng in spots:
        assert context(client, visitor["headers"], lat, lng)["role"] == "traveler", (lat, lng)


def test_friends_trails_near_the_viewer(client, me, friend, make_trip):
    """Standing at home, a friend's walk nearby is drawn with its place names; a friend's
    trip farther than 5 km is only a hint."""
    near = make_trip(friend, walk((35.6016, 139.6902), name="Pond path")
                     + walk((35.6077, 139.6684), day="2024-05-06", name="Station square"))
    far = make_trip(friend, walk(FAR_EAST, day="2024-06-01"))
    drawn = {t["id"]: t for t in trails(client, me["headers"], **at(TOKYO))}
    assert len(drawn[near["id"]]["points"]) == near["point_count"]  # all within 5 km of home
    assert {"Pond path", "Station square"} <= {p["place_name"] for p in drawn[near["id"]]["points"]}
    assert drawn[far["id"]]["points"] == [] and drawn[far["id"]]["hint"] is not None


# ---- GET /footprints ------------------------------------------------------------
def test_trails_default_me_and_friends(client, me, friend, friend2, stranger, make_trip, friend_kyoto):
    make_trip(me, walk(TOKYO))
    make_trip(friend2, walk(TOKYO))
    make_trip(stranger, walk(TOKYO))  # visible to friends, but nobody here is one
    result = trails(client, me["headers"], **at(GION))
    owners = {t["user"]["id"] for t in result}
    assert owners == {me["id"], friend["id"], friend2["id"]}
    trail = trail_by_id(result, friend_kyoto["id"])
    assert set(trail) == TRAIL_KEYS
    assert set(trail["user"]) == USER_KEYS and trail["user"]["color"] == FRIEND_COLOR
    assert set(trail["points"][0]) == POINT_KEYS
    times = [p["t"] for p in trail["points"]]
    assert times == sorted(times)
    # under the default budget: every point is either returned or withheld
    assert trail["point_count"] == len(trail["points"]) + trail["hidden_point_count"]


def test_trails_never_include_non_friends_or_private(client, me, friend, stranger, make_trip):
    make_trip(me, walk(TOKYO))
    make_trip(friend, walk(TOKYO))
    private = make_trip(stranger, walk(TOKYO), visibility="private")
    for viewer in (me, friend):
        ids = {t["id"] for t in trails(client, viewer["headers"])}
        assert private["id"] not in ids
        ids = {t["id"] for t in trails(client, viewer["headers"], user_ids=stranger["id"])}
        assert ids == set()  # non-friend id is silently ignored
    assert [t["id"] for t in trails(client, stranger["headers"])] == [private["id"]]  # owner sees own private
    assert trails(client, stranger["headers"], user_ids=f"{me['id']},{friend['id']}") == []


def test_trails_user_ids_filter(client, me, friend, friend2, make_trip):
    for user in (me, friend, friend2):
        make_trip(user, walk(TOKYO))

    def owners(**params):
        return {t["user"]["id"] for t in trails(client, me["headers"], **params)}

    assert owners(user_ids=friend["id"]) == {friend["id"]}
    assert owners(user_ids=f" {me['id']} , {friend2['id']},,u_nobody") == {me["id"], friend2["id"]}
    assert owners(user_ids="") == {me["id"], friend["id"], friend2["id"]}


def test_trails_hide_friends_private_imports(client, me, friend, make_import):
    doc = gpx(trkpts=[(35.0, 135.7, "2024-01-01T00:00:00Z"), (35.001, 135.7, "2024-01-01T00:01:00Z")])
    imp = make_import(friend, doc, visibility="private")["import"]
    assert imp["visibility"] == "private"
    assert imp["id"] not in {t["id"] for t in trails(client, me["headers"])}
    assert imp["id"] in {t["id"] for t in trails(client, friend["headers"])}


def test_trails_bbox(client, me, friend, make_trip, friend_kyoto):
    own_kyoto = make_trip(me, walk(GION))
    own_tokyo = make_trip(me, walk(TOKYO))
    kyoto = "34.90,135.60,35.10,135.85"
    result = trails(client, me["headers"], bbox=kyoto, **at(GION))
    assert {t["id"] for t in result} == {own_kyoto["id"], friend_kyoto["id"]}  # own trip too, not Tokyo
    assert own_tokyo["id"] not in {t["id"] for t in result}
    for t in result:
        assert t["points"]
        assert all(34.90 <= p["lat"] <= 35.10 and 135.60 <= p["lng"] <= 135.85 for p in t["points"])
    assert trails(client, me["headers"], bbox="-10,-10,-5,-5") == []
    # a box crossing the antimeridian (minLng > maxLng) still works
    assert trails(client, me["headers"], bbox="-10,170,-5,-170") == []


@pytest.mark.parametrize("bbox", ["1,2,3", "a,b,c,d", "35,135,34,136", "0,0,95,10", "0,-200,1,1"])
def test_trails_bad_bbox_400(client, visitor, bbox):
    res = client.get(FOOTPRINTS, params={"bbox": bbox}, headers=visitor)
    assert res.status_code == 400 and "bbox" in res.json()["detail"]


def test_trails_max_points_keeps_visits(client, me, friend_kyoto):
    full = trail_by_id(trails(client, me["headers"], **at(GION)), friend_kyoto["id"])
    thin = trail_by_id(trails(client, me["headers"], max_points=30, **at(GION)), friend_kyoto["id"])
    visits = [p for p in full["points"] if p["kind"] == "visit"]
    assert len(full["points"]) > 30 >= len(thin["points"]) >= len(visits)
    assert [p for p in thin["points"] if p["kind"] == "visit"] == visits
    assert thin["point_count"] == full["point_count"]  # stored total, not the sample size
    # downsampling applies to the returned points only: the withheld count is unchanged
    assert thin["hidden_point_count"] == full["hidden_point_count"] > 0


@pytest.mark.parametrize("value", [0, 9, 20001, "many"])
def test_trails_max_points_validation(client, visitor, value):
    assert client.get(FOOTPRINTS, params={"max_points": value}, headers=visitor).status_code == 422


# ---- GET /footprints: unlock on site (ARCHITECTURE §1) ----------------------------
def _withheld_hint(points, position):
    """Expected (count, hint lat, hint lng) for the points farther than 5 km from position."""
    far = [p for p in points if haversine_m(position[0], position[1], p["lat"], p["lng"]) > 5000]
    lat = sum(p["lat"] for p in far) / len(far)
    lng = sum(p["lng"] for p in far) / len(far)
    return len(far), round(round(lat / 0.1) * 0.1, 6), round(round(lng / 0.1) * 0.1, 6)


def _on_grid(value):
    return abs(value * 10 - round(value * 10)) < 1e-6


def test_own_trails_are_never_gated(client, me, make_trip):
    kyoto = make_trip(me, walk(GION, day="2025-10-25"))
    own = {make_trip(me, walk(TOKYO))["id"], kyoto["id"], make_trip(me, walk(FAR_EAST, day="2025-08-12"))["id"]}
    for params in ({}, at(GION), at(FAR_EAST)):
        result = trails(client, me["headers"], **params)
        assert {t["id"] for t in result} == own
        for t in result:
            assert t["hidden_point_count"] == 0 and t["hint"] is None
            assert len(t["points"]) == t["point_count"] > 0  # all returned, however far away
    trip = trail_by_id(trails(client, me["headers"], **at(TOKYO)), kyoto["id"])
    assert len(trip["points"]) == trip["point_count"]  # 370 km away, all returned


def test_friend_trail_far_away_is_only_a_hint(client, me, friend, make_trip, friend_kyoto):
    make_trip(friend, walk(FAR_EAST))
    for params in ({}, at(TOKYO)):  # no position, or at home in Tokyo
        trip = trail_by_id(trails(client, me["headers"], **params), friend_kyoto["id"])
        assert set(trip) == TRAIL_KEYS
        assert trip["points"] == []
        assert trip["hidden_point_count"] == trip["point_count"] > 0
        assert trip["title"] == "Kyoto in autumn" and trip["user"]["id"] == friend["id"]
        # mean of the trip (34.995, 135.755) rounded to 0.1 degree: not the exact spot
        assert trip["hint"] == {"lat": 35.0, "lng": 135.8, "area_label": "Kyoto · Gion"}
    result = trails(client, me["headers"])
    assert len(result) == 2
    for t in result:  # every friend trail without a position
        assert t["points"] == [] and t["hint"] and _on_grid(t["hint"]["lat"]) and _on_grid(t["hint"]["lng"])


def test_friend_trail_nearby_returns_points_within_5_km(client, db, me, friend_kyoto):
    stored = service.list_points(db, friend_kyoto["id"])
    trip = trail_by_id(trails(client, me["headers"], **at(GION)), friend_kyoto["id"])
    near = [(p["lat"], p["lng"], p["recorded_at"]) for p in stored
            if haversine_m(GION[0], GION[1], p["lat"], p["lng"]) <= 5000]
    assert [(p["lat"], p["lng"], p["t"]) for p in trip["points"]] == near
    count, hint_lat, hint_lng = _withheld_hint(stored, GION)
    assert trip["hidden_point_count"] == count == len(stored) - len(near) > 0  # Arashiyama is ~10 km away
    assert (trip["hint"]["lat"], trip["hint"]["lng"]) == (hint_lat, hint_lng)
    assert trip["hint"]["area_label"].startswith("Kyoto")


@pytest.mark.parametrize("params,code", [
    ({"lat": 35.0}, 400), ({"lng": 135.7}, 400),
    ({"lat": 91, "lng": 0}, 422), ({"lat": 0, "lng": 181}, 422), ({"lat": "x", "lng": 0}, 422),
])
def test_trails_position_validation(client, visitor, params, code):
    assert client.get(FOOTPRINTS, params=params, headers=visitor).status_code == code


def _box(lat, lng, half):
    return f"{lat - half},{lng - half},{lat + half},{lng + half}"


def test_trails_bbox_and_gating_combined(client, db, me, friend_kyoto):
    box = (34.99, 135.65, 35.03, 135.70)  # around Arashiyama
    bbox = ",".join(str(x) for x in box)
    stored = service.list_points(db, friend_kyoto["id"])
    in_box = [p for p in stored if box[0] <= p["lat"] <= box[2] and box[1] <= p["lng"] <= box[3]]
    assert in_box
    # standing in Arashiyama: everything in the box is returned (all within 5 km);
    # the withheld count and hint still cover the whole trail, not just the box
    trip = trail_by_id(trails(client, me["headers"], bbox=bbox, **at(ARASHIYAMA)), friend_kyoto["id"])
    assert len(trip["points"]) == len(in_box)
    count, hint_lat, hint_lng = _withheld_hint(stored, ARASHIYAMA)
    assert trip["hidden_point_count"] == count > 0
    assert (trip["hint"]["lat"], trip["hint"]["lng"]) == (hint_lat, hint_lng)


def test_withheld_summary_ignores_bbox(client, me, friend_kyoto):
    """Regression: shrinking the bbox must not reveal where withheld points are."""
    for position in (None, GION, ARASHIYAMA, TOKYO):
        params = at(position) if position else {}
        whole = trail_by_id(trails(client, me["headers"], **params), friend_kyoto["id"])
        assert whole["hint"] and whole["hidden_point_count"] > 0
        hint = whole["hint"]
        for bbox in (None, "34.90,135.60,35.10,135.85", "30,130,40,140",
                     _box(hint["lat"], hint["lng"], 0.01), _box(hint["lat"], hint["lng"], 0.0001)):
            extra = {"bbox": bbox} if bbox else {}
            trip = trail_by_id(trails(client, me["headers"], **params, **extra), friend_kyoto["id"])
            assert trip is not None, (position, bbox)  # the hint is inside every one of these boxes
            assert (trip["hidden_point_count"], trip["hint"]) == (whole["hidden_point_count"], hint), (position, bbox)


def test_tiny_bbox_around_a_withheld_point_omits_the_trail(client, db, me, friend_kyoto):
    """Presence in the response cannot be used to probe for withheld points either."""
    stored = service.list_points(db, friend_kyoto["id"])
    far = next(p for p in stored if p["place_name"] == "Arashiyama Bamboo Grove")
    assert haversine_m(GION[0], GION[1], far["lat"], far["lng"]) > 5000
    for params in ({}, at(GION)):
        hint = trail_by_id(trails(client, me["headers"], **params), friend_kyoto["id"])["hint"]
        bbox = _box(far["lat"], far["lng"], 0.001)
        assert not (abs(hint["lat"] - far["lat"]) < 0.001 and abs(hint["lng"] - far["lng"]) < 0.001)
        assert trail_by_id(trails(client, me["headers"], bbox=bbox, **params), friend_kyoto["id"]) is None


def test_trail_included_by_hint_across_the_antimeridian_bbox(client, me, friend, make_import):
    fiji = gpx(trkpts=[(-17.0, 179.8, "2024-06-01T00:00:00Z"), (-17.0, -179.6, "2024-06-01T01:00:00Z")])
    imp = make_import(friend, fiji)["import"]  # hint (-17.0, -179.9)
    ids = {t["id"] for t in trails(client, me["headers"], user_ids=friend["id"], bbox="-18,179,-16,-179")}
    assert imp["id"] in ids  # box crossing the antimeridian contains the hint
    ids = {t["id"] for t in trails(client, me["headers"], user_ids=friend["id"], bbox="-18,179.7,-16,179.9")}
    assert imp["id"] not in ids  # contains a withheld point (179.8), not the hint


def test_trail_omitted_when_bbox_excludes_everything(client, me, friend, make_trip, friend_kyoto):
    own_tokyo = make_trip(me, walk(TOKYO))
    make_trip(me, walk(GION, day="2025-10-25"))
    friend_tokyo = make_trip(friend, walk(TOKYO, day="2024-12-14"))
    tokyo = "35.55,139.50,35.75,139.80"
    for params in ({}, at(TOKYO), at(GION)):
        ids = {t["id"] for t in trails(client, me["headers"], bbox=tokyo, **params)}
        # the Kyoto trips have nothing in this box (no point, no hint): omitted
        assert ids == {own_tokyo["id"], friend_tokyo["id"]}, params


def test_hint_across_the_antimeridian(client, me, friend, make_import):
    fiji = gpx(trkpts=[(-17.0, 179.8, "2024-06-01T00:00:00Z"), (-17.0, -179.6, "2024-06-01T01:00:00Z")])
    imp = make_import(friend, fiji)["import"]
    trail = trail_by_id(trails(client, me["headers"], user_ids=friend["id"]), imp["id"])
    assert trail["points"] == [] and trail["hidden_point_count"] == 2
    assert (trail["hint"]["lat"], trail["hint"]["lng"]) == (-17.0, -179.9)  # mean 180.1 on 0..360, not 0.1
    assert trail["hint"]["area_label"] == "-17.000, -179.900"
    near = trail_by_id(trails(client, me["headers"], user_ids=friend["id"], lat=-17.0, lng=179.81), imp["id"])
    assert [p["lng"] for p in near["points"]] == [179.8] and near["hidden_point_count"] == 1
    assert (near["hint"]["lat"], near["hint"]["lng"]) == (-17.0, -179.6)


# ---- GET /footprints/imports ------------------------------------------------------
def test_my_imports_only_mine(client, me, friend, make_trip, make_merchant):
    oldest = make_trip(me, walk(FAR_EAST, day="2025-08-12"))
    newest = make_trip(me, walk(TOKYO, day="2026-03-01"))
    middle = make_trip(me, walk(GION, day="2025-10-25"))
    make_trip(friend, walk(TOKYO))
    imports = client.get(f"{FOOTPRINTS}/imports", headers=me["headers"]).json()["imports"]
    assert [i["id"] for i in imports] == [newest["id"], middle["id"], oldest["id"]]  # newest trip first
    assert all(set(i) == IMPORT_KEYS and i["user"]["id"] == me["id"] for i in imports)
    shop = make_merchant("Shop")
    assert client.get(f"{FOOTPRINTS}/imports", headers=shop["headers"]).json() == {"imports": []}


def test_imports_carry_the_trip_utc_offset(client, me, make_trip):
    ids = {make_trip(me, walk(position))["id"] for position in (TOKYO, GION, FAR_EAST)}
    imports = client.get(f"{FOOTPRINTS}/imports", headers=me["headers"]).json()["imports"]
    assert {i["id"]: i["utc_offset_hours"] for i in imports} == {imp_id: 9 for imp_id in ids}
    result = trails(client, me["headers"])
    assert {t["id"] for t in result} == ids
    for trail in result:
        assert trail["utc_offset_hours"] == 9  # every trip is in Japan


def test_utc_offset_from_mean_longitude_and_across_antimeridian(client, me, make_import):
    sf = gpx(trkpts=[(37.77, -122.42, "2024-03-01T06:00:00Z"), (37.78, -122.41, "2024-03-01T07:00:00Z")])
    imp = make_import(me, sf, visibility="private")["import"]
    assert imp["utc_offset_hours"] == -8 and imp["title"] == "Footprints · Feb 29, 2024"
    fiji = gpx(trkpts=[(-17.0, 179.5, "2024-06-01T00:00:00Z"), (-17.0, -179.5, "2024-06-01T01:00:00Z")])
    imp = make_import(me, fiji, visibility="private")["import"]
    assert imp["utc_offset_hours"] == 12  # mean longitude 180, not 0
    listed = {i["id"]: i for i in client.get(f"{FOOTPRINTS}/imports", headers=me["headers"]).json()["imports"]}
    assert listed[imp["id"]]["utc_offset_hours"] == 12


def test_service_never_commits(client, db, me, make_trip):
    doc = gpx(trkpts=[(35.0, 135.7, "2024-01-01T00:00:00Z")])
    points = parsers.parse(doc)["points"]
    db.rollback()
    imp_id = service.create_import(db, me["id"], points, source="gpx", visibility="private")
    service.update_import(db, imp_id, {"title": "Renamed"})
    db.rollback()
    assert service.get_import(db, imp_id) is None
    existing = make_trip(me, walk(TOKYO), visibility="private")["id"]
    service.delete_import(db, existing)
    db.rollback()
    assert service.get_import(db, existing) is not None


# ---- POST /footprints/import --------------------------------------------------------
def test_import_semantic_sample_with_default_title(client, db, me, friend, make_import):
    body = make_import(friend, sample(SEMANTIC_SAMPLE), filename="2023_NOVEMBER.json")
    imp, stats = body["import"], body["stats"]
    assert set(body) == {"import", "stats"}
    assert set(imp) == IMPORT_KEYS and imp["user"]["id"] == friend["id"]
    assert imp["id"].startswith("imp_")
    assert imp["title"] == "Footprints · Nov 18–20, 2023"
    assert imp["utc_offset_hours"] == 9  # Kyoto
    assert imp["source"] == "google_semantic" and imp["visibility"] == "friends"
    assert stats == {"detected_format": "google_semantic", "points": imp["point_count"],
                     "visits": imp["visit_count"], "paths": imp["point_count"] - imp["visit_count"], "skipped": 0}
    assert imp["visit_count"] == 26
    assert imp["started_at"] == "2023-11-18T04:20:00.000Z" and imp["ended_at"] == "2023-11-20T08:35:00.000Z"
    assert imp["created_at"].endswith("Z")
    stored = service.list_points(db, imp["id"])
    assert len(stored) == imp["point_count"]
    assert {r["recorded_at"] for r in stored} >= {"2023-11-19T05:25:00.000Z"}
    # shows up in "my imports" and in a friend's trails
    mine = client.get(f"{FOOTPRINTS}/imports", headers=friend["headers"]).json()["imports"]
    assert imp["id"] in [i["id"] for i in mine]
    assert imp["id"] in {t["id"] for t in trails(client, me["headers"])}


@pytest.mark.parametrize("name,fmt", [
    ("sample_records.json", "google_records"),
    ("sample_device_timeline.json", "google_device"),
    ("sample_ios_timeline.json", "google_ios"),
    ("sample_route.gpx", "gpx"),
])
def test_import_every_format(make_import, me, name, fmt):
    body = make_import(me, sample(name), title="  Test   import ", visibility="private")
    assert body["stats"]["detected_format"] == fmt and body["import"]["source"] == fmt
    assert body["import"]["title"] == "Test import"  # whitespace normalised
    assert body["import"]["visibility"] == "private"
    assert body["import"]["point_count"] == body["stats"]["points"] > 0


def test_import_blank_title_uses_default(make_import, me):
    doc = gpx(trkpts=[(35.0, 135.7, "2024-03-01T01:00:00Z"), (35.001, 135.7, "2024-03-01T02:00:00Z")])
    assert make_import(me, doc, title="   ")["import"]["title"] == "Footprints · Mar 1, 2024"


def test_import_json_string_payload(make_import, me):
    data = json.dumps(records({"latitudeE7": 350000000, "longitudeE7": 1357000000, "timestamp": "2024-01-01T00:00:00Z"}))
    assert make_import(me, data)["stats"]["detected_format"] == "google_records"


@pytest.mark.parametrize("name,fmt", [
    (SEMANTIC_SAMPLE, "google_semantic"),
    ("sample_device_timeline.json", "google_device"),
    ("sample_ios_timeline.json", "google_ios"),
])
def test_import_raw_file_text_like_the_web_client(make_import, me, name, fmt):
    """The web client sends the file's raw text (with a BOM if the file has one) as `data`."""
    text = "\ufeff" + (SAMPLES / name).read_text(encoding="utf-8")
    body = make_import(me, text, filename=name, visibility="private")
    assert body["stats"]["detected_format"] == fmt
    assert body["stats"] == parsers.parse(sample(name))["stats"]  # same result as parsed JSON


@pytest.mark.parametrize("data,needle", [
    ({"hello": "world"}, "Unrecognized file format"),
    ("just some text", "Unrecognized file format"),
    ({"locations": []}, "no usable location records"),
    ('<!DOCTYPE x><gpx/>', "DOCTYPE"),
])
def test_import_bad_data_400(make_import, me, data, needle):
    detail = make_import(me, data, expect=400)["detail"]
    assert needle in detail


def test_import_skips_out_of_range_entries_instead_of_failing(make_import, me):
    # NaN / huge minute offsets and out-of-range times used to give 400 / 500 for the whole file.
    data = [
        {"startTime": "2024-04-03T10:40:00.000+09:00", "endTime": "2024-04-03T10:55:00.000+09:00",
         "timelinePath": [{"point": "geo:35.0105,135.7920", "durationMinutesOffsetFromStartTime": "5"},
                          {"point": "geo:35.0100,135.7910", "durationMinutesOffsetFromStartTime": "nan"},
                          {"point": "geo:35.0100,135.7900", "durationMinutesOffsetFromStartTime": "1e12"}]},
        {"startTime": "0001-01-01T00:00:00+01:00", "visit": {"topCandidate": {"placeLocation": "geo:35.01,135.79"}}},
    ]
    stats = make_import(me, data)["stats"]
    assert stats["points"] == 1 and stats["skipped"] == 3


def test_import_date_range_keeps_only_that_trip(make_import, me):
    # A multi-year export: Kyoto trip in 2023 (UTC+9) + home points in 2024.
    doc = gpx(trkpts=[
        (35.0, 135.70, "2023-11-17T16:00:00Z"),   # 2023-11-18 01:00 local -> kept
        (35.0, 135.71, "2023-11-19T05:00:00Z"),   # kept
        (35.0, 135.72, "2023-11-20T14:30:00Z"),   # 2023-11-20 23:30 local -> kept
        (35.0, 135.73, "2023-11-20T15:30:00Z"),   # 2023-11-21 00:30 local -> dropped
        (35.6, 139.60, "2024-05-01T03:00:00Z"),   # another year -> dropped
    ])
    body = make_import(me, doc, date_from="2023-11-18", date_to="2023-11-20")
    assert body["stats"]["points"] == 3 and body["stats"]["skipped"] == 0
    assert body["import"]["started_at"] == "2023-11-17T16:00:00.000Z"
    assert body["import"]["ended_at"] == "2023-11-20T14:30:00.000Z"
    # only one bound given
    assert make_import(me, doc, date_from="2024-01-01")["stats"]["points"] == 1


def test_import_date_range_cap_applies_after_filter(make_import, me, monkeypatch):
    monkeypatch.setattr(parsers, "MAX_POINTS", 2)
    doc = gpx(trkpts=[(35.0, 135.7 + i / 1000, f"2024-01-0{i + 1}T03:00:00Z") for i in range(4)])
    assert make_import(me, doc, date_from="2024-01-03")["stats"]["points"] == 2


def test_import_date_range_errors(make_import, client, me):
    doc = gpx(trkpts=[(35.0, 135.7, "2024-01-01T03:00:00Z")])
    assert "selected date range" in make_import(me, doc, expect=400, date_from="2025-01-01")["detail"]
    for bad in ({"date_from": "2024-02-01", "date_to": "2024-01-01"}, {"date_from": "not a date"}):
        res = client.post(f"{FOOTPRINTS}/import", json={"data": doc, **bad}, headers=me["headers"])
        assert res.status_code == 422


def test_import_too_many_points_400(make_import, me, monkeypatch):
    monkeypatch.setattr(parsers, "MAX_POINTS", 2)
    doc = gpx(trkpts=[(35.0, 135.7 + i / 1000, f"2024-01-01T00:0{i}:00Z") for i in range(3)])
    assert "at most 2 points" in make_import(me, doc, expect=400)["detail"]


@pytest.mark.parametrize("body", [
    {},                                                   # data missing
    {"data": None},
    {"data": 42},
    {"data": {"locations": []}, "visibility": "public"},
    {"data": {"locations": []}, "title": "x" * 81},
])
def test_import_validation_422(client, visitor, body):
    assert client.post(f"{FOOTPRINTS}/import", json=body, headers=visitor).status_code == 422


def test_import_points_mode(client, make_import, me):
    """One trip picked on the device: only its points are sent (docs/design/trip-import.md)."""
    points = [
        pt(34.4090, 133.2050, "2025-08-12T06:00:00Z", "visit", "Test station"),
        pt(34.4095, 133.2060, "2025-08-12T06:10:00Z"),
        pt(34.4100, 133.2070, "2025-08-13T01:00:00Z"),
    ]
    body = make_import(me, None, points=points, source="google_device", visibility="private")
    imp = body["import"]
    assert set(imp) == IMPORT_KEYS
    assert imp["source"] == "google_device" and imp["visibility"] == "private"
    assert imp["point_count"] == 3 and imp["visit_count"] == 1
    assert imp["started_at"] == "2025-08-12T06:00:00.000Z" and imp["ended_at"] == "2025-08-13T01:00:00.000Z"
    assert imp["title"] == "Footprints · Aug 12–13, 2025" and imp["utc_offset_hours"] == 9
    assert body["stats"] == {"detected_format": "google_device", "points": 3, "visits": 1, "paths": 2, "skipped": 0}
    trail = trail_by_id(trails(client, me["headers"], user_ids=me["id"]), imp["id"])
    assert [p["place_name"] for p in trail["points"]] == ["Test station", None, None]


def test_import_points_mode_cap_400(make_import, me, monkeypatch):
    monkeypatch.setattr(parsers, "MAX_POINTS", 2)
    pts = [pt(35.0, 135.7 + i / 1000, f"2024-01-01T00:0{i}:00Z") for i in range(3)]
    assert "at most 2 points" in make_import(me, None, expect=400, points=pts, source="gpx")["detail"]


GOOD_POINT = {"lat": 35.0, "lng": 135.7, "t": "2024-01-01T00:00:00Z", "kind": "path"}


@pytest.mark.parametrize("body", [
    {"points": [GOOD_POINT]},                                                  # source missing
    {"points": [GOOD_POINT], "source": "seed"},                                # not a file format
    {"points": [], "source": "gpx"},                                           # no points
    {"points": [GOOD_POINT], "source": "gpx", "data": "<gpx></gpx>"},          # both modes
    {"points": [GOOD_POINT], "source": "gpx", "date_from": "2024-01-01"},      # range is for data only
    {"points": [{**GOOD_POINT, "lat": 91}], "source": "gpx"},
    {"points": [{**GOOD_POINT, "lng": -181}], "source": "gpx"},
    {"points": [{**GOOD_POINT, "lat": 0, "lng": 0}], "source": "gpx"},
    {"points": [{**GOOD_POINT, "t": "2024-01-01T00:00:00"}], "source": "gpx"},  # no offset
    {"points": [{**GOOD_POINT, "t": 1704067200000}], "source": "gpx"},
    {"points": [{**GOOD_POINT, "kind": "stop"}], "source": "gpx"},
    {"points": [{**GOOD_POINT, "place_name": "x" * 201}], "source": "gpx"},
    {"points": [{k: v for k, v in GOOD_POINT.items() if k != "t"}], "source": "gpx"},
])
def test_import_points_mode_validation_422(client, visitor, body):
    assert client.post(f"{FOOTPRINTS}/import", json=body, headers=visitor).status_code == 422


def test_import_makes_owner_a_frequent_local(client, me, make_import):
    """Imported footprints feed the role rule (ARCHITECTURE §1 rule 3)."""
    nagasaki = (32.7448, 129.8737)
    ctx = context(client, me["headers"], *nagasaki)
    assert ctx["role"] == "traveler"
    wpts = [(nagasaki[0], nagasaki[1], f"2024-02-0{d}T03:00:00Z", "Megane Bridge") for d in (1, 2, 3, 4)]
    make_import(me, gpx(wpts=wpts), visibility="private")
    ctx = context(client, me["headers"], *nagasaki)
    assert ctx["role"] == "local" and ctx["reason"] == "frequent"


# ---- PATCH / DELETE /footprints/imports/{id} ---------------------------------------------
@pytest.fixture
def friend_trip(make_import, friend):
    doc = gpx(wpts=[(35.0, 135.7, "2024-05-05T03:00:00Z", "Test spot")],
              trkpts=[(35.001, 135.7, "2024-05-05T03:10:00Z")])
    return make_import(friend, doc, title="Original title")["import"]


def test_patch_rename_and_visibility(client, me, friend, friend_trip):
    url = f"{FOOTPRINTS}/imports/{friend_trip['id']}"
    res = client.patch(url, json={"title": "  New title  "}, headers=friend["headers"])
    assert res.status_code == 200
    imp = res.json()["import"]
    assert set(res.json()) == {"import"} and set(imp) == IMPORT_KEYS
    assert imp["title"] == "New title" and imp["visibility"] == "friends"
    assert imp["id"] in {t["id"] for t in trails(client, me["headers"])}

    res = client.patch(url, json={"visibility": "private"}, headers=friend["headers"])
    assert res.json()["import"]["visibility"] == "private" and res.json()["import"]["title"] == "New title"
    assert imp["id"] not in {t["id"] for t in trails(client, me["headers"])}

    res = client.patch(url, json={}, headers=friend["headers"])  # nothing to change
    assert res.status_code == 200 and res.json()["import"]["visibility"] == "private"


def test_patch_permissions_and_validation(client, me, friend, stranger, friend_trip):
    url = f"{FOOTPRINTS}/imports/{friend_trip['id']}"
    assert client.patch(url, json={"title": "hack"}, headers=me["headers"]).status_code == 403  # friend
    assert client.patch(url, json={"title": "hack"}, headers=stranger["headers"]).status_code == 404  # not visible
    missing = client.patch(f"{FOOTPRINTS}/imports/imp_missing", json={"title": "x"}, headers=friend["headers"])
    assert missing.status_code == 404
    for body in ({"title": "   "}, {"title": "x" * 81}, {"visibility": "everyone"}, {"title": 5}):
        assert client.patch(url, json=body, headers=friend["headers"]).status_code == 422
    mine = client.get(f"{FOOTPRINTS}/imports", headers=friend["headers"]).json()["imports"]
    assert next(i for i in mine if i["id"] == friend_trip["id"])["title"] == "Original title"


def test_delete_import(client, db, me, friend, friend_trip):
    url = f"{FOOTPRINTS}/imports/{friend_trip['id']}"
    assert client.delete(url, headers=me["headers"]).status_code == 403
    assert client.delete(url, headers=friend["headers"]).json() == {"ok": True}
    assert client.delete(url, headers=friend["headers"]).status_code == 404
    assert service.list_points(db, friend_trip["id"]) == []  # points cascade
    assert friend_trip["id"] not in {t["id"] for t in trails(client, friend["headers"])}
