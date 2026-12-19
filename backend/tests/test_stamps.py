"""Stamps and hidden gems: the daily ranking (docs/API.md "stamps", ARCHITECTURE §1
"Hidden gems & stamps").

The scoring, day and area tests at the top are pure (no database). The daily-ranking
tests seed their own database (empty_db), because a ranking changes hidden_gem for every
place. The API tests build their own places and reviews (by test users) inside a test-only
stamp area far from every curated place and rank it for today (`rank_today`), so other
tests that add places in the real areas cannot change what they expect.
"""
import itertools
import json
import math
import threading
import time
from datetime import datetime, timedelta

import pytest

from backend.app.core.areas import PRESETS
from backend.app.core.db import connect, transaction
from backend.app.core.geo import haversine_m, offset_point
from backend.app.core.ids import new_id, now_iso
from backend.app.features.discover.service import event_expiry
from backend.app.features.stamps import areas, daily, service
from backend.app.features.stamps.scoring import MAX_PER_CATEGORY, pick_stamps, place_score, rank_places
from backend.app.seed import run_seed
from backend.app.seed.places import PLACES as CURATED_PLACES
from conftest import API, VISITOR_ID, curated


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
    places = [cand("plc_b", "food", traveler=[2]), cand("plc_a", "food", local=[3])]
    assert ids(pick_stamps(places)) == ["plc_a", "plc_b"]
    assert pick_stamps([]) == []


def test_pick_is_deterministic_for_any_input_order():
    places = [cand(f"plc_{i:02d}", ["food", "cafe", "shop"][i % 3], local=[4 + i % 2]) for i in range(12)]
    first = ids(pick_stamps(places))
    assert first == ids(pick_stamps(list(reversed(places))))
    assert len(first) == 6


def test_a_category_never_gets_a_third_pick():
    """At most two picks per category: a third food place stays out even when it scores
    better than everything left (the second shop place)."""
    places = [
        cand("plc_f1", "food", local=[5] * 9), cand("plc_f2", "food", local=[5] * 8),
        cand("plc_f3", "food", local=[5] * 7), cand("plc_c1", "cafe", local=[5] * 6),
        cand("plc_c2", "cafe", local=[5] * 5), cand("plc_s1", "shop", local=[5] * 4),
        cand("plc_s2", "shop", local=[5] * 3), cand("plc_n1", "nature", local=[5] * 2),
    ]
    assert MAX_PER_CATEGORY == 2
    # first pass: the best of each category; second pass: the best of the rest, at most 2 per category
    assert ids(pick_stamps(places)) == ["plc_f1", "plc_c1", "plc_s1", "plc_n1", "plc_f2", "plc_c2"]


def test_few_categories_give_fewer_than_six():
    one = [cand(f"plc_{i}", "food", local=[5]) for i in range(8)]
    assert ids(pick_stamps(one)) == ["plc_0", "plc_1"]
    # three culture places and three single categories -> 5 picks
    mix = [cand("plc_a", "culture", local=[5]), cand("plc_b", "culture", local=[4]),
           cand("plc_c", "culture", local=[3]), cand("plc_d", "other", traveler=[2]),
           cand("plc_e", "food", traveler=[2]), cand("plc_f", "stay", traveler=[2])]
    assert ids(pick_stamps(mix)) == ["plc_a", "plc_d", "plc_e", "plc_f", "plc_b"]


def test_unreviewed_places_are_never_picked():
    """A stamp (a hidden gem) is earned through reviews: a place without any is never
    picked, not even as the only place of its category, so the area gets fewer picks."""
    places = [cand("plc_a", "food", local=[5]), cand("plc_b", "food", local=[4]),
              cand("plc_c", "food", local=[4]), cand("plc_z", "shop"), cand("plc_y", "cafe")]
    assert ids(pick_stamps(places)) == ["plc_a", "plc_b"]
    assert pick_stamps([cand("plc_z", "shop")]) == []
    # one traveler's review is enough to count
    places[3] = cand("plc_z", "shop", traveler=[1])
    assert ids(pick_stamps(places)) == ["plc_a", "plc_z", "plc_b"]


# ---- the day in Japan (pure) ------------------------------------------------------------
def utc(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def test_the_day_turns_at_midnight_in_japan():
    assert service.jst_day(utc("2026-12-20T14:59:59Z")) == "2026-12-20"  # 23:59:59 in Japan
    assert service.jst_day(utc("2026-12-20T15:00:00Z")) == "2026-12-21"  # 00:00:00 in Japan
    assert service.jst_day(utc("2026-12-31T15:00:00Z")) == "2027-01-01"
    assert service.jst_day(datetime(2026, 12, 21, 0, 30, tzinfo=service.JST)) == "2026-12-21"


def test_seconds_until_the_next_midnight_in_japan():
    assert service.seconds_until_next_day(utc("2026-12-20T14:59:59Z")) == 1
    assert service.seconds_until_next_day(utc("2026-12-20T15:00:00Z")) == 24 * 3600
    assert service.seconds_until_next_day(utc("2026-12-20T03:00:00Z")) == 12 * 3600  # noon in Japan


# ---- areas (pure) --------------------------------------------------------------------
def test_areas_are_far_enough_apart_to_never_share_a_position():
    for a, b in itertools.combinations(areas.STAMP_AREAS, 2):
        gap = haversine_m(a["lat"], a["lng"], b["lat"], b["lng"]) - a["radius_m"] - b["radius_m"]
        assert gap > 2 * areas.COLLECT_RADIUS_M, (a["id"], b["id"], gap)
    assert len({a["id"] for a in areas.STAMP_AREAS}) == len(areas.STAMP_AREAS)


def curated_in(area_id):
    """The curated places (seed/places.py rows) inside a stamp area's circle."""
    return [row for row in CURATED_PLACES
            if (areas.area_near(row[3], row[4], margin_m=0) or {}).get("id") == area_id]


def test_every_stamp_area_holds_curated_places_for_six_picks():
    """The circles cover the curated neighbourhoods: each area holds curated places of
    enough categories for six picks (at most two per category)."""
    assert [a["id"] for a in areas.STAMP_AREAS] == ["ookayama_jiyugaoka", "central_tokyo", "funabashi"]
    for area_id, landmark in (("ookayama_jiyugaoka", "plc_senzokuike_park"),
                              ("central_tokyo", "plc_woodberry_coffee_shibuya"),
                              ("funabashi", "plc_hokekyoji")):
        place = curated(landmark)
        assert areas.area_near(place["lat"], place["lng"], margin_m=0)["id"] == area_id, landmark
        inside = [cand(row[0], row[2], local=[row[5]]) for row in curated_in(area_id)]
        assert len(pick_stamps(inside)) == 6, area_id
    # A curated place far from every circle (Asakusa) is in no area.
    gate = curated("plc_kaminarimon_gate")
    assert areas.area_near(gate["lat"], gate["lng"]) is None


def test_every_preset_lies_in_a_stamp_area():
    for preset in PRESETS:
        assert areas.area_near(preset["lat"], preset["lng"], margin_m=0) is not None, preset["id"]


def test_area_near_reaches_just_past_the_edge():
    area = areas.area_by_id("funabashi")
    lat, lng = offset_point(area["lat"], area["lng"], area["radius_m"] + 100, 0.0)
    assert areas.area_near(lat, lng, margin_m=0) is None
    assert areas.area_near(lat, lng)["id"] == "funabashi"
    lat, lng = offset_point(area["lat"], area["lng"], area["radius_m"] + 200, 0.0)
    assert areas.area_near(lat, lng) is None


# ---- API (database) -------------------------------------------------------------------
# A test-only area in the mountains of Akita: no curated place within 100 km.
TEST_AREA = {"id": "test_area", "name": "Test Area", "lat": 40.0, "lng": 140.5, "radius_m": 3000}


def spot(distance_m, bearing_deg=0.0):
    """A point `distance_m` from the test area's centre."""
    return offset_point(TEST_AREA["lat"], TEST_AREA["lng"], distance_m, math.radians(bearing_deg))


@pytest.fixture
def test_area(monkeypatch):
    monkeypatch.setattr(areas, "STAMP_AREAS", areas.STAMP_AREAS + [TEST_AREA])
    return TEST_AREA


@pytest.fixture
def make_place(make_place, make_user, make_merchant):
    """make_place(lat, lng, category='food', local=(), traveler=(), name=None, added_by=None)
    -> place id. Wraps conftest's make_place: a test shop's place, or with added_by a member's
    local spot; one review per rating, each by its own test member, with a fixed role (an
    event expires in a day); not a stamp until rank_today(). Deleted after the test with its
    reviews, picks, collections and unlocks (cascade)."""
    reviewers = []
    shop = {}

    def reviewer(i):
        while len(reviewers) <= i:  # one review per person and place: a member per rating
            reviewers.append(make_user(f"Reviewer {len(reviewers) + 1}")["id"])
        return reviewers[i]

    def _make(lat, lng, category="food", local=(), traveler=(), name=None, added_by=None):
        if added_by is None and "id" not in shop:
            shop["id"] = make_merchant("Test shop", TEST_AREA["lat"], TEST_AREA["lng"])["merchant_id"]
        ratings = [("local", r) for r in local] + [("traveler", r) for r in traveler]
        return make_place(
            lat, lng, category, name=name, merchant_id=None if added_by else shop["id"], added_by=added_by,
            reviews=[(reviewer(i), rating, role) for i, (role, rating) in enumerate(ratings)],
            expires_at=event_expiry(1) if category == "event" else None)

    return _make


@pytest.fixture
def rank_today(db, test_area):
    """rank_today() -> the test area's stamps (ids): ranks the area now and stores the result
    as its picks of today, as the midnight ranking would, then makes today's picks the hidden
    gems. The real areas keep the picks the seed made. Undone after the test."""
    def _rank():
        day = service.current_day()
        with transaction(db):
            picks = service.store_area_picks(db, day, TEST_AREA)
            service.apply_hidden_gems(db, day)
        return ids(picks)

    yield _rank
    db.rollback()
    with transaction(db):
        db.execute("DELETE FROM daily_picks WHERE area_id = ?", (TEST_AREA["id"],))
        service.apply_hidden_gems(db, service.current_day())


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


def test_list_shows_every_area_and_reveals_no_stamp(client, collector, db):
    res = client.get(f"{API}/stamps", headers=collector)
    assert res.status_code == 200, res.text
    listed = res.json()["areas"]
    assert [a["id"] for a in listed] == ["ookayama_jiyugaoka", "central_tokyo", "funabashi"]
    for area in listed:
        assert set(area) == AREA_KEYS
        assert area["total"] == len(service.stamp_set(db, area)) == 6  # today's picks (the seed's)
        assert (area["collected_count"], area["complete"], area["completed_at"], area["stamps"]) == (0, False, None, [])
    assert "plc_" not in res.text  # nothing collected: no place is named


def test_check_outside_every_area(client, collector):
    assert check(client, collector, 43.06, 141.35) == {"collected": [], "area": None}  # Sapporo


def test_check_rejects_bad_coordinates(client, collector):
    res = client.post(f"{API}/stamps/check", json={"lat": 91, "lng": 0}, headers=collector)
    assert res.status_code == 422


def test_collect_a_stamp_on_site(client, collector, make_place, rank_today):
    lat, lng = spot(0)
    place = make_place(lat, lng, "nature", local=[5, 5], name="Test waterfall")
    far = make_place(*spot(1500, 90), "food", local=[4])
    rank_today()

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


def test_a_new_place_is_no_stamp_before_the_next_ranking(client, collector, make_place, rank_today):
    """The picks are ranked once a day: a place added (or reviewed) after today's ranking
    counts from the next one, however good it is."""
    first = make_place(*spot(0), local=[4])
    rank_today()
    lat, lng = spot(1000, 90)
    later = make_place(lat, lng, "cafe", local=[5, 5, 5])
    body = check(client, collector, lat, lng)
    assert body["collected"] == [] and body["area"]["total"] == 1
    assert rank_today() == [later, first]  # the next ranking takes it
    assert [s["place_id"] for s in check(client, collector, lat, lng)["collected"]] == [later]


def test_out_of_range_by_a_few_metres(client, collector, make_place, rank_today):
    lat, lng = spot(0)
    make_place(lat, lng, local=[5])
    rank_today()
    body = check(client, collector, *offset_point(lat, lng, 160, 0.0))
    assert body["collected"] == [] and body["area"]["collected_count"] == 0


def test_collect_from_just_outside_the_area(client, collector, make_place, rank_today):
    """A stamp near the edge can be collected from a position just outside the circle."""
    lat, lng = spot(TEST_AREA["radius_m"] - 50)
    place = make_place(lat, lng, local=[5])
    rank_today()
    outside = spot(TEST_AREA["radius_m"] + 60)
    body = check(client, collector, *outside)
    assert [s["place_id"] for s in body["collected"]] == [place]
    assert body["area"]["id"] == "test_area"


def test_a_place_outside_the_circle_is_never_a_stamp(make_place, rank_today):
    inside = make_place(*spot(TEST_AREA["radius_m"] - 100), local=[3])
    make_place(*spot(TEST_AREA["radius_m"] + 100), local=[5, 5, 5])
    assert rank_today() == [inside]


def test_an_event_is_never_a_stamp(make_place, rank_today):
    place = make_place(*spot(200), local=[3])
    make_place(*spot(400), "event", local=[5, 5, 5, 5])
    assert rank_today() == [place]


def test_an_unverified_local_spot_is_never_a_stamp(db, make_user, make_place, rank_today):
    """A member's spot no local has reviewed yet (a traveler tip) is not a candidate, however
    well travelers rate it; one local review makes it one (ARCHITECTURE §1 "Local spots")."""
    member = make_user("Traveler")["id"]
    shop = make_place(*spot(200), local=[3])
    tip = make_place(*spot(400), "cafe", traveler=[5, 5, 5], added_by=member)
    assert rank_today() == [shop]
    assert tip not in {c["id"] for c in service.candidates(db, TEST_AREA)}
    verified = make_place(*spot(600), "nature", local=[4], traveler=[5], added_by=member)
    assert set(rank_today()) == {shop, verified}


def test_an_unreviewed_place_is_never_a_stamp(db, make_place, rank_today):
    """Even alone in its category: gems and stamps are earned through reviews."""
    reviewed = make_place(*spot(200), "food", traveler=[2])
    unreviewed = make_place(*spot(400), "culture")
    assert rank_today() == [reviewed]
    assert unreviewed not in {c["id"] for c in service.candidates(db, TEST_AREA)}


def test_a_deleted_place_stays_in_the_audit_record(db, make_place, rank_today):
    """daily_picks keeps a pick's name and category (no foreign key to places): a deleted
    place leaves the day's stamps, but the day's record still says what was picked."""
    keep = make_place(*spot(200), "food", local=[5], name="Stays")
    gone = make_place(*spot(600), "nature", local=[4], name="Closes down")
    assert rank_today() == [keep, gone]
    with transaction(db):
        db.execute("DELETE FROM places WHERE id = ?", (gone,))
    assert ids(service.stamp_set(db, TEST_AREA)) == [keep]
    rows = db.execute(
        "SELECT place_id, place_name, category, rank, score FROM daily_picks"
        " WHERE day = ? AND area_id = ? ORDER BY rank", (service.current_day(), TEST_AREA["id"])).fetchall()
    db.rollback()
    assert [(r["place_id"], r["place_name"], r["category"], r["rank"]) for r in rows] == [
        (keep, "Stays", "food", 1), (gone, "Closes down", "nature", 2)]
    assert rows[1]["score"] == place_score(1, 4, 0, 0)


def test_stamps_are_the_hidden_gems(client, collector, db, make_place, rank_today):
    """Today's picks are hidden gems (locked until you are near); a place that is not picked
    is not one, and stops being one when the next ranking drops it."""
    lat, lng = spot(0)
    gem = make_place(lat, lng, "culture", local=[5], name="Secret shrine")
    other = make_place(*spot(1000, 90), "culture", local=[4])
    third = make_place(*spot(1000, 270), "culture", local=[3])
    assert rank_today() == [gem, other]

    def flags():
        rows = db.execute("SELECT id, hidden_gem FROM places WHERE id = ANY(?)", ([gem, other, third],)).fetchall()
        db.rollback()
        return {r["id"]: r["hidden_gem"] for r in rows}

    assert flags() == {gem: 1, other: 1, third: 0}
    res = client.get(f"{API}/places/{gem}", params={"lat": 35.0, "lng": 135.0}, headers=collector)
    assert res.json()["place"]["hidden_gem"] is True and res.json()["place"]["locked"] is True
    # Better reviews for the third place: the next ranking swaps it in (a tie with the gem).
    with transaction(db):
        db.execute("UPDATE reviews SET rating = 5 WHERE place_id = ?", (third,))
    assert set(rank_today()) == {gem, third}
    assert flags() == {gem: 1, other: 0, third: 1}


def test_collecting_a_hidden_gem_reveals_it_for_good(client, collector, db, make_place, rank_today):
    lat, lng = spot(0)
    gem = make_place(lat, lng, "culture", local=[5], name="Secret shrine")
    rank_today()
    body = check(client, collector, lat, lng)
    assert body["collected"][0]["name"] == "Secret shrine"
    assert db.execute("SELECT 1 FROM place_unlocks WHERE user_id = ? AND place_id = ?",
                      (VISITOR_ID, gem)).fetchone() is not None
    # Discover now shows it revealed from far away too.
    res = client.get(f"{API}/places/{gem}", params={"lat": 35.0, "lng": 135.0}, headers=collector)
    assert res.json()["place"]["hidden_gem"] is True and res.json()["place"]["locked"] is False


def test_collect_every_stamp_for_the_badge(client, collector, make_place, rank_today):
    spots = [spot(0), spot(1000, 90), spot(1000, 270)]
    for i, (lat, lng) in enumerate(spots):
        make_place(lat, lng, ["food", "cafe", "shop"][i], local=[4 + i % 2])
    rank_today()
    for lat, lng in spots[:2]:
        check(client, collector, lat, lng)
    assert area_of(client, collector, "test_area")["complete"] is False
    last = check(client, collector, *spots[2])["area"]
    assert (last["total"], last["collected_count"], last["complete"]) == (3, 3, True)
    assert last["completed_at"] == max(s["collected_at"] for s in last["stamps"])
    assert area_of(client, collector, "test_area")["complete"] is True


def test_stamps_are_per_account(client, collector, make_user, make_place, rank_today):
    lat, lng = spot(0)
    make_place(lat, lng, local=[5])
    rank_today()
    check(client, collector, lat, lng)
    assert area_of(client, make_user("Other")["headers"], "test_area")["collected_count"] == 0


def test_only_six_places_are_stamps_at_most_two_per_category(client, collector, db, make_place, rank_today):
    mix = [("food", 9), ("food", 8), ("food", 7), ("cafe", 6), ("cafe", 5), ("shop", 4), ("shop", 3), ("nature", 2)]
    placed = [make_place(*spot(300 * i, 45 * i), category, local=[5] * n) for i, (category, n) in enumerate(mix)]
    f1, f2, f3, c1, c2, s1, s2, n1 = placed
    assert rank_today() == [f1, c1, s1, n1, f2, c2]
    assert ids(service.stamp_set(db, TEST_AREA)) == [f1, c1, s1, n1, f2, c2]
    # the third food place and the weaker shop are not stamps: standing on them collects nothing
    for place_id in (f3, s2):
        row = db.execute("SELECT lat, lng FROM places WHERE id = ?", (place_id,)).fetchone()
        assert check(client, collector, row["lat"], row["lng"])["collected"] == []
    assert area_of(client, collector, "test_area")["total"] == 6


def test_a_collected_place_that_drops_out_stops_counting(client, collector, db, make_place, rank_today):
    """When the next ranking picks better places, a collected stamp can leave the set (its
    row is kept, but it would not count if the place came back: see the stint tests)."""
    weak_spot = spot(0)
    weak = make_place(*weak_spot, "food", local=[3])
    rank_today()
    assert [s["place_id"] for s in check(client, collector, *weak_spot)["collected"]] == [weak]
    for i, category in enumerate(["food", "food", "cafe", "cafe", "shop", "shop"]):
        make_place(*spot(500 + 300 * i, 60 * i), category, local=[5, 5])
    assert weak in ids(service.stamp_set(db, TEST_AREA))  # still today's
    rank_today()  # the next ranking
    area = area_of(client, collector, "test_area")
    assert (area["total"], area["collected_count"], area["stamps"]) == (6, 0, [])
    assert db.execute("SELECT 1 FROM stamp_collections WHERE user_id = ? AND place_id = ?",
                      (VISITOR_ID, weak)).fetchone() is not None


# ---- stints: a stamp counts only if collected during its current run in the set --------
def shift_day(day, days):
    """'YYYY-MM-DD' moved by `days`."""
    return (datetime.strptime(day, "%Y-%m-%d") + timedelta(days=days)).strftime("%Y-%m-%d")


@pytest.fixture
def history(db, test_area):
    """history({day_offset: [place ids] | None}): stores the test area's picks of earlier
    days (offset -1 = yesterday) and of today (offset 0), as past rankings would have; None
    = nobody ranked that day. Undone after the test."""
    days = []

    def _history(picks_by_offset):
        today = service.current_day()
        with transaction(db):
            for offset, place_ids in sorted(picks_by_offset.items()):
                day = shift_day(today, offset)
                if place_ids is None:
                    continue
                if offset < 0:
                    db.execute("INSERT INTO daily_pick_runs (day, computed_at) VALUES (?, ?)"
                               " ON CONFLICT (day) DO NOTHING", (day, now_iso()))
                    days.append(day)
                db.execute("DELETE FROM daily_picks WHERE day = ? AND area_id = ?", (day, TEST_AREA["id"]))
                for rank, place_id in enumerate(place_ids, start=1):
                    db.execute(
                        "INSERT INTO daily_picks (day, area_id, place_id, place_name, category, rank, score,"
                        " local_count, traveler_count, computed_at) VALUES (?, ?, ?, 'Test', 'food', ?, 4.0, 1, 0, ?)",
                        (day, TEST_AREA["id"], place_id, rank, now_iso()))
            service.apply_hidden_gems(db, today)

    yield _history
    db.rollback()
    with transaction(db):
        db.execute("DELETE FROM daily_picks WHERE area_id = ?", (TEST_AREA["id"],))
        for day in days:
            db.execute("DELETE FROM daily_pick_runs WHERE day = ?", (day,))
        service.apply_hidden_gems(db, service.current_day())


def collected_on(db, place_id, day_offset):
    """Back-date the visitor's collection of `place_id` to noon (Japan time) of that day."""
    day = shift_day(service.current_day(), day_offset)
    noon = (datetime.strptime(service.day_start_utc(day), "%Y-%m-%dT%H:%M:%S.000Z") + timedelta(hours=12))
    with transaction(db):
        db.execute("UPDATE stamp_collections SET collected_at = ? WHERE user_id = ? AND place_id = ?",
                   (noon.strftime("%Y-%m-%dT%H:%M:%S.000Z"), VISITOR_ID, place_id))


def test_day_start_is_midnight_in_japan():
    assert service.day_start_utc("2026-12-20") == "2026-12-19T15:00:00.000Z"


def test_a_returning_place_must_be_collected_again(client, collector, db, make_place, history):
    """Picked two days ago (collected then), not yesterday, again today: a new stamp."""
    lat, lng = spot(0)
    back = make_place(lat, lng, local=[5])
    other = make_place(*spot(1500, 90), local=[4])
    history({-2: [back], -1: [other], 0: [back]})
    check(client, collector, lat, lng)
    collected_on(db, back, -2)
    area = area_of(client, collector, "test_area")
    assert (area["total"], area["collected_count"], area["stamps"]) == (1, 0, [])
    again = check(client, collector, lat, lng)
    assert [s["place_id"] for s in again["collected"]] == [back]
    assert again["collected"][0]["collected_at"] >= service.day_start_utc(service.current_day())
    assert (again["area"]["collected_count"], again["area"]["complete"]) == (1, True)
    assert check(client, collector, lat, lng)["collected"] == []  # once per stint


def test_a_stamp_kept_every_day_keeps_counting(client, collector, db, make_place, history):
    lat, lng = spot(0)
    kept = make_place(lat, lng, local=[5])
    history({-2: [kept], -1: [kept], 0: [kept]})
    check(client, collector, lat, lng)
    collected_on(db, kept, -2)
    assert area_of(client, collector, "test_area")["collected_count"] == 1
    assert check(client, collector, lat, lng)["collected"] == []


def test_a_day_nobody_ranked_does_not_break_a_stint(client, collector, db, make_place, history):
    lat, lng = spot(0)
    kept = make_place(lat, lng, local=[5])
    history({-3: [kept], -2: None, -1: None, 0: [kept]})
    check(client, collector, lat, lng)
    collected_on(db, kept, -3)
    assert area_of(client, collector, "test_area")["collected_count"] == 1


def test_a_replaced_stamp_leaves_the_area_one_short(client, collector, db, make_place, history):
    """A full area (2 of 2) whose stamp is replaced drops to 1 of 2 until the new one is collected."""
    a_spot, b_spot, c_spot = spot(0), spot(1000, 90), spot(1000, 270)
    a, b, c = (make_place(*s, local=[5]) for s in (a_spot, b_spot, c_spot))
    history({-1: [a, b], 0: [a, c]})
    check(client, collector, *a_spot)
    check(client, collector, *b_spot)  # b is not today's stamp: nothing to collect
    with transaction(db):
        db.execute("INSERT INTO stamp_collections (user_id, place_id, area_id, collected_at) VALUES (?, ?, ?, ?)",
                   (VISITOR_ID, b, TEST_AREA["id"], now_iso()))
    collected_on(db, a, -1)
    collected_on(db, b, -1)
    area = area_of(client, collector, "test_area")
    assert (area["total"], area["collected_count"], area["complete"]) == (2, 1, False)
    done = check(client, collector, *c_spot)["area"]
    assert (done["collected_count"], done["complete"]) == (2, True)


# ---- the daily ranking (its own seeded database) ----------------------------------------
def picks_of(conn, day):
    """{area_id: [place ids in pick order]} of `day`, from daily_picks."""
    out = {}
    for r in conn.execute("SELECT area_id, place_id FROM daily_picks WHERE day = ? ORDER BY area_id, rank", (day,)):
        out.setdefault(r["area_id"], []).append(r["place_id"])
    return out


def gems_of(conn):
    return {r["id"] for r in conn.execute("SELECT id FROM places WHERE hidden_gem = 1")}


def test_the_seed_ranks_today_and_the_gems_are_exactly_the_picks(empty_db):
    conn = empty_db
    run_seed(conn)
    day = service.current_day()
    assert conn.execute("SELECT COUNT(*) FROM daily_pick_runs WHERE day = ?", (day,)).fetchone()[0] == 1
    picks = picks_of(conn, day)
    assert {a: len(p) for a, p in picks.items()} == {"ookayama_jiyugaoka": 6, "central_tokyo": 6, "funabashi": 6}
    gems = gems_of(conn)
    assert len(gems) == 18 and gems == {pid for p in picks.values() for pid in p}
    # The curated places, each with its one local review (the admin is a curator), give
    # exactly these picks.
    for area_id, picked in picks.items():
        expected = [cand(row[0], row[2], local=[row[5]]) for row in curated_in(area_id)]
        assert picked == ids(pick_stamps(expected)), area_id
    rows = conn.execute(
        "SELECT d.area_id, d.rank, d.score, d.local_count, d.traveler_count, d.computed_at, d.category,"
        " d.place_name, p.name, p.category AS place_category"
        " FROM daily_picks d JOIN places p ON p.id = d.place_id WHERE d.day = ?", (day,)).fetchall()
    assert all((r["place_name"], r["category"]) == (r["name"], r["place_category"]) for r in rows)
    for area_id in picks:
        mine = [r for r in rows if r["area_id"] == area_id]
        assert sorted(r["rank"] for r in mine) == list(range(1, len(mine) + 1))
        categories = [r["category"] for r in mine]
        assert max(categories.count(c) for c in categories) <= MAX_PER_CATEGORY
    assert all(r["score"] is not None and r["local_count"] + r["traveler_count"] > 0 for r in rows)
    assert all(r["computed_at"].endswith("Z") for r in rows)
    # each area's picks are what the rule gives for the current data
    for area in areas.STAMP_AREAS:
        assert ids(service.compute_picks(conn, area)) == picks[area["id"]] == ids(service.stamp_set(conn, area))
    conn.rollback()


def test_a_day_is_ranked_once(empty_db):
    """ensure_today ranks a day at most once: new reviews change nothing until the next day
    (in Japan), whose ranking sees them and moves the hidden gems."""
    conn = empty_db
    run_seed(conn)
    today = service.current_day()
    before = picks_of(conn, today)
    funabashi = areas.area_by_id("funabashi")
    left_out = next(c["id"] for c in service.candidates(conn, funabashi) if c["id"] not in before["funabashi"])
    with transaction(conn):
        assert service.ensure_today(conn) is False
        reviewers = [new_id("u") for _ in range(5)]
        for user_id in reviewers:  # one local review each
            conn.execute(
                "INSERT INTO users (id, account_type, display_name, avatar, color, created_at)"
                " VALUES (?, 'member', 'Reviewer', '🙂', '#64748b', ?)", (user_id, now_iso()))
            conn.execute(
                "INSERT INTO reviews (id, place_id, user_id, rating, body, author_role, created_at)"
                " VALUES (?, ?, ?, 5, 'Test review', 'local', ?) ON CONFLICT DO NOTHING",
                (new_id("rev"), left_out, user_id, now_iso()))
        assert service.ensure_today(conn) is False
    assert picks_of(conn, today) == before and left_out not in gems_of(conn)

    tomorrow = utc("2099-01-01T15:00:00Z")  # 00:00 on 2 January 2099 in Japan
    with transaction(conn):
        assert service.ensure_today(conn, now=tomorrow) is True
        assert service.ensure_today(conn, now=tomorrow) is False
    later = picks_of(conn, "2099-01-02")
    assert left_out in later["funabashi"]
    assert gems_of(conn) == {pid for p in later.values() for pid in p}
    assert picks_of(conn, today) == before  # old days are kept
    conn.rollback()


def test_the_jst_day_boundary_decides_the_run(empty_db):
    conn = empty_db
    run_seed(conn)
    with transaction(conn):
        assert service.ensure_today(conn, now=utc("2099-03-01T14:59:59Z")) is True  # 23:59:59, 1 March
        assert service.ensure_today(conn, now=utc("2099-02-28T15:00:00Z")) is False  # 00:00, 1 March
        assert service.ensure_today(conn, now=utc("2099-03-01T15:00:00Z")) is True  # 00:00, 2 March
    days = [r["day"] for r in conn.execute("SELECT day FROM daily_pick_runs WHERE day LIKE '2099-%' ORDER BY day")]
    assert days == ["2099-03-01", "2099-03-02"]
    conn.rollback()


def test_two_servers_never_rank_the_same_day_twice(empty_db, empty_db_url):
    """The second ranking of a day waits for the first one's commit, then does nothing."""
    run_seed(empty_db)
    now = utc("2099-05-05T03:00:00Z")
    first = empty_db
    assert service.ensure_today(first, now=now) is True  # not committed yet
    second = connect(empty_db_url)
    result = {}

    def rank_on_the_second():
        with transaction(second):
            result["ranked"] = service.ensure_today(second, now=now)

    worker = threading.Thread(target=rank_on_the_second)
    try:
        worker.start()
        time.sleep(0.5)
        assert worker.is_alive()  # waiting for the first transaction's run row
        first.commit()
        worker.join(10)
        assert result == {"ranked": False}
    finally:
        worker.join(10)
        second.close()
    assert first.execute("SELECT COUNT(*) FROM daily_pick_runs WHERE day = '2099-05-05'").fetchone()[0] == 1
    first.rollback()


def test_a_database_without_places_records_no_run(empty_db):
    """A server started before the seed must not fix an empty ranking for the day."""
    with transaction(empty_db):
        assert service.ensure_today(empty_db) is False
    assert empty_db.execute("SELECT COUNT(*) FROM daily_pick_runs").fetchone()[0] == 0
    run_seed(empty_db)
    assert empty_db.execute("SELECT COUNT(*) FROM daily_pick_runs").fetchone()[0] == 1


def test_the_first_request_of_a_new_day_ranks_it(client, collector, db, monkeypatch, _one_day_for_the_whole_run):
    """A server that slept over midnight: the first stamps or Discover request of the new day
    ranks it (router.ensure_daily_picks), and so does the timer's refresh_now()."""
    pinned = _one_day_for_the_whole_run
    new_days = ("2099-07-07", "2099-07-08")

    def runs():
        rows = db.execute("SELECT day FROM daily_pick_runs WHERE day LIKE '2099-07-%' ORDER BY day").fetchall()
        db.rollback()
        return [r["day"] for r in rows]

    try:
        monkeypatch.setattr(service, "current_day", lambda: new_days[0])
        res = client.get(f"{API}/places/areas", headers=collector)
        assert res.status_code == 200, res.text
        assert runs() == [new_days[0]]
        picked = {r["place_id"] for r in db.execute("SELECT place_id FROM daily_picks WHERE day = ?", (new_days[0],))}
        gems = {r["id"] for r in db.execute("SELECT id FROM places WHERE hidden_gem = 1")}
        db.rollback()
        assert picked and gems == picked
        assert client.get(f"{API}/stamps", headers=collector).status_code == 200
        assert runs() == [new_days[0]]  # ranked once

        monkeypatch.setattr(service, "current_day", lambda: new_days[1])
        assert daily.refresh_now() is True
        assert daily.refresh_now() is False
        assert runs() == list(new_days)
    finally:
        db.rollback()
        with transaction(db):
            db.execute("DELETE FROM daily_pick_runs WHERE day LIKE '2099-07-%'")
            service.apply_hidden_gems(db, pinned)
