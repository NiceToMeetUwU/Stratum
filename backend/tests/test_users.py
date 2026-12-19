"""users feature: endpoints + role rules (docs/ARCHITECTURE.md §1, docs/API.md)."""
import pytest

from backend.app.core import config
from backend.app.core.areas import PRESETS
from backend.app.core.geo import offset_point
from backend.app.features.users.role_service import decide_role
from conftest import ADMIN_ID, API, FUNABASHI, OOKAYAMA, context, demo_login, session_token

HOME = OOKAYAMA     # the home of the test members below
AWAY = FUNABASHI    # about 30 km from HOME: outside HOME_RADIUS_M
SAPPORO = (43.0618, 141.3545)


@pytest.fixture
def local(make_user):
    """A member homed at HOME."""
    return make_user("Local", home=HOME)


# ---- public endpoints ------------------------------------------------------
def test_health(client):
    res = client.get(f"{API}/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok", "version": config.APP_VERSION}


def test_demo_accounts_members_first(client, make_user, make_merchant):
    shop = make_merchant("Demo Shop")["user"]
    first, second = make_user("First Member"), make_user("Second Member")
    accounts = client.get(f"{API}/auth/demo-accounts").json()["accounts"]
    ids = [a["id"] for a in accounts]
    # Members first (in creation order), merchants last; the seeded admin is the oldest member.
    assert ids[0] == ADMIN_ID
    assert ids.index(first["id"]) < ids.index(second["id"]) < ids.index(shop["id"])
    kinds = [a["account_type"] for a in accounts]
    assert kinds == sorted(kinds, key=lambda k: k == "merchant")
    assert set(accounts[0]) == {"id", "display_name", "avatar", "color", "account_type"}
    assert (accounts[0]["display_name"], accounts[0]["color"]) == ("Stratum", "#0f766e")


def test_demo_login_sets_cookie_and_returns_user_me(client, local):
    res = demo_login(client, local["id"])
    body = res.json()
    assert session_token(client, res)  # cookie only; test_sessions checks the body has no token
    assert body["user"]["id"] == local["id"]
    assert body["user"]["home_label"] == "Tokyo · Ookayama"
    assert body["user"]["home_lat"] == pytest.approx(HOME["lat"])


def test_demo_login_unknown_user_404(client):
    res = client.post(f"{API}/auth/demo-login", json={"user_id": "u_nobody"})
    assert res.status_code == 404
    assert "detail" in res.json()


def test_demo_login_validation_422(client):
    assert client.post(f"{API}/auth/demo-login", json={}).status_code == 422


def test_presets(client, make_user):
    developer = make_user("Developer", developer=True)
    presets = client.get(f"{API}/presets", headers=developer["headers"]).json()["presets"]
    assert [p["id"] for p in presets] == ["tokyo_ookayama", "tokyo_jiyugaoka", "tokyo_shibuya", "funabashi"]
    assert presets == PRESETS


def test_area_label_known_and_fallback(client, visitor):
    res = client.get(f"{API}/areas/label", params={"lat": 35.6075, "lng": 139.6856}, headers=visitor)
    assert res.json() == {"area_label": "Tokyo · Ookayama"}
    res = client.get(f"{API}/areas/label", params={"lat": 10.5, "lng": -150.25}, headers=visitor)
    assert res.json() == {"area_label": "10.500, -150.250"}


def test_area_label_validation(client, visitor):
    assert client.get(f"{API}/areas/label", params={"lat": 95, "lng": 0}, headers=visitor).status_code == 422
    assert client.get(f"{API}/areas/label", headers=visitor).status_code == 422


def test_me(client, make_user):
    user = make_user("Me", home=FUNABASHI, developer=True)
    me = client.get(f"{API}/me", headers=user["headers"]).json()
    assert me["id"] == user["id"]
    assert me["account_type"] == "member"
    assert me["home_label"] == "Funabashi"
    assert set(me) == {"id", "display_name", "avatar", "color", "account_type",
                       "home_label", "home_lat", "home_lng", "bio", "is_shop_owner",
                       "is_developer", "is_curator"}
    assert me["is_shop_owner"] is False
    assert me["is_developer"] is True
    assert me["is_curator"] is False


def test_curator_is_local_everywhere(client, make_user):
    curator = make_user("Curator", home=HOME, curator=True)
    assert client.get(f"{API}/me", headers=curator["headers"]).json()["is_curator"] is True
    ctx = context(client, curator["headers"], *SAPPORO)
    assert ctx["role"] == "local" and ctx["reason"] == "curator"
    assert ctx["distance_from_home_m"] > config.HOME_RADIUS_M


def test_friends(client, make_user, befriend):
    a, b, c, stranger = (make_user(n) for n in ("Friend A", "Friend B", "Friend C", "Stranger"))
    befriend(a["id"], b["id"])
    befriend(a["id"], c["id"])
    befriend(b["id"], c["id"])
    friends = client.get(f"{API}/me/friends", headers=a["headers"]).json()["friends"]
    assert sorted(f["id"] for f in friends) == sorted([b["id"], c["id"]])
    b_friends = client.get(f"{API}/me/friends", headers=b["headers"]).json()["friends"]
    assert sorted(f["id"] for f in b_friends) == sorted([a["id"], c["id"]])
    assert client.get(f"{API}/me/friends", headers=stranger["headers"]).json()["friends"] == []


# ---- role rules ---------------------------------------------------------------
def test_local_at_home_is_local(client, local):
    ctx = context(client, local["headers"], HOME["lat"], HOME["lng"])
    assert ctx["role"] == "local" and ctx["reason"] == "home"
    assert ctx["distance_from_home_m"] == 0
    assert ctx["area_label"] == "Tokyo · Ookayama"
    assert ctx["home_label"] == "Tokyo · Ookayama"


def test_local_far_from_home_is_traveler(client, local):
    ctx = context(client, local["headers"], AWAY["lat"], AWAY["lng"])
    assert ctx["role"] == "traveler" and ctx["reason"] == "away"
    assert ctx["area_label"] == "Funabashi"
    assert isinstance(ctx["distance_from_home_m"], int)
    assert 25_000 < ctx["distance_from_home_m"] < 35_000


def test_member_homed_there_is_local(client, make_user):
    resident = make_user("Resident", home=AWAY)
    ctx = context(client, resident["headers"], AWAY["lat"], AWAY["lng"])
    assert ctx["role"] == "local" and ctx["reason"] == "home"


def test_short_trip_keeps_you_a_traveler(client, local, add_trip):
    # A trip spanning only 3 days (< FREQUENT_MIN_DAYS).
    days = ["2024-03-0%dT03:00:00Z" % d for d in (1, 2, 3)]
    add_trip(local["id"], AWAY["lat"], AWAY["lng"], days)
    ctx = context(client, local["headers"], AWAY["lat"], AWAY["lng"])
    assert ctx["role"] == "traveler"


@pytest.mark.parametrize("lat,lng", [(AWAY["lat"], AWAY["lng"]), (HOME["lat"], HOME["lng"])])
def test_merchant_is_always_merchant(client, make_merchant, lat, lng):
    shop = make_merchant("Role Shop", HOME["lat"], HOME["lng"])
    ctx = context(client, shop["headers"], lat, lng)
    assert ctx["role"] == "merchant" and ctx["reason"] == "merchant"
    assert ctx["distance_from_home_m"] is None


def test_home_radius_boundary(client, local):
    # 400 m inside HOME_RADIUS_M north of home -> still local; 600 m beyond -> not home.
    inside = offset_point(HOME["lat"], HOME["lng"], config.HOME_RADIUS_M - 400, 0.0)
    outside = offset_point(HOME["lat"], HOME["lng"], config.HOME_RADIUS_M + 600, 0.0)
    assert context(client, local["headers"], *inside)["reason"] == "home"
    assert context(client, local["headers"], *outside)["role"] == "traveler"


def test_frequent_place_rule(client, make_user, add_trip):
    traveler, other = make_user("Traveler", home=HOME), make_user("Other Traveler", home=HOME)
    sapporo = SAPPORO               # far from the travelers' home
    hakodate = (41.7687, 140.7288)
    four_days = ["2024-05-0%dT03:00:00Z" % d for d in (1, 2, 3, 4)] + ["2024-05-01T09:00:00Z"]
    three_days = ["2024-06-0%dT03:00:00Z" % d for d in (1, 2, 3)] + ["2024-06-03T10:00:00Z"]
    add_trip(traveler["id"], *sapporo, four_days)
    add_trip(traveler["id"], *hakodate, three_days)
    # a 4th Hakodate day, but ~3 km away (outside FREQUENT_RADIUS_M) -> must not count
    add_trip(traveler["id"], hakodate[0] + 0.027, hakodate[1], ["2024-06-09T03:00:00Z"])

    # query ~500 m from the Sapporo points: still within FREQUENT_RADIUS_M
    ctx = context(client, traveler["headers"], sapporo[0] + 0.0045, sapporo[1])
    assert ctx["role"] == "local" and ctx["reason"] == "frequent"
    assert ctx["distance_from_home_m"] > config.HOME_RADIUS_M

    ctx = context(client, traveler["headers"], *hakodate)
    assert ctx["role"] == "traveler" and ctx["reason"] == "away"

    # another user's footprints never make you local
    ctx = context(client, other["headers"], *sapporo)
    assert ctx["role"] == "traveler"


def test_decide_role_pure():
    assert decide_role("merchant", 0, 10) == ("merchant", "merchant")
    assert decide_role("member", config.HOME_RADIUS_M - 1, 0) == ("local", "home")
    assert decide_role("member", None, 4) == ("local", "frequent")
    assert decide_role("member", config.HOME_RADIUS_M + 1, 3) == ("traveler", "away")
    # A curator is a local everywhere; a merchant stays a merchant.
    far = config.HOME_RADIUS_M * 100
    assert decide_role("member", far, 0, True) == ("local", "curator")
    assert decide_role("member", None, 0, True) == ("local", "curator")
    assert decide_role("merchant", far, 0, True) == ("merchant", "merchant")
