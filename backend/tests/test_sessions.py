"""core.security: cookie sessions, hashed tokens and cross-site protection (docs/API.md intro)."""
import pytest

from backend.app.core.security import hash_token
from conftest import API, bearer, demo_login, session_token

CSRF = {"X-Requested-With": "stratum"}


@pytest.fixture
def member(make_user):
    """A demo account (no password) with a bio, so demo login signs it in."""
    return make_user("Session Tester", bio="Hello")


def test_login_sets_httponly_lax_cookie_and_no_token_in_body(client, member):
    res = demo_login(client, member["id"])
    header = res.headers["set-cookie"].lower()
    assert "stratum_session=" in header and "httponly" in header and "samesite=lax" in header
    assert "max-age=" in header and "path=/" in header
    assert "secure" not in header  # plain http in tests; Secure is set on https
    assert "token" not in res.json()
    session_token(client, res)  # clears the jar


def test_cookie_authenticates_reads(client, member):
    token = session_token(client, demo_login(client, member["id"]))
    client.cookies.set("stratum_session", token)
    try:
        assert client.get(f"{API}/me").json()["id"] == member["id"]
    finally:
        client.cookies.clear()


def test_cookie_writes_need_the_csrf_header(client, member):
    token = session_token(client, demo_login(client, member["id"]))
    client.cookies.set("stratum_session", token)
    try:
        res = client.patch(f"{API}/me", json={"bio": "x"})
        assert res.status_code == 403 and "X-Requested-With" in res.json()["detail"]
        res = client.patch(f"{API}/me", json={"bio": "x"}, headers={"X-Requested-With": "other"})
        assert res.status_code == 403
        before = client.get(f"{API}/me").json()["bio"]
        res = client.patch(f"{API}/me", json={"bio": before}, headers=CSRF)
        assert res.status_code == 200
    finally:
        client.cookies.clear()


def test_bearer_writes_need_no_csrf_header(client, member):
    me = client.get(f"{API}/me", headers=member["headers"]).json()
    assert client.patch(f"{API}/me", json={"bio": me["bio"]}, headers=member["headers"]).status_code == 200


def test_only_the_hash_is_stored(client, db, member):
    token = session_token(client, demo_login(client, member["id"]))
    db.rollback()
    assert db.execute("SELECT 1 FROM sessions WHERE token = ?", (token,)).fetchone() is None
    assert db.execute("SELECT user_id FROM sessions WHERE token = ?", (hash_token(token),)).fetchone()["user_id"] == member["id"]


def test_logout_with_cookie_ends_session_and_clears_cookie(client, member):
    token = session_token(client, demo_login(client, member["id"]))
    client.cookies.set("stratum_session", token)
    try:
        assert client.post(f"{API}/auth/logout").status_code == 403  # cookie write without the header
        res = client.post(f"{API}/auth/logout", headers=CSRF)
        assert res.json() == {"ok": True}
        assert 'stratum_session=""' in res.headers["set-cookie"] or "max-age=0" in res.headers["set-cookie"].lower()
    finally:
        client.cookies.clear()
    assert client.get(f"{API}/me", headers=bearer(token)).status_code == 401


def test_logout_without_session_succeeds(client):
    assert client.post(f"{API}/auth/logout").json() == {"ok": True}
