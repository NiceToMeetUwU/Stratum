"""core: geo prefilters, session expiry, request body limit, seed order."""
import math
import random
from datetime import datetime, timedelta, timezone

import psycopg
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

from backend.app.core import config
from backend.app.core.db import Connection, connect, translate_sql
from backend.app.core.geo import EARTH_RADIUS_M, approximate_point, bbox_around, bbox_sql, haversine_m
from backend.app.core.ids import to_iso
from backend.app.core.middleware import BodySizeLimitMiddleware
from backend.app.features.discover import seed as discover_seed
from backend.app.features.footprints import seed as footprints_seed
from backend.app.features.users import role_service
from backend.app.seed import SEED_CONTENT_VERSION, SEEDS, run_seed, seed_status
from backend.app.seed.cli import main as seed_main
from conftest import session_token
from backend.app.core.security import hash_token

API = "/api/v1"
KICHIJOJI = (35.7030, 139.5795)  # An is local here only via the 'frequent' rule


# ---- geo: bbox_around / bbox_sql ------------------------------------------------
def destination(lat, lng, bearing_deg, dist_m):
    """Point reached from (lat, lng) after dist_m along bearing_deg (same sphere as haversine_m)."""
    d = dist_m / EARTH_RADIUS_M
    p1, l1, b = math.radians(lat), math.radians(lng), math.radians(bearing_deg)
    p2 = math.asin(math.sin(p1) * math.cos(d) + math.cos(p1) * math.sin(d) * math.cos(b))
    l2 = l1 + math.atan2(math.sin(b) * math.sin(d) * math.cos(p1),
                         math.cos(d) - math.sin(p1) * math.sin(p2))
    lng2 = (math.degrees(l2) + 540.0) % 360.0 - 180.0  # normalise to [-180, 180)
    return math.degrees(p2), lng2


def prefilter_hits(conn, points, lat, lng, radius_m):
    """Indexes of `points` that pass the bbox_sql prefilter, evaluated by Postgres."""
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
        points.append(destination(lat, lng, bearing, radius_m * frac))
    return points


LATITUDES = [0.0, 12.5, -33.9, 35.0, 45.0, -55.0, 60.0, 63.4, 66.6, 70.0, -72.5, 75.0,
             78.2, 80.0, 82.5, 85.0, -86.0, 87.5, 88.0, 89.0, -89.0, 89.5, 89.9]
RADII = [25.0, 1500.0, 5000.0, 50_000.0, 400_000.0]


@pytest.mark.parametrize("lat", LATITUDES)
def test_bbox_sql_never_drops_points_inside_circle(empty_db, lat):
    rng = random.Random(f"bbox-{lat}")
    for radius in RADII:
        for lng in (0.0, 135.77, -122.4, rng.uniform(-180, 180), 179.9, -179.9):
            points = [p for p in near_boundary_points(rng, lat, lng, radius, 120)
                      if haversine_m(lat, lng, p[0], p[1]) <= radius]
            assert len(points) > 60, "test generator produced too few inside points"
            hits = prefilter_hits(empty_db, points, lat, lng, radius)
            missing = [points[i] for i in range(len(points)) if i not in hits]
            assert not missing, (
                f"bbox_sql dropped {len(missing)} in-circle points for center "
                f"({lat}, {lng}) r={radius}: first {missing[0]}"
            )


def test_bbox_around_contains_circle_and_stays_tight_at_mid_latitudes(empty_db):
    min_lat, min_lng, max_lat, max_lng = bbox_around(35.0, 135.0, 5000)
    assert min_lat < 35.0 < max_lat and min_lng < 135.0 < max_lng
    # Conservative, but not absurdly so: about 2 * 5 km tall.
    assert haversine_m(min_lat, 135.0, max_lat, 135.0) < 10_100
    # A point 2 r away is excluded by the prefilter itself.
    far = destination(35.0, 135.0, 90.0, 10_000)
    assert prefilter_hits(empty_db, [far], 35.0, 135.0, 5000) == set()


@pytest.mark.parametrize("lng", [179.9, -179.9])
def test_bbox_sql_wraps_the_antimeridian(empty_db, lng):
    lat, radius = 51.0, 30_000.0
    sql, params = bbox_sql(lat, lng, radius)
    assert " OR " in sql, "a box crossing +/-180 must be split in two longitude ranges"
    assert all(-180.0 <= p <= 180.0 for p in params[2:])
    east = destination(lat, lng, 90.0, radius * 0.9)
    west = destination(lat, lng, 270.0, radius * 0.9)
    assert (east[1] < 0) != (west[1] < 0), "test points should sit on both sides of 180"
    opposite = (lat, lng - 180.0 if lng > 0 else lng + 180.0)  # other side of the world
    hits = prefilter_hits(empty_db, [east, west, (lat, lng), opposite], lat, lng, radius)
    assert hits == {0, 1, 2}


@pytest.mark.parametrize("lat", [90.0, 89.99, -89.99, -90.0])
def test_bbox_sql_near_a_pole_allows_every_longitude(empty_db, lat):
    radius = 5000.0
    sql, params = bbox_sql(lat, 10.0, radius)
    min_lat, _, max_lat, _ = bbox_around(lat, 10.0, radius)
    assert -90.0 <= min_lat <= max_lat <= 90.0
    across = destination(lat, 10.0, 0.0 if lat > 0 else 180.0, 2000.0)  # over the pole
    assert haversine_m(lat, 10.0, across[0], across[1]) <= radius
    assert prefilter_hits(empty_db, [across, (lat, -170.0)], lat, 10.0, radius) == {0, 1}


# ---- session expiry --------------------------------------------------------------
def _fresh_token(client, user_id="u_leo"):
    res = client.post(f"{API}/auth/demo-login", json={"user_id": user_id})
    assert res.status_code == 200, res.text
    return session_token(client, res)


def _days_ago_iso(days):
    return to_iso(datetime.now(timezone.utc) - timedelta(days=days))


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


def test_expired_session_token_is_rejected(client, db):
    token = _fresh_token(client)
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get(f"{API}/me", headers=headers).status_code == 200

    db.execute("UPDATE sessions SET created_at = ? WHERE token = ?",
               (_days_ago_iso(config.SESSION_TTL_DAYS + 1), hash_token(token)))
    db.commit()
    res = client.get(f"{API}/me", headers=headers)
    assert res.status_code == 401, "a token older than SESSION_TTL_DAYS must not authenticate"


def test_recent_session_token_still_works(client, db):
    token = _fresh_token(client)
    db.execute("UPDATE sessions SET created_at = ? WHERE token = ?",
               (_days_ago_iso(config.SESSION_TTL_DAYS - 1), hash_token(token)))
    db.commit()
    assert client.get(f"{API}/me", headers={"Authorization": f"Bearer {token}"}).status_code == 200


def test_login_prunes_expired_sessions(client, db):
    db.execute("INSERT INTO sessions (token, user_id, created_at) VALUES (?, ?, ?)",
               ("expired-token-for-pruning", "u_leo", _days_ago_iso(config.SESSION_TTL_DAYS + 5)))
    db.commit()
    token = _fresh_token(client, "u_jay")

    def exists(tok):
        return db.execute("SELECT 1 FROM sessions WHERE token = ?", (tok,)).fetchone() is not None

    assert not exists("expired-token-for-pruning"), "login should delete expired session rows"
    assert exists(hash_token(token)), "the new session must be committed by the router (hashed)"
    assert not exists(token), "the raw token must never be stored"


# ---- request body size limit -------------------------------------------------------
class _Payload(BaseModel):
    text: str


def _limited_app(max_bytes=1024):
    app = FastAPI()
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=max_bytes)

    @app.post("/json")
    def echo_json(body: _Payload):
        return {"length": len(body.text)}

    return app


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


def test_app_installs_body_limit(client):
    entries = [m for m in client.app.user_middleware if m.cls is BodySizeLimitMiddleware]
    assert len(entries) == 1
    assert entries[0].kwargs["max_bytes"] == config.MAX_REQUEST_BODY_BYTES


# ---- seed order ---------------------------------------------------------------------
def test_seed_order_footprints_before_discover():
    order = [m.__name__ for m in SEEDS]
    assert SEEDS.index(footprints_seed) < SEEDS.index(discover_seed), order


def test_discover_seed_sees_footprints(monkeypatch, empty_db):
    """When discover seeds reviews, the 'frequent place' rule must already have data."""
    seen = {}
    original = discover_seed.seed

    def spy(conn):
        seen["points"] = conn.execute("SELECT COUNT(*) FROM footprint_points").fetchone()[0]
        an = dict(conn.execute("SELECT * FROM users WHERE id = 'u_an'").fetchone())
        seen["an_kichijoji"] = role_service.compute_context(conn, an, *KICHIJOJI)
        original(conn)

    monkeypatch.setattr(discover_seed, "seed", spy)
    run_seed(empty_db)
    assert seen["points"] > 0, "footprints must be seeded before discover"
    assert seen["an_kichijoji"]["role"] == "local"
    assert seen["an_kichijoji"]["reason"] == "frequent"


def test_seeded_review_roles_match_role_rules_at_the_place(empty_db):
    conn = empty_db
    run_seed(conn)
    rows = conn.execute(
        "SELECT r.id, r.user_id, r.author_role, p.lat, p.lng FROM reviews r"
        " JOIN places p ON p.id = r.place_id"
    ).fetchall()
    assert rows, "the demo seed should contain reviews"
    for r in rows:
        user = dict(conn.execute("SELECT * FROM users WHERE id = ?", (r["user_id"],)).fetchone())
        expected = role_service.role_for(conn, user, r["lat"], r["lng"])
        assert r["author_role"] == expected, f"{r['id']}: {r['author_role']} != {expected}"


def test_seed_status_reports_empty_current_and_outdated(empty_db):
    conn = empty_db
    assert seed_status(conn) == "empty"
    run_seed(conn)
    assert seed_status(conn) == "current"
    conn.execute("DELETE FROM schema_migrations WHERE version = ?", (SEED_CONTENT_VERSION,))
    conn.commit()
    assert seed_status(conn) == "outdated"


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
        conn.execute("DELETE FROM schema_migrations WHERE version = ?", (SEED_CONTENT_VERSION,))
        conn.commit()
    finally:
        conn.close()
    assert seed_main([], url=empty_db_url) == 3  # outdated content is reported, not touched
    assert _status_at(empty_db_url) == "outdated"
    assert seed_main(["--reset"], url=empty_db_url) == 0
    assert _status_at(empty_db_url) == "current"


def test_seed_command_refuses_to_reset_a_remote_database_without_opt_in():
    # Refused before any connection is attempted, so the host does not need to exist.
    remote = "postgresql://postgres:x@db.example.invalid:5432/postgres"
    assert seed_main(["--reset"], url=remote) == 2


def test_run_seed_is_idempotent(empty_db):
    conn = empty_db
    run_seed(conn)
    counts = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
              for t in ("users", "footprint_points", "places", "reviews")}
    run_seed(conn)
    again = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in counts}
    assert again == counts


def test_run_seed_marks_a_fresh_database_as_current(caplog, empty_db):
    conn = empty_db
    with caplog.at_level("WARNING", logger="stratum.seed"):
        assert run_seed(conn) is True
        assert run_seed(conn) is True  # second start on the same DB: still current
    assert not caplog.records, "a freshly seeded DB must not ask for a reset"


def test_run_seed_warns_when_the_database_has_old_seed_content(caplog, empty_db):
    """A DB seeded before SEED_CONTENT_VERSION existed keeps its old demo rows
    (seeds skip non-empty tables), so the seed must say a reset is needed."""
    from backend.app.seed import SEED_CONTENT_VERSION

    conn = empty_db
    run_seed(conn)
    conn.execute("DELETE FROM schema_migrations WHERE version = ?", (SEED_CONTENT_VERSION,))
    conn.commit()
    with caplog.at_level("WARNING", logger="stratum.seed"):
        assert run_seed(conn) is False
    assert any("backend.app.seed --reset" in r.getMessage() for r in caplog.records)
    # Warning only: existing rows are never touched.
    assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] > 0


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
