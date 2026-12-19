"""POST /merchant/join: a signed-in account with a shop code becomes a shop (merchant).

Real accounts are created directly in the test database with users.service.create_account_user
(what /auth/signup does), so a signup is not repeated in every test.
"""
import uuid

import pytest

from backend.app.core import config
from backend.app.features.users import service as users_service
from conftest import API, OOKAYAMA, bearer

SPOT = OOKAYAMA
CODE = "STRATUM-TEST-SHOP"


def join_body(**overrides):
    body = {
        "code": CODE,
        "name": "Test Coffee Stand",
        "category": "cafe",
        "description": "Pour-over by the river",
        "lat": SPOT["lat"],
        "lng": SPOT["lng"],
    }
    body.update(overrides)
    return body


@pytest.fixture
def shop_codes(monkeypatch):
    monkeypatch.setenv("STRATUM_SHOP_CODES", f" {CODE.lower()} , OTHER-CODE ")


@pytest.fixture
def real_account(client, db):
    """A real (username + password) member account, plus a session token for it."""
    created = []

    def make(display_name="New Shop Owner"):
        username = "shop-" + uuid.uuid4().hex[:12]
        user = users_service.create_account_user(db, username, "unusable-test-hash", display_name)
        token = users_service.create_session(db, user["id"])
        db.commit()
        created.append(user["id"])
        return user, bearer(token)

    yield make
    for user_id in created:  # merchants, places and sessions cascade with the user
        db.execute("DELETE FROM users WHERE id = ?", (user_id,))
    db.commit()


def test_normalize_shop_code_accepts_full_width_and_case():
    assert config.normalize_shop_code("  stratum-ｔｅｓｔ－ＳＨＯＰ ") == "STRATUM-TEST-SHOP"
    assert config.normalize_shop_code("") == ""


def test_shop_codes_from_env(monkeypatch):
    monkeypatch.setenv("STRATUM_SHOP_CODES", "abc, ,DEF,abc")
    assert config.shop_codes() == frozenset({"ABC", "DEF"})
    monkeypatch.delenv("STRATUM_SHOP_CODES", raising=False)
    assert config.shop_codes() == frozenset()


def test_join_turns_a_member_into_a_shop(client, shop_codes, real_account):
    user, headers = real_account()
    res = client.post(f"{API}/merchant/join", json=join_body(code="stratum-ｔｅｓｔ－ｓｈｏｐ"), headers=headers)
    assert res.status_code == 201, res.text
    merchant = res.json()["merchant"]
    assert merchant["owner_user_id"] == user["id"]
    assert merchant["name"] == "Test Coffee Stand" and merchant["category"] == "cafe"
    assert merchant["description"] == "Pour-over by the river"
    assert merchant["place_count"] == 0 and merchant["area_label"]
    assert merchant["id"].startswith("m_")

    me = client.get(f"{API}/me", headers=headers).json()
    assert me["account_type"] == "merchant" and me["is_shop_owner"] is True  # merchants always are
    # The new shop uses the existing merchant console right away.
    console = client.get(f"{API}/merchant/me", headers=headers)
    assert console.status_code == 200 and console.json()["places"] == []
    place = client.post(f"{API}/merchant/places", headers=headers, json={
        "name": "Riverside bench", "category": "nature", "description": "Best at sunrise",
        "lat": SPOT["lat"], "lng": SPOT["lng"],
    })
    assert place.status_code == 201, place.text
    # And, like every merchant account, it can no longer write reviews.
    review = client.post(f"{API}/places/{place.json()['place']['id']}/reviews", headers=headers,
                         json={"rating": 5, "body": "Great"})
    assert review.status_code == 403


def test_join_twice_is_a_conflict(client, shop_codes, real_account):
    _, headers = real_account()
    assert client.post(f"{API}/merchant/join", json=join_body(), headers=headers).status_code == 201
    again = client.post(f"{API}/merchant/join", json=join_body(name="Second shop"), headers=headers)
    assert again.status_code == 409


def test_join_check_order(client, make_user, make_merchant, shop_codes, real_account):
    assert client.post(f"{API}/merchant/join", json=join_body()).status_code == 401
    # Merchant accounts are already shops; accounts without a password are shared demo accounts.
    shop = make_merchant("Existing Shop")
    assert client.post(f"{API}/merchant/join", json=join_body(), headers=shop["headers"]).status_code == 409
    demo = client.post(f"{API}/merchant/join", json=join_body(), headers=make_user("Demo Member")["headers"])
    assert demo.status_code == 403 and "Demo accounts" in demo.json()["detail"]
    _, headers = real_account()
    wrong = client.post(f"{API}/merchant/join", json=join_body(code="NOT-A-CODE"), headers=headers)
    assert wrong.status_code == 403 and wrong.json()["detail"] == "This shop code is not valid"


def test_join_closed_without_codes(client, monkeypatch, real_account):
    monkeypatch.delenv("STRATUM_SHOP_CODES", raising=False)
    _, headers = real_account()
    res = client.post(f"{API}/merchant/join", json=join_body(), headers=headers)
    assert res.status_code == 403 and res.json()["detail"] == "Shop sign-up is not open on this server"


@pytest.mark.parametrize("field,value", [
    ("name", "   "),
    ("name", "x" * 81),
    ("category", "temple"),
    ("lat", 91),
    ("lng", -181),
    ("description", "x" * 501),
    ("code", ""),
])
def test_join_validation(client, db, shop_codes, real_account, field, value):
    user, headers = real_account()
    res = client.post(f"{API}/merchant/join", json=join_body(**{field: value}), headers=headers)
    assert res.status_code == 422, res.text
    row = db.execute("SELECT account_type FROM users WHERE id = ?", (user["id"],)).fetchone()
    assert row["account_type"] == "member"  # nothing changed
