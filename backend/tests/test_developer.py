"""Developer accounts (ARCHITECTURE §4 "Developer accounts"): only accounts flagged
is_developer (the seeded admin, and test users made with make_user(developer=True)) get
the development tools; everyone else is a normal user."""
import pytest

from conftest import ADMIN_ID, API


@pytest.fixture
def developer(make_user):
    return make_user("Developer", developer=True)


@pytest.fixture
def normal(make_user):
    return make_user("Normal User")


def test_the_seeded_admin_is_a_developer(db):
    row = db.execute("SELECT is_developer FROM users WHERE id = ?", (ADMIN_ID,)).fetchone()
    assert row["is_developer"] is True


def test_only_flagged_accounts_are_developers(db, developer, normal, make_merchant):
    shop = make_merchant("Developer Test Shop")["user"]
    mine = (developer["id"], normal["id"], shop["id"])
    rows = db.execute("SELECT id FROM users WHERE is_developer AND id IN (?, ?, ?)", mine).fetchall()
    assert [r["id"] for r in rows] == [developer["id"]]


def test_me_flags_developers(client, auth, developer):
    assert client.get(f"{API}/me", headers=developer["headers"]).json()["is_developer"] is True
    assert client.get(f"{API}/me", headers=auth(ADMIN_ID)).json()["is_developer"] is True


@pytest.mark.parametrize("kind", ["member", "merchant"])
def test_me_other_accounts_are_normal(client, normal, make_merchant, kind):
    headers = normal["headers"] if kind == "member" else make_merchant("Normal Shop")["headers"]
    assert client.get(f"{API}/me", headers=headers).json()["is_developer"] is False


def test_new_accounts_are_normal(client, visitor):
    assert client.get(f"{API}/me", headers=visitor).json()["is_developer"] is False


def test_profile_edit_keeps_the_flag(client, developer):
    res = client.patch(f"{API}/me", json={}, headers=developer["headers"])
    assert res.status_code == 200, res.text
    assert res.json()["is_developer"] is True


def test_login_response_carries_the_flag(client, developer, normal):
    res = client.post(f"{API}/auth/demo-login", json={"user_id": developer["id"]})
    assert res.json()["user"]["is_developer"] is True
    res = client.post(f"{API}/auth/demo-login", json={"user_id": normal["id"]})
    assert res.json()["user"]["is_developer"] is False


def test_presets_serve_every_account(client, visitor, developer, normal):
    # The location simulator (walking, teleporting) is for everyone, not a developer tool.
    for headers in (visitor, normal["headers"], developer["headers"]):
        res = client.get(f"{API}/presets", headers=headers)
        assert res.status_code == 200
        assert [p["id"] for p in res.json()["presets"]] == ["tokyo_ookayama", "tokyo_jiyugaoka", "funabashi"]


def test_presets_need_a_session(client):
    assert client.get(f"{API}/presets").status_code == 401


def test_dev_pages_only_for_developers(client, visitor, developer, normal):
    assert client.get("/dev/trips.html").status_code == 404
    assert client.get("/dev/trips.html", headers=visitor).status_code == 404
    assert client.get("/dev/trips.js", headers=normal["headers"]).status_code == 404
    res = client.get("/dev/trips.html", headers=developer["headers"])
    assert res.status_code == 200
    assert "Trip finder" in res.text
    assert client.get("/dev/raw-records.js", headers=developer["headers"]).status_code == 200
    assert client.get("/dev/nothing-here.js", headers=developer["headers"]).status_code == 404


def test_dev_pages_with_the_session_cookie(client, developer, normal):
    """Browsers open /dev/trips.html with the session cookie, not a Bearer header."""
    client.post(f"{API}/auth/demo-login", json={"user_id": normal["id"]})
    assert client.get("/dev/trips.html").status_code == 404
    client.post(f"{API}/auth/demo-login", json={"user_id": developer["id"]})
    assert client.get("/dev/trips.html").status_code == 200


def test_app_shell_stays_public(client):
    assert client.get("/").status_code == 200
    assert client.get("/js/core/dom.js").status_code == 200
