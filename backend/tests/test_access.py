"""Authorization review (docs/ARCHITECTURE.md §4 "Access"): every route is classified,
signed-in-only routes refuse anonymous requests, and the owner / friend / stranger /
merchant rules hold on the sensitive resources.

Seed relations: An, Jay and Mika are friends with each other; Leo is a stranger to all
three. u_m_kamo and u_m_nishijin are merchant accounts.
"""
import re

import pytest
from fastapi.routing import APIRoute

from backend.app.core.security import get_current_user, get_optional_user
from backend.app.features.capsules.schemas import HEART
from backend.app.main import FEATURE_ROUTERS
from conftest import API

PUBLIC = {
    ("GET", "/health"), ("GET", "/auth/config"), ("POST", "/auth/signup"), ("POST", "/auth/login"),
    ("POST", "/auth/callback"), ("GET", "/auth/demo-accounts"), ("POST", "/auth/demo-login"),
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


# ---- capsules: visibility (404) vs ownership (403) ---------------------------------------
@pytest.mark.parametrize("viewer,capsule,status", [
    ("u_an", "cap_an_future", 200),     # own private capsule
    ("u_jay", "cap_an_future", 404),    # friend, but private
    ("u_leo", "cap_an_future", 404),    # stranger
    ("u_jay", "cap_an_onomichi", 200),  # friend, friends-only
    ("u_leo", "cap_an_onomichi", 404),  # stranger, friends-only
    ("u_m_kamo", "cap_an_onomichi", 404),
])
def test_capsule_visibility(client, auth, viewer, capsule, status):
    res = client.get(f"{API}/capsules/{capsule}", params={"lat": 35.66, "lng": 139.67}, headers=auth(viewer))
    assert res.status_code == status


@pytest.mark.parametrize("viewer,status", [("u_jay", 403), ("u_leo", 404)])
def test_only_the_author_deletes_a_capsule(client, auth, viewer, status):
    assert client.delete(f"{API}/capsules/cap_an_onomichi", headers=auth(viewer)).status_code == status


@pytest.mark.parametrize("path,body", [
    ("comments", {"body": "hi", "lat": 34.4095, "lng": 133.2045}),
    ("reactions", {"emoji": HEART, "lat": 34.4095, "lng": 133.2045}),
])
def test_stranger_cannot_interact_with_invisible_capsule(client, auth, path, body):
    assert client.post(f"{API}/capsules/cap_an_onomichi/{path}", json=body, headers=auth("u_leo")).status_code == 404


# ---- footprints: friends only, never private, owner changes -------------------------------
def test_trails_never_include_strangers_or_private_imports(client, auth):
    res = client.get(f"{API}/footprints", params={"user_ids": "u_an,u_leo"}, headers=auth("u_an"))
    owners = {t["user"]["id"] for t in res.json()["trails"]}
    assert "u_leo" not in owners
    ids = {t["id"] for t in client.get(f"{API}/footprints", headers=auth("u_an")).json()["trails"]}
    assert "imp_leo_kobe_priv" not in ids


@pytest.mark.parametrize("viewer,import_id,status", [
    ("u_an", "imp_jay_kyoto2023", 403),   # friend's friends-visible import: visible, not theirs
    ("u_leo", "imp_jay_kyoto2023", 404),  # stranger: not visible
    ("u_an", "imp_leo_kobe_priv", 404),   # someone's private import
])
def test_only_the_owner_changes_an_import(client, auth, viewer, import_id, status):
    url = f"{API}/footprints/imports/{import_id}"
    assert client.patch(url, json={"title": "hack"}, headers=auth(viewer)).status_code == status
    assert client.delete(url, headers=auth(viewer)).status_code == status


# ---- discover: merchant console --------------------------------------------------------
def _kamo_place_id(client, headers):
    merchant = client.get(f"{API}/merchants/m_kamo", headers=headers).json()
    return merchant["places"][0]["id"]


@pytest.mark.parametrize("viewer", ["u_an", "u_m_nishijin"])
def test_only_the_owning_merchant_changes_a_place(client, auth, visitor, viewer):
    place_id = _kamo_place_id(client, visitor)
    assert client.patch(f"{API}/merchant/places/{place_id}", json={"name": "hack"},
                        headers=auth(viewer)).status_code == 403
    assert client.delete(f"{API}/merchant/places/{place_id}", headers=auth(viewer)).status_code == 403


@pytest.mark.parametrize("viewer", ["u_jay", "u_m_kamo"])
def test_only_the_adder_changes_a_local_spot(client, auth, viewer):
    body = {"name": "Access test spot", "category": "food", "description": "d", "rating": 4, "review": "r",
            "lat": 35.6630, "lng": 139.6660, "here_lat": 35.6630, "here_lng": 139.6660}  # near An's home
    spot = client.post(f"{API}/places", json=body, headers=auth("u_an")).json()["place"]
    try:
        assert client.patch(f"{API}/places/{spot['id']}", json={"name": "hack"}, headers=auth(viewer)).status_code == 403
        assert client.delete(f"{API}/places/{spot['id']}", headers=auth(viewer)).status_code == 403
    finally:
        client.delete(f"{API}/places/{spot['id']}", headers=auth("u_an"))


def test_members_have_no_merchant_console(client, auth):
    assert client.get(f"{API}/merchant/me", headers=auth("u_an")).status_code == 403
    body = {"name": "x", "category": "food", "description": "x", "lat": 35.0, "lng": 135.0}
    assert client.post(f"{API}/merchant/places", json=body, headers=auth("u_an")).status_code == 403


# ---- users: you only ever act as yourself ---------------------------------------------------
def test_profile_updates_only_touch_the_caller(client, auth):
    before = client.get(f"{API}/me", headers=auth("u_jay")).json()
    client.patch(f"{API}/me", json={"bio": before["bio"]}, headers=auth("u_an"))
    assert client.get(f"{API}/me", headers=auth("u_jay")).json() == before


def test_cannot_accept_a_request_that_was_not_sent(client, auth):
    assert client.post(f"{API}/me/friend-requests/u_leo/accept", headers=auth("u_an")).status_code == 404
