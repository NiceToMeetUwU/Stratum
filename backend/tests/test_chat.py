"""chat feature: nearby messages, posting + role snapshots, WebSocket fan-out,
presence, seed data and the (prototype-only) demo auto-reply. See docs/API.md "chat"."""
import asyncio
import random
import time

import pytest
from starlette.websockets import WebSocketDisconnect

from backend.app.core.areas import preset_by_id
from backend.app.core.geo import haversine_m
from backend.app.core.ids import parse_iso
from backend.app.features.chat import demo_autoreply, seed as chat_seed, service
from backend.app.features.chat.ws import manager, parse_position

API = "/api/v1"
DEMACHI = preset_by_id("kyoto_demachi")
FUSHIMI = preset_by_id("kyoto_fushimi")
SHIMOKITA = preset_by_id("home_shimokita")
ONOMICHI = preset_by_id("onomichi")
SAPPORO = {"lat": 43.0618, "lng": 141.3545}  # no seeded chat, no seeded locals
MESSAGE_KEYS = {"id", "user", "body", "author_role", "area_label", "lat", "lng", "distance_m", "created_at"}
USER_KEYS = {"id", "display_name", "avatar", "color", "account_type"}


@pytest.fixture(autouse=True)
def _cleanup_messages(client, db):
    """Delete messages created by a test so tests stay independent of each other."""
    before = {r["id"] for r in db.execute("SELECT id FROM chat_messages")}
    yield
    after = {r["id"] for r in db.execute("SELECT id FROM chat_messages")}
    new = after - before
    if new:
        db.executemany("DELETE FROM chat_messages WHERE id = ?", [(i,) for i in new])
        db.commit()


def nearby(client, point, **params):
    query = {"lat": point["lat"], "lng": point["lng"]}
    query.update(params)
    res = client.get(f"{API}/chat/nearby", params=query)
    assert res.status_code == 200, res.text
    return res.json()


def post(client, headers, body, point, north_m=0.0):
    lat = point["lat"] + north_m / 111320.0
    return client.post(f"{API}/chat/messages", json={"body": body, "lat": lat, "lng": point["lng"]}, headers=headers)


def ws_url(client, auth, user_id):
    token = auth(user_id)["Authorization"].split(" ", 1)[1]
    return f"{API}/chat/ws?token={token}"


def send_position(ws, point, radius_m=3000):
    ws.send_json({"type": "position", "lat": point["lat"], "lng": point["lng"], "radius_m": radius_m})


# ---- GET /chat/nearby ---------------------------------------------------------
def test_nearby_shape_and_order(client):
    data = nearby(client, DEMACHI)
    assert set(data) == {"area_label", "radius_m", "online_count", "messages"}
    assert data["area_label"] == "京都・出町柳"
    assert data["radius_m"] == 3000
    assert data["online_count"] == 0
    msgs = data["messages"]
    assert msgs, "seeded messages expected"
    assert set(msgs[0]) == MESSAGE_KEYS
    assert set(msgs[0]["user"]) == USER_KEYS
    assert msgs[0]["id"].startswith("msg_")
    times = [m["created_at"] for m in msgs]
    assert times == sorted(times), "oldest -> newest"
    assert all(t.endswith("Z") for t in times)


def test_nearby_distance_is_relative_to_query_point(client):
    for m in nearby(client, DEMACHI)["messages"]:
        expected = round(haversine_m(DEMACHI["lat"], DEMACHI["lng"], m["lat"], m["lng"]))
        assert m["distance_m"] == expected
        assert isinstance(m["distance_m"], int)
        assert m["distance_m"] <= 3000


def test_nearby_radius_filters_exactly(client):
    small = nearby(client, DEMACHI, radius_m=150)
    assert small["radius_m"] == 150
    big = nearby(client, DEMACHI)
    assert 0 < len(small["messages"]) < len(big["messages"])
    assert all(m["distance_m"] <= 150 for m in small["messages"])


def test_nearby_limit_returns_newest_oldest_first(client):
    full = nearby(client, DEMACHI)["messages"]
    last3 = nearby(client, DEMACHI, limit=3)["messages"]
    assert [m["id"] for m in last3] == [m["id"] for m in full[-3:]]


def test_nearby_empty_area(client):
    data = nearby(client, SAPPORO)
    assert data["messages"] == []
    assert data["online_count"] == 0
    assert data["area_label"] == "43.062, 141.355"


def test_nearby_areas_do_not_leak(client):
    demachi_ids = {m["id"] for m in nearby(client, DEMACHI)["messages"]}
    fushimi_ids = {m["id"] for m in nearby(client, FUSHIMI)["messages"]}
    assert demachi_ids and fushimi_ids and not (demachi_ids & fushimi_ids)


def test_nearby_is_public(client):
    assert client.get(f"{API}/chat/nearby", params={"lat": 35, "lng": 135}).status_code == 200


@pytest.mark.parametrize("params", [
    {},
    {"lat": 35.0},
    {"lng": 135.0},
    {"lat": 95, "lng": 135},
    {"lat": 35, "lng": 181},
    {"lat": "abc", "lng": 135},
    {"lat": 35, "lng": 135, "radius_m": 0},
    {"lat": 35, "lng": 135, "radius_m": 100_000},
    {"lat": 35, "lng": 135, "limit": 0},
    {"lat": 35, "lng": 135, "limit": 1000},
])
def test_nearby_validation(client, params):
    assert client.get(f"{API}/chat/nearby", params=params).status_code == 422


# ---- POST /chat/messages ------------------------------------------------------
def test_post_requires_auth(client):
    body = {"body": "hi", "lat": DEMACHI["lat"], "lng": DEMACHI["lng"]}
    assert client.post(f"{API}/chat/messages", json=body).status_code == 401
    bad = {"Authorization": "Bearer nope"}
    assert client.post(f"{API}/chat/messages", json=body, headers=bad).status_code == 401


def test_post_creates_message(client, auth):
    res = post(client, auth("u_leo"), "  Hello 出町柳!  ", DEMACHI)
    assert res.status_code == 201, res.text
    msg = res.json()["message"]
    assert set(msg) == MESSAGE_KEYS
    assert msg["body"] == "Hello 出町柳!"  # trimmed
    assert msg["user"]["id"] == "u_leo"
    assert set(msg["user"]) == USER_KEYS
    assert msg["area_label"] == "京都・出町柳"
    assert msg["distance_m"] == 0
    assert msg["lat"] == pytest.approx(DEMACHI["lat"])
    assert msg["created_at"].endswith("Z")
    # visible in the nearby list as the newest message
    assert nearby(client, DEMACHI)["messages"][-1]["id"] == msg["id"]


@pytest.mark.parametrize("user_id,point,role", [
    ("u_an", SHIMOKITA, "local"),       # at home
    ("u_an", DEMACHI, "traveler"),      # far from home
    ("u_mika", DEMACHI, "local"),
    ("u_leo", ONOMICHI, "traveler"),
    ("u_m_kamo", DEMACHI, "merchant"),  # merchants always merchant
    ("u_m_kamo", SHIMOKITA, "merchant"),
])
def test_post_author_role(client, auth, user_id, point, role):
    res = post(client, auth(user_id), "role check", point)
    assert res.status_code == 201
    assert res.json()["message"]["author_role"] == role


def test_author_role_is_a_snapshot(client, auth, db):
    msg = post(client, auth("u_leo"), "旅人視角", DEMACHI).json()["message"]
    assert msg["author_role"] == "traveler"
    home = db.execute("SELECT home_lat, home_lng FROM users WHERE id = 'u_leo'").fetchone()
    db.execute("UPDATE users SET home_lat = ?, home_lng = ? WHERE id = 'u_leo'", (DEMACHI["lat"], DEMACHI["lng"]))
    db.commit()
    try:
        stored = [m for m in nearby(client, DEMACHI)["messages"] if m["id"] == msg["id"]][0]
        assert stored["author_role"] == "traveler"  # unchanged after "moving"
        newer = post(client, auth("u_leo"), "now a local", DEMACHI).json()["message"]
        assert newer["author_role"] == "local"
    finally:
        db.execute("UPDATE users SET home_lat = ?, home_lng = ? WHERE id = 'u_leo'", (home["home_lat"], home["home_lng"]))
        db.commit()


@pytest.mark.parametrize("payload", [
    {"body": "", "lat": 35, "lng": 135},
    {"body": "   \n ", "lat": 35, "lng": 135},
    {"body": "x" * 501, "lat": 35, "lng": 135},
    {"body": "hi", "lng": 135},
    {"body": "hi", "lat": 35},
    {"body": "hi", "lat": -91, "lng": 135},
    {"body": "hi", "lat": 35, "lng": 200},
    {"lat": 35, "lng": 135},
    {"body": 123, "lat": 35, "lng": 135},
])
def test_post_validation(client, auth, payload):
    assert client.post(f"{API}/chat/messages", json=payload, headers=auth("u_an")).status_code == 422


def test_post_max_length_ok(client, auth):
    res = post(client, auth("u_an"), "字" * 500, SAPPORO)
    assert res.status_code == 201
    assert len(res.json()["message"]["body"]) == 500


def test_post_body_is_stored_verbatim(client, auth):
    body = "<script>alert(1)</script> & 'quotes'"
    msg = post(client, auth("u_an"), body, SAPPORO).json()["message"]
    assert msg["body"] == body  # escaping is the frontend's job (textContent)


# ---- WebSocket ----------------------------------------------------------------
@pytest.mark.parametrize("query", ["", "?token=", "?token=bogus"])
def test_ws_rejects_bad_token(client, query):
    with client.websocket_connect(f"{API}/chat/ws{query}") as ws:
        with pytest.raises(WebSocketDisconnect) as exc:
            ws.receive_json()
    assert exc.value.code == 4401


def test_ws_ping_pong(client, auth):
    with client.websocket_connect(ws_url(client, auth, "u_an")) as ws:
        ws.send_json({"type": "ping"})
        assert ws.receive_json() == {"type": "pong"}


def test_ws_ignores_malformed_frames(client, auth):
    with client.websocket_connect(ws_url(client, auth, "u_an")) as ws:
        ws.send_text("not json")
        ws.send_json(["a", "list"])
        ws.send_json({"type": "unknown"})
        ws.send_json({"type": "position", "lat": 999, "lng": 0})       # out of range
        ws.send_json({"type": "position", "lat": "x", "lng": 0})       # not a number
        ws.send_json({"type": "ping"})
        assert ws.receive_json() == {"type": "pong"}  # nothing else was sent before


def test_ws_presence_and_radius_broadcast(client, auth):
    """mika + leo in 出町柳, an in 下北沢. Presence counts per circle; a message
    from leo reaches the two Kyoto sockets (distance per recipient) but not an."""
    with client.websocket_connect(ws_url(client, auth, "u_mika")) as mika, \
            client.websocket_connect(ws_url(client, auth, "u_leo")) as leo, \
            client.websocket_connect(ws_url(client, auth, "u_an")) as an:
        send_position(mika, DEMACHI)
        assert mika.receive_json() == {"type": "presence", "online_count": 1}

        leo_pos = {"lat": DEMACHI["lat"] + 0.002, "lng": DEMACHI["lng"]}  # ~220 m north
        send_position(leo, leo_pos)
        assert leo.receive_json() == {"type": "presence", "online_count": 2}
        assert mika.receive_json() == {"type": "presence", "online_count": 2}

        send_position(an, SHIMOKITA)
        assert an.receive_json() == {"type": "presence", "online_count": 1}

        # GET /chat/nearby reports live presence too
        assert nearby(client, DEMACHI)["online_count"] == 2
        assert nearby(client, SHIMOKITA)["online_count"] == 1

        res = post(client, auth("u_leo"), "有人在鴨川嗎?", leo_pos)
        assert res.status_code == 201
        msg_id = res.json()["message"]["id"]

        got_leo = leo.receive_json()
        assert got_leo["type"] == "message"
        assert got_leo["message"]["id"] == msg_id
        assert got_leo["message"]["distance_m"] == 0
        assert got_leo["message"]["author_role"] == "traveler"

        got_mika = mika.receive_json()
        assert got_mika["message"]["id"] == msg_id
        assert 200 < got_mika["message"]["distance_m"] < 240
        assert set(got_mika["message"]) == MESSAGE_KEYS

        an.send_json({"type": "ping"})
        assert an.receive_json() == {"type": "pong"}  # an (Tokyo) got no message

    # all sockets closed -> nobody online
    assert nearby(client, DEMACHI)["online_count"] == 0
    assert manager.connection_count() == 0


def test_ws_presence_counts_distinct_users_and_leave(client, auth):
    with client.websocket_connect(ws_url(client, auth, "u_mika")) as mika:
        send_position(mika, DEMACHI)
        assert mika.receive_json()["online_count"] == 1
        with client.websocket_connect(ws_url(client, auth, "u_jay")) as jay, \
                client.websocket_connect(ws_url(client, auth, "u_jay")) as jay2:  # 2 tabs, 1 user
            send_position(jay, DEMACHI)
            assert jay.receive_json()["online_count"] == 2
            assert mika.receive_json()["online_count"] == 2
            send_position(jay2, DEMACHI)
            assert jay2.receive_json()["online_count"] == 2  # still 2 distinct users
            assert nearby(client, DEMACHI)["online_count"] == 2
        # both jay sockets left -> mika is told (count changes 2 -> 1 once)
        assert mika.receive_json() == {"type": "presence", "online_count": 1}


def test_ws_position_update_moves_the_circle(client, auth):
    with client.websocket_connect(ws_url(client, auth, "u_an")) as an:
        send_position(an, SHIMOKITA)
        assert an.receive_json()["online_count"] == 1
        send_position(an, DEMACHI, radius_m=1000)  # always re-sent after a move
        assert an.receive_json() == {"type": "presence", "online_count": 1}
        post(client, auth("u_mika"), "出町柳的大家好", DEMACHI)
        got = an.receive_json()
        assert got["type"] == "message" and got["message"]["user"]["id"] == "u_mika"
        # outside the 1 km circle -> not delivered
        post(client, auth("u_mika"), "西陣這邊", preset_by_id("kyoto_nishijin"))
        an.send_json({"type": "ping"})
        assert an.receive_json() == {"type": "pong"}


def test_ws_unpositioned_connection_gets_no_messages(client, auth):
    with client.websocket_connect(ws_url(client, auth, "u_an")) as an:
        post(client, auth("u_mika"), "anyone?", DEMACHI)
        an.send_json({"type": "ping"})
        assert an.receive_json() == {"type": "pong"}
        assert nearby(client, DEMACHI)["online_count"] == 0  # not positioned -> not counted


def test_parse_position():
    assert parse_position({"lat": 35, "lng": 135}) == {"lat": 35.0, "lng": 135.0, "radius_m": 3000.0}
    assert parse_position({"lat": 35, "lng": 135, "radius_m": 10})["radius_m"] == 50
    assert parse_position({"lat": 35, "lng": 135, "radius_m": 0})["radius_m"] == 50  # 0 clamps, not default
    assert parse_position({"lat": 35, "lng": 135, "radius_m": None})["radius_m"] == 3000
    assert parse_position({"lat": 35, "lng": 135, "radius_m": 10 ** 9})["radius_m"] == 50_000
    assert parse_position({"lat": "35.5", "lng": "135"})["lat"] == 35.5
    for bad in ({}, {"lat": 35}, {"lat": None, "lng": 1}, {"lat": True, "lng": 1},
                {"lat": float("nan"), "lng": 1}, {"lat": 91, "lng": 0}, {"lat": 0, "lng": -181}):
        assert parse_position(bad) is None


# ---- seed ---------------------------------------------------------------------
@pytest.mark.parametrize("point", [DEMACHI, FUSHIMI, SHIMOKITA, ONOMICHI])
def test_seed_areas_have_a_lively_chat(client, point):
    msgs = nearby(client, point)["messages"]
    assert 8 <= len(msgs) <= 12
    assert len({m["user"]["id"] for m in msgs}) >= 3
    newest = msgs[-1]["created_at"]
    oldest = msgs[0]["created_at"]
    now = time.time()
    assert now - parse_iso(newest).timestamp() < 3600       # last message within the hour
    assert now - parse_iso(oldest).timestamp() < 24 * 3600  # minutes-to-hours ago


def test_seed_roles(client):
    demachi = nearby(client, DEMACHI)["messages"]
    roles = {(m["user"]["id"], m["author_role"]) for m in demachi}
    assert ("u_mika", "local") in roles
    assert ("u_leo", "traveler") in roles
    assert ("u_m_kamo", "merchant") in roles
    shimokita = nearby(client, SHIMOKITA)["messages"]
    assert ("u_an", "local") in {(m["user"]["id"], m["author_role"]) for m in shimokita}
    for m in demachi + shimokita:
        if m["user"]["account_type"] == "merchant":
            assert m["author_role"] == "merchant"


def test_seed_is_idempotent(db):
    count = db.execute("SELECT COUNT(*) FROM chat_messages").fetchone()[0]
    chat_seed.seed(db)
    db.commit()
    assert db.execute("SELECT COUNT(*) FROM chat_messages").fetchone()[0] == count


# ---- demo auto-reply (prototype-only) -----------------------------------------
def test_is_question():
    assert demo_autoreply.is_question("有推薦的早餐嗎？")
    assert demo_autoreply.is_question("crowded?")
    assert not demo_autoreply.is_question("今天天氣很好")


def test_pick_reply_matches_keywords():
    member = {"account_type": "member", "display_name": "美香 Mika"}
    merchant = {"account_type": "merchant", "display_name": "鴨川手沖咖啡（店主）"}
    rng = random.Random(1)
    breakfast = [r.replace("{area}", "京都・出町柳") for r in demo_autoreply.KEYWORD_REPLIES[0][1]]
    assert demo_autoreply.pick_reply("有推薦的早餐嗎？", member, "京都・出町柳", rng) in breakfast
    generic = demo_autoreply.pick_reply("嗨？", member, "x", rng)
    assert generic in demo_autoreply.GENERIC_REPLIES
    shop_reply = demo_autoreply.pick_reply("現在人多嗎？", merchant, "x", rng)
    assert shop_reply.endswith("歡迎來鴨川手沖咖啡坐坐～）")
    assert "{" not in shop_reply


def test_find_demo_responders(db):
    near_demachi = [u["id"] for u in service.find_demo_responders(db, DEMACHI["lat"], DEMACHI["lng"], 3000, "u_leo")]
    assert "u_mika" in near_demachi and "u_m_kamo" in near_demachi
    assert "u_leo" not in near_demachi and "u_an" not in near_demachi
    mika_excluded = service.find_demo_responders(db, DEMACHI["lat"], DEMACHI["lng"], 3000, "u_mika")
    assert "u_mika" not in [u["id"] for u in mika_excluded]
    shimokita = [u["id"] for u in service.find_demo_responders(db, SHIMOKITA["lat"], SHIMOKITA["lng"], 3000, "u_an")]
    assert shimokita == ["u_m_shimokita"]
    onomichi = [u["id"] for u in service.find_demo_responders(db, ONOMICHI["lat"], ONOMICHI["lng"], 3000, "u_jay")]
    assert onomichi == ["u_m_onomichi"]
    assert service.find_demo_responders(db, FUSHIMI["lat"], FUSHIMI["lng"], 3000, "u_an") == []
    assert service.find_demo_responders(db, SAPPORO["lat"], SAPPORO["lng"], 3000) == []


def test_autoreply_disabled_in_tests(client, auth):
    post(client, auth("u_an"), "有推薦的早餐嗎？", SHIMOKITA)
    assert not demo_autoreply._pending


def test_autoreply_posts_local_answer(client, auth, db, monkeypatch):
    monkeypatch.setenv("STRATUM_DEMO_AUTOREPLY", "1")
    monkeypatch.setattr(demo_autoreply, "REPLY_DELAY_S", 0.0)
    with client.websocket_connect(ws_url(client, auth, "u_an")) as an:
        send_position(an, SHIMOKITA)
        an.receive_json()  # presence
        question = post(client, auth("u_an"), "附近有安靜的咖啡廳嗎？", SHIMOKITA).json()["message"]
        assert an.receive_json()["message"]["id"] == question["id"]
        reply = an.receive_json()["message"]  # broadcast by the auto-reply task
    assert reply["user"]["id"] == "u_m_shimokita"
    assert reply["author_role"] == "merchant"
    assert "下北沢古著與唱片" in reply["body"]
    assert reply["created_at"] >= question["created_at"]


def test_autoreply_skips_merchants_statements_and_lonely_places(client, auth, monkeypatch):
    monkeypatch.setenv("STRATUM_DEMO_AUTOREPLY", "1")
    message = {"body": "有人嗎？", "lat": FUSHIMI["lat"], "lng": FUSHIMI["lng"],
               "area_label": "京都・伏見稻荷", "user": {"id": "u_an"}}

    async def run():
        assert demo_autoreply.maybe_schedule(message, {"account_type": "merchant"}) is None
        assert demo_autoreply.maybe_schedule(dict(message, body="statement"), {"account_type": "member"}) is None
        return await demo_autoreply.reply_to(message, delay_s=0)  # nobody local near 伏見

    assert asyncio.run(run()) is None
