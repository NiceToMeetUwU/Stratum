"""The curated seed (backend/app/seed, ARCHITECTURE §6) and `seed --reset --keep-user`.

Each test seeds its own fresh database (empty_db / empty_db_url), so the app's shared
test database is never touched.
"""
import pytest

from backend.app.core.ids import now_iso
from backend.app.features.stamps import areas as stamp_areas
from backend.app.features.stamps import service as stamps_service
from backend.app.features.stamps.scoring import MAX_PER_CATEGORY
from backend.app.seed import SEED_CONTENT_VERSION, run_seed, seed_status
from backend.app.seed.cli import main as seed_main
from backend.app.seed.curated import ADMIN_ID, review_id
from backend.app.seed.places import PLACES
from conftest import CJK

CATEGORIES = {"food", "cafe", "nature", "culture", "shop", "nightlife", "stay", "other"}


def counts(conn):
    return conn.execute(
        "SELECT (SELECT COUNT(*) FROM users) AS users, (SELECT COUNT(*) FROM places) AS places,"
        " (SELECT COUNT(*) FROM reviews) AS reviews, (SELECT COUNT(*) FROM daily_picks) AS picks"
    ).fetchone()


# ---- the data itself -----------------------------------------------------------------------
def test_curated_places_are_well_formed():
    ids = [p[0] for p in PLACES]
    names = [p[1] for p in PLACES]
    assert len(PLACES) == 112
    assert len(set(ids)) == len(ids) and len(set(names)) == len(names)
    for pid, name, category, lat, lng, rating, review in PLACES:
        assert pid.startswith("plc_") and pid == pid.lower(), pid
        assert category in CATEGORIES, pid
        assert 20 <= lat <= 46 and 122 <= lng <= 154, pid  # in Japan
        assert rating in (4, 5), pid
        assert 0 < len(review) <= 120 and review.endswith("."), pid
        assert not CJK.search(name + review), pid  # seed content is English


def test_every_stamp_area_has_enough_curated_places():
    for area in stamp_areas.STAMP_AREAS:
        inside = [p for p in PLACES if stamp_areas.area_near(p[3], p[4], margin_m=0) == area]
        assert len(inside) >= 6, area["id"]


# ---- seeding a fresh database -----------------------------------------------------------------
def test_seed_adds_the_admin_and_every_place_with_a_local_review(empty_db):
    conn = empty_db
    assert seed_status(conn) == "empty"
    assert run_seed(conn) is True
    users = [dict(r) for r in conn.execute("SELECT * FROM users")]
    assert [u["id"] for u in users] == [ADMIN_ID]
    admin = users[0]
    assert (admin["username"], admin["account_type"], admin["is_developer"], admin["is_curator"]) == \
        ("admin", "member", True, True)
    assert admin["password_hash"] is None  # a demo account: only demo login signs it in
    places = {r["id"]: dict(r) for r in conn.execute("SELECT * FROM places")}
    assert set(places) == {p[0] for p in PLACES}
    assert all(p["added_by_user_id"] == ADMIN_ID and p["merchant_id"] is None for p in places.values())
    reviews = {r["place_id"]: dict(r) for r in conn.execute("SELECT * FROM reviews")}
    for pid, _, _, _, _, rating, text in PLACES:
        review = reviews[pid]
        assert (review["id"], review["user_id"], review["rating"], review["body"], review["author_role"]) == \
            (review_id(pid), ADMIN_ID, rating, text, "local")  # a curator is local everywhere
    assert seed_status(conn) == "current"
    assert conn.execute("SELECT 1 FROM schema_migrations WHERE version = ?",
                        (SEED_CONTENT_VERSION,)).fetchone() is not None


def test_seed_ranks_six_stamps_per_area_and_they_are_the_gems(empty_db):
    conn = empty_db
    run_seed(conn)
    day = stamps_service.current_day()
    picks = [dict(r) for r in conn.execute("SELECT * FROM daily_picks WHERE day = ?", (day,))]
    for area in stamp_areas.STAMP_AREAS:
        mine = [p for p in picks if p["area_id"] == area["id"]]
        assert len(mine) == 6, area["id"]
        per_category = {}
        for p in mine:
            per_category[p["category"]] = per_category.get(p["category"], 0) + 1
        assert max(per_category.values()) <= MAX_PER_CATEGORY, area["id"]
    gems = {r["id"] for r in conn.execute("SELECT id FROM places WHERE hidden_gem = 1")}
    assert gems == {p["place_id"] for p in picks} and len(gems) == 6 * len(stamp_areas.STAMP_AREAS)


def test_seeding_twice_adds_nothing(empty_db):
    conn = empty_db
    run_seed(conn)
    before = dict(counts(conn))
    assert run_seed(conn) is True
    assert dict(counts(conn)) == before


def test_a_database_with_other_places_is_outdated(empty_db):
    """Leftover content from an older seed (here: one extra place) keeps the marker off."""
    conn = empty_db
    conn.execute("INSERT INTO users (id, account_type, display_name, avatar, color, created_at)"
                 " VALUES ('u_old', 'member', 'Old', '🙂', '#000000', ?)", (now_iso(),))
    conn.execute("INSERT INTO places (id, added_by_user_id, name, category, description, lat, lng, created_at)"
                 " VALUES ('plc_old_cast', 'u_old', 'Old place', 'food', '', 35.66, 139.67, ?)", (now_iso(),))
    conn.commit()
    assert run_seed(conn) is False
    assert seed_status(conn) == "outdated"


# ---- seed --reset --keep-user ---------------------------------------------------------------
def add_account(conn, user_id, username, real=True):
    conn.execute(
        "INSERT INTO users (id, account_type, display_name, avatar, color, created_at, username, password_hash)"
        " VALUES (?, 'member', ?, '🙂', '#000000', ?, ?, ?)",
        (user_id, username.title(), now_iso(), username, "scrypt$test" if real else None))
    conn.execute("INSERT INTO sessions (token, user_id, created_at) VALUES (?, ?, ?)",
                 (f"hash-{user_id}", user_id, now_iso()))
    conn.execute(
        "INSERT INTO footprint_imports (id, user_id, title, source, started_at, ended_at, point_count,"
        " visit_count, visibility, created_at) VALUES (?, ?, 'trip', 'manual', ?, ?, 0, 0, 'private', ?)",
        (f"imp_{user_id}", user_id, now_iso(), now_iso(), now_iso()))


def test_reset_keeps_the_named_accounts_and_only_what_is_theirs(empty_db, empty_db_url):
    conn = empty_db
    run_seed(conn)
    add_account(conn, "u_keep", "keepme")
    add_account(conn, "u_drop", "dropme", real=False)
    conn.execute("INSERT INTO friendships (user_id, friend_id, created_at) VALUES ('u_keep', 'u_drop', ?),"
                 " ('u_drop', 'u_keep', ?)", (now_iso(), now_iso()))
    conn.execute("INSERT INTO places (id, added_by_user_id, name, category, description, lat, lng, created_at)"
                 " VALUES ('plc_by_keep', 'u_keep', 'Kept user spot', 'food', '', 35.60, 139.68, ?)", (now_iso(),))
    conn.commit()

    assert seed_main(["--reset", "--keep-user", "keepme", "--keep-user", "nobody"], url=empty_db_url) == 0

    conn.rollback()
    users = {r["id"] for r in conn.execute("SELECT id FROM users")}
    assert users == {"u_keep", ADMIN_ID}
    assert conn.execute("SELECT 1 FROM sessions WHERE user_id = 'u_keep'").fetchone() is not None
    assert conn.execute("SELECT 1 FROM footprint_imports WHERE id = 'imp_u_keep'").fetchone() is not None
    assert conn.execute("SELECT COUNT(*) AS n FROM friendships").fetchone()["n"] == 0
    # every place is gone (the kept account's own spot too) and the curated ones are back
    assert {r["id"] for r in conn.execute("SELECT id FROM places")} == {p[0] for p in PLACES}
    assert seed_status(conn) == "current"


def test_reset_without_keep_user_deletes_every_account(empty_db, empty_db_url):
    conn = empty_db
    add_account(conn, "u_gone", "gone")
    conn.commit()
    assert seed_main(["--reset"], url=empty_db_url) == 0
    conn.rollback()
    assert [r["id"] for r in conn.execute("SELECT id FROM users")] == [ADMIN_ID]


def test_keep_user_needs_reset(empty_db_url):
    with pytest.raises(SystemExit) as exc:
        seed_main(["--keep-user", "keepme"], url=empty_db_url)
    assert exc.value.code == 2


def test_admin_option_makes_kept_accounts_developers_and_curators(empty_db, empty_db_url):
    conn = empty_db
    add_account(conn, "u_teammate", "teammate")
    conn.commit()
    assert seed_main(["--reset", "--keep-user", "teammate", "--admin", "teammate", "--admin", "nobody"],
                     url=empty_db_url) == 0
    conn.rollback()
    row = conn.execute("SELECT is_developer, is_curator, password_hash FROM users WHERE id = 'u_teammate'").fetchone()
    assert (row["is_developer"], row["is_curator"]) == (True, True)
    assert row["password_hash"] == "scrypt$test"  # still a real account
    # an admin is a friend of every account (here: the seeded admin), both ways
    pairs = {(r["user_id"], r["friend_id"]) for r in conn.execute("SELECT user_id, friend_id FROM friendships")}
    assert pairs == {("u_teammate", ADMIN_ID), (ADMIN_ID, "u_teammate")}


def test_admin_option_takes_usernames_as_typed(empty_db, empty_db_url):
    conn = empty_db
    add_account(conn, "u_baila", "baila")
    conn.commit()
    assert seed_main(["--reset", "--keep-user", "Baila", "--admin", "BAILA"], url=empty_db_url) == 0
    conn.rollback()
    assert conn.execute("SELECT is_curator FROM users WHERE id = 'u_baila'").fetchone()["is_curator"] is True
