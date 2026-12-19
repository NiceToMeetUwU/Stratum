"""Real accounts via Supabase Auth + demo-login gating (docs/API.md "users").

Supabase Auth is replaced by an in-memory fake (`fake_auth`); nothing here talks to
a real project. Unit tests at the top need no database.
"""
import json

import pytest

from backend.app.core import supabase_auth
from backend.app.core.supabase_auth import AuthError, AuthResult, AuthUser
from conftest import API, VISITOR_ID, bearer, session_token


# ---- supabase_auth (no network) ----------------------------------------------
@pytest.mark.parametrize("status, body, code", [
    (400, {"error_code": "invalid_credentials", "msg": "Invalid login credentials"}, "invalid_credentials"),
    (400, {"error": "invalid_grant", "error_description": "Invalid login credentials"}, "invalid_credentials"),
    (400, {"error": "invalid_grant", "error_description": "Email not confirmed"}, "email_not_confirmed"),
    (400, {"error_code": "email_not_confirmed"}, "email_not_confirmed"),
    (422, {"error_code": "user_already_exists"}, "user_exists"),
    (422, {"error_code": "weak_password"}, "weak_password"),
    (429, {"error_code": "over_email_send_rate_limit"}, "rate_limited"),
    (429, {}, "rate_limited"),
    (403, {"error_code": "bad_jwt"}, "invalid_token"),
    (500, {"message": "boom"}, "unavailable"),
])
def test_error_codes(status, body, code):
    assert supabase_auth._error_code(status, json.dumps(body).encode()) == code


def test_not_configured(monkeypatch):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)
    with pytest.raises(AuthError) as exc:
        supabase_auth.sign_in("a@b.co", "x")
    assert exc.value.code == "not_configured"


def _fake_request(monkeypatch, answer):
    calls = []

    def fake(method, path, body=None, bearer=None, query=None):
        calls.append({"method": method, "path": path, "body": body, "bearer": bearer, "query": query})
        return answer

    monkeypatch.setattr(supabase_auth, "_request", fake)
    return calls


def test_sign_up_with_session(monkeypatch):
    calls = _fake_request(monkeypatch, {"access_token": "t", "user": {
        "id": "uuid-1", "email": "a@b.co", "user_metadata": {"display_name": " Aki "}}})
    res = supabase_auth.sign_up("a@b.co", "longpassword", "Aki", redirect_to="http://127.0.0.1:8000/")
    assert res == AuthResult(AuthUser("uuid-1", "a@b.co", "Aki"), True)
    assert calls[0]["path"] == "/signup" and calls[0]["query"] == {"redirect_to": "http://127.0.0.1:8000/"}
    assert calls[0]["body"]["data"] == {"display_name": "Aki"}


def test_sign_up_waiting_for_confirmation(monkeypatch):
    _fake_request(monkeypatch, {"id": "uuid-2", "email": "a@b.co", "identities": [{"id": "x"}]})
    assert supabase_auth.sign_up("a@b.co", "longpassword", "Aki").has_session is False


def test_sign_up_existing_email_looks_the_same(monkeypatch):
    # Supabase hides registered emails (look-alike user, no identities); so do we.
    _fake_request(monkeypatch, {"id": "uuid-3", "email": "a@b.co", "identities": []})
    assert supabase_auth.sign_up("a@b.co", "longpassword", "Aki").has_session is False


def test_sign_in_and_token_lookup(monkeypatch):
    calls = _fake_request(monkeypatch, {"access_token": "t", "user": {"id": "uuid-4", "email": "c@d.co"}})
    assert supabase_auth.sign_in("c@d.co", "pw").user == AuthUser("uuid-4", "c@d.co", None)
    assert calls[0]["query"] == {"grant_type": "password"}
    calls = _fake_request(monkeypatch, {"id": "uuid-4", "email": "c@d.co"})
    assert supabase_auth.user_for_access_token("jwt").id == "uuid-4"
    assert calls[0]["bearer"] == "jwt" and calls[0]["path"] == "/user"


# ---- endpoints (database + fake Supabase Auth) ------------------------------------
class FakeAuth:
    """email -> (uuid, password, display_name, confirmed)."""

    def __init__(self):
        self.accounts = {}
        self.confirm_email = False
        self.tokens = {}  # access token -> uuid

    def sign_up(self, email, password, display_name, redirect_to=None):
        if email in self.accounts:
            raise AuthError("user_exists")
        uid = f"00000000-0000-4000-8000-{len(self.accounts) + 1:012d}"
        self.accounts[email] = (uid, password, display_name, not self.confirm_email)
        return AuthResult(AuthUser(uid, email, display_name), not self.confirm_email)

    def sign_in(self, email, password):
        acc = self.accounts.get(email)
        if acc is None or acc[1] != password:
            raise AuthError("invalid_credentials")
        if not acc[3]:
            raise AuthError("email_not_confirmed")
        return AuthResult(AuthUser(acc[0], email, acc[2]), True)

    def user_for_access_token(self, token):
        for email, acc in self.accounts.items():
            if self.tokens.get(token) == acc[0]:
                self.accounts[email] = acc[:3] + (True,)
                return AuthUser(acc[0], email, acc[2])
        raise AuthError("invalid_token")


@pytest.fixture
def fake_auth(monkeypatch, db):
    fake = FakeAuth()
    monkeypatch.setattr(supabase_auth, "configured", lambda: True)
    monkeypatch.setattr(supabase_auth, "sign_up", fake.sign_up)
    monkeypatch.setattr(supabase_auth, "sign_in", fake.sign_in)
    monkeypatch.setattr(supabase_auth, "user_for_access_token", fake.user_for_access_token)
    yield fake
    db.execute("DELETE FROM users WHERE auth_user_id IS NOT NULL AND id <> ?", (VISITOR_ID,))
    db.commit()


def test_auth_config(client, fake_auth):
    assert client.get(f"{API}/auth/config").json() == {"demo_login": True, "accounts": True}


def test_signup_signs_in_and_creates_member_profile(client, fake_auth, db):
    res = client.post(f"{API}/auth/signup", json={"email": "aki@example.com", "password": "longpassword",
                                                  "display_name": "Aki"})
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["user"]["display_name"] == "Aki" and body["user"]["account_type"] == "member"
    me = client.get(f"{API}/me", headers=bearer(session_token(client, res)))
    assert me.status_code == 200 and me.json()["id"] == body["user"]["id"]
    assert "auth_user_id" not in me.json()
    row = db.execute("SELECT auth_user_id FROM users WHERE id = ?", (body["user"]["id"],)).fetchone()
    assert str(row["auth_user_id"]) == fake_auth.accounts["aki@example.com"][0]


def test_login_reuses_the_same_profile(client, fake_auth):
    first_res = client.post(f"{API}/auth/signup", json={"email": "b@example.com", "password": "longpassword",
                                                        "display_name": "Bo"})
    first, first_token = first_res.json(), session_token(client, first_res)
    again = client.post(f"{API}/auth/login", json={"email": "b@example.com", "password": "longpassword"})
    assert again.status_code == 200, again.text
    assert again.json()["user"]["id"] == first["user"]["id"]
    assert session_token(client, again) != first_token


@pytest.mark.parametrize("email, password, status", [
    ("nobody@example.com", "longpassword", 401),
    ("b2@example.com", "wrong-password", 401),
])
def test_login_wrong_credentials_same_answer(client, fake_auth, email, password, status):
    client.post(f"{API}/auth/signup", json={"email": "b2@example.com", "password": "longpassword",
                                            "display_name": "Bo"})
    res = client.post(f"{API}/auth/login", json={"email": email, "password": password})
    assert res.status_code == status
    assert res.json()["detail"] == "Wrong email or password"


def test_signup_validation(client, fake_auth):
    short = client.post(f"{API}/auth/signup", json={"email": "c@example.com", "password": "short",
                                                     "display_name": "C"})
    assert short.status_code == 422
    bad_email = client.post(f"{API}/auth/signup", json={"email": "not-an-email", "password": "longpassword",
                                                        "display_name": "C"})
    assert bad_email.status_code == 422


def test_confirmation_flow(client, fake_auth):
    fake_auth.confirm_email = True
    res = client.post(f"{API}/auth/signup", json={"email": "d@example.com", "password": "longpassword",
                                                  "display_name": "Dee"})
    assert res.status_code == 202 and res.json() == {"status": "confirm_email"}
    early = client.post(f"{API}/auth/login", json={"email": "d@example.com", "password": "longpassword"})
    assert early.status_code == 403
    assert client.post(f"{API}/auth/callback", json={"access_token": "x" * 20}).status_code == 401
    fake_auth.tokens["link-token-123"] = fake_auth.accounts["d@example.com"][0]
    done = client.post(f"{API}/auth/callback", json={"access_token": "link-token-123"})
    assert done.status_code == 200, done.text
    assert done.json()["user"]["display_name"] == "Dee"


def test_not_configured_is_503(client, monkeypatch):
    monkeypatch.setattr(supabase_auth, "configured", lambda: False)
    monkeypatch.setenv("SUPABASE_URL", "")
    res = client.post(f"{API}/auth/login", json={"email": "e@example.com", "password": "x"})
    assert res.status_code == 503
    assert client.get(f"{API}/auth/config").json()["accounts"] is False


def test_logout_ends_the_session(client, fake_auth):
    token = session_token(client, client.post(f"{API}/auth/signup", json={
        "email": "f@example.com", "password": "longpassword", "display_name": "Fi"}))
    assert client.post(f"{API}/auth/logout", headers=bearer(token)).json() == {"ok": True}
    assert client.get(f"{API}/me", headers=bearer(token)).status_code == 401
    # Signing out again (expired / unknown session) still succeeds and clears the cookie.
    assert client.post(f"{API}/auth/logout", headers=bearer(token)).json() == {"ok": True}


def test_demo_login_never_reaches_real_accounts(client, fake_auth):
    user = client.post(f"{API}/auth/signup", json={"email": "g@example.com", "password": "longpassword",
                                                   "display_name": "Gi"}).json()["user"]
    listed = {u["id"] for u in client.get(f"{API}/auth/demo-accounts").json()["accounts"]}
    assert user["id"] not in listed and "u_an" in listed
    assert client.post(f"{API}/auth/demo-login", json={"user_id": user["id"]}).status_code == 404


def test_demo_login_off_in_production(client, monkeypatch):
    monkeypatch.setenv("STRATUM_DEMO_LOGIN", "0")
    assert client.get(f"{API}/auth/demo-accounts").status_code == 404
    assert client.post(f"{API}/auth/demo-login", json={"user_id": "u_an"}).status_code == 404
    assert client.get(f"{API}/auth/config").json()["demo_login"] is False


def test_production_ends_seed_sessions_but_keeps_real_ones(client, auth, visitor, monkeypatch):
    """With demo login off, a seed user's session (from demo mode) no longer signs anyone in,
    also over the WebSocket's lookup; a real account's session keeps working."""
    seed = auth("u_an")
    assert client.get(f"{API}/me", headers=seed).status_code == 200
    monkeypatch.setenv("STRATUM_DEMO_LOGIN", "0")
    assert client.get(f"{API}/me", headers=seed).status_code == 401
    assert client.get(f"{API}/places", headers=seed).status_code == 401
    assert client.get(f"{API}/me", headers=visitor).status_code == 200
    assert client.get(f"{API}/places", headers=visitor).status_code == 200
    monkeypatch.setenv("STRATUM_DEMO_LOGIN", "1")
    assert client.get(f"{API}/me", headers=seed).status_code == 200  # demo mode back: valid again


def test_demo_autoreply_needs_demo_mode(monkeypatch):
    from backend.app.core import config
    monkeypatch.setenv("STRATUM_DEMO_AUTOREPLY", "1")
    monkeypatch.setenv("STRATUM_DEMO_LOGIN", "1")
    assert config.demo_autoreply() is True
    monkeypatch.setenv("STRATUM_DEMO_LOGIN", "0")
    assert config.demo_autoreply() is False
    monkeypatch.delenv("STRATUM_DEMO_LOGIN")
    assert config.demo_login_enabled() is False  # production is the default
