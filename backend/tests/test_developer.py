"""Developer accounts (ARCHITECTURE §4 "Developer accounts"): only the five developer
seed accounts get the development tools; everyone else is a normal user."""
import pytest

from backend.app.seed.users import DEVELOPER_IDS

from conftest import API

DEVELOPERS = ["u_an", "u_mika", "u_sora", "u_megan", "u_sam"]


def test_developer_ids_are_the_five_seed_accounts():
    assert DEVELOPER_IDS == set(DEVELOPERS)


def test_only_the_five_are_developers(db):
    rows = db.execute("SELECT id FROM users WHERE is_developer ORDER BY id").fetchall()
    assert sorted(r["id"] for r in rows) == sorted(DEVELOPERS)


@pytest.mark.parametrize("user_id", DEVELOPERS)
def test_me_flags_developers(client, auth, user_id):
    assert client.get(f"{API}/me", headers=auth(user_id)).json()["is_developer"] is True


@pytest.mark.parametrize("user_id", ["u_jay", "u_leo", "u_m_kamo"])
def test_me_other_seed_accounts_are_normal(client, auth, user_id):
    assert client.get(f"{API}/me", headers=auth(user_id)).json()["is_developer"] is False


def test_new_accounts_are_normal(client, visitor):
    assert client.get(f"{API}/me", headers=visitor).json()["is_developer"] is False


def test_profile_edit_keeps_the_flag(client, auth):
    res = client.patch(f"{API}/me", json={}, headers=auth("u_sora"))
    assert res.status_code == 200, res.text
    assert res.json()["is_developer"] is True


def test_login_response_carries_the_flag(client):
    res = client.post(f"{API}/auth/demo-login", json={"user_id": "u_megan"})
    assert res.json()["user"]["is_developer"] is True
    res = client.post(f"{API}/auth/demo-login", json={"user_id": "u_jay"})
    assert res.json()["user"]["is_developer"] is False


def test_presets_refuse_normal_accounts(client, auth, visitor):
    res = client.get(f"{API}/presets", headers=visitor)
    assert res.status_code == 403
    assert res.json() == {"detail": "Developer tools are only available to developer accounts"}
    assert client.get(f"{API}/presets", headers=auth("u_jay")).status_code == 403
    assert client.get(f"{API}/presets", headers=auth("u_sam")).status_code == 200


def test_presets_need_a_session(client):
    assert client.get(f"{API}/presets").status_code == 401


def test_dev_pages_only_for_developers(client, auth, visitor):
    assert client.get("/dev/trips.html").status_code == 404
    assert client.get("/dev/trips.html", headers=visitor).status_code == 404
    assert client.get("/dev/trips.js", headers=auth("u_jay")).status_code == 404
    res = client.get("/dev/trips.html", headers=auth("u_an"))
    assert res.status_code == 200
    assert "Trip finder" in res.text
    assert client.get("/dev/raw-records.js", headers=auth("u_mika")).status_code == 200
    assert client.get("/dev/nothing-here.js", headers=auth("u_an")).status_code == 404


def test_dev_pages_with_the_session_cookie(client):
    """Browsers open /dev/trips.html with the session cookie, not a Bearer header."""
    client.post(f"{API}/auth/demo-login", json={"user_id": "u_jay"})
    assert client.get("/dev/trips.html").status_code == 404
    client.post(f"{API}/auth/demo-login", json={"user_id": "u_an"})
    assert client.get("/dev/trips.html").status_code == 200


def test_app_shell_stays_public(client):
    assert client.get("/").status_code == 200
    assert client.get("/js/core/dom.js").status_code == 200
