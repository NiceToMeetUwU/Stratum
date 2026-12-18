"""users feature: endpoints + role rules (docs/ARCHITECTURE.md §1, docs/API.md)."""
import pytest

from backend.app.core import config
from backend.app.core.areas import PRESETS, preset_by_id
from backend.app.core.geo import downsample, haversine_m
from backend.app.core.ids import new_id, now_iso, parse_iso
from backend.app.features.users.role_service import decide_role
from conftest import session_token

API = "/api/v1"
HOME = preset_by_id("home_shimokita")
DEMACHI = preset_by_id("kyoto_demachi")


def context(client, headers, lat, lng):
    res = client.get(f"{API}/me/context", params={"lat": lat, "lng": lng}, headers=headers)
    assert res.status_code == 200, res.text
    return res.json()


# ---- public endpoints ------------------------------------------------------
def test_health(client):
    res = client.get(f"{API}/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok", "version": config.APP_VERSION}


def test_demo_accounts_members_first(client):
    accounts = client.get(f"{API}/auth/demo-accounts").json()["accounts"]
    ids = [a["id"] for a in accounts]
    assert ids[:7] == ["u_an", "u_jay", "u_mika", "u_leo", "u_sora", "u_noor", "u_elena"]
    # The second cast (seed/kanto) follows the first; merchants come last.
    assert ids[7:15] == ["u_tomas", "u_haru", "u_yui", "u_kenji", "u_daichi", "u_aoi", "u_megan", "u_sam"]
    assert set(ids[15:]) == {"u_m_kamo", "u_m_nishijin", "u_m_onomichi", "u_m_shimokita", "u_m_fushimi",
                             "u_m_ookayama", "u_m_jiyugaoka", "u_m_funabashi"}
    assert all(a["account_type"] == "member" for a in accounts[:15])
    assert all(a["account_type"] == "merchant" for a in accounts[15:])
    assert set(accounts[0]) == {"id", "display_name", "avatar", "color", "account_type"}
    assert accounts[0]["color"] == "#2563eb"


def test_demo_login_sets_cookie_and_returns_user_me(client):
    res = client.post(f"{API}/auth/demo-login", json={"user_id": "u_an"})
    assert res.status_code == 200
    body = res.json()
    assert "token" not in body and session_token(client, res)
    assert body["user"]["id"] == "u_an"
    assert body["user"]["home_label"] == "Tokyo · Shimokitazawa"
    assert body["user"]["home_lat"] == pytest.approx(35.6618)


def test_demo_login_unknown_user_404(client):
    res = client.post(f"{API}/auth/demo-login", json={"user_id": "u_nobody"})
    assert res.status_code == 404
    assert "detail" in res.json()


def test_demo_login_validation_422(client):
    assert client.post(f"{API}/auth/demo-login", json={}).status_code == 422


def test_presets(client):
    presets = client.get(f"{API}/presets").json()["presets"]
    assert [p["id"] for p in presets] == [
        "home_shimokita", "kyoto_demachi", "kyoto_fushimi", "kyoto_nishijin", "onomichi",
        "tokyo_ookayama", "tokyo_jiyugaoka", "funabashi",
    ]
    assert presets == PRESETS


def test_area_label_known_and_fallback(client):
    res = client.get(f"{API}/areas/label", params={"lat": 35.0301, "lng": 135.7721})
    assert res.json() == {"area_label": "Kyoto · Demachiyanagi"}
    res = client.get(f"{API}/areas/label", params={"lat": 10.5, "lng": -150.25})
    assert res.json() == {"area_label": "10.500, -150.250"}


def test_area_label_validation(client):
    assert client.get(f"{API}/areas/label", params={"lat": 95, "lng": 0}).status_code == 422
    assert client.get(f"{API}/areas/label").status_code == 422


# ---- auth-protected endpoints -----------------------------------------------
@pytest.mark.parametrize("path", ["/me", "/me/friends", "/me/context?lat=35&lng=135"])
def test_protected_endpoints_require_auth(client, path):
    assert client.get(API + path).status_code == 401
    bad = {"Authorization": "Bearer not-a-real-token"}
    assert client.get(API + path, headers=bad).status_code == 401


def test_me(client, auth):
    me = client.get(f"{API}/me", headers=auth("u_mika")).json()
    assert me["id"] == "u_mika"
    assert me["account_type"] == "member"
    assert me["home_label"] == "Kyoto · Demachiyanagi"
    assert set(me) == {"id", "display_name", "avatar", "color", "account_type",
                       "home_label", "home_lat", "home_lng", "bio"}


def test_friends(client, auth):
    friends = client.get(f"{API}/me/friends", headers=auth("u_an")).json()["friends"]
    assert sorted(f["id"] for f in friends) == ["u_jay", "u_mika"]
    jay_friends = client.get(f"{API}/me/friends", headers=auth("u_jay")).json()["friends"]
    assert sorted(f["id"] for f in jay_friends) == ["u_an", "u_mika"]
    leo_friends = client.get(f"{API}/me/friends", headers=auth("u_leo")).json()["friends"]
    assert leo_friends == []


# ---- role rules ---------------------------------------------------------------
def test_an_at_home_is_local(client, auth):
    ctx = context(client, auth("u_an"), HOME["lat"], HOME["lng"])
    assert ctx["role"] == "local" and ctx["reason"] == "home"
    assert ctx["distance_from_home_m"] == 0
    assert ctx["area_label"] == "Tokyo · Shimokitazawa"
    assert ctx["home_label"] == "Tokyo · Shimokitazawa"


def test_an_in_kyoto_is_traveler(client, auth):
    ctx = context(client, auth("u_an"), DEMACHI["lat"], DEMACHI["lng"])
    assert ctx["role"] == "traveler" and ctx["reason"] == "away"
    assert ctx["area_label"] == "Kyoto · Demachiyanagi"
    assert isinstance(ctx["distance_from_home_m"], int)
    assert 350_000 < ctx["distance_from_home_m"] < 400_000


def test_mika_in_kyoto_is_local(client, auth):
    ctx = context(client, auth("u_mika"), DEMACHI["lat"], DEMACHI["lng"])
    assert ctx["role"] == "local" and ctx["reason"] == "home"


def test_jay_in_kyoto_is_traveler(client, auth):
    # Jay's seeded Kyoto trip spans only 3 days (< FREQUENT_MIN_DAYS).
    ctx = context(client, auth("u_jay"), 34.9671, 135.7727)
    assert ctx["role"] == "traveler"


@pytest.mark.parametrize("lat,lng", [(DEMACHI["lat"], DEMACHI["lng"]), (HOME["lat"], HOME["lng"])])
def test_merchant_is_always_merchant(client, auth, lat, lng):
    ctx = context(client, auth("u_m_kamo"), lat, lng)
    assert ctx["role"] == "merchant" and ctx["reason"] == "merchant"
    assert ctx["distance_from_home_m"] is None


def test_home_radius_boundary(client, auth):
    # ~4.4 km north of home -> still local; ~5.6 km -> not home.
    inside = context(client, auth("u_an"), HOME["lat"] + 0.04, HOME["lng"])
    outside = context(client, auth("u_an"), HOME["lat"] + 0.05, HOME["lng"])
    assert inside["reason"] == "home"
    assert outside["role"] == "traveler"


def _insert_trip(conn, user_id, lat, lng, timestamps):
    """Insert one footprint import with a visit point per timestamp; returns import id."""
    imp_id = new_id("imp")
    conn.execute(
        "INSERT INTO footprint_imports (id, user_id, title, source, started_at, ended_at,"
        " point_count, visit_count, visibility, created_at)"
        " VALUES (?, ?, 'test trip', 'manual', ?, ?, ?, ?, 'private', ?)",
        (imp_id, user_id, timestamps[0], timestamps[-1], len(timestamps), len(timestamps), now_iso()),
    )
    conn.executemany(
        "INSERT INTO footprint_points (import_id, user_id, lat, lng, recorded_at, kind, place_name)"
        " VALUES (?, ?, ?, ?, ?, 'visit', NULL)",
        [(imp_id, user_id, lat, lng, t) for t in timestamps],
    )
    conn.commit()
    return imp_id


def test_frequent_place_rule(client, auth, db):
    sapporo = (43.0618, 141.3545)   # far from Leo's home in Osaka
    hakodate = (41.7687, 140.7288)
    four_days = ["2024-05-0%dT03:00:00Z" % d for d in (1, 2, 3, 4)] + ["2024-05-01T09:00:00Z"]
    three_days = ["2024-06-0%dT03:00:00Z" % d for d in (1, 2, 3)] + ["2024-06-03T10:00:00Z"]
    imports = [
        _insert_trip(db, "u_leo", *sapporo, four_days),
        _insert_trip(db, "u_leo", *hakodate, three_days),
        # a 4th Hakodate day, but ~3 km away (outside FREQUENT_RADIUS_M) -> must not count
        _insert_trip(db, "u_leo", hakodate[0] + 0.027, hakodate[1], ["2024-06-09T03:00:00Z"]),
    ]
    try:
        # query ~500 m from the Sapporo points: still within FREQUENT_RADIUS_M
        ctx = context(client, auth("u_leo"), sapporo[0] + 0.0045, sapporo[1])
        assert ctx["role"] == "local" and ctx["reason"] == "frequent"
        assert ctx["distance_from_home_m"] > config.HOME_RADIUS_M

        ctx = context(client, auth("u_leo"), *hakodate)
        assert ctx["role"] == "traveler" and ctx["reason"] == "away"

        # another user's footprints never make you local
        ctx = context(client, auth("u_an"), *sapporo)
        assert ctx["role"] == "traveler"
    finally:
        for imp_id in imports:  # points cascade
            db.execute("DELETE FROM footprint_imports WHERE id = ?", (imp_id,))
        db.commit()


def test_decide_role_pure():
    assert decide_role("merchant", 0, 10) == ("merchant", "merchant")
    assert decide_role("member", 4999, 0) == ("local", "home")
    assert decide_role("member", None, 4) == ("local", "frequent")
    assert decide_role("member", 10_000, 3) == ("traveler", "away")


# ---- core helpers this feature relies on --------------------------------------
def test_core_helpers():
    assert new_id("plc").startswith("plc_") and len(new_id("plc")) == 16
    ts = now_iso()
    assert ts.endswith("Z")
    assert parse_iso(ts).tzinfo is not None
    assert parse_iso("2023-11-18T09:00:00Z").hour == 9
    assert haversine_m(35.0, 135.0, 35.0, 135.0) == 0
    assert 110_000 < haversine_m(35.0, 135.0, 36.0, 135.0) < 112_000

    pts = [{"kind": "path", "i": i} for i in range(100)]
    pts[50]["kind"] = "visit"
    thinned = downsample(pts, 10)
    assert len(thinned) == 10
    assert pts[50] in thinned and thinned[0] is pts[0] and thinned[-1] is pts[-1]
    assert [p["i"] for p in thinned] == sorted(p["i"] for p in thinned)
