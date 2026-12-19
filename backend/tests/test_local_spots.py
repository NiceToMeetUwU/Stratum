"""discover feature: local spots added by members (POST /places, ARCHITECTURE §1 "Local spots").

Locals and travelers both add spots, only within 50 m of where they are (here_lat /
here_lng); a spot no local has reviewed yet is unverified (Place.verified false). A
curator is a local everywhere, so its spots are verified wherever they are.
"""
import math

import pytest
from pydantic import ValidationError

from backend.app.core import config
from backend.app.core.db import transaction
from backend.app.core.geo import haversine_m, offset_point
from backend.app.features.discover import service
from backend.app.features.discover.schemas import LocalSpotIn, LocalSpotPatch, PlacePatch
from backend.app.seed.places import PLACES as CURATED_PLACES
from conftest import ADMIN_ID, API, FUNABASHI, OOKAYAMA, VISITOR_ID, at

# The local member lives at HOME (Ookayama); AWAY (Funabashi, ~29 km off) is beyond the
# home radius, so there they are a traveler and the "away local" (home at AWAY) a local.
HOME = at(OOKAYAMA)
AWAY = at(FUNABASHI)
TOO_FAR = "Too far away: you can only add a spot within 50 m of where you are"


@pytest.fixture
def local(make_user):
    """A member who lives at HOME: a local there, a traveler at AWAY."""
    return make_user("Local", home=HOME)


@pytest.fixture
def away_local(make_user):
    """A member who lives at AWAY: a local there."""
    return make_user("Away local", home=AWAY)


@pytest.fixture
def other(make_user):
    """Another member living at HOME."""
    return make_user("Other", home=HOME)


def near(point, distance_m, bearing_deg=90.0):
    """{"lat", "lng"} `distance_m` from `point` (a {"lat", "lng"} dict)."""
    lat, lng = offset_point(point["lat"], point["lng"], distance_m, math.radians(bearing_deg))
    return {"lat": lat, "lng": lng}


def here(point):
    """The here_lat / here_lng fields for a user standing at `point`."""
    return {"here_lat": point["lat"], "here_lng": point["lng"]}


@pytest.fixture(autouse=True)
def _forget_visitor_spots(request):
    """Remove the spots the shared visitor account added (and, by cascade, their reviews)
    after each test that used the database. Test users' spots go with the users."""
    # Take the connection before the test: pytest 9 refuses to set up a fixture
    # during teardown.
    conn = request.getfixturevalue("db") if "client" in request.fixturenames else None
    yield
    if conn is not None:
        conn.rollback()
        conn.execute("DELETE FROM places WHERE added_by_user_id = ?", (VISITOR_ID,))
        conn.commit()


def spot(**overrides):
    """A POST /places body; unless overridden, the user stands right at the spot."""
    body = {"name": "Tiny gyoza bar", "category": "food",
            "rating": 5, "review": "Six seats, cash only. Best gyoza in the area.", **HOME}
    body.update(overrides)
    body.setdefault("here_lat", body["lat"])
    body.setdefault("here_lng", body["lng"])
    return body


# ---- pure: the 50 m rule, request models; the curated spots ------------------------
def test_within_reach_is_fifty_metres():
    assert service.ADD_SPOT_RADIUS_M == 50
    origin = HOME
    for distance, ok in ((0, True), (49, True), (51, False), (500, False)):
        p = near(origin, distance, bearing_deg=33)
        assert service.within_reach(p["lat"], p["lng"], origin["lat"], origin["lng"]) is ok, distance


def test_new_spot_needs_where_you_are():
    base = {"name": "x", "category": "food", "rating": 4, "review": "r", **HOME}
    with pytest.raises(ValidationError):
        LocalSpotIn(**base)  # here_lat / here_lng are required
    with pytest.raises(ValidationError):
        LocalSpotIn(**base, here_lat=91, here_lng=0)
    ok = LocalSpotIn(**base, **here(HOME))
    assert (ok.here_lat, ok.here_lng) == (HOME["lat"], HOME["lng"])


def test_moving_a_spot_needs_where_you_are():
    with pytest.raises(ValidationError):
        LocalSpotPatch(lat=35.0)
    with pytest.raises(ValidationError):
        LocalSpotPatch(lng=135.0, here_lat=35.0)
    assert LocalSpotPatch(lat=35.0, lng=135.0, here_lat=35.0, here_lng=135.0).lat == 35.0
    assert LocalSpotPatch(name="No move").here_lat is None  # here is only needed for a move
    # A shop's places are not bound to the user's position (merchant console).
    assert "here_lat" not in PlacePatch.model_fields and PlacePatch(lat=35.0).lat == 35.0


def test_every_curated_spot_is_verified(client, db, visitor):
    """The curated places are spots the admin added; the admin is a curator, so its one
    review of each is local and every one starts verified, wherever it is."""
    curated_ids = [row[0] for row in CURATED_PLACES]
    rows = db.execute(
        "SELECT p.id, p.merchant_id, p.added_by_user_id,"
        " bool_or(r.user_id = ? AND r.author_role = 'local') AS local_review"
        " FROM places p LEFT JOIN reviews r ON r.place_id = p.id WHERE p.id = ANY(?) GROUP BY p.id",
        (ADMIN_ID, curated_ids)).fetchall()
    db.rollback()
    assert len(rows) == len(curated_ids)
    for row in rows:
        assert (row["merchant_id"], row["added_by_user_id"], row["local_review"]) == (None, ADMIN_ID, True), row["id"]
    # Far from the admin's home (Ookayama) too: Hokekyoji is in Funabashi.
    far = next(row for row in CURATED_PLACES if row[0] == "plc_hokekyoji")
    assert haversine_m(far[3], far[4], OOKAYAMA["lat"], OOKAYAMA["lng"]) > config.HOME_RADIUS_M
    res = client.get(f"{API}/places/plc_hokekyoji", params={"lat": far[3], "lng": far[4]}, headers=visitor)
    assert res.status_code == 200 and res.json()["place"]["verified"] is True


def test_local_adds_a_spot_with_first_recommendation(client, local):
    res = client.post(f"{API}/places", json=spot(name="  Tiny gyoza bar "), headers=local["headers"])
    assert res.status_code == 201, res.text
    place, review = res.json()["place"], res.json()["review"]
    assert place["id"].startswith("plc_") and place["name"] == "Tiny gyoza bar"
    assert place["merchant"] is None and place["added_by"]["id"] == local["id"]
    assert place["hidden_gem"] is False and place["locked"] is False and place["tags"] == []
    assert place["verified"] is True  # added by a local: its first review is local
    assert place["area_label"] and place["distance_m"] == 0
    assert place["review_summary"]["count"] == 1 and place["review_summary"]["local_count"] == 1
    assert review["author_role"] == "local" and review["rating"] == 5 and review["place_id"] == place["id"]
    # One text: the recommendation is the first review; the place has no description.
    assert review["body"] == "Six seats, cash only. Best gyoza in the area." and place["description"] == ""


def test_old_clients_description_is_ignored(client, local):
    res = client.post(f"{API}/places", json=spot(description="What makes it special"), headers=local["headers"])
    assert res.status_code == 201, res.text
    assert res.json()["place"]["description"] == ""


def test_spot_shows_in_list_and_detail(client, visitor, local, other):
    created = client.post(f"{API}/places", json=spot(), headers=local["headers"]).json()["place"]
    places = client.get(f"{API}/places", params=HOME, headers=visitor).json()["places"]
    listed = next(p for p in places if p["id"] == created["id"])
    assert listed["added_by"]["display_name"] == "Local" and listed["merchant"] is None
    detail = client.get(f"{API}/places/{created['id']}", params=HOME, headers=other["headers"]).json()
    assert detail["merchant"] is None and detail["place"]["added_by"]["id"] == local["id"]
    # Others review it like any place.
    res = client.post(f"{API}/places/{created['id']}/reviews", json={"rating": 4, "body": "Agreed!"},
                      headers=other["headers"])
    assert res.status_code == 201


def test_the_adders_recommendation_is_their_review(client, local):
    res = client.post(f"{API}/places", json=spot(), headers=local["headers"]).json()
    detail = client.get(f"{API}/places/{res['place']['id']}", params=HOME, headers=local["headers"]).json()
    assert detail["my_review"] == res["review"]
    # One review per person: the adder edits it instead of writing a second one.
    again = client.post(f"{API}/places/{res['place']['id']}/reviews", json={"rating": 3}, headers=local["headers"])
    assert again.status_code == 409 and again.headers["X-Existing-Review"] == res["review"]["id"]


def test_traveler_adds_an_unverified_spot(client, visitor, local, away_local):
    res = client.post(f"{API}/places", json=spot(name="Harbour snack stand", **AWAY), headers=local["headers"])
    assert res.status_code == 201, res.text
    place, review = res.json()["place"], res.json()["review"]
    assert review["author_role"] == "traveler" and place["added_by"]["id"] == local["id"]
    assert place["verified"] is False
    assert place["review_summary"]["local_count"] == 0 and place["review_summary"]["traveler_count"] == 1
    # Everyone sees it, unverified, in the list and the detail.
    listed = client.get(f"{API}/places", params=AWAY, headers=visitor).json()["places"]
    assert next(p for p in listed if p["id"] == place["id"])["verified"] is False
    detail = client.get(f"{API}/places/{place['id']}", headers=away_local["headers"]).json()
    assert detail["place"]["verified"] is False and detail["viewer_role"] == "local"


def test_a_local_review_verifies_a_traveler_spot(client, visitor, local, away_local, db):
    place_id = client.post(f"{API}/places", json=spot(name="Harbour snack stand", **AWAY),
                           headers=local["headers"]).json()["place"]["id"]
    # Another traveler's review changes nothing (the visitor has no home: a traveler anywhere).
    res = client.post(f"{API}/places/{place_id}/reviews", json={"rating": 4}, headers=visitor)
    assert res.status_code == 201 and res.json()["review"]["author_role"] == "traveler"
    assert client.get(f"{API}/places/{place_id}", headers=visitor).json()["place"]["verified"] is False
    # A local of that area reviews it: verified at once, everywhere.
    res = client.post(f"{API}/places/{place_id}/reviews", json={"rating": 5, "body": "Legit."},
                      headers=away_local["headers"])
    assert res.status_code == 201 and res.json()["review"]["author_role"] == "local"
    assert client.get(f"{API}/places/{place_id}", headers=visitor).json()["place"]["verified"] is True
    listed = client.get(f"{API}/places", params=AWAY, headers=visitor).json()["places"]
    assert next(p for p in listed if p["id"] == place_id)["verified"] is True
    # Computed, not stored: once that review is no longer a local's, the spot is unverified again.
    db.rollback()
    with transaction(db):
        db.execute("UPDATE reviews SET author_role = 'traveler' WHERE place_id = ? AND user_id = ?",
                   (place_id, away_local["id"]))
    assert client.get(f"{API}/places/{place_id}", headers=visitor).json()["place"]["verified"] is False


def test_a_curators_spot_is_verified_anywhere(client, make_user):
    """A curator is a local everywhere (ARCHITECTURE §1 "Curators"): its first review is
    local, so its spot is verified far from home too. The 50 m rule still applies."""
    curator = make_user("Curator", home=HOME, curator=True)
    far = client.post(f"{API}/places", json=spot(name="Harbour noodle stand", **AWAY, **here(near(AWAY, 60))),
                      headers=curator["headers"])
    assert far.status_code == 403 and far.json()["detail"] == TOO_FAR
    res = client.post(f"{API}/places", json=spot(name="Harbour noodle stand", **AWAY), headers=curator["headers"])
    assert res.status_code == 201, res.text
    place, review = res.json()["place"], res.json()["review"]
    assert review["author_role"] == "local" and place["added_by"]["id"] == curator["id"]
    assert place["verified"] is True and place["review_summary"]["local_count"] == 1


@pytest.mark.parametrize("who, where", [("local", "home"), ("local", "away"), ("visitor", "away")])
def test_fifty_metre_rule_for_locals_and_travelers(client, visitor, local, who, where):
    """A local at home and travelers alike (the local away, the visitor) only add spots
    within 50 m of where they are."""
    headers = local["headers"] if who == "local" else visitor
    where = HOME if where == "home" else AWAY
    far = client.post(f"{API}/places", json=spot(name="Far stall", **where, **here(near(where, 60))), headers=headers)
    assert far.status_code == 403 and far.json()["detail"] == TOO_FAR
    ok = client.post(f"{API}/places", json=spot(name="Near stall", **where, **here(near(where, 40))), headers=headers)
    assert ok.status_code == 201, ok.text
    assert ok.json()["place"]["verified"] is (where == HOME)


def test_duplicate_nearby_is_409_with_existing_id(client, local):
    first = client.post(f"{API}/places", json=spot(), headers=local["headers"]).json()["place"]
    res = client.post(f"{API}/places", json=spot(name="TINY GYOZA BAR", lat=HOME["lat"] + 0.0002),
                      headers=local["headers"])
    assert res.status_code == 409 and res.headers["X-Existing-Place"] == first["id"]
    # Same name farther away is a different place.
    far = spot(lat=HOME["lat"] + 0.003)
    assert client.post(f"{API}/places", json=far, headers=local["headers"]).status_code == 201


@pytest.mark.parametrize("override", [
    {"name": " "}, {"name": "x" * 81}, {"category": "bar"}, {"rating": 0}, {"rating": 6},
    {"review": ""}, {"review": "  "}, {"lat": 91},
])
def test_validation(client, local, override):
    assert client.post(f"{API}/places", json=spot(**override), headers=local["headers"]).status_code == 422


@pytest.mark.parametrize("drop", ["here_lat", "here_lng"])
def test_where_you_are_is_required(client, local, drop):
    body = spot()
    del body[drop]
    assert client.post(f"{API}/places", json=body, headers=local["headers"]).status_code == 422
    assert client.post(f"{API}/places", json=spot(**{drop: 181}), headers=local["headers"]).status_code == 422


def test_merchant_accounts_use_their_console(client, make_merchant):
    shop = make_merchant("Test shop", HOME["lat"], HOME["lng"])
    res = client.post(f"{API}/places", json=spot(), headers=shop["headers"])
    assert res.status_code == 403 and "merchant console" in res.json()["detail"]


# ---- edit / delete your own spot ---------------------------------------------------
def test_edit_own_spot(client, local):
    created = client.post(f"{API}/places", json=spot(), headers=local["headers"]).json()["place"]
    res = client.patch(f"{API}/places/{created['id']}", json={"name": " Gyoza bar ", "category": "nightlife"},
                       headers=local["headers"])
    assert res.status_code == 200
    place = res.json()["place"]
    assert place["name"] == "Gyoza bar" and place["category"] == "nightlife"
    assert place["description"] == created["description"] and place["added_by"]["id"] == local["id"]


def test_the_adder_always_sees_their_spot_even_as_a_hidden_gem(client, visitor, local, db):
    """A verified spot can be one of the day's picks, so a hidden gem (ARCHITECTURE §1 "Hidden
    gems & stamps"). Like a shop with its places, the adder still sees it from anywhere."""
    created = client.post(f"{API}/places", json=spot(), headers=local["headers"]).json()["place"]
    with transaction(db):  # as the daily ranking would
        db.execute("UPDATE places SET hidden_gem = 1 WHERE id = ?", (created["id"],))
    path = f"{API}/places/{created['id']}"
    for headers in (local["headers"], visitor):
        body = client.get(path, params=AWAY, headers=headers).json()
        assert body["place"]["hidden_gem"] is True
        assert body["place"]["locked"] is (headers is visitor)
    listed = {p["id"]: p for p in client.get(f"{API}/places", headers=local["headers"]).json()["places"]}
    assert listed[created["id"]]["locked"] is False and listed[created["id"]]["name"] == "Tiny gyoza bar"
    res = client.patch(path, json={"name": "Gyoza bar"}, headers=local["headers"])
    assert res.status_code == 200 and res.json()["place"]["locked"] is False
    # The adder's view is not stored as an unlock.
    assert db.execute("SELECT 1 FROM place_unlocks WHERE place_id = ?", (created["id"],)).fetchone() is None
    db.rollback()


def test_move_spot_only_within_fifty_metres_of_you(client, local):
    headers = local["headers"]
    created = client.post(f"{API}/places", json=spot(), headers=headers).json()["place"]
    path = f"{API}/places/{created['id']}"
    moved = near(HOME, 100)
    # A move needs where you are now ...
    assert client.patch(path, json=moved, headers=headers).status_code == 422
    # ... and the new spot must be within 50 m of it.
    res = client.patch(path, json={**moved, **here(HOME)}, headers=headers)
    assert res.status_code == 403 and res.json()["detail"] == TOO_FAR
    res = client.patch(path, json={**moved, **here(near(moved, 30, 0))}, headers=headers)
    assert res.status_code == 200 and res.json()["place"]["lat"] == moved["lat"]
    # A traveler moves their own spot by the same rule (no local check any more).
    res = client.patch(path, json={**AWAY, **here(AWAY)}, headers=headers)
    assert res.status_code == 200 and res.json()["place"]["lat"] == AWAY["lat"]
    # Without a move, here is not needed (and ignored if sent).
    assert client.patch(path, json={"name": "Gyoza bar"}, headers=headers).status_code == 200


def test_only_the_adder_may_edit_or_delete(client, local, other, make_merchant, make_place):
    created = client.post(f"{API}/places", json=spot(), headers=local["headers"]).json()["place"]
    path = f"{API}/places/{created['id']}"
    assert client.patch(path, json={"name": "Mine now"}, headers=other["headers"]).status_code == 403
    assert client.delete(path, headers=other["headers"]).status_code == 403
    assert client.patch(path, json={"name": None}, headers=local["headers"]).status_code == 422
    # A shop's place is not editable here, and an unknown id is 404.
    shop_at = near(HOME, 200)
    shop = make_merchant("Test shop", shop_at["lat"], shop_at["lng"])
    shop_place = make_place(shop_at["lat"], shop_at["lng"], merchant_id=shop["merchant_id"])
    assert client.patch(f"{API}/places/{shop_place}", json={"name": "x"}, headers=local["headers"]).status_code == 403
    assert client.delete(f"{API}/places/plc_does_not_exist", headers=local["headers"]).status_code == 404


def test_merchant_console_refuses_a_local_spot_with_403(client, visitor, local, make_merchant):
    """A local spot is public, so for a shop's console it is "not yours" (403), not "not found"
    (404): ARCHITECTURE §4 Access; API.md PATCH /merchant/places/{id} "not the owner 403"."""
    shop = make_merchant("Test shop", HOME["lat"], HOME["lng"])
    created = client.post(f"{API}/places", json=spot(), headers=local["headers"]).json()["place"]
    path = f"{API}/merchant/places/{created['id']}"
    assert client.patch(path, json={"name": "Shop now"}, headers=shop["headers"]).status_code == 403
    assert client.delete(path, headers=shop["headers"]).status_code == 403
    assert client.get(f"{API}/places/{created['id']}", headers=visitor).json()["place"]["name"] == "Tiny gyoza bar"


def test_delete_own_spot_removes_it_and_its_reviews(client, visitor, local, other, db):
    created = client.post(f"{API}/places", json=spot(), headers=local["headers"]).json()["place"]
    client.post(f"{API}/places/{created['id']}/reviews", json={"rating": 4, "body": "Nice"}, headers=other["headers"])
    assert client.delete(f"{API}/places/{created['id']}", headers=local["headers"]).json() == {"ok": True}
    assert client.get(f"{API}/places/{created['id']}", headers=visitor).status_code == 404
    db.rollback()
    assert db.execute("SELECT COUNT(*) AS n FROM reviews WHERE place_id = ?", (created["id"],)).fetchone()["n"] == 0
