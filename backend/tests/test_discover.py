"""discover feature: places, reviews, merchants, merchant dashboard (docs/API.md)."""
import pytest

from backend.app.core.areas import preset_by_id
from backend.app.core.geo import haversine_m
from backend.app.core.ids import new_id, now_iso
from backend.app.features.discover import seed as discover_seed
from backend.app.features.discover import service

API = "/api/v1"
DEMACHI = preset_by_id("kyoto_demachi")
FUSHIMI = preset_by_id("kyoto_fushimi")
HOME = preset_by_id("home_shimokita")
ONOMICHI = preset_by_id("onomichi")

PLACE_KEYS = {"id", "name", "category", "description", "lat", "lng", "area_label", "hidden_gem",
              "tags", "photo_url", "merchant", "distance_m", "review_summary", "created_at"}
SUMMARY_KEYS = {"count", "avg_rating", "local_count", "local_avg", "traveler_count", "traveler_avg"}
MERCHANT_KEYS = {"id", "owner_user_id", "name", "category", "description", "lat", "lng",
                 "address", "area_label", "place_count"}
REVIEW_KEYS = {"id", "place_id", "user", "rating", "body", "author_role", "created_at"}
USER_KEYS = {"id", "display_name", "avatar", "color", "account_type"}
SEEDED_IDS = {p["id"] for p in discover_seed.PLACES}


# ---- helpers / fixtures ------------------------------------------------------------
def get_places(client, **params):
    res = client.get(f"{API}/places", params=params)
    assert res.status_code == 200, res.text
    return res.json()["places"]


def place_body(**overrides):
    body = {
        "name": "測試小店", "category": "food", "description": "測試用的在地推薦",
        "lat": DEMACHI["lat"] + 0.001, "lng": DEMACHI["lng"], "hidden_gem": True, "tags": ["測試"],
    }
    body.update(overrides)
    return body


@pytest.fixture
def make_place(client, auth, db):
    """make_place(owner='u_m_kamo', **fields) -> Place; deleted after the test."""
    created = []

    def _make(owner="u_m_kamo", **fields):
        res = client.post(f"{API}/merchant/places", json=place_body(**fields), headers=auth(owner))
        assert res.status_code == 201, res.text
        created.append(res.json()["place"]["id"])
        return res.json()["place"]

    yield _make
    for place_id in created:
        service.delete_place(db, place_id)


@pytest.fixture
def cleanup_reviews(db):
    """Collects review ids created through the API and deletes them afterwards."""
    ids = []
    yield ids
    db.executemany("DELETE FROM reviews WHERE id = ?", [(i,) for i in ids])
    db.commit()


def post_review(client, headers, place_id, rating=5, body="很棒的地方", lat=None, lng=None):
    payload = {"rating": rating, "body": body,
               "lat": DEMACHI["lat"] if lat is None else lat,
               "lng": DEMACHI["lng"] if lng is None else lng}
    return client.post(f"{API}/places/{place_id}/reviews", json=payload, headers=headers)


# ---- GET /places ---------------------------------------------------------------------
def test_list_all_places_without_location(client):
    places = get_places(client)
    ids = {p["id"] for p in places}
    assert SEEDED_IDS <= ids
    assert all(p["distance_m"] is None for p in places)


def test_place_shape(client):
    place = next(p for p in get_places(client) if p["id"] == "plc_kamo_turtles")
    assert set(place) == PLACE_KEYS
    assert set(place["review_summary"]) == SUMMARY_KEYS
    assert place["merchant"] == {"id": "m_kamo", "name": "鴨川手沖咖啡", "category": "cafe"}
    assert place["hidden_gem"] is True
    assert isinstance(place["tags"], list) and "清晨" in place["tags"]
    assert place["area_label"] == "京都・出町柳"
    assert place["photo_url"] is None
    assert place["created_at"].endswith("Z")


def test_seed_covers_every_merchant_with_enough_places_and_reviews(client):
    per_merchant = {}
    for p in get_places(client):
        if p["id"] in SEEDED_IDS:
            per_merchant.setdefault(p["merchant"]["id"], []).append(p)
            assert 2 <= p["review_summary"]["count"] <= 5, p["id"]
    assert set(per_merchant) == {"m_kamo", "m_nishijin", "m_onomichi", "m_shimokita"}
    near_fushimi = get_places(client, lat=FUSHIMI["lat"], lng=FUSHIMI["lng"], radius_m=1500)
    assert 2 <= len([p for p in near_fushimi if p["area_label"] == "京都・伏見稻荷"]) <= 4


def test_seed_is_idempotent(db):
    before = db.execute("SELECT COUNT(*) FROM places").fetchone()[0]
    discover_seed.seed(db)
    db.commit()
    assert db.execute("SELECT COUNT(*) FROM places").fetchone()[0] == before


def test_radius_filter_sorted_by_distance(client):
    places = get_places(client, lat=DEMACHI["lat"], lng=DEMACHI["lng"], radius_m=8000)
    assert places, "expected seeded places near Demachi"
    distances = [p["distance_m"] for p in places]
    assert distances == sorted(distances)
    assert all(isinstance(d, int) and d <= 8000 for d in distances)
    assert places[0]["id"] == "plc_kamo_turtles"
    areas = {p["area_label"] for p in places}
    assert "尾道" not in areas and "東京・下北沢" not in areas
    for p in places:  # distance is the haversine distance, rounded
        assert p["distance_m"] == round(haversine_m(DEMACHI["lat"], DEMACHI["lng"], p["lat"], p["lng"]))


def test_default_radius_is_8000(client):
    default = get_places(client, lat=DEMACHI["lat"], lng=DEMACHI["lng"])
    explicit = get_places(client, lat=DEMACHI["lat"], lng=DEMACHI["lng"], radius_m=8000)
    assert [p["id"] for p in default] == [p["id"] for p in explicit]


def test_small_radius(client):
    places = get_places(client, lat=DEMACHI["lat"], lng=DEMACHI["lng"], radius_m=300)
    assert {p["id"] for p in places} >= {"plc_kamo_turtles", "plc_kamo_koharu"}
    assert all(p["distance_m"] <= 300 for p in places)


def test_bbox_corner_is_excluded_by_haversine(client, make_place):
    # ~800 m north and ~800 m east => ~1130 m away: inside the 1000 m bbox, outside the circle.
    base = {"lat": 10.0, "lng": 10.0}
    corner = make_place(lat=base["lat"] + 800 / 111320, lng=base["lng"] + 800 / (111320 * 0.9848))
    inside = get_places(client, lat=base["lat"], lng=base["lng"], radius_m=1000)
    assert corner["id"] not in {p["id"] for p in inside}
    wider = get_places(client, lat=base["lat"], lng=base["lng"], radius_m=1200)
    assert [p["id"] for p in wider] == [corner["id"]]
    assert 1100 < wider[0]["distance_m"] < 1160


def test_nowhere_returns_empty_list(client):
    assert get_places(client, lat=-45.0, lng=-120.0) == []


def test_category_filter(client):
    food = get_places(client, category="food")
    assert food and all(p["category"] == "food" for p in food)
    near_food = get_places(client, lat=HOME["lat"], lng=HOME["lng"], category="food")
    assert [p["id"] for p in near_food] == ["plc_shimo_kozo"]
    # empty category = no filter
    assert len(get_places(client, category="")) == len(get_places(client))


def test_hidden_gem_filter(client):
    gems = get_places(client, hidden_gem="true")
    others = get_places(client, hidden_gem="false")
    assert gems and all(p["hidden_gem"] for p in gems)
    assert others and not any(p["hidden_gem"] for p in others)
    assert len(gems) + len(others) == len(get_places(client))


def test_combined_filters(client):
    places = get_places(client, lat=DEMACHI["lat"], lng=DEMACHI["lng"], category="nature", hidden_gem="true")
    assert {p["id"] for p in places} >= {"plc_kamo_turtles", "plc_kamo_takano"}
    assert "plc_kamo_tadasu" not in {p["id"] for p in places}  # nature but not a hidden gem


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
def test_list_places_validation(client, params, status):
    res = client.get(f"{API}/places", params=params)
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
def test_review_summary_matches_reviews(client, place_id):
    place = client.get(f"{API}/places/{place_id}").json()["place"]
    reviews = client.get(f"{API}/places/{place_id}/reviews").json()["reviews"]
    assert place["review_summary"] == pytest.approx(_expected_summary(reviews))


def test_review_summary_local_vs_traveler_split(client):
    summary = client.get(f"{API}/places/plc_kamo_turtles").json()["place"]["review_summary"]
    assert summary["local_count"] >= 1 and summary["traveler_count"] >= 1
    assert summary["local_count"] + summary["traveler_count"] == summary["count"]
    assert summary["traveler_avg"] == pytest.approx(4.67)


def test_review_summary_empty(make_place):
    place = make_place()
    assert place["review_summary"] == {"count": 0, "avg_rating": None, "local_count": 0, "local_avg": None,
                                       "traveler_count": 0, "traveler_avg": None}


# ---- GET /places/{id} --------------------------------------------------------------------
def test_place_detail(client):
    res = client.get(f"{API}/places/plc_nishi_senbon", params={"lat": DEMACHI["lat"], "lng": DEMACHI["lng"]})
    assert res.status_code == 200
    body = res.json()
    assert set(body) == {"place", "merchant"}
    assert set(body["place"]) == PLACE_KEYS
    assert set(body["merchant"]) == MERCHANT_KEYS
    assert body["merchant"]["id"] == "m_nishijin"
    assert body["merchant"]["owner_user_id"] == "u_m_nishijin"
    assert body["merchant"]["area_label"] == "京都・西陣"
    assert 2000 < body["place"]["distance_m"] < 3500


def test_place_detail_without_location_has_null_distance(client):
    assert client.get(f"{API}/places/plc_kamo_turtles").json()["place"]["distance_m"] is None


def test_place_detail_errors(client):
    assert client.get(f"{API}/places/plc_nope").status_code == 404
    assert client.get(f"{API}/places/plc_kamo_turtles", params={"lat": 35}).status_code == 400


# ---- GET /places/{id}/reviews -------------------------------------------------------------
def test_reviews_shape_and_order(client):
    reviews = client.get(f"{API}/places/plc_kamo_turtles/reviews").json()["reviews"]
    assert len(reviews) >= 4
    assert set(reviews[0]) == REVIEW_KEYS
    assert set(reviews[0]["user"]) == USER_KEYS
    stamps = [r["created_at"] for r in reviews]
    assert stamps == sorted(stamps, reverse=True)
    assert all(r["place_id"] == "plc_kamo_turtles" for r in reviews)


@pytest.mark.parametrize("role", ["local", "traveler"])
def test_reviews_role_filter(client, role):
    all_reviews = client.get(f"{API}/places/plc_kamo_turtles/reviews").json()["reviews"]
    res = client.get(f"{API}/places/plc_kamo_turtles/reviews", params={"role": role})
    filtered = res.json()["reviews"]
    assert filtered and all(r["author_role"] == role for r in filtered)
    assert [r["id"] for r in filtered] == [r["id"] for r in all_reviews if r["author_role"] == role]


def test_reviews_errors(client):
    assert client.get(f"{API}/places/plc_kamo_turtles/reviews", params={"role": "merchant"}).status_code == 422
    assert client.get(f"{API}/places/plc_nope/reviews").status_code == 404


def test_seeded_author_roles_follow_role_rules(client):
    """Mika is local in Kyoto (home 出町柳), An is local only in 下北沢; Jay/Leo always travel."""
    def roles_of(place_id):
        reviews = client.get(f"{API}/places/{place_id}/reviews").json()["reviews"]
        return {r["user"]["id"]: r["author_role"] for r in reviews}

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
def test_post_review_requires_auth(client):
    payload = {"rating": 5, "body": "x", "lat": 35, "lng": 135}
    assert client.post(f"{API}/places/plc_kamo_turtles/reviews", json=payload).status_code == 401
    bad = {"Authorization": "Bearer nope"}
    assert client.post(f"{API}/places/plc_kamo_turtles/reviews", json=payload, headers=bad).status_code == 401


def test_post_review_merchant_forbidden(client, auth):
    res = post_review(client, auth("u_m_kamo"), "plc_kamo_turtles")
    assert res.status_code == 403
    assert "detail" in res.json()


def test_post_review_unknown_place(client, auth):
    assert post_review(client, auth("u_an"), "plc_nope").status_code == 404


@pytest.mark.parametrize("payload", [
    {"rating": 0, "body": "ok", "lat": 35, "lng": 135},
    {"rating": 6, "body": "ok", "lat": 35, "lng": 135},
    {"rating": 4.5, "body": "ok", "lat": 35, "lng": 135},
    {"rating": 5, "body": "", "lat": 35, "lng": 135},
    {"rating": 5, "body": "   \n ", "lat": 35, "lng": 135},
    {"rating": 5, "body": "字" * 1001, "lat": 35, "lng": 135},
    {"rating": 5, "body": "ok", "lng": 135},
    {"rating": 5, "body": "ok", "lat": 91, "lng": 135},
    {"body": "ok", "lat": 35, "lng": 135},
])
def test_post_review_validation(client, auth, payload):
    res = client.post(f"{API}/places/plc_kamo_turtles/reviews", json=payload, headers=auth("u_an"))
    assert res.status_code == 422


def test_post_review_local_snapshot(client, auth, cleanup_reviews):
    res = post_review(client, auth("u_mika"), "plc_kamo_koharu", rating=4, body="  今天的烤魚是鰆魚  ")
    assert res.status_code == 201, res.text
    review = res.json()["review"]
    cleanup_reviews.append(review["id"])
    assert set(review) == REVIEW_KEYS
    assert review["id"].startswith("rev_")
    assert review["author_role"] == "local"
    assert review["body"] == "今天的烤魚是鰆魚"  # trimmed
    assert review["rating"] == 4
    assert review["user"]["id"] == "u_mika" and set(review["user"]) == USER_KEYS
    assert review["created_at"].endswith("Z")
    # newest first
    first = client.get(f"{API}/places/plc_kamo_koharu/reviews").json()["reviews"][0]
    assert first["id"] == review["id"]


def test_post_review_traveler_snapshot(client, auth, cleanup_reviews):
    res = post_review(client, auth("u_an"), "plc_kamo_turtles")
    assert res.status_code == 201
    cleanup_reviews.append(res.json()["review"]["id"])
    assert res.json()["review"]["author_role"] == "traveler"


def test_post_review_role_uses_body_location(client, auth, cleanup_reviews):
    # An at home in 下北沢 -> local; the role comes from the lat/lng in the body.
    res = post_review(client, auth("u_an"), "plc_shimo_bside", lat=HOME["lat"], lng=HOME["lng"])
    assert res.status_code == 201
    cleanup_reviews.append(res.json()["review"]["id"])
    assert res.json()["review"]["author_role"] == "local"


def test_post_review_local_far_from_place_counts_as_traveler(client, auth, cleanup_reviews):
    # An is local at home in 下北沢, but a Kyoto place reviewed from Tokyo must not
    # count towards Kyoto's local stats.
    place = client.get(f"{API}/places/plc_kamo_turtles").json()["place"]
    assert haversine_m(HOME["lat"], HOME["lng"], place["lat"], place["lng"]) > service.LOCAL_REVIEW_MAX_M
    res = post_review(client, auth("u_an"), "plc_kamo_turtles", lat=HOME["lat"], lng=HOME["lng"])
    assert res.status_code == 201
    cleanup_reviews.append(res.json()["review"]["id"])
    assert res.json()["review"]["author_role"] == "traveler"


def test_post_review_frequent_place_is_local(client, auth, db, cleanup_reviews):
    """Leo (home Osaka) has footprints on 4 distinct days in Onomichi -> local (reason=frequent)."""
    imp_id = new_id("imp")
    db.execute(
        "INSERT INTO footprint_imports (id, user_id, title, source, point_count, visit_count,"
        " visibility, created_at) VALUES (?, 'u_leo', 'onomichi', 'manual', 4, 4, 'private', ?)",
        (imp_id, now_iso()),
    )
    db.executemany(
        "INSERT INTO footprint_points (import_id, user_id, lat, lng, recorded_at, kind)"
        " VALUES (?, 'u_leo', ?, ?, ?, 'visit')",
        [(imp_id, ONOMICHI["lat"], ONOMICHI["lng"], f"2024-04-0{d}T03:00:00Z") for d in (1, 2, 3, 4)],
    )
    db.commit()
    try:
        res = post_review(client, auth("u_leo"), "plc_ono_nami", lat=ONOMICHI["lat"], lng=ONOMICHI["lng"])
        assert res.status_code == 201
        cleanup_reviews.append(res.json()["review"]["id"])
        assert res.json()["review"]["author_role"] == "local"
    finally:
        db.execute("DELETE FROM footprint_imports WHERE id = ?", (imp_id,))
        db.commit()


def test_post_review_updates_summary(client, auth, make_place, cleanup_reviews):
    place = make_place()
    for user_id, rating in (("u_mika", 5), ("u_mika", 4), ("u_jay", 2)):
        res = post_review(client, auth(user_id), place["id"], rating=rating)
        assert res.status_code == 201
        cleanup_reviews.append(res.json()["review"]["id"])
    summary = client.get(f"{API}/places/{place['id']}").json()["place"]["review_summary"]
    assert summary == {"count": 3, "avg_rating": 3.67, "local_count": 2, "local_avg": 4.5,
                       "traveler_count": 1, "traveler_avg": 2.0}


def test_review_snapshot_does_not_change_when_user_moves(client, auth, db, cleanup_reviews):
    res = post_review(client, auth("u_mika"), "plc_kamo_turtles")
    review_id = res.json()["review"]["id"]
    cleanup_reviews.append(review_id)
    db.execute("UPDATE users SET home_lat = 0, home_lng = 0 WHERE id = 'u_mika'")
    db.commit()
    try:
        reviews = client.get(f"{API}/places/plc_kamo_turtles/reviews").json()["reviews"]
        assert next(r for r in reviews if r["id"] == review_id)["author_role"] == "local"
    finally:
        db.execute("UPDATE users SET home_lat = 35.0300, home_lng = 135.7720 WHERE id = 'u_mika'")
        db.commit()


# ---- GET /merchants/{id} -----------------------------------------------------------------
def test_public_merchant(client):
    res = client.get(f"{API}/merchants/m_onomichi")
    assert res.status_code == 200
    body = res.json()
    assert set(body) == {"merchant", "places"}
    merchant = body["merchant"]
    assert set(merchant) == MERCHANT_KEYS
    assert merchant["name"] == "尾道坂道書房" and merchant["category"] == "shop"
    assert merchant["owner_user_id"] == "u_m_onomichi"
    assert merchant["area_label"] == "尾道"
    assert merchant["place_count"] == len(body["places"]) >= 4
    assert all(p["merchant"]["id"] == "m_onomichi" for p in body["places"])
    assert all(set(p) == PLACE_KEYS and p["distance_m"] is None for p in body["places"])


def test_all_seeded_merchants_exist(client):
    expected = {"m_kamo": "鴨川手沖咖啡", "m_nishijin": "西陣町家茶房",
                "m_onomichi": "尾道坂道書房", "m_shimokita": "下北沢古著與唱片"}
    for merchant_id, name in expected.items():
        body = client.get(f"{API}/merchants/{merchant_id}").json()
        assert body["merchant"]["name"] == name
        assert 4 <= len([p for p in body["places"] if p["id"] in SEEDED_IDS]) <= 8


def test_public_merchant_404(client):
    assert client.get(f"{API}/merchants/m_nope").status_code == 404


# ---- GET /merchant/me ----------------------------------------------------------------------
def test_merchant_me(client, auth):
    res = client.get(f"{API}/merchant/me", headers=auth("u_m_shimokita"))
    assert res.status_code == 200
    body = res.json()
    assert body["merchant"]["id"] == "m_shimokita"
    assert body["merchant"]["owner_user_id"] == "u_m_shimokita"
    assert {p["id"] for p in body["places"]} >= {"plc_shimo_bside", "plc_shimo_kozo"}


def test_merchant_me_auth_and_permissions(client, auth):
    assert client.get(f"{API}/merchant/me").status_code == 401
    assert client.get(f"{API}/merchant/me", headers=auth("u_an")).status_code == 403


# ---- POST /merchant/places --------------------------------------------------------------------
def test_create_place(client, auth, make_place):
    before = client.get(f"{API}/merchant/me", headers=auth("u_m_kamo")).json()["merchant"]["place_count"]
    place = make_place(name="  河邊的新咖啡攤  ", category="cafe", tags=[" 早餐 ", "早餐", "", "外帶"],
                       hidden_gem=False)
    assert set(place) == PLACE_KEYS
    assert place["id"].startswith("plc_")
    assert place["name"] == "河邊的新咖啡攤"
    assert place["category"] == "cafe"
    assert place["tags"] == ["早餐", "外帶"]
    assert place["hidden_gem"] is False
    assert place["area_label"] == "京都・出町柳"
    assert place["merchant"]["id"] == "m_kamo"
    assert place["distance_m"] is None
    assert place["created_at"].endswith("Z")
    after = client.get(f"{API}/merchant/me", headers=auth("u_m_kamo")).json()
    assert after["merchant"]["place_count"] == before + 1
    assert after["places"][0]["id"] == place["id"]  # newest first
    nearby = get_places(client, lat=DEMACHI["lat"], lng=DEMACHI["lng"], radius_m=500)
    assert place["id"] in {p["id"] for p in nearby}


def test_create_place_defaults(client, auth, db):
    body = {"name": "最少欄位", "category": "other", "description": "只有必要欄位", "lat": 34.0, "lng": 133.0}
    res = client.post(f"{API}/merchant/places", json=body, headers=auth("u_m_onomichi"))
    assert res.status_code == 201
    place = res.json()["place"]
    try:
        assert place["hidden_gem"] is False and place["tags"] == []
        assert place["area_label"] == "34.000, 133.000"  # fallback label outside known areas
    finally:
        service.delete_place(db, place["id"])


def test_create_place_auth_and_permissions(client, auth):
    assert client.post(f"{API}/merchant/places", json=place_body()).status_code == 401
    assert client.post(f"{API}/merchant/places", json=place_body(), headers=auth("u_mika")).status_code == 403


@pytest.mark.parametrize("overrides", [
    {"category": "museum"},
    {"name": ""},
    {"name": "   "},
    {"name": "名" * 81},
    {"description": ""},
    {"description": "字" * 2001},
    {"lat": 100},
    {"lng": -181},
    {"tags": ["t%d" % i for i in range(11)]},
    {"tags": ["很長" * 13]},
    {"tags": "a,b"},
    {"hidden_gem": "sometimes"},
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
    res = client.patch(f"{API}/merchant/places/{place['id']}", json={"name": "改過的名字"}, headers=auth("u_m_kamo"))
    assert res.status_code == 200, res.text
    updated = res.json()["place"]
    assert set(res.json()) == {"place"}
    assert updated["name"] == "改過的名字"
    for key in ("category", "description", "lat", "lng", "tags", "hidden_gem", "area_label", "created_at"):
        assert updated[key] == place[key], key


def test_patch_place_all_fields_and_relocation(client, auth, make_place):
    place = make_place()
    changes = {"category": "nightlife", "description": "新的說明", "hidden_gem": False,
               "tags": ["夜晚", "夜晚", " 酒 "], "lat": ONOMICHI["lat"], "lng": ONOMICHI["lng"]}
    res = client.patch(f"{API}/merchant/places/{place['id']}", json=changes, headers=auth("u_m_kamo"))
    updated = res.json()["place"]
    assert updated["category"] == "nightlife"
    assert updated["description"] == "新的說明"
    assert updated["hidden_gem"] is False
    assert updated["tags"] == ["夜晚", "酒"]
    assert updated["area_label"] == "尾道"  # recomputed from the new location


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
    assert client.patch(url, json={"name": "x"}).status_code == 401
    assert client.patch(url, json={"name": "x"}, headers=auth("u_an")).status_code == 403
    assert client.patch(url, json={"name": "x"}, headers=auth("u_m_onomichi")).status_code == 403
    seeded = f"{API}/merchant/places/plc_shimo_bside"
    assert client.patch(seeded, json={"name": "x"}, headers=auth("u_m_kamo")).status_code == 403
    assert client.patch(f"{API}/merchant/places/plc_nope", json={"name": "x"},
                        headers=auth("u_m_kamo")).status_code == 404


@pytest.mark.parametrize("payload", [
    {"name": None}, {"category": None}, {"hidden_gem": None}, {"tags": None},
    {"category": "museum"}, {"name": "  "}, {"lat": 91}, {"tags": ["x"] * 3 + ["y%d" % i for i in range(10)]},
])
def test_patch_place_validation(client, auth, make_place, payload):
    place = make_place()
    res = client.patch(f"{API}/merchant/places/{place['id']}", json=payload, headers=auth("u_m_kamo"))
    assert res.status_code == 422


# ---- DELETE /merchant/places/{id} -----------------------------------------------------------------
def test_delete_place_removes_reviews(client, auth, db, make_place):
    place = make_place()
    res = post_review(client, auth("u_jay"), place["id"])
    review_id = res.json()["review"]["id"]
    url = f"{API}/merchant/places/{place['id']}"

    assert client.delete(url).status_code == 401
    assert client.delete(url, headers=auth("u_an")).status_code == 403
    assert client.delete(url, headers=auth("u_m_nishijin")).status_code == 403

    res = client.delete(url, headers=auth("u_m_kamo"))
    assert res.status_code == 200
    assert res.json() == {"ok": True}
    assert client.get(f"{API}/places/{place['id']}").status_code == 404
    assert db.execute("SELECT COUNT(*) FROM reviews WHERE id = ?", (review_id,)).fetchone()[0] == 0
    assert client.delete(url, headers=auth("u_m_kamo")).status_code == 404
