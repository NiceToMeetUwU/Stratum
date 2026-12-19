"""Username accounts + demo-login gating (docs/API.md "users", ARCHITECTURE §4 "Authentication").

Unit tests at the top need no database.
"""
import uuid
from pathlib import Path

import psycopg
import pytest

from backend.app.core import config
from backend.app.features.users import passwords
from backend.app.features.users.usernames import demo_username, normalize_username
from backend.app.seed import run_seed
from conftest import ADMIN_ID, API, VISITOR_ID, bearer, session_token


# ---- passwords and usernames (no database) ------------------------------------------
@pytest.mark.parametrize("password", ["", " ", "pw", "correct horse battery staple", "\u30d1\u30b9\u30ef\u30fc\u30c9", "x" * 128])
def test_hash_and_verify(password):
    stored = passwords.hash_password(password)
    scheme, n, r, p, salt, key = stored.split("$")
    assert (scheme, n, r, p) == ("scrypt", str(2 ** 14), "8", "1")
    assert passwords.verify_password(password, stored)
    assert not passwords.verify_password(password + "x", stored)
    assert stored != passwords.hash_password(password)  # a fresh salt every time


def test_password_is_not_trimmed():
    stored = passwords.hash_password(" pw ")
    assert passwords.verify_password(" pw ", stored)
    assert not passwords.verify_password("pw", stored)


@pytest.mark.parametrize("stored", [None, "", "nope", "bcrypt$1$2$3$4$5", "scrypt$x$8$1$AA==$AA==",
                                    "scrypt$16384$8$1$!!$AA==", "unusable-test-hash"])
def test_verify_rejects_malformed_hashes(stored):
    assert passwords.verify_password("", stored) is False


@pytest.mark.parametrize("typed, stored", [
    ("Aki", "aki"),
    ("  AKI  ", "aki"),
    ("\uff21\uff2b\uff29", "aki"),                       # full-width "ＡＫＩ"
    ("\u305f\u308d\u3046", "\u305f\u308d\u3046"),         # Japanese is fine ("taro" in hiragana)
    ("a_b.c-d", "a_b.c-d"),
    ("x" * 30, "x" * 30),
    ("Stra\u00dfe", "strasse"),                           # casefold, not just lower
])
def test_normalize_username(typed, stored):
    assert normalize_username(typed) == stored


@pytest.mark.parametrize("typed", ["", "   ", "a b", "a@b", "\uff41\uff20\uff42", "x" * 31, "hi!", "tab\there"])
def test_invalid_usernames(typed):
    assert normalize_username(typed) is None


def test_demo_username():
    assert demo_username(ADMIN_ID) == "admin"
    assert demo_username("u_0123456789AB") == "0123456789ab"


# ---- endpoints ------------------------------------------------------------------------
@pytest.fixture
def accounts(client, db):
    """Signs up accounts through the API (unique usernames); deletes them afterwards."""
    made = []

    def signup(username=None, password="", expect=201, **extra):
        if username is None:
            username = "t-" + uuid.uuid4().hex[:10]
        res = client.post(f"{API}/auth/signup", json={"username": username, "password": password, **extra})
        assert res.status_code == expect, res.text
        if expect == 201:
            made.append(res.json()["user"]["id"])
        return res

    yield signup
    db.rollback()
    for user_id in made:  # sessions cascade
        db.execute("DELETE FROM users WHERE id = ?", (user_id,))
    db.commit()


def login(client, username, password):
    return client.post(f"{API}/auth/login", json={"username": username, "password": password})


def test_auth_config(client):
    assert client.get(f"{API}/auth/config").json() == {"demo_login": True, "accounts": True}


def test_signup_signs_in_and_creates_member_profile(client, accounts, db):
    res = accounts("Aki_" + uuid.uuid4().hex[:6], "pw")
    body = res.json()
    assert body["user"]["account_type"] == "member"
    assert body["user"]["display_name"].startswith("Aki_")  # the username as typed
    token = session_token(client, res)
    me = client.get(f"{API}/me", headers=bearer(token))
    assert me.status_code == 200 and me.json()["id"] == body["user"]["id"]
    for secret in ("password_hash", "username", "auth_user_id"):
        assert secret not in me.json() and secret not in body["user"]
    row = db.execute("SELECT username, password_hash FROM users WHERE id = ?", (body["user"]["id"],)).fetchone()
    assert row["username"] == body["user"]["display_name"].lower()
    assert row["password_hash"].startswith("scrypt$16384$8$1$")


def test_signup_shop_owner_box(client, accounts, db):
    plain = accounts(password="").json()["user"]
    assert plain["is_shop_owner"] is False
    owner = accounts(password="", is_shop_owner=True)
    assert owner.json()["user"]["is_shop_owner"] is True
    me = client.get(f"{API}/me", headers=bearer(session_token(client, owner))).json()
    assert me["is_shop_owner"] is True
    accounts(password="", is_shop_owner="maybe", expect=422)


def test_signup_display_name(client, accounts):
    res = accounts(password="", display_name="  Aki Tanaka  ")
    assert res.json()["user"]["display_name"] == "Aki Tanaka"


def test_empty_password_works(client, accounts):
    name = "empty-" + uuid.uuid4().hex[:8]
    accounts(name, "")
    again = login(client, name, "")
    assert again.status_code == 200, again.text
    assert login(client, name, "x").status_code == 401


def test_login_reuses_the_same_profile(client, accounts):
    name = "bo-" + uuid.uuid4().hex[:8]
    first = accounts(name, "secret")
    first_token = session_token(client, first)
    again = login(client, name, "secret")
    assert again.status_code == 200, again.text
    assert again.json()["user"]["id"] == first.json()["user"]["id"]
    assert session_token(client, again) != first_token


def test_username_is_case_insensitive(client, accounts):
    name = "MiXeD-" + uuid.uuid4().hex[:8]
    accounts(name, "pw")
    assert login(client, name.upper(), "pw").status_code == 200
    assert login(client, "  " + name.lower() + " ", "pw").status_code == 200
    taken = accounts(name.lower(), "other", expect=409)
    assert taken.json()["detail"] == "This username is taken"


def test_password_is_case_sensitive_and_untrimmed(client, accounts):
    name = "pw-" + uuid.uuid4().hex[:8]
    accounts(name, " Secret ")
    assert login(client, name, "secret").status_code == 401
    assert login(client, name, "Secret").status_code == 401
    assert login(client, name, " Secret ").status_code == 200


@pytest.mark.parametrize("demo_name", ["admin", "ADMIN", "Admin"])
def test_demo_account_names_are_taken(client, accounts, demo_name):
    res = accounts(demo_name, "pw", expect=409)
    assert res.json()["detail"] == "This username is taken"


def test_wrong_credentials_same_answer(client, accounts):
    name = "wc-" + uuid.uuid4().hex[:8]
    accounts(name, "right")
    for username, password in [(name, "wrong"), ("nobody-" + uuid.uuid4().hex[:8], "right"),
                               ("admin", ""), ("admin", "anything"), ("a b", "")]:
        res = login(client, username, password)
        assert res.status_code == 401, (username, res.text)
        assert res.json()["detail"] == "Wrong username or password"


def test_demo_users_cannot_use_password_login_even_in_production(client, monkeypatch):
    monkeypatch.setenv("STRATUM_DEMO_LOGIN", "0")
    assert login(client, "admin", "").status_code == 401


@pytest.mark.parametrize("username", ["", "   ", "a b", "me@example.com", "x" * 31, "hi!"])
def test_signup_rejects_invalid_usernames(client, accounts, username):
    res = accounts(username, "pw", expect=422)
    assert isinstance(res.json()["detail"], str) and "Usernames are 1-30" in res.json()["detail"]


def test_signup_validation(client, accounts):
    accounts(password="x" * 129, expect=422)
    accounts(display_name="x" * 41, expect=422)
    no_password = client.post(f"{API}/auth/signup", json={"username": "nopw-" + uuid.uuid4().hex[:6]})
    assert no_password.status_code == 422
    assert client.post(f"{API}/auth/signup", json={"email": "a@b.co", "password": "longpassword"}).status_code == 422


def test_removed_endpoints(client):
    assert client.post(f"{API}/auth/callback", json={"access_token": "x" * 20}).status_code in (404, 405)


def test_logout_ends_the_session(client, accounts):
    token = session_token(client, accounts(password="pw"))
    assert client.post(f"{API}/auth/logout", headers=bearer(token)).json() == {"ok": True}
    assert client.get(f"{API}/me", headers=bearer(token)).status_code == 401
    # Signing out again (expired / unknown session) still succeeds and clears the cookie.
    assert client.post(f"{API}/auth/logout", headers=bearer(token)).json() == {"ok": True}


def test_demo_login_never_reaches_real_accounts(client, accounts, make_user, visitor):
    user = accounts(password="").json()["user"]
    real = make_user("Real Account", password=True)
    demo = make_user("Demo Account")  # no password: a demo account
    listed = {u["id"] for u in client.get(f"{API}/auth/demo-accounts").json()["accounts"]}
    assert ADMIN_ID in listed and demo["id"] in listed
    assert user["id"] not in listed and real["id"] not in listed and VISITOR_ID not in listed
    for user_id in (user["id"], real["id"], VISITOR_ID):
        assert client.post(f"{API}/auth/demo-login", json={"user_id": user_id}).status_code == 404


def test_real_accounts_work_in_production(client, accounts, monkeypatch):
    monkeypatch.setenv("STRATUM_DEMO_LOGIN", "0")
    name = "prod-" + uuid.uuid4().hex[:8]
    token = session_token(client, accounts(name, ""))
    assert client.get(f"{API}/me", headers=bearer(token)).status_code == 200
    assert login(client, name, "").status_code == 200
    assert client.get(f"{API}/auth/config").json() == {"demo_login": False, "accounts": True}


def test_demo_login_off_in_production(client, monkeypatch):
    monkeypatch.setenv("STRATUM_DEMO_LOGIN", "0")
    assert client.get(f"{API}/auth/demo-accounts").status_code == 404
    assert client.post(f"{API}/auth/demo-login", json={"user_id": ADMIN_ID}).status_code == 404
    assert client.get(f"{API}/auth/config").json()["demo_login"] is False
    monkeypatch.delenv("STRATUM_DEMO_LOGIN")
    assert config.demo_login_enabled() is False  # production is the default


def test_production_ends_seed_sessions_but_keeps_real_ones(client, make_user, visitor, monkeypatch):
    """With demo login off, a demo account's session (no password, from demo mode) no longer
    signs anyone in, also over the WebSocket's lookup; a real account's session keeps working."""
    seed = make_user("Demo Account")["headers"]
    assert client.get(f"{API}/me", headers=seed).status_code == 200
    monkeypatch.setenv("STRATUM_DEMO_LOGIN", "0")
    assert client.get(f"{API}/me", headers=seed).status_code == 401
    assert client.get(f"{API}/places", headers=seed).status_code == 401
    assert client.get(f"{API}/me", headers=visitor).status_code == 200
    assert client.get(f"{API}/places", headers=visitor).status_code == 200
    monkeypatch.setenv("STRATUM_DEMO_LOGIN", "1")
    assert client.get(f"{API}/me", headers=seed).status_code == 200  # demo mode back: valid again


# ---- the migration's backfill ---------------------------------------------------------
MIGRATION = next(config.MIGRATIONS_DIR.glob("*_users_username_password.sql"))


def test_seed_users_get_usernames_and_no_password(empty_db):
    run_seed(empty_db)
    rows = empty_db.execute("SELECT id, username, password_hash FROM users").fetchall()
    assert rows and all(r["password_hash"] is None for r in rows)
    assert all(r["username"] == demo_username(r["id"]) for r in rows)
    assert {r["id"]: r["username"] for r in rows}[ADMIN_ID] == "admin"


def test_migration_backfill_matches_the_seed(empty_db, empty_db_url):
    """A database seeded before the migration: re-running the migration fills the same
    usernames the seed writes, gives clashing names a suffix and is safe to repeat."""
    run_seed(empty_db)
    seeded = {r["id"]: r["username"] for r in empty_db.execute("SELECT id, username FROM users")}
    empty_db.execute("DROP INDEX users_username_key")
    empty_db.execute("UPDATE users SET username = NULL")
    # u_ADMIN would clash with u_admin ("admin"): the newer row gets "admin2".
    empty_db.execute("INSERT INTO users (id, account_type, display_name, created_at)"
                     " VALUES ('u_ADMIN', 'member', 'Another Admin', '2026-01-01T00:00:00Z')")
    # An account from the old Supabase Auth sign-in must not become a demo account.
    empty_db.execute("INSERT INTO users (id, account_type, display_name, created_at, auth_user_id)"
                     " VALUES ('u_0123456789ab', 'member', 'Old Email Account', '2026-01-02T00:00:00Z',"
                     " '00000000-0000-4000-8000-000000000001')")
    empty_db.commit()
    sql = Path(MIGRATION).read_text(encoding="utf-8")
    with psycopg.connect(empty_db_url, autocommit=True) as raw:
        for _ in range(2):  # re-runnable
            raw.execute(sql)
    got = {r["id"]: r["username"] for r in empty_db.execute("SELECT id, username FROM users")}
    assert got.pop("u_ADMIN") == "admin2"
    assert got.pop("u_0123456789ab") == "0123456789ab"
    assert got == seeded
    hashes = {r["id"]: r["password_hash"] for r in empty_db.execute("SELECT id, password_hash FROM users")}
    assert hashes.pop("u_0123456789ab") == "!" and set(hashes.values()) == {None}


def test_signup_makes_you_a_friend_of_every_admin(client, accounts, db, make_user):
    """ARCHITECTURE §1 "Admins": a new account starts as the friend of every curator account
    (the seeded admin included), in both directions; other accounts are not added."""
    team_admin = make_user("Team admin", curator=True, developer=True)
    someone = make_user("Someone")
    res = accounts()
    new_id = res.json()["user"]["id"]
    token = session_token(client, res)
    friends = {f["id"] for f in client.get(f"{API}/me/friends", headers=bearer(token)).json()["friends"]}
    assert {ADMIN_ID, team_admin["id"]} <= friends
    assert someone["id"] not in friends
    theirs = {f["id"] for f in client.get(f"{API}/me/friends", headers=team_admin["headers"]).json()["friends"]}
    assert new_id in theirs
