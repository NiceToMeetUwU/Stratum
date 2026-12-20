"""core: geo prefilters and helpers, location secret, session expiry, request body limit,
seeding, and the database helpers."""
import math
import random
from datetime import datetime, timedelta, timezone

import psycopg
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

from backend.app.core import config
from backend.app.core.db import APP_TABLES, Connection, connect, translate_sql
from backend.app.core.geo import approximate_point, bbox_around, bbox_sql, downsample, haversine_m, offset_point
from backend.app.core.ids import new_id, now_iso, parse_iso, to_iso
from backend.app.core.middleware import BodySizeLimitMiddleware
from backend.app.core.security import hash_token
from backend.app.features.stamps import seed as stamps_seed
from backend.app.features.users import role_service
from backend.app.seed import SEED_CONTENT_VERSION, SEEDS, run_seed, seed_status
from backend.app.seed import curated as curated_seed
from backend.app.seed.cli import main as seed_main
from backend.app.seed.places import PLACES
from conftest import API, CJK, bearer, demo_login, session_token


# ---- geo: bbox_around / bbox_sql ------------------------------------------------
def prefilter_hits(conn, points, lat, lng, radius_m):
    """Indexes of `points` that pass the bbox_sql prefilter, evaluated by Postgres in a
    temp table on `conn` (any connection: the rollback leaves the database as it was)."""
    try:
        conn.execute("CREATE TEMP TABLE pts (i integer, lat double precision, lng double precision)")
        conn.executemany("INSERT INTO pts VALUES (?, ?, ?)",
                         [(i, p[0], p[1]) for i, p in enumerate(points)])
        sql, params = bbox_sql(lat, lng, radius_m)
        return {r["i"] for r in conn.execute("SELECT i FROM pts WHERE " + sql, params)}
    finally:
        conn.rollback()  # drops the temp table again


def near_boundary_points(rng, lat, lng, radius_m, n):
    """n points inside the circle, most of them within 0.1% of its edge."""
    points = []
    for k in range(n):
        bearing = rng.uniform(0.0, 360.0) if k % 4 else k * 90.0 / 4  # incl. N/E/S/W-ish
        frac = 1.0 - rng.random() * 0.001 if k % 5 else rng.random()
        points.append(offset_point(lat, lng, radius_m * frac, math.radians(bearing)))
    return points


LATITUDES = [0.0, 12.5, -33.9, 35.0, 45.0, -55.0, 60.0, 63.4, 66.6, 70.0, -72.5, 75.0,
             78.2, 80.0, 82.5, 85.0, -86.0, 87.5, 88.0, 89.0, -89.0, 89.5, 89.9]
RADII = [25.0, 1500.0, 5000.0, 50_000.0, 400_000.0]


@pytest.mark.parametrize("lat", LATITUDES)
def test_bbox_sql_never_drops_points_inside_circle(db, lat):
    rng = random.Random(f"bbox-{lat}")
    for radius in RADII:
        for lng in (0.0, 135.77, -122.4, rng.uniform(-180, 180), 179.9, -179.9):
            points = [p for p in near_boundary_points(rng, lat, lng, radius, 120)
                      if haversine_m(lat, lng, p[0], p[1]) <= radius]
            assert len(points) > 60, "test generator produced too few inside points"
            hits = prefilter_hits(db, points, lat, lng, radius)
            missing = [points[i] for i in range(len(points)) if i not in hits]
            assert not missing, (
                f"bbox_sql dropped {len(missing)} in-circle points for center "
                f"({lat}, {lng}) r={radius}: first {missing[0]}"
            )


def test_bbox_around_contains_circle_and_stays_tight_at_mid_latitudes(db):
    min_lat, min_lng, max_lat, max_lng = bbox_around(35.0, 135.0, 5000)
    assert min_lat < 35.0 < max_lat and min_lng < 135.0 < max_lng
    # Conservative, but not absurdly so: about 2 * 5 km tall.
    assert haversine_m(min_lat, 135.0, max_lat, 135.0) < 10_100
    # A point 2 r away is excluded by the prefilter itself.
    far = offset_point(35.0, 135.0, 10_000, math.radians(90))
    assert prefilter_hits(db, [far], 35.0, 135.0, 5000) == set()


@pytest.mark.parametrize("lng", [179.9, -179.9])
def test_bbox_sql_wraps_the_antimeridian(db, lng):
    lat, radius = 51.0, 30_000.0
    sql, params = bbox_sql(lat, lng, radius)
    assert " OR " in sql, "a box crossing +/-180 must be split in two longitude ranges"
    assert all(-180.0 <= p <= 180.0 for p in params[2:])
    east = offset_point(lat, lng, radius * 0.9, math.radians(90))
    west = offset_point(lat, lng, radius * 0.9, math.radians(270))
    assert (east[1] < 0) != (west[1] < 0), "test points should sit on both sides of 180"
    opposite = (lat, lng - 180.0 if lng > 0 else lng + 180.0)  # other side of the world
    hits = prefilter_hits(db, [east, west, (lat, lng), opposite], lat, lng, radius)
    assert hits == {0, 1, 2}


@pytest.mark.parametrize("lat", [90.0, 89.99, -89.99, -90.0])
def test_bbox_sql_near_a_pole_allows_every_longitude(db, lat):
    radius = 5000.0
    sql, params = bbox_sql(lat, 10.0, radius)
    min_lat, _, max_lat, _ = bbox_around(lat, 10.0, radius)
    assert -90.0 <= min_lat <= max_lat <= 90.0
    across = offset_point(lat, 10.0, 2000.0, 0.0 if lat > 0 else math.pi)  # over the pole
    assert haversine_m(lat, 10.0, across[0], across[1]) <= radius
    assert prefilter_hits(db, [across, (lat, -170.0)], lat, 10.0, radius) == {0, 1}


# ---- geo: approximate_point, location secret, ids and small helpers --------------
@pytest.mark.parametrize("lat,lng", [(35.0, 135.77), (-33.9, 151.2), (64.1, -21.9), (10.0, 179.999), (0.0, -179.999)])
def test_approximate_point_contains_the_real_spot(lat, lng):
    for i in range(50):
        alat, alng = approximate_point(f"plc_{i}", lat, lng, 400, b"secret")
        d = haversine_m(lat, lng, alat, alng)
        assert 0.25 * 400 - 1 <= d <= 0.75 * 400 + 1
        assert -180.0 <= alng < 180.0


def test_approximate_point_is_stable_and_keyed():
    a = approximate_point("cap_x", 35.0, 135.77, 400, b"one")
    assert approximate_point("cap_x", 35.0, 135.77, 400, b"one") == a
    assert approximate_point("cap_x", 35.0, 135.77, 400, b"two") != a
    assert approximate_point("cap_y", 35.0, 135.77, 400, b"one") != a


def test_location_secret_prefers_env(monkeypatch):
    monkeypatch.setenv("STRATUM_LOCATION_SECRET", "abc")
    assert config.location_secret() == b"abc"
    monkeypatch.delenv("STRATUM_LOCATION_SECRET")
    first = config.location_secret()
    assert len(first) == 32 and config.location_secret() == first


def test_ids_times_and_geo_helpers():
    assert new_id("plc").startswith("plc_") and len(new_id("plc")) == 16
    ts = now_iso()
    assert ts.endswith("Z")
    assert parse_iso(ts).tzinfo is not None
    assert parse_iso("2023-11-18T09:00:00Z").hour == 9
    assert haversine_m(35.0, 135.0, 35.0, 135.0) == 0
    assert 110_000 < haversine_m(35.0, 135.0, 36.0, 135.0) < 112_000

    pts = [{"kind": "path", "i": i} for i in range(100)]
    pts[50]["kind"] = "visit"
    thinned = downsample(pts, 10)
    assert len(thinned) == 10
    assert pts[50] in thinned and thinned[0] is pts[0] and thinned[-1] is pts[-1]
    assert [p["i"] for p in thinned] == sorted(p["i"] for p in thinned)


# ---- session expiry --------------------------------------------------------------
def _days_ago_iso(days):
    return to_iso(datetime.now(timezone.utc) - timedelta(days=days))


@pytest.fixture
def member(make_user):
    """A demo account (no password), so demo login signs it in."""
    return make_user("Session Tester")


def test_expired_session_token_is_rejected(client, db, member):
    token = session_token(client, demo_login(client, member["id"]))
    headers = bearer(token)
    assert client.get(f"{API}/me", headers=headers).status_code == 200

    db.execute("UPDATE sessions SET created_at = ? WHERE token = ?",
               (_days_ago_iso(config.SESSION_TTL_DAYS + 1), hash_token(token)))
    db.commit()
    res = client.get(f"{API}/me", headers=headers)
    assert res.status_code == 401, "a token older than SESSION_TTL_DAYS must not authenticate"


def test_recent_session_token_still_works(client, db, member):
    token = session_token(client, demo_login(client, member["id"]))
    db.execute("UPDATE sessions SET created_at = ? WHERE token = ?",
               (_days_ago_iso(config.SESSION_TTL_DAYS - 1), hash_token(token)))
    db.commit()
    assert client.get(f"{API}/me", headers=bearer(token)).status_code == 200


def test_login_prunes_expired_sessions(client, db, make_user):
    old, other = make_user("Old Session"), make_user("New Session")
    db.execute("INSERT INTO sessions (token, user_id, created_at) VALUES (?, ?, ?)",
               ("expired-token-for-pruning", old["id"], _days_ago_iso(config.SESSION_TTL_DAYS + 5)))
    db.commit()
    token = session_token(client, demo_login(client, other["id"]))

    def exists(tok):
        return db.execute("SELECT 1 FROM sessions WHERE token = ?", (tok,)).fetchone() is not None

    assert not exists("expired-token-for-pruning"), "login should delete expired session rows"
    assert exists(hash_token(token)), "the new session must be committed by the router (hashed)"
    assert not exists(token), "the raw token must never be stored"


# ---- request body size limit -------------------------------------------------------
class _Payload(BaseModel):
    text: str


def _limited_app(max_bytes=1024, route_limits=None, allow_large=None):
    app = FastAPI()
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=max_bytes,
                       route_limits=route_limits, allow_large=allow_large)

    @app.post("/json")
    def echo_json(body: _Payload):
        return {"length": len(body.text)}

    @app.post("/big")
    def echo_big(body: _Payload):
        return {"length": len(body.text)}

    return app


async def _signed_in_only(scope):
    """allow_large stand-in: a request is 'signed in' when it sends `Authorization: Bearer ok`."""
    return (b"authorization", b"Bearer ok") in scope["headers"]


def _route_app(**kwargs):
    return _limited_app(route_limits={("POST", "/big"): 8192}, allow_large=_signed_in_only, **kwargs)


def _chunks(n):
    yield b'{"text": "'
    for _ in range(n):
        yield b"x" * 512
    yield b'"}'


def test_body_limit_route_pattern_matches_one_segment():
    """A "*" segment in route_limits matches any one path segment; other paths keep max_bytes."""
    mw = BodySizeLimitMiddleware(None, max_bytes=100, route_limits={
        ("POST", "/api/chat/popups/*/messages"): 5000, ("POST", "/api/exact"): 3000})
    assert mw._raised_limit("POST", "/api/chat/popups/pop_1/messages") == 5000
    assert mw._raised_limit("GET", "/api/chat/popups/pop_1/messages") is None
    assert mw._raised_limit("POST", "/api/chat/popups//messages") is None  # empty segment
    assert mw._raised_limit("POST", "/api/chat/popups/a/b/messages") is None
    assert mw._raised_limit("POST", "/api/chat/popups/pop_1") is None
    assert mw._raised_limit("POST", "/api/exact") == 3000


def test_body_limit_rejects_large_content_length():
    with TestClient(_limited_app()) as c:
        res = c.post("/json", json={"text": "x" * 4096})
        assert res.status_code == 413
        assert "too large" in res.json()["detail"]


def test_body_limit_rejects_oversized_chunked_body():
    def chunks():
        yield b'{"text": "'
        for _ in range(8):
            yield b"x" * 512
        yield b'"}'

    with TestClient(_limited_app()) as c:
        res = c.post("/json", content=chunks(), headers={"Content-Type": "application/json"})
        assert res.status_code == 413, res.text
        assert "too large" in res.json()["detail"]


def test_body_limit_lets_small_bodies_through():
    def chunks():
        yield b'{"text": '
        yield b'"hello"}'

    with TestClient(_limited_app()) as c:
        assert c.post("/json", json={"text": "hi"}).json() == {"length": 2}
        res = c.post("/json", content=chunks(), headers={"Content-Type": "application/json"})
        assert res.status_code == 200 and res.json() == {"length": 5}


def test_body_limit_route_limit_needs_allow_large():
    with TestClient(_route_app()) as c:
        signed_in = {"Authorization": "Bearer ok"}
        assert c.post("/big", json={"text": "x" * 4096}, headers=signed_in).json() == {"length": 4096}
        res = c.post("/big", content=_chunks(8), headers={**signed_in, "Content-Type": "application/json"})
        assert res.status_code == 200 and res.json() == {"length": 4096}
        # Over the raised limit: 413 with that limit.
        res = c.post("/big", json={"text": "x" * 9000}, headers=signed_in)
        assert res.status_code == 413 and "8 KB" in res.json()["detail"]
        # The raised limit is per route: other routes keep the default.
        assert c.post("/json", json={"text": "x" * 4096}, headers=signed_in).status_code == 413


def test_body_limit_route_without_session_gets_401_above_the_default():
    with TestClient(_route_app()) as c:
        # Small bodies pass (the route answers for itself), larger ones never get read.
        assert c.post("/big", json={"text": "hi"}).json() == {"length": 2}
        for headers in ({}, {"Authorization": "Bearer nope"}):
            res = c.post("/big", json={"text": "x" * 4096}, headers=headers)
            assert res.status_code == 401, res.text
            assert res.json() == {"detail": "Not authenticated"}
            assert res.headers["www-authenticate"] == "Bearer"
        res = c.post("/big", content=_chunks(8), headers={"Content-Type": "application/json"})
        assert res.status_code == 401, res.text


def test_body_limit_route_limit_skips_allow_large_for_other_routes():
    calls = []

    async def allow(scope):
        calls.append(scope["path"])
        return True

    app = _limited_app(route_limits={("POST", "/big"): 8192}, allow_large=allow)
    with TestClient(app) as c:
        c.post("/json", json={"text": "hi"})
        c.get("/big")
        c.post("/big", json={"text": "hi"})
    assert calls == ["/big"]  # one lookup, only for the listed (method, path)


@pytest.mark.parametrize("headers,expected", [
    ([(b"authorization", b"Bearer abc")], "abc"),
    ([(b"authorization", b"bearer  abc ")], "abc"),
    ([(b"authorization", b"Basic abc")], None),
    ([(b"cookie", b"other=1; stratum_session=tok")], "tok"),
    ([(b"authorization", b"Bearer abc"), (b"cookie", b"stratum_session=tok")], "abc"),  # Bearer first
    ([], None),
])
def test_body_limit_reads_the_session_token_like_the_routes(headers, expected):
    from backend.app.core.middleware import _scope_token
    assert _scope_token({"type": "http", "headers": headers}) == expected


def test_app_installs_body_limit(client):
    from backend.app.core.middleware import has_live_session
    from backend.app.main import API_PREFIX
    entries = [m for m in client.app.user_middleware if m.cls is BodySizeLimitMiddleware]
    assert len(entries) == 1
    kwargs = entries[0].kwargs
    assert kwargs["max_bytes"] == config.MAX_REQUEST_BODY_BYTES
    assert kwargs["allow_large"] is has_live_session
    assert kwargs["route_limits"] == {
        ("POST", f"{API_PREFIX}/capsules"): config.CAPSULE_REQUEST_BODY_BYTES,
        ("POST", f"{API_PREFIX}/places"): config.PLACE_REQUEST_BODY_BYTES,
        ("POST", f"{API_PREFIX}/footprints/import"): config.IMPORT_REQUEST_BODY_BYTES,
        ("POST", f"{API_PREFIX}/chat/popups/*/messages"): config.CHAT_MESSAGE_REQUEST_BODY_BYTES,
    }


def test_app_body_limits_before_auth(client, member):
    """An anonymous client never gets a large body read: the default limit applies to
    every route, and the import's large limit needs a live session."""
    big = "x" * (config.MAX_REQUEST_BODY_BYTES + 1)
    res = client.post(f"{API}/auth/login", json={"username": "a", "password": big})
    assert res.status_code == 413 and "64 KB" in res.json()["detail"]
    payload = {"data": big, "filename": "x.json", "visibility": "private"}
    res = client.post(f"{API}/footprints/import", json=payload)
    assert res.status_code == 401 and res.json()["detail"] == "Not authenticated"
    res = client.post(f"{API}/footprints/import", json=payload, headers=bearer("not-a-session"))
    assert res.status_code == 401
    # Signed in, the same body reaches the route (and fails there as an unknown format).
    res = client.post(f"{API}/footprints/import", json=payload, headers=member["headers"])
    assert res.status_code == 400, res.text
    assert "Unrecognized file format" in res.json()["detail"]


# ---- seeding ------------------------------------------------------------------------
def test_seed_order_curated_before_stamps():
    assert SEEDS == (curated_seed, stamps_seed), [m.__name__ for m in SEEDS]


def test_stamps_seed_sees_the_curated_places(monkeypatch, empty_db):
    """The stamps seed ranks today's picks from the seeded places, so every place and
    review must already be there when it runs."""
    seen = {}
    original = stamps_seed.seed

    def spy(conn):
        seen["places"] = conn.execute("SELECT COUNT(*) FROM places").fetchone()[0]
        seen["reviews"] = conn.execute("SELECT COUNT(*) FROM reviews").fetchone()[0]
        original(conn)

    monkeypatch.setattr(stamps_seed, "seed", spy)
    run_seed(empty_db)
    assert seen == {"places": len(PLACES), "reviews": len(PLACES)}


def test_seeded_review_roles_match_role_rules_at_the_place(empty_db):
    conn = empty_db
    run_seed(conn)
    rows = conn.execute(
        "SELECT r.id, r.user_id, r.author_role, p.lat, p.lng FROM reviews r"
        " JOIN places p ON p.id = r.place_id"
    ).fetchall()
    assert rows, "the seed should contain reviews"
    for r in rows:
        user = dict(conn.execute("SELECT * FROM users WHERE id = ?", (r["user_id"],)).fetchone())
        expected = role_service.role_for(conn, user, r["lat"], r["lng"])
        assert r["author_role"] == expected, f"{r['id']}: {r['author_role']} != {expected}"


def _add_old_content(conn):
    """Make a seeded database look like one from an older seed version: no marker, and a
    place that is not a curated one (as the old demo cast's places were)."""
    conn.execute("DELETE FROM schema_migrations WHERE version = ?", (SEED_CONTENT_VERSION,))
    conn.execute(
        "INSERT INTO places (id, merchant_id, added_by_user_id, name, category, description, lat, lng,"
        " area_label, hidden_gem, tags, photo_url, expires_at, created_at)"
        " VALUES ('plc_old_content', NULL, ?, 'Old place', 'food', 'From an older seed', 35.6, 139.68,"
        " 'Tokyo', 0, '[]', NULL, NULL, ?)",
        (curated_seed.ADMIN_ID, now_iso()),
    )
    conn.commit()


def _has_old_place(conn):
    return conn.execute("SELECT 1 FROM places WHERE id = 'plc_old_content'").fetchone() is not None


def _status_at(url):
    conn = connect(url)
    try:
        return seed_status(conn)
    finally:
        conn.close()


def test_seed_command_seeds_an_empty_database(empty_db_url):
    assert seed_main([], url=empty_db_url) == 0
    assert _status_at(empty_db_url) == "current"
    assert seed_main([], url=empty_db_url) == 0  # idempotent: second run keeps the rows


def test_seed_command_reset_rebuilds_outdated_content(empty_db_url):
    assert seed_main([], url=empty_db_url) == 0
    conn = connect(empty_db_url)
    try:
        _add_old_content(conn)
    finally:
        conn.close()
    assert seed_main([], url=empty_db_url) == 3  # outdated content is reported, not touched
    assert _status_at(empty_db_url) == "outdated"
    assert seed_main(["--reset"], url=empty_db_url) == 0
    assert _status_at(empty_db_url) == "current"
    conn = connect(empty_db_url)
    try:
        assert not _has_old_place(conn), "--reset must delete the old content"
        assert conn.execute("SELECT COUNT(*) FROM places").fetchone()[0] == len(PLACES)
    finally:
        conn.close()


def test_seed_command_refuses_to_reset_a_remote_database_without_opt_in():
    # Refused before any connection is attempted, so the host does not need to exist.
    remote = "postgresql://postgres:x@db.example.invalid:5432/postgres"
    assert seed_main(["--reset"], url=remote) == 2


def test_run_seed_is_idempotent_and_marks_the_database_current(caplog, empty_db):
    """Seeding twice changes no table (each seed skips the rows that exist), and a freshly
    seeded DB never asks for a reset."""
    conn = empty_db

    def counts():
        return {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in APP_TABLES}

    with caplog.at_level("WARNING", logger="stratum.seed"):
        assert run_seed(conn) is True
        before = counts()
        assert run_seed(conn) is True  # a second run on the same DB: still current
    assert counts() == before
    assert not caplog.records, "a freshly seeded DB must not ask for a reset"


def test_old_seed_content_is_reported_and_left_alone(caplog, empty_db):
    """A DB seeded by an older version (no SEED_CONTENT_VERSION marker, places that are not
    curated ones) keeps its old rows, so the seed must say a reset is needed."""
    conn = empty_db
    assert seed_status(conn) == "empty"
    run_seed(conn)
    assert seed_status(conn) == "current"
    # Without the marker but with only curated places, the seed marks it current again.
    conn.execute("DELETE FROM schema_migrations WHERE version = ?", (SEED_CONTENT_VERSION,))
    conn.commit()
    assert seed_status(conn) == "outdated"
    assert run_seed(conn) is True and seed_status(conn) == "current"
    # A place that is not a curated one is older content: reported, never fixed silently.
    _add_old_content(conn)
    assert seed_status(conn) == "outdated"
    with caplog.at_level("WARNING", logger="stratum.seed"):
        assert run_seed(conn) is False
    assert any("backend.app.seed --reset" in r.getMessage() for r in caplog.records)
    assert seed_status(conn) == "outdated"
    # Warning only: existing rows are never touched.
    assert _has_old_place(conn)
    assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] > 0


def test_seeded_text_is_english(empty_db):
    """Demo content is English (CLAUDE.md): no text column of a freshly seeded database
    holds kana, CJK ideographs or full-width forms, whichever seed step wrote it."""
    conn = empty_db
    run_seed(conn)
    columns = conn.execute(
        "SELECT table_name, column_name FROM information_schema.columns"
        " WHERE table_schema = 'public' AND data_type = 'text'"
    ).fetchall()
    multibyte, offenders = 0, []
    for col in columns:
        table, column = col["table_name"], col["column_name"]
        rows = conn.execute(  # only values with a multibyte character can match CJK
            f'SELECT "{column}" AS v FROM "{table}" WHERE octet_length("{column}") <> length("{column}")'
        ).fetchall()
        multibyte += len(rows)
        offenders += [(table, column, r["v"][:40]) for r in rows if CJK.search(r["v"])]
    assert multibyte, "the seeded emoji avatar must get through the multibyte filter"
    assert offenders == []


# ---- core.db: sqlite3-style placeholders -> psycopg -----------------------------------
@pytest.mark.parametrize("sql, expected", [
    ("SELECT * FROM t WHERE a = ? AND b = ?", "SELECT * FROM t WHERE a = %s AND b = %s"),
    ("WHERE c.user_id = :viewer AND c.id = :id", "WHERE c.user_id = %(viewer)s AND c.id = %(id)s"),
    ("SELECT '?' , ':x', \"a?b\" FROM t WHERE x = ?", "SELECT '?' , ':x', \"a?b\" FROM t WHERE x = %s"),
    ("SELECT 'it''s ?' WHERE y = ?", "SELECT 'it''s ?' WHERE y = %s"),
    ("SELECT x::text FROM t WHERE y = :v", "SELECT x::text FROM t WHERE y = %(v)s"),
    ("SELECT '20% off' WHERE z LIKE '%a' AND w = ?", "SELECT '20%% off' WHERE z LIKE '%%a' AND w = %s"),
    ("SELECT 1 -- what? :no\nWHERE a = ?", "SELECT 1 -- what? :no\nWHERE a = %s"),
    ("SELECT /* ? */ 1 WHERE a = ?", "SELECT /* ? */ 1 WHERE a = %s"),
    ("SELECT a % 2 FROM t", "SELECT a %% 2 FROM t"),
])
def test_translate_sql(sql, expected):
    assert translate_sql(sql) == expected


def test_rows_allow_name_and_index_access(db):
    row = db.execute("SELECT 7 AS n, 'x' AS s").fetchone()
    assert row["n"] == 7 and row[0] == 7 and row[1] == "x"
    assert dict(row) == {"n": 7, "s": "x"}


def test_numeric_results_are_floats(db):
    value = db.execute("SELECT ROUND(AVG(v), 2) AS a FROM (VALUES (4), (5), (5)) t(v)").fetchone()["a"]
    assert isinstance(value, float) and value == 4.67


def test_every_text_column_sorts_bytewise(db):
    """Every text column is COLLATE "C" (init_schema.sql), so ids and ISO timestamps sort
    byte by byte, whatever the server's default collation is."""
    rows = db.execute(
        "SELECT table_name, column_name, collation_name FROM information_schema.columns"
        " WHERE table_schema = 'public' AND data_type IN ('text', 'character varying')"
    ).fetchall()
    db.rollback()
    assert rows
    assert [f"{r['table_name']}.{r['column_name']}" for r in rows if r["collation_name"] != "C"] == []


# ---- connections -------------------------------------------------------------------
def test_closing_a_dropped_pooled_connection_still_releases_it(empty_db_url):
    """A connection the server dropped must still go back to the pool (which discards and
    replaces it); otherwise every drop would take one of the pool's few slots for good."""
    raw = psycopg.connect(empty_db_url)
    raw.close()  # as if the server had dropped it
    released = []
    Connection(raw, release=released.append).close()
    assert released == [raw]


def test_closing_a_pooled_connection_rolls_back_and_releases_it(empty_db_url):
    raw = psycopg.connect(empty_db_url)
    released = []
    conn = Connection(raw, release=released.append)
    conn.execute("CREATE TABLE scratch (x int)")
    assert conn.in_transaction
    conn.close()
    assert released == [raw] and not raw.closed
    assert raw.execute("SELECT to_regclass('scratch')").fetchone()[0] is None  # rolled back
    raw.close()
