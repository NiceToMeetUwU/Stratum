"""Shared pytest fixtures and helpers.

Tests run against throwaway Postgres databases, never against DATABASE_URL:
STRATUM_TEST_DATABASE_URL names a server + admin database (default: the local
Supabase stack from `npx supabase start`). The session builds a template database
from supabase/migrations/*.sql, then clones it for the app under test and for each
`empty_db`. Every database created here is dropped at the end.

Fixtures:
  client       - session-wide TestClient on a seeded database (lifespan: schema check and the
                 daily picks, which the seed already ranked; no midnight timer)
  auth         - auth("u_an") -> {"Authorization": "Bearer ..."}; auth.token("u_an") -> the token
  db           - a connection to the app's test database (for direct inserts)
  make_capsule - make_capsule(user_id, expect=201, **fields): POST /capsules, cleaned up after
  add_trip     - add_trip(user_id, lat, lng, timestamps): footprint visits, cleaned up after
  empty_db     - a connection to a fresh, migrated, unseeded database
  empty_db_url - the URL of a fresh, migrated, unseeded database

Helpers (`from conftest import ...`): API, CJK, at, bearing, bearer, context,
demo_login, moved_home, session_token.

After each test that used `client`, its cookie jar is cleared (see
`_signed_out_after_each_test`), and STRATUM_LOCATION_SECRET is fixed for the session.
"Today" for the daily picks (stamps and hidden gems) is pinned for the whole run (see
`_one_day_for_the_whole_run`).
"""
import math
import os
import re
import sys
import uuid
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlparse, urlunparse

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ["STRATUM_DEMO_AUTOREPLY"] = "0"
# Production defaults demo login to off; the suite signs in as seed users (auth fixture),
# so it opts in. Tests of production behaviour switch it off with monkeypatch.
os.environ["STRATUM_DEMO_LOGIN"] = "1"
# A fixed key for the approximate circles (core.config.location_secret). Without it every
# run draws a random key and moves the circles, so a failure might not reproduce.
# test_core.py covers the env and the random fallback.
os.environ["STRATUM_LOCATION_SECRET"] = "stratum-tests"
# No midnight timer: the daily picks are ranked once, by the seed, for the pinned day.
os.environ["STRATUM_DAILY_PICKS_TIMER"] = "0"
# Never let a test session reach a real database by accident: the app's
# DATABASE_URL is replaced by a scratch database before anything connects.
os.environ.pop("DATABASE_URL", None)

import psycopg  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from backend.app.core import config  # noqa: E402
from backend.app.core.areas import preset_by_id  # noqa: E402
from backend.app.core.db import close_pool, connect, get_conn  # noqa: E402
from backend.app.core.ids import new_id, now_iso  # noqa: E402
from backend.app.main import create_app  # noqa: E402
from backend.app.core.security import hash_token  # noqa: E402
from backend.app.features.stamps import service as stamps_service  # noqa: E402
from backend.app.seed import run_seed  # noqa: E402

# The documented prefix (docs/API.md). Tests pin it rather than read main.API_PREFIX,
# so a changed prefix fails here as it would in the web client.
API = "/api/v1"
# Kana, CJK ideographs and full-width forms: demo content must be English.
CJK = re.compile("[\u3040-\u30ff\u3400-\u9fff\uff00-\uffef]")
ADMIN_URL = os.environ.get("STRATUM_TEST_DATABASE_URL", config.DEFAULT_DATABASE_URL)
_PREFIX = f"stratum_test_{uuid.uuid4().hex[:8]}"
_created = []


def _url_for(dbname: str) -> str:
    parts = urlparse(ADMIN_URL)
    return urlunparse(parts._replace(path="/" + dbname))


def _admin(sql: str) -> None:
    with psycopg.connect(ADMIN_URL, autocommit=True) as conn:
        conn.execute(sql)


def _create_from(template: str) -> str:
    name = f"{_PREFIX}_{len(_created)}"
    _admin(f'CREATE DATABASE "{name}" TEMPLATE "{template}"')
    _created.append(name)
    return name


@pytest.fixture(scope="session", autouse=True)
def _one_day_for_the_whole_run():
    """The stamps and hidden gems are ranked once per day in Japan. Pin "today" (the day
    the run starts), so a run that crosses 00:00 JST never re-ranks halfway through and
    every test sees the picks the seed made. Tests that need another day pass `now`."""
    day = stamps_service.current_day()
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(stamps_service, "current_day", lambda: day)
        yield day


@pytest.fixture(scope="session")
def _template_db():
    try:
        _admin(f'CREATE DATABASE "{_PREFIX}_tpl"')
    except psycopg.OperationalError as exc:
        pytest.exit(
            f"Tests need a Postgres server at STRATUM_TEST_DATABASE_URL ({ADMIN_URL}). "
            f"Start one with `npx supabase start`. ({exc})",
            returncode=2,
        )
    _created.append(f"{_PREFIX}_tpl")
    migrations = sorted(config.MIGRATIONS_DIR.glob("*.sql"))
    assert migrations, f"no migrations in {config.MIGRATIONS_DIR}"
    with psycopg.connect(_url_for(f"{_PREFIX}_tpl"), autocommit=True) as conn:
        for path in migrations:
            conn.execute(path.read_text(encoding="utf-8"))
    yield f"{_PREFIX}_tpl"
    close_pool()
    for name in reversed(_created):
        _admin(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


@pytest.fixture(scope="session")
def client(_template_db):
    url = _url_for(_create_from(_template_db))
    seed_conn = connect(url)  # seeding is a separate step from app start-up
    try:
        run_seed(seed_conn)
    finally:
        seed_conn.close()
    os.environ["DATABASE_URL"] = url
    with TestClient(create_app()) as c:  # context manager -> lifespan startup runs
        yield c


def at(place) -> dict:
    """The lat/lng query fields of a preset or any {"lat", "lng"} dict."""
    return {"lat": place["lat"], "lng": place["lng"]}


def bearing(lat1, lng1, lat2, lng2) -> float:
    """Compass bearing in radians (0 = north) from point 1 to point 2, as
    core.geo.offset_point takes it. Flat-earth: fine over the few hundred metres
    between a hidden spot and its approximate centre."""
    north = lat2 - lat1
    east = (lng2 - lng1) * math.cos(math.radians(lat1))
    return math.atan2(east, north)


def context(client, headers, lat, lng) -> dict:
    """GET /me/context at (lat, lng): the caller's role there."""
    res = client.get(f"{API}/me/context", params={"lat": lat, "lng": lng}, headers=headers)
    assert res.status_code == 200, res.text
    return res.json()


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def demo_login(client, user_id: str):
    """POST /auth/demo-login: a new session for user_id. The response sets its cookie;
    session_token() reads it."""
    res = client.post(f"{API}/auth/demo-login", json={"user_id": user_id})
    assert res.status_code == 200, res.text
    return res


@contextmanager
def moved_home(db, user_id, lat, lng):
    """Inside the with-block, user_id lives at (lat, lng); the old home is put back after."""
    old = db.execute("SELECT home_lat, home_lng FROM users WHERE id = ?", (user_id,)).fetchone()
    db.execute("UPDATE users SET home_lat = ?, home_lng = ? WHERE id = ?", (lat, lng, user_id))
    db.commit()
    try:
        yield
    finally:
        db.rollback()
        db.execute("UPDATE users SET home_lat = ?, home_lng = ? WHERE id = ?",
                   (old["home_lat"], old["home_lng"], user_id))
        db.commit()


def session_token(client, res) -> str:
    """The session token a login response set as cookie. Clears the client's cookie jar,
    so tests stay explicit about who they are (they send Bearer headers)."""
    token = res.cookies.get("stratum_session")
    assert token, f"no session cookie in {res.status_code} {res.text}"
    client.cookies.clear()
    return token


@pytest.fixture(autouse=True)
def _signed_out_after_each_test(request):
    """Login responses set the session cookie on the shared client. Clear it after each
    test, so no later test runs signed in by accident: an unsafe request that carries the
    cookie but no X-Requested-With header gets 403 (core/security.py)."""
    client = request.getfixturevalue("client") if "client" in request.fixturenames else None
    yield
    if client is not None:
        client.cookies.clear()


@pytest.fixture(scope="session")
def auth(client):
    """auth(user_id) -> Bearer headers of one demo session per user, shared by the whole
    run; auth.token(user_id) is its raw token. A test that expires, logs out or deletes a
    session uses a fresh one instead: session_token(client, demo_login(client, user_id))."""
    tokens = {}

    def token(user_id: str) -> str:
        if user_id not in tokens:
            tokens[user_id] = session_token(client, demo_login(client, user_id))
        return tokens[user_id]

    def _auth(user_id: str) -> dict:
        return bearer(token(user_id))

    _auth.token = token
    return _auth


VISITOR_ID = "u_test_visitor"  # test-only account, never seeded


@pytest.fixture
def visitor(client):
    """Bearer headers of a plain signed-in member, for requests that need a session but no
    particular person (every content route does). A real account (password_hash set, so it
    also works with demo login off; no username, so nobody can sign in to it), no home, no friends, nothing unlocked, a fresh session
    per test: it stands where an anonymous request stood before sign-in was required."""
    token = "visitor-" + uuid.uuid4().hex
    conn = get_conn()
    try:
        conn.execute(
            "INSERT INTO users (id, account_type, display_name, avatar, color, created_at, password_hash)"
            " VALUES (?, 'member', 'Visitor', '🙂', '#64748b', ?, 'unusable-test-hash')"
            " ON CONFLICT (id) DO NOTHING",
            (VISITOR_ID, now_iso()),
        )
        for table in ("place_unlocks", "capsule_unlocks"):
            conn.execute(f"DELETE FROM {table} WHERE user_id = ?", (VISITOR_ID,))
        conn.execute("INSERT INTO sessions (token, user_id, created_at) VALUES (?, ?, ?)",
                     (hash_token(token), VISITOR_ID, now_iso()))
        conn.commit()
    finally:
        conn.close()
    return bearer(token)


@pytest.fixture
def db(client):
    conn = get_conn()
    try:
        yield conn
    finally:
        conn.close()


@pytest.fixture
def add_trip(db):
    """add_trip(user_id, lat, lng, timestamps) -> import id: a private footprint import
    with one visit at (lat, lng) per timestamp (they feed the 'frequent' role rule).
    Deleted after the test."""
    created = []

    def _add(user_id, lat, lng, timestamps):
        imp_id = new_id("imp")
        db.execute(
            "INSERT INTO footprint_imports (id, user_id, title, source, started_at, ended_at,"
            " point_count, visit_count, visibility, created_at)"
            " VALUES (?, ?, 'test trip', 'manual', ?, ?, ?, ?, 'private', ?)",
            (imp_id, user_id, min(timestamps), max(timestamps), len(timestamps), len(timestamps), now_iso()),
        )
        db.executemany(
            "INSERT INTO footprint_points (import_id, user_id, lat, lng, recorded_at, kind)"
            " VALUES (?, ?, ?, ?, ?, 'visit')",
            [(imp_id, user_id, lat, lng, t) for t in timestamps],
        )
        db.commit()
        created.append(imp_id)
        return imp_id

    yield _add
    db.rollback()
    for imp_id in created:  # points cascade
        db.execute("DELETE FROM footprint_imports WHERE id = ?", (imp_id,))
    db.commit()


@pytest.fixture
def make_capsule(client, auth, db):
    """make_capsule(user_id="u_an", expect=201, **fields) -> the new capsule, or the error
    JSON when `expect` is an error status. Posted at Fushimi unless fields say otherwise;
    every capsule it creates is deleted after the test."""
    created = []
    fushimi = preset_by_id("kyoto_fushimi")

    def _make(user_id="u_an", expect=201, **fields):
        payload = {"title": "Test capsule", "body": "Test message", **at(fushimi), **fields}
        res = client.post(f"{API}/capsules", json=payload, headers=auth(user_id))
        assert res.status_code == expect, res.text
        if expect != 201:
            return res.json()
        created.append(res.json()["capsule"]["id"])
        return res.json()["capsule"]

    yield _make
    db.rollback()
    for capsule_id in created:
        db.execute("DELETE FROM capsules WHERE id = ?", (capsule_id,))
    db.commit()


@pytest.fixture
def empty_db_url(_template_db):
    return _url_for(_create_from(_template_db))


@pytest.fixture
def empty_db(empty_db_url):
    conn = connect(empty_db_url)
    try:
        yield conn
    finally:
        conn.close()
