"""capsules feature: unlock rules, visibility, endpoints (docs/API.md "capsules")."""
import math
from datetime import datetime, timedelta, timezone

import pytest

from backend.app.core.areas import preset_by_id
from backend.app.core.config import APPROX_RADIUS_M, STRANGER_CAPSULE_RADIUS_M
from backend.app.core.db import get_conn
from backend.app.core.geo import haversine_m, offset_point
from backend.app.features.capsules import seed as capsules_seed
from backend.app.features.capsules import service
from backend.app.features.capsules.schemas import ALLOWED_EMOJI, HEART

API = "/api/v1"
HOME = preset_by_id("home_shimokita")
FUSHIMI = preset_by_id("kyoto_fushimi")
DEMACHI = preset_by_id("kyoto_demachi")
ONOMICHI = preset_by_id("onomichi")

SUMMARY_KEYS = {
    "id", "user", "title", "place_label", "lat", "lng", "unlock_radius_m", "visibility",
    "approx_radius_m", "open_at", "created_at", "distance_m", "is_unlocked", "lock_reason", "is_mine", "relation",
    "comment_count", "reaction_counts", "body", "has_photo",
}
DETAIL_KEYS = SUMMARY_KEYS | {"comments", "my_reactions", "photo_url"}
USER_KEYS = {"id", "display_name", "avatar", "color", "account_type"}


def at(place):
    return {"lat": place["lat"], "lng": place["lng"]}


def list_capsules(client, headers, place):
    res = client.get(f"{API}/capsules", params=at(place), headers=headers)
    assert res.status_code == 200, res.text
    return res.json()["capsules"]


def get_capsule(client, headers, capsule_id, place):
    return client.get(f"{API}/capsules/{capsule_id}", params=at(place), headers=headers)


def by_id(capsules):
    return {c["id"]: c for c in capsules}


@pytest.fixture(autouse=True)
def _forget_unlocks(request):
    """Permanent unlocks are stored per account; clear them after every test that used
    the app database, so one test's walk never opens a capsule in another test.
    DB-free unit tests (no `client`) are left alone."""
    # Take the connection before the test: pytest 9 refuses to set up a fixture
    # during teardown.
    conn = request.getfixturevalue("db") if "client" in request.fixturenames else None
    yield
    if conn is not None:
        conn.rollback()
        conn.execute("DELETE FROM capsule_unlocks")
        conn.commit()


def away_from_circle(capsule, dist_m):
    """A point dist_m from the capsule's real spot, on the side away from its approximate
    centre. The circle reaches at most 400 - 100 = 300 m on that side, so 350 m or more
    is always outside it (whatever the location secret)."""
    a_lat, a_lng = service.approx_centre(capsule)
    north = a_lat - capsule["lat"]
    east = (a_lng - capsule["lng"]) * math.cos(math.radians(capsule["lat"]))
    return offset_point(capsule["lat"], capsule["lng"], dist_m, math.atan2(east, north) + math.pi)


@pytest.fixture
def make_capsule(client, auth, db):
    """POST a capsule as `user_id` (default: at FUSHIMI); deleted again after the test."""
    created = []

    def _make(user_id="u_an", **overrides):
        payload = {"title": "Test capsule", "body": "Test message", **at(FUSHIMI)}
        payload.update(overrides)
        res = client.post(f"{API}/capsules", json=payload, headers=auth(user_id))
        assert res.status_code == 201, res.text
        capsule = res.json()["capsule"]
        created.append(capsule["id"])
        return capsule

    yield _make
    for capsule_id in created:
        db.execute("DELETE FROM capsules WHERE id = ?", (capsule_id,))
    db.commit()


# ---- evaluate_lock (pure) ------------------------------------------------------
NOW = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)


def cap(open_at=None, radius=150, lat=35.0, lng=135.0):
    return {"id": "cap_unit", "lat": lat, "lng": lng, "unlock_radius_m": radius, "open_at": open_at}


def test_evaluate_lock_inside_radius_unlocks():
    assert service.evaluate_lock(cap(), 35.0, 135.0, NOW) == {
        "distance_m": 0, "is_unlocked": True, "lock_reason": None,
    }


def test_evaluate_lock_too_far():
    lock = service.evaluate_lock(cap(), 35.01, 135.0, NOW)  # ~1.1 km north
    assert lock["is_unlocked"] is False and lock["lock_reason"] == "too_far"
    assert 1100 <= lock["distance_m"] <= 1115 and isinstance(lock["distance_m"], int)


def test_evaluate_lock_radius_boundary_is_inclusive():
    viewer = away_from_circle(cap(), 350)  # outside the approximate circle
    exact = haversine_m(viewer[0], viewer[1], 35.0, 135.0)
    assert service.evaluate_lock(cap(radius=exact), *viewer, NOW)["is_unlocked"] is True
    assert service.evaluate_lock(cap(radius=exact - 0.5), *viewer, NOW)["lock_reason"] == "too_far"


def test_evaluate_lock_inside_approximate_circle_opens():
    # Walking into the big circle opens the capsule, even with a small unlock radius.
    centre = service.approx_centre(cap(radius=50))
    edge = offset_point(centre[0], centre[1], APPROX_RADIUS_M - 1, 0.7)
    for viewer in (centre, edge):
        lock = service.evaluate_lock(cap(radius=50), *viewer, NOW)
        assert lock["is_unlocked"] is True and lock["lock_reason"] is None
    outside = offset_point(centre[0], centre[1], APPROX_RADIUS_M + 5, 0.7)
    if haversine_m(*outside, 35.0, 135.0) > 50:
        assert service.evaluate_lock(cap(radius=50), *outside, NOW)["lock_reason"] == "too_far"
    # ...but not before open_at
    assert service.evaluate_lock(cap(radius=50, open_at="2099-01-01T00:00:00Z"), *centre, NOW)["lock_reason"] == "not_yet"


def test_evaluate_lock_remembered_capsule_opens_anywhere():
    far = service.evaluate_lock(cap(), 36.0, 135.0, NOW, unlocked={"cap_unit"})
    assert far["is_unlocked"] is True and far["lock_reason"] is None and far["distance_m"] > 100_000
    assert service.evaluate_lock(cap(), 36.0, 135.0, NOW, unlocked={"cap_other"})["lock_reason"] == "too_far"


def test_evaluate_lock_open_at():
    future = "2027-03-01T00:00:00Z"
    assert service.evaluate_lock(cap(open_at=future), 35.0, 135.0, NOW)["lock_reason"] == "not_yet"
    after = datetime(2027, 3, 1, tzinfo=timezone.utc)  # now == open_at -> open
    assert service.evaluate_lock(cap(open_at=future), 35.0, 135.0, after)["is_unlocked"] is True
    past = "2020-01-01T00:00:00Z"
    assert service.evaluate_lock(cap(open_at=past), 35.0, 135.0, NOW)["is_unlocked"] is True


def test_evaluate_lock_too_far_wins_over_not_yet():
    lock = service.evaluate_lock(cap(open_at="2099-01-01T00:00:00Z"), 36.0, 135.0, NOW)
    assert lock["lock_reason"] == "too_far"


def test_evaluate_lock_naive_now_is_utc():
    naive = datetime(2027, 3, 1, 0, 0, 1)
    lock = service.evaluate_lock(cap(open_at="2027-03-01T00:00:00Z"), 35.0, 135.0, naive)
    assert lock["is_unlocked"] is True


# ---- auth + validation -----------------------------------------------------------
@pytest.mark.parametrize("method,path,body", [
    ("get", "/capsules?lat=35&lng=135", None),
    ("get", "/capsules/cap_jay_fushimi?lat=35&lng=135", None),
    ("post", "/capsules", {"title": "t", "body": "b", "lat": 35, "lng": 135}),
    ("delete", "/capsules/cap_an_onomichi", None),
    ("post", "/capsules/cap_jay_fushimi/comments", {"body": "hi", "lat": 35, "lng": 135}),
    ("post", "/capsules/cap_jay_fushimi/reactions", {"emoji": HEART, "lat": 35, "lng": 135}),
])
def test_all_endpoints_require_auth(client, method, path, body):
    kwargs = {"json": body} if body is not None else {}
    assert getattr(client, method)(API + path, **kwargs).status_code == 401
    bad = {"Authorization": "Bearer nope"}
    assert getattr(client, method)(API + path, headers=bad, **kwargs).status_code == 401


@pytest.mark.parametrize("params", [{}, {"lat": 35}, {"lat": 91, "lng": 135}, {"lat": 35, "lng": 181}])
def test_list_requires_valid_position(client, auth, params):
    assert client.get(f"{API}/capsules", params=params, headers=auth("u_an")).status_code == 422
    res = client.get(f"{API}/capsules/cap_jay_fushimi", params=params, headers=auth("u_an"))
    assert res.status_code == 422


# ---- list + visibility ---------------------------------------------------------------
def test_list_shape_and_sorting(client, auth):
    capsules = list_capsules(client, auth("u_an"), FUSHIMI)
    assert capsules, "seed should give u_an visible capsules"
    for c in capsules:
        assert set(c) == SUMMARY_KEYS
        assert set(c["user"]) == USER_KEYS
        assert isinstance(c["distance_m"], int) and isinstance(c["unlock_radius_m"], int)
    distances = [c["distance_m"] for c in capsules]
    assert distances == sorted(distances)
    assert capsules[0]["id"] == "cap_jay_fushimi"


def test_an_unlocks_jays_fushimi_capsule_on_site(client, auth):
    c = by_id(list_capsules(client, auth("u_an"), FUSHIMI))["cap_jay_fushimi"]
    assert c["is_unlocked"] is True and c["lock_reason"] is None
    assert c["distance_m"] <= 150
    assert c["title"] == "For whoever comes to Fushimi next"
    assert "Yotsutsuji" in c["body"]
    assert c["user"]["id"] == "u_jay" and c["is_mine"] is False
    assert c["visibility"] == "friends" and c["open_at"] is None
    assert c["created_at"].startswith("2023-11-19") and c["created_at"].endswith("Z")
    assert c["comment_count"] >= 1
    assert c["reaction_counts"].get(HEART, 0) >= 1


def test_far_away_capsules_are_locked_without_body(client, auth):
    c = by_id(list_capsules(client, auth("u_an"), HOME))["cap_jay_fushimi"]
    assert c["is_unlocked"] is False and c["lock_reason"] == "too_far"
    assert c["body"] is None
    assert c["distance_m"] > 300_000
    # counts stay visible while locked
    assert c["comment_count"] >= 1 and c["reaction_counts"]


def test_visibility_rules(client, auth):
    an = by_id(list_capsules(client, auth("u_an"), DEMACHI))
    assert {"cap_jay_fushimi", "cap_jay_demachi", "cap_mika_delta", "cap_an_future", "cap_an_onomichi"} <= set(an)
    assert "cap_leo_demachi" not in an  # Leo is not a friend
    assert an["cap_an_future"]["is_mine"] is True

    jay = by_id(list_capsules(client, auth("u_jay"), DEMACHI))
    assert "cap_an_onomichi" in jay       # friend + 'friends'
    assert "cap_an_future" not in jay     # private
    assert "cap_leo_demachi" not in jay

    leo = by_id(list_capsules(client, auth("u_leo"), DEMACHI))
    assert set(leo) >= {"cap_leo_demachi"}
    assert not {i for i, c in leo.items() if c["user"]["id"] != "u_leo"}


def test_merchant_without_friends_sees_no_seeded_capsules(client, auth):
    assert list_capsules(client, auth("u_m_kamo"), DEMACHI) == []


def test_author_opens_on_site_then_keeps_it(client, auth):
    c = by_id(list_capsules(client, auth("u_an"), HOME))["cap_an_onomichi"]
    assert c["is_mine"] is True
    assert c["is_unlocked"] is False and c["lock_reason"] == "too_far" and c["body"] is None
    c = by_id(list_capsules(client, auth("u_an"), ONOMICHI))["cap_an_onomichi"]
    assert c["is_unlocked"] is True and c["body"]
    # opened once on site: stays open from anywhere
    c = by_id(list_capsules(client, auth("u_an"), HOME))["cap_an_onomichi"]
    assert c["is_unlocked"] is True and c["lock_reason"] is None and c["body"]


def test_seeded_future_capsule_respects_open_at(client, auth, monkeypatch):
    monkeypatch.setattr(service, "utcnow", lambda: datetime(2027, 3, 1, tzinfo=timezone.utc))
    c = by_id(list_capsules(client, auth("u_an"), HOME))["cap_an_future"]
    assert c["title"] == "To me, one year from now"
    assert c["visibility"] == "private" and c["open_at"].startswith("2027-03-14T11:00")
    assert c["distance_m"] <= c["unlock_radius_m"]
    assert c["lock_reason"] == "not_yet" and c["body"] is None  # opening: test_time_travel_opens_future_capsule


def test_time_travel_opens_future_capsule(client, auth, monkeypatch, db):
    monkeypatch.setattr(service, "utcnow", lambda: datetime(2027, 3, 1, tzinfo=timezone.utc))
    c = get_capsule(client, auth("u_an"), "cap_an_future", HOME).json()["capsule"]
    assert c["lock_reason"] == "not_yet" and c["body"] is None
    # a time-locked capsule is not remembered as opened
    assert db.execute("SELECT COUNT(*) AS n FROM capsule_unlocks WHERE capsule_id = 'cap_an_future'").fetchone()["n"] == 0
    monkeypatch.setattr(service, "utcnow", lambda: datetime(2027, 3, 15, tzinfo=timezone.utc))
    c = get_capsule(client, auth("u_an"), "cap_an_future", HOME).json()["capsule"]
    assert c["is_unlocked"] is True and "one year from now" in c["body"]


# ---- unlock on site: approximate circle until on site ------------------------------------
SEED_SPOTS = {c[0]: (c[4], c[5]) for c in capsules_seed.CAPSULES}


def assert_approximate(c, real, viewer):
    """`c` shows an approximate circle around `real` for a viewer at `viewer` (a preset)."""
    assert c["approx_radius_m"] == APPROX_RADIUS_M == 400
    shown = (c["lat"], c["lng"])
    assert shown != real
    offset = haversine_m(shown[0], shown[1], real[0], real[1])
    assert 0.25 * APPROX_RADIUS_M - 1 <= offset <= 0.75 * APPROX_RADIUS_M + 1  # inside the circle
    assert c["distance_m"] == round(haversine_m(viewer["lat"], viewer["lng"], *shown))


def test_visible_spot_shows_the_circle_until_on_site():
    row = {"id": "cap_x", "user_id": "u_jay", "lat": 35.0, "lng": 135.0, "unlock_radius_m": 150}
    exact = {"lat": 35.0, "lng": 135.0, "approx_radius_m": None, "distance_m": None}
    near_but_outside = away_from_circle(row, 350)  # 350 m away, outside circle and radius
    assert service.visible_spot(row, "u_an", *near_but_outside)["approx_radius_m"] == APPROX_RADIUS_M
    # inside the circle, or within unlock_radius_m: exact spot
    assert service.visible_spot(row, "u_an", *service.approx_centre(row)) == exact
    assert service.visible_spot(row, "u_an", *away_from_circle(row, 149)) == exact
    # opened before, or the author: exact spot from anywhere
    assert service.visible_spot(row, "u_an", 36.0, 135.0, unlocked={"cap_x"}) == exact
    assert service.visible_spot(row, "u_jay", *near_but_outside) == exact


def test_friends_far_capsule_shows_stable_approximate_spot(client, auth):
    real = SEED_SPOTS["cap_jay_fushimi"]
    first = by_id(list_capsules(client, auth("u_an"), DEMACHI))["cap_jay_fushimi"]
    assert_approximate(first, real, DEMACHI)
    assert first["is_unlocked"] is False and first["lock_reason"] == "too_far"
    again = by_id(list_capsules(client, auth("u_an"), DEMACHI))["cap_jay_fushimi"]
    assert (again["lat"], again["lng"]) == (first["lat"], first["lng"])
    # same centre from anywhere far away, and for every viewer
    home = by_id(list_capsules(client, auth("u_an"), HOME))["cap_jay_fushimi"]
    assert (home["lat"], home["lng"]) == (first["lat"], first["lng"])
    assert_approximate(home, real, HOME)
    mika = by_id(list_capsules(client, auth("u_mika"), DEMACHI))["cap_jay_fushimi"]
    assert (mika["lat"], mika["lng"]) == (first["lat"], first["lng"])


def test_detail_is_gated_like_the_list(client, auth):
    listed = by_id(list_capsules(client, auth("u_an"), HOME))["cap_jay_fushimi"]
    res = get_capsule(client, auth("u_an"), "cap_jay_fushimi", HOME)
    assert res.status_code == 200
    c = res.json()["capsule"]
    assert_approximate(c, SEED_SPOTS["cap_jay_fushimi"], HOME)
    assert (c["lat"], c["lng"], c["distance_m"]) == (listed["lat"], listed["lng"], listed["distance_m"])
    assert c["body"] is None and c["comments"] == []
    # on site: exact spot again
    c = get_capsule(client, auth("u_an"), "cap_jay_fushimi", FUSHIMI).json()["capsule"]
    assert (c["lat"], c["lng"]) == SEED_SPOTS["cap_jay_fushimi"] and c["approx_radius_m"] is None


def test_walking_into_the_circle_opens_and_keeps_the_capsule(client, auth, make_capsule):
    created = make_capsule("u_jay", unlock_radius_m=50)
    row = {"id": created["id"], "lat": created["lat"], "lng": created["lng"]}
    # Nearby but outside the circle: still only the circle, no second smaller one.
    near = dict(zip(("lat", "lng"), away_from_circle(row, 350)))
    c = by_id(list_capsules(client, auth("u_an"), near))[created["id"]]
    assert c["approx_radius_m"] == APPROX_RADIUS_M and c["is_unlocked"] is False and c["body"] is None
    centre = {"lat": c["lat"], "lng": c["lng"]}
    assert (c["lat"], c["lng"]) == service.approx_centre(row)
    # Anywhere inside the big circle: exact spot and content at once.
    edge = dict(zip(("lat", "lng"), offset_point(centre["lat"], centre["lng"], APPROX_RADIUS_M - 5, 2.0)))
    c = get_capsule(client, auth("u_an"), created["id"], edge).json()["capsule"]
    assert c["approx_radius_m"] is None and c["is_unlocked"] is True and c["body"] == "Test message"
    # Remembered: open from far away, comments too.
    far = get_capsule(client, auth("u_an"), created["id"], HOME).json()["capsule"]
    assert far["is_unlocked"] is True and far["approx_radius_m"] is None and far["distance_m"] > 300_000
    res = client.post(f"{API}/capsules/{created['id']}/comments",
                      json={"body": "Read it on the train home", **at(HOME)}, headers=auth("u_an"))
    assert res.status_code == 201
    # Only for that account: Mika has never been there.
    mika = get_capsule(client, auth("u_mika"), created["id"], HOME).json()["capsule"]
    assert mika["is_unlocked"] is False and mika["approx_radius_m"] == APPROX_RADIUS_M


def test_own_far_capsule_shows_exact_spot(client, auth):
    c = by_id(list_capsules(client, auth("u_an"), HOME))["cap_an_onomichi"]
    assert c["is_mine"] is True and c["approx_radius_m"] is None
    assert (c["lat"], c["lng"]) == SEED_SPOTS["cap_an_onomichi"]
    assert c["distance_m"] == round(haversine_m(HOME["lat"], HOME["lng"], *SEED_SPOTS["cap_an_onomichi"]))
    # ...while a friend far away only gets the approximate circle
    jay = by_id(list_capsules(client, auth("u_jay"), HOME))["cap_an_onomichi"]
    assert_approximate(jay, SEED_SPOTS["cap_an_onomichi"], HOME)


def test_mikas_note_opens_at_an_home(client, auth):
    real = SEED_SPOTS["cap_mika_shimokita"]
    assert 60 <= haversine_m(HOME["lat"], HOME["lng"], *real) <= 100
    c = by_id(list_capsules(client, auth("u_an"), HOME))["cap_mika_shimokita"]
    assert c["user"]["id"] == "u_mika" and c["visibility"] == "friends" and c["unlock_radius_m"] == 150
    assert c["is_unlocked"] is True and c["approx_radius_m"] is None and "melon pan" in c["body"]
    detail = get_capsule(client, auth("u_an"), "cap_mika_shimokita", HOME).json()["capsule"]
    assert [cm["user"]["id"] for cm in detail["comments"]] == ["u_an", "u_jay"]
    assert HEART in detail["my_reactions"]


def test_jays_ramen_capsule_is_approximate_from_home_and_opens_on_the_spot(client, auth):
    real = SEED_SPOTS["cap_jay_uehara"]
    assert 1300 <= haversine_m(HOME["lat"], HOME["lng"], *real) <= 1600
    c = by_id(list_capsules(client, auth("u_an"), HOME))["cap_jay_uehara"]
    assert_approximate(c, real, HOME)
    assert c["is_unlocked"] is False and c["lock_reason"] == "too_far" and c["body"] is None
    spot = {"lat": real[0], "lng": real[1]}
    c = by_id(list_capsules(client, auth("u_an"), spot))["cap_jay_uehara"]
    assert c["is_unlocked"] is True and "ramen" in c["body"]
    # back home it stays open, with the exact spot
    c = by_id(list_capsules(client, auth("u_an"), HOME))["cap_jay_uehara"]
    assert c["is_unlocked"] is True and c["approx_radius_m"] is None and (c["lat"], c["lng"]) == real


@pytest.mark.parametrize("capsule_id,preset", [
    ("cap_mika_nishijin", "kyoto_nishijin"),
    ("cap_jay_fushimi", "kyoto_fushimi"),
])
def test_kyoto_capsules_open_at_their_presets(client, auth, capsule_id, preset):
    c = by_id(list_capsules(client, auth("u_an"), preset_by_id(preset)))[capsule_id]
    assert c["is_unlocked"] is True and c["body"]


def test_jays_fushimi_capsule_is_untouched_by_an(client, auth, db):
    """Story rule: An skipped Fushimi in 2025, so unlocking Jay's capsule in the demo is her first find."""
    assert db.execute("SELECT COUNT(*) FROM capsule_comments WHERE capsule_id = 'cap_jay_fushimi'"
                      " AND user_id = 'u_an'").fetchone()[0] == 0
    assert db.execute("SELECT COUNT(*) FROM capsule_reactions WHERE capsule_id = 'cap_jay_fushimi'"
                      " AND user_id = 'u_an'").fetchone()[0] == 0
    assert not [c for c in capsules_seed.CAPSULES if c[1] == "u_an" and
                haversine_m(FUSHIMI["lat"], FUSHIMI["lng"], c[4], c[5]) <= 1500]
    c = get_capsule(client, auth("u_an"), "cap_jay_fushimi", FUSHIMI).json()["capsule"]
    assert c["is_unlocked"] is True and "u_an" not in {cm["user"]["id"] for cm in c["comments"]}


def test_seeded_comments_and_reactions_are_consistent(client, db):
    capsules = {c[0]: c for c in capsules_seed.CAPSULES}
    friends = {(r["user_id"], r["friend_id"]) for r in db.execute("SELECT user_id, friend_id FROM friendships")}
    for _, capsule_id, user_id, body, created_at in capsules_seed.COMMENTS:
        cap_row = capsules[capsule_id]
        assert created_at > cap_row[10] and created_at < "2026-12-01", capsule_id
        # Friends' capsules: only the author and friends comment. Public ones are guestbooks.
        assert cap_row[8] == "public" or user_id == cap_row[1] or (user_id, cap_row[1]) in friends
        assert 0 < len(body) <= 500
    for capsule_id, user_id, emoji, created_at in capsules_seed.REACTIONS:
        assert emoji in ALLOWED_EMOJI and created_at >= capsules[capsule_id][10]
    for c in capsules_seed.CAPSULES:
        assert 50 <= c[7] <= 1000


def test_gated_capsules_sort_by_approximate_distance(client, auth):
    capsules = list_capsules(client, auth("u_an"), HOME)
    assert any(c["approx_radius_m"] for c in capsules)
    keys = [(c["distance_m"], c["created_at"]) for c in capsules]
    assert keys == sorted(keys)


# ---- detail ----------------------------------------------------------------------------
def test_detail_unlocked_has_comments_and_reactions(client, auth):
    res = get_capsule(client, auth("u_an"), "cap_jay_fushimi", FUSHIMI)
    assert res.status_code == 200
    c = res.json()["capsule"]
    assert set(c) == DETAIL_KEYS
    assert c["body"] and c["is_unlocked"] is True
    assert len(c["comments"]) == c["comment_count"] >= 1
    first = c["comments"][0]
    assert set(first) == {"id", "user", "body", "created_at"}
    assert first["user"]["id"] == "u_mika" and first["created_at"].startswith("2024")
    times = [cm["created_at"] for cm in c["comments"]]
    assert times == sorted(times)  # old -> new
    assert list(c["reaction_counts"]) == [e for e in ALLOWED_EMOJI if e in c["reaction_counts"]]
    assert c["my_reactions"] == []

    mika = get_capsule(client, auth("u_mika"), "cap_jay_fushimi", FUSHIMI).json()["capsule"]
    assert HEART in mika["my_reactions"]


def test_detail_locked_hides_body_and_comments(client, auth):
    c = get_capsule(client, auth("u_an"), "cap_jay_fushimi", HOME).json()["capsule"]
    assert c["is_unlocked"] is False and c["lock_reason"] == "too_far"
    assert c["body"] is None and c["comments"] == []
    assert c["comment_count"] >= 1  # count is still public


@pytest.mark.parametrize("user_id,capsule_id", [
    ("u_an", "cap_leo_demachi"),   # not a friend
    ("u_jay", "cap_an_future"),    # friend, but private
    ("u_an", "cap_does_not_exist"),
])
def test_detail_invisible_is_404(client, auth, user_id, capsule_id):
    res = get_capsule(client, auth(user_id), capsule_id, DEMACHI)
    assert res.status_code == 404
    assert res.json()["detail"]


# ---- create ----------------------------------------------------------------------------
def test_create_capsule_defaults(client, auth, make_capsule):
    c = make_capsule("u_an", title="  Sunset at Fushimi  ", body="Bring water!")
    assert set(c) == DETAIL_KEYS
    assert c["id"].startswith("cap_")
    assert c["title"] == "Sunset at Fushimi"   # trimmed
    assert c["unlock_radius_m"] == 150 and c["visibility"] == "friends"
    assert c["place_label"] == "Kyoto · Fushimi Inari"  # default = area label
    assert c["open_at"] is None and c["created_at"].endswith("Z")
    assert c["user"]["id"] == "u_an" and c["is_mine"] is True
    assert c["is_unlocked"] is True and c["distance_m"] == 0 and c["body"] == "Bring water!"
    assert c["approx_radius_m"] is None
    assert (c["lat"], c["lng"]) == (FUSHIMI["lat"], FUSHIMI["lng"])
    assert c["comments"] == [] and c["comment_count"] == 0
    assert c["reaction_counts"] == {} and c["my_reactions"] == []
    # visible to a friend, invisible to a stranger
    assert get_capsule(client, auth("u_jay"), c["id"], FUSHIMI).status_code == 200
    assert get_capsule(client, auth("u_leo"), c["id"], FUSHIMI).status_code == 404


def test_create_private_with_label_radius_and_open_at(client, auth, make_capsule):
    c = make_capsule("u_an", place_label="Summit of Mount Inari", unlock_radius_m=1000, visibility="private",
                     open_at="2099-01-01")
    assert c["place_label"] == "Summit of Mount Inari" and c["unlock_radius_m"] == 1000
    assert c["open_at"] == "2099-01-01T00:00:00.000Z"
    assert c["is_unlocked"] is False and c["lock_reason"] == "not_yet" and c["body"] is None
    assert get_capsule(client, auth("u_jay"), c["id"], FUSHIMI).status_code == 404


def test_create_normalizes_open_at_offset(make_capsule):
    c = make_capsule("u_an", open_at="2099-03-01T00:00:00+09:00")
    assert c["open_at"] == "2099-02-28T15:00:00.000Z"
    assert c["lock_reason"] == "not_yet"


def test_create_open_at_minutes_ahead_is_accepted(client, auth, make_capsule, monkeypatch):
    now = datetime(2026, 12, 18, 9, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(service, "utcnow", lambda: now)
    c = make_capsule("u_an", open_at="2026-12-18T09:01:00Z")  # "in 1 minute"
    assert c["open_at"] == "2026-12-18T09:01:00.000Z" and c["lock_reason"] == "not_yet"
    # ...and it unlocks for a viewer on site once the clock passes open_at.
    monkeypatch.setattr(service, "utcnow", lambda: now + timedelta(minutes=1))
    c = get_capsule(client, auth("u_an"), c["id"], FUSHIMI).json()["capsule"]
    assert c["is_unlocked"] is True and c["body"] == "Test message"


@pytest.mark.parametrize("open_at", [
    "2026-12-18T09:00:00Z",          # exactly now
    "2026-12-18T08:59:59Z",          # one second ago
    "2026-12-18T17:59:00+09:00",     # one minute ago, written with an offset
    "2026-12-18",                    # date-only = midnight UTC today, already past
    "2020-03-01T00:00:00+09:00",
])
def test_create_rejects_open_at_not_in_future(client, auth, db, monkeypatch, open_at):
    monkeypatch.setattr(service, "utcnow", lambda: datetime(2026, 12, 18, 9, 0, tzinfo=timezone.utc))
    before = db.execute("SELECT COUNT(*) FROM capsules").fetchone()[0]
    payload = {"title": "t", "body": "b", **at(FUSHIMI), "open_at": open_at}
    res = client.post(f"{API}/capsules", json=payload, headers=auth("u_an"))
    assert res.status_code == 422, res.text
    assert "future" in res.json()["detail"], "expected a clear English message"
    after = db.execute("SELECT COUNT(*) FROM capsules").fetchone()[0]
    assert after == before, "a rejected capsule must not be stored"


@pytest.mark.parametrize("open_at", [None, ""])
def test_create_without_open_at_is_unrestricted(make_capsule, open_at):
    c = make_capsule("u_an", open_at=open_at)
    assert c["open_at"] is None and c["is_unlocked"] is True


@pytest.mark.parametrize("override", [
    {"title": ""}, {"title": "   "}, {"title": "x" * 81},
    {"body": ""}, {"body": "x" * 2001},
    {"unlock_radius_m": 49}, {"unlock_radius_m": 1001},
    {"visibility": "everyone"}, {"lat": 91}, {"lng": -181},
    {"open_at": "next tuesday"}, {"place_label": "x" * 81},
    # valid ISO but outside year 1..9999 once converted to UTC (used to be a 500)
    {"open_at": "9999-12-31T23:59:59-01:00"}, {"open_at": "0001-01-01T00:00:00+01:00"},
])
def test_create_validation(client, auth, override):
    payload = {"title": "t", "body": "b", **at(FUSHIMI), **override}
    res = client.post(f"{API}/capsules", json=payload, headers=auth("u_an"))
    assert res.status_code == 422, res.text


@pytest.mark.parametrize("missing", ["title", "body", "lat", "lng"])
def test_create_missing_fields(client, auth, missing):
    payload = {"title": "t", "body": "b", **at(FUSHIMI)}
    payload.pop(missing)
    assert client.post(f"{API}/capsules", json=payload, headers=auth("u_an")).status_code == 422


def test_create_boundary_values_ok(make_capsule):
    c = make_capsule("u_jay", title="x" * 80, body="x" * 2000, unlock_radius_m=50)
    assert len(c["title"]) == 80 and c["unlock_radius_m"] == 50


# ---- delete ----------------------------------------------------------------------------
def test_delete_only_author(client, auth, db, make_capsule):
    c = make_capsule("u_an")
    client.post(f"{API}/capsules/{c['id']}/comments", json={"body": "hi", **at(FUSHIMI)}, headers=auth("u_jay"))
    client.post(f"{API}/capsules/{c['id']}/reactions", json={"emoji": "🙌", **at(FUSHIMI)}, headers=auth("u_jay"))

    res = client.delete(f"{API}/capsules/{c['id']}", headers=auth("u_jay"))  # friend, not author
    assert res.status_code == 403 and res.json()["detail"]
    assert client.delete(f"{API}/capsules/{c['id']}", headers=auth("u_leo")).status_code == 404

    res = client.delete(f"{API}/capsules/{c['id']}", headers=auth("u_an"))
    assert res.status_code == 200 and res.json() == {"ok": True}
    assert get_capsule(client, auth("u_an"), c["id"], FUSHIMI).status_code == 404
    assert client.delete(f"{API}/capsules/{c['id']}", headers=auth("u_an")).status_code == 404
    # comments + reactions cascade
    for table in ("capsule_comments", "capsule_reactions"):
        n = db.execute(f"SELECT COUNT(*) FROM {table} WHERE capsule_id = ?", (c["id"],)).fetchone()[0]
        assert n == 0


def test_author_can_delete_from_anywhere(client, auth, make_capsule):
    c = make_capsule("u_an")
    assert client.delete(f"{API}/capsules/{c['id']}", headers=auth("u_an")).status_code == 200


# ---- comments ----------------------------------------------------------------------------
def test_comment_when_unlocked(client, auth, make_capsule):
    c = make_capsule("u_an")
    res = client.post(f"{API}/capsules/{c['id']}/comments",
                      json={"body": "  I made it here too! ", **at(FUSHIMI)}, headers=auth("u_mika"))
    assert res.status_code == 201, res.text
    comment = res.json()["comment"]
    assert set(comment) == {"id", "user", "body", "created_at"}
    assert comment["id"].startswith("cmt_") and comment["body"] == "I made it here too!"
    assert comment["user"] == {"id": "u_mika", "display_name": "Mika", "avatar": "🌸",
                               "color": "#db2777", "account_type": "member"}
    detail = get_capsule(client, auth("u_an"), c["id"], FUSHIMI).json()["capsule"]
    assert detail["comment_count"] == 1 and detail["comments"][0]["id"] == comment["id"]


def test_comment_too_far_is_403_with_message(client, auth, make_capsule):
    c = make_capsule("u_an")
    res = client.post(f"{API}/capsules/{c['id']}/comments",
                      json={"body": "hi", **at(DEMACHI)}, headers=auth("u_jay"))
    assert res.status_code == 403
    detail = res.json()["detail"]
    assert "locked" in detail and "150 m" in detail


def test_comment_not_yet_is_403(client, auth, make_capsule):
    c = make_capsule("u_an", open_at="2099-01-01T00:00:00Z")
    res = client.post(f"{API}/capsules/{c['id']}/comments",
                      json={"body": "hi", **at(FUSHIMI)}, headers=auth("u_an"))
    assert res.status_code == 403 and "opening time" in res.json()["detail"]


def test_comment_invisible_is_404(client, auth):
    res = client.post(f"{API}/capsules/cap_leo_demachi/comments",
                      json={"body": "hi", **at(DEMACHI)}, headers=auth("u_an"))
    assert res.status_code == 404


@pytest.mark.parametrize("payload", [
    {"body": ""}, {"body": "  "}, {"body": "x" * 501},
    {"body": "hi", "lat": None}, {"body": "hi", "lat": 100},
])
def test_comment_validation(client, auth, payload):
    body = {**at(FUSHIMI), **payload}
    body = {k: v for k, v in body.items() if v is not None}
    res = client.post(f"{API}/capsules/cap_jay_fushimi/comments", json=body, headers=auth("u_an"))
    assert res.status_code == 422


# ---- reactions ----------------------------------------------------------------------------
def react(client, headers, capsule_id, emoji, place=FUSHIMI):
    return client.post(f"{API}/capsules/{capsule_id}/reactions", json={"emoji": emoji, **at(place)}, headers=headers)


def test_reaction_toggle(client, auth, make_capsule):
    c = make_capsule("u_an")
    res = react(client, auth("u_jay"), c["id"], "🌸")
    assert res.status_code == 200
    assert res.json() == {"reaction_counts": {"🌸": 1}, "my_reactions": ["🌸"]}

    res = react(client, auth("u_mika"), c["id"], "🌸").json()
    assert res == {"reaction_counts": {"🌸": 2}, "my_reactions": ["🌸"]}
    res = react(client, auth("u_jay"), c["id"], HEART).json()
    assert res["reaction_counts"] == {HEART: 1, "🌸": 2}   # ALLOWED_EMOJI order
    assert res["my_reactions"] == [HEART, "🌸"]

    res = react(client, auth("u_jay"), c["id"], "🌸").json()  # toggle off
    assert res == {"reaction_counts": {HEART: 1, "🌸": 1}, "my_reactions": [HEART]}

    detail = get_capsule(client, auth("u_jay"), c["id"], FUSHIMI).json()["capsule"]
    assert detail["reaction_counts"] == {HEART: 1, "🌸": 1} and detail["my_reactions"] == [HEART]


def test_concurrent_reaction_toggles_never_fail(client, db, monkeypatch):
    """Two toggles at once both find no reaction and both add it: the second insert must
    not hit the primary key (it raised a 500). Simulated without threads: another
    connection adds and commits the reaction between this toggle's DELETE and INSERT."""
    key = ("cap_noor_ikenoue", "u_an", HEART)
    find = "SELECT COUNT(*) AS n FROM capsule_reactions WHERE capsule_id = ? AND user_id = ? AND emoji = ?"
    assert db.execute(find, key).fetchone()["n"] == 0
    other, real_now_iso = get_conn(), service.now_iso

    def meanwhile():  # evaluated for the INSERT, after the DELETE found nothing
        other.execute("INSERT INTO capsule_reactions (capsule_id, user_id, emoji, created_at)"
                      " VALUES (?, ?, ?, ?)", key + (real_now_iso(),))
        other.commit()
        return real_now_iso()

    monkeypatch.setattr(service, "now_iso", meanwhile)
    try:
        assert service.toggle_reaction(db, *key) is True
        db.commit()
        assert db.execute(find, key).fetchone()["n"] == 1
    finally:
        db.rollback()
        db.execute("DELETE FROM capsule_reactions WHERE capsule_id = ? AND user_id = ? AND emoji = ?", key)
        db.commit()
        other.close()


def test_reaction_bare_heart_is_normalized(client, auth, make_capsule):
    c = make_capsule("u_an")
    res = react(client, auth("u_an"), c["id"], "❤")
    assert res.status_code == 200 and res.json()["my_reactions"] == [HEART]


@pytest.mark.parametrize("emoji", ["👍", "", "❤️❤️", "heart"])
def test_reaction_rejects_unknown_emoji(client, auth, emoji):
    assert react(client, auth("u_an"), "cap_jay_fushimi", emoji).status_code == 422


def test_reaction_requires_unlock(client, auth):
    res = react(client, auth("u_an"), "cap_jay_fushimi", HEART, place=HOME)
    assert res.status_code == 403 and "go back to the spot" in res.json()["detail"]


def test_reaction_invisible_is_404(client, auth):
    assert react(client, auth("u_an"), "cap_leo_demachi", HEART, place=DEMACHI).status_code == 404
    assert react(client, auth("u_an"), "cap_nope", HEART).status_code == 404


# ---- seed ----------------------------------------------------------------------------------
def test_seed_is_idempotent(db):
    def counts():
        return [db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                for t in ("capsules", "capsule_comments", "capsule_reactions")]
    before = counts()
    capsules_seed.seed(db)
    db.commit()
    assert counts() == before


def test_seed_story_positions():
    rows = {c[0]: c for c in capsules_seed.CAPSULES}
    fushimi = rows["cap_jay_fushimi"]
    assert haversine_m(FUSHIMI["lat"], FUSHIMI["lng"], fushimi[4], fushimi[5]) <= fushimi[7]
    for cid in ("cap_jay_demachi", "cap_mika_delta"):
        r = rows[cid]
        assert haversine_m(DEMACHI["lat"], DEMACHI["lng"], r[4], r[5]) <= r[7]
    onomichi = rows["cap_an_onomichi"]
    assert haversine_m(ONOMICHI["lat"], ONOMICHI["lng"], onomichi[4], onomichi[5]) <= onomichi[7]
    assert all(e in ALLOWED_EMOJI for _, _, e, _ in capsules_seed.REACTIONS)


def test_seed_future_capsule_stays_in_the_future_for_the_demo():
    rows = {c[0]: c for c in capsules_seed.CAPSULES}
    open_at = datetime.fromisoformat(rows["cap_an_future"][9].replace("Z", "+00:00"))
    assert open_at >= datetime(2027, 3, 1, tzinfo=timezone.utc)


def test_seed_content_is_english():
    """Seed text is shown to non-Chinese-speaking collaborators: no CJK / kana allowed."""
    def has_cjk(text):
        return any("\u3040" <= ch <= "\u30ff" or "\u3400" <= ch <= "\u9fff" or "\uff00" <= ch <= "\uffef"
                   for ch in text)
    texts = [v for row in capsules_seed.CAPSULES for v in row if isinstance(v, str)]
    texts += [row[3] for row in capsules_seed.COMMENTS]
    offenders = [t[:40] for t in texts if has_cjk(t)]
    assert not offenders, f"non-English seed text: {offenders}"


# ---- transactions ---------------------------------------------------------------------
def test_service_writes_do_not_commit(db):
    """Services never commit; the router's `with transaction(conn):` does."""
    capsule_id = service.create_capsule(db, "u_an", {
        "title": "uncommitted", "body": "b", "lat": FUSHIMI["lat"], "lng": FUSHIMI["lng"],
        "unlock_radius_m": 150, "visibility": "friends", "open_at": None,
    })
    service.add_comment(db, capsule_id, {"id": "u_an", "display_name": "An", "avatar": "", "color": "",
                                         "account_type": "member"}, "hi")
    assert service.toggle_reaction(db, capsule_id, "u_an", HEART) is True
    assert db.in_transaction
    db.rollback()
    assert db.execute("SELECT 1 FROM capsules WHERE id = ?", (capsule_id,)).fetchone() is None


# ---- public capsules -----------------------------------------------------------------
NISHIJIN = preset_by_id("kyoto_nishijin")
STRANGER_PUBLIC_NEAR_HOME = {"cap_sora_daita", "cap_sora_hanegi", "cap_noor_ikenoue"}


def list_with_public(client, headers, place):
    res = client.get(f"{API}/capsules", params={**at(place), "include_public": "true"}, headers=headers)
    assert res.status_code == 200, res.text
    return res.json()["capsules"]


def test_strangers_public_capsules_are_opt_in(client, auth):
    default = {c["id"]: c for c in list_capsules(client, auth("u_an"), HOME)}
    assert not STRANGER_PUBLIC_NEAR_HOME & set(default)
    assert {c["relation"] for c in default.values()} <= {"mine", "friend"}
    # An's own public capsule is listed like any of her own.
    assert default["cap_an_station"]["visibility"] == "public"
    assert default["cap_an_station"]["relation"] == "mine"


def test_include_public_adds_nearby_strangers_only(client, auth):
    caps = {c["id"]: c for c in list_with_public(client, auth("u_an"), HOME)}
    assert STRANGER_PUBLIC_NEAR_HOME <= set(caps)
    for cid in STRANGER_PUBLIC_NEAR_HOME:
        assert caps[cid]["relation"] == "stranger" and caps[cid]["visibility"] == "public"
    # A stranger's 'friends' capsule never shows; Kyoto is beyond 10 km.
    assert "cap_sora_crew" not in caps
    assert "cap_noor_fushimi" not in caps and "cap_elena_nishijin" not in caps
    # Friends' and own capsules are still there.
    assert {"cap_mika_shimokita", "cap_an_future", "cap_an_station"} <= set(caps)


def test_strangers_public_capsules_follow_unlock_on_site(client, auth):
    caps = {c["id"]: c for c in list_with_public(client, auth("u_an"), HOME)}
    daita, hanegi = caps["cap_sora_daita"], caps["cap_sora_hanegi"]
    # Daita is ~680 m from home: whether home lies inside its circle depends on the secret.
    real = SEED_SPOTS["cap_sora_daita"]
    row = {"id": "cap_sora_daita", "lat": real[0], "lng": real[1], "unlock_radius_m": 120}
    if service.is_on_site(row, HOME["lat"], HOME["lng"]):
        assert daita["approx_radius_m"] is None and daita["is_unlocked"] is True and daita["body"]
    else:
        assert daita["approx_radius_m"] == APPROX_RADIUS_M and daita["is_unlocked"] is False and daita["body"] is None
    assert hanegi["approx_radius_m"] == APPROX_RADIUS_M  # ~1.1 km: beyond any circle
    fushimi = {c["id"]: c for c in list_with_public(client, auth("u_an"), FUSHIMI)}
    assert fushimi["cap_noor_fushimi"]["is_unlocked"] is True and fushimi["cap_noor_fushimi"]["body"]
    assert fushimi["cap_elena_yotsutsuji"]["approx_radius_m"] == APPROX_RADIUS_M
    assert "cap_leo_demachi" not in {c["id"] for c in list_with_public(client, auth("u_an"), DEMACHI)}


@pytest.fixture
def noor_fushimi_untouched(db):
    """Undo what An does to the seeded public capsule in the next test (tests share one DB;
    the seed has no rows of An's on it)."""
    yield
    for table in ("capsule_comments", "capsule_reactions", "capsule_unlocks"):
        db.execute(f"DELETE FROM {table} WHERE capsule_id = 'cap_noor_fushimi' AND user_id = 'u_an'")
    db.commit()


def test_public_capsule_opens_by_id_and_takes_strangers_comments(client, auth, noor_fushimi_untouched):
    an = auth("u_an")
    far = get_capsule(client, an, "cap_noor_fushimi", HOME)
    assert far.status_code == 200 and far.json()["capsule"]["approx_radius_m"] == APPROX_RADIUS_M
    # Locked from far away until An has been there.
    res = client.post(f"{API}/capsules/cap_noor_fushimi/comments",
                      json={"body": "hi", **at(HOME)}, headers=an)
    assert res.status_code == 403
    on_site = get_capsule(client, an, "cap_noor_fushimi", FUSHIMI).json()["capsule"]
    assert on_site["relation"] == "stranger" and on_site["comments"]
    res = client.post(f"{API}/capsules/cap_noor_fushimi/comments",
                      json={"body": "Found a key on the third fox!", **at(FUSHIMI)}, headers=an)
    assert res.status_code == 201, res.text
    res = client.post(f"{API}/capsules/cap_noor_fushimi/reactions",
                      json={"emoji": "🙌", **at(FUSHIMI)}, headers=an)
    assert res.status_code == 200 and "🙌" in res.json()["my_reactions"]
    # The on-site visit unlocked it permanently (docs/API.md "Permanent unlock"): An can
    # now also comment from home.
    res = client.post(f"{API}/capsules/cap_noor_fushimi/comments",
                      json={"body": "back home", **at(HOME)}, headers=an)
    assert res.status_code == 201, res.text
    # Strangers' non-public capsules stay hidden.
    assert get_capsule(client, an, "cap_sora_crew", HOME).status_code == 404
    assert client.delete(f"{API}/capsules/cap_noor_fushimi", headers=an).status_code == 403


def test_friends_public_capsule_is_listed_without_the_switch(client, auth, make_capsule):
    cid = make_capsule("u_jay", title="Open to all", body="b", visibility="public", **at(HOME))["id"]
    caps = {c["id"]: c for c in list_capsules(client, auth("u_an"), HOME)}
    assert caps[cid]["relation"] == "friend" and caps[cid]["visibility"] == "public"
    # Anyone near it sees it with the switch on, as a stranger.
    near = {c["id"]: c for c in list_with_public(client, auth("u_leo"), HOME)}
    assert near[cid]["relation"] == "stranger"


def test_stranger_radius_uses_the_distance_shown(client, auth, db):
    """The 10 km cut for strangers' public capsules uses the distance shown, i.e. to the
    approximate centre while the spot is hidden (ARCHITECTURE §1). A cut by the real
    distance would let anyone find the real spot by moving along the edge of the list."""
    row = service.get_visible_capsule(db, "u_an", "cap_noor_ikenoue")  # a stranger's public capsule
    spot, centre = (row["lat"], row["lng"]), service.approx_centre(row)
    gap = haversine_m(*spot, *centre)  # 25-75 % of APPROX_RADIUS_M
    towards_centre = math.atan2((centre[1] - spot[1]) * math.cos(math.radians(spot[0])), centre[0] - spot[0])
    radius = STRANGER_CAPSULE_RADIUS_M

    def listed_from(lat, lng):
        return {c["id"]: c for c in list_with_public(client, auth("u_an"), {"lat": lat, "lng": lng})}

    # Past the centre: the centre is inside the radius, the real spot outside -> listed.
    lat, lng = offset_point(*centre, radius - gap / 2, towards_centre)
    assert haversine_m(lat, lng, *centre) <= radius < haversine_m(lat, lng, *spot)
    capsule = listed_from(lat, lng)["cap_noor_ikenoue"]
    assert capsule["approx_radius_m"] == APPROX_RADIUS_M and capsule["distance_m"] <= radius
    # Past the real spot: the spot is inside the radius, the centre outside -> not listed.
    lat, lng = offset_point(*spot, radius - gap / 2, towards_centre + math.pi)
    assert haversine_m(lat, lng, *spot) <= radius < haversine_m(lat, lng, *centre)
    assert "cap_noor_ikenoue" not in listed_from(lat, lng)
