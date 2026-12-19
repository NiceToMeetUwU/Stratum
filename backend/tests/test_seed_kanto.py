"""Second demo cast (backend/app/seed/kanto): Ookayama, Jiyugaoka, Funabashi and their trips.

Most tests seed their own empty database: test_local_spots deletes every local-added place
from the shared session database after each of its tests, and this pack adds some.
"""
import re

from backend.app.core import config
from backend.app.core.areas import preset_by_id
from backend.app.core.geo import haversine_m
from backend.app.features.discover import seed as discover_seed
from backend.app.features.users import role_service
from backend.app.seed import SEEDS, kanto, run_seed
from backend.app.seed.kanto import capsules as kanto_capsules
from backend.app.seed.kanto import people, places, places_funabashi, trails

API = "/api/v1"
CAST = [u[0] for u in people.USERS]
CJK = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff]")


def _counts(conn):
    tables = ("users", "friendships", "footprint_imports", "places", "reviews", "capsules",
              "capsule_comments", "chat_messages")
    return {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tables}


def test_pack_is_additive_and_idempotent(empty_db):
    # A database that already holds the first cast (like the hosted one) gets the pack without --reset.
    for module in SEEDS[:SEEDS.index(kanto)]:  # the first cast only
        module.seed(empty_db)
    empty_db.commit()
    first = _counts(empty_db)
    run_seed(empty_db)
    added = _counts(empty_db)
    assert added["users"] == first["users"] + len(people.USERS)
    assert added["footprint_imports"] == first["footprint_imports"] + len(trails.IMPORTS)
    assert added["places"] == first["places"] + len(places.PLACES) + len(places_funabashi.PLACES)
    assert added["capsules"] == first["capsules"] + len(kanto_capsules.CAPSULES)
    run_seed(empty_db)
    assert _counts(empty_db) == added


def test_review_roles_follow_home_and_trips(empty_db):
    run_seed(empty_db)
    users = {r["id"]: dict(r) for r in empty_db.execute("SELECT * FROM users")}
    rows = empty_db.execute(
        "SELECT r.user_id, r.place_id, r.author_role, p.lat, p.lng FROM reviews r JOIN places p ON p.id = r.place_id"
        " WHERE r.user_id = ANY(?)", (CAST,)).fetchall()
    assert len(rows) == (sum(len(p["reviews"]) for p in places.PLACES + places_funabashi.PLACES)
                         + len(places.EXTRA_REVIEWS))
    for r in rows:
        u = users[r["user_id"]]
        home = haversine_m(u["home_lat"], u["home_lng"], r["lat"], r["lng"]) <= config.HOME_RADIUS_M
        assert r["author_role"] == ("local" if home else "traveler"), (r["user_id"], r["place_id"])
    roles = {(r["user_id"], r["place_id"]): r["author_role"] for r in rows}
    assert roles[("u_tomas", "plc_fushimi_backtrail")] == "traveler"     # 2-day Kyoto trip
    assert roles[("u_megan", "plc_ono_ferry")] == "traveler"             # Onomichi by bike
    assert roles[("u_tomas", "plc_funa_sanbanze")] == "traveler"         # visiting a friend
    assert roles[("u_aoi", "plc_funa_port")] == "local"
    # Sam lives in central Tokyo: a local anywhere in Tokyo, a traveler in Funabashi.
    sam = {pid: role for (uid, pid), role in roles.items() if uid == "u_sam"}
    assert {role for pid, role in sam.items() if pid.startswith("plc_funa")} <= {"traveler"}
    assert {role for pid, role in sam.items() if pid.startswith("plc_ooka") or pid.startswith("plc_jiyu")} <= {"local"}


def test_trips_never_make_anyone_a_frequent_local(empty_db):
    run_seed(empty_db)
    users = {r["id"]: dict(r) for r in empty_db.execute("SELECT * FROM users WHERE id = ANY(?)", (CAST,))}
    trips = {"u_tomas": "kyoto_fushimi", "u_kenji": "kyoto_nishijin", "u_megan": "onomichi"}
    for user_id, preset in trips.items():
        p = preset_by_id(preset)
        assert role_service.role_for(empty_db, users[user_id], p["lat"], p["lng"]) == "traveler", user_id
    # Sam's day visits never make him a 'frequent' local (he may still be a local by
    # home: Funabashi station is just inside 20 km of Ochanomizu).
    for preset in ("tokyo_ookayama", "tokyo_jiyugaoka", "funabashi"):
        p = preset_by_id(preset)
        ctx = role_service.compute_context(empty_db, users["u_sam"], p["lat"], p["lng"])
        assert ctx["reason"] != "frequent", preset
    ookayama = preset_by_id("tokyo_ookayama")
    assert role_service.role_for(empty_db, users["u_tomas"], ookayama["lat"], ookayama["lng"]) == "local"


def test_local_spots_follow_the_local_spot_rules(empty_db):
    run_seed(empty_db)
    users = {r["id"]: dict(r) for r in empty_db.execute("SELECT * FROM users")}
    spots = [p for p in places.PLACES + places_funabashi.PLACES if "added_by" in p]
    assert spots
    for p in spots:
        row = empty_db.execute("SELECT * FROM places WHERE id = ?", (p["id"],)).fetchone()
        assert row["added_by_user_id"] == p["added_by"] and row["merchant_id"] is None
        # No tags or photo; hidden_gem is the daily ranking's (a verified spot can be picked).
        assert row["tags"] == "[]" and row["photo_url"] is None
        adder = users[p["added_by"]]
        assert role_service.role_for(empty_db, adder, p["lat"], p["lng"]) == "local", p["id"]
        assert p["reviews"][0][0] == p["added_by"]


def test_funabashi_pack_reaches_a_database_seeded_before_it(empty_db):
    # Like the hosted database: the second cast is there, but places_funabashi did not exist yet.
    run_seed(empty_db)
    ids = [p["id"] for p in places_funabashi.PLACES]
    full = _counts(empty_db)
    empty_db.execute("DELETE FROM reviews WHERE place_id = ANY(?)", (ids,))
    empty_db.execute("DELETE FROM places WHERE id = ANY(?)", (ids,))
    empty_db.commit()
    assert _counts(empty_db)["places"] == full["places"] - len(ids)
    run_seed(empty_db)  # what `python -m backend.app.seed` does on the hosted database
    assert _counts(empty_db) == full
    run_seed(empty_db)
    assert _counts(empty_db) == full
    funabashi = preset_by_id("funabashi")
    for p in places_funabashi.PLACES:  # real public spots within 5 km of the Funabashi preset
        assert haversine_m(funabashi["lat"], funabashi["lng"], p["lat"], p["lng"]) <= 5000, p["id"]
        n = empty_db.execute("SELECT COUNT(*) FROM reviews WHERE place_id = ?", (p["id"],)).fetchone()[0]
        assert n == len(p["reviews"]), p["id"]


def test_first_cast_is_untouched(empty_db):
    run_seed(empty_db)
    friends = sorted(r[0] for r in empty_db.execute("SELECT friend_id FROM friendships WHERE user_id = 'u_an'"))
    assert friends == ["u_jay", "u_mika"]
    for place in discover_seed.PLACES:  # trip reviews keep every first-cast place within 2..5 reviews
        n = empty_db.execute("SELECT COUNT(*) FROM reviews WHERE place_id = ?", (place["id"],)).fetchone()[0]
        assert 2 <= n <= 5, place["id"]


def test_capsules_sit_on_their_authors_trail(empty_db):
    run_seed(empty_db)
    for cap in kanto_capsules.CAPSULES:
        cap_id, user_id, lat, lng, created_at = cap[0], cap[1], cap[4], cap[5], cap[10]
        points = empty_db.execute(
            "SELECT lat, lng FROM footprint_points WHERE user_id = ? AND substr(recorded_at, 1, 10) = ?",
            (user_id, created_at[:10])).fetchall()
        assert any(haversine_m(lat, lng, p["lat"], p["lng"]) <= 600 for p in points), cap_id


def test_seed_content_is_english(empty_db):
    run_seed(empty_db)
    for table, column in (("reviews", "body"), ("capsules", "body"), ("capsule_comments", "body"),
                          ("chat_messages", "body"), ("places", "description"), ("users", "bio")):
        for (text,) in empty_db.execute(f"SELECT {column} FROM {table}"):
            assert not CJK.search(text or ""), (table, text)


def test_new_presets_have_a_lively_chat(client, visitor):
    for preset in ("tokyo_ookayama", "tokyo_jiyugaoka", "funabashi"):
        p = preset_by_id(preset)
        msgs = client.get(f"{API}/chat/nearby", params={"lat": p["lat"], "lng": p["lng"]},
                          headers=visitor).json()["messages"]
        assert len(msgs) >= 8, preset
        assert len({m["user"]["id"] for m in msgs}) >= 3, preset
        assert {"local", "traveler", "merchant"} <= {m["author_role"] for m in msgs}, preset
