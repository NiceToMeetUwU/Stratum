"""discover feature: places, reviews, merchants, merchant dashboard (docs/API.md).

The seed holds only the curated places (local spots of the admin account, one local review
each; 18 of them are today's hidden gems). Every test makes the people, shops, places and
gems it checks: `shop` / `other_shop` (make_merchant), `ookayama_local` / `funabashi_local`
(make_user), `shop_place` (through the merchant API) and conftest's `make_place` (direct
insert, for chosen reviews and the hidden_gem flag).
"""
import math

import pytest

from backend.app.core import config
from backend.app.core.areas import KNOWN_AREAS
from backend.app.core.db import transaction
from backend.app.core.geo import haversine_m, offset_point
from backend.app.core.unlocks import approx_centre
from backend.app.features.discover import service
from backend.app.seed.curated import photo_credits, photo_url
from backend.app.seed.places import PLACES as CURATED_PLACES
from conftest import (
    API, ADMIN_ID, FUNABASHI, JIYUGAOKA, OOKAYAMA, VISITOR_ID, at, bearing, curated, moved_home,
)

PLACE_KEYS = {"id", "name", "category", "description", "lat", "lng", "area_label", "hidden_gem",
              "tags", "photo_url", "merchant", "added_by", "verified", "distance_m", "locked",
              "approx_radius_m", "review_summary", "expires_at", "created_at"}
SUMMARY_KEYS = {"count", "avg_rating", "local_count", "local_avg", "traveler_count", "traveler_avg"}
MERCHANT_KEYS = {"id", "owner_user_id", "name", "category", "description", "lat", "lng",
                 "address", "area_label", "place_count"}
REVIEW_KEYS = {"id", "place_id", "user", "rating", "body", "author_role", "created_at", "edited_at"}
USER_KEYS = {"id", "display_name", "avatar", "color", "account_type"}
CURATED_IDS = {row[0] for row in CURATED_PLACES}
LOCKED_DETAIL = "This hidden gem is still locked: get within 500 m to reveal it"
# A spot far from every curated place and known area (the Sahara): tests that list
# "everything near here" put their own places there.
NOWHERE = {"lat": 10.0, "lng": 10.0}
# A hidden gem's spot: 800 m east of the Ookayama preset.
GEM_SPOT = dict(zip(("lat", "lng"), offset_point(OOKAYAMA["lat"], OOKAYAMA["lng"], 800, math.pi / 2)))


@pytest.fixture(autouse=True)
def _forget_unlocks(request):
    """Permanent unlocks are stored per account. The accounts a test makes are deleted with
    their unlocks; the shared visitor's are cleared after every test that used the app
    database, so one test's walk never reveals a gem in another test. DB-free unit tests
    (no `client`) are left alone."""
    # Take the connection before the test: pytest 9 refuses to set up a fixture
    # during teardown.
    conn = request.getfixturevalue("db") if "client" in request.fixturenames else None
    yield
    if conn is not None:
        conn.rollback()
        conn.execute("DELETE FROM place_unlocks WHERE user_id = ?", (VISITOR_ID,))
        conn.commit()


# ---- people, shops and places -----------------------------------------------------------
@pytest.fixture
def ookayama_local(make_user):
    """A member living at the Ookayama preset: a local within 20 km (most of Tokyo)."""
    return make_user("Local", home=OOKAYAMA)


@pytest.fixture
def funabashi_local(make_user):
    """A member living in Funabashi, ~29 km from Ookayama: a traveler at Ookayama's places."""
    return make_user("Traveler", home=FUNABASHI)


@pytest.fixture
def shop(make_merchant):
    """A cafe at the Ookayama preset (merchant account + merchants row)."""
    return make_merchant("Test Coffee", OOKAYAMA["lat"], OOKAYAMA["lng"], category="cafe")


@pytest.fixture
def other_shop(make_merchant):
    """A second shop, in Funabashi."""
    return make_merchant("Other Shop", FUNABASHI["lat"], FUNABASHI["lng"], category="shop")


def test_the_two_homes_are_more_than_home_radius_apart():
    """The role tests rely on it: an Ookayama local is a traveler in Funabashi and back."""
    assert haversine_m(OOKAYAMA["lat"], OOKAYAMA["lng"], FUNABASHI["lat"], FUNABASHI["lng"]) > config.HOME_RADIUS_M + 5000


def place_body(**overrides):
    body = {
        "name": "Test corner shop", "category": "food", "description": "A local pick used by the tests",
        "lat": OOKAYAMA["lat"] + 0.001, "lng": OOKAYAMA["lng"], "tags": ["test"],
    }
    body.update(overrides)
    return body


@pytest.fixture
def shop_place(client, shop, db):
    """shop_place(gem=False, owner=shop, **fields) -> Place, created through POST
    /merchant/places (deleted with its shop after the test). Only the daily ranking makes
    hidden gems, so gem=True sets the flag in the database (as the ranking would) after the
    merchant created the place."""
    def _make(gem=False, owner=None, **fields):
        owner = owner or shop
        res = client.post(f"{API}/merchant/places", json=place_body(**fields), headers=owner["headers"])
        assert res.status_code == 201, res.text
        place = res.json()["place"]
        assert place["hidden_gem"] is False  # merchants cannot make gems
        if gem:
            with transaction(db):
                db.execute("UPDATE places SET hidden_gem = 1 WHERE id = ?", (place["id"],))
            place["hidden_gem"] = True
        return place
    return _make


def place_row(db, place_id):
    """The places row (id, lat, lng, name, merchant_id, category, created_at, ...) as a dict."""
    row = dict(db.execute("SELECT * FROM places WHERE id = ?", (place_id,)).fetchone())
    db.rollback()
    return row


@pytest.fixture
def make_gem(shop, make_place, make_user, db):
    """make_gem(lat=GEM_SPOT, lng=GEM_SPOT, merchant=shop) -> the places row of a new hidden gem
    of that shop, with one local and one traveler review."""
    reviewer = make_user("Reviewer")

    def _make(lat=GEM_SPOT["lat"], lng=GEM_SPOT["lng"], merchant=None):
        place_id = make_place(lat, lng, category="nature", name="Hidden test gem",
                              merchant_id=(merchant or shop)["merchant_id"], hidden_gem=True,
                              description="Only the people nearby know it",
                              reviews=[(reviewer["id"], 5, "local"), (ADMIN_ID, 4, "traveler")])
        return place_row(db, place_id)
    return _make


@pytest.fixture
def gem(make_gem):
    return make_gem()


@pytest.fixture
def far_centre_gem(make_gem, db):
    """A hidden gem whose approximate centre lies at least 150 m from its real spot, so its
    circle reaches beyond HIDDEN_GEM_REVEAL_RADIUS_M (the offset comes from the random id)."""
    for _ in range(40):
        row = make_gem()
        if haversine_m(*approx_centre(row), row["lat"], row["lng"]) >= 150:
            return row
        with transaction(db):
            db.execute("DELETE FROM places WHERE id = ?", (row["id"],))
    pytest.fail("no gem with a far approximate centre in 40 tries")


def todays_gems(db):
    """Ids of every hidden gem in the database: today's picks (stamps feature, ARCHITECTURE
    §1 "Hidden gems & stamps") plus the gems the running test made."""
    rows = db.execute("SELECT id FROM places WHERE hidden_gem = 1").fetchall()
    db.rollback()
    return {r["id"] for r in rows}


def a_curated_place_that_is_not_a_gem(db, near=None):
    """A curated place that is not one of today's gems (which ones are changes every day),
    the one nearest to `near` if given."""
    gems = todays_gems(db)
    ids = sorted(pid for pid in CURATED_IDS if pid not in gems)
    if near is not None:
        ids.sort(key=lambda pid: haversine_m(near["lat"], near["lng"], curated(pid)["lat"], curated(pid)["lng"]))
    return curated(ids[0])


def get_places(client, headers, **params):
    """GET /places as `headers` (sign-in required: tests pass `visitor` for "a viewer with
    nothing unlocked", or a test user's headers)."""
    res = client.get(f"{API}/places", params=params, headers=headers)
    assert res.status_code == 200, res.text
    return res.json()["places"]


def forget_my_unlocks(db, user_id=VISITOR_ID):
    """Drop user_id's permanent unlocks: the next request is judged by its position alone,
    as an anonymous one used to be (a signed-in reveal is remembered, ARCHITECTURE §1)."""
    with transaction(db):
        db.execute("DELETE FROM place_unlocks WHERE user_id = ?", (user_id,))


def post_review(client, headers, place_id, rating=5, body="Lovely spot", lat=None, lng=None):
    """POST a review. lat/lng are optional (and ignored by the server); sent only if given."""
    payload = {"rating": rating, "body": body}
    if lat is not None:
        payload["lat"] = lat
    if lng is not None:
        payload["lng"] = lng
    return client.post(f"{API}/places/{place_id}/reviews", json=payload, headers=headers)


def get_reviews(client, headers, place_id, **params):
    res = client.get(f"{API}/places/{place_id}/reviews", params=params, headers=headers)
    assert res.status_code == 200, res.text
    return res.json()["reviews"]


def viewer_role(client, place_id, headers, **params):
    res = client.get(f"{API}/places/{place_id}", params=params, headers=headers)
    assert res.status_code == 200, res.text
    return res.json()["viewer_role"]


@pytest.fixture
def reviewed_place(shop, make_place, make_user):
    """reviewed_place(ratings) -> id of a shop place near Ookayama (not a gem) with one review
    per (rating, role) pair, each by its own member."""
    def _make(ratings, lat=OOKAYAMA["lat"] + 0.002, lng=OOKAYAMA["lng"]):
        reviews = [(make_user(f"Reviewer {i}")["id"], rating, role, f"Review {i}")
                   for i, (rating, role) in enumerate(ratings)]
        return make_place(lat, lng, merchant_id=shop["merchant_id"], reviews=reviews)
    return _make


# ---- GET /places ---------------------------------------------------------------------
def test_list_all_places_without_location(client, visitor):
    places = get_places(client, visitor)
    ids = {p["id"] for p in places}
    assert CURATED_IDS <= ids
    assert all(p["distance_m"] is None for p in places)


def test_place_shape(client, visitor, shop, shop_place):
    place = shop_place(tags=["early morning", "free"])
    listed = next(p for p in get_places(client, visitor, **at(place)) if p["id"] == place["id"])
    assert set(listed) == PLACE_KEYS
    assert listed["locked"] is False and listed["approx_radius_m"] is None
    assert (listed["lat"], listed["lng"]) == (place["lat"], place["lng"]) == (OOKAYAMA["lat"] + 0.001, OOKAYAMA["lng"])
    assert set(listed["review_summary"]) == SUMMARY_KEYS
    assert listed["merchant"] == {"id": shop["merchant_id"], "name": "Test Coffee", "category": "cafe"}
    assert listed["added_by"] is None
    assert listed["verified"] is True  # a shop's place always is
    assert listed["hidden_gem"] is False
    assert listed["tags"] == ["early morning", "free"]
    assert listed["area_label"] == "Tokyo · Ookayama"
    assert listed["photo_url"] is None
    assert listed["expires_at"] is None
    assert listed["created_at"].endswith("Z")


def test_curated_places_are_verified_local_spots_of_the_admin(client, visitor, db):
    """Every curated place is a local spot (no merchant) with the admin's one local review,
    so it is verified wherever it is (the admin is a curator)."""
    places = {p["id"]: p for p in get_places(client, visitor) if p["id"] in CURATED_IDS}
    assert set(places) == CURATED_IDS
    for p in places.values():
        assert p["merchant"] is None and p["verified"] is True, p["id"]
        assert p["review_summary"]["count"] == p["review_summary"]["local_count"] == 1, p["id"]
        assert p["review_summary"]["avg_rating"] == curated(p["id"])["rating"], p["id"]
        if not p["locked"]:
            assert p["added_by"]["id"] == ADMIN_ID, p["id"]
            # A curated photo (web/assets/places, credited) or none.
            assert p["photo_url"] == (photo_url(p["id"]) if p["id"] in photo_credits() else None), p["id"]


def test_radius_filter_sorted_by_distance(client, visitor, make_place, shop):
    nearest = make_place(OOKAYAMA["lat"], OOKAYAMA["lng"], merchant_id=shop["merchant_id"])
    places = get_places(client, visitor, lat=OOKAYAMA["lat"], lng=OOKAYAMA["lng"], radius_m=8000)
    assert len(places) > 10, "expected curated places near Ookayama"
    distances = [p["distance_m"] for p in places]
    assert distances == sorted(distances)
    assert all(isinstance(d, int) and d <= 8000 for d in distances)
    assert places[0]["id"] == nearest and places[0]["distance_m"] == 0
    areas = {p["area_label"] for p in places}
    assert "Funabashi" not in areas and "Tokyo · Asakusa" not in areas
    for p in places:  # distance is the haversine distance (to the shown point), rounded
        assert p["distance_m"] == round(haversine_m(OOKAYAMA["lat"], OOKAYAMA["lng"], p["lat"], p["lng"]))


def test_default_radius_is_20000(client, visitor):
    assert service.DEFAULT_RADIUS_M == 20_000  # docs/API.md
    default = get_places(client, visitor, **at(OOKAYAMA))
    explicit = get_places(client, visitor, **at(OOKAYAMA), radius_m=20_000)
    assert [p["id"] for p in default] == [p["id"] for p in explicit]
    wider = get_places(client, visitor, **at(OOKAYAMA), radius_m=50_000)
    assert len(wider) > len(default)  # Funabashi's curated places (~29 km) are only in the wider list
    assert "Funabashi" in {p["area_label"] for p in wider} - {p["area_label"] for p in default}


def test_small_radius(client, visitor, make_place, shop):
    spot = NOWHERE
    near = {make_place(*offset_point(spot["lat"], spot["lng"], d, 1.0), merchant_id=shop["merchant_id"])
            for d in (50, 250)}
    far = make_place(*offset_point(spot["lat"], spot["lng"], 400, 1.0), merchant_id=shop["merchant_id"])
    places = get_places(client, visitor, **at(spot), radius_m=300)
    assert {p["id"] for p in places} == near and far not in near
    assert all(p["distance_m"] <= 300 for p in places)


def test_bbox_corner_is_excluded_by_haversine(client, visitor, make_place, shop):
    # ~800 m north and ~800 m east => ~1130 m away: inside the 1000 m bbox, outside the circle.
    base = NOWHERE
    corner = make_place(base["lat"] + 800 / 111320, base["lng"] + 800 / (111320 * 0.9848),
                        merchant_id=shop["merchant_id"])
    inside = get_places(client, visitor, lat=base["lat"], lng=base["lng"], radius_m=1000)
    assert corner not in {p["id"] for p in inside}
    wider = get_places(client, visitor, lat=base["lat"], lng=base["lng"], radius_m=1200)
    assert [p["id"] for p in wider] == [corner]
    assert 1100 < wider[0]["distance_m"] < 1160


def test_nowhere_returns_empty_list(client, visitor):
    assert get_places(client, visitor, lat=-45.0, lng=-120.0) == []


def test_category_filter(client, visitor, make_place, shop):
    food = get_places(client, visitor, category="food")
    assert food and all(p["category"] == "food" for p in food)
    mine = {make_place(NOWHERE["lat"], NOWHERE["lng"] + i * 0.001, category=category,
                       merchant_id=shop["merchant_id"]): category
            for i, category in enumerate(("food", "food", "cafe", "nature"))}
    near_food = get_places(client, visitor, **at(NOWHERE), category="food")
    assert {p["id"] for p in near_food} == {pid for pid, c in mine.items() if c == "food"}
    # empty category = no filter
    assert len(get_places(client, visitor, category="")) == len(get_places(client, visitor))


def test_hidden_gem_filter(client, visitor, db):
    gems = get_places(client, visitor, hidden_gem="true")
    others = get_places(client, visitor, hidden_gem="false")
    assert gems and all(p["hidden_gem"] for p in gems)
    assert others and not any(p["hidden_gem"] for p in others)
    assert len(gems) + len(others) == len(get_places(client, visitor))
    assert {p["id"] for p in gems} == todays_gems(db)


def test_combined_filters(client, visitor, make_place, shop):
    def place(i, category, hidden_gem):
        return make_place(NOWHERE["lat"] + i * 0.001, NOWHERE["lng"], category=category,
                          merchant_id=shop["merchant_id"], hidden_gem=hidden_gem)
    nature_gem = place(0, "nature", True)
    nature = place(1, "nature", False)
    food_gem = place(2, "food", True)
    places = get_places(client, visitor, **at(NOWHERE), category="nature", hidden_gem="true")
    assert [p["id"] for p in places] == [nature_gem]
    assert {p["id"] for p in get_places(client, visitor, **at(NOWHERE), category="nature")} == {nature_gem, nature}
    assert {p["id"] for p in get_places(client, visitor, **at(NOWHERE), hidden_gem="true")} == {nature_gem, food_gem}


@pytest.mark.parametrize("params,status", [
    ({"category": "museum"}, 422),
    ({"lat": 35.0}, 400),
    ({"lng": 135.0}, 400),
    ({"lat": 95, "lng": 0}, 422),
    ({"lat": 35, "lng": 200}, 422),
    ({"lat": 35, "lng": 135, "radius_m": 0}, 422),
    ({"lat": 35, "lng": 135, "radius_m": 10_000_000}, 422),
    ({"hidden_gem": "maybe"}, 422),
])
def test_list_places_validation(client, visitor, params, status):
    res = client.get(f"{API}/places", params=params, headers=visitor)
    assert res.status_code == status
    assert "detail" in res.json()


# ---- review summary (computed in SQL) ----------------------------------------------------
def _expected_summary(reviews):
    def avg(rs):
        return round(sum(r["rating"] for r in rs) / len(rs), 2) if rs else None
    local = [r for r in reviews if r["author_role"] == "local"]
    traveler = [r for r in reviews if r["author_role"] == "traveler"]
    return {"count": len(reviews), "avg_rating": avg(reviews),
            "local_count": len(local), "local_avg": avg(local),
            "traveler_count": len(traveler), "traveler_avg": avg(traveler)}


@pytest.mark.parametrize("ratings", [
    [(5, "local"), (4, "local"), (3, "traveler"), (5, "traveler")],
    [(2, "traveler")],
    [(5, "local"), (4, "local"), (4, "local")],
    [(1, "local"), (5, "traveler"), (4, "traveler"), (2, "traveler"), (3, "local")],
])
def test_review_summary_matches_reviews(client, visitor, reviewed_place, ratings):
    place_id = reviewed_place(ratings)
    place = client.get(f"{API}/places/{place_id}", headers=visitor).json()["place"]
    reviews = get_reviews(client, visitor, place_id)
    assert len(reviews) == len(ratings)
    assert place["review_summary"] == pytest.approx(_expected_summary(reviews))


def test_review_summary_local_vs_traveler_split(client, visitor, reviewed_place):
    place_id = reviewed_place([(5, "local"), (4, "local"), (5, "traveler"), (5, "traveler"), (4, "traveler")])
    summary = client.get(f"{API}/places/{place_id}", headers=visitor).json()["place"]["review_summary"]
    assert summary["local_count"] == 2 and summary["traveler_count"] == 3
    assert summary["local_count"] + summary["traveler_count"] == summary["count"]
    assert summary["local_avg"] == pytest.approx(4.5)
    assert summary["traveler_avg"] == pytest.approx(4.67)


def test_review_summary_empty(shop_place):
    place = shop_place()
    assert place["review_summary"] == {"count": 0, "avg_rating": None, "local_count": 0, "local_avg": None,
                                       "traveler_count": 0, "traveler_avg": None}


# ---- GET /places/{id} --------------------------------------------------------------------
def test_place_detail(client, visitor, shop, shop_place):
    place = shop_place()
    res = client.get(f"{API}/places/{place['id']}", params=at(JIYUGAOKA), headers=visitor)
    assert res.status_code == 200
    body = res.json()
    assert set(body) == {"place", "merchant", "viewer_role", "my_review"}
    assert body["viewer_role"] == "traveler"  # a member with no home and no footprints
    assert body["my_review"] is None
    assert set(body["place"]) == PLACE_KEYS
    assert body["place"]["hidden_gem"] is False and body["place"]["locked"] is False
    assert set(body["merchant"]) == MERCHANT_KEYS
    assert body["merchant"]["id"] == shop["merchant_id"]
    assert body["merchant"]["owner_user_id"] == shop["user"]["id"]
    assert body["merchant"]["area_label"] == "Tokyo · Ookayama"
    assert body["merchant"]["place_count"] == 1
    assert 1000 < body["place"]["distance_m"] < 2500  # Jiyugaoka is ~1.6 km west of Ookayama


def test_curated_place_detail_has_no_merchant(client, visitor, db):
    place = a_curated_place_that_is_not_a_gem(db)
    body = client.get(f"{API}/places/{place['id']}", headers=visitor).json()
    assert body["merchant"] is None and body["place"]["merchant"] is None
    assert body["place"]["added_by"]["id"] == ADMIN_ID
    assert body["place"]["name"] == place["name"] and body["place"]["description"] == ""


def test_place_detail_without_location_has_null_distance(client, visitor):
    assert client.get(f"{API}/places/plc_senzokuike_park", headers=visitor).json()["place"]["distance_m"] is None


def test_place_detail_errors(client, visitor):
    assert client.get(f"{API}/places/plc_nope", headers=visitor).status_code == 404
    assert client.get(f"{API}/places/plc_senzokuike_park", params={"lat": 35}, headers=visitor).status_code == 400


# ---- GET /places/{id}/reviews -------------------------------------------------------------
def test_reviews_shape_and_order(client, visitor, reviewed_place):
    place_id = reviewed_place([(5, "local"), (4, "traveler"), (3, "local"), (5, "traveler")])
    reviews = get_reviews(client, visitor, place_id)
    assert len(reviews) == 4
    assert set(reviews[0]) == REVIEW_KEYS
    assert set(reviews[0]["user"]) == USER_KEYS
    stamps = [r["created_at"] for r in reviews]
    assert stamps == sorted(stamps, reverse=True)
    assert all(r["place_id"] == place_id for r in reviews)


@pytest.mark.parametrize("role", ["local", "traveler"])
def test_reviews_role_filter(client, visitor, reviewed_place, role):
    place_id = reviewed_place([(5, "local"), (4, "traveler"), (3, "local"), (5, "traveler"), (2, "traveler")])
    all_reviews = get_reviews(client, visitor, place_id)
    filtered = get_reviews(client, visitor, place_id, role=role)
    assert filtered and all(r["author_role"] == role for r in filtered)
    assert [r["id"] for r in filtered] == [r["id"] for r in all_reviews if r["author_role"] == role]


def test_reviews_errors(client, visitor, shop_place):
    url = f"{API}/places/{shop_place()['id']}/reviews"
    assert client.get(url, params={"role": "merchant"}, headers=visitor).status_code == 422
    assert client.get(f"{API}/places/plc_nope/reviews", headers=visitor).status_code == 404
    assert client.get(url, params={"lat": 35.0}, headers=visitor).status_code == 400
    assert client.get(url, params={"lat": 95, "lng": 135}, headers=visitor).status_code == 422
    assert client.get(url, params={"lat": 35, "lng": 181}, headers=visitor).status_code == 422


def test_curated_reviews_are_local_wherever_the_place_is(client, visitor, db, auth):
    """The admin is a curator (ARCHITECTURE §1 "Curators"): its reviews are local ones even
    far beyond 20 km of its Ookayama home, and its viewer_role is local everywhere."""
    for near in (OOKAYAMA, FUNABASHI, {"lat": 34.6655, "lng": 135.5013}):  # Ookayama, Funabashi, Osaka
        place = a_curated_place_that_is_not_a_gem(db, near=near)
        reviews = get_reviews(client, visitor, place["id"])
        assert [(r["user"]["id"], r["author_role"]) for r in reviews] == [(ADMIN_ID, "local")]
        assert viewer_role(client, place["id"], auth(ADMIN_ID)) == "local"


def test_stored_reviews_are_from_members_only(db):
    rows = db.execute(
        "SELECT DISTINCT u.account_type, r.author_role FROM reviews r JOIN users u ON u.id = r.user_id"
    ).fetchall()
    db.rollback()
    assert {r[0] for r in rows} == {"member"}
    assert "merchant" not in {r[1] for r in rows}


# ---- POST /places/{id}/reviews --------------------------------------------------------------
def test_post_review_merchant_forbidden(client, shop):
    res = post_review(client, shop["headers"], "plc_senzokuike_park")
    assert res.status_code == 403
    assert "detail" in res.json()


def test_post_review_unknown_place(client, ookayama_local, shop):
    assert post_review(client, ookayama_local["headers"], "plc_nope").status_code == 404
    # The account check comes first: a merchant learns nothing about unknown ids.
    assert post_review(client, shop["headers"], "plc_nope").status_code == 403


@pytest.mark.parametrize("payload", [
    {"rating": 0, "body": "ok", "lat": 35, "lng": 135},
    {"rating": 6, "body": "ok", "lat": 35, "lng": 135},
    {"rating": 4.5, "body": "ok", "lat": 35, "lng": 135},
    {"rating": 5, "body": "x" * 1001, "lat": 35, "lng": 135},
    {"rating": 5, "body": "ok", "lat": 91, "lng": 135},
    {"rating": 5, "body": "ok", "lng": 181},
    {"body": "ok", "lat": 35, "lng": 135},
])
def test_post_review_validation(client, ookayama_local, payload):
    res = client.post(f"{API}/places/plc_senzokuike_park/reviews", json=payload, headers=ookayama_local["headers"])
    assert res.status_code == 422


@pytest.mark.parametrize("payload", [{"rating": 4}, {"rating": 4, "body": ""}, {"rating": 4, "body": "  \n "}])
def test_post_review_without_text(client, funabashi_local, shop_place, payload):
    place = shop_place()
    # A rating alone is a review; whitespace counts as no text.
    res = client.post(f"{API}/places/{place['id']}/reviews", json=payload, headers=funabashi_local["headers"])
    assert res.status_code == 201, res.text
    review = res.json()["review"]
    assert review["rating"] == 4 and review["body"] == ""


def test_post_review_local_snapshot(client, visitor, ookayama_local, reviewed_place):
    place_id = reviewed_place([(5, "local")])
    res = post_review(client, ookayama_local["headers"], place_id, rating=4,
                      body="  Today's grilled fish was Spanish mackerel  ")
    assert res.status_code == 201, res.text
    review = res.json()["review"]
    assert set(review) == REVIEW_KEYS
    assert review["id"].startswith("rev_")
    assert review["author_role"] == "local"
    assert review["body"] == "Today's grilled fish was Spanish mackerel"  # trimmed
    assert review["rating"] == 4
    assert review["user"]["id"] == ookayama_local["id"] and set(review["user"]) == USER_KEYS
    assert review["created_at"].endswith("Z")
    # newest first
    first = get_reviews(client, visitor, place_id)[0]
    assert first["id"] == review["id"]


def test_post_review_traveler_snapshot(client, funabashi_local, shop_place):
    res = post_review(client, funabashi_local["headers"], shop_place()["id"])
    assert res.status_code == 201
    assert res.json()["review"]["author_role"] == "traveler"


# ---- one review per person: 409, then edit (PATCH) ----------------------------------------
def test_a_second_review_is_refused_and_points_at_the_first(client, funabashi_local, ookayama_local, shop_place):
    place = shop_place()
    first = post_review(client, funabashi_local["headers"], place["id"], rating=3)
    assert first.status_code == 201, first.text
    review = first.json()["review"]
    assert review["edited_at"] is None
    again = post_review(client, funabashi_local["headers"], place["id"], rating=5, body="Once more")
    assert again.status_code == 409
    assert again.json()["detail"] == "You already reviewed this place: edit your review instead"
    assert again.headers["X-Existing-Review"] == review["id"]
    detail = client.get(f"{API}/places/{place['id']}", headers=funabashi_local["headers"]).json()
    assert detail["my_review"] == review
    others = client.get(f"{API}/places/{place['id']}", headers=ookayama_local["headers"]).json()
    assert others["my_review"] is None


def test_edit_your_review(client, funabashi_local, shop_place):
    place = shop_place()
    headers = funabashi_local["headers"]
    review = post_review(client, headers, place["id"], rating=3, body="Fine").json()["review"]
    url = f"{API}/places/{place['id']}/reviews/{review['id']}"
    res = client.patch(url, json={"rating": 5, "body": "  Better at sunrise  "}, headers=headers)
    assert res.status_code == 200, res.text
    edited = res.json()["review"]
    assert set(edited) == REVIEW_KEYS
    assert (edited["rating"], edited["body"], edited["author_role"]) == (5, "Better at sunrise", "traveler")
    assert edited["created_at"] == review["created_at"] and edited["edited_at"].endswith("Z")
    # The text can be removed (a rating alone is a review); nothing sent changes nothing.
    assert client.patch(url, json={"body": ""}, headers=headers).json()["review"]["body"] == ""
    assert client.patch(url, json={}, headers=headers).json()["review"]["rating"] == 5
    reviews = get_reviews(client, headers, place["id"])
    assert [r["id"] for r in reviews].count(review["id"]) == 1


@pytest.mark.parametrize("payload", [{"rating": 0}, {"rating": 6}, {"rating": None}, {"body": None},
                                     {"body": "x" * 1001}])
def test_edit_review_validation(client, funabashi_local, shop_place, payload):
    place = shop_place()
    review = post_review(client, funabashi_local["headers"], place["id"]).json()["review"]
    res = client.patch(f"{API}/places/{place['id']}/reviews/{review['id']}", json=payload,
                       headers=funabashi_local["headers"])
    assert res.status_code == 422


def test_only_the_author_edits_a_review(client, funabashi_local, ookayama_local, shop_place):
    place, other = shop_place(), shop_place(name="Another place")
    review = post_review(client, funabashi_local["headers"], place["id"]).json()["review"]
    url = f"{API}/places/{place['id']}/reviews/{review['id']}"
    assert client.patch(url, json={"rating": 1}, headers=ookayama_local["headers"]).status_code == 403
    assert client.patch(f"{API}/places/{other['id']}/reviews/{review['id']}", json={"rating": 1},
                        headers=funabashi_local["headers"]).status_code == 404  # not this place's review
    assert client.patch(f"{API}/places/{place['id']}/reviews/rev_nope", json={"rating": 1},
                        headers=funabashi_local["headers"]).status_code == 404


def test_post_review_without_location_is_accepted(client, ookayama_local, shop_place):
    place = shop_place()
    # lat/lng are optional: the role never depends on where the reviewer stands.
    res = client.post(f"{API}/places/{place['id']}/reviews", json={"rating": 4, "body": "Great records"},
                      headers=ookayama_local["headers"])
    assert res.status_code == 201, res.text
    assert res.json()["review"]["author_role"] == "local"


def test_post_review_body_location_is_ignored(client, ookayama_local, shop_place):
    # An Ookayama local reviewing an Ookayama place while standing in Funabashi is still
    # a local review (the body's lat/lng is accepted but ignored).
    res = post_review(client, ookayama_local["headers"], shop_place()["id"], **at(FUNABASHI))
    assert res.status_code == 201
    assert res.json()["review"]["author_role"] == "local"


def test_local_reviewing_a_home_place_from_far_away_is_local(client, funabashi_local, make_place, shop):
    place_id = make_place(FUNABASHI["lat"] + 0.002, FUNABASHI["lng"], merchant_id=shop["merchant_id"])
    # They live in Funabashi. Standing in Ookayama they are a traveler *there*, but their
    # review of a Funabashi place is a local review: the role is relative to the place.
    res = post_review(client, funabashi_local["headers"], place_id, **at(OOKAYAMA))
    assert res.status_code == 201, res.text
    assert res.json()["review"]["author_role"] == "local"


def test_local_reviewing_a_far_place_from_home_is_traveler(client, ookayama_local, make_place, shop):
    place_id = make_place(FUNABASHI["lat"] + 0.002, FUNABASHI["lng"], merchant_id=shop["merchant_id"])
    # Local at home in Ookayama, but that does not make them a Funabashi local.
    res = post_review(client, ookayama_local["headers"], place_id, **at(OOKAYAMA))
    assert res.status_code == 201
    assert res.json()["review"]["author_role"] == "traveler"


def test_place_beyond_home_radius_same_role_wherever_reviewer_stands(client, ookayama_local, make_place, shop, db):
    # A place 3 km beyond HOME_RADIUS_M north of their home: they are a traveler there,
    # whether they write the review at the place or from the sofa at home.
    lat = OOKAYAMA["lat"] + (config.HOME_RADIUS_M + 3000) / 111320
    place_id = make_place(lat, OOKAYAMA["lng"], merchant_id=shop["merchant_id"])
    distance = haversine_m(OOKAYAMA["lat"], OOKAYAMA["lng"], lat, OOKAYAMA["lng"])
    assert config.HOME_RADIUS_M < distance < config.HOME_RADIUS_M + 3100
    roles = set()
    for pos in ({"lat": lat, "lng": OOKAYAMA["lng"]}, at(OOKAYAMA)):
        res = post_review(client, ookayama_local["headers"], place_id, **pos)
        assert res.status_code == 201, res.text
        roles.add(res.json()["review"]["author_role"])
        with transaction(db):  # one review per person: clear it before posting from the next spot
            db.execute("DELETE FROM reviews WHERE id = ?", (res.json()["review"]["id"],))
    assert roles == {"traveler"}
    assert viewer_role(client, place_id, ookayama_local["headers"]) == "traveler"


# ---- viewer_role on GET /places/{id} ------------------------------------------------------
def test_viewer_role_without_home_is_traveler(client, visitor):
    # Sign-in is required: an anonymous request gets no viewer_role, it gets 401. A member
    # with no home and no footprints is a traveler everywhere (role rule 4).
    assert client.get(f"{API}/places/plc_senzokuike_park").status_code == 401
    assert viewer_role(client, "plc_senzokuike_park", visitor) == "traveler"


@pytest.mark.parametrize("who,where,expected", [
    ("ookayama_local", OOKAYAMA, "local"),       # Ookayama local, Ookayama place
    ("ookayama_local", FUNABASHI, "traveler"),   # Ookayama local, Funabashi place
    ("funabashi_local", OOKAYAMA, "traveler"),   # Funabashi local, Ookayama place
    ("funabashi_local", FUNABASHI, "local"),     # Funabashi local, Funabashi place
    ("curator", FUNABASHI, "local"),             # a curator (no home) is local everywhere
    ("shop", OOKAYAMA, "merchant"),
    ("shop", FUNABASHI, "merchant"),
])
def test_viewer_role_for_members_and_merchants(client, request, make_user, make_place, other_shop,
                                               who, where, expected):
    viewer = make_user("Curator", curator=True) if who == "curator" else request.getfixturevalue(who)
    place_id = make_place(where["lat"] + 0.002, where["lng"], merchant_id=other_shop["merchant_id"])
    assert viewer_role(client, place_id, viewer["headers"]) == expected


def test_viewer_role_ignores_viewer_position(client, ookayama_local, shop_place):
    place = shop_place()
    far = viewer_role(client, place["id"], ookayama_local["headers"], **at(FUNABASHI))
    near = viewer_role(client, place["id"], ookayama_local["headers"], **at(OOKAYAMA))
    assert far == near == "local"


def test_viewer_role_matches_posted_author_role(client, ookayama_local, funabashi_local, make_user, shop_place):
    place = shop_place()
    for person in (ookayama_local, funabashi_local, make_user("No home")):
        expected = viewer_role(client, place["id"], person["headers"])
        res = post_review(client, person["headers"], place["id"])
        assert res.status_code == 201
        assert res.json()["review"]["author_role"] == expected, person["display_name"]


def test_viewer_role_with_invalid_token_is_refused(client):
    res = client.get(f"{API}/places/plc_senzokuike_park", headers={"Authorization": "Bearer nope"})
    assert res.status_code == 401


def test_post_review_frequent_place_is_local(client, funabashi_local, add_trip, shop_place):
    """A Funabashi member with footprints on 4 distinct days near Ookayama -> local there (reason=frequent)."""
    place = shop_place()
    add_trip(funabashi_local["id"], place["lat"], place["lng"], [f"2024-04-0{d}T03:00:00Z" for d in (1, 2, 3, 4)])
    assert viewer_role(client, place["id"], funabashi_local["headers"]) == "local"
    # Posted from their Funabashi home: still local, the place is in an area they frequent.
    res = post_review(client, funabashi_local["headers"], place["id"], **at(FUNABASHI))
    assert res.status_code == 201
    assert res.json()["review"]["author_role"] == "local"


def test_post_review_updates_summary(client, visitor, ookayama_local, funabashi_local, make_user, shop_place):
    # Near Ookayama: two locals there, one Funabashi traveler.
    place = shop_place()
    second_local = make_user("Neighbour", home=JIYUGAOKA)
    for person, rating in ((ookayama_local, 5), (second_local, 4), (funabashi_local, 2)):
        res = post_review(client, person["headers"], place["id"], rating=rating)
        assert res.status_code == 201
    summary = client.get(f"{API}/places/{place['id']}", headers=visitor).json()["place"]["review_summary"]
    assert summary == {"count": 3, "avg_rating": 3.67, "local_count": 2, "local_avg": 4.5,
                       "traveler_count": 1, "traveler_avg": 2.0}


def test_review_snapshot_does_not_change_when_user_moves(client, visitor, ookayama_local, db, shop_place):
    place = shop_place()
    res = post_review(client, ookayama_local["headers"], place["id"])
    review_id = res.json()["review"]["id"]
    with moved_home(db, ookayama_local["id"], 0, 0):
        reviews = get_reviews(client, visitor, place["id"])
        assert next(r for r in reviews if r["id"] == review_id)["author_role"] == "local"


# ---- GET /merchants/{id} -----------------------------------------------------------------
def test_public_merchant(client, visitor, shop, shop_place):
    regular = shop_place(name="Regular corner")
    gem = shop_place(name="Hidden corner", gem=True)
    res = client.get(f"{API}/merchants/{shop['merchant_id']}", headers=visitor)
    assert res.status_code == 200
    body = res.json()
    assert set(body) == {"merchant", "places"}
    merchant = body["merchant"]
    assert set(merchant) == MERCHANT_KEYS
    assert merchant["name"] == "Test Coffee" and merchant["category"] == "cafe"
    assert merchant["owner_user_id"] == shop["user"]["id"]
    assert merchant["area_label"] == "Tokyo · Ookayama"
    assert merchant["place_count"] == len(body["places"]) == 2
    assert {p["id"] for p in body["places"]} == {regular["id"], gem["id"]}
    assert all(set(p) == PLACE_KEYS and p["distance_m"] is None for p in body["places"])
    # A viewer with nothing unlocked and no position: hidden gems are locked, regular places are not.
    for p in body["places"]:
        assert p["locked"] is p["hidden_gem"], p["id"]
        if not p["locked"]:
            assert p["merchant"]["id"] == shop["merchant_id"]


def test_public_merchant_404(client, visitor):
    assert client.get(f"{API}/merchants/m_nope", headers=visitor).status_code == 404


# ---- GET /merchant/me ----------------------------------------------------------------------
def test_merchant_me(client, shop, shop_place):
    mine = {shop_place()["id"], shop_place(name="Second place")["id"]}
    res = client.get(f"{API}/merchant/me", headers=shop["headers"])
    assert res.status_code == 200
    body = res.json()
    assert body["merchant"]["id"] == shop["merchant_id"]
    assert body["merchant"]["owner_user_id"] == shop["user"]["id"]
    assert {p["id"] for p in body["places"]} == mine


def test_merchant_me_is_for_merchants_only(client, ookayama_local):
    assert client.get(f"{API}/merchant/me", headers=ookayama_local["headers"]).status_code == 403


# ---- POST /merchant/places --------------------------------------------------------------------
def test_create_place(client, visitor, shop, shop_place):
    before = client.get(f"{API}/merchant/me", headers=shop["headers"]).json()["merchant"]["place_count"]
    place = shop_place(name="  Riverside coffee cart  ", category="cafe",
                       tags=[" breakfast ", "breakfast", "", "takeaway"])
    assert set(place) == PLACE_KEYS
    assert place["id"].startswith("plc_")
    assert place["name"] == "Riverside coffee cart"
    assert place["category"] == "cafe"
    assert place["tags"] == ["breakfast", "takeaway"]
    assert place["hidden_gem"] is False
    assert place["area_label"] == "Tokyo · Ookayama"
    assert place["merchant"]["id"] == shop["merchant_id"]
    assert place["distance_m"] is None
    assert place["created_at"].endswith("Z")
    after = client.get(f"{API}/merchant/me", headers=shop["headers"]).json()
    assert after["merchant"]["place_count"] == before + 1
    assert after["places"][0]["id"] == place["id"]  # newest first
    nearby = get_places(client, visitor, **at(OOKAYAMA), radius_m=500)
    assert place["id"] in {p["id"] for p in nearby}


def test_create_place_defaults(client, other_shop):
    body = {"name": "Bare minimum", "category": "other", "description": "Only the required fields",
            "lat": 34.0, "lng": 133.0}
    res = client.post(f"{API}/merchant/places", json=body, headers=other_shop["headers"])
    assert res.status_code == 201
    place = res.json()["place"]  # deleted with the shop
    assert place["hidden_gem"] is False and place["tags"] == []
    assert place["area_label"] == "34.000, 133.000"  # fallback label outside known areas


def test_merchants_cannot_set_hidden_gem(client, shop, shop_place):
    """Only the daily ranking makes hidden gems (ARCHITECTURE §1 "Hidden gems & stamps"):
    hidden_gem in a merchant's create or edit is ignored (an older client may still send
    it), never stored and never a 422."""
    place = shop_place(hidden_gem=True)
    assert place["hidden_gem"] is False
    url = f"{API}/merchant/places/{place['id']}"
    res = client.patch(url, json={"hidden_gem": True, "name": "Still not a gem"}, headers=shop["headers"])
    assert res.status_code == 200, res.text
    assert res.json()["place"]["hidden_gem"] is False and res.json()["place"]["name"] == "Still not a gem"
    gem = shop_place(gem=True)  # today's pick, as far as this test is concerned
    for value in (False, None, "sometimes"):
        res = client.patch(f"{API}/merchant/places/{gem['id']}", json={"hidden_gem": value}, headers=shop["headers"])
        assert res.status_code == 200, res.text
        assert res.json()["place"]["hidden_gem"] is True


@pytest.mark.parametrize("overrides", [
    {"category": "museum"},
    {"name": ""},
    {"name": "   "},
    {"name": "n" * 81},
    {"description": ""},
    {"description": "d" * 2001},
    {"lat": 100},
    {"lng": -181},
    {"tags": ["t%d" % i for i in range(11)]},
    {"tags": ["toolong" * 4]},
    {"tags": "a,b"},
])
def test_create_place_validation(client, shop, overrides):
    res = client.post(f"{API}/merchant/places", json=place_body(**overrides), headers=shop["headers"])
    assert res.status_code == 422


def test_create_place_missing_fields(client, shop):
    for field in ("name", "category", "description", "lat", "lng"):
        body = place_body()
        del body[field]
        res = client.post(f"{API}/merchant/places", json=body, headers=shop["headers"])
        assert res.status_code == 422, field


# ---- PATCH /merchant/places/{id} ---------------------------------------------------------------
def test_patch_place_partial(client, shop, shop_place):
    place = shop_place()
    res = client.patch(f"{API}/merchant/places/{place['id']}", json={"name": "A better name"}, headers=shop["headers"])
    assert res.status_code == 200, res.text
    updated = res.json()["place"]
    assert set(res.json()) == {"place"}
    assert updated["name"] == "A better name"
    for key in ("category", "description", "lat", "lng", "tags", "hidden_gem", "area_label", "created_at"):
        assert updated[key] == place[key], key


def test_patch_place_all_fields_and_relocation(client, shop, shop_place):
    place = shop_place()
    changes = {"category": "nightlife", "description": "A new insider tip",
               "tags": ["evening", "evening", " sake "], **at(FUNABASHI)}
    res = client.patch(f"{API}/merchant/places/{place['id']}", json=changes, headers=shop["headers"])
    updated = res.json()["place"]
    assert updated["category"] == "nightlife"
    assert updated["description"] == "A new insider tip"
    assert updated["tags"] == ["evening", "sake"]
    assert updated["area_label"] == "Funabashi"  # recomputed from the new location


def test_patch_only_lat_recomputes_area_label(client, shop, shop_place):
    place = shop_place(**NOWHERE)
    res = client.patch(f"{API}/merchant/places/{place['id']}", json={"lat": 11.0}, headers=shop["headers"])
    updated = res.json()["place"]
    assert updated["lat"] == 11.0 and updated["lng"] == 10.0
    assert updated["area_label"] == "11.000, 10.000"


def test_patch_empty_body_is_noop(client, shop, shop_place):
    place = shop_place(gem=True)
    res = client.patch(f"{API}/merchant/places/{place['id']}", json={}, headers=shop["headers"])
    assert res.status_code == 200
    assert res.json()["place"] == place


def test_patch_place_permissions(client, shop, other_shop, ookayama_local, shop_place):
    place = shop_place()
    url = f"{API}/merchant/places/{place['id']}"
    assert client.patch(url, json={"name": "x"}, headers=ookayama_local["headers"]).status_code == 403
    assert client.patch(url, json={"name": "x"}, headers=other_shop["headers"]).status_code == 403
    theirs = shop_place(owner=other_shop)
    assert client.patch(f"{API}/merchant/places/{theirs['id']}", json={"name": "x"},
                        headers=shop["headers"]).status_code == 403
    # A local spot (a curated place) belongs to no shop: not yours either.
    assert client.patch(f"{API}/merchant/places/plc_senzokuike_park", json={"name": "x"},
                        headers=shop["headers"]).status_code == 403
    assert client.patch(f"{API}/merchant/places/plc_nope", json={"name": "x"},
                        headers=shop["headers"]).status_code == 404


@pytest.mark.parametrize("payload", [
    {"name": None}, {"category": None}, {"tags": None},
    {"category": "museum"}, {"name": "  "}, {"lat": 91}, {"tags": ["x"] * 3 + ["y%d" % i for i in range(10)]},
])
def test_patch_place_validation(client, shop, shop_place, payload):
    place = shop_place()
    res = client.patch(f"{API}/merchant/places/{place['id']}", json=payload, headers=shop["headers"])
    assert res.status_code == 422


# ---- DELETE /merchant/places/{id} -----------------------------------------------------------------
def test_delete_place_removes_reviews(client, visitor, db, shop, other_shop, ookayama_local, funabashi_local,
                                      shop_place):
    place = shop_place(gem=True)
    res = post_review(client, funabashi_local["headers"], place["id"])  # reviewing a gem is not gated
    review_id = res.json()["review"]["id"]
    url = f"{API}/merchant/places/{place['id']}"

    assert client.delete(url, headers=ookayama_local["headers"]).status_code == 403
    assert client.delete(url, headers=other_shop["headers"]).status_code == 403

    res = client.delete(url, headers=shop["headers"])
    assert res.status_code == 200
    assert res.json() == {"ok": True}
    assert client.get(f"{API}/places/{place['id']}", headers=visitor).status_code == 404
    assert db.execute("SELECT COUNT(*) FROM reviews WHERE id = ?", (review_id,)).fetchone()[0] == 0
    db.rollback()
    assert client.delete(url, headers=shop["headers"]).status_code == 404


# ---- unlock on site: hidden gems (ARCHITECTURE §1) ------------------------------------------------
LOCKED_NULLS = {"name": None, "description": None, "tags": [], "photo_url": None, "merchant": None,
                "added_by": None}


def approx_of(row):
    """The approximate centre a locked gem (a places row) is shown at."""
    return approx_centre(row)


def bearing_from_spot_to_centre(row):
    """Compass bearing (radians) from a gem's real spot to its approximate centre."""
    return bearing(row["lat"], row["lng"], *approx_of(row))


def behind_spot(row, dist_m):
    """A point dist_m from a gem's real spot, on the far side from its approximate centre."""
    return offset_point(row["lat"], row["lng"], dist_m, bearing_from_spot_to_centre(row) + math.pi)


def beyond_centre(row, dist_m):
    """A point dist_m from the approximate centre, on the side away from the real spot."""
    a_lat, a_lng = approx_of(row)
    return offset_point(a_lat, a_lng, dist_m, bearing_from_spot_to_centre(row))


def review_count(db, place_id):
    n = db.execute("SELECT COUNT(*) AS n FROM reviews WHERE place_id = ?", (place_id,)).fetchone()["n"]
    db.rollback()
    return n


def assert_locked(place, row, db):
    assert set(place) == PLACE_KEYS
    assert place["locked"] is True and place["approx_radius_m"] == config.APPROX_RADIUS_M == 400
    assert {k: place[k] for k in LOCKED_NULLS} == LOCKED_NULLS
    # Kept: id, category, area, hidden_gem, verified, rating summary, created_at.
    assert place["id"] == row["id"] and place["category"] == row["category"]
    assert place["hidden_gem"] is True and place["area_label"] == row["area_label"]
    assert place["verified"] is True
    assert place["review_summary"]["count"] == review_count(db, row["id"])
    assert place["created_at"] == row["created_at"]
    assert (place["lat"], place["lng"]) == pytest.approx(approx_of(row))


def assert_revealed(place, row):
    assert place["locked"] is False and place["approx_radius_m"] is None
    assert place["name"] == row["name"] and place["description"] == row["description"]
    assert (place["merchant"] or {}).get("id") == row["merchant_id"]
    assert (place["lat"], place["lng"]) == (row["lat"], row["lng"])


def test_regular_places_are_never_locked(client, visitor):
    for p in get_places(client, visitor, hidden_gem="false"):
        assert p["locked"] is False and p["approx_radius_m"] is None and p["name"]


def test_todays_curated_gems_are_locked_without_position(client, visitor, db):
    gems = todays_gems(db) & CURATED_IDS
    assert gems, "the seed ranks today's gems from the curated places"
    listed = {p["id"]: p for p in get_places(client, visitor)}
    for place_id in gems:
        assert_locked(listed[place_id], place_row(db, place_id), db)


def test_hidden_gem_locked_without_position(client, visitor, gem, db):
    place = next(p for p in get_places(client, visitor) if p["id"] == gem["id"])
    assert_locked(place, gem, db)
    assert place["distance_m"] is None
    body = client.get(f"{API}/places/{gem['id']}", headers=visitor).json()
    assert_locked(body["place"], gem, db)
    assert body["merchant"] is None and body["my_review"] is None


def test_hidden_gem_locked_from_afar(client, visitor, gem, db):
    # 600 m from the gem, on the far side from the approximate centre: outside
    # both the 500 m reveal radius and the 400 m circle (whatever the offset is).
    lat, lng = behind_spot(gem, 600)
    assert haversine_m(lat, lng, *approx_of(gem)) > config.APPROX_RADIUS_M
    body = client.get(f"{API}/places/{gem['id']}", params={"lat": lat, "lng": lng}, headers=visitor).json()
    place = body["place"]
    assert_locked(place, gem, db)
    assert body["merchant"] is None
    # distance_m is measured to the approximate centre, not to the real spot.
    assert place["distance_m"] == round(haversine_m(lat, lng, *approx_of(gem)))
    listed = next(p for p in get_places(client, visitor, lat=lat, lng=lng) if p["id"] == gem["id"])
    assert listed == place


def test_hidden_gem_revealed_within_500_m(client, visitor, gem, shop, db):
    lat, lng = offset_point(gem["lat"], gem["lng"], 450, 1.0)
    body = client.get(f"{API}/places/{gem['id']}", params={"lat": lat, "lng": lng}, headers=visitor).json()
    assert_revealed(body["place"], gem)
    assert body["place"]["distance_m"] == round(haversine_m(lat, lng, gem["lat"], gem["lng"]))
    assert body["merchant"]["id"] == shop["merchant_id"]
    forget_my_unlocks(db)  # the list must reveal it by position, not by the stored unlock
    listed = next(p for p in get_places(client, visitor, lat=lat, lng=lng) if p["id"] == gem["id"])
    assert_revealed(listed, gem)


def test_hidden_gem_revealed_anywhere_inside_its_circle(client, visitor, db, far_centre_gem):
    """Walking into the drawn circle reveals the gem, even where the circle reaches
    beyond HIDDEN_GEM_REVEAL_RADIUS_M of the real spot (ARCHITECTURE §1)."""
    gem = far_centre_gem
    lat, lng = beyond_centre(gem, config.APPROX_RADIUS_M - 10)  # just inside the circle
    assert haversine_m(lat, lng, gem["lat"], gem["lng"]) > config.HIDDEN_GEM_REVEAL_RADIUS_M
    body = client.get(f"{API}/places/{gem['id']}", params={"lat": lat, "lng": lng}, headers=visitor).json()
    assert_revealed(body["place"], gem)
    forget_my_unlocks(db)  # each endpoint must reveal it by position, not by the stored unlock
    listed = next(p for p in get_places(client, visitor, lat=lat, lng=lng) if p["id"] == gem["id"])
    assert_revealed(listed, gem)
    forget_my_unlocks(db)
    assert client.get(f"{API}/places/{gem['id']}/reviews", params={"lat": lat, "lng": lng},
                      headers=visitor).status_code == 200


def test_hidden_gem_just_outside_its_circle_and_beyond_500_m_stays_locked(client, visitor, db, far_centre_gem):
    gem = far_centre_gem
    lat, lng = beyond_centre(gem, config.APPROX_RADIUS_M + 10)  # just outside the circle
    assert haversine_m(lat, lng, gem["lat"], gem["lng"]) > config.HIDDEN_GEM_REVEAL_RADIUS_M
    body = client.get(f"{API}/places/{gem['id']}", params={"lat": lat, "lng": lng}, headers=visitor).json()
    assert_locked(body["place"], gem, db)
    res = client.get(f"{API}/places/{gem['id']}/reviews", params={"lat": lat, "lng": lng}, headers=visitor)
    assert res.status_code == 403 and res.json()["detail"] == LOCKED_DETAIL


def _gem_row(place_id="plc_unit_gem", lat=35.0, lng=135.0):
    return {"id": place_id, "lat": lat, "lng": lng, "hidden_gem": 1, "merchant_id": "m_unit"}


def test_is_revealed_inside_circle_beyond_reveal_radius():
    """Unit test (no database): the circle check in service.is_revealed."""
    row = _gem_row()
    a_lat, a_lng = service.approx_centre(row)
    away = bearing(row["lat"], row["lng"], a_lat, a_lng)  # from the spot through the centre
    offset = haversine_m(a_lat, a_lng, row["lat"], row["lng"])
    inside = offset_point(a_lat, a_lng, config.APPROX_RADIUS_M - 5, away)
    outside = offset_point(a_lat, a_lng, config.APPROX_RADIUS_M + 5, away)
    assert haversine_m(*outside, row["lat"], row["lng"]) > config.HIDDEN_GEM_REVEAL_RADIUS_M
    assert service.is_revealed(row, *inside) is True
    assert service.is_revealed(row, *outside) is False
    if offset + config.APPROX_RADIUS_M - 5 > config.HIDDEN_GEM_REVEAL_RADIUS_M:
        assert haversine_m(*inside, row["lat"], row["lng"]) > config.HIDDEN_GEM_REVEAL_RADIUS_M


def test_is_revealed_keeps_the_other_rules():
    """Unit test (no database): reveal radius, owner bypass and no-position stay as before."""
    row = _gem_row()
    near = offset_point(row["lat"], row["lng"], config.HIDDEN_GEM_REVEAL_RADIUS_M - 5, 1.0)
    far = offset_point(row["lat"], row["lng"], 2000, 1.0)
    assert service.is_revealed(row, *near) is True
    assert service.is_revealed(row, *far) is False
    assert service.is_revealed(row, *far, viewer_merchant_id="m_unit") is True
    assert service.is_revealed(row, None, None) is False
    assert service.is_revealed(dict(row, hidden_gem=0), *far) is True


def test_unlocked_gem_stays_revealed_for_that_account_only(client, visitor, make_user, gem, shop, db):
    """Permanent unlocks: once revealed on site, a gem stays revealed for that account from anywhere."""
    walker, other = make_user("Walker")["headers"], make_user("Friend")["headers"]
    far = at(FUNABASHI)  # ~29 km from the gem
    url = f"{API}/places/{gem['id']}"
    assert client.get(url, params=far, headers=walker).json()["place"]["locked"] is True
    assert client.get(url, params=at(gem), headers=walker).json()["place"]["locked"] is False  # on site
    # From afar, and with no position at all: still revealed for the walker...
    assert_revealed(client.get(url, params=far, headers=walker).json()["place"], gem)
    assert_revealed(client.get(url, headers=walker).json()["place"], gem)
    assert client.get(f"{url}/reviews", params=far, headers=walker).status_code == 200
    listed = {p["id"]: p for p in get_places(client, walker)}
    assert_revealed(listed[gem["id"]], gem)
    merchant_page = {p["id"]: p for p in client.get(f"{API}/merchants/{shop['merchant_id']}",
                                                     headers=walker).json()["places"]}
    assert_revealed(merchant_page[gem["id"]], gem)
    # ...but not for anyone else.
    assert_locked(client.get(url, params=far, headers=other).json()["place"], gem, db)
    assert_locked(client.get(url, params=far, headers=visitor).json()["place"], gem, db)
    assert client.get(f"{url}/reviews", params=far, headers=other).status_code == 403


def test_unlock_is_recorded_once_from_any_read_endpoint(client, make_user, gem, db):
    walker = make_user("Walker")
    # The list endpoint records it too (not only the detail).
    get_places(client, walker["headers"], **at(gem))
    get_places(client, walker["headers"], **at(gem))  # again: still one row
    rows = db.execute("SELECT user_id, unlocked_at FROM place_unlocks WHERE place_id = ?", (gem["id"],)).fetchall()
    db.rollback()
    assert [r["user_id"] for r in rows] == [walker["id"]] and rows[0]["unlocked_at"].endswith("Z")


def test_anonymous_is_refused_and_owner_views_record_nothing(client, shop, gem, db):
    on_site = client.get(f"{API}/places/{gem['id']}", params=at(gem))  # anonymous
    assert on_site.status_code == 401
    client.get(f"{API}/places/{gem['id']}", params=at(gem), headers=shop["headers"])  # owner, always open
    assert db.execute("SELECT COUNT(*) FROM place_unlocks WHERE place_id = ?", (gem["id"],)).fetchone()[0] == 0
    db.rollback()


def test_merchant_on_site_of_a_local_spot_gem(client, other_shop, make_user, make_place, db):
    """A merchant viewer standing at a hidden gem that is a local spot (no shop: every curated
    gem is one) gets it revealed like anyone else, and the unlock is remembered."""
    adder = make_user("Adder", home=FUNABASHI)
    spot = offset_point(FUNABASHI["lat"], FUNABASHI["lng"], 300, 2.0)
    place_id = make_place(*spot, added_by=adder["id"], hidden_gem=True,
                          reviews=[(adder["id"], 5, "local")])
    res = client.get(f"{API}/places", params={"lat": spot[0], "lng": spot[1]}, headers=other_shop["headers"])
    assert res.status_code == 200, res.text
    place = next(p for p in res.json()["places"] if p["id"] == place_id)
    assert place["locked"] is False and place["merchant"] is None and place["added_by"]["id"] == adder["id"]
    rows = db.execute("SELECT user_id FROM place_unlocks WHERE place_id = ?", (place_id,)).fetchall()
    db.rollback()
    assert [r["user_id"] for r in rows] == [other_shop["user"]["id"]]


def test_is_revealed_honours_permanent_unlocks():
    """Unit test (no database): an unlocked id is revealed from anywhere, or with no position."""
    row = _gem_row()
    far = offset_point(row["lat"], row["lng"], 50_000, 0.5)
    assert service.is_revealed(row, *far) is False
    assert service.is_revealed(row, *far, unlocked=frozenset({row["id"]})) is True
    assert service.is_revealed(row, None, None, unlocked=frozenset({row["id"]})) is True
    assert service.is_revealed(row, *far, unlocked=frozenset({"plc_other"})) is False


def test_newly_unlocked_picks_first_time_position_reveals_only():
    """Unit test (no database): which revealed gems get stored."""
    def place(pid, gem=True, locked=False, merchant="m_x"):
        return {"id": pid, "hidden_gem": gem, "locked": locked, "merchant": None if locked else {"id": merchant}}
    places = [place("a"), place("b", locked=True), place("c", gem=False), place("d"), place("e", merchant="m_own")]
    assert service.newly_unlocked(places, frozenset({"d"}), viewer_merchant_id="m_own") == ["a"]
    assert service.newly_unlocked(places, frozenset()) == ["a", "d", "e"]


def test_approximate_centre_is_near_stable_and_not_exact(client, visitor, make_gem):
    for i in range(3):
        row = make_gem(*offset_point(GEM_SPOT["lat"], GEM_SPOT["lng"], 2000 * (i + 1), 0.0))
        first = client.get(f"{API}/places/{row['id']}", headers=visitor).json()["place"]
        second = next(p for p in get_places(client, visitor) if p["id"] == row["id"])
        assert first["locked"] is second["locked"] is True
        assert (first["lat"], first["lng"]) == (second["lat"], second["lng"])  # stable
        offset = haversine_m(first["lat"], first["lng"], row["lat"], row["lng"])
        assert 0.25 * 400 - 1 <= offset <= 0.75 * 400 + 1  # inside the circle, never the real spot


def test_small_radius_probe_uses_the_approximate_centre(client, visitor, gem):
    """A radius filter must not reveal the real spot: it checks the approximate centre."""
    a_lat, a_lng = approx_of(gem)
    # Stand 600 m from the real spot, on the far side from the approximate centre:
    # the real spot is then ~100-300 m closer than the centre.
    lat, lng = behind_spot(gem, 600)
    d_real = haversine_m(lat, lng, gem["lat"], gem["lng"])
    d_approx = haversine_m(lat, lng, a_lat, a_lng)
    assert d_real > config.HIDDEN_GEM_REVEAL_RADIUS_M and d_approx - d_real > 50

    between = (d_real + d_approx) / 2  # covers the real spot, not the centre
    probe = get_places(client, visitor, lat=lat, lng=lng, radius_m=between)
    assert gem["id"] not in {p["id"] for p in probe}

    wide = get_places(client, visitor, lat=lat, lng=lng, radius_m=d_approx + 5)
    found = next(p for p in wide if p["id"] == gem["id"])
    assert found["locked"] is True and found["distance_m"] == round(d_approx)
    distances = [p["distance_m"] for p in wide]
    assert distances == sorted(distances)  # nearest first, by the centre for locked gems


def test_locked_gem_far_outside_radius_is_not_returned(client, visitor, gem):
    # From Funabashi, a gem near Ookayama (~29 km away) is outside the 20 km default either way.
    ids = {p["id"] for p in get_places(client, visitor, **at(FUNABASHI))}
    assert ids and gem["id"] not in ids


def test_reviews_locked_403_and_near_200(client, visitor, gem, shop_place):
    url = f"{API}/places/{gem['id']}/reviews"
    res = client.get(url, headers=visitor)
    assert res.status_code == 403
    assert res.json()["detail"] == LOCKED_DETAIL
    assert client.get(url, params=at(FUNABASHI), headers=visitor).status_code == 403
    res = client.get(url, params=at(gem), headers=visitor)
    assert res.status_code == 200 and len(res.json()["reviews"]) == 2
    # Regular places are never gated.
    assert client.get(f"{API}/places/{shop_place()['id']}/reviews", headers=visitor).status_code == 200


def test_merchant_owner_sees_own_gem_from_afar(client, shop, other_shop, ookayama_local, make_gem, db):
    gem = make_gem()
    theirs = make_gem(*offset_point(GEM_SPOT["lat"], GEM_SPOT["lng"], 1500, 0.0), merchant=other_shop)
    body = client.get(f"{API}/places/{gem['id']}", params=at(FUNABASHI), headers=shop["headers"]).json()
    assert_revealed(body["place"], gem)
    assert body["merchant"]["id"] == shop["merchant_id"]
    assert client.get(f"{API}/places/{gem['id']}/reviews", headers=shop["headers"]).status_code == 200
    listed = {p["id"]: p for p in get_places(client, shop["headers"])}
    assert_revealed(listed[gem["id"]], gem)
    # Another merchant's gem stays locked for them, and a member gets no owner bypass.
    assert_locked(listed[theirs["id"]], theirs, db)
    assert client.get(f"{API}/places/{gem['id']}", headers=ookayama_local["headers"]).json()["place"]["locked"]
    # The merchant console is never gated.
    me = client.get(f"{API}/merchant/me", headers=shop["headers"]).json()
    assert me["places"] and all(p["locked"] is False and p["name"] for p in me["places"])


def test_created_gem_is_unlocked_for_owner_and_locked_for_others(client, visitor, shop, shop_place):
    place = shop_place(gem=True, **NOWHERE)
    assert place["locked"] is False and place["name"] == "Test corner shop"
    res = client.patch(f"{API}/merchant/places/{place['id']}", json={"name": "Renamed"}, headers=shop["headers"])
    assert res.json()["place"]["locked"] is False and res.json()["place"]["name"] == "Renamed"
    public = client.get(f"{API}/places/{place['id']}", headers=visitor).json()["place"]
    assert public["locked"] is True and public["name"] is None
    assert 99 <= haversine_m(public["lat"], public["lng"], NOWHERE["lat"], NOWHERE["lng"]) <= 301


def test_public_merchant_page_is_gated(client, visitor, shop, other_shop, gem, shop_place, db):
    regular = shop_place()
    url = f"{API}/merchants/{shop['merchant_id']}"
    away = {p["id"]: p for p in client.get(url, headers=visitor).json()["places"]}  # no position
    assert_locked(away[gem["id"]], gem, db)
    assert away[regular["id"]]["locked"] is False  # a regular place
    near = {p["id"]: p for p in client.get(url, params=at(gem), headers=visitor).json()["places"]}
    assert_revealed(near[gem["id"]], gem)
    assert near[gem["id"]]["distance_m"] == 0
    owner = client.get(url, headers=shop["headers"]).json()["places"]
    assert all(p["locked"] is False for p in owner)
    other = client.get(url, headers=other_shop["headers"]).json()["places"]
    assert any(p["locked"] for p in other)
    assert client.get(url, params={"lat": 34.4}, headers=visitor).status_code == 400
    assert client.get(url, params={"lat": 34.4, "lng": 200}, headers=visitor).status_code == 422


# ---- GET /places/areas ---------------------------------------------------------------
_KNOWN_LABELS = {a["label"] for a in KNOWN_AREAS}


def _areas(client, headers, **params):
    res = client.get(f"{API}/places/areas", params=params, headers=headers)
    assert res.status_code == 200, res.text
    return res.json()["areas"]


def _grouped(places):
    """What /places/areas must say about these places (as a viewer with nothing unlocked
    sees them): count and mean position per known area label, and per 0.1° cell (label
    None) for places outside every known area."""
    groups = {}
    for p in places:
        if p["area_label"] in _KNOWN_LABELS:
            key = p["area_label"]
        else:
            key = (math.floor(p["lat"] / service.AREA_CELL_DEG), math.floor(p["lng"] / service.AREA_CELL_DEG))
        g = groups.setdefault(key, [0, 0.0, 0.0])
        g[0] += 1
        g[1] += p["lat"]
        g[2] += p["lng"]
    return {key: (n, lat / n, lng / n) for key, (n, lat, lng) in groups.items()}


def _area_key(area):
    if area["label"] is not None:
        return area["label"]
    return (math.floor(area["lat"] / service.AREA_CELL_DEG), math.floor(area["lng"] / service.AREA_CELL_DEG))


@pytest.mark.parametrize("params", [{}, {"category": "food"}, {"hidden_gem": "true"}, {"hidden_gem": "false"}])
def test_areas_match_what_places_shows_a_viewer_with_nothing_unlocked(client, visitor, params):
    """Counts and points come only from positions GET /places shows a viewer who has
    unlocked nothing (a locked gem at its approximate centre), grouped by area label:
    nothing more is revealed."""
    expected = _grouped(get_places(client, visitor, **params))
    areas = _areas(client, visitor, **params)
    assert len(areas) == len(expected)
    for a in areas:
        n, lat, lng = expected[_area_key(a)]
        assert a["count"] == n
        assert (a["lat"], a["lng"]) == pytest.approx((lat, lng), abs=1e-5)
    counts = [a["count"] for a in areas]
    assert counts == sorted(counts, reverse=True)


def test_areas_never_use_a_locked_gems_real_spot(client, visitor, shop, make_place):
    # Far from every known area and curated place (central Nagano): its own cell, no label,
    # the locked position only.
    gem = make_place(36.2512, 137.9031, merchant_id=shop["merchant_id"], hidden_gem=True)
    area = next(a for a in _areas(client, visitor) if a["label"] is None and a["count"] == 1
                and abs(a["lat"] - 36.25) < 0.05 and abs(a["lng"] - 137.9) < 0.05)
    shown = next(p for p in get_places(client, visitor) if p["id"] == gem)
    assert shown["locked"] is True
    assert (area["lat"], area["lng"]) == pytest.approx((shown["lat"], shown["lng"]), abs=1e-5)
    assert (area["lat"], area["lng"]) != pytest.approx((36.2512, 137.9031), abs=1e-4)
    # Another account (even the owner) sees the same: the endpoint is viewer-independent.
    assert _areas(client, visitor) == _areas(client, shop["headers"])


def test_areas_validation(client, visitor):
    assert client.get(f"{API}/places/areas", params={"category": "nope"}, headers=visitor).status_code == 422
    assert client.get(f"{API}/places/areas", params={"hidden_gem": "maybe"}, headers=visitor).status_code == 422
    assert _areas(client, visitor, category="") == _areas(client, visitor)


class _Rows:
    """Stand-in connection for list_areas: execute() returns the given rows."""

    def __init__(self, rows):
        self.rows = rows
        self.sql = None

    def execute(self, sql, params=()):
        self.sql = (sql, list(params))
        return self.rows


def test_list_areas_groups_known_labels_and_cells_without_a_db():
    gem = {"id": "plc_unit_gem", "lat": 36.2512, "lng": 137.9531, "hidden_gem": 1, "area_label": "36.251, 137.953"}  # mid-cell: its centre stays in it
    rows = [
        {"id": "a", "lat": 35.7, "lng": 139.9, "hidden_gem": 0, "area_label": "Funabashi"},
        {"id": "b", "lat": 35.9, "lng": 140.3, "hidden_gem": 0, "area_label": "Funabashi"},
        {"id": "c", "lat": 36.2101, "lng": 137.9505, "hidden_gem": 0, "area_label": "36.210, 137.951"},
        gem,
        {"id": "d", "lat": 43.0, "lng": 141.0, "hidden_gem": 0, "area_label": "Not a known area"},
    ]
    conn = _Rows(rows)
    areas = service.list_areas(conn, category="food", hidden_gem=False)
    assert conn.sql[1][1:] == ["food", 0]  # first: now, for the "ended events" filter
    assert "expires_at" in conn.sql[0]
    assert areas[0] == {"label": "Funabashi", "lat": 35.8, "lng": 140.1, "count": 2}
    # Unknown labels never leak: c and the gem share a 0.1° cell, the gem at its approximate centre.
    g_lat, g_lng = approx_centre(gem)
    cell = next(a for a in areas if a["count"] == 2 and a["label"] is None)
    assert cell["lat"] == round((36.2101 + g_lat) / 2, 5) and cell["lng"] == round((137.9505 + g_lng) / 2, 5)
    assert [a["label"] for a in areas] == ["Funabashi", None, None]
    assert areas[2] == {"label": None, "lat": 43.0, "lng": 141.0, "count": 1}
