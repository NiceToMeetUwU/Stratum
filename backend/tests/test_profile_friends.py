"""users feature: profile editing and friend requests (docs/API.md "users")."""
import pytest

from backend.app.core.areas import preset_by_id
from conftest import API, context

FUSHIMI = preset_by_id("kyoto_fushimi")
PROFILE_COLUMNS = "display_name, avatar, color, bio, home_label, home_lat, home_lng, is_shop_owner"


@pytest.fixture(autouse=True)
def _restore(request):
    """These tests change seed users' profiles and friendships in the shared test
    database; put everything back afterwards so other test files see the seed."""
    if "client" not in request.fixturenames:
        yield
        return
    conn = request.getfixturevalue("db")
    users = conn.execute(f"SELECT id, {PROFILE_COLUMNS} FROM users").fetchall()
    friends = conn.execute("SELECT user_id, friend_id, created_at FROM friendships").fetchall()
    conn.commit()
    yield
    conn.rollback()
    conn.execute("DELETE FROM friend_requests")
    conn.execute("DELETE FROM friendships")
    conn.executemany("INSERT INTO friendships (user_id, friend_id, created_at) VALUES (?, ?, ?)",
                     [(f["user_id"], f["friend_id"], f["created_at"]) for f in friends])
    conn.executemany(
        "UPDATE users SET display_name = ?, avatar = ?, color = ?, bio = ?, home_label = ?,"
        " home_lat = ?, home_lng = ?, is_shop_owner = ? WHERE id = ?",
        [(u["display_name"], u["avatar"], u["color"], u["bio"], u["home_label"],
          u["home_lat"], u["home_lng"], u["is_shop_owner"], u["id"]) for u in users])
    conn.commit()


def friend_ids(client, headers):
    return {f["id"] for f in client.get(f"{API}/me/friends", headers=headers).json()["friends"]}


# ---- profile ---------------------------------------------------------------------
def test_update_profile_fields(client, auth):
    res = client.patch(f"{API}/me", json={"display_name": "  An K. ", "avatar": "🦊", "color": "#AABBCC",
                                          "bio": " Ramen hunter "}, headers=auth("u_an"))
    assert res.status_code == 200
    me = res.json()
    assert (me["display_name"], me["avatar"], me["color"], me["bio"]) == ("An K.", "🦊", "#aabbcc", "Ramen hunter")
    assert client.get(f"{API}/me", headers=auth("u_an")).json()["display_name"] == "An K."


def test_partial_update_keeps_other_fields(client, auth):
    before = client.get(f"{API}/me", headers=auth("u_an")).json()
    after = client.patch(f"{API}/me", json={"bio": "new bio"}, headers=auth("u_an")).json()
    assert after["bio"] == "new bio"
    assert {k: after[k] for k in before if k != "bio"} == {k: before[k] for k in before if k != "bio"}


def test_set_home_makes_you_local_there_and_clear_removes_it(client, auth):
    h = auth("u_an")
    me = client.patch(f"{API}/me", json={"home": {"lat": FUSHIMI["lat"], "lng": FUSHIMI["lng"]}}, headers=h).json()
    assert (me["home_lat"], me["home_lng"]) == (FUSHIMI["lat"], FUSHIMI["lng"])
    assert me["home_label"]  # defaults to the area label
    ctx = context(client, h, FUSHIMI["lat"], FUSHIMI["lng"])
    assert ctx["role"] == "local" and ctx["distance_from_home_m"] == 0
    me = client.patch(f"{API}/me", json={"home": {"lat": 35.0, "lng": 135.7, "label": " My flat "}}, headers=h).json()
    assert me["home_label"] == "My flat"
    me = client.patch(f"{API}/me", json={"home": None}, headers=h).json()
    assert me["home_lat"] is None and me["home_lng"] is None and me["home_label"] is None


def test_shop_owner_switch(client, auth):
    h = auth("u_an")
    assert client.get(f"{API}/me", headers=h).json()["is_shop_owner"] is False
    me = client.patch(f"{API}/me", json={"is_shop_owner": True}, headers=h)
    assert me.status_code == 200 and me.json()["is_shop_owner"] is True
    assert client.get(f"{API}/me", headers=h).json()["is_shop_owner"] is True
    assert client.patch(f"{API}/me", json={"bio": "x"}, headers=h).json()["is_shop_owner"] is True  # kept
    assert client.patch(f"{API}/me", json={"is_shop_owner": False}, headers=h).json()["is_shop_owner"] is False


def test_merchants_always_are_shop_owners(client, auth):
    h = auth("u_m_kamo")
    assert client.get(f"{API}/me", headers=h).json()["is_shop_owner"] is True
    res = client.patch(f"{API}/me", json={"is_shop_owner": False}, headers=h)
    assert res.status_code == 409 and res.json()["detail"] == "This account is a shop"
    assert client.patch(f"{API}/me", json={"is_shop_owner": True}, headers=h).json()["is_shop_owner"] is True


@pytest.mark.parametrize("payload", [
    {"is_shop_owner": None}, {"is_shop_owner": "maybe"},
    {"display_name": "   "}, {"display_name": "x" * 41}, {"avatar": ""}, {"color": "red"},
    {"bio": "x" * 201}, {"home": {"lat": 91, "lng": 0}}, {"role": "merchant"}, {"account_type": "merchant"},
])
def test_update_profile_validation(client, auth, payload):
    assert client.patch(f"{API}/me", json=payload, headers=auth("u_an")).status_code == 422


# ---- search ----------------------------------------------------------------------
def test_search_users_marks_friendship_and_skips_yourself(client, auth):
    res = client.get(f"{API}/users/search", params={"q": "a"}, headers=auth("u_an"))
    assert res.status_code == 422  # too short
    users = client.get(f"{API}/users/search", params={"q": "MIK"}, headers=auth("u_an")).json()["users"]
    assert [u["id"] for u in users] == ["u_mika"] and users[0]["friendship"] == "friend"
    assert "home_lat" not in users[0]  # public fields only
    names = {u["id"] for u in client.get(f"{API}/users/search", params={"q": "an"}, headers=auth("u_an")).json()["users"]}
    assert "u_an" not in names


def test_search_treats_wildcards_literally(client, auth):
    assert client.get(f"{API}/users/search", params={"q": "%%"}, headers=auth("u_an")).json()["users"] == []


# ---- friend requests ---------------------------------------------------------------
def test_request_accept_and_remove(client, auth):
    an, leo = auth("u_an"), auth("u_leo")
    assert "u_leo" not in friend_ids(client, an)
    res = client.post(f"{API}/me/friend-requests", json={"user_id": "u_leo"}, headers=an)
    assert res.status_code == 201 and res.json() == {"status": "requested"}
    # idempotent
    res = client.post(f"{API}/me/friend-requests", json={"user_id": "u_leo"}, headers=an)
    assert res.status_code == 200 and res.json() == {"status": "requested"}
    out = client.get(f"{API}/me/friend-requests", headers=an).json()
    assert [r["user"]["id"] for r in out["outgoing"]] == ["u_leo"] and out["incoming"] == []
    inc = client.get(f"{API}/me/friend-requests", headers=leo).json()
    assert [r["user"]["id"] for r in inc["incoming"]] == ["u_an"] and inc["incoming"][0]["created_at"].endswith("Z")
    search = client.get(f"{API}/users/search", params={"q": "leo"}, headers=an).json()["users"]
    assert search[0]["friendship"] == "outgoing"
    # not friends yet
    assert "u_leo" not in friend_ids(client, an)
    res = client.post(f"{API}/me/friend-requests/u_an/accept", headers=leo)
    assert res.status_code == 200 and res.json() == {"status": "friends"}
    assert "u_leo" in friend_ids(client, an) and "u_an" in friend_ids(client, leo)
    assert client.get(f"{API}/me/friend-requests", headers=leo).json()["incoming"] == []
    # remove (either side), both directions go
    assert client.delete(f"{API}/me/friends/u_an", headers=leo).json() == {"ok": True}
    assert "u_leo" not in friend_ids(client, an) and "u_an" not in friend_ids(client, leo)
    assert client.delete(f"{API}/me/friends/u_an", headers=leo).status_code == 404


def test_crossing_requests_become_friends(client, auth):
    client.post(f"{API}/me/friend-requests", json={"user_id": "u_leo"}, headers=auth("u_an"))
    res = client.post(f"{API}/me/friend-requests", json={"user_id": "u_an"}, headers=auth("u_leo"))
    assert res.status_code == 200 and res.json() == {"status": "friends"}
    assert "u_leo" in friend_ids(client, auth("u_an"))


def test_decline_and_cancel(client, auth):
    an, leo = auth("u_an"), auth("u_leo")
    client.post(f"{API}/me/friend-requests", json={"user_id": "u_leo"}, headers=an)
    assert client.delete(f"{API}/me/friend-requests/u_an", headers=leo).json() == {"ok": True}  # decline
    assert client.get(f"{API}/me/friend-requests", headers=an).json()["outgoing"] == []
    client.post(f"{API}/me/friend-requests", json={"user_id": "u_leo"}, headers=an)
    assert client.delete(f"{API}/me/friend-requests/u_leo", headers=an).json() == {"ok": True}  # cancel
    assert client.delete(f"{API}/me/friend-requests/u_leo", headers=an).status_code == 404
    assert client.post(f"{API}/me/friend-requests/u_an/accept", headers=leo).status_code == 404


@pytest.mark.parametrize("target,status", [("u_an", 422), ("u_nobody", 404), ("u_jay", 409)])
def test_request_errors(client, auth, target, status):
    res = client.post(f"{API}/me/friend-requests", json={"user_id": target}, headers=auth("u_an"))
    assert res.status_code == status and res.json()["detail"]


def test_new_friend_sees_friends_capsules(client, auth):
    """Friendship is what opens `friends` visibility: Leo can't see An's capsules until accepted."""
    an, leo = auth("u_an"), auth("u_leo")
    home = {"lat": 35.6618, "lng": 139.6681}
    def leo_sees():
        caps = client.get(f"{API}/capsules", params=home, headers=leo).json()["capsules"]
        return any(c["user"]["id"] == "u_an" and c["visibility"] == "friends" for c in caps)
    assert not leo_sees()
    client.post(f"{API}/me/friend-requests", json={"user_id": "u_leo"}, headers=an)
    assert not leo_sees()  # a request alone shares nothing
    client.post(f"{API}/me/friend-requests/u_an/accept", headers=leo)
    assert leo_sees()
