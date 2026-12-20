"""capsules feature: unlock rules, visibility, endpoints (docs/API.md "capsules").

Every test makes the people and capsules it needs (see the fixtures below); capsules
are posted at Ookayama unless a test says otherwise. Positions: OOKAYAMA is "on site",
JIYUGAOKA (~1.6 km) is nearby but outside any approximate circle, SHIBUYA (~6 km) is
within the 10 km stranger radius, FUNABASHI (~29 km) is far away.
"""
import math
from datetime import datetime, timedelta, timezone

import pytest

from backend.app.core.config import STRANGER_CAPSULE_RADIUS_M
from backend.app.core.db import get_conn
from backend.app.core.geo import haversine_m, offset_point
from backend.app.features.capsules import service
from backend.app.features.capsules.schemas import ALLOWED_EMOJI, HEART
from conftest import API, FUNABASHI, JIYUGAOKA, OOKAYAMA, SHIBUYA, at, bearing

HINT = service.HINT_RADIUS_M  # someone else's capsule shows this circle until you are on site

SUMMARY_KEYS = {
    "id", "user", "title", "place_label", "lat", "lng", "unlock_radius_m", "visibility",
    "approx_radius_m", "open_at", "created_at", "distance_m", "is_unlocked", "lock_reason", "is_mine", "relation",
    "comment_count", "reaction_counts", "body", "has_photo",
}
DETAIL_KEYS = SUMMARY_KEYS | {"comments", "my_reactions", "photo_url"}
USER_KEYS = {"id", "display_name", "avatar", "color", "account_type"}


# ---- people ---------------------------------------------------------------------
@pytest.fixture
def author(make_user):
    """The viewer in most tests (and author of 'own' capsules)."""
    return make_user("Author", home=OOKAYAMA)


@pytest.fixture
def friend(make_user, befriend, author):
    """The author's friend."""
    person = make_user("Friend", avatar="🌸", color="#db2777")
    befriend(author["id"], person["id"])
    return person


@pytest.fixture
def friend2(make_user, befriend, author, friend):
    """A second friend of both the author and `friend`."""
    person = make_user("Second friend")
    befriend(author["id"], person["id"])
    befriend(friend["id"], person["id"])
    return person


@pytest.fixture
def stranger(make_user):
    """Nobody's friend."""
    return make_user("Stranger")


# ---- helpers --------------------------------------------------------------------
def list_capsules(client, headers, place):
    res = client.get(f"{API}/capsules", params=at(place), headers=headers)
    assert res.status_code == 200, res.text
    return res.json()["capsules"]


def get_capsule(client, headers, capsule_id, place):
    return client.get(f"{API}/capsules/{capsule_id}", params=at(place), headers=headers)


def comment(client, headers, capsule_id, body, place):
    return client.post(f"{API}/capsules/{capsule_id}/comments", json={"body": body, **at(place)}, headers=headers)


def react(client, headers, capsule_id, emoji, place=OOKAYAMA):
    return client.post(f"{API}/capsules/{capsule_id}/reactions", json={"emoji": emoji, **at(place)}, headers=headers)


def by_id(capsules):
    return {c["id"]: c for c in capsules}


def spot_of(capsule):
    """The real spot of a capsule as its author's create response shows it."""
    return (capsule["lat"], capsule["lng"])


def point(lat_lng):
    return {"lat": lat_lng[0], "lng": lat_lng[1]}


def forget_unlock(db, user_id, capsule_id):
    """Drop the permanent unlock that creating a capsule on the spot records for its author,
    as if the author had never opened it there."""
    db.rollback()
    db.execute("DELETE FROM capsule_unlocks WHERE user_id = ? AND capsule_id = ?", (user_id, capsule_id))
    db.commit()


def far_distance(capsule, place):
    return round(haversine_m(place["lat"], place["lng"], *spot_of(capsule)))


def away_from_circle(capsule, dist_m):
    """A point dist_m from the capsule's real spot, on the side away from its hint-circle
    centre. The circle reaches at most 150 - 37.5 = 112.5 m on that side, so 120 m or more
    is always outside it (whatever the location secret)."""
    spot = (capsule["lat"], capsule["lng"])
    return offset_point(*spot, dist_m, bearing(*spot, *service.hint_centre(capsule)) + math.pi)


def inside_circle_far_from_spot(capsule):
    """A point just inside the hint circle, on its far side from the real spot: at least
    37.5 + 148 = 185.5 m from the spot (the centre is 25-75 % of the radius from it)."""
    spot = (capsule["lat"], capsule["lng"])
    centre = service.hint_centre(capsule)
    return offset_point(*centre, HINT - 2, bearing(*spot, *centre))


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
    viewer = away_from_circle(cap(), 350)
    exact = haversine_m(viewer[0], viewer[1], 35.0, 135.0)
    assert service.evaluate_lock(cap(radius=exact), *viewer, NOW)["is_unlocked"] is True
    assert service.evaluate_lock(cap(radius=exact - 0.5), *viewer, NOW)["lock_reason"] == "too_far"


def test_evaluate_lock_the_hint_circle_does_not_open():
    # Inside the hint circle but beyond the unlock radius: still too far.
    far_side = inside_circle_far_from_spot(cap(radius=50))
    assert haversine_m(*far_side, 35.0, 135.0) > 50
    assert service.evaluate_lock(cap(radius=50), *far_side, NOW)["lock_reason"] == "too_far"
    # Within the unlock radius of the real spot: open...
    near = offset_point(35.0, 135.0, 45, 1.0)
    assert service.evaluate_lock(cap(radius=50), *near, NOW)["is_unlocked"] is True
    # ...but not before open_at
    assert service.evaluate_lock(cap(radius=50, open_at="2099-01-01T00:00:00Z"), *near, NOW)["lock_reason"] == "not_yet"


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



# ---- validation ------------------------------------------------------------------
@pytest.mark.parametrize("params", [{}, {"lat": 35}, {"lat": 91, "lng": 135}, {"lat": 35, "lng": 181}])
def test_list_requires_valid_position(client, visitor, params):
    assert client.get(f"{API}/capsules", params=params, headers=visitor).status_code == 422
    res = client.get(f"{API}/capsules/cap_does_not_exist", params=params, headers=visitor)
    assert res.status_code == 422


# ---- list + visibility ---------------------------------------------------------------
def test_list_shape_and_sorting(client, author, friend, make_capsule):
    own = make_capsule(author["id"])
    near = make_capsule(friend["id"], **at(JIYUGAOKA))
    far = make_capsule(friend["id"], **at(FUNABASHI))
    capsules = list_capsules(client, author["headers"], OOKAYAMA)
    for c in capsules:
        assert set(c) == SUMMARY_KEYS
        assert set(c["user"]) == USER_KEYS
        assert isinstance(c["distance_m"], int) and isinstance(c["unlock_radius_m"], int)
    distances = [c["distance_m"] for c in capsules]
    assert distances == sorted(distances)
    assert [c["id"] for c in capsules] == [own["id"], near["id"], far["id"]]


def test_friend_unlocks_capsule_on_site(client, author, friend, make_capsule):
    made = make_capsule(friend["id"], title="For whoever comes next", body="Try the bench by the pond.")
    assert comment(client, friend["headers"], made["id"], "First!", OOKAYAMA).status_code == 201
    assert react(client, friend["headers"], made["id"], HEART).status_code == 200
    c = by_id(list_capsules(client, author["headers"], OOKAYAMA))[made["id"]]
    assert c["is_unlocked"] is True and c["lock_reason"] is None
    assert c["distance_m"] <= 150
    assert c["title"] == "For whoever comes next"
    assert c["body"] == "Try the bench by the pond."
    assert c["user"]["id"] == friend["id"] and c["is_mine"] is False
    assert c["visibility"] == "friends" and c["open_at"] is None
    assert c["created_at"] == made["created_at"] and c["created_at"].endswith("Z")
    assert c["comment_count"] == 1
    assert c["reaction_counts"] == {HEART: 1}


def test_far_away_capsules_are_locked_without_body(client, author, friend, make_capsule):
    made = make_capsule(friend["id"])
    comment(client, friend["headers"], made["id"], "First!", OOKAYAMA)
    react(client, friend["headers"], made["id"], HEART)
    c = by_id(list_capsules(client, author["headers"], FUNABASHI))[made["id"]]
    assert c["is_unlocked"] is False and c["lock_reason"] == "too_far"
    assert c["body"] is None
    assert c["distance_m"] > 20_000
    # counts stay visible while locked
    assert c["comment_count"] == 1 and c["reaction_counts"] == {HEART: 1}


def test_visibility_rules(client, author, friend, stranger, make_capsule):
    own_private = make_capsule(author["id"], visibility="private")["id"]
    own_friends = make_capsule(author["id"])["id"]
    friends = make_capsule(friend["id"])["id"]
    friend_private = make_capsule(friend["id"], visibility="private")["id"]
    strangers = make_capsule(stranger["id"])["id"]

    mine = by_id(list_capsules(client, author["headers"], JIYUGAOKA))
    assert set(mine) == {own_private, own_friends, friends}  # not the stranger's, not the friend's private one
    assert mine[own_private]["is_mine"] is True

    theirs = by_id(list_capsules(client, friend["headers"], JIYUGAOKA))
    assert own_friends in theirs          # friend + 'friends'
    assert own_private not in theirs      # private
    assert strangers not in theirs

    alone = by_id(list_capsules(client, stranger["headers"], JIYUGAOKA))
    assert set(alone) == {strangers}


def test_merchant_without_friends_sees_no_capsules(client, author, make_capsule, make_merchant):
    make_capsule(author["id"])
    make_capsule(author["id"], visibility="public")
    shop = make_merchant("Shop")
    assert list_capsules(client, shop["headers"], OOKAYAMA) == []


def test_author_opens_on_site_then_keeps_it(client, author, make_capsule, db):
    made = make_capsule(author["id"])
    forget_unlock(db, author["id"], made["id"])  # as if it had never been opened on the spot
    c = by_id(list_capsules(client, author["headers"], FUNABASHI))[made["id"]]
    assert c["is_mine"] is True
    assert c["is_unlocked"] is False and c["lock_reason"] == "too_far" and c["body"] is None
    c = by_id(list_capsules(client, author["headers"], OOKAYAMA))[made["id"]]
    assert c["is_unlocked"] is True and c["body"]
    # opened once on site: stays open from anywhere
    c = by_id(list_capsules(client, author["headers"], FUNABASHI))[made["id"]]
    assert c["is_unlocked"] is True and c["lock_reason"] is None and c["body"]


@pytest.fixture
def future_capsule(author, make_capsule, monkeypatch):
    """A private capsule at Ookayama made on 2026-12-18 that opens on 2027-03-14 11:00 UTC."""
    monkeypatch.setattr(service, "utcnow", lambda: datetime(2026, 12, 18, 9, 0, tzinfo=timezone.utc))
    return make_capsule(author["id"], title="To me, in three months", body="Did you keep going?",
                        visibility="private", open_at="2027-03-14T11:00:00Z")


def test_future_capsule_respects_open_at(client, author, future_capsule, monkeypatch):
    monkeypatch.setattr(service, "utcnow", lambda: datetime(2027, 3, 1, tzinfo=timezone.utc))
    c = by_id(list_capsules(client, author["headers"], OOKAYAMA))[future_capsule["id"]]
    assert c["title"] == "To me, in three months"
    assert c["visibility"] == "private" and c["open_at"].startswith("2027-03-14T11:00")
    assert c["distance_m"] <= c["unlock_radius_m"]
    assert c["lock_reason"] == "not_yet" and c["body"] is None  # opening: test_time_travel_opens_future_capsule


def test_time_travel_opens_future_capsule(client, author, future_capsule, monkeypatch, db):
    cid = future_capsule["id"]
    monkeypatch.setattr(service, "utcnow", lambda: datetime(2027, 3, 1, tzinfo=timezone.utc))
    c = get_capsule(client, author["headers"], cid, OOKAYAMA).json()["capsule"]
    assert c["lock_reason"] == "not_yet" and c["body"] is None
    # a time-locked capsule is not remembered as opened
    db.rollback()
    assert db.execute("SELECT COUNT(*) AS n FROM capsule_unlocks WHERE capsule_id = ?", (cid,)).fetchone()["n"] == 0
    monkeypatch.setattr(service, "utcnow", lambda: datetime(2027, 3, 15, tzinfo=timezone.utc))
    c = get_capsule(client, author["headers"], cid, OOKAYAMA).json()["capsule"]
    assert c["is_unlocked"] is True and c["body"] == "Did you keep going?"


# ---- unlock on site: approximate circle until on site ------------------------------------
def assert_approximate(c, real, viewer):
    """`c` shows an approximate circle around `real` for a viewer at `viewer` (a preset)."""
    assert c["approx_radius_m"] == HINT == 150
    shown = (c["lat"], c["lng"])
    assert shown != real
    offset = haversine_m(shown[0], shown[1], real[0], real[1])
    assert 0.25 * HINT - 1 <= offset <= 0.75 * HINT + 1  # inside the circle
    assert c["distance_m"] == round(haversine_m(viewer["lat"], viewer["lng"], *shown))


def test_visible_spot_shows_the_circle_until_on_site():
    row = {"id": "cap_x", "user_id": "u_author", "lat": 35.0, "lng": 135.0, "unlock_radius_m": 150}
    exact = {"lat": 35.0, "lng": 135.0, "approx_radius_m": None, "distance_m": None}
    near_but_outside = away_from_circle(row, 350)  # 350 m away, outside circle and radius
    assert service.visible_spot(row, "u_viewer", *near_but_outside)["approx_radius_m"] == HINT
    # inside the circle but beyond unlock_radius_m: still only the circle
    assert service.visible_spot(row, "u_viewer", *inside_circle_far_from_spot(row))["approx_radius_m"] == HINT
    # within unlock_radius_m of the real spot: exact spot
    assert service.visible_spot(row, "u_viewer", *away_from_circle(row, 149)) == exact
    # opened before, or the author: exact spot from anywhere
    assert service.visible_spot(row, "u_viewer", 36.0, 135.0, unlocked={"cap_x"}) == exact
    assert service.visible_spot(row, "u_author", *near_but_outside) == exact


def test_friends_far_capsule_shows_stable_approximate_spot(client, author, friend, friend2, make_capsule):
    made = make_capsule(friend["id"])
    real = spot_of(made)
    first = by_id(list_capsules(client, author["headers"], JIYUGAOKA))[made["id"]]
    assert_approximate(first, real, JIYUGAOKA)
    assert first["is_unlocked"] is False and first["lock_reason"] == "too_far"
    again = by_id(list_capsules(client, author["headers"], JIYUGAOKA))[made["id"]]
    assert (again["lat"], again["lng"]) == (first["lat"], first["lng"])
    # same centre from anywhere far away, and for every viewer
    far = by_id(list_capsules(client, author["headers"], FUNABASHI))[made["id"]]
    assert (far["lat"], far["lng"]) == (first["lat"], first["lng"])
    assert_approximate(far, real, FUNABASHI)
    other = by_id(list_capsules(client, friend2["headers"], JIYUGAOKA))[made["id"]]
    assert (other["lat"], other["lng"]) == (first["lat"], first["lng"])


def test_detail_is_gated_like_the_list(client, author, friend, make_capsule):
    made = make_capsule(friend["id"])
    assert comment(client, friend["headers"], made["id"], "First!", OOKAYAMA).status_code == 201
    listed = by_id(list_capsules(client, author["headers"], FUNABASHI))[made["id"]]
    res = get_capsule(client, author["headers"], made["id"], FUNABASHI)
    assert res.status_code == 200
    c = res.json()["capsule"]
    assert_approximate(c, spot_of(made), FUNABASHI)
    assert (c["lat"], c["lng"], c["distance_m"]) == (listed["lat"], listed["lng"], listed["distance_m"])
    assert c["body"] is None and c["comments"] == []
    assert c["is_unlocked"] is False and c["lock_reason"] == "too_far"
    assert c["comment_count"] == 1  # the count stays public
    # on site: exact spot again
    c = get_capsule(client, author["headers"], made["id"], OOKAYAMA).json()["capsule"]
    assert (c["lat"], c["lng"]) == spot_of(made) and c["approx_radius_m"] is None


def test_the_circle_is_a_hint_and_the_spot_opens_and_keeps_the_capsule(client, author, friend, friend2, make_capsule):
    created = make_capsule(friend["id"], unlock_radius_m=50)
    row = {"id": created["id"], "lat": created["lat"], "lng": created["lng"]}
    # Nearby but outside the circle: only the circle.
    near = point(away_from_circle(row, 350))
    c = by_id(list_capsules(client, author["headers"], near))[created["id"]]
    assert c["approx_radius_m"] == HINT and c["is_unlocked"] is False and c["body"] is None
    assert (c["lat"], c["lng"]) == service.hint_centre(row)
    # Inside the circle but more than 50 m from the spot: still only the circle.
    inside = point(inside_circle_far_from_spot(row))
    c = get_capsule(client, author["headers"], created["id"], inside).json()["capsule"]
    assert c["approx_radius_m"] == HINT and c["is_unlocked"] is False and c["body"] is None
    # Within 50 m of the real spot: exact spot and content at once.
    spot = point(away_from_circle(row, 45))
    c = get_capsule(client, author["headers"], created["id"], spot).json()["capsule"]
    assert c["approx_radius_m"] is None and c["is_unlocked"] is True and c["body"] == "Test message"
    # Remembered: open from far away, comments too.
    far = get_capsule(client, author["headers"], created["id"], FUNABASHI).json()["capsule"]
    assert far["is_unlocked"] is True and far["approx_radius_m"] is None
    assert far["distance_m"] == far_distance(created, FUNABASHI)
    res = comment(client, author["headers"], created["id"], "Read it on the train home", FUNABASHI)
    assert res.status_code == 201
    # Only for that account: the other friend has never been there.
    other = get_capsule(client, friend2["headers"], created["id"], FUNABASHI).json()["capsule"]
    assert other["is_unlocked"] is False and other["approx_radius_m"] == HINT


def test_own_far_capsule_shows_exact_spot(client, author, friend, make_capsule, db):
    made = make_capsule(author["id"])
    forget_unlock(db, author["id"], made["id"])  # exact because it is the author's, not because it was opened
    c = by_id(list_capsules(client, author["headers"], FUNABASHI))[made["id"]]
    assert c["is_mine"] is True and c["approx_radius_m"] is None
    assert c["is_unlocked"] is False and c["lock_reason"] == "too_far"
    assert (c["lat"], c["lng"]) == spot_of(made)
    assert c["distance_m"] == far_distance(made, FUNABASHI)
    # ...while a friend far away only gets the approximate circle
    theirs = by_id(list_capsules(client, friend["headers"], FUNABASHI))[made["id"]]
    assert_approximate(theirs, spot_of(made), FUNABASHI)


def test_friends_capsule_close_by_opens_within_its_radius(client, author, friend, make_capsule):
    lat, lng = offset_point(OOKAYAMA["lat"], OOKAYAMA["lng"], 80, 0.0)
    made = make_capsule(friend["id"], lat=lat, lng=lng)
    assert 60 <= haversine_m(OOKAYAMA["lat"], OOKAYAMA["lng"], *spot_of(made)) <= 100
    c = by_id(list_capsules(client, author["headers"], OOKAYAMA))[made["id"]]
    assert c["user"]["id"] == friend["id"] and c["visibility"] == "friends" and c["unlock_radius_m"] == 150
    assert c["is_unlocked"] is True and c["approx_radius_m"] is None and c["body"] == "Test message"
    assert comment(client, author["headers"], made["id"], "Found it", OOKAYAMA).status_code == 201
    assert comment(client, friend["headers"], made["id"], "Glad you did", OOKAYAMA).status_code == 201
    assert react(client, author["headers"], made["id"], HEART).status_code == 200
    detail = get_capsule(client, author["headers"], made["id"], OOKAYAMA).json()["capsule"]
    assert [cm["user"]["id"] for cm in detail["comments"]] == [author["id"], friend["id"]]
    assert HEART in detail["my_reactions"]


def test_friends_capsule_is_approximate_from_nearby_and_opens_on_the_spot(client, author, friend, make_capsule):
    made = make_capsule(friend["id"], body="The best ramen around", **at(JIYUGAOKA))
    real = spot_of(made)
    assert 1300 <= haversine_m(OOKAYAMA["lat"], OOKAYAMA["lng"], *real) <= 1700
    c = by_id(list_capsules(client, author["headers"], OOKAYAMA))[made["id"]]
    assert_approximate(c, real, OOKAYAMA)
    assert c["is_unlocked"] is False and c["lock_reason"] == "too_far" and c["body"] is None
    c = by_id(list_capsules(client, author["headers"], point(real)))[made["id"]]
    assert c["is_unlocked"] is True and "ramen" in c["body"]
    # back at Ookayama it stays open, with the exact spot
    c = by_id(list_capsules(client, author["headers"], OOKAYAMA))[made["id"]]
    assert c["is_unlocked"] is True and c["approx_radius_m"] is None and (c["lat"], c["lng"]) == real


def test_gated_capsules_sort_by_approximate_distance(client, author, friend, make_capsule):
    make_capsule(author["id"])
    make_capsule(friend["id"], **at(JIYUGAOKA))
    make_capsule(friend["id"], **at(SHIBUYA))
    lat, lng = offset_point(OOKAYAMA["lat"], OOKAYAMA["lng"], 1000, 1.0)
    make_capsule(friend["id"], lat=lat, lng=lng)
    capsules = list_capsules(client, author["headers"], OOKAYAMA)
    assert any(c["approx_radius_m"] for c in capsules)
    keys = [(c["distance_m"], c["created_at"]) for c in capsules]
    assert keys == sorted(keys)


# ---- detail ----------------------------------------------------------------------------
def test_detail_unlocked_has_comments_and_reactions(client, author, friend, friend2, make_capsule):
    made = make_capsule(friend["id"])
    assert comment(client, friend2["headers"], made["id"], "I was here", OOKAYAMA).status_code == 201
    assert comment(client, friend["headers"], made["id"], "Thanks for coming", OOKAYAMA).status_code == 201
    react(client, friend2["headers"], made["id"], HEART)
    react(client, friend["headers"], made["id"], "🌸")
    res = get_capsule(client, author["headers"], made["id"], OOKAYAMA)
    assert res.status_code == 200
    c = res.json()["capsule"]
    assert set(c) == DETAIL_KEYS
    assert c["body"] and c["is_unlocked"] is True
    assert len(c["comments"]) == c["comment_count"] == 2
    first = c["comments"][0]
    assert set(first) == {"id", "user", "body", "created_at"}
    assert first["user"]["id"] == friend2["id"] and first["body"] == "I was here"
    times = [cm["created_at"] for cm in c["comments"]]
    assert times == sorted(times)  # old -> new
    assert c["reaction_counts"] == {HEART: 1, "🌸": 1}
    assert list(c["reaction_counts"]) == [e for e in ALLOWED_EMOJI if e in c["reaction_counts"]]
    assert c["my_reactions"] == []

    other = get_capsule(client, friend2["headers"], made["id"], OOKAYAMA).json()["capsule"]
    assert HEART in other["my_reactions"]


@pytest.mark.parametrize("which", ["stranger's friends capsule", "missing"])
def test_detail_invisible_is_404(client, author, stranger, make_capsule, which):
    capsule_id = make_capsule(stranger["id"])["id"] if which != "missing" else "cap_does_not_exist"
    res = get_capsule(client, author["headers"], capsule_id, OOKAYAMA)
    assert res.status_code == 404
    assert res.json()["detail"]


# ---- create ----------------------------------------------------------------------------
def test_create_capsule_defaults(client, author, friend, stranger, make_capsule):
    c = make_capsule(author["id"], title="  Sunset at the pond  ", body="Bring water!")
    assert set(c) == DETAIL_KEYS
    assert c["id"].startswith("cap_")
    assert c["title"] == "Sunset at the pond"   # trimmed
    assert c["unlock_radius_m"] == 150 and c["visibility"] == "friends"
    assert c["place_label"] == "Tokyo · Ookayama"  # default = area label
    assert c["open_at"] is None and c["created_at"].endswith("Z")
    assert c["user"]["id"] == author["id"] and c["is_mine"] is True
    assert c["is_unlocked"] is True and c["distance_m"] == 0 and c["body"] == "Bring water!"
    assert c["approx_radius_m"] is None
    assert (c["lat"], c["lng"]) == (OOKAYAMA["lat"], OOKAYAMA["lng"])
    assert c["comments"] == [] and c["comment_count"] == 0
    assert c["reaction_counts"] == {} and c["my_reactions"] == []
    # visible to a friend, invisible to a stranger
    assert get_capsule(client, friend["headers"], c["id"], OOKAYAMA).status_code == 200
    assert get_capsule(client, stranger["headers"], c["id"], OOKAYAMA).status_code == 404


def test_create_private_with_label_radius_and_open_at(client, author, friend, make_capsule):
    c = make_capsule(author["id"], place_label="Behind the library", unlock_radius_m=1000, visibility="private",
                     open_at="2099-01-01")
    assert c["place_label"] == "Behind the library" and c["unlock_radius_m"] == 1000
    assert c["open_at"] == "2099-01-01T00:00:00.000Z"
    assert c["is_unlocked"] is False and c["lock_reason"] == "not_yet" and c["body"] is None
    assert get_capsule(client, friend["headers"], c["id"], OOKAYAMA).status_code == 404


def test_create_normalizes_open_at_offset(author, make_capsule):
    c = make_capsule(author["id"], open_at="2099-03-01T00:00:00+09:00")
    assert c["open_at"] == "2099-02-28T15:00:00.000Z"
    assert c["lock_reason"] == "not_yet"


def test_create_open_at_minutes_ahead_is_accepted(client, author, make_capsule, monkeypatch):
    now = datetime(2026, 12, 18, 9, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(service, "utcnow", lambda: now)
    c = make_capsule(author["id"], open_at="2026-12-18T09:01:00Z")  # "in 1 minute"
    assert c["open_at"] == "2026-12-18T09:01:00.000Z" and c["lock_reason"] == "not_yet"
    # ...and it unlocks for a viewer on site once the clock passes open_at.
    monkeypatch.setattr(service, "utcnow", lambda: now + timedelta(minutes=1))
    c = get_capsule(client, author["headers"], c["id"], OOKAYAMA).json()["capsule"]
    assert c["is_unlocked"] is True and c["body"] == "Test message"


@pytest.mark.parametrize("open_at", [
    "2026-12-18T09:00:00Z",          # exactly now
    "2026-12-18T08:59:59Z",          # one second ago
    "2026-12-18T17:59:00+09:00",     # one minute ago, written with an offset
    "2026-12-18",                    # date-only = midnight UTC today, already past
    "2020-03-01T00:00:00+09:00",
])
def test_create_rejects_open_at_not_in_future(client, author, db, monkeypatch, open_at):
    monkeypatch.setattr(service, "utcnow", lambda: datetime(2026, 12, 18, 9, 0, tzinfo=timezone.utc))
    count = "SELECT COUNT(*) FROM capsules WHERE user_id = ?"
    before = db.execute(count, (author["id"],)).fetchone()[0]
    payload = {"title": "t", "body": "b", **at(OOKAYAMA), "open_at": open_at}
    res = client.post(f"{API}/capsules", json=payload, headers=author["headers"])
    assert res.status_code == 422, res.text
    assert "future" in res.json()["detail"], "expected a clear English message"
    db.rollback()
    after = db.execute(count, (author["id"],)).fetchone()[0]
    assert after == before == 0, "a rejected capsule must not be stored"


@pytest.mark.parametrize("open_at", [None, ""])
def test_create_without_open_at_is_unrestricted(author, make_capsule, open_at):
    c = make_capsule(author["id"], open_at=open_at)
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
def test_create_validation(client, author, override):
    payload = {"title": "t", "body": "b", **at(OOKAYAMA), **override}
    res = client.post(f"{API}/capsules", json=payload, headers=author["headers"])
    assert res.status_code == 422, res.text


@pytest.mark.parametrize("missing", ["title", "body", "lat", "lng"])
def test_create_missing_fields(client, author, missing):
    payload = {"title": "t", "body": "b", **at(OOKAYAMA)}
    payload.pop(missing)
    assert client.post(f"{API}/capsules", json=payload, headers=author["headers"]).status_code == 422


def test_create_boundary_values_ok(author, make_capsule):
    c = make_capsule(author["id"], title="x" * 80, body="x" * 2000, unlock_radius_m=50)
    assert len(c["title"]) == 80 and c["unlock_radius_m"] == 50


# ---- delete ----------------------------------------------------------------------------
def test_delete_only_author(client, author, friend, stranger, db, make_capsule):
    c = make_capsule(author["id"])
    assert comment(client, friend["headers"], c["id"], "hi", OOKAYAMA).status_code == 201
    assert react(client, friend["headers"], c["id"], "🙌").status_code == 200

    res = client.delete(f"{API}/capsules/{c['id']}", headers=friend["headers"])  # friend, not author
    assert res.status_code == 403 and res.json()["detail"]
    assert client.delete(f"{API}/capsules/{c['id']}", headers=stranger["headers"]).status_code == 404

    res = client.delete(f"{API}/capsules/{c['id']}", headers=author["headers"])
    assert res.status_code == 200 and res.json() == {"ok": True}
    assert get_capsule(client, author["headers"], c["id"], OOKAYAMA).status_code == 404
    assert client.delete(f"{API}/capsules/{c['id']}", headers=author["headers"]).status_code == 404
    # comments + reactions cascade
    db.rollback()
    for table in ("capsule_comments", "capsule_reactions"):
        n = db.execute(f"SELECT COUNT(*) FROM {table} WHERE capsule_id = ?", (c["id"],)).fetchone()[0]
        assert n == 0


# ---- comments ----------------------------------------------------------------------------
def test_comment_when_unlocked(client, author, friend, make_capsule):
    c = make_capsule(author["id"])
    res = comment(client, friend["headers"], c["id"], "  I made it here too! ", OOKAYAMA)
    assert res.status_code == 201, res.text
    posted = res.json()["comment"]
    assert set(posted) == {"id", "user", "body", "created_at"}
    assert posted["id"].startswith("cmt_") and posted["body"] == "I made it here too!"
    assert posted["user"] == {"id": friend["id"], "display_name": "Friend", "avatar": "🌸",
                              "color": "#db2777", "account_type": "member"}
    detail = get_capsule(client, author["headers"], c["id"], OOKAYAMA).json()["capsule"]
    assert detail["comment_count"] == 1 and detail["comments"][0]["id"] == posted["id"]


def test_comment_too_far_is_403_with_message(client, author, friend, make_capsule):
    c = make_capsule(author["id"])
    res = comment(client, friend["headers"], c["id"], "hi", JIYUGAOKA)
    assert res.status_code == 403
    detail = res.json()["detail"]
    assert "locked" in detail and "150 m" in detail


def test_comment_not_yet_is_403(client, author, make_capsule):
    c = make_capsule(author["id"], open_at="2099-01-01T00:00:00Z")
    res = comment(client, author["headers"], c["id"], "hi", OOKAYAMA)
    assert res.status_code == 403 and "opening time" in res.json()["detail"]


def test_comment_invisible_is_404(client, author, stranger, make_capsule):
    hidden = make_capsule(stranger["id"])  # a stranger's 'friends' capsule
    assert comment(client, author["headers"], hidden["id"], "hi", OOKAYAMA).status_code == 404


@pytest.mark.parametrize("payload", [
    {"body": ""}, {"body": "  "}, {"body": "x" * 501},
    {"body": "hi", "lat": None}, {"body": "hi", "lat": 100},
])
def test_comment_validation(client, author, make_capsule, payload):
    c = make_capsule(author["id"])
    body = {**at(OOKAYAMA), **payload}
    body = {k: v for k, v in body.items() if v is not None}
    res = client.post(f"{API}/capsules/{c['id']}/comments", json=body, headers=author["headers"])
    assert res.status_code == 422


# ---- reactions ----------------------------------------------------------------------------
def test_reaction_toggle(client, author, friend, friend2, make_capsule):
    c = make_capsule(author["id"])
    res = react(client, friend["headers"], c["id"], "🌸")
    assert res.status_code == 200
    assert res.json() == {"reaction_counts": {"🌸": 1}, "my_reactions": ["🌸"]}

    res = react(client, friend2["headers"], c["id"], "🌸").json()
    assert res == {"reaction_counts": {"🌸": 2}, "my_reactions": ["🌸"]}
    res = react(client, friend["headers"], c["id"], HEART).json()
    assert res["reaction_counts"] == {HEART: 1, "🌸": 2}   # ALLOWED_EMOJI order
    assert res["my_reactions"] == [HEART, "🌸"]

    res = react(client, friend["headers"], c["id"], "🌸").json()  # toggle off
    assert res == {"reaction_counts": {HEART: 1, "🌸": 1}, "my_reactions": [HEART]}

    detail = get_capsule(client, friend["headers"], c["id"], OOKAYAMA).json()["capsule"]
    assert detail["reaction_counts"] == {HEART: 1, "🌸": 1} and detail["my_reactions"] == [HEART]


def test_concurrent_reaction_toggles_never_fail(client, db, monkeypatch, author, friend, make_capsule):
    """Two toggles at once both find no reaction and both add it: the second insert must
    not hit the primary key (it raised a 500). Simulated without threads: another
    connection adds and commits the reaction between this toggle's DELETE and INSERT."""
    key = (make_capsule(author["id"])["id"], friend["id"], HEART)
    find = "SELECT COUNT(*) AS n FROM capsule_reactions WHERE capsule_id = ? AND user_id = ? AND emoji = ?"
    db.rollback()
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


def test_reaction_bare_heart_is_normalized(client, author, make_capsule):
    c = make_capsule(author["id"])
    res = react(client, author["headers"], c["id"], "❤")
    assert res.status_code == 200 and res.json()["my_reactions"] == [HEART]


@pytest.mark.parametrize("emoji", ["👍", "", "❤️❤️", "heart"])
def test_reaction_rejects_unknown_emoji(client, author, make_capsule, emoji):
    c = make_capsule(author["id"])
    assert react(client, author["headers"], c["id"], emoji).status_code == 422


def test_reaction_requires_unlock(client, author, friend, make_capsule):
    c = make_capsule(friend["id"])
    res = react(client, author["headers"], c["id"], HEART, place=FUNABASHI)
    assert res.status_code == 403 and "go back to the spot" in res.json()["detail"]


def test_reaction_invisible_is_404(client, author, stranger, make_capsule):
    hidden = make_capsule(stranger["id"])  # a stranger's 'friends' capsule
    assert react(client, author["headers"], hidden["id"], HEART).status_code == 404
    assert react(client, author["headers"], "cap_nope", HEART).status_code == 404


# ---- transactions ---------------------------------------------------------------------
def test_service_writes_do_not_commit(db, author):
    """Services never commit; the router's `with transaction(conn):` does."""
    db.rollback()
    capsule_id = service.create_capsule(db, author["id"], {
        "title": "uncommitted", "body": "b", "lat": OOKAYAMA["lat"], "lng": OOKAYAMA["lng"],
        "unlock_radius_m": 150, "visibility": "friends", "open_at": None,
    })
    service.add_comment(db, capsule_id, {"id": author["id"], "display_name": "Author", "avatar": "", "color": "",
                                         "account_type": "member"}, "hi")
    assert service.toggle_reaction(db, capsule_id, author["id"], HEART) is True
    assert db.in_transaction
    db.rollback()
    assert db.execute("SELECT 1 FROM capsules WHERE id = ?", (capsule_id,)).fetchone() is None


# ---- public capsules -----------------------------------------------------------------
def list_with_public(client, headers, place):
    res = client.get(f"{API}/capsules", params={**at(place), "include_public": "true"}, headers=headers)
    assert res.status_code == 200, res.text
    return res.json()["capsules"]


@pytest.fixture
def public_scene(author, friend, stranger, make_user, make_capsule):
    """Capsule ids around Ookayama and Funabashi: the author's own public one, a friend's,
    a stranger's three public ones within 10 km of Ookayama (~700 m, ~1.6 km, ~6 km) and
    one 'friends' capsule, and another stranger's public ones at Funabashi (~29 km)."""
    other = make_user("Other stranger")
    close = offset_point(OOKAYAMA["lat"], OOKAYAMA["lng"], 700, 0.0)
    return {
        "own_public": make_capsule(author["id"], visibility="public")["id"],
        "friends": make_capsule(friend["id"], lat=OOKAYAMA["lat"] + 0.0005, lng=OOKAYAMA["lng"])["id"],
        "near_public": {
            make_capsule(stranger["id"], visibility="public", lat=close[0], lng=close[1])["id"],
            make_capsule(stranger["id"], visibility="public", **at(JIYUGAOKA))["id"],
            make_capsule(stranger["id"], visibility="public", **at(SHIBUYA))["id"],
        },
        "stranger_friends": make_capsule(stranger["id"])["id"],
        "far_public": make_capsule(other["id"], visibility="public", **at(FUNABASHI))["id"],
    }


def test_strangers_public_capsules_are_opt_in(client, author, public_scene):
    default = {c["id"]: c for c in list_capsules(client, author["headers"], OOKAYAMA)}
    assert not public_scene["near_public"] & set(default)
    assert set(default) == {public_scene["own_public"], public_scene["friends"]}
    assert {c["relation"] for c in default.values()} == {"mine", "friend"}
    # The author's own public capsule is listed like any of their own.
    assert default[public_scene["own_public"]]["visibility"] == "public"
    assert default[public_scene["own_public"]]["relation"] == "mine"


def test_include_public_adds_nearby_strangers_only(client, author, public_scene):
    caps = {c["id"]: c for c in list_with_public(client, author["headers"], OOKAYAMA)}
    assert public_scene["near_public"] <= set(caps)
    for cid in public_scene["near_public"]:
        assert caps[cid]["relation"] == "stranger" and caps[cid]["visibility"] == "public"
    # A stranger's 'friends' capsule never shows; Funabashi is beyond 10 km.
    assert public_scene["stranger_friends"] not in caps
    assert public_scene["far_public"] not in caps
    # Friends' and own capsules are still there.
    assert {public_scene["friends"], public_scene["own_public"]} <= set(caps)


def test_strangers_public_capsules_follow_unlock_on_site(client, author, stranger, make_capsule):
    made = make_capsule(stranger["id"], visibility="public", unlock_radius_m=120)
    row = {"id": made["id"], "lat": made["lat"], "lng": made["lng"]}
    # Outside the circle: approximate and locked...
    outside = point(away_from_circle(row, 350))
    c = by_id(list_with_public(client, author["headers"], outside))[made["id"]]
    assert c["approx_radius_m"] == HINT and c["is_unlocked"] is False and c["body"] is None
    # ...inside it but beyond the unlock radius: still the circle...
    inside = point(inside_circle_far_from_spot(row))
    c = by_id(list_with_public(client, author["headers"], inside))[made["id"]]
    assert c["approx_radius_m"] == HINT and c["is_unlocked"] is False
    # ...within 120 m of the real spot: exact spot and content.
    spot = point(away_from_circle(row, 110))
    c = by_id(list_with_public(client, author["headers"], spot))[made["id"]]
    assert c["approx_radius_m"] is None and c["is_unlocked"] is True and c["body"] == "Test message"
    # From farther away (~1.6 km) only the circle.
    farther = make_capsule(stranger["id"], visibility="public", **at(JIYUGAOKA))
    c = by_id(list_with_public(client, author["headers"], OOKAYAMA))[farther["id"]]
    assert c["approx_radius_m"] == HINT
    # A stranger's 'friends' capsule is not listed even at its spot.
    hidden = make_capsule(stranger["id"], **at(SHIBUYA))
    assert hidden["id"] not in by_id(list_with_public(client, author["headers"], SHIBUYA))


def test_public_capsule_opens_by_id_and_takes_strangers_comments(client, author, stranger, make_capsule):
    me = author["headers"]
    made = make_capsule(stranger["id"], visibility="public", **at(FUNABASHI))
    assert comment(client, stranger["headers"], made["id"], "Leave a note!", FUNABASHI).status_code == 201
    hidden = make_capsule(stranger["id"], **at(FUNABASHI))  # the stranger's 'friends' capsule
    far = get_capsule(client, me, made["id"], OOKAYAMA)
    assert far.status_code == 200 and far.json()["capsule"]["approx_radius_m"] == HINT
    # Locked from far away until the author has been there.
    assert comment(client, me, made["id"], "hi", OOKAYAMA).status_code == 403
    on_site = get_capsule(client, me, made["id"], FUNABASHI).json()["capsule"]
    assert on_site["relation"] == "stranger" and on_site["comments"]
    res = comment(client, me, made["id"], "Found a key under the bench!", FUNABASHI)
    assert res.status_code == 201, res.text
    res = react(client, me, made["id"], "🙌", place=FUNABASHI)
    assert res.status_code == 200 and "🙌" in res.json()["my_reactions"]
    # The on-site visit unlocked it permanently (docs/API.md "Permanent unlock"): the
    # author can now also comment from home.
    res = comment(client, me, made["id"], "back home", OOKAYAMA)
    assert res.status_code == 201, res.text
    # Strangers' non-public capsules stay hidden.
    assert get_capsule(client, me, hidden["id"], OOKAYAMA).status_code == 404
    assert client.delete(f"{API}/capsules/{made['id']}", headers=me).status_code == 403


def test_friends_public_capsule_is_listed_without_the_switch(client, author, friend, stranger, make_capsule):
    cid = make_capsule(friend["id"], title="Open to all", body="b", visibility="public")["id"]
    caps = {c["id"]: c for c in list_capsules(client, author["headers"], OOKAYAMA)}
    assert caps[cid]["relation"] == "friend" and caps[cid]["visibility"] == "public"
    # Anyone near it sees it with the switch on, as a stranger.
    near = {c["id"]: c for c in list_with_public(client, stranger["headers"], OOKAYAMA)}
    assert near[cid]["relation"] == "stranger"


def test_stranger_radius_uses_the_distance_shown(client, author, stranger, db, make_capsule):
    """The 10 km cut for strangers' public capsules uses the distance shown, i.e. to the
    approximate centre while the spot is hidden (ARCHITECTURE §1). A cut by the real
    distance would let anyone find the real spot by moving along the edge of the list."""
    cid = make_capsule(stranger["id"], visibility="public")["id"]
    db.rollback()
    row = service.get_visible_capsule(db, author["id"], cid)  # a stranger's public capsule
    spot, centre = (row["lat"], row["lng"]), service.hint_centre(row)
    gap = haversine_m(*spot, *centre)  # 25-75 % of HINT_RADIUS_M
    towards_centre = bearing(*spot, *centre)
    radius = STRANGER_CAPSULE_RADIUS_M

    def listed_from(lat, lng):
        return {c["id"]: c for c in list_with_public(client, author["headers"], {"lat": lat, "lng": lng})}

    # Past the centre: the centre is inside the radius, the real spot outside -> listed.
    lat, lng = offset_point(*centre, radius - gap / 2, towards_centre)
    assert haversine_m(lat, lng, *centre) <= radius < haversine_m(lat, lng, *spot)
    capsule = listed_from(lat, lng)[cid]
    assert capsule["approx_radius_m"] == HINT and capsule["distance_m"] <= radius
    # Past the real spot: the spot is inside the radius, the centre outside -> not listed.
    lat, lng = offset_point(*spot, radius - gap / 2, towards_centre + math.pi)
    assert haversine_m(lat, lng, *spot) <= radius < haversine_m(lat, lng, *centre)
    assert cid not in listed_from(lat, lng)
