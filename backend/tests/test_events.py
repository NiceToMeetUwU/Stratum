"""discover feature: events, the temporary kind of place (ARCHITECTURE §1 "Events")."""
from datetime import datetime, timedelta, timezone

import pytest

from backend.app.core.db import transaction
from backend.app.core.ids import parse_iso, to_iso
from conftest import API

# An lives in Shimokitazawa; she is a local here, so she may add spots and events.
NEAR_AN_HOME = {"lat": 35.6630, "lng": 139.6660}
KAMO = {"lat": 35.0300, "lng": 135.7720}  # next to Kamo Pour-Over Coffee (u_m_kamo), Kyoto


@pytest.fixture(autouse=True)
def _forget_events(request):
    """Delete the events (and their reviews) a test created."""
    conn = request.getfixturevalue("db") if "client" in request.fixturenames else None
    yield
    if conn is not None:
        conn.rollback()
        with transaction(conn):
            conn.execute("DELETE FROM reviews WHERE place_id IN (SELECT id FROM places WHERE category = 'event')")
            conn.execute("DELETE FROM places WHERE category = 'event'")


def event(**overrides):
    body = {"name": "Rooftop jazz tonight", "category": "event", "rating": 5,
            "review": "Free set on the roof from 7 pm, bring a drink.", **NEAR_AN_HOME}
    body.update(overrides)
    body.setdefault("here_lat", body["lat"])  # An stands at the spot (50 m rule)
    body.setdefault("here_lng", body["lng"])
    return body


def add_event(client, auth, **overrides):
    res = client.post(f"{API}/places", json=event(**overrides), headers=auth("u_an"))
    assert res.status_code == 201, res.text
    return res.json()["place"]


def expire(db, place_id):
    with transaction(db):
        db.execute("UPDATE places SET expires_at = ? WHERE id = ?",
                   (to_iso(datetime.now(timezone.utc) - timedelta(minutes=1)), place_id))


def days_from_now(iso):
    return (parse_iso(iso) - datetime.now(timezone.utc)).total_seconds() / 86400


def test_event_stays_one_day_by_default(client, auth):
    place = add_event(client, auth)
    assert place["category"] == "event"
    assert 0.99 < days_from_now(place["expires_at"]) <= 1.0


def test_event_duration_up_to_a_week(client, auth):
    place = add_event(client, auth, duration_days=7)
    assert 6.99 < days_from_now(place["expires_at"]) <= 7.0


@pytest.mark.parametrize("override", [{"duration_days": 0}, {"duration_days": 8},
                                      {"category": "food", "duration_days": 2}])
def test_event_duration_validation(client, auth, override):
    assert client.post(f"{API}/places", json=event(**override), headers=auth("u_an")).status_code == 422


def test_other_places_never_expire(client, auth, visitor):
    places = client.get(f"{API}/places", params=NEAR_AN_HOME, headers=visitor).json()["places"]
    assert places and all(p["expires_at"] is None for p in places)


def test_ended_event_disappears_everywhere(client, auth, db, visitor):
    place = add_event(client, auth)
    listed = client.get(f"{API}/places", params=NEAR_AN_HOME, headers=visitor).json()["places"]
    assert place["id"] in {p["id"] for p in listed}
    areas_before = client.get(f"{API}/places/areas", params={"category": "event"}, headers=visitor).json()["areas"]
    assert sum(a["count"] for a in areas_before) == 1

    expire(db, place["id"])
    listed = client.get(f"{API}/places", params=NEAR_AN_HOME, headers=visitor).json()["places"]
    assert place["id"] not in {p["id"] for p in listed}
    assert client.get(f"{API}/places/areas", params={"category": "event"}, headers=visitor).json()["areas"] == []
    assert client.get(f"{API}/places/{place['id']}", headers=visitor).status_code == 404
    res = client.post(f"{API}/places/{place['id']}/reviews", json={"rating": 4}, headers=auth("u_jay"))
    assert res.status_code == 404


def test_category_filter_finds_events(client, auth, visitor):
    place = add_event(client, auth)
    events = client.get(f"{API}/places", params={**NEAR_AN_HOME, "category": "event"}, headers=visitor).json()["places"]
    assert [p["id"] for p in events] == [place["id"]]


def test_extend_an_event(client, auth):
    place = add_event(client, auth)
    res = client.patch(f"{API}/places/{place['id']}", json={"duration_days": 3}, headers=auth("u_an"))
    assert res.status_code == 200, res.text
    assert 2.99 < days_from_now(res.json()["place"]["expires_at"]) <= 3.0


def test_event_stays_an_event(client, auth):
    place = add_event(client, auth)
    res = client.patch(f"{API}/places/{place['id']}", json={"category": "food"}, headers=auth("u_an"))
    assert res.status_code == 422
    # ...and a place never becomes one, nor takes a duration.
    spot = client.post(f"{API}/places", json=event(name="Gyoza stand", category="food"), headers=auth("u_an"))
    assert spot.status_code == 201, spot.text
    spot_id = spot.json()["place"]["id"]
    try:
        for patch in ({"category": "event"}, {"duration_days": 2}):
            assert client.patch(f"{API}/places/{spot_id}", json=patch, headers=auth("u_an")).status_code == 422
    finally:
        assert client.delete(f"{API}/places/{spot_id}", headers=auth("u_an")).status_code == 200


def test_shops_post_events_too(client, auth, db):
    body = {"name": "Latte art night", "category": "event", "description": "Free tasting, 6-9 pm.",
            "duration_days": 2, **KAMO}
    res = client.post(f"{API}/merchant/places", json=body, headers=auth("u_m_kamo"))
    assert res.status_code == 201, res.text
    place = res.json()["place"]
    assert 1.99 < days_from_now(place["expires_at"]) <= 2.0
    shop = client.get(f"{API}/merchants/{place['merchant']['id']}", headers=auth("u_m_kamo")).json()
    assert place["id"] in {p["id"] for p in shop["places"]}
    count = shop["merchant"]["place_count"]
    assert count == len(shop["places"])
    expire(db, place["id"])
    shop = client.get(f"{API}/merchants/{place['merchant']['id']}", headers=auth("u_m_kamo")).json()
    assert place["id"] not in {p["id"] for p in shop["places"]}
    assert shop["merchant"]["place_count"] == count - 1 == len(shop["places"])


def test_an_ended_event_can_be_posted_again(client, auth, db):
    place = add_event(client, auth)
    again = client.post(f"{API}/places", json=event(), headers=auth("u_an"))
    assert again.status_code == 409  # still running: recommend it there instead
    assert again.headers["X-Existing-Place"] == place["id"]
    expire(db, place["id"])
    again = client.post(f"{API}/places", json=event(), headers=auth("u_an"))
    assert again.status_code == 201, again.text


def test_a_shop_itself_is_never_an_event(client, visitor):
    body = {"code": "x", "name": "Pop-up", "category": "event", "lat": 35.66, "lng": 139.66}
    assert client.post(f"{API}/merchant/join", json=body, headers=visitor).status_code == 422
