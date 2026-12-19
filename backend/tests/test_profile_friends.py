"""users feature: profile editing and friend requests (docs/API.md "users").

Every test makes its own accounts (make_user), so the changes go with them."""
import uuid

import pytest

from conftest import API, FUNABASHI, OOKAYAMA, at, context

SPOT = FUNABASHI


@pytest.fixture
def me(make_user):
    """A member homed at Ookayama."""
    return make_user("Profile Tester", home=OOKAYAMA)


@pytest.fixture
def pair(make_user):
    """Two members who are not friends (yet): (asker, other), with unique names."""
    tag = uuid.uuid4().hex[:8]
    return make_user(f"Asker {tag}"), make_user(f"Other {tag}")


def friend_ids(client, headers):
    return {f["id"] for f in client.get(f"{API}/me/friends", headers=headers).json()["friends"]}


# ---- profile ---------------------------------------------------------------------
def test_update_profile_fields(client, me):
    res = client.patch(f"{API}/me", json={"display_name": "  New Name ", "avatar": "🦊", "color": "#AABBCC",
                                          "bio": " Ramen hunter "}, headers=me["headers"])
    assert res.status_code == 200
    body = res.json()
    assert (body["display_name"], body["avatar"], body["color"], body["bio"]) == ("New Name", "🦊", "#aabbcc", "Ramen hunter")
    assert client.get(f"{API}/me", headers=me["headers"]).json()["display_name"] == "New Name"


def test_partial_update_keeps_other_fields(client, me):
    before = client.get(f"{API}/me", headers=me["headers"]).json()
    after = client.patch(f"{API}/me", json={"bio": "new bio"}, headers=me["headers"]).json()
    assert after["bio"] == "new bio"
    assert {k: after[k] for k in before if k != "bio"} == {k: before[k] for k in before if k != "bio"}


def test_set_home_makes_you_local_there_and_clear_removes_it(client, me):
    h = me["headers"]
    assert context(client, h, SPOT["lat"], SPOT["lng"])["role"] == "traveler"
    body = client.patch(f"{API}/me", json={"home": {"lat": SPOT["lat"], "lng": SPOT["lng"]}}, headers=h).json()
    assert (body["home_lat"], body["home_lng"]) == (SPOT["lat"], SPOT["lng"])
    assert body["home_label"] == "Funabashi"  # defaults to the area label
    ctx = context(client, h, SPOT["lat"], SPOT["lng"])
    assert ctx["role"] == "local" and ctx["distance_from_home_m"] == 0
    body = client.patch(f"{API}/me", json={"home": {"lat": 35.0, "lng": 135.7, "label": " My flat "}}, headers=h).json()
    assert body["home_label"] == "My flat"
    body = client.patch(f"{API}/me", json={"home": None}, headers=h).json()
    assert body["home_lat"] is None and body["home_lng"] is None and body["home_label"] is None


def test_shop_owner_switch(client, me):
    h = me["headers"]
    assert client.get(f"{API}/me", headers=h).json()["is_shop_owner"] is False
    me = client.patch(f"{API}/me", json={"is_shop_owner": True}, headers=h)
    assert me.status_code == 200 and me.json()["is_shop_owner"] is True
    assert client.get(f"{API}/me", headers=h).json()["is_shop_owner"] is True
    assert client.patch(f"{API}/me", json={"bio": "x"}, headers=h).json()["is_shop_owner"] is True  # kept
    assert client.patch(f"{API}/me", json={"is_shop_owner": False}, headers=h).json()["is_shop_owner"] is False


def test_merchants_always_are_shop_owners(client, make_merchant):
    h = make_merchant("Profile Shop")["headers"]
    assert client.get(f"{API}/me", headers=h).json()["is_shop_owner"] is True
    res = client.patch(f"{API}/me", json={"is_shop_owner": False}, headers=h)
    assert res.status_code == 409 and res.json()["detail"] == "This account is a shop"
    assert client.patch(f"{API}/me", json={"is_shop_owner": True}, headers=h).json()["is_shop_owner"] is True


@pytest.mark.parametrize("payload", [
    {"is_shop_owner": None}, {"is_shop_owner": "maybe"},
    {"display_name": "   "}, {"display_name": "x" * 41}, {"avatar": ""}, {"color": "red"},
    {"bio": "x" * 201}, {"home": {"lat": 91, "lng": 0}}, {"role": "merchant"}, {"account_type": "merchant"},
])
def test_update_profile_validation(client, me, payload):
    assert client.patch(f"{API}/me", json=payload, headers=me["headers"]).status_code == 422


# ---- search ----------------------------------------------------------------------
def test_search_users_marks_friendship_and_skips_yourself(client, make_user, befriend):
    tag = uuid.uuid4().hex[:8]
    searcher = make_user(f"Searcher {tag}")
    friend = make_user(f"Friend {tag}", home=OOKAYAMA)
    make_user(f"Stranger {tag}")
    befriend(searcher["id"], friend["id"])
    res = client.get(f"{API}/users/search", params={"q": "a"}, headers=searcher["headers"])
    assert res.status_code == 422  # too short
    users = client.get(f"{API}/users/search", params={"q": f"FRIEND {tag.upper()}"},
                       headers=searcher["headers"]).json()["users"]
    assert [u["id"] for u in users] == [friend["id"]] and users[0]["friendship"] == "friend"
    assert "home_lat" not in users[0]  # public fields only
    found = client.get(f"{API}/users/search", params={"q": tag}, headers=searcher["headers"]).json()["users"]
    assert {u["friendship"] for u in found if u["id"] != friend["id"]} == {"none"}
    assert len(found) == 2 and searcher["id"] not in {u["id"] for u in found}


def test_search_treats_wildcards_literally(client, me):
    assert client.get(f"{API}/users/search", params={"q": "%%"}, headers=me["headers"]).json()["users"] == []


# ---- friend requests ---------------------------------------------------------------
def test_request_accept_and_remove(client, pair):
    asker, other = pair
    asker_h, other_h = asker["headers"], other["headers"]
    assert other["id"] not in friend_ids(client, asker_h)
    res = client.post(f"{API}/me/friend-requests", json={"user_id": other["id"]}, headers=asker_h)
    assert res.status_code == 201 and res.json() == {"status": "requested"}
    # idempotent
    res = client.post(f"{API}/me/friend-requests", json={"user_id": other["id"]}, headers=asker_h)
    assert res.status_code == 200 and res.json() == {"status": "requested"}
    out = client.get(f"{API}/me/friend-requests", headers=asker_h).json()
    assert [r["user"]["id"] for r in out["outgoing"]] == [other["id"]] and out["incoming"] == []
    inc = client.get(f"{API}/me/friend-requests", headers=other_h).json()
    assert [r["user"]["id"] for r in inc["incoming"]] == [asker["id"]] and inc["incoming"][0]["created_at"].endswith("Z")
    search = client.get(f"{API}/users/search", params={"q": other["display_name"]}, headers=asker_h).json()["users"]
    assert search[0]["friendship"] == "outgoing"
    # not friends yet
    assert other["id"] not in friend_ids(client, asker_h)
    res = client.post(f"{API}/me/friend-requests/{asker['id']}/accept", headers=other_h)
    assert res.status_code == 200 and res.json() == {"status": "friends"}
    assert other["id"] in friend_ids(client, asker_h) and asker["id"] in friend_ids(client, other_h)
    assert client.get(f"{API}/me/friend-requests", headers=other_h).json()["incoming"] == []
    # remove (either side), both directions go
    assert client.delete(f"{API}/me/friends/{asker['id']}", headers=other_h).json() == {"ok": True}
    assert other["id"] not in friend_ids(client, asker_h) and asker["id"] not in friend_ids(client, other_h)
    assert client.delete(f"{API}/me/friends/{asker['id']}", headers=other_h).status_code == 404


def test_crossing_requests_become_friends(client, pair):
    asker, other = pair
    client.post(f"{API}/me/friend-requests", json={"user_id": other["id"]}, headers=asker["headers"])
    res = client.post(f"{API}/me/friend-requests", json={"user_id": asker["id"]}, headers=other["headers"])
    assert res.status_code == 200 and res.json() == {"status": "friends"}
    assert other["id"] in friend_ids(client, asker["headers"])


def test_decline_and_cancel(client, pair):
    asker, other = pair
    asker_h, other_h = asker["headers"], other["headers"]
    client.post(f"{API}/me/friend-requests", json={"user_id": other["id"]}, headers=asker_h)
    assert client.delete(f"{API}/me/friend-requests/{asker['id']}", headers=other_h).json() == {"ok": True}  # decline
    assert client.get(f"{API}/me/friend-requests", headers=asker_h).json()["outgoing"] == []
    client.post(f"{API}/me/friend-requests", json={"user_id": other["id"]}, headers=asker_h)
    assert client.delete(f"{API}/me/friend-requests/{other['id']}", headers=asker_h).json() == {"ok": True}  # cancel
    assert client.delete(f"{API}/me/friend-requests/{other['id']}", headers=asker_h).status_code == 404
    assert client.post(f"{API}/me/friend-requests/{asker['id']}/accept", headers=other_h).status_code == 404


@pytest.mark.parametrize("target,status", [("self", 422), ("nobody", 404), ("friend", 409)])
def test_request_errors(client, pair, befriend, target, status):
    asker, other = pair
    befriend(asker["id"], other["id"])
    user_id = {"self": asker["id"], "nobody": "u_nobody", "friend": other["id"]}[target]
    res = client.post(f"{API}/me/friend-requests", json={"user_id": user_id}, headers=asker["headers"])
    assert res.status_code == status and res.json()["detail"]


def test_new_friend_sees_friends_capsules(client, pair, make_capsule):
    """Friendship is what opens `friends` visibility: the other member can't see the
    asker's capsules until the request is accepted."""
    asker, other = pair
    asker_h, other_h = asker["headers"], other["headers"]
    capsule = make_capsule(asker["id"], visibility="friends")
    here = at(OOKAYAMA)  # where make_capsule posts it
    def other_sees():
        caps = client.get(f"{API}/capsules", params=here, headers=other_h).json()["capsules"]
        return any(c["id"] == capsule["id"] for c in caps)
    assert not other_sees()
    client.post(f"{API}/me/friend-requests", json={"user_id": other["id"]}, headers=asker_h)
    assert not other_sees()  # a request alone shares nothing
    client.post(f"{API}/me/friend-requests/{asker['id']}/accept", headers=other_h)
    assert other_sees()
