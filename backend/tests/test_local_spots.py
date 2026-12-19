"""discover feature: local spots added by locals (POST /places, ARCHITECTURE §1 "Local spots")."""
import pytest

from backend.app.core.areas import preset_by_id
from conftest import API

# An lives in Shimokitazawa (35.6618, 139.6675); Fushimi is a Kyoto spot where An is a traveler.
NEAR_AN_HOME = {"lat": 35.6630, "lng": 139.6660}
FUSHIMI = preset_by_id("kyoto_fushimi")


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
    body = {"name": "Tiny gyoza bar", "category": "food",
            "rating": 5, "review": "Six seats, cash only. Best gyoza in the area.", **NEAR_AN_HOME}
    body.update(overrides)
    return body


def test_local_adds_a_spot_with_first_recommendation(client, auth):
    res = client.post(f"{API}/places", json=spot(name="  Tiny gyoza bar "), headers=auth("u_an"))
    assert res.status_code == 201, res.text
    place, review = res.json()["place"], res.json()["review"]
    assert place["id"].startswith("plc_") and place["name"] == "Tiny gyoza bar"
    assert place["merchant"] is None and place["added_by"]["id"] == "u_an"
    assert place["hidden_gem"] is False and place["locked"] is False and place["tags"] == []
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


def test_traveler_cannot_add_a_spot(client, auth):
    res = client.post(f"{API}/places", json=spot(lat=FUSHIMI["lat"], lng=FUSHIMI["lng"]), headers=auth("u_an"))
    assert res.status_code == 403 and "local" in res.json()["detail"]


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


def test_move_spot_needs_local_at_new_spot(client, auth):
    created = client.post(f"{API}/places", json=spot(), headers=auth("u_an")).json()["place"]
    res = client.patch(f"{API}/places/{created['id']}", json={"lat": FUSHIMI["lat"], "lng": FUSHIMI["lng"]},
                       headers=auth("u_an"))
    assert res.status_code == 403
    moved = {"lat": NEAR_AN_HOME["lat"] + 0.001, "lng": NEAR_AN_HOME["lng"]}
    res = client.patch(f"{API}/places/{created['id']}", json=moved, headers=auth("u_an"))
    assert res.status_code == 200 and res.json()["place"]["lat"] == moved["lat"]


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
