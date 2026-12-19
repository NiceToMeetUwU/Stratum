"""discover feature: events, the temporary kind of place (ARCHITECTURE §1 "Events"): places
with expires_at, added by members (POST /places) or shops (merchant console)."""
from datetime import datetime, timedelta, timezone

import pytest

from backend.app.core.db import transaction
from backend.app.core.ids import parse_iso, to_iso
from conftest import API, OOKAYAMA, at

# The member lives here (Ookayama, among curated places) and adds events where they stand.
HOME = at(OOKAYAMA)


@pytest.fixture
def member(make_user):
    """A member living at HOME. Its events (and their reviews) are deleted with it."""
    return make_user("Local", home=HOME)


def event(**overrides):
    body = {"name": "Rooftop jazz tonight", "category": "event", "rating": 5,
            "review": "Free set on the roof from 7 pm, bring a drink.", **HOME}
    body.update(overrides)
    body.setdefault("here_lat", body["lat"])  # the member stands at the spot (50 m rule)
    body.setdefault("here_lng", body["lng"])
    return body


def add_event(client, member, **overrides):
    res = client.post(f"{API}/places", json=event(**overrides), headers=member["headers"])
    assert res.status_code == 201, res.text
    return res.json()["place"]


def expire(db, place_id):
    with transaction(db):
        db.execute("UPDATE places SET expires_at = ? WHERE id = ?",
                   (to_iso(datetime.now(timezone.utc) - timedelta(minutes=1)), place_id))


def days_from_now(iso):
    return (parse_iso(iso) - datetime.now(timezone.utc)).total_seconds() / 86400


def test_event_stays_one_day_by_default(client, member):
    place = add_event(client, member)
    assert place["category"] == "event"
    assert 0.99 < days_from_now(place["expires_at"]) <= 1.0


def test_event_duration_up_to_a_week(client, member):
    place = add_event(client, member, duration_days=7)
    assert 6.99 < days_from_now(place["expires_at"]) <= 7.0


@pytest.mark.parametrize("override", [{"duration_days": 0}, {"duration_days": 8},
                                      {"category": "food", "duration_days": 2}])
def test_event_duration_validation(client, member, override):
    assert client.post(f"{API}/places", json=event(**override), headers=member["headers"]).status_code == 422


def test_other_places_never_expire(client, visitor):
    places = client.get(f"{API}/places", params=HOME, headers=visitor).json()["places"]
    others = [p for p in places if p["category"] != "event"]
    assert others and all(p["expires_at"] is None for p in others)


def test_ended_event_disappears_everywhere(client, member, make_user, db, visitor):
    def events_in_areas():
        res = client.get(f"{API}/places/areas", params={"category": "event"}, headers=visitor)
        assert res.status_code == 200, res.text
        return sum(a["count"] for a in res.json()["areas"])

    before = events_in_areas()
    place = add_event(client, member)
    listed = client.get(f"{API}/places", params=HOME, headers=visitor).json()["places"]
    assert place["id"] in {p["id"] for p in listed}
    assert events_in_areas() == before + 1

    expire(db, place["id"])
    listed = client.get(f"{API}/places", params=HOME, headers=visitor).json()["places"]
    assert place["id"] not in {p["id"] for p in listed}
    assert events_in_areas() == before
    assert client.get(f"{API}/places/{place['id']}", headers=visitor).status_code == 404
    res = client.post(f"{API}/places/{place['id']}/reviews", json={"rating": 4},
                      headers=make_user("Other", home=HOME)["headers"])
    assert res.status_code == 404


def test_category_filter_finds_events(client, member, visitor):
    place = add_event(client, member)
    events = client.get(f"{API}/places", params={**HOME, "category": "event"}, headers=visitor).json()["places"]
    assert place["id"] in {p["id"] for p in events} and all(p["category"] == "event" for p in events)


def test_extend_an_event(client, member):
    place = add_event(client, member)
    res = client.patch(f"{API}/places/{place['id']}", json={"duration_days": 3}, headers=member["headers"])
    assert res.status_code == 200, res.text
    assert 2.99 < days_from_now(res.json()["place"]["expires_at"]) <= 3.0


def test_event_stays_an_event(client, member):
    headers = member["headers"]
    place = add_event(client, member)
    res = client.patch(f"{API}/places/{place['id']}", json={"category": "food"}, headers=headers)
    assert res.status_code == 422
    # ...and a place never becomes one, nor takes a duration.
    spot = client.post(f"{API}/places", json=event(name="Gyoza stand", category="food"), headers=headers)
    assert spot.status_code == 201, spot.text
    spot_id = spot.json()["place"]["id"]
    for patch in ({"category": "event"}, {"duration_days": 2}):
        assert client.patch(f"{API}/places/{spot_id}", json=patch, headers=headers).status_code == 422


def test_shops_post_events_too(client, make_merchant, db):
    shop_owner = make_merchant("Test cafe", HOME["lat"], HOME["lng"])
    headers = shop_owner["headers"]
    body = {"name": "Latte art night", "category": "event", "description": "Free tasting, 6-9 pm.",
            "duration_days": 2, **HOME}
    res = client.post(f"{API}/merchant/places", json=body, headers=headers)
    assert res.status_code == 201, res.text
    place = res.json()["place"]
    assert 1.99 < days_from_now(place["expires_at"]) <= 2.0
    shop = client.get(f"{API}/merchants/{place['merchant']['id']}", headers=headers).json()
    assert place["id"] in {p["id"] for p in shop["places"]}
    count = shop["merchant"]["place_count"]
    assert count == len(shop["places"])
    expire(db, place["id"])
    shop = client.get(f"{API}/merchants/{place['merchant']['id']}", headers=headers).json()
    assert place["id"] not in {p["id"] for p in shop["places"]}
    assert shop["merchant"]["place_count"] == count - 1 == len(shop["places"])


def test_an_ended_event_can_be_posted_again(client, member, db):
    place = add_event(client, member)
    again = client.post(f"{API}/places", json=event(), headers=member["headers"])
    assert again.status_code == 409  # still running: recommend it there instead
    assert again.headers["X-Existing-Place"] == place["id"]
    expire(db, place["id"])
    again = client.post(f"{API}/places", json=event(), headers=member["headers"])
    assert again.status_code == 201, again.text


def test_a_shop_itself_is_never_an_event(client, visitor):
    body = {"code": "x", "name": "Pop-up", "category": "event", "lat": 35.66, "lng": 139.66}
    assert client.post(f"{API}/merchant/join", json=body, headers=visitor).status_code == 422
