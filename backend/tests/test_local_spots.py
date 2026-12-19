"""discover feature: local spots added by members (POST /places, ARCHITECTURE §1 "Local spots").

Locals and travelers both add spots, only within 50 m of where they are (here_lat /
here_lng); a spot no local has reviewed yet is unverified (Place.verified false).
"""
import math

import pytest
from pydantic import ValidationError

from backend.app.core import config
from backend.app.core.areas import preset_by_id
from backend.app.core.db import transaction
from backend.app.core.geo import haversine_m, offset_point
from backend.app.features.discover import seed as discover_seed
from backend.app.features.discover import service
from backend.app.features.discover.schemas import LocalSpotIn, LocalSpotPatch, PlacePatch
from backend.app.seed import users as first_cast_users
from backend.app.seed.kanto import people as kanto_people
from backend.app.seed.kanto import places as kanto_places
from backend.app.seed.kanto import places_funabashi
from conftest import API

# An lives in Shimokitazawa (35.6618, 139.6675); Fushimi is a Kyoto spot where An is a traveler
# and Mika (home in Demachiyanagi, ~7 km away) a local.
NEAR_AN_HOME = {"lat": 35.6630, "lng": 139.6660}
FUSHIMI = preset_by_id("kyoto_fushimi")
AT_FUSHIMI = {"lat": FUSHIMI["lat"], "lng": FUSHIMI["lng"]}
TOO_FAR = "Too far away: you can only add a spot within 50 m of where you are"


def near(point, distance_m, bearing_deg=90.0):
    """{"lat", "lng"} `distance_m` from `point` (a {"lat", "lng"} dict)."""
    lat, lng = offset_point(point["lat"], point["lng"], distance_m, math.radians(bearing_deg))
    return {"lat": lat, "lng": lng}


def here(point):
    """The here_lat / here_lng fields for a user standing at `point`."""
    return {"here_lat": point["lat"], "here_lng": point["lng"]}


@pytest.fixture(autouse=True)
def _forget_spots(request):
    """Remove spots (and, by cascade, their reviews) after each test that used the database."""
    # Take the connection before the test: pytest 9 refuses to set up a fixture
    # during teardown.
    conn = request.getfixturevalue("db") if "client" in request.fixturenames else None
    yield
    if conn is not None:
        conn.rollback()
        conn.execute("DELETE FROM places WHERE added_by_user_id IS NOT NULL")
        conn.commit()


def spot(**overrides):
    """A POST /places body; unless overridden, the user stands right at the spot."""
    body = {"name": "Tiny gyoza bar", "category": "food",
            "rating": 5, "review": "Six seats, cash only. Best gyoza in the area.", **NEAR_AN_HOME}
    body.update(overrides)
    body.setdefault("here_lat", body["lat"])
    body.setdefault("here_lng", body["lng"])
    return body


# ---- pure: the 50 m rule, request models, seed data ---------------------------------
def test_within_reach_is_fifty_metres():
    assert service.ADD_SPOT_RADIUS_M == 50
    origin = NEAR_AN_HOME
    for distance, ok in ((0, True), (49, True), (51, False), (500, False)):
        p = near(origin, distance, bearing_deg=33)
        assert service.within_reach(p["lat"], p["lng"], origin["lat"], origin["lng"]) is ok, distance


def test_new_spot_needs_where_you_are():
    base = {"name": "x", "category": "food", "rating": 4, "review": "r", **NEAR_AN_HOME}
    with pytest.raises(ValidationError):
        LocalSpotIn(**base)  # here_lat / here_lng are required
    with pytest.raises(ValidationError):
        LocalSpotIn(**base, here_lat=91, here_lng=0)
    ok = LocalSpotIn(**base, **here(NEAR_AN_HOME))
    assert (ok.here_lat, ok.here_lng) == (NEAR_AN_HOME["lat"], NEAR_AN_HOME["lng"])


def test_moving_a_spot_needs_where_you_are():
    with pytest.raises(ValidationError):
        LocalSpotPatch(lat=35.0)
    with pytest.raises(ValidationError):
        LocalSpotPatch(lng=135.0, here_lat=35.0)
    assert LocalSpotPatch(lat=35.0, lng=135.0, here_lat=35.0, here_lng=135.0).lat == 35.0
    assert LocalSpotPatch(name="No move").here_lat is None  # here is only needed for a move
    # A shop's places are not bound to the user's position (merchant console).
    assert "here_lat" not in PlacePatch.model_fields and PlacePatch(lat=35.0).lat == 35.0


def test_every_seeded_local_spot_has_a_local_review():
    """Seeded user-added spots start verified: one of their reviewers lives within
    HOME_RADIUS_M (the role rule's 'home' case, which alone makes the review local)."""
    homes = {u[0]: (u[6], u[7]) for u in list(first_cast_users.USERS) + list(kanto_people.USERS)}
    extra = {}
    for place_id, user_id, *_ in kanto_places.EXTRA_REVIEWS:
        extra.setdefault(place_id, []).append(user_id)
    places = list(discover_seed.PLACES) + list(kanto_places.PLACES) + list(places_funabashi.PLACES)
    spots = [p for p in places if not p.get("merchant_id")]
    assert spots and all(p.get("added_by") for p in spots)
    for p in spots:
        reviewers = [r[0] for r in p["reviews"]] + extra.get(p["id"], [])
        assert any(
            homes[u][0] is not None
            and haversine_m(homes[u][0], homes[u][1], p["lat"], p["lng"]) <= config.HOME_RADIUS_M
            for u in reviewers
        ), p["id"]


def test_local_adds_a_spot_with_first_recommendation(client, auth):
    res = client.post(f"{API}/places", json=spot(name="  Tiny gyoza bar "), headers=auth("u_an"))
    assert res.status_code == 201, res.text
    place, review = res.json()["place"], res.json()["review"]
    assert place["id"].startswith("plc_") and place["name"] == "Tiny gyoza bar"
    assert place["merchant"] is None and place["added_by"]["id"] == "u_an"
    assert place["hidden_gem"] is False and place["locked"] is False and place["tags"] == []
    assert place["verified"] is True  # added by a local: its first review is local
    assert place["area_label"] and place["distance_m"] == 0
    assert place["review_summary"]["count"] == 1 and place["review_summary"]["local_count"] == 1
    assert review["author_role"] == "local" and review["rating"] == 5 and review["place_id"] == place["id"]
    # One text: the recommendation is the first review; the place has no description.
    assert review["body"] == "Six seats, cash only. Best gyoza in the area." and place["description"] == ""


def test_old_clients_description_is_ignored(client, auth):
    res = client.post(f"{API}/places", json=spot(description="What makes it special"), headers=auth("u_an"))
    assert res.status_code == 201, res.text
    assert res.json()["place"]["description"] == ""


def test_spot_shows_in_list_and_detail(client, visitor, auth):
    created = client.post(f"{API}/places", json=spot(), headers=auth("u_an")).json()["place"]
    places = client.get(f"{API}/places", params=NEAR_AN_HOME, headers=visitor).json()["places"]
    listed = next(p for p in places if p["id"] == created["id"])
    assert listed["added_by"]["display_name"] == "An" and listed["merchant"] is None
    detail = client.get(f"{API}/places/{created['id']}", params=NEAR_AN_HOME, headers=auth("u_jay")).json()
    assert detail["merchant"] is None and detail["place"]["added_by"]["id"] == "u_an"
    # Others review it like any place.
    res = client.post(f"{API}/places/{created['id']}/reviews", json={"rating": 4, "body": "Agreed!"}, headers=auth("u_jay"))
    assert res.status_code == 201


def test_the_adders_recommendation_is_their_review(client, auth):
    res = client.post(f"{API}/places", json=spot(), headers=auth("u_an")).json()
    detail = client.get(f"{API}/places/{res['place']['id']}", params=NEAR_AN_HOME, headers=auth("u_an")).json()
    assert detail["my_review"] == res["review"]
    # One review per person: the adder edits it instead of writing a second one.
    again = client.post(f"{API}/places/{res['place']['id']}/reviews", json={"rating": 3}, headers=auth("u_an"))
    assert again.status_code == 409 and again.headers["X-Existing-Review"] == res["review"]["id"]


def test_traveler_adds_an_unverified_spot(client, visitor, auth):
    res = client.post(f"{API}/places", json=spot(name="Fox shrine snack stand", **AT_FUSHIMI), headers=auth("u_an"))
    assert res.status_code == 201, res.text
    place, review = res.json()["place"], res.json()["review"]
    assert review["author_role"] == "traveler" and place["added_by"]["id"] == "u_an"
    assert place["verified"] is False
    assert place["review_summary"]["local_count"] == 0 and place["review_summary"]["traveler_count"] == 1
    # Everyone sees it, unverified, in the list and the detail.
    listed = client.get(f"{API}/places", params=AT_FUSHIMI, headers=visitor).json()["places"]
    assert next(p for p in listed if p["id"] == place["id"])["verified"] is False
    detail = client.get(f"{API}/places/{place['id']}", headers=auth("u_mika")).json()
    assert detail["place"]["verified"] is False and detail["viewer_role"] == "local"


def test_a_local_review_verifies_a_traveler_spot(client, visitor, auth, db):
    place_id = client.post(f"{API}/places", json=spot(name="Fox shrine snack stand", **AT_FUSHIMI),
                           headers=auth("u_an")).json()["place"]["id"]
    # Another traveler's review changes nothing (the visitor has no home: a traveler anywhere).
    res = client.post(f"{API}/places/{place_id}/reviews", json={"rating": 4}, headers=visitor)
    assert res.status_code == 201 and res.json()["review"]["author_role"] == "traveler"
    assert client.get(f"{API}/places/{place_id}", headers=visitor).json()["place"]["verified"] is False
    # A Kyoto local reviews it: verified at once, everywhere.
    res = client.post(f"{API}/places/{place_id}/reviews", json={"rating": 5, "body": "Legit."}, headers=auth("u_mika"))
    assert res.status_code == 201 and res.json()["review"]["author_role"] == "local"
    assert client.get(f"{API}/places/{place_id}", headers=visitor).json()["place"]["verified"] is True
    listed = client.get(f"{API}/places", params=AT_FUSHIMI, headers=visitor).json()["places"]
    assert next(p for p in listed if p["id"] == place_id)["verified"] is True
    # Computed, not stored: once that review is no longer a local's, the spot is unverified again.
    db.rollback()
    with transaction(db):
        db.execute("UPDATE reviews SET author_role = 'traveler' WHERE place_id = ? AND user_id = 'u_mika'", (place_id,))
    assert client.get(f"{API}/places/{place_id}", headers=visitor).json()["place"]["verified"] is False


@pytest.mark.parametrize("user_id, where", [("u_an", NEAR_AN_HOME), ("u_an", AT_FUSHIMI), (None, AT_FUSHIMI)])
def test_fifty_metre_rule_for_locals_and_travelers(client, visitor, auth, user_id, where):
    """A local at home and travelers alike (None: the visitor) only add spots within 50 m of where they are."""
    headers = auth(user_id) if user_id else visitor
    far = client.post(f"{API}/places", json=spot(name="Far stall", **where, **here(near(where, 60))), headers=headers)
    assert far.status_code == 403 and far.json()["detail"] == TOO_FAR
    ok = client.post(f"{API}/places", json=spot(name="Near stall", **where, **here(near(where, 40))), headers=headers)
    assert ok.status_code == 201, ok.text
    assert ok.json()["place"]["verified"] is (where == NEAR_AN_HOME)


def test_duplicate_nearby_is_409_with_existing_id(client, auth):
    first = client.post(f"{API}/places", json=spot(), headers=auth("u_an")).json()["place"]
    res = client.post(f"{API}/places", json=spot(name="TINY GYOZA BAR", lat=NEAR_AN_HOME["lat"] + 0.0002), headers=auth("u_an"))
    assert res.status_code == 409 and res.headers["X-Existing-Place"] == first["id"]
    # Same name farther away is a different place.
    far = spot(lat=NEAR_AN_HOME["lat"] + 0.003)
    assert client.post(f"{API}/places", json=far, headers=auth("u_an")).status_code == 201


@pytest.mark.parametrize("override", [
    {"name": " "}, {"name": "x" * 81}, {"category": "bar"}, {"rating": 0}, {"rating": 6},
    {"review": ""}, {"review": "  "}, {"lat": 91},
])
def test_validation(client, auth, override):
    assert client.post(f"{API}/places", json=spot(**override), headers=auth("u_an")).status_code == 422


@pytest.mark.parametrize("drop", ["here_lat", "here_lng"])
def test_where_you_are_is_required(client, auth, drop):
    body = spot()
    del body[drop]
    assert client.post(f"{API}/places", json=body, headers=auth("u_an")).status_code == 422
    assert client.post(f"{API}/places", json=spot(**{drop: 181}), headers=auth("u_an")).status_code == 422


def test_merchant_accounts_use_their_console(client, auth):
    res = client.post(f"{API}/places", json=spot(), headers=auth("u_m_kamo"))
    assert res.status_code == 403 and "merchant console" in res.json()["detail"]


# ---- edit / delete your own spot ---------------------------------------------------
def test_edit_own_spot(client, auth):
    created = client.post(f"{API}/places", json=spot(), headers=auth("u_an")).json()["place"]
    res = client.patch(f"{API}/places/{created['id']}", json={"name": " Gyoza bar ", "category": "nightlife"},
                       headers=auth("u_an"))
    assert res.status_code == 200
    place = res.json()["place"]
    assert place["name"] == "Gyoza bar" and place["category"] == "nightlife"
    assert place["description"] == created["description"] and place["added_by"]["id"] == "u_an"


def test_the_adder_always_sees_their_spot_even_as_a_hidden_gem(client, visitor, auth, db):
    """A verified spot can be one of the day's picks, so a hidden gem (ARCHITECTURE §1 "Hidden
    gems & stamps"). Like a shop with its places, the adder still sees it from anywhere."""
    created = client.post(f"{API}/places", json=spot(), headers=auth("u_an")).json()["place"]
    with transaction(db):  # as the daily ranking would
        db.execute("UPDATE places SET hidden_gem = 1 WHERE id = ?", (created["id"],))
    path = f"{API}/places/{created['id']}"
    for headers in (auth("u_an"), visitor):
        body = client.get(path, params=AT_FUSHIMI, headers=headers).json()
        assert body["place"]["hidden_gem"] is True
        assert body["place"]["locked"] is (headers is visitor)
    listed = {p["id"]: p for p in client.get(f"{API}/places", headers=auth("u_an")).json()["places"]}
    assert listed[created["id"]]["locked"] is False and listed[created["id"]]["name"] == "Tiny gyoza bar"
    res = client.patch(path, json={"name": "Gyoza bar"}, headers=auth("u_an"))
    assert res.status_code == 200 and res.json()["place"]["locked"] is False
    # The adder's view is not stored as an unlock.
    assert db.execute("SELECT 1 FROM place_unlocks WHERE place_id = ?", (created["id"],)).fetchone() is None
    db.rollback()


def test_move_spot_only_within_fifty_metres_of_you(client, auth):
    created = client.post(f"{API}/places", json=spot(), headers=auth("u_an")).json()["place"]
    path = f"{API}/places/{created['id']}"
    moved = near(NEAR_AN_HOME, 100)
    # A move needs where you are now ...
    assert client.patch(path, json=moved, headers=auth("u_an")).status_code == 422
    # ... and the new spot must be within 50 m of it.
    res = client.patch(path, json={**moved, **here(NEAR_AN_HOME)}, headers=auth("u_an"))
    assert res.status_code == 403 and res.json()["detail"] == TOO_FAR
    res = client.patch(path, json={**moved, **here(near(moved, 30, 0))}, headers=auth("u_an"))
    assert res.status_code == 200 and res.json()["place"]["lat"] == moved["lat"]
    # A traveler moves their own spot by the same rule (no local check any more).
    res = client.patch(path, json={**AT_FUSHIMI, **here(AT_FUSHIMI)}, headers=auth("u_an"))
    assert res.status_code == 200 and res.json()["place"]["lat"] == FUSHIMI["lat"]
    # Without a move, here is not needed (and ignored if sent).
    assert client.patch(path, json={"name": "Gyoza bar"}, headers=auth("u_an")).status_code == 200


def test_only_the_adder_may_edit_or_delete(client, visitor, auth):
    created = client.post(f"{API}/places", json=spot(), headers=auth("u_an")).json()["place"]
    path = f"{API}/places/{created['id']}"
    assert client.patch(path, json={"name": "Mine now"}, headers=auth("u_jay")).status_code == 403
    assert client.delete(path, headers=auth("u_jay")).status_code == 403
    assert client.patch(path, json={"name": None}, headers=auth("u_an")).status_code == 422
    # A shop's place is not editable here, and an unknown id is 404.
    shop_place = next(p for p in client.get(f"{API}/places", params=NEAR_AN_HOME, headers=visitor).json()["places"] if p["merchant"])
    assert client.patch(f"{API}/places/{shop_place['id']}", json={"name": "x"}, headers=auth("u_an")).status_code == 403
    assert client.delete(f"{API}/places/plc_does_not_exist", headers=auth("u_an")).status_code == 404


def test_merchant_console_refuses_a_local_spot_with_403(client, visitor, auth):
    """A local spot is public, so for a shop's console it is "not yours" (403), not "not found"
    (404): ARCHITECTURE §4 Access; API.md PATCH /merchant/places/{id} "not the owner 403"."""
    created = client.post(f"{API}/places", json=spot(), headers=auth("u_an")).json()["place"]
    path = f"{API}/merchant/places/{created['id']}"
    assert client.patch(path, json={"name": "Shop now"}, headers=auth("u_m_kamo")).status_code == 403
    assert client.delete(path, headers=auth("u_m_kamo")).status_code == 403
    assert client.get(f"{API}/places/{created['id']}", headers=visitor).json()["place"]["name"] == "Tiny gyoza bar"


def test_delete_own_spot_removes_it_and_its_reviews(client, visitor, auth, db):
    created = client.post(f"{API}/places", json=spot(), headers=auth("u_an")).json()["place"]
    client.post(f"{API}/places/{created['id']}/reviews", json={"rating": 4, "body": "Nice"}, headers=auth("u_jay"))
    assert client.delete(f"{API}/places/{created['id']}", headers=auth("u_an")).json() == {"ok": True}
    assert client.get(f"{API}/places/{created['id']}", headers=visitor).status_code == 404
    db.rollback()
    assert db.execute("SELECT COUNT(*) AS n FROM reviews WHERE place_id = ?", (created["id"],)).fetchone()["n"] == 0
