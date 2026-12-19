"""discover feature: places, reviews, merchants, merchant dashboard (docs/API.md)."""
import math

import pytest

from backend.app.core import config
from backend.app.core.areas import preset_by_id
from backend.app.core.db import get_conn, transaction
from backend.app.core.geo import approximate_point, haversine_m, offset_point
from backend.app.features.discover import seed as discover_seed
from backend.app.features.discover import service
from conftest import API, VISITOR_ID, bearing, moved_home

DEMACHI = preset_by_id("kyoto_demachi")
FUSHIMI = preset_by_id("kyoto_fushimi")
HOME = preset_by_id("home_shimokita")
ONOMICHI = preset_by_id("onomichi")

PLACE_KEYS = {"id", "name", "category", "description", "lat", "lng", "area_label", "hidden_gem",
              "tags", "photo_url", "merchant", "added_by", "verified", "distance_m", "locked",
              "approx_radius_m", "review_summary", "expires_at", "created_at"}
SUMMARY_KEYS = {"count", "avg_rating", "local_count", "local_avg", "traveler_count", "traveler_avg"}
MERCHANT_KEYS = {"id", "owner_user_id", "name", "category", "description", "lat", "lng",
                 "address", "area_label", "place_count"}
REVIEW_KEYS = {"id", "place_id", "user", "rating", "body", "author_role", "created_at", "edited_at"}
USER_KEYS = {"id", "display_name", "avatar", "color", "account_type"}
SEEDED_IDS = {p["id"] for p in discover_seed.PLACES}
SEEDED = {p["id"]: p for p in discover_seed.PLACES}
LOCKED_DETAIL = "This hidden gem is still locked: get within 500 m to reveal it"


@pytest.fixture(autouse=True)
def _forget_unlocks(request):
    """Permanent unlocks are stored per account; clear them after every test that used
    the app database, so one test's walk never reveals a gem in another test.
    DB-free unit tests (no `client`) are left alone."""
    # Take the connection before the test: pytest 9 refuses to set up a fixture
    # during teardown.
    conn = request.getfixturevalue("db") if "client" in request.fixturenames else None
    yield
    if conn is not None:
        conn.rollback()
        conn.execute("DELETE FROM place_unlocks")
        conn.commit()


def at(place_id):
    """Query params that put the viewer right at a seeded place (reveals a hidden gem)."""
    return {"lat": SEEDED[place_id]["lat"], "lng": SEEDED[place_id]["lng"]}


# ---- helpers / fixtures ------------------------------------------------------------
def forget_my_unlocks(db, user_id=VISITOR_ID):
    """Drop user_id's permanent unlocks: the next request is judged by its position alone,
    as an anonymous one used to be (a signed-in reveal is remembered, ARCHITECTURE §1)."""
    with transaction(db):
        db.execute("DELETE FROM place_unlocks WHERE user_id = ?", (user_id,))


def get_places(client, headers, **params):
    """GET /places as `headers` (sign-in required: tests pass `visitor` for "a viewer with
    nothing unlocked", or a seed user's auth)."""
    res = client.get(f"{API}/places", params=params, headers=headers)
    assert res.status_code == 200, res.text
    return res.json()["places"]


def place_body(**overrides):
    body = {
        "name": "Test corner shop", "category": "food", "description": "A local pick used by the tests",
        "lat": DEMACHI["lat"] + 0.001, "lng": DEMACHI["lng"], "tags": ["test"],
    }
    body.update(overrides)
    return body


def todays_gems(db):
    """Ids of today's hidden gems: the daily picks the session's ranking chose (stamps
    feature, ARCHITECTURE §1 "Hidden gems & stamps"), not the seed's own hidden_gem values."""
    rows = db.execute("SELECT id FROM places WHERE hidden_gem = 1").fetchall()
    db.rollback()
    return {r["id"] for r in rows}


@pytest.fixture
def make_place(client, auth, db):
    """make_place(owner='u_m_kamo', gem=True, **fields) -> Place; deleted after the test.
    Only the daily ranking makes hidden gems, so gem=True sets the flag in the database
    (as the ranking would) after the merchant created the place."""
    created = []

    def _make(owner="u_m_kamo", gem=True, **fields):
        res = client.post(f"{API}/merchant/places", json=place_body(**fields), headers=auth(owner))
        assert res.status_code == 201, res.text
        place = res.json()["place"]
        created.append(place["id"])
        assert place["hidden_gem"] is False  # merchants cannot make gems
        if gem:
            with transaction(db):
                db.execute("UPDATE places SET hidden_gem = 1 WHERE id = ?", (place["id"],))
            place["hidden_gem"] = True
        return place

    yield _make
    with transaction(db):  # services never commit
        for place_id in created:
            service.delete_place(db, place_id)


@pytest.fixture
def cleanup_reviews(db):
    """Collects review ids created through the API and deletes them afterwards."""
    ids = []
    yield ids
    with transaction(db):
        db.executemany("DELETE FROM reviews WHERE id = ?", [(i,) for i in ids])


@pytest.fixture
def free_slot(db):
    """free_slot(user_id, place_id): one review per person and place, so take that person's
    seeded review of the place out for this test; afterwards the test's own review there
    is deleted and the seeded one put back (same id and seq)."""
    saved = []

    def _free(user_id, place_id):
        rows = db.execute("SELECT * FROM reviews WHERE user_id = ? AND place_id = ?", (user_id, place_id)).fetchall()
        with transaction(db):
            db.execute("DELETE FROM reviews WHERE user_id = ? AND place_id = ?", (user_id, place_id))
        saved.append((user_id, place_id, [dict(r) for r in rows]))

    yield _free
    db.rollback()
    with transaction(db):
        for user_id, place_id, rows in saved:
            db.execute("DELETE FROM reviews WHERE user_id = ? AND place_id = ?", (user_id, place_id))
            for row in rows:
                cols = list(row)
                db.execute(f"INSERT INTO reviews ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                           [row[c] for c in cols])


def post_review(client, headers, place_id, rating=5, body="Lovely spot", lat=None, lng=None):
    """POST a review. lat/lng are optional (and ignored by the server); sent only if given."""
    payload = {"rating": rating, "body": body}
    if lat is not None:
        payload["lat"] = lat
    if lng is not None:
        payload["lng"] = lng
    return client.post(f"{API}/places/{place_id}/reviews", json=payload, headers=headers)


def get_reviews(client, headers, place_id, **params):
    """GET reviews standing at the (seeded) place, so hidden gems are revealed."""
    query = dict(at(place_id)) if place_id in SEEDED else {}
    query.update(params)
    res = client.get(f"{API}/places/{place_id}/reviews", params=query, headers=headers)
    assert res.status_code == 200, res.text
    return res.json()["reviews"]


def viewer_role(client, place_id, headers, **params):
    res = client.get(f"{API}/places/{place_id}", params=params, headers=headers)
    assert res.status_code == 200, res.text
    return res.json()["viewer_role"]


# ---- GET /places ---------------------------------------------------------------------
def test_list_all_places_without_location(client, visitor):
    places = get_places(client, visitor)
    ids = {p["id"] for p in places}
    assert SEEDED_IDS <= ids
    assert all(p["distance_m"] is None for p in places)


def test_place_shape(client, visitor, db):
    place = next(p for p in get_places(client, visitor, **at("plc_kamo_turtles")) if p["id"] == "plc_kamo_turtles")
    assert set(place) == PLACE_KEYS
    assert place["locked"] is False and place["approx_radius_m"] is None
    assert (place["lat"], place["lng"]) == (35.0297, 135.7723)
    assert set(place["review_summary"]) == SUMMARY_KEYS
    assert place["merchant"] == {"id": "m_kamo", "name": "Kamo Pour-Over Coffee", "category": "cafe"}
    assert place["verified"] is True  # a shop's place always is
    assert place["hidden_gem"] is ("plc_kamo_turtles" in todays_gems(db))
    assert isinstance(place["tags"], list) and "early morning" in place["tags"]
    assert place["area_label"] == "Kyoto · Demachiyanagi"
    assert place["photo_url"] == "/assets/places/plc_kamo_turtles.svg"  # every seeded place has one
    assert place["created_at"].endswith("Z")


def test_seed_covers_every_merchant_with_enough_places_and_reviews(client, visitor):
    per_merchant = {}
    for p in get_places(client, visitor):
        if p["id"] in SEEDED_IDS:
            per_merchant.setdefault(SEEDED[p["id"]]["merchant_id"], []).append(p)  # locked: merchant=null
            assert 2 <= p["review_summary"]["count"] <= 5, p["id"]
    assert set(per_merchant) == {"m_kamo", "m_nishijin", "m_onomichi", "m_shimokita", "m_fushimi"}
    near_fushimi = get_places(client, visitor, lat=FUSHIMI["lat"], lng=FUSHIMI["lng"], radius_m=1500)
    assert 8 <= len([p for p in near_fushimi if p["area_label"] == "Kyoto · Fushimi Inari"]) <= 15


def test_radius_filter_sorted_by_distance(client, visitor):
    places = get_places(client, visitor, lat=DEMACHI["lat"], lng=DEMACHI["lng"], radius_m=8000)
    assert places, "expected seeded places near Demachi"
    distances = [p["distance_m"] for p in places]
    assert distances == sorted(distances)
    assert all(isinstance(d, int) and d <= 8000 for d in distances)
    assert places[0]["id"] == "plc_kamo_turtles"
    areas = {p["area_label"] for p in places}
    assert "Onomichi" not in areas and "Tokyo · Shimokitazawa" not in areas
    for p in places:  # distance is the haversine distance, rounded
        assert p["distance_m"] == round(haversine_m(DEMACHI["lat"], DEMACHI["lng"], p["lat"], p["lng"]))


def test_default_radius_is_8000(client, visitor):
    default = get_places(client, visitor, lat=DEMACHI["lat"], lng=DEMACHI["lng"])
    explicit = get_places(client, visitor, lat=DEMACHI["lat"], lng=DEMACHI["lng"], radius_m=8000)
    assert [p["id"] for p in default] == [p["id"] for p in explicit]


def test_small_radius(client, visitor):
    places = get_places(client, visitor, lat=DEMACHI["lat"], lng=DEMACHI["lng"], radius_m=300)
    assert {p["id"] for p in places} >= {"plc_kamo_turtles", "plc_kamo_koharu"}
    assert all(p["distance_m"] <= 300 for p in places)


def test_bbox_corner_is_excluded_by_haversine(client, visitor, make_place):
    # ~800 m north and ~800 m east => ~1130 m away: inside the 1000 m bbox, outside the circle.
    base = {"lat": 10.0, "lng": 10.0}
    corner = make_place(lat=base["lat"] + 800 / 111320, lng=base["lng"] + 800 / (111320 * 0.9848),
                        gem=False)
    inside = get_places(client, visitor, lat=base["lat"], lng=base["lng"], radius_m=1000)
    assert corner["id"] not in {p["id"] for p in inside}
    wider = get_places(client, visitor, lat=base["lat"], lng=base["lng"], radius_m=1200)
    assert [p["id"] for p in wider] == [corner["id"]]
    assert 1100 < wider[0]["distance_m"] < 1160


def test_nowhere_returns_empty_list(client, visitor):
    assert get_places(client, visitor, lat=-45.0, lng=-120.0) == []


def test_category_filter(client, visitor):
    food = get_places(client, visitor, category="food")
    assert food and all(p["category"] == "food" for p in food)
    near_food = get_places(client, visitor, lat=HOME["lat"], lng=HOME["lng"], category="food")
    assert {p["id"] for p in near_food} == {"plc_shimo_kozo", "plc_shimo_hoshikuzu"}
    # empty category = no filter
    assert len(get_places(client, visitor, category="")) == len(get_places(client, visitor))


def test_hidden_gem_filter(client, visitor, db):
    gems = get_places(client, visitor, hidden_gem="true")
    others = get_places(client, visitor, hidden_gem="false")
    assert gems and all(p["hidden_gem"] for p in gems)
    assert others and not any(p["hidden_gem"] for p in others)
    assert len(gems) + len(others) == len(get_places(client, visitor))
    assert {p["id"] for p in gems} == todays_gems(db)


def test_combined_filters(client, visitor, db):
    places = get_places(client, visitor, lat=DEMACHI["lat"], lng=DEMACHI["lng"], category="nature", hidden_gem="true")
    assert places and all(p["category"] == "nature" and p["hidden_gem"] for p in places)
    assert {p["id"] for p in places} == {p["id"] for p in get_places(
        client, visitor, lat=DEMACHI["lat"], lng=DEMACHI["lng"], category="nature")} & todays_gems(db)
    assert "plc_kamo_tadasu" not in todays_gems(db)  # nature, ranked below the turtles: not a gem
    assert "plc_kamo_tadasu" not in {p["id"] for p in places}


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


@pytest.mark.parametrize("place_id", ["plc_kamo_turtles", "plc_nishi_tenjin", "plc_shimo_kozo", "plc_ono_ferry"])
def test_review_summary_matches_reviews(client, visitor, place_id):
    place = client.get(f"{API}/places/{place_id}", headers=visitor).json()["place"]  # summary is kept even when locked
    reviews = get_reviews(client, visitor, place_id)
    assert place["review_summary"] == pytest.approx(_expected_summary(reviews))


def test_review_summary_local_vs_traveler_split(client, visitor):
    summary = client.get(f"{API}/places/plc_kamo_turtles", headers=visitor).json()["place"]["review_summary"]
    assert summary["local_count"] >= 1 and summary["traveler_count"] >= 1
    assert summary["local_count"] + summary["traveler_count"] == summary["count"]
    assert summary["traveler_avg"] == pytest.approx(4.67)


def test_review_summary_empty(make_place):
    place = make_place()
    assert place["review_summary"] == {"count": 0, "avg_rating": None, "local_count": 0, "local_avg": None,
                                       "traveler_count": 0, "traveler_avg": None}


# ---- GET /places/{id} --------------------------------------------------------------------
def test_place_detail(client, visitor):
    res = client.get(f"{API}/places/plc_nishi_tenjin", params={"lat": DEMACHI["lat"], "lng": DEMACHI["lng"]},
                     headers=visitor)
    assert res.status_code == 200
    body = res.json()
    assert set(body) == {"place", "merchant", "viewer_role", "my_review"}
    assert body["viewer_role"] == "traveler"  # a member with no home and no footprints
    assert set(body["place"]) == PLACE_KEYS
    assert body["place"]["hidden_gem"] is False and body["place"]["locked"] is False
    assert set(body["merchant"]) == MERCHANT_KEYS
    assert body["merchant"]["id"] == "m_nishijin"
    assert body["merchant"]["owner_user_id"] == "u_m_nishijin"
    assert body["merchant"]["area_label"] == "Kyoto · Nishijin"
    assert 2000 < body["place"]["distance_m"] < 3500


def test_place_detail_without_location_has_null_distance(client, visitor):
    assert client.get(f"{API}/places/plc_kamo_turtles", headers=visitor).json()["place"]["distance_m"] is None


def test_place_detail_errors(client, visitor):
    assert client.get(f"{API}/places/plc_nope", headers=visitor).status_code == 404
    assert client.get(f"{API}/places/plc_kamo_turtles", params={"lat": 35}, headers=visitor).status_code == 400


# ---- GET /places/{id}/reviews -------------------------------------------------------------
def test_reviews_shape_and_order(client, visitor):
    reviews = get_reviews(client, visitor, "plc_kamo_turtles")
    assert len(reviews) >= 4
    assert set(reviews[0]) == REVIEW_KEYS
    assert set(reviews[0]["user"]) == USER_KEYS
    stamps = [r["created_at"] for r in reviews]
    assert stamps == sorted(stamps, reverse=True)
    assert all(r["place_id"] == "plc_kamo_turtles" for r in reviews)


@pytest.mark.parametrize("role", ["local", "traveler"])
def test_reviews_role_filter(client, visitor, role):
    all_reviews = get_reviews(client, visitor, "plc_kamo_turtles")
    filtered = get_reviews(client, visitor, "plc_kamo_turtles", role=role)
    assert filtered and all(r["author_role"] == role for r in filtered)
    assert [r["id"] for r in filtered] == [r["id"] for r in all_reviews if r["author_role"] == role]


def test_reviews_errors(client, visitor):
    url = f"{API}/places/plc_kamo_turtles/reviews"
    assert client.get(url, params={"role": "merchant", **at("plc_kamo_turtles")}, headers=visitor).status_code == 422
    assert client.get(f"{API}/places/plc_nope/reviews", headers=visitor).status_code == 404
    assert client.get(url, params={"lat": 35.0}, headers=visitor).status_code == 400
    assert client.get(url, params={"lat": 95, "lng": 135}, headers=visitor).status_code == 422
    assert client.get(url, params={"lat": 35, "lng": 181}, headers=visitor).status_code == 422


def test_seeded_author_roles_follow_role_rules(client, visitor):
    """Mika is local in Kyoto (home Demachiyanagi), An only in Shimokitazawa; Jay/Leo always travel."""
    def roles_of(place_id):
        return {r["user"]["id"]: r["author_role"] for r in get_reviews(client, visitor, place_id)}

    kyoto = roles_of("plc_kamo_turtles")
    assert kyoto["u_mika"] == "local"
    assert kyoto["u_an"] == kyoto["u_jay"] == kyoto["u_leo"] == "traveler"
    nishijin = roles_of("plc_nishi_kamishichiken")
    assert nishijin["u_mika"] == "local" and nishijin["u_an"] == "traveler"
    shimokita = roles_of("plc_shimo_kozo")
    assert shimokita["u_an"] == "local"
    assert shimokita["u_mika"] == shimokita["u_jay"] == shimokita["u_leo"] == "traveler"
    onomichi = roles_of("plc_ono_senkoji")
    assert set(onomichi.values()) == {"traveler"}


def test_seeded_reviews_are_from_members_only(db):
    rows = db.execute(
        "SELECT DISTINCT u.account_type, r.author_role FROM reviews r JOIN users u ON u.id = r.user_id"
    ).fetchall()
    assert {r[0] for r in rows} == {"member"}
    assert "merchant" not in {r[1] for r in rows}


# ---- POST /places/{id}/reviews --------------------------------------------------------------
def test_post_review_merchant_forbidden(client, auth):
    res = post_review(client, auth("u_m_kamo"), "plc_kamo_turtles")
    assert res.status_code == 403
    assert "detail" in res.json()


def test_post_review_unknown_place(client, auth):
    assert post_review(client, auth("u_an"), "plc_nope").status_code == 404
    # The account check comes first: a merchant learns nothing about unknown ids.
    assert post_review(client, auth("u_m_kamo"), "plc_nope").status_code == 403


@pytest.mark.parametrize("payload", [
    {"rating": 0, "body": "ok", "lat": 35, "lng": 135},
    {"rating": 6, "body": "ok", "lat": 35, "lng": 135},
    {"rating": 4.5, "body": "ok", "lat": 35, "lng": 135},
    {"rating": 5, "body": "x" * 1001, "lat": 35, "lng": 135},
    {"rating": 5, "body": "ok", "lat": 91, "lng": 135},
    {"rating": 5, "body": "ok", "lng": 181},
    {"body": "ok", "lat": 35, "lng": 135},
])
def test_post_review_validation(client, auth, payload):
    res = client.post(f"{API}/places/plc_kamo_turtles/reviews", json=payload, headers=auth("u_an"))
    assert res.status_code == 422


@pytest.mark.parametrize("payload", [{"rating": 4}, {"rating": 4, "body": ""}, {"rating": 4, "body": "  \n "}])
def test_post_review_without_text(client, auth, cleanup_reviews, payload, free_slot):
    free_slot("u_an", "plc_kamo_turtles")
    # A rating alone is a review; whitespace counts as no text.
    res = client.post(f"{API}/places/plc_kamo_turtles/reviews", json=payload, headers=auth("u_an"))
    assert res.status_code == 201, res.text
    review = res.json()["review"]
    cleanup_reviews.append(review["id"])
    assert review["rating"] == 4 and review["body"] == ""


def test_post_review_local_snapshot(client, visitor, auth, cleanup_reviews, free_slot):
    free_slot("u_mika", "plc_kamo_koharu")
    res = post_review(client, auth("u_mika"), "plc_kamo_koharu", rating=4,
                      body="  Today's grilled fish was Spanish mackerel  ")
    assert res.status_code == 201, res.text
    review = res.json()["review"]
    cleanup_reviews.append(review["id"])
    assert set(review) == REVIEW_KEYS
    assert review["id"].startswith("rev_")
    assert review["author_role"] == "local"
    assert review["body"] == "Today's grilled fish was Spanish mackerel"  # trimmed
    assert review["rating"] == 4
    assert review["user"]["id"] == "u_mika" and set(review["user"]) == USER_KEYS
    assert review["created_at"].endswith("Z")
    # newest first
    first = get_reviews(client, visitor, "plc_kamo_koharu")[0]
    assert first["id"] == review["id"]


def test_post_review_traveler_snapshot(client, auth, cleanup_reviews, free_slot):
    free_slot("u_an", "plc_kamo_turtles")
    res = post_review(client, auth("u_an"), "plc_kamo_turtles")
    assert res.status_code == 201
    cleanup_reviews.append(res.json()["review"]["id"])
    assert res.json()["review"]["author_role"] == "traveler"


# ---- one review per person: 409, then edit (PATCH) ----------------------------------------
def test_a_second_review_is_refused_and_points_at_the_first(client, auth, cleanup_reviews, free_slot):
    free_slot("u_an", "plc_kamo_turtles")
    first = post_review(client, auth("u_an"), "plc_kamo_turtles", rating=3)
    assert first.status_code == 201, first.text
    review = first.json()["review"]
    cleanup_reviews.append(review["id"])
    assert review["edited_at"] is None
    again = post_review(client, auth("u_an"), "plc_kamo_turtles", rating=5, body="Once more")
    assert again.status_code == 409
    assert again.json()["detail"] == "You already reviewed this place: edit your review instead"
    assert again.headers["X-Existing-Review"] == review["id"]
    detail = client.get(f"{API}/places/plc_kamo_turtles", params=at("plc_kamo_turtles"), headers=auth("u_an")).json()
    assert detail["my_review"] == review
    others = client.get(f"{API}/places/plc_kamo_turtles", params=at("plc_kamo_turtles"), headers=auth("u_leo")).json()
    assert others["my_review"] is None or others["my_review"]["user"]["id"] == "u_leo"


def test_edit_your_review(client, auth, cleanup_reviews, free_slot):
    free_slot("u_an", "plc_kamo_turtles")
    res = post_review(client, auth("u_an"), "plc_kamo_turtles", rating=3, body="Fine")
    review = res.json()["review"]
    cleanup_reviews.append(review["id"])
    url = f"{API}/places/plc_kamo_turtles/reviews/{review['id']}"
    res = client.patch(url, json={"rating": 5, "body": "  Better at sunrise  "}, headers=auth("u_an"))
    assert res.status_code == 200, res.text
    edited = res.json()["review"]
    assert set(edited) == REVIEW_KEYS
    assert (edited["rating"], edited["body"], edited["author_role"]) == (5, "Better at sunrise", "traveler")
    assert edited["created_at"] == review["created_at"] and edited["edited_at"].endswith("Z")
    # The text can be removed (a rating alone is a review); nothing sent changes nothing.
    assert client.patch(url, json={"body": ""}, headers=auth("u_an")).json()["review"]["body"] == ""
    assert client.patch(url, json={}, headers=auth("u_an")).json()["review"]["rating"] == 5
    reviews = get_reviews(client, auth("u_an"), "plc_kamo_turtles")
    assert [r["id"] for r in reviews].count(review["id"]) == 1


@pytest.mark.parametrize("payload", [{"rating": 0}, {"rating": 6}, {"rating": None}, {"body": None},
                                     {"body": "x" * 1001}])
def test_edit_review_validation(client, auth, cleanup_reviews, payload, free_slot):
    free_slot("u_an", "plc_kamo_turtles")
    review = post_review(client, auth("u_an"), "plc_kamo_turtles").json()["review"]
    cleanup_reviews.append(review["id"])
    res = client.patch(f"{API}/places/plc_kamo_turtles/reviews/{review['id']}", json=payload, headers=auth("u_an"))
    assert res.status_code == 422


def test_only_the_author_edits_a_review(client, auth, cleanup_reviews, free_slot):
    free_slot("u_an", "plc_kamo_turtles")
    review = post_review(client, auth("u_an"), "plc_kamo_turtles").json()["review"]
    cleanup_reviews.append(review["id"])
    url = f"{API}/places/plc_kamo_turtles/reviews/{review['id']}"
    assert client.patch(url, json={"rating": 1}, headers=auth("u_leo")).status_code == 403
    assert client.patch(f"{API}/places/plc_kamo_asagiri/reviews/{review['id']}", json={"rating": 1},
                        headers=auth("u_an")).status_code == 404  # not this place's review
    assert client.patch(f"{API}/places/plc_kamo_turtles/reviews/rev_nope", json={"rating": 1},
                        headers=auth("u_an")).status_code == 404


def test_post_review_without_location_is_accepted(client, auth, cleanup_reviews, free_slot):
    free_slot("u_an", "plc_shimo_bside")
    # lat/lng are optional: the role never depends on where the reviewer stands.
    res = client.post(f"{API}/places/plc_shimo_bside/reviews", json={"rating": 4, "body": "Great records"},
                      headers=auth("u_an"))
    assert res.status_code == 201, res.text
    cleanup_reviews.append(res.json()["review"]["id"])
    assert res.json()["review"]["author_role"] == "local"


def test_post_review_body_location_is_ignored(client, auth, cleanup_reviews, free_slot):
    free_slot("u_an", "plc_shimo_bside")
    # An is a Shimokitazawa local: reviewing a Shimokitazawa bar while standing in Kyoto
    # is still a local review (the body's lat/lng is accepted but ignored).
    res = post_review(client, auth("u_an"), "plc_shimo_bside", lat=DEMACHI["lat"], lng=DEMACHI["lng"])
    assert res.status_code == 201
    cleanup_reviews.append(res.json()["review"]["id"])
    assert res.json()["review"]["author_role"] == "local"


def test_kyoto_local_reviewing_kyoto_place_from_tokyo_is_local(client, auth, cleanup_reviews, free_slot):
    free_slot("u_mika", "plc_kamo_turtles")
    # Mika lives in Demachiyanagi. Standing in Tokyo she is a traveler *there*, but her
    # review of a Kyoto place is a local review: the role is relative to the place.
    res = post_review(client, auth("u_mika"), "plc_kamo_turtles", lat=HOME["lat"], lng=HOME["lng"])
    assert res.status_code == 201, res.text
    cleanup_reviews.append(res.json()["review"]["id"])
    assert res.json()["review"]["author_role"] == "local"


def test_tokyo_local_reviewing_kyoto_place_from_home_is_traveler(client, auth, cleanup_reviews, free_slot):
    free_slot("u_an", "plc_kamo_turtles")
    # An is local at home in Shimokitazawa, but that does not make her a Kyoto local.
    res = post_review(client, auth("u_an"), "plc_kamo_turtles", lat=HOME["lat"], lng=HOME["lng"])
    assert res.status_code == 201
    cleanup_reviews.append(res.json()["review"]["id"])
    assert res.json()["review"]["author_role"] == "traveler"


def test_place_beyond_home_radius_same_role_wherever_reviewer_stands(client, auth, make_place, cleanup_reviews, db):
    # A place 3 km beyond HOME_RADIUS_M north of Mika's home: she is a traveler there,
    # whether she writes the review at the place or from her sofa at home.
    lat = DEMACHI["lat"] + (config.HOME_RADIUS_M + 3000) / 111320
    place = make_place(lat=lat, lng=DEMACHI["lng"])
    distance = haversine_m(DEMACHI["lat"], DEMACHI["lng"], place["lat"], place["lng"])
    assert config.HOME_RADIUS_M < distance < config.HOME_RADIUS_M + 3100
    roles = set()
    for pos in ({"lat": place["lat"], "lng": place["lng"]}, {"lat": DEMACHI["lat"], "lng": DEMACHI["lng"]}):
        res = post_review(client, auth("u_mika"), place["id"], lat=pos["lat"], lng=pos["lng"])
        assert res.status_code == 201, res.text
        roles.add(res.json()["review"]["author_role"])
        with transaction(db):  # one review per person: clear it before posting from the next spot
            db.execute("DELETE FROM reviews WHERE id = ?", (res.json()["review"]["id"],))
    assert roles == {"traveler"}
    assert viewer_role(client, place["id"], auth("u_mika")) == "traveler"


# ---- viewer_role on GET /places/{id} ------------------------------------------------------
def test_viewer_role_without_home_is_traveler(client, visitor):
    # Sign-in is required: an anonymous request gets no viewer_role, it gets 401. A member
    # with no home and no footprints is a traveler everywhere (role rule 4).
    assert client.get(f"{API}/places/plc_kamo_turtles").status_code == 401
    assert viewer_role(client, "plc_kamo_turtles", visitor) == "traveler"


@pytest.mark.parametrize("user_id,place_id,expected", [
    ("u_mika", "plc_kamo_turtles", "local"),      # Kyoto local, Kyoto place
    ("u_mika", "plc_shimo_kozo", "traveler"),     # Kyoto local, Tokyo place
    ("u_an", "plc_kamo_turtles", "traveler"),     # Tokyo local, Kyoto place
    ("u_an", "plc_shimo_bside", "local"),         # Tokyo local, Tokyo place
    ("u_jay", "plc_ono_senkoji", "traveler"),
    ("u_m_kamo", "plc_kamo_turtles", "merchant"),
    ("u_m_kamo", "plc_shimo_bside", "merchant"),
])
def test_viewer_role_for_members_and_merchants(client, auth, user_id, place_id, expected):
    assert viewer_role(client, place_id, auth(user_id)) == expected


def test_viewer_role_ignores_viewer_position(client, auth):
    far = viewer_role(client, "plc_kamo_turtles", auth("u_mika"), lat=HOME["lat"], lng=HOME["lng"])
    near = viewer_role(client, "plc_kamo_turtles", auth("u_mika"), lat=DEMACHI["lat"], lng=DEMACHI["lng"])
    assert far == near == "local"


def test_viewer_role_matches_posted_author_role(client, auth, cleanup_reviews, free_slot):
    free_slot("u_mika", "plc_nishi_itoya")
    free_slot("u_an", "plc_nishi_itoya")
    free_slot("u_leo", "plc_nishi_itoya")
    for user_id in ("u_mika", "u_an", "u_leo"):
        expected = viewer_role(client, "plc_nishi_itoya", auth(user_id))
        res = post_review(client, auth(user_id), "plc_nishi_itoya")
        assert res.status_code == 201
        cleanup_reviews.append(res.json()["review"]["id"])
        assert res.json()["review"]["author_role"] == expected, user_id


def test_viewer_role_with_invalid_token_is_refused(client):
    res = client.get(f"{API}/places/plc_kamo_turtles", headers={"Authorization": "Bearer nope"})
    assert res.status_code == 401


def test_post_review_frequent_place_is_local(client, auth, add_trip, cleanup_reviews):
    """Leo (home Osaka) has footprints on 4 distinct days in Onomichi -> local (reason=frequent)."""
    add_trip("u_leo", ONOMICHI["lat"], ONOMICHI["lng"], [f"2024-04-0{d}T03:00:00Z" for d in (1, 2, 3, 4)])
    assert viewer_role(client, "plc_ono_nami", auth("u_leo")) == "local"
    # Posted from his Osaka home: still local, the place is in an area he frequents.
    res = post_review(client, auth("u_leo"), "plc_ono_nami", lat=34.6937, lng=135.5023)
    assert res.status_code == 201
    cleanup_reviews.append(res.json()["review"]["id"])
    assert res.json()["review"]["author_role"] == "local"


def test_post_review_updates_summary(client, visitor, auth, make_place, cleanup_reviews):
    # Near An's home: An and Sora are locals there, Mika (Kyoto) a traveler.
    place = make_place(lat=35.6625, lng=139.6680)
    for user_id, rating in (("u_an", 5), ("u_sora", 4), ("u_mika", 2)):
        res = post_review(client, auth(user_id), place["id"], rating=rating)
        assert res.status_code == 201
        cleanup_reviews.append(res.json()["review"]["id"])
    summary = client.get(f"{API}/places/{place['id']}", headers=visitor).json()["place"]["review_summary"]
    assert summary == {"count": 3, "avg_rating": 3.67, "local_count": 2, "local_avg": 4.5,
                       "traveler_count": 1, "traveler_avg": 2.0}


def test_review_snapshot_does_not_change_when_user_moves(client, visitor, auth, db, cleanup_reviews, free_slot):
    free_slot("u_mika", "plc_kamo_turtles")
    res = post_review(client, auth("u_mika"), "plc_kamo_turtles")
    review_id = res.json()["review"]["id"]
    cleanup_reviews.append(review_id)
    with moved_home(db, "u_mika", 0, 0):
        reviews = get_reviews(client, visitor, "plc_kamo_turtles")
        assert next(r for r in reviews if r["id"] == review_id)["author_role"] == "local"


# ---- GET /merchants/{id} -----------------------------------------------------------------
def test_public_merchant(client, visitor):
    res = client.get(f"{API}/merchants/m_onomichi", headers=visitor)
    assert res.status_code == 200
    body = res.json()
    assert set(body) == {"merchant", "places"}
    merchant = body["merchant"]
    assert set(merchant) == MERCHANT_KEYS
    assert merchant["name"] == "Onomichi Slope Books" and merchant["category"] == "shop"
    assert merchant["owner_user_id"] == "u_m_onomichi"
    assert merchant["area_label"] == "Onomichi"
    assert merchant["place_count"] == len(body["places"]) >= 4
    assert all(set(p) == PLACE_KEYS and p["distance_m"] is None for p in body["places"])
    # A viewer with nothing unlocked and no position: hidden gems are locked, regular places are not.
    for p in body["places"]:
        assert p["locked"] is p["hidden_gem"], p["id"]
        if not p["locked"]:
            assert p["merchant"]["id"] == "m_onomichi"


def test_all_seeded_merchants_exist(client, visitor):
    expected = {"m_kamo": "Kamo Pour-Over Coffee", "m_nishijin": "Nishijin Machiya Tea House",
                "m_onomichi": "Onomichi Slope Books", "m_shimokita": "Shimokita Vintage & Vinyl",
                "m_fushimi": "Inari Lane Sake Kitchen"}
    for merchant_id, name in expected.items():
        body = client.get(f"{API}/merchants/{merchant_id}", headers=visitor).json()
        assert body["merchant"]["name"] == name
        assert 4 <= len([p for p in body["places"] if p["id"] in SEEDED_IDS]) <= 15


def test_public_merchant_404(client, visitor):
    assert client.get(f"{API}/merchants/m_nope", headers=visitor).status_code == 404


# ---- GET /merchant/me ----------------------------------------------------------------------
def test_merchant_me(client, auth):
    res = client.get(f"{API}/merchant/me", headers=auth("u_m_shimokita"))
    assert res.status_code == 200
    body = res.json()
    assert body["merchant"]["id"] == "m_shimokita"
    assert body["merchant"]["owner_user_id"] == "u_m_shimokita"
    assert {p["id"] for p in body["places"]} >= {"plc_shimo_bside", "plc_shimo_kozo"}


# ---- POST /merchant/places --------------------------------------------------------------------
def test_create_place(client, visitor, auth, make_place):
    before = client.get(f"{API}/merchant/me", headers=auth("u_m_kamo")).json()["merchant"]["place_count"]
    place = make_place(name="  Riverside coffee cart  ", category="cafe",
                       tags=[" breakfast ", "breakfast", "", "takeaway"], gem=False)
    assert set(place) == PLACE_KEYS
    assert place["id"].startswith("plc_")
    assert place["name"] == "Riverside coffee cart"
    assert place["category"] == "cafe"
    assert place["tags"] == ["breakfast", "takeaway"]
    assert place["hidden_gem"] is False
    assert place["area_label"] == "Kyoto · Demachiyanagi"
    assert place["merchant"]["id"] == "m_kamo"
    assert place["distance_m"] is None
    assert place["created_at"].endswith("Z")
    after = client.get(f"{API}/merchant/me", headers=auth("u_m_kamo")).json()
    assert after["merchant"]["place_count"] == before + 1
    assert after["places"][0]["id"] == place["id"]  # newest first
    nearby = get_places(client, visitor, lat=DEMACHI["lat"], lng=DEMACHI["lng"], radius_m=500)
    assert place["id"] in {p["id"] for p in nearby}


def test_create_place_defaults(client, auth, db):
    body = {"name": "Bare minimum", "category": "other", "description": "Only the required fields",
            "lat": 34.0, "lng": 133.0}
    res = client.post(f"{API}/merchant/places", json=body, headers=auth("u_m_onomichi"))
    assert res.status_code == 201
    place = res.json()["place"]
    try:
        assert place["hidden_gem"] is False and place["tags"] == []
        assert place["area_label"] == "34.000, 133.000"  # fallback label outside known areas
    finally:
        with transaction(db):
            service.delete_place(db, place["id"])


def test_merchants_cannot_set_hidden_gem(client, auth, make_place):
    """Only the daily ranking makes hidden gems (ARCHITECTURE §1 "Hidden gems & stamps"):
    hidden_gem in a merchant's create or edit is ignored (an older client may still send
    it), never stored and never a 422."""
    place = make_place(gem=False, hidden_gem=True)
    assert place["hidden_gem"] is False
    url = f"{API}/merchant/places/{place['id']}"
    res = client.patch(url, json={"hidden_gem": True, "name": "Still not a gem"}, headers=auth("u_m_kamo"))
    assert res.status_code == 200, res.text
    assert res.json()["place"]["hidden_gem"] is False and res.json()["place"]["name"] == "Still not a gem"
    gem = make_place()  # today's pick, as far as this test is concerned
    for value in (False, None, "sometimes"):
        res = client.patch(f"{API}/merchant/places/{gem['id']}", json={"hidden_gem": value}, headers=auth("u_m_kamo"))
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
def test_create_place_validation(client, auth, overrides):
    res = client.post(f"{API}/merchant/places", json=place_body(**overrides), headers=auth("u_m_kamo"))
    assert res.status_code == 422


def test_create_place_missing_fields(client, auth):
    for field in ("name", "category", "description", "lat", "lng"):
        body = place_body()
        del body[field]
        res = client.post(f"{API}/merchant/places", json=body, headers=auth("u_m_kamo"))
        assert res.status_code == 422, field


# ---- PATCH /merchant/places/{id} ---------------------------------------------------------------
def test_patch_place_partial(client, auth, make_place):
    place = make_place()
    res = client.patch(f"{API}/merchant/places/{place['id']}", json={"name": "A better name"}, headers=auth("u_m_kamo"))
    assert res.status_code == 200, res.text
    updated = res.json()["place"]
    assert set(res.json()) == {"place"}
    assert updated["name"] == "A better name"
    for key in ("category", "description", "lat", "lng", "tags", "hidden_gem", "area_label", "created_at"):
        assert updated[key] == place[key], key


def test_patch_place_all_fields_and_relocation(client, auth, make_place):
    place = make_place()
    changes = {"category": "nightlife", "description": "A new insider tip",
               "tags": ["evening", "evening", " sake "], "lat": ONOMICHI["lat"], "lng": ONOMICHI["lng"]}
    res = client.patch(f"{API}/merchant/places/{place['id']}", json=changes, headers=auth("u_m_kamo"))
    updated = res.json()["place"]
    assert updated["category"] == "nightlife"
    assert updated["description"] == "A new insider tip"
    assert updated["tags"] == ["evening", "sake"]
    assert updated["area_label"] == "Onomichi"  # recomputed from the new location


def test_patch_only_lat_recomputes_area_label(client, auth, make_place):
    place = make_place(lat=10.0, lng=10.0)
    res = client.patch(f"{API}/merchant/places/{place['id']}", json={"lat": 11.0}, headers=auth("u_m_kamo"))
    updated = res.json()["place"]
    assert updated["lat"] == 11.0 and updated["lng"] == 10.0
    assert updated["area_label"] == "11.000, 10.000"


def test_patch_empty_body_is_noop(client, auth, make_place):
    place = make_place()
    res = client.patch(f"{API}/merchant/places/{place['id']}", json={}, headers=auth("u_m_kamo"))
    assert res.status_code == 200
    assert res.json()["place"] == place


def test_patch_place_permissions(client, auth, make_place):
    place = make_place()
    url = f"{API}/merchant/places/{place['id']}"
    assert client.patch(url, json={"name": "x"}, headers=auth("u_an")).status_code == 403
    assert client.patch(url, json={"name": "x"}, headers=auth("u_m_onomichi")).status_code == 403
    seeded = f"{API}/merchant/places/plc_shimo_bside"
    assert client.patch(seeded, json={"name": "x"}, headers=auth("u_m_kamo")).status_code == 403
    assert client.patch(f"{API}/merchant/places/plc_nope", json={"name": "x"},
                        headers=auth("u_m_kamo")).status_code == 404


@pytest.mark.parametrize("payload", [
    {"name": None}, {"category": None}, {"tags": None},
    {"category": "museum"}, {"name": "  "}, {"lat": 91}, {"tags": ["x"] * 3 + ["y%d" % i for i in range(10)]},
])
def test_patch_place_validation(client, auth, make_place, payload):
    place = make_place()
    res = client.patch(f"{API}/merchant/places/{place['id']}", json=payload, headers=auth("u_m_kamo"))
    assert res.status_code == 422


# ---- DELETE /merchant/places/{id} -----------------------------------------------------------------
def test_delete_place_removes_reviews(client, visitor, auth, db, make_place):
    place = make_place()
    res = post_review(client, auth("u_jay"), place["id"])
    review_id = res.json()["review"]["id"]
    url = f"{API}/merchant/places/{place['id']}"

    assert client.delete(url, headers=auth("u_an")).status_code == 403
    assert client.delete(url, headers=auth("u_m_nishijin")).status_code == 403

    res = client.delete(url, headers=auth("u_m_kamo"))
    assert res.status_code == 200
    assert res.json() == {"ok": True}
    assert client.get(f"{API}/places/{place['id']}", headers=visitor).status_code == 404
    assert db.execute("SELECT COUNT(*) FROM reviews WHERE id = ?", (review_id,)).fetchone()[0] == 0
    assert client.delete(url, headers=auth("u_m_kamo")).status_code == 404


# ---- unlock on site: hidden gems (ARCHITECTURE §1) ------------------------------------------------
LOCKED_NULLS = {"name": None, "description": None, "tags": [], "photo_url": None, "merchant": None}


def approx_of(place_id):
    real = SEEDED[place_id]
    return approximate_point(place_id, real["lat"], real["lng"], config.APPROX_RADIUS_M, config.location_secret())


def bearing_from_spot_to_centre(place_id):
    """Compass bearing (radians) from a gem's real spot to its approximate centre."""
    real = SEEDED[place_id]
    return bearing(real["lat"], real["lng"], *approx_of(place_id))


def behind_spot(place_id, dist_m):
    """A point dist_m from a gem's real spot, on the far side from its approximate centre."""
    real = SEEDED[place_id]
    return offset_point(real["lat"], real["lng"], dist_m, bearing_from_spot_to_centre(place_id) + math.pi)


def beyond_centre(place_id, dist_m):
    """A point dist_m from the approximate centre, on the side away from the real spot."""
    a_lat, a_lng = approx_of(place_id)
    return offset_point(a_lat, a_lng, dist_m, bearing_from_spot_to_centre(place_id))


def gem_with_farthest_centre(db):
    """Today's first-cast hidden gem whose approximate centre is farthest from its real spot
    (secret-dependent)."""
    gems = sorted(todays_gems(db) & SEEDED_IDS)
    return max(gems, key=lambda pid: haversine_m(*approx_of(pid), SEEDED[pid]["lat"], SEEDED[pid]["lng"]))


def review_count(place_id):
    """Reviews a place has in the test database: other demo casts (seed/kanto) may add
    trip reviews to these places, so the discover seed alone does not tell."""
    conn = get_conn()
    try:
        return conn.execute("SELECT COUNT(*) AS n FROM reviews WHERE place_id = ?", (place_id,)).fetchone()["n"]
    finally:
        conn.close()


def assert_locked(place, place_id):
    seeded = SEEDED[place_id]
    assert set(place) == PLACE_KEYS
    assert place["locked"] is True and place["approx_radius_m"] == config.APPROX_RADIUS_M == 400
    assert {k: place[k] for k in LOCKED_NULLS} == LOCKED_NULLS
    # Kept: id, category, area, hidden_gem, rating summary, created_at.
    assert place["id"] == place_id and place["category"] == seeded["category"]
    assert place["hidden_gem"] is True and place["area_label"]
    assert place["review_summary"]["count"] == review_count(place_id)
    assert place["created_at"] == seeded["created_at"]
    assert (place["lat"], place["lng"]) == pytest.approx(approx_of(place_id))


def assert_revealed(place, place_id):
    seeded = SEEDED[place_id]
    assert place["locked"] is False and place["approx_radius_m"] is None
    assert place["name"] == seeded["name"] and place["description"]
    assert place["merchant"]["id"] == seeded["merchant_id"]
    assert (place["lat"], place["lng"]) == (seeded["lat"], seeded["lng"])


def test_regular_places_are_never_locked(client, visitor):
    for p in get_places(client, visitor, hidden_gem="false"):
        assert p["locked"] is False and p["approx_radius_m"] is None and p["name"]


def test_hidden_gem_locked_without_position(client, visitor):
    place = next(p for p in get_places(client, visitor) if p["id"] == "plc_kamo_turtles")
    assert_locked(place, "plc_kamo_turtles")
    assert place["distance_m"] is None
    body = client.get(f"{API}/places/plc_kamo_turtles", headers=visitor).json()
    assert_locked(body["place"], "plc_kamo_turtles")
    assert body["merchant"] is None


def test_hidden_gem_locked_from_afar(client, visitor):
    # 600 m from the turtles, on the far side from the approximate centre: outside
    # both the 500 m reveal radius and the 400 m circle (whatever the secret is).
    lat, lng = behind_spot("plc_kamo_turtles", 600)
    assert haversine_m(lat, lng, *approx_of("plc_kamo_turtles")) > config.APPROX_RADIUS_M
    body = client.get(f"{API}/places/plc_kamo_turtles", params={"lat": lat, "lng": lng}, headers=visitor).json()
    place = body["place"]
    assert_locked(place, "plc_kamo_turtles")
    assert body["merchant"] is None
    # distance_m is measured to the approximate centre, not to the real spot.
    assert place["distance_m"] == round(haversine_m(lat, lng, *approx_of("plc_kamo_turtles")))
    listed = next(p for p in get_places(client, visitor, lat=lat, lng=lng) if p["id"] == "plc_kamo_turtles")
    assert listed == place


def test_hidden_gem_revealed_within_500_m(client, visitor, db):
    real = SEEDED["plc_kamo_turtles"]
    lat, lng = offset_point(real["lat"], real["lng"], 450, 1.0)
    body = client.get(f"{API}/places/plc_kamo_turtles", params={"lat": lat, "lng": lng}, headers=visitor).json()
    assert_revealed(body["place"], "plc_kamo_turtles")
    assert body["place"]["distance_m"] == round(haversine_m(lat, lng, real["lat"], real["lng"]))
    assert body["merchant"]["id"] == "m_kamo"
    forget_my_unlocks(db)  # the list must reveal it by position, not by the stored unlock
    listed = next(p for p in get_places(client, visitor, lat=lat, lng=lng) if p["id"] == "plc_kamo_turtles")
    assert_revealed(listed, "plc_kamo_turtles")


def test_hidden_gem_revealed_anywhere_inside_its_circle(client, visitor, db):
    """Walking into the drawn circle reveals the gem, even where the circle reaches
    beyond HIDDEN_GEM_REVEAL_RADIUS_M of the real spot (ARCHITECTURE §1)."""
    place_id = gem_with_farthest_centre(db)
    real = SEEDED[place_id]
    lat, lng = beyond_centre(place_id, config.APPROX_RADIUS_M - 10)  # just inside the circle
    assert haversine_m(lat, lng, real["lat"], real["lng"]) > config.HIDDEN_GEM_REVEAL_RADIUS_M
    body = client.get(f"{API}/places/{place_id}", params={"lat": lat, "lng": lng}, headers=visitor).json()
    assert_revealed(body["place"], place_id)
    forget_my_unlocks(db)  # each endpoint must reveal it by position, not by the stored unlock
    listed = next(p for p in get_places(client, visitor, lat=lat, lng=lng) if p["id"] == place_id)
    assert_revealed(listed, place_id)
    forget_my_unlocks(db)
    assert client.get(f"{API}/places/{place_id}/reviews", params={"lat": lat, "lng": lng}, headers=visitor).status_code == 200


def test_hidden_gem_just_outside_its_circle_and_beyond_500_m_stays_locked(client, visitor, db):
    place_id = gem_with_farthest_centre(db)
    real = SEEDED[place_id]
    lat, lng = beyond_centre(place_id, config.APPROX_RADIUS_M + 10)  # just outside the circle
    assert haversine_m(lat, lng, real["lat"], real["lng"]) > config.HIDDEN_GEM_REVEAL_RADIUS_M
    body = client.get(f"{API}/places/{place_id}", params={"lat": lat, "lng": lng}, headers=visitor).json()
    assert_locked(body["place"], place_id)
    res = client.get(f"{API}/places/{place_id}/reviews", params={"lat": lat, "lng": lng}, headers=visitor)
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


def test_unlocked_gem_stays_revealed_for_that_account_only(client, visitor, auth):
    """Permanent unlocks: once revealed on site, a gem stays revealed for that account from anywhere."""
    an, jay = auth("u_an"), auth("u_jay")
    far = {"lat": HOME["lat"], "lng": HOME["lng"]}  # Shimokitazawa, ~370 km from the turtles
    url = f"{API}/places/plc_kamo_turtles"
    assert client.get(url, params=far, headers=an).json()["place"]["locked"] is True
    assert client.get(url, params=at("plc_kamo_turtles"), headers=an).json()["place"]["locked"] is False  # on site
    # From afar, and with no position at all: still revealed for An...
    assert_revealed(client.get(url, params=far, headers=an).json()["place"], "plc_kamo_turtles")
    assert_revealed(client.get(url, headers=an).json()["place"], "plc_kamo_turtles")
    assert client.get(f"{url}/reviews", params=far, headers=an).status_code == 200
    listed = {p["id"]: p for p in get_places(client, an)}
    assert_revealed(listed["plc_kamo_turtles"], "plc_kamo_turtles")
    merchant_page = {p["id"]: p for p in client.get(f"{API}/merchants/m_kamo", headers=an).json()["places"]}
    assert_revealed(merchant_page["plc_kamo_turtles"], "plc_kamo_turtles")
    # ...but not for anyone else.
    assert_locked(client.get(url, params=far, headers=jay).json()["place"], "plc_kamo_turtles")
    assert_locked(client.get(url, params=far, headers=visitor).json()["place"], "plc_kamo_turtles")
    assert client.get(f"{url}/reviews", params=far, headers=jay).status_code == 403


def test_unlock_is_recorded_once_from_any_read_endpoint(client, auth, db):
    an = auth("u_an")
    # The list endpoint records it too (not only the detail).
    get_places(client, an, **at("plc_kamo_turtles"))
    get_places(client, an, **at("plc_kamo_turtles"))  # again: still one row
    rows = db.execute("SELECT user_id, unlocked_at FROM place_unlocks WHERE place_id = ?",
                      ("plc_kamo_turtles",)).fetchall()
    db.rollback()
    assert [r["user_id"] for r in rows] == ["u_an"] and rows[0]["unlocked_at"].endswith("Z")


def test_anonymous_is_refused_and_owner_views_record_nothing(client, auth, db):
    on_site = client.get(f"{API}/places/plc_kamo_turtles", params=at("plc_kamo_turtles"))  # anonymous
    assert on_site.status_code == 401
    client.get(f"{API}/places/plc_kamo_turtles", headers=auth("u_m_kamo"))  # owner, always open
    assert db.execute("SELECT COUNT(*) FROM place_unlocks").fetchone()[0] == 0
    db.rollback()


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


def test_approximate_centre_is_near_stable_and_not_exact(client, visitor):
    for place_id in ("plc_kamo_turtles", "plc_shimo_bside", "plc_ono_ferry"):
        real = SEEDED[place_id]
        first = client.get(f"{API}/places/{place_id}", headers=visitor).json()["place"]
        second = next(p for p in get_places(client, visitor) if p["id"] == place_id)
        assert (first["lat"], first["lng"]) == (second["lat"], second["lng"])  # stable
        offset = haversine_m(first["lat"], first["lng"], real["lat"], real["lng"])
        assert 0.25 * 400 - 1 <= offset <= 0.75 * 400 + 1  # inside the circle, never the real spot


def test_small_radius_probe_uses_the_approximate_centre(client, visitor):
    """A radius filter must not reveal the real spot: it checks the approximate centre."""
    place_id = "plc_kamo_turtles"
    real = SEEDED[place_id]
    a_lat, a_lng = approx_of(place_id)
    # Stand 600 m from the real spot, on the far side from the approximate centre:
    # the real spot is then ~100-300 m closer than the centre.
    lat, lng = behind_spot(place_id, 600)
    d_real = haversine_m(lat, lng, real["lat"], real["lng"])
    d_approx = haversine_m(lat, lng, a_lat, a_lng)
    assert d_real > config.HIDDEN_GEM_REVEAL_RADIUS_M and d_approx - d_real > 50

    between = (d_real + d_approx) / 2  # covers the real spot, not the centre
    probe = get_places(client, visitor, lat=lat, lng=lng, radius_m=between)
    assert place_id not in {p["id"] for p in probe}

    wide = get_places(client, visitor, lat=lat, lng=lng, radius_m=d_approx + 5)
    found = next(p for p in wide if p["id"] == place_id)
    assert found["locked"] is True and found["distance_m"] == round(d_approx)
    distances = [p["distance_m"] for p in wide]
    assert distances == sorted(distances)  # nearest first, by the centre for locked gems


def test_locked_gem_far_outside_radius_is_not_returned(client, visitor):
    # From Demachi, Shimokitazawa's gems (~370 km away) are outside 8 km either way.
    ids = {p["id"] for p in get_places(client, visitor, lat=DEMACHI["lat"], lng=DEMACHI["lng"])}
    assert "plc_shimo_bside" not in ids


def test_reviews_locked_403_and_near_200(client, visitor):
    url = f"{API}/places/plc_kamo_turtles/reviews"
    res = client.get(url, headers=visitor)
    assert res.status_code == 403
    assert res.json()["detail"] == LOCKED_DETAIL
    assert client.get(url, params={"lat": HOME["lat"], "lng": HOME["lng"]}, headers=visitor).status_code == 403
    res = client.get(url, params=at("plc_kamo_turtles"), headers=visitor)
    assert res.status_code == 200 and res.json()["reviews"]
    # Regular places are never gated.
    assert client.get(f"{API}/places/plc_nishi_tenjin/reviews", headers=visitor).status_code == 200


def test_merchant_owner_sees_own_gem_from_afar(client, auth):
    kamo = auth("u_m_kamo")
    far = {"lat": HOME["lat"], "lng": HOME["lng"]}
    body = client.get(f"{API}/places/plc_kamo_turtles", params=far, headers=kamo).json()
    assert_revealed(body["place"], "plc_kamo_turtles")
    assert body["merchant"]["id"] == "m_kamo"
    assert client.get(f"{API}/places/plc_kamo_turtles/reviews", headers=kamo).status_code == 200
    listed = {p["id"]: p for p in get_places(client, kamo)}
    assert_revealed(listed["plc_kamo_turtles"], "plc_kamo_turtles")
    # Another merchant's gem stays locked for them, and a member gets no owner bypass.
    assert_locked(listed["plc_shimo_bside"], "plc_shimo_bside")
    assert client.get(f"{API}/places/plc_kamo_turtles", headers=auth("u_mika")).json()["place"]["locked"]
    # The merchant console is never gated.
    me = client.get(f"{API}/merchant/me", headers=kamo).json()
    assert all(p["locked"] is False and p["name"] for p in me["places"])


def test_created_gem_is_unlocked_for_owner_and_locked_for_others(client, visitor, auth, make_place):
    place = make_place(lat=10.0, lng=10.0)  # a hidden gem (gem=True by default)
    assert place["locked"] is False and place["name"] == "Test corner shop"
    res = client.patch(f"{API}/merchant/places/{place['id']}", json={"name": "Renamed"}, headers=auth("u_m_kamo"))
    assert res.json()["place"]["locked"] is False and res.json()["place"]["name"] == "Renamed"
    public = client.get(f"{API}/places/{place['id']}", headers=visitor).json()["place"]
    assert public["locked"] is True and public["name"] is None
    assert 99 <= haversine_m(public["lat"], public["lng"], 10.0, 10.0) <= 301


def test_public_merchant_page_is_gated(client, visitor, auth):
    url = f"{API}/merchants/m_onomichi"
    away = {p["id"]: p for p in client.get(url, headers=visitor).json()["places"]}  # no position
    assert_locked(away["plc_ono_ferry"], "plc_ono_ferry")
    assert away["plc_ono_nekonohosomichi"]["locked"] is False  # a regular place (Onomichi ranks it last)
    near = {p["id"]: p for p in client.get(url, params=at("plc_ono_ferry"), headers=visitor).json()["places"]}
    assert_revealed(near["plc_ono_ferry"], "plc_ono_ferry")
    assert near["plc_ono_ferry"]["distance_m"] == 0
    owner = client.get(url, headers=auth("u_m_onomichi")).json()["places"]
    assert all(p["locked"] is False for p in owner)
    other = client.get(url, headers=auth("u_m_kamo")).json()["places"]
    assert any(p["locked"] for p in other)
    assert client.get(url, params={"lat": 34.4}, headers=visitor).status_code == 400
    assert client.get(url, params={"lat": 34.4, "lng": 200}, headers=visitor).status_code == 422


# ---- GET /places/areas ---------------------------------------------------------------
def _areas(client, headers, **params):
    res = client.get(f"{API}/places/areas", params=params, headers=headers)
    assert res.status_code == 200, res.text
    return res.json()["areas"]


def _grouped(places):
    """What /places/areas must say about these places (as a viewer with nothing unlocked
    sees them): count and mean position per label."""
    groups = {}
    for p in places:
        g = groups.setdefault(p["area_label"], [0, 0.0, 0.0])
        g[0] += 1
        g[1] += p["lat"]
        g[2] += p["lng"]
    return {label: (n, lat / n, lng / n) for label, (n, lat, lng) in groups.items()}


@pytest.mark.parametrize("params", [{}, {"category": "food"}, {"hidden_gem": "true"}, {"hidden_gem": "false"}])
def test_areas_match_what_places_shows_a_viewer_with_nothing_unlocked(client, visitor, params):
    """Counts and points come only from positions GET /places shows a viewer who has
    unlocked nothing (a locked gem at its approximate centre), grouped by area label:
    nothing more is revealed."""
    expected = _grouped(get_places(client, visitor, **params))
    areas = _areas(client, visitor, **params)
    assert {a["label"] for a in areas} == set(expected)  # seeded places all lie in known areas
    for a in areas:
        n, lat, lng = expected[a["label"]]
        assert a["count"] == n
        assert (a["lat"], a["lng"]) == pytest.approx((lat, lng), abs=1e-5)
    counts = [a["count"] for a in areas]
    assert counts == sorted(counts, reverse=True)


def test_areas_never_use_a_locked_gems_real_spot(client, visitor, auth, make_place):
    # Far from every known area (central Nagano): its own cell, no label, the locked position only.
    gem = make_place(lat=36.2512, lng=137.9031)
    area = next(a for a in _areas(client, visitor) if a["label"] is None and a["count"] == 1
                and abs(a["lat"] - 36.25) < 0.05 and abs(a["lng"] - 137.9) < 0.05)
    shown = next(p for p in get_places(client, visitor) if p["id"] == gem["id"])
    assert shown["locked"] is True
    assert (area["lat"], area["lng"]) == pytest.approx((shown["lat"], shown["lng"]), abs=1e-5)
    assert (area["lat"], area["lng"]) != pytest.approx((36.2512, 137.9031), abs=1e-4)
    # Another account (even the owner) sees the same: the endpoint is viewer-independent.
    assert _areas(client, visitor) == client.get(f"{API}/places/areas", headers=auth("u_m_kamo")).json()["areas"]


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
    from backend.app.core.unlocks import approx_centre
    gem = {"id": "plc_unit_gem", "lat": 36.2512, "lng": 137.9531, "hidden_gem": 1, "area_label": "36.251, 137.953"}  # mid-cell: its centre stays in it
    rows = [
        {"id": "a", "lat": 35.0, "lng": 135.0, "hidden_gem": 0, "area_label": "Onomichi"},
        {"id": "b", "lat": 35.2, "lng": 135.4, "hidden_gem": 0, "area_label": "Onomichi"},
        {"id": "c", "lat": 36.2101, "lng": 137.9505, "hidden_gem": 0, "area_label": "36.210, 137.951"},
        gem,
        {"id": "d", "lat": 43.0, "lng": 141.0, "hidden_gem": 0, "area_label": "Not a known area"},
    ]
    conn = _Rows(rows)
    areas = service.list_areas(conn, category="food", hidden_gem=False)
    assert conn.sql[1][1:] == ["food", 0]  # first: now, for the "ended events" filter
    assert "expires_at" in conn.sql[0]
    assert areas[0] == {"label": "Onomichi", "lat": 35.1, "lng": 135.2, "count": 2}
    # Unknown labels never leak: c and the gem share a 0.1° cell, the gem at its approximate centre.
    g_lat, g_lng = approx_centre(gem)
    cell = next(a for a in areas if a["count"] == 2 and a["label"] is None)
    assert cell["lat"] == round((36.2101 + g_lat) / 2, 5) and cell["lng"] == round((137.9505 + g_lng) / 2, 5)
    assert [a["label"] for a in areas] == ["Onomichi", None, None]
    assert areas[2] == {"label": None, "lat": 43.0, "lng": 141.0, "count": 1}
