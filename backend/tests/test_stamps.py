"""Stamps (docs/API.md "stamps", ARCHITECTURE §1 "Stamps").

The scoring and area tests at the top are pure (no database). The API tests build their
own places and reviews inside a test-only stamp area far from every seeded place, so
other tests that add places in the real areas cannot change what they expect.
"""
import itertools
import json
import math

import pytest

from backend.app.core.areas import PRESETS
from backend.app.core.db import transaction
from backend.app.core.geo import haversine_m, offset_point
from backend.app.core.ids import new_id, now_iso
from backend.app.features.discover.seed import PLACES as FIRST_CAST_PLACES
from backend.app.features.discover.service import event_expiry
from backend.app.features.stamps import areas, service
from backend.app.features.stamps.scoring import pick_stamps, place_score, rank_places
from backend.app.seed.kanto.places import PLACES as KANTO_PLACES
from conftest import API, VISITOR_ID


def cand(place_id, category="food", local=(), traveler=()):
    """A scoring candidate from lists of local / traveler ratings."""
    return {"id": place_id, "category": category,
            "local_count": len(local), "local_sum": sum(local),
            "traveler_count": len(traveler), "traveler_sum": sum(traveler)}


def ids(places):
    return [p["id"] for p in places]


# ---- scoring (pure) ------------------------------------------------------------------
def test_score_is_a_weighted_bayesian_average():
    assert place_score(0, 0, 0, 0) is None
    # (2 * 3.5 + 2 * 5) / (2 + 2) and (2 * 3.5 + 5) / (2 + 1)
    assert place_score(1, 5, 0, 0) == 4.25
    assert place_score(0, 0, 1, 5) == 4.0
    # (7 + 2 * 9 + 8) / (2 + 4 + 2)
    assert place_score(2, 9, 2, 8) == 4.125


def test_a_local_review_counts_more_than_a_traveler_review():
    assert place_score(1, 5, 0, 0) > place_score(0, 0, 1, 5)
    # one local 5 and one traveler 1 lean to the local: above the plain mean of 3
    assert place_score(1, 5, 1, 1) > 3.0


def test_one_five_star_review_does_not_beat_a_well_loved_place():
    lone = cand("plc_a", traveler=[5])
    loved = cand("plc_b", local=[5, 4, 5], traveler=[4, 5, 4, 5])
    assert ids(rank_places([lone, loved])) == ["plc_b", "plc_a"]


def test_unreviewed_places_rank_after_badly_reviewed_ones():
    bad = cand("plc_z", traveler=[1])
    none = cand("plc_a")
    assert ids(rank_places([none, bad])) == ["plc_z", "plc_a"]


def test_ties_go_to_the_smaller_id():
    places = [cand("plc_c", local=[4]), cand("plc_a", local=[4]), cand("plc_b", local=[4])]
    assert ids(rank_places(places)) == ["plc_a", "plc_b", "plc_c"]


def test_pick_covers_categories_first_then_fills_by_score():
    places = [
        cand("plc_food1", "food", local=[5, 5, 5]),
        cand("plc_food2", "food", local=[5, 5]),
        cand("plc_food3", "food", local=[5]),
        cand("plc_cafe", "cafe", traveler=[3]),
        cand("plc_nature", "nature", local=[4]),
        cand("plc_shop", "shop", traveler=[2]),
        cand("plc_culture1", "culture", local=[5, 5, 4]),
        cand("plc_culture2", "culture", local=[4, 4]),
    ]
    picked = ids(pick_stamps(places))
    # one per category (best category first), then the best two of the rest
    assert picked == ["plc_food1", "plc_culture1", "plc_nature", "plc_cafe", "plc_shop", "plc_food2"]


def test_pick_stops_at_six_even_with_more_categories():
    cats = ["food", "cafe", "nature", "culture", "shop", "nightlife", "stay", "other"]
    places = [cand(f"plc_{i}", cat, local=[5] * (8 - i)) for i, cat in enumerate(cats)]
    assert ids(pick_stamps(places)) == [f"plc_{i}" for i in range(6)]


def test_pick_takes_every_place_when_there_are_fewer_than_six():
    places = [cand("plc_b", "food"), cand("plc_a", "food", local=[3])]
    assert ids(pick_stamps(places)) == ["plc_a", "plc_b"]
    assert pick_stamps([]) == []


def test_pick_is_deterministic_for_any_input_order():
    places = [cand(f"plc_{i:02d}", ["food", "cafe", "shop"][i % 3], local=[4 + i % 2]) for i in range(12)]
    first = ids(pick_stamps(places))
    assert first == ids(pick_stamps(list(reversed(places))))
    assert len(first) == 6


# ---- areas (pure) --------------------------------------------------------------------
def test_areas_are_far_enough_apart_to_never_share_a_position():
    for a, b in itertools.combinations(areas.STAMP_AREAS, 2):
        gap = haversine_m(a["lat"], a["lng"], b["lat"], b["lng"]) - a["radius_m"] - b["radius_m"]
        assert gap > 2 * areas.COLLECT_RADIUS_M, (a["id"], b["id"], gap)
    assert len({a["id"] for a in areas.STAMP_AREAS}) == len(areas.STAMP_AREAS)


def test_every_seeded_place_lies_in_its_stamp_area():
    expected = {"plc_ooka_": "ookayama_jiyugaoka", "plc_jiyu_": "ookayama_jiyugaoka",
                "plc_shimo_": "central_tokyo", "plc_funa_": "funabashi", "plc_kamo_": "kyoto",
                "plc_nishi_": "kyoto", "plc_fushimi_": "kyoto", "plc_ono_": "onomichi"}
    for place in FIRST_CAST_PLACES + KANTO_PLACES:
        area = areas.area_near(place["lat"], place["lng"], margin_m=0)
        prefix = next(k for k in expected if place["id"].startswith(k))
        assert area is not None and area["id"] == expected[prefix], place["id"]


def test_every_preset_lies_in_a_stamp_area():
    for preset in PRESETS:
        assert areas.area_near(preset["lat"], preset["lng"], margin_m=0) is not None, preset["id"]


def test_area_near_reaches_just_past_the_edge():
    area = areas.area_by_id("onomichi")
    lat, lng = offset_point(area["lat"], area["lng"], area["radius_m"] + 100, 0.0)
    assert areas.area_near(lat, lng, margin_m=0) is None
    assert areas.area_near(lat, lng)["id"] == "onomichi"
    lat, lng = offset_point(area["lat"], area["lng"], area["radius_m"] + 200, 0.0)
    assert areas.area_near(lat, lng) is None


# ---- API (database) -------------------------------------------------------------------
# A test-only area in the mountains of Akita: no seeded place within 100 km.
TEST_AREA = {"id": "test_area", "name": "Test Area", "lat": 40.0, "lng": 140.5, "radius_m": 3000}


def spot(distance_m, bearing_deg=0.0):
    """A point `distance_m` from the test area's centre."""
    return offset_point(TEST_AREA["lat"], TEST_AREA["lng"], distance_m, math.radians(bearing_deg))


@pytest.fixture
def test_area(monkeypatch):
    monkeypatch.setattr(areas, "STAMP_AREAS", areas.STAMP_AREAS + [TEST_AREA])
    return TEST_AREA


@pytest.fixture
def make_place(db):
    """make_place(lat, lng, category='food', local=(), traveler=(), hidden_gem=False, added_by=None)
    -> place id. Inserted directly (m_kamo's place, or with added_by a member's local spot;
    reviews by seed users with a fixed role); deleted after the test with its reviews,
    collections and unlocks (cascade)."""
    created = []

    def _make(lat, lng, category="food", local=(), traveler=(), hidden_gem=False, name=None, added_by=None):
        place_id = new_id("plc")
        with transaction(db):
            db.execute(
                "INSERT INTO places (id, merchant_id, added_by_user_id, name, category, description, lat, lng,"
                " area_label, hidden_gem, tags, photo_url, expires_at, created_at)"
                " VALUES (?, ?, ?, ?, ?, 'A test place', ?, ?, 'Test', ?, '[]', NULL, ?, ?)",
                (place_id, None if added_by else "m_kamo", added_by, name or f"Test place {len(created)}",
                 category, lat, lng, 1 if hidden_gem else 0,
                 event_expiry(1) if category == "event" else None, now_iso()),
            )
            # One review per person and place: enough distinct members for every rating.
            reviewers = iter(["u_an", "u_jay", "u_mika", "u_leo", "u_sora", "u_noor", "u_elena", "u_tomas",
                              "u_haru", "u_yui", "u_kenji", "u_daichi", "u_aoi", "u_megan", "u_sam"])
            for role, ratings in (("local", local), ("traveler", traveler)):
                for rating in ratings:
                    db.execute(
                        "INSERT INTO reviews (id, place_id, user_id, rating, body, author_role, created_at)"
                        " VALUES (?, ?, ?, ?, 'Test review', ?, ?)",
                        (new_id("rev"), place_id, next(reviewers), rating, role, now_iso()),
                    )
        created.append(place_id)
        return place_id

    yield _make
    db.rollback()
    with transaction(db):
        for place_id in created:
            db.execute("DELETE FROM places WHERE id = ?", (place_id,))


@pytest.fixture
def collector(visitor, db):
    """The visitor account with no stamps collected (before and after the test)."""
    def clear():
        db.rollback()
        with transaction(db):
            db.execute("DELETE FROM stamp_collections WHERE user_id = ?", (VISITOR_ID,))
    clear()
    yield visitor
    clear()


def check(client, headers, lat, lng):
    res = client.post(f"{API}/stamps/check", json={"lat": lat, "lng": lng}, headers=headers)
    assert res.status_code == 200, res.text
    return res.json()


def area_of(client, headers, area_id):
    res = client.get(f"{API}/stamps", headers=headers)
    assert res.status_code == 200, res.text
    return next(a for a in res.json()["areas"] if a["id"] == area_id)


AREA_KEYS = {"id", "name", "lat", "lng", "radius_m", "total", "collected_count", "complete",
             "completed_at", "stamps"}
STAMP_KEYS = {"place_id", "name", "category", "collected_at"}


def test_list_shows_every_area_and_reveals_no_stamp(client, collector):
    res = client.get(f"{API}/stamps", headers=collector)
    assert res.status_code == 200, res.text
    listed = res.json()["areas"]
    assert [a["id"] for a in listed] == ["ookayama_jiyugaoka", "central_tokyo", "funabashi", "kyoto", "onomichi"]
    for area in listed:
        assert set(area) == AREA_KEYS
        assert area["total"] == 6  # every seeded area has at least six places
        assert (area["collected_count"], area["complete"], area["completed_at"], area["stamps"]) == (0, False, None, [])
    assert "plc_" not in res.text  # nothing collected: no place is named


def test_check_outside_every_area(client, collector):
    assert check(client, collector, 43.06, 141.35) == {"collected": [], "area": None}  # Sapporo


def test_check_rejects_bad_coordinates(client, collector):
    res = client.post(f"{API}/stamps/check", json={"lat": 91, "lng": 0}, headers=collector)
    assert res.status_code == 422


def test_collect_a_stamp_on_site(client, collector, test_area, make_place):
    lat, lng = spot(0)
    place = make_place(lat, lng, "nature", local=[5, 5], name="Test waterfall")
    far = make_place(*spot(1500, 90), "food", local=[4])

    # inside the area, but more than 150 m from both stamps: progress only, nothing named
    res = client.post(f"{API}/stamps/check", json=dict(zip(("lat", "lng"), spot(800, 180))), headers=collector)
    assert res.status_code == 200
    body = res.json()
    assert body["collected"] == []
    assert body["area"]["id"] == "test_area"
    assert (body["area"]["total"], body["area"]["collected_count"]) == (2, 0)
    assert place not in res.text and far not in res.text

    # 100 m away: collected
    body = check(client, collector, *offset_point(lat, lng, 100, 1.0))
    assert [s["place_id"] for s in body["collected"]] == [place]
    stamp = body["collected"][0]
    assert set(stamp) == STAMP_KEYS
    assert (stamp["name"], stamp["category"]) == ("Test waterfall", "nature")
    assert stamp["collected_at"].endswith("Z")
    assert set(body["area"]) == AREA_KEYS
    assert (body["area"]["collected_count"], body["area"]["complete"]) == (1, False)
    assert body["area"]["stamps"] == [stamp]
    assert far not in json.dumps(body)

    # again: nothing new, same progress
    again = check(client, collector, lat, lng)
    assert again["collected"] == []
    assert again["area"]["stamps"] == [stamp]
    assert area_of(client, collector, "test_area")["stamps"] == [stamp]


def test_out_of_range_by_a_few_metres(client, collector, test_area, make_place):
    lat, lng = spot(0)
    make_place(lat, lng, local=[5])
    body = check(client, collector, *offset_point(lat, lng, 160, 0.0))
    assert body["collected"] == [] and body["area"]["collected_count"] == 0


def test_collect_from_just_outside_the_area(client, collector, test_area, make_place):
    """A stamp near the edge can be collected from a position just outside the circle."""
    lat, lng = spot(TEST_AREA["radius_m"] - 50)
    place = make_place(lat, lng, local=[5])
    outside = spot(TEST_AREA["radius_m"] + 60)
    body = check(client, collector, *outside)
    assert [s["place_id"] for s in body["collected"]] == [place]
    assert body["area"]["id"] == "test_area"


def test_a_place_outside_the_circle_is_never_a_stamp(db, test_area, make_place):
    inside = make_place(*spot(TEST_AREA["radius_m"] - 100), local=[3])
    make_place(*spot(TEST_AREA["radius_m"] + 100), local=[5, 5, 5])
    assert ids(service.stamp_set(db, TEST_AREA)) == [inside]


def test_an_event_is_never_a_stamp(db, test_area, make_place):
    place = make_place(*spot(200), local=[3])
    make_place(*spot(400), "event", local=[5, 5, 5, 5])
    assert ids(service.stamp_set(db, TEST_AREA)) == [place]


def test_an_unverified_local_spot_is_never_a_stamp(db, test_area, make_place):
    """A member's spot no local has reviewed yet (a traveler tip) is not a candidate, however
    well travelers rate it; one local review makes it one (ARCHITECTURE §1 "Local spots")."""
    shop = make_place(*spot(200), local=[3])
    tip = make_place(*spot(400), "cafe", traveler=[5, 5, 5], added_by="u_jay")
    assert ids(service.stamp_set(db, TEST_AREA)) == [shop]
    assert tip not in {c["id"] for c in service.candidates(db, TEST_AREA)}
    verified = make_place(*spot(600), "nature", local=[4], traveler=[5], added_by="u_jay")
    assert set(ids(service.stamp_set(db, TEST_AREA))) == {shop, verified}


def test_collecting_a_hidden_gem_reveals_it_for_good(client, collector, db, test_area, make_place):
    lat, lng = spot(0)
    gem = make_place(lat, lng, "culture", local=[5], hidden_gem=True, name="Secret shrine")
    body = check(client, collector, lat, lng)
    assert body["collected"][0]["name"] == "Secret shrine"
    assert db.execute("SELECT 1 FROM place_unlocks WHERE user_id = ? AND place_id = ?",
                      (VISITOR_ID, gem)).fetchone() is not None
    # Discover now shows it revealed from far away too.
    res = client.get(f"{API}/places/{gem}", params={"lat": 35.0, "lng": 135.0}, headers=collector)
    assert res.json()["place"]["locked"] is False


def test_collect_every_stamp_for_the_badge(client, collector, test_area, make_place):
    spots = [spot(0), spot(1000, 90), spot(1000, 270)]
    for i, (lat, lng) in enumerate(spots):
        make_place(lat, lng, ["food", "cafe", "shop"][i], local=[4 + i % 2])
    for lat, lng in spots[:2]:
        check(client, collector, lat, lng)
    assert area_of(client, collector, "test_area")["complete"] is False
    last = check(client, collector, *spots[2])["area"]
    assert (last["total"], last["collected_count"], last["complete"]) == (3, 3, True)
    assert last["completed_at"] == max(s["collected_at"] for s in last["stamps"])
    assert area_of(client, collector, "test_area")["complete"] is True


def test_stamps_are_per_account(client, collector, auth, test_area, make_place):
    lat, lng = spot(0)
    make_place(lat, lng, local=[5])
    check(client, collector, lat, lng)
    assert area_of(client, auth("u_leo"), "test_area")["collected_count"] == 0


def test_only_six_places_are_stamps(client, collector, db, test_area, make_place):
    placed = [make_place(*spot(300 * i, 45 * i), "food", local=[5] * (9 - i)) for i in range(8)]
    assert ids(service.stamp_set(db, TEST_AREA)) == placed[:6]
    # the two weakest places are not stamps: standing on them collects nothing
    for place_id in placed[6:]:
        row = db.execute("SELECT lat, lng FROM places WHERE id = ?", (place_id,)).fetchone()
        assert check(client, collector, row["lat"], row["lng"])["collected"] == []
    assert area_of(client, collector, "test_area")["total"] == 6


def test_a_collected_place_that_drops_out_stops_counting(client, collector, db, test_area, make_place):
    """Stamp sets are computed, not stored: when better places arrive, a collected
    stamp can leave the set (its row is kept and would count again)."""
    weak_spot = spot(0)
    weak = make_place(*weak_spot, "food", local=[3])
    assert [s["place_id"] for s in check(client, collector, *weak_spot)["collected"]] == [weak]
    for i in range(6):
        make_place(*spot(500 + 300 * i, 60 * i), "food", local=[5, 5])
    area = area_of(client, collector, "test_area")
    assert (area["total"], area["collected_count"], area["stamps"]) == (6, 0, [])
    assert db.execute("SELECT 1 FROM stamp_collections WHERE user_id = ? AND place_id = ?",
                      (VISITOR_ID, weak)).fetchone() is not None
