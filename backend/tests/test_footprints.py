"""footprints feature: parsers (pure) + every endpoint in docs/API.md "footprints"."""
import json
from pathlib import Path

import pytest

from backend.app.core import config
from backend.app.core.areas import preset_by_id
from backend.app.core.geo import haversine_m
from backend.app.core.ids import parse_iso
from backend.app.features.footprints import parsers, seed as fp_seed, service
from backend.app.features.users import service as users_service
from conftest import API, context

FOOTPRINTS = f"{API}/footprints"
SAMPLES = Path(__file__).resolve().parents[2] / "samples" / "google-timeline"
FUSHIMI = (34.9671, 135.7727)
DEMACHI = (35.0300, 135.7720)
ONOMICHI = (34.4090, 133.2050)
GION = (35.0037, 135.7788)
ARASHIYAMA = (35.0094, 135.6668)
SHIMOKITA = (35.6618, 139.6675)
IMPORT_KEYS = {"id", "user", "title", "source", "started_at", "ended_at", "point_count",
               "visit_count", "visibility", "created_at", "utc_offset_hours"}
TRAIL_KEYS = IMPORT_KEYS | {"points", "hidden_point_count", "hint"}
USER_KEYS = {"id", "display_name", "avatar", "color", "account_type"}
POINT_KEYS = {"lat", "lng", "t", "kind", "place_name"}
MEMORY_KEYS = {"user", "import_id", "import_title", "place_name", "lat", "lng", "recorded_at", "distance_m"}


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


def memories(client, headers, lat, lng, **params):
    res = client.get(f"{FOOTPRINTS}/nearby-memories", params={"lat": lat, "lng": lng, **params}, headers=headers)
    assert res.status_code == 200, res.text
    return res.json()["memories"]


@pytest.fixture
def make_import(client, auth, db):
    """make_import(user_id, data, **body) -> response JSON; deletes everything it created afterwards."""
    created = []

    def _make(user_id, data, expect=201, **body):
        payload = dict(body) if data is None else {"data": data, **body}  # None: points mode
        res = client.post(f"{FOOTPRINTS}/import", json=payload, headers=auth(user_id))
        assert res.status_code == expect, res.text
        if expect == 201:
            created.append(res.json()["import"]["id"])
        return res.json()

    yield _make
    for imp_id in created:
        db.execute("DELETE FROM footprint_imports WHERE id = ?", (imp_id,))
    db.commit()


# =============================================================================
# parsers.py (pure functions)
# =============================================================================
@pytest.mark.parametrize("name,fmt", [
    ("jay_kyoto_2023_semantic.json", "google_semantic"),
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


def test_canonical_kyoto_sample_story():
    points = parsers.parse(sample("jay_kyoto_2023_semantic.json"))["points"]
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
# ---- seed ---------------------------------------------------------------------
def test_seed_imports(client, db):
    rows = {r["id"]: dict(r) for r in db.execute("SELECT * FROM footprint_imports")}
    jay = rows[fp_seed.JAY_KYOTO]
    assert (jay["user_id"], jay["title"], jay["source"], jay["visibility"]) == \
        ("u_jay", "Kyoto in autumn, 2023", "google_semantic", "friends")
    assert jay["started_at"].startswith("2023-11-18") and jay["ended_at"].startswith("2023-11-20")
    assert jay["point_count"] == db.execute(
        "SELECT COUNT(*) FROM footprint_points WHERE import_id = ?", (fp_seed.JAY_KYOTO,)).fetchone()[0]
    assert rows[fp_seed.LEO_PRIVATE]["visibility"] == "private"
    assert rows[fp_seed.AN_ONOMICHI]["source"] == "gpx"
    tokyo_days = {r[0][:10] for r in db.execute(
        "SELECT recorded_at FROM footprint_points WHERE import_id = ?", (fp_seed.AN_TOKYO,))}
    assert len(tokyo_days) >= 20 and all(d.startswith("2026") for d in tokyo_days)


def test_seeded_trips_keep_their_place_names(db):
    """The seed reads the sample files through the real parser, place names included."""
    names = [r[0] for r in db.execute("SELECT DISTINCT place_name FROM footprint_points WHERE place_name IS NOT NULL")]
    assert "Fushimi Inari Taisha" in names and "Onomichi Slope Books" in names


def test_seed_gives_an_frequent_days_in_kichijoji(client, auth, db):
    # Kichijoji is within HOME_RADIUS_M of An's home, so the context says reason=home;
    # her 7 seeded days there would make her a 'frequent' local on their own.
    ctx = context(client, auth("u_an"), 35.7030, 139.5798)
    assert ctx["role"] == "local"
    days = users_service.count_footprint_days_near(db, "u_an", 35.7030, 139.5798, config.FREQUENT_RADIUS_M)
    assert days >= config.FREQUENT_MIN_DAYS


def test_seed_friends_trips(client, db):
    expected = {
        fp_seed.JAY_TOKYO: ("u_jay", "Tokyo layover, winter 2024", {"2024-12-14", "2024-12-15"}),
        fp_seed.MIKA_TOKYO: ("u_mika", "Cherry blossoms in Tokyo with An, 2025", {"2025-04-05", "2025-04-06"}),
        fp_seed.AN_KYOTO: ("u_an", "Kyoto with Mika, autumn 2025", {"2025-10-25", "2025-10-26", "2025-10-27"}),
    }
    for imp_id, (user_id, title, days) in expected.items():
        row = db.execute("SELECT user_id, title, visibility FROM footprint_imports WHERE id = ?",
                         (imp_id,)).fetchone()
        assert (row["user_id"], row["title"], row["visibility"]) == (user_id, title, "friends")
        local_days = {parsers.local_date(parse_iso(p["recorded_at"]), offset_hours=9).isoformat()
                      for p in service.list_points(db, imp_id)}
        assert local_days == days
    names = {p["place_name"] for p in service.list_points(db, fp_seed.AN_KYOTO)}
    assert {"Demachiyanagi Station", "Nishijin Textile Center", "Shimogamo Shrine (Tadasu no Mori)"} <= names


def test_an_never_made_it_to_fushimi(db):
    """Story rule: An's 2025 trip skipped Fushimi, so Jay's capsule is her first find in the demo."""
    fushimi = preset_by_id("kyoto_fushimi")
    rows = db.execute("SELECT lat, lng FROM footprint_points WHERE user_id = 'u_an'").fetchall()
    assert not [r for r in rows if haversine_m(fushimi["lat"], fushimi["lng"], r["lat"], r["lng"]) <= 1500]


@pytest.mark.parametrize("preset", ["kyoto_demachi", "kyoto_fushimi", "kyoto_nishijin"])
def test_an_kyoto_trip_keeps_her_a_traveler_in_kyoto(client, auth, preset):
    p = preset_by_id(preset)
    ctx = context(client, auth("u_an"), p["lat"], p["lng"])
    assert (ctx["role"], ctx["reason"]) == ("traveler", "away")


@pytest.mark.parametrize("user_id", ["u_jay", "u_mika"])
def test_friends_tokyo_trips_keep_them_travelers_in_tokyo(client, auth, user_id):
    for lat, lng in (SHIMOKITA, (35.6689, 139.6795), (35.6717, 139.6949), (35.6930, 139.6997)):
        assert context(client, auth(user_id), lat, lng)["role"] == "traveler", (user_id, lat, lng)


def test_friends_memories_and_trails_at_an_home(client, auth):
    result = memories(client, auth("u_an"), *SHIMOKITA)
    by_user = {}
    for m in result:
        by_user.setdefault(m["user"]["id"], set()).add(m["import_id"])
    assert by_user.get("u_jay") == {fp_seed.JAY_TOKYO} and by_user.get("u_mika") == {fp_seed.MIKA_TOKYO}
    names = {m["place_name"] for m in result}
    assert {"Yoyogi-Uehara Station", "Kitazawagawa Ryokudo (cherry blossom path)"} <= names
    drawn = {t["id"]: t for t in trails(client, auth("u_an"), **at(SHIMOKITA))}
    for imp_id in (fp_seed.JAY_TOKYO, fp_seed.MIKA_TOKYO):
        assert drawn[imp_id]["points"], imp_id  # within 5 km of home
    assert drawn[fp_seed.JAY_KYOTO]["points"] == []  # Kyoto is still only a hint from Tokyo


# ---- GET /footprints ------------------------------------------------------------
def test_trails_default_me_and_friends(client, auth):
    result = trails(client, auth("u_an"), **at(GION))
    owners = {t["user"]["id"] for t in result}
    assert owners == {"u_an", "u_jay", "u_mika"}
    trail = trail_by_id(result, fp_seed.JAY_KYOTO)
    assert set(trail) == TRAIL_KEYS
    assert set(trail["user"]) == USER_KEYS and trail["user"]["color"] == "#ea580c"
    assert set(trail["points"][0]) == POINT_KEYS
    times = [p["t"] for p in trail["points"]]
    assert times == sorted(times)
    # under the default budget: every point is either returned or withheld
    assert trail["point_count"] == len(trail["points"]) + trail["hidden_point_count"]


def test_trails_never_include_non_friends_or_private(client, auth):
    for viewer in ("u_an", "u_jay", "u_mika"):
        ids = {t["id"] for t in trails(client, auth(viewer))}
        assert fp_seed.LEO_PRIVATE not in ids
        ids = {t["id"] for t in trails(client, auth(viewer), user_ids="u_leo")}
        assert ids == set()  # non-friend id is silently ignored
    assert [t["id"] for t in trails(client, auth("u_leo"))] == [fp_seed.LEO_PRIVATE]  # owner sees own private
    assert trails(client, auth("u_leo"), user_ids="u_an,u_jay") == []


def test_trails_user_ids_filter(client, auth):
    assert {t["user"]["id"] for t in trails(client, auth("u_an"), user_ids="u_jay")} == {"u_jay"}
    assert {t["user"]["id"] for t in trails(client, auth("u_an"), user_ids=" u_an , u_mika,,u_nobody")} == \
        {"u_an", "u_mika"}
    assert {t["user"]["id"] for t in trails(client, auth("u_an"), user_ids="")} == {"u_an", "u_jay", "u_mika"}


def test_trails_hide_friends_private_imports(client, auth, make_import):
    doc = gpx(trkpts=[(35.0, 135.7, "2024-01-01T00:00:00Z"), (35.001, 135.7, "2024-01-01T00:01:00Z")])
    imp = make_import("u_jay", doc, visibility="private")["import"]
    assert imp["visibility"] == "private"
    assert imp["id"] not in {t["id"] for t in trails(client, auth("u_an"))}
    assert imp["id"] in {t["id"] for t in trails(client, auth("u_jay"))}


def test_trails_bbox(client, auth):
    kyoto = "34.90,135.60,35.10,135.85"
    result = trails(client, auth("u_an"), bbox=kyoto, **at(GION))
    assert {t["user"]["id"] for t in result} == {"u_an", "u_jay", "u_mika"}  # An's own Kyoto trip too
    for t in result:
        assert all(34.90 <= p["lat"] <= 35.10 and 135.60 <= p["lng"] <= 135.85 for p in t["points"])
    assert trails(client, auth("u_an"), bbox="-10,-10,-5,-5") == []
    # a box crossing the antimeridian (minLng > maxLng) still works
    assert trails(client, auth("u_an"), bbox="-10,170,-5,-170") == []


@pytest.mark.parametrize("bbox", ["1,2,3", "a,b,c,d", "35,135,34,136", "0,0,95,10", "0,-200,1,1"])
def test_trails_bad_bbox_400(client, auth, bbox):
    res = client.get(FOOTPRINTS, params={"bbox": bbox}, headers=auth("u_an"))
    assert res.status_code == 400 and "bbox" in res.json()["detail"]


def test_trails_max_points_keeps_visits(client, auth):
    full = trail_by_id(trails(client, auth("u_an"), **at(GION)), fp_seed.JAY_KYOTO)
    thin = trail_by_id(trails(client, auth("u_an"), max_points=30, **at(GION)), fp_seed.JAY_KYOTO)
    visits = [p for p in full["points"] if p["kind"] == "visit"]
    assert len(full["points"]) > 30 >= len(thin["points"]) >= len(visits)
    assert [p for p in thin["points"] if p["kind"] == "visit"] == visits
    assert thin["point_count"] == full["point_count"]  # stored total, not the sample size
    # downsampling applies to the returned points only: the withheld count is unchanged
    assert thin["hidden_point_count"] == full["hidden_point_count"] > 0


@pytest.mark.parametrize("value", [0, 9, 20001, "many"])
def test_trails_max_points_validation(client, auth, value):
    assert client.get(FOOTPRINTS, params={"max_points": value}, headers=auth("u_an")).status_code == 422


# ---- GET /footprints: unlock on site (ARCHITECTURE §1) ----------------------------
def _withheld_hint(points, position):
    """Expected (count, hint lat, hint lng) for the points farther than 5 km from position."""
    far = [p for p in points if haversine_m(position[0], position[1], p["lat"], p["lng"]) > 5000]
    lat = sum(p["lat"] for p in far) / len(far)
    lng = sum(p["lng"] for p in far) / len(far)
    return len(far), round(round(lat / 0.1) * 0.1, 6), round(round(lng / 0.1) * 0.1, 6)


def _on_grid(value):
    return abs(value * 10 - round(value * 10)) < 1e-6


def test_own_trails_are_never_gated(client, auth):
    for params in ({}, at(GION), at(ONOMICHI)):
        own = [t for t in trails(client, auth("u_an"), **params) if t["user"]["id"] == "u_an"]
        assert {t["id"] for t in own} == {fp_seed.AN_TOKYO, fp_seed.AN_KYOTO, fp_seed.AN_ONOMICHI}
        for t in own:
            assert t["hidden_point_count"] == 0 and t["hint"] is None
            assert len(t["points"]) > 0
    onomichi = trail_by_id(trails(client, auth("u_an"), **at(SHIMOKITA)), fp_seed.AN_ONOMICHI)
    assert len(onomichi["points"]) == onomichi["point_count"]  # 600 km away, all returned


def test_friend_trail_far_away_is_only_a_hint(client, auth):
    for params in ({}, at(SHIMOKITA)):  # no position, or in Tokyo
        jay = trail_by_id(trails(client, auth("u_an"), **params), fp_seed.JAY_KYOTO)
        assert set(jay) == TRAIL_KEYS
        assert jay["points"] == []
        assert jay["hidden_point_count"] == jay["point_count"] > 0
        assert jay["title"] == "Kyoto in autumn, 2023" and jay["user"]["id"] == "u_jay"
        # mean of the trip (34.995, 135.755) rounded to 0.1 degree: not the exact spot
        assert jay["hint"] == {"lat": 35.0, "lng": 135.8, "area_label": "Kyoto · Gion"}
    for t in trails(client, auth("u_an")):  # every friend trail without a position
        if t["user"]["id"] != "u_an":
            assert t["points"] == [] and t["hint"] and _on_grid(t["hint"]["lat"]) and _on_grid(t["hint"]["lng"])


def test_friend_trail_nearby_returns_points_within_5_km(client, auth, db):
    stored = service.list_points(db, fp_seed.JAY_KYOTO)
    jay = trail_by_id(trails(client, auth("u_an"), **at(GION)), fp_seed.JAY_KYOTO)
    near = [(p["lat"], p["lng"], p["recorded_at"]) for p in stored
            if haversine_m(GION[0], GION[1], p["lat"], p["lng"]) <= 5000]
    assert [(p["lat"], p["lng"], p["t"]) for p in jay["points"]] == near
    count, hint_lat, hint_lng = _withheld_hint(stored, GION)
    assert jay["hidden_point_count"] == count == len(stored) - len(near) > 0  # Arashiyama is ~10 km away
    assert (jay["hint"]["lat"], jay["hint"]["lng"]) == (hint_lat, hint_lng)
    assert jay["hint"]["area_label"].startswith("Kyoto")


@pytest.mark.parametrize("params,code", [
    ({"lat": 35.0}, 400), ({"lng": 135.7}, 400),
    ({"lat": 91, "lng": 0}, 422), ({"lat": 0, "lng": 181}, 422), ({"lat": "x", "lng": 0}, 422),
])
def test_trails_position_validation(client, auth, params, code):
    assert client.get(FOOTPRINTS, params=params, headers=auth("u_an")).status_code == code


def _box(lat, lng, half):
    return f"{lat - half},{lng - half},{lat + half},{lng + half}"


def test_trails_bbox_and_gating_combined(client, auth, db):
    box = (34.99, 135.65, 35.03, 135.70)  # around Arashiyama
    bbox = ",".join(str(x) for x in box)
    stored = service.list_points(db, fp_seed.JAY_KYOTO)
    in_box = [p for p in stored if box[0] <= p["lat"] <= box[2] and box[1] <= p["lng"] <= box[3]]
    assert in_box
    # standing in Arashiyama: everything in the box is returned (all within 5 km);
    # the withheld count and hint still cover the whole trail, not just the box
    jay = trail_by_id(trails(client, auth("u_an"), bbox=bbox, **at(ARASHIYAMA)), fp_seed.JAY_KYOTO)
    assert len(jay["points"]) == len(in_box)
    count, hint_lat, hint_lng = _withheld_hint(stored, ARASHIYAMA)
    assert jay["hidden_point_count"] == count > 0
    assert (jay["hint"]["lat"], jay["hint"]["lng"]) == (hint_lat, hint_lng)


def test_withheld_summary_ignores_bbox(client, auth):
    """Regression: shrinking the bbox must not reveal where withheld points are."""
    for position in (None, GION, ARASHIYAMA, SHIMOKITA):
        params = at(position) if position else {}
        whole = trail_by_id(trails(client, auth("u_an"), **params), fp_seed.JAY_KYOTO)
        assert whole["hint"] and whole["hidden_point_count"] > 0
        hint = whole["hint"]
        for bbox in (None, "34.90,135.60,35.10,135.85", "30,130,40,140",
                     _box(hint["lat"], hint["lng"], 0.01), _box(hint["lat"], hint["lng"], 0.0001)):
            extra = {"bbox": bbox} if bbox else {}
            jay = trail_by_id(trails(client, auth("u_an"), **params, **extra), fp_seed.JAY_KYOTO)
            assert jay is not None, (position, bbox)  # the hint is inside every one of these boxes
            assert (jay["hidden_point_count"], jay["hint"]) == (whole["hidden_point_count"], hint), (position, bbox)


def test_tiny_bbox_around_a_withheld_point_omits_the_trail(client, auth, db):
    """Presence in the response cannot be used to probe for withheld points either."""
    stored = service.list_points(db, fp_seed.JAY_KYOTO)
    far = next(p for p in stored if p["place_name"] == "Arashiyama Bamboo Grove")
    assert haversine_m(GION[0], GION[1], far["lat"], far["lng"]) > 5000
    for params in ({}, at(GION)):
        hint = trail_by_id(trails(client, auth("u_an"), **params), fp_seed.JAY_KYOTO)["hint"]
        bbox = _box(far["lat"], far["lng"], 0.001)
        assert not (abs(hint["lat"] - far["lat"]) < 0.001 and abs(hint["lng"] - far["lng"]) < 0.001)
        assert trail_by_id(trails(client, auth("u_an"), bbox=bbox, **params), fp_seed.JAY_KYOTO) is None


def test_trail_included_by_hint_across_the_antimeridian_bbox(client, auth, make_import):
    fiji = gpx(trkpts=[(-17.0, 179.8, "2024-06-01T00:00:00Z"), (-17.0, -179.6, "2024-06-01T01:00:00Z")])
    imp = make_import("u_jay", fiji)["import"]  # hint (-17.0, -179.9)
    ids = {t["id"] for t in trails(client, auth("u_an"), user_ids="u_jay", bbox="-18,179,-16,-179")}
    assert imp["id"] in ids  # box crossing the antimeridian contains the hint
    ids = {t["id"] for t in trails(client, auth("u_an"), user_ids="u_jay", bbox="-18,179.7,-16,179.9")}
    assert imp["id"] not in ids  # contains a withheld point (179.8), not the hint


def test_trail_omitted_when_bbox_excludes_everything(client, auth):
    tokyo = "35.60,139.50,35.75,139.80"
    for params in ({}, at(SHIMOKITA), at(GION)):
        ids = {t["id"] for t in trails(client, auth("u_an"), bbox=tokyo, **params)}
        # Kyoto / Onomichi trips have nothing in this box (no point, no hint): omitted
        assert ids == {fp_seed.AN_TOKYO, fp_seed.JAY_TOKYO, fp_seed.MIKA_TOKYO}


def test_hint_across_the_antimeridian(client, auth, make_import):
    fiji = gpx(trkpts=[(-17.0, 179.8, "2024-06-01T00:00:00Z"), (-17.0, -179.6, "2024-06-01T01:00:00Z")])
    imp = make_import("u_jay", fiji)["import"]
    trail = trail_by_id(trails(client, auth("u_an"), user_ids="u_jay"), imp["id"])
    assert trail["points"] == [] and trail["hidden_point_count"] == 2
    assert (trail["hint"]["lat"], trail["hint"]["lng"]) == (-17.0, -179.9)  # mean 180.1 on 0..360, not 0.1
    assert trail["hint"]["area_label"] == "-17.000, -179.900"
    near = trail_by_id(trails(client, auth("u_an"), user_ids="u_jay", lat=-17.0, lng=179.81), imp["id"])
    assert [p["lng"] for p in near["points"]] == [179.8] and near["hidden_point_count"] == 1
    assert (near["hint"]["lat"], near["hint"]["lng"]) == (-17.0, -179.6)


# ---- GET /footprints/imports ------------------------------------------------------
def test_my_imports_only_mine(client, auth):
    imports = client.get(f"{FOOTPRINTS}/imports", headers=auth("u_an")).json()["imports"]
    assert [i["id"] for i in imports] == [fp_seed.AN_TOKYO, fp_seed.AN_KYOTO, fp_seed.AN_ONOMICHI]  # newest first
    assert all(set(i) == IMPORT_KEYS and i["user"]["id"] == "u_an" for i in imports)
    leo = client.get(f"{FOOTPRINTS}/imports", headers=auth("u_leo")).json()["imports"]
    assert [i["id"] for i in leo] == [fp_seed.LEO_PRIVATE]
    assert client.get(f"{FOOTPRINTS}/imports", headers=auth("u_m_kamo")).json() == {"imports": []}


def test_imports_carry_the_trip_utc_offset(client, auth):
    imports = client.get(f"{FOOTPRINTS}/imports", headers=auth("u_an")).json()["imports"]
    assert {i["id"]: i["utc_offset_hours"] for i in imports} == \
        {fp_seed.AN_TOKYO: 9, fp_seed.AN_KYOTO: 9, fp_seed.AN_ONOMICHI: 9}
    for trail in trails(client, auth("u_an")):
        assert trail["utc_offset_hours"] == 9  # every seed trip is in Japan


def test_utc_offset_from_mean_longitude_and_across_antimeridian(client, auth, make_import):
    sf = gpx(trkpts=[(37.77, -122.42, "2024-03-01T06:00:00Z"), (37.78, -122.41, "2024-03-01T07:00:00Z")])
    imp = make_import("u_leo", sf, visibility="private")["import"]
    assert imp["utc_offset_hours"] == -8 and imp["title"] == "Footprints · Feb 29, 2024"
    fiji = gpx(trkpts=[(-17.0, 179.5, "2024-06-01T00:00:00Z"), (-17.0, -179.5, "2024-06-01T01:00:00Z")])
    imp = make_import("u_leo", fiji, visibility="private")["import"]
    assert imp["utc_offset_hours"] == 12  # mean longitude 180, not 0
    listed = {i["id"]: i for i in client.get(f"{FOOTPRINTS}/imports", headers=auth("u_leo")).json()["imports"]}
    assert listed[imp["id"]]["utc_offset_hours"] == 12


def test_service_never_commits(client, db):
    doc = gpx(trkpts=[(35.0, 135.7, "2024-01-01T00:00:00Z")])
    points = parsers.parse(doc)["points"]
    imp_id = service.create_import(db, "u_leo", points, source="gpx", visibility="private")
    service.update_import(db, imp_id, {"title": "Renamed"})
    db.rollback()
    assert service.get_import(db, imp_id) is None
    seeded = fp_seed.LEO_PRIVATE
    service.delete_import(db, seeded)
    db.rollback()
    assert service.get_import(db, seeded) is not None


# ---- POST /footprints/import --------------------------------------------------------
def test_import_semantic_sample_with_default_title(client, auth, make_import, db):
    body = make_import("u_mika", sample("jay_kyoto_2023_semantic.json"), filename="2023_NOVEMBER.json")
    imp, stats = body["import"], body["stats"]
    assert set(body) == {"import", "stats"}
    assert set(imp) == IMPORT_KEYS and imp["user"]["id"] == "u_mika"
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
    assert imp["id"] in [i["id"] for i in client.get(f"{FOOTPRINTS}/imports", headers=auth("u_mika")).json()["imports"]]
    assert imp["id"] in {t["id"] for t in trails(client, auth("u_an"))}


@pytest.mark.parametrize("name,fmt", [
    ("sample_records.json", "google_records"),
    ("sample_device_timeline.json", "google_device"),
    ("sample_ios_timeline.json", "google_ios"),
    ("sample_route.gpx", "gpx"),
])
def test_import_every_format(make_import, name, fmt):
    body = make_import("u_leo", sample(name), title="  Test   import ", visibility="private")
    assert body["stats"]["detected_format"] == fmt and body["import"]["source"] == fmt
    assert body["import"]["title"] == "Test import"  # whitespace normalised
    assert body["import"]["visibility"] == "private"
    assert body["import"]["point_count"] == body["stats"]["points"] > 0


def test_import_blank_title_uses_default(make_import):
    doc = gpx(trkpts=[(35.0, 135.7, "2024-03-01T01:00:00Z"), (35.001, 135.7, "2024-03-01T02:00:00Z")])
    assert make_import("u_leo", doc, title="   ")["import"]["title"] == "Footprints · Mar 1, 2024"


def test_import_json_string_payload(make_import):
    data = json.dumps(records({"latitudeE7": 350000000, "longitudeE7": 1357000000, "timestamp": "2024-01-01T00:00:00Z"}))
    assert make_import("u_leo", data)["stats"]["detected_format"] == "google_records"


@pytest.mark.parametrize("name,fmt", [
    ("jay_kyoto_2023_semantic.json", "google_semantic"),
    ("sample_device_timeline.json", "google_device"),
    ("sample_ios_timeline.json", "google_ios"),
])
def test_import_raw_file_text_like_the_web_client(make_import, name, fmt):
    """The web client sends the file's raw text (with a BOM if the file has one) as `data`."""
    text = "\ufeff" + (SAMPLES / name).read_text(encoding="utf-8")
    body = make_import("u_leo", text, filename=name, visibility="private")
    assert body["stats"]["detected_format"] == fmt
    assert body["stats"] == parsers.parse(sample(name))["stats"]  # same result as parsed JSON


@pytest.mark.parametrize("data,needle", [
    ({"hello": "world"}, "Unrecognized file format"),
    ("just some text", "Unrecognized file format"),
    ({"locations": []}, "no usable location records"),
    ('<!DOCTYPE x><gpx/>', "DOCTYPE"),
])
def test_import_bad_data_400(make_import, data, needle):
    detail = make_import("u_leo", data, expect=400)["detail"]
    assert needle in detail


def test_import_skips_out_of_range_entries_instead_of_failing(make_import):
    # NaN / huge minute offsets and out-of-range times used to give 400 / 500 for the whole file.
    data = [
        {"startTime": "2024-04-03T10:40:00.000+09:00", "endTime": "2024-04-03T10:55:00.000+09:00",
         "timelinePath": [{"point": "geo:35.0105,135.7920", "durationMinutesOffsetFromStartTime": "5"},
                          {"point": "geo:35.0100,135.7910", "durationMinutesOffsetFromStartTime": "nan"},
                          {"point": "geo:35.0100,135.7900", "durationMinutesOffsetFromStartTime": "1e12"}]},
        {"startTime": "0001-01-01T00:00:00+01:00", "visit": {"topCandidate": {"placeLocation": "geo:35.01,135.79"}}},
    ]
    stats = make_import("u_leo", data)["stats"]
    assert stats["points"] == 1 and stats["skipped"] == 3


def test_import_date_range_keeps_only_that_trip(make_import):
    # A multi-year export: Kyoto trip in 2023 (UTC+9) + home points in 2024.
    doc = gpx(trkpts=[
        (35.0, 135.70, "2023-11-17T16:00:00Z"),   # 2023-11-18 01:00 local -> kept
        (35.0, 135.71, "2023-11-19T05:00:00Z"),   # kept
        (35.0, 135.72, "2023-11-20T14:30:00Z"),   # 2023-11-20 23:30 local -> kept
        (35.0, 135.73, "2023-11-20T15:30:00Z"),   # 2023-11-21 00:30 local -> dropped
        (35.6, 139.60, "2024-05-01T03:00:00Z"),   # another year -> dropped
    ])
    body = make_import("u_leo", doc, date_from="2023-11-18", date_to="2023-11-20")
    assert body["stats"]["points"] == 3 and body["stats"]["skipped"] == 0
    assert body["import"]["started_at"] == "2023-11-17T16:00:00.000Z"
    assert body["import"]["ended_at"] == "2023-11-20T14:30:00.000Z"
    # only one bound given
    assert make_import("u_leo", doc, date_from="2024-01-01")["stats"]["points"] == 1


def test_import_date_range_cap_applies_after_filter(make_import, monkeypatch):
    monkeypatch.setattr(parsers, "MAX_POINTS", 2)
    doc = gpx(trkpts=[(35.0, 135.7 + i / 1000, f"2024-01-0{i + 1}T03:00:00Z") for i in range(4)])
    assert make_import("u_leo", doc, date_from="2024-01-03")["stats"]["points"] == 2


def test_import_date_range_errors(make_import, client, auth):
    doc = gpx(trkpts=[(35.0, 135.7, "2024-01-01T03:00:00Z")])
    assert "selected date range" in make_import("u_leo", doc, expect=400, date_from="2025-01-01")["detail"]
    for bad in ({"date_from": "2024-02-01", "date_to": "2024-01-01"}, {"date_from": "not a date"}):
        res = client.post(f"{FOOTPRINTS}/import", json={"data": doc, **bad}, headers=auth("u_leo"))
        assert res.status_code == 422


def test_import_too_many_points_400(make_import, monkeypatch):
    monkeypatch.setattr(parsers, "MAX_POINTS", 2)
    doc = gpx(trkpts=[(35.0, 135.7 + i / 1000, f"2024-01-01T00:0{i}:00Z") for i in range(3)])
    assert "at most 2 points" in make_import("u_leo", doc, expect=400)["detail"]


@pytest.mark.parametrize("body", [
    {},                                                   # data missing
    {"data": None},
    {"data": 42},
    {"data": {"locations": []}, "visibility": "public"},
    {"data": {"locations": []}, "title": "x" * 81},
])
def test_import_validation_422(client, auth, body):
    assert client.post(f"{FOOTPRINTS}/import", json=body, headers=auth("u_leo")).status_code == 422


def test_import_points_mode(make_import, client, auth):
    """One trip picked on the device: only its points are sent (docs/design/trip-import.md)."""
    points = [
        pt(34.4090, 133.2050, "2025-08-12T06:00:00Z", "visit", "Onomichi Station"),
        pt(34.4095, 133.2060, "2025-08-12T06:10:00Z"),
        pt(34.4100, 133.2070, "2025-08-13T01:00:00Z"),
    ]
    body = make_import("u_leo", None, points=points, source="google_device", visibility="private")
    imp = body["import"]
    assert set(imp) == IMPORT_KEYS
    assert imp["source"] == "google_device" and imp["visibility"] == "private"
    assert imp["point_count"] == 3 and imp["visit_count"] == 1
    assert imp["started_at"] == "2025-08-12T06:00:00.000Z" and imp["ended_at"] == "2025-08-13T01:00:00.000Z"
    assert imp["title"] == "Footprints · Aug 12–13, 2025" and imp["utc_offset_hours"] == 9
    assert body["stats"] == {"detected_format": "google_device", "points": 3, "visits": 1, "paths": 2, "skipped": 0}
    trail = next(tr for tr in client.get(FOOTPRINTS, params={"user_ids": "u_leo"}, headers=auth("u_leo")).json()["trails"]
                 if tr["id"] == imp["id"])
    assert [p["place_name"] for p in trail["points"]] == ["Onomichi Station", None, None]


def test_import_points_mode_cap_400(make_import, monkeypatch):
    monkeypatch.setattr(parsers, "MAX_POINTS", 2)
    pts = [pt(35.0, 135.7 + i / 1000, f"2024-01-01T00:0{i}:00Z") for i in range(3)]
    assert "at most 2 points" in make_import("u_leo", None, expect=400, points=pts, source="gpx")["detail"]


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
def test_import_points_mode_validation_422(client, auth, body):
    assert client.post(f"{FOOTPRINTS}/import", json=body, headers=auth("u_leo")).status_code == 422


def test_import_makes_owner_a_frequent_local(client, auth, make_import):
    """Imported footprints feed the role rule (ARCHITECTURE §1 rule 3)."""
    nagasaki = (32.7448, 129.8737)
    ctx = context(client, auth("u_leo"), *nagasaki)
    assert ctx["role"] == "traveler"
    wpts = [(nagasaki[0], nagasaki[1], f"2024-02-0{d}T03:00:00Z", "Megane Bridge") for d in (1, 2, 3, 4)]
    make_import("u_leo", gpx(wpts=wpts), visibility="private")
    ctx = context(client, auth("u_leo"), *nagasaki)
    assert ctx["role"] == "local" and ctx["reason"] == "frequent"


# ---- PATCH / DELETE /footprints/imports/{id} ---------------------------------------------
@pytest.fixture
def jay_trip(make_import):
    doc = gpx(wpts=[(35.0, 135.7, "2024-05-05T03:00:00Z", "Test spot")],
              trkpts=[(35.001, 135.7, "2024-05-05T03:10:00Z")])
    return make_import("u_jay", doc, title="Original title")["import"]


def test_patch_rename_and_visibility(client, auth, jay_trip):
    url = f"{FOOTPRINTS}/imports/{jay_trip['id']}"
    res = client.patch(url, json={"title": "  New title  "}, headers=auth("u_jay"))
    assert res.status_code == 200
    imp = res.json()["import"]
    assert set(res.json()) == {"import"} and set(imp) == IMPORT_KEYS
    assert imp["title"] == "New title" and imp["visibility"] == "friends"
    assert imp["id"] in {t["id"] for t in trails(client, auth("u_an"))}

    res = client.patch(url, json={"visibility": "private"}, headers=auth("u_jay"))
    assert res.json()["import"]["visibility"] == "private" and res.json()["import"]["title"] == "New title"
    assert imp["id"] not in {t["id"] for t in trails(client, auth("u_an"))}

    res = client.patch(url, json={}, headers=auth("u_jay"))  # nothing to change
    assert res.status_code == 200 and res.json()["import"]["visibility"] == "private"


def test_patch_permissions_and_validation(client, auth, jay_trip):
    url = f"{FOOTPRINTS}/imports/{jay_trip['id']}"
    assert client.patch(url, json={"title": "hack"}, headers=auth("u_an")).status_code == 403  # friend
    assert client.patch(url, json={"title": "hack"}, headers=auth("u_leo")).status_code == 404  # stranger: not visible
    assert client.patch(f"{FOOTPRINTS}/imports/imp_missing", json={"title": "x"}, headers=auth("u_jay")).status_code == 404
    for body in ({"title": "   "}, {"title": "x" * 81}, {"visibility": "everyone"}, {"title": 5}):
        assert client.patch(url, json=body, headers=auth("u_jay")).status_code == 422
    mine = client.get(f"{FOOTPRINTS}/imports", headers=auth("u_jay")).json()["imports"]
    assert next(i for i in mine if i["id"] == jay_trip["id"])["title"] == "Original title"


def test_delete_import(client, auth, db, jay_trip):
    url = f"{FOOTPRINTS}/imports/{jay_trip['id']}"
    assert client.delete(url, headers=auth("u_an")).status_code == 403
    assert client.delete(url, headers=auth("u_jay")).json() == {"ok": True}
    assert client.delete(url, headers=auth("u_jay")).status_code == 404
    assert service.list_points(db, jay_trip["id"]) == []  # points cascade
    assert jay_trip["id"] not in {t["id"] for t in trails(client, auth("u_jay"))}


# ---- GET /footprints/nearby-memories --------------------------------------------------
def test_memories_at_fushimi(client, auth):
    result = memories(client, auth("u_an"), *FUSHIMI)
    assert result, "expected Jay's 2023 Fushimi memories"
    first = result[0]
    assert set(first) == MEMORY_KEYS and set(first["user"]) == USER_KEYS
    assert first["user"]["id"] == "u_jay" and first["place_name"] == "Fushimi Inari Taisha"
    assert first["import_id"] == fp_seed.JAY_KYOTO and first["import_title"] == "Kyoto in autumn, 2023"
    assert first["recorded_at"] == "2023-11-19T05:25:00.000Z" and first["distance_m"] == 0
    distances = [m["distance_m"] for m in result]
    assert distances == sorted(distances) and all(isinstance(d, int) and d <= 1500 for d in distances)


def test_memories_dedupe_keeps_latest_visit(client, auth):
    result = memories(client, auth("u_an"), 34.9646, 135.7822, radius_m=300)
    yotsu = [m for m in result if m["place_name"] == "Yotsutsuji (Mt. Inari viewpoint)"]
    assert len(yotsu) == 1  # Jay stood there twice that afternoon
    assert yotsu[0]["recorded_at"] == "2023-11-19T07:50:00.000Z"  # the later (sunset) one
    keys = [(m["user"]["id"], m["place_name"]) for m in memories(client, auth("u_an"), *DEMACHI)]
    assert len(keys) == len(set(keys))


def test_memories_friends_only_never_self(client, auth):
    # An walked Onomichi herself, but memories only ever show friends.
    assert memories(client, auth("u_an"), *ONOMICHI) == []
    jay_view = memories(client, auth("u_jay"), *ONOMICHI)
    assert jay_view and {m["user"]["id"] for m in jay_view} == {"u_an"}
    # Jay sees Mika and An (friends, An's 2025 trip) in Kyoto but never himself
    assert {m["user"]["id"] for m in memories(client, auth("u_jay"), *DEMACHI)} == {"u_mika", "u_an"}
    # Leo has no friends
    assert memories(client, auth("u_leo"), *DEMACHI) == []


def test_memories_exclude_private_strangers_and_paths(client, auth, make_import):
    spot = (43.0618, 141.3545)  # Sapporo: nobody's seed data is here
    wpt = [(spot[0], spot[1], "2024-07-01T03:00:00Z", "Odori Park")]
    make_import("u_jay", gpx(wpts=wpt), visibility="private")           # friend, but private
    make_import("u_leo", gpx(wpts=wpt), visibility="friends")           # not An's friend
    make_import("u_mika", gpx(trkpts=[(spot[0], spot[1], "2024-07-01T03:00:00Z"),
                                      (spot[0] + 0.001, spot[1], "2024-07-01T03:05:00Z")]))  # paths only
    assert memories(client, auth("u_an"), *spot) == []
    make_import("u_mika", gpx(wpts=wpt))
    result = memories(client, auth("u_an"), *spot)
    assert [(m["user"]["id"], m["place_name"]) for m in result] == [("u_mika", "Odori Park")]


def test_memories_radius_and_limit(client, auth, make_import):
    base = (26.2124, 127.6792)  # Naha
    wpts = [(base[0] + i * 0.0002, base[1], f"2024-08-01T{i // 6:02d}:{(i % 6) * 10:02d}:00Z", f"Spot {i:02d}")
            for i in range(30)]
    wpts.append((base[0], base[1] + 0.05, "2024-08-02T00:00:00Z", "Far away"))  # ~5 km east
    make_import("u_mika", gpx(wpts=wpts))
    result = memories(client, auth("u_an"), *base)
    assert len(result) == 20
    assert [m["place_name"] for m in result[:3]] == ["Spot 00", "Spot 01", "Spot 02"]
    assert "Far away" not in {m["place_name"] for m in result}
    wide = memories(client, auth("u_an"), *base, radius_m=6000)
    assert len(wide) == 20  # still capped
    narrow = memories(client, auth("u_an"), *base, radius_m=10)
    assert [m["place_name"] for m in narrow] == ["Spot 00"]


def test_memories_unnamed_visits_are_kept_per_place(client, auth, make_import):
    spot = (33.5902, 130.4017)  # Fukuoka
    make_import("u_mika", [  # iOS export: visits without names
        {"startTime": "2024-09-01T10:00:00+09:00", "endTime": "2024-09-01T11:00:00+09:00",
         "visit": {"topCandidate": {"placeLocation": f"geo:{spot[0]},{spot[1]}"}}},
        {"startTime": "2024-09-02T10:00:00+09:00", "endTime": "2024-09-02T11:00:00+09:00",
         "visit": {"topCandidate": {"placeLocation": f"geo:{spot[0] + 0.003},{spot[1]}"}}},
    ])
    result = memories(client, auth("u_an"), *spot)
    assert len(result) == 2 and all(m["place_name"] is None for m in result)


@pytest.mark.parametrize("params", [
    {"lat": 34.9}, {"lng": 135.7}, {"lat": 91, "lng": 0}, {"lat": 0, "lng": 181},
    {"lat": 0, "lng": 0, "radius_m": 0}, {"lat": 0, "lng": 0, "radius_m": 60000}, {"lat": "x", "lng": 0},
])
def test_memories_validation_422(client, auth, params):
    assert client.get(f"{FOOTPRINTS}/nearby-memories", params=params, headers=auth("u_an")).status_code == 422
