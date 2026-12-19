"""Authorization review (docs/ARCHITECTURE.md §4 "Access"): every route is classified,
signed-in-only routes refuse anonymous requests, and the owner / friend / stranger /
merchant rules hold on the sensitive resources.

The `people` fixture makes the relations: an owner, the owner's friend, a stranger to
both, and two merchant accounts (shop, other_shop), all near Ookayama.
"""
import re

import pytest
from fastapi.routing import APIRoute

from backend.app.core.security import get_current_user, get_optional_user
from backend.app.features.capsules.schemas import HEART
from backend.app.main import FEATURE_ROUTERS
from conftest import API, OOKAYAMA, at

PUBLIC = {
    ("GET", "/health"), ("GET", "/auth/config"), ("POST", "/auth/signup"), ("POST", "/auth/login"),
    ("GET", "/auth/demo-accounts"), ("POST", "/auth/demo-login"),
    ("POST", "/auth/logout"),  # always succeeds and clears the cookie, also with an expired session
}
# Everyone signs in (ARCHITECTURE §4): no content route answers an anonymous request,
# so there is no "optional sign-in" route left. Add one here only on purpose.
OPTIONAL = set()


def _calls(dependant):
    out = set()
    for dep in dependant.dependencies:
        out.add(dep.call)
        out |= _calls(dep)
    return out


def _routes():
    """{(method, path): 'public' | 'optional' | 'signed_in'} as the code actually wires it."""
    found = {}
    for router in FEATURE_ROUTERS:
        for route in router.routes:
            if not isinstance(route, APIRoute):
                continue  # the chat WebSocket: checked in test_chat.py (4401 without a session)
            calls = _calls(route.dependant)
            kind = ("signed_in" if get_current_user in calls
                    else "optional" if get_optional_user in calls else "public")
            for method in route.methods:
                found[(method, route.path)] = kind
    return found


ROUTES = _routes()
SIGNED_IN = sorted(k for k, v in ROUTES.items() if v == "signed_in")


def test_every_route_is_classified():
    """A new route must be added to PUBLIC or OPTIONAL here on purpose, or require sign-in."""
    public = {k for k, v in ROUTES.items() if v == "public"}
    optional = {k for k, v in ROUTES.items() if v == "optional"}
    assert public == PUBLIC, f"unexpected public routes: {public ^ PUBLIC}"
    assert optional == OPTIONAL, f"unexpected optional-auth routes: {optional ^ OPTIONAL}"
    assert len(SIGNED_IN) >= 30


def test_content_routes_need_a_session():
    """Discover, merchant pages, presets, area labels and chat used to answer
    anonymous requests; now they are signed-in only, so the next test covers them."""
    content = {("GET", "/places"), ("GET", "/places/areas"), ("GET", "/places/{place_id}"),
               ("GET", "/places/{place_id}/reviews"), ("GET", "/merchants/{merchant_id}"),
               ("GET", "/presets"), ("GET", "/areas/label"), ("GET", "/chat/nearby"),
               ("GET", "/chat/rooms/current"), ("GET", "/chat/rooms/{room_id}/messages")}
    assert {k: ROUTES.get(k) for k in content} == {k: "signed_in" for k in content}


def test_stamp_routes_need_a_session():
    """Stamp progress is per account (docs/API.md "stamps")."""
    stamps = {("GET", "/stamps"), ("POST", "/stamps/check")}
    assert {k: ROUTES.get(k) for k in stamps} == {k: "signed_in" for k in stamps}


@pytest.mark.parametrize("method,path", SIGNED_IN, ids=[f"{m} {p}" for m, p in SIGNED_IN])
def test_signed_in_routes_refuse_anonymous(client, method, path):
    url = API + re.sub(r"\{[^}]+\}", "x_does_not_exist", path)
    res = client.request(method, url, json={})
    assert res.status_code == 401, f"{method} {path} answered {res.status_code} without a session"


def test_bogus_session_is_anonymous(client):
    assert client.get(f"{API}/me", headers={"Authorization": "Bearer not-a-session"}).status_code == 401


@pytest.fixture
def people(make_user, make_merchant, befriend):
    """{"owner", "friend", "stranger"}: users rows (+ "headers"); "shop", "other_shop": the
    make_merchant dicts. Owner and friend are friends; the stranger knows nobody."""
    owner = make_user("Owner", home=OOKAYAMA)
    friend = make_user("Friend", home=OOKAYAMA)
    stranger = make_user("Stranger", home=OOKAYAMA)
    befriend(owner["id"], friend["id"])
    return {"owner": owner, "friend": friend, "stranger": stranger,
            "shop": make_merchant("Shop", OOKAYAMA["lat"], OOKAYAMA["lng"]),
            "other_shop": make_merchant("Other Shop", OOKAYAMA["lat"], OOKAYAMA["lng"])}


@pytest.fixture
def capsules(people, make_capsule):
    """The owner's capsules at Ookayama: {"private": id, "friends": id}."""
    owner = people["owner"]["id"]
    return {"private": make_capsule(owner, visibility="private")["id"],
            "friends": make_capsule(owner, visibility="friends")["id"]}


# ---- capsules: visibility (404) vs ownership (403) ---------------------------------------
@pytest.mark.parametrize("viewer,capsule,status", [
    ("owner", "private", 200),     # own private capsule
    ("friend", "private", 404),    # friend, but private
    ("stranger", "private", 404),  # stranger
    ("friend", "friends", 200),    # friend, friends-only
    ("stranger", "friends", 404),  # stranger, friends-only
    ("shop", "friends", 404),
])
def test_capsule_visibility(client, people, capsules, viewer, capsule, status):
    res = client.get(f"{API}/capsules/{capsules[capsule]}", params=at(OOKAYAMA), headers=people[viewer]["headers"])
    assert res.status_code == status


@pytest.mark.parametrize("viewer,status", [("friend", 403), ("stranger", 404)])
def test_only_the_author_deletes_a_capsule(client, people, capsules, viewer, status):
    res = client.delete(f"{API}/capsules/{capsules['friends']}", headers=people[viewer]["headers"])
    assert res.status_code == status


@pytest.mark.parametrize("path,body", [
    ("comments", {"body": "hi", **at(OOKAYAMA)}),
    ("reactions", {"emoji": HEART, **at(OOKAYAMA)}),
])
def test_stranger_cannot_interact_with_invisible_capsule(client, people, capsules, path, body):
    res = client.post(f"{API}/capsules/{capsules['friends']}/{path}", json=body,
                      headers=people["stranger"]["headers"])
    assert res.status_code == 404


# ---- footprints: friends only, never private, owner changes -------------------------------
@pytest.fixture
def imports(people, add_trip, db):
    """Footprint imports near Ookayama: {"<person>_<visibility>": import id}."""
    made = {}
    for person in ("owner", "friend", "stranger"):
        for visibility in ("friends", "private"):
            imp_id = add_trip(people[person]["id"], OOKAYAMA["lat"], OOKAYAMA["lng"], ["2024-05-01T03:00:00Z"])
            db.execute("UPDATE footprint_imports SET visibility = ? WHERE id = ?", (visibility, imp_id))
            made[f"{person}_{visibility}"] = imp_id
    db.commit()
    return made


def test_trails_never_include_strangers_or_private_imports(client, people, imports):
    owner = people["owner"]
    res = client.get(f"{API}/footprints", params={"user_ids": f"{owner['id']},{people['stranger']['id']}"},
                     headers=owner["headers"])
    owners = {t["user"]["id"] for t in res.json()["trails"]}
    assert people["stranger"]["id"] not in owners
    ids = {t["id"] for t in client.get(f"{API}/footprints", headers=owner["headers"]).json()["trails"]}
    assert imports["friend_friends"] in ids  # a friend's shared import is listed
    assert imports["friend_private"] not in ids and imports["stranger_friends"] not in ids


@pytest.mark.parametrize("viewer,import_key,status", [
    ("friend", "owner_friends", 403),    # friend's friends-visible import: visible, not theirs
    ("stranger", "owner_friends", 404),  # stranger: not visible
    ("friend", "owner_private", 404),    # someone's private import
])
def test_only_the_owner_changes_an_import(client, people, imports, viewer, import_key, status):
    url = f"{API}/footprints/imports/{imports[import_key]}"
    headers = people[viewer]["headers"]
    assert client.patch(url, json={"title": "hack"}, headers=headers).status_code == status
    assert client.delete(url, headers=headers).status_code == status


# ---- discover: merchant console --------------------------------------------------------
@pytest.mark.parametrize("viewer", ["owner", "other_shop"])
def test_only_the_owning_merchant_changes_a_place(client, people, make_place, viewer):
    place_id = make_place(OOKAYAMA["lat"], OOKAYAMA["lng"], merchant_id=people["shop"]["merchant_id"])
    headers = people[viewer]["headers"]
    assert client.patch(f"{API}/merchant/places/{place_id}", json={"name": "hack"},
                        headers=headers).status_code == 403
    assert client.delete(f"{API}/merchant/places/{place_id}", headers=headers).status_code == 403


@pytest.mark.parametrize("viewer", ["friend", "shop"])
def test_only_the_adder_changes_a_local_spot(client, people, make_place, viewer):
    spot = make_place(OOKAYAMA["lat"], OOKAYAMA["lng"], added_by=people["owner"]["id"],
                      reviews=[(people["owner"]["id"], 4, "local")])
    headers = people[viewer]["headers"]
    assert client.patch(f"{API}/places/{spot}", json={"name": "hack"}, headers=headers).status_code == 403
    assert client.delete(f"{API}/places/{spot}", headers=headers).status_code == 403


def test_members_have_no_merchant_console(client, people):
    headers = people["owner"]["headers"]
    assert client.get(f"{API}/merchant/me", headers=headers).status_code == 403
    body = {"name": "x", "category": "food", "description": "x", "lat": 35.0, "lng": 135.0}
    assert client.post(f"{API}/merchant/places", json=body, headers=headers).status_code == 403


# ---- users: you only ever act as yourself ---------------------------------------------------
def test_profile_updates_only_touch_the_caller(client, people):
    friend = people["friend"]["headers"]
    before = client.get(f"{API}/me", headers=friend).json()
    client.patch(f"{API}/me", json={"bio": "changed"}, headers=people["owner"]["headers"])
    assert client.get(f"{API}/me", headers=friend).json() == before


def test_cannot_accept_a_request_that_was_not_sent(client, people):
    res = client.post(f"{API}/me/friend-requests/{people['stranger']['id']}/accept",
                      headers=people["owner"]["headers"])
    assert res.status_code == 404
