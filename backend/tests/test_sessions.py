"""core.security: cookie sessions, hashed tokens and cross-site protection (docs/API.md intro)."""
from conftest import session_token

from backend.app.core.security import hash_token

API = "/api/v1"
CSRF = {"X-Requested-With": "stratum"}


def login_cookie(client, user_id="u_an"):
    res = client.post(f"{API}/auth/demo-login", json={"user_id": user_id})
    assert res.status_code == 200, res.text
    return res


def test_login_sets_httponly_lax_cookie_and_no_token_in_body(client):
    res = login_cookie(client)
    header = res.headers["set-cookie"].lower()
    assert "stratum_session=" in header and "httponly" in header and "samesite=lax" in header
    assert "max-age=" in header and "path=/" in header
    assert "secure" not in header  # plain http in tests; Secure is set on https
    assert "token" not in res.json()
    session_token(client, res)  # clears the jar


def test_cookie_authenticates_reads(client):
    token = session_token(client, login_cookie(client))
    client.cookies.set("stratum_session", token)
    try:
        assert client.get(f"{API}/me").json()["id"] == "u_an"
    finally:
        client.cookies.clear()


def test_cookie_writes_need_the_csrf_header(client):
    token = session_token(client, login_cookie(client))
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


def test_bearer_writes_need_no_csrf_header(client, auth):
    me = client.get(f"{API}/me", headers=auth("u_an")).json()
    assert client.patch(f"{API}/me", json={"bio": me["bio"]}, headers=auth("u_an")).status_code == 200


def test_only_the_hash_is_stored(client, db):
    token = session_token(client, login_cookie(client, "u_mika"))
    db.rollback()
    assert db.execute("SELECT 1 FROM sessions WHERE token = ?", (token,)).fetchone() is None
    assert db.execute("SELECT user_id FROM sessions WHERE token = ?", (hash_token(token),)).fetchone()["user_id"] == "u_mika"


def test_logout_with_cookie_ends_session_and_clears_cookie(client):
    token = session_token(client, login_cookie(client))
    client.cookies.set("stratum_session", token)
    try:
        assert client.post(f"{API}/auth/logout").status_code == 403  # cookie write without the header
        res = client.post(f"{API}/auth/logout", headers=CSRF)
        assert res.json() == {"ok": True}
        assert 'stratum_session=""' in res.headers["set-cookie"] or "max-age=0" in res.headers["set-cookie"].lower()
    finally:
        client.cookies.clear()
    assert client.get(f"{API}/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_logout_without_session_succeeds(client):
    assert client.post(f"{API}/auth/logout").json() == {"ok": True}
