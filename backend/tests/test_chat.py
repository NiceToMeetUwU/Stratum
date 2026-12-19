"""chat feature: area rooms, room and nearby messages, posting + role snapshots, WebSocket
fan-out, presence, seed data and the (prototype-only) demo auto-reply. See docs/API.md "chat"."""
import asyncio
import math
import random
import time

import pytest
from starlette.websockets import WebSocketDisconnect

from backend.app.core.areas import area_label_for, preset_by_id
from backend.app.core.db import get_conn
from backend.app.core.geo import haversine_m
from backend.app.core.ids import new_id, now_iso, parse_iso
from backend.app.features.chat import demo_autoreply, rooms, service
from backend.app.features.chat.ws import manager, parse_position
from conftest import API, CJK, moved_home

DEMACHI = preset_by_id("kyoto_demachi")
FUSHIMI = preset_by_id("kyoto_fushimi")
SHIMOKITA = preset_by_id("home_shimokita")
ONOMICHI = preset_by_id("onomichi")
SAPPORO = {"lat": 43.0618, "lng": 141.3545}  # no seeded chat, no seeded locals
NO_KNOWN_AREA = {"lat": 44.35, "lng": 143.35}  # eastern Hokkaido: >200 km from every known area
MESSAGE_KEYS = {"id", "user", "body", "author_role", "area_label", "lat", "lng", "distance_m", "room_id",
                "created_at"}
ROOM_KEYS = {"id", "kind", "names"}
SAKYO, KAMIGYO, SETAGAYA = "room_jp_26103", "room_jp_26102", "room_jp_13112"
# Demachiyanagi lies ~80 m east of the Kamo River border between Sakyo and Kamigyo.
_EAST_M = 111320.0 * math.cos(math.radians(DEMACHI["lat"]))
WEST_200 = {"lat": DEMACHI["lat"], "lng": DEMACHI["lng"] - 200 / _EAST_M}  # Kamigyo, ~120 m past the border
WEST_700 = {"lat": DEMACHI["lat"], "lng": DEMACHI["lng"] - 700 / _EAST_M}  # Kamigyo, ~620 m past it
USER_KEYS = {"id", "display_name", "avatar", "color", "account_type"}


@pytest.fixture(autouse=True)
def _cleanup_messages(request):
    """Delete messages created by a test so tests stay independent of each other.
    DB-free unit tests (no `client`) are left alone."""
    if "client" not in request.fixturenames:
        yield
        return
    db = request.getfixturevalue("db")  # before the test: pytest 9 refuses it in teardown
    before = {r["id"] for r in db.execute("SELECT id FROM chat_messages")}
    yield
    after = {r["id"] for r in db.execute("SELECT id FROM chat_messages")}
    new = after - before
    if new:
        db.executemany("DELETE FROM chat_messages WHERE id = ?", [(i,) for i in new])
        db.commit()


def nearby(client, headers, point, **params):
    """GET /chat/nearby around point as the signed-in caller `headers` (sign-in required)."""
    query = {"lat": point["lat"], "lng": point["lng"]}
    query.update(params)
    res = client.get(f"{API}/chat/nearby", params=query, headers=headers)
    assert res.status_code == 200, res.text
    return res.json()


def post(client, headers, body, point, room_id=None):
    payload = {"body": body, "lat": point["lat"], "lng": point["lng"]}
    if room_id is not None:
        payload["room_id"] = room_id
    return client.post(f"{API}/chat/messages", json=payload, headers=headers)


def current_room(client, headers, point, current_room_id=None):
    query = {"lat": point["lat"], "lng": point["lng"]}
    if current_room_id:
        query["current_room_id"] = current_room_id
    res = client.get(f"{API}/chat/rooms/current", params=query, headers=headers)
    assert res.status_code == 200, res.text
    return res.json()["room"]


def room_messages(client, headers, room_id, point, **params):
    """GET /chat/rooms/{room_id}/messages as the signed-in caller `headers` (sign-in required)."""
    query = {"lat": point["lat"], "lng": point["lng"]}
    query.update(params)
    res = client.get(f"{API}/chat/rooms/{room_id}/messages", params=query, headers=headers)
    assert res.status_code == 200, res.text
    return res.json()


def ws_connect(client, auth, user_id, origin=None):
    """Open the chat socket as user_id: browsers authenticate it with the session cookie."""
    token = auth.token(user_id)
    headers = {"cookie": f"stratum_session={token}"}
    if origin:
        headers["origin"] = origin
    return client.websocket_connect(f"{API}/chat/ws", headers=headers)


def send_position(ws, point, radius_m=3000, room_id=None):
    frame = {"type": "position", "lat": point["lat"], "lng": point["lng"], "radius_m": radius_m}
    if room_id is not None:
        frame["room_id"] = room_id
    ws.send_json(frame)


def receive_room(ws):
    """The "room" frame the server sends when a connection enters a room."""
    frame = ws.receive_json()
    assert frame["type"] == "room", frame
    assert set(frame["room"]) == ROOM_KEYS
    return frame["room"]["id"]


# ---- rooms (DB-free) ------------------------------------------------------------
@pytest.mark.parametrize("point,room_id", [
    (DEMACHI, SAKYO), (SHIMOKITA, SETAGAYA), (FUSHIMI, "room_jp_26109"), (ONOMICHI, "room_jp_34205"),
    ({"lat": 35.6340, "lng": 139.7158}, "room_jp_13109"),  # Meguro Station lies in Shinagawa ward
])
def test_room_for_known_areas(point, room_id):
    room = rooms.room_for(point["lat"], point["lng"])
    assert room["id"] == room_id and room["kind"] == "area"
    assert set(room["names"]) == {"en", "ja", "zh-TW"} and all(room["names"].values())


def test_room_names():
    assert rooms.room_by_id("room_jp_13109")["names"]["en"] == "Tokyo \u00b7 Shinagawa"
    assert rooms.room_by_id(SAKYO)["names"]["en"] == "Kyoto \u00b7 Sakyo"


@pytest.mark.parametrize("point", [SAPPORO, NO_KNOWN_AREA, {"lat": 25.0330, "lng": 121.5654}, {"lat": 35.55, "lng": 139.95}])
def test_room_outside_the_area_data_is_a_cell(point):
    room = rooms.room_for(point["lat"], point["lng"])
    assert room["kind"] == "cell" and room["id"].startswith("room_g5_") and len(room["id"]) == len("room_g5_") + 5
    assert rooms.room_by_id(room["id"]) == room
    assert rooms.room_for(point["lat"] + 0.0001, point["lng"])["id"] == room["id"]  # stable


def test_room_keeps_the_current_room_near_its_border():
    assert rooms.room_for(WEST_200["lat"], WEST_200["lng"])["id"] == KAMIGYO
    assert rooms.room_for(WEST_200["lat"], WEST_200["lng"], SAKYO)["id"] == SAKYO  # within 300 m: kept
    assert rooms.room_for(WEST_700["lat"], WEST_700["lng"], SAKYO)["id"] == KAMIGYO  # too far: left
    assert rooms.room_for(DEMACHI["lat"], DEMACHI["lng"], "room_jp_13112")["id"] == SAKYO  # far-away hint ignored
    assert rooms.room_for(DEMACHI["lat"], DEMACHI["lng"], "nonsense")["id"] == SAKYO


@pytest.mark.parametrize("room_id", ["room_jp_99999", "room_jp_", "room_g5_", "room_g5_aaaaa", "room_g5_xn76uu", "bad", ""])
def test_room_by_id_rejects_unknown_ids(room_id):
    assert rooms.room_by_id(room_id) is None  # "a" is not a geohash digit


# ---- GET /chat/rooms/... ------------------------------------------------------------
def test_current_room_endpoint(client, visitor):
    room = current_room(client, visitor, DEMACHI)
    assert set(room) == ROOM_KEYS and room["id"] == SAKYO
    assert current_room(client, visitor, WEST_200)["id"] == KAMIGYO
    assert current_room(client, visitor, WEST_200, SAKYO)["id"] == SAKYO
    assert client.get(f"{API}/chat/rooms/current", params={"lat": 91, "lng": 0}, headers=visitor).status_code == 422
    assert client.get(f"{API}/chat/rooms/current", params={"lat": 35, "lng": 135,
                                                            "current_room_id": "x" * 41},
                      headers=visitor).status_code == 422


def test_room_messages_shape_and_order(client, visitor):
    data = room_messages(client, visitor, SAKYO, DEMACHI)
    assert set(data) == {"room", "online_count", "messages"}
    assert data["room"]["id"] == SAKYO and data["online_count"] == 0
    msgs = data["messages"]
    assert 8 <= len(msgs) <= 12
    assert all(m["room_id"] == SAKYO for m in msgs)
    assert set(msgs[0]) == MESSAGE_KEYS
    times = [m["created_at"] for m in msgs]
    assert times == sorted(times)
    assert len(room_messages(client, visitor, SAKYO, DEMACHI, limit=3)["messages"]) == 3


def test_rooms_do_not_leak(client, visitor):
    """Kamigyo is across the river from Sakyo: its messages stay in its own room."""
    kamigyo = {m["id"] for m in room_messages(client, visitor, KAMIGYO, DEMACHI)["messages"]}
    sakyo = {m["id"] for m in room_messages(client, visitor, SAKYO, DEMACHI)["messages"]}
    assert not kamigyo & sakyo
    assert room_messages(client, visitor, SETAGAYA, DEMACHI)["messages"]
    assert not {m["id"] for m in room_messages(client, visitor, SETAGAYA, DEMACHI)["messages"]} & sakyo


def test_room_messages_readable_from_anywhere(client, visitor):
    """Read-only browsing: any room can be read; distance_m is relative to the reader."""
    msgs = room_messages(client, visitor, SETAGAYA, DEMACHI)["messages"]
    assert msgs and all(m["distance_m"] > 300_000 for m in msgs)  # Tokyo seen from Kyoto


@pytest.mark.parametrize("room_id,status", [("room_jp_99999", 404), ("bad", 404), ("x" * 41, 422)])
def test_room_messages_unknown_room(client, visitor, room_id, status):
    res = client.get(f"{API}/chat/rooms/{room_id}/messages", params={"lat": 35, "lng": 135}, headers=visitor)
    assert res.status_code == status


@pytest.mark.parametrize("params", [{}, {"lat": 35}, {"lat": 35, "lng": 135, "limit": 0},
                                    {"lat": 35, "lng": 135, "limit": 201}])
def test_room_messages_validation(client, visitor, params):
    assert client.get(f"{API}/chat/rooms/{SAKYO}/messages", params=params, headers=visitor).status_code == 422


def test_cell_room_messages(client, visitor, auth):
    room = current_room(client, visitor, SAPPORO)
    assert room["kind"] == "cell"
    msg = post(client, auth("u_leo"), "Snow festival today?", SAPPORO).json()["message"]
    assert msg["room_id"] == room["id"]
    assert [m["id"] for m in room_messages(client, visitor, room["id"], SAPPORO)["messages"]] == [msg["id"]]


def test_messages_from_before_rooms_belong_to_their_position(client, visitor, db):
    """Rows stored before rooms have no room_id: they are listed in the room of their published point."""
    lat, lng = service.coarse_position(DEMACHI["lat"] + 0.003, DEMACHI["lng"] + 0.003)
    message_id = new_id("msg")
    db.execute("INSERT INTO chat_messages (id, user_id, body, lat, lng, area_label, author_role, created_at)"
               " VALUES (?, 'u_mika', 'from before rooms', ?, ?, 'Kyoto', 'local', ?)",
               (message_id, lat, lng, now_iso()))
    db.commit()
    got = [m for m in room_messages(client, visitor, SAKYO, DEMACHI)["messages"] if m["id"] == message_id]
    assert len(got) == 1 and got[0]["room_id"] == SAKYO
    assert message_id not in {m["id"] for m in room_messages(client, visitor, KAMIGYO, DEMACHI)["messages"]}


# ---- GET /chat/nearby ---------------------------------------------------------
def test_nearby_shape_and_order(client, visitor):
    data = nearby(client, visitor, DEMACHI)
    assert set(data) == {"area_label", "radius_m", "online_count", "messages"}
    assert data["area_label"] == "Kyoto · Demachiyanagi"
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


def test_nearby_distance_is_relative_to_query_point(client, visitor):
    for m in nearby(client, visitor, DEMACHI)["messages"]:
        expected = round(haversine_m(DEMACHI["lat"], DEMACHI["lng"], m["lat"], m["lng"]))
        assert m["distance_m"] == expected
        assert isinstance(m["distance_m"], int)
        assert m["distance_m"] <= 3000


def test_nearby_radius_filters_exactly(client, visitor):
    small = nearby(client, visitor, DEMACHI, radius_m=150)
    assert small["radius_m"] == 150
    big = nearby(client, visitor, DEMACHI)
    assert 0 < len(small["messages"]) < len(big["messages"])
    assert all(m["distance_m"] <= 150 for m in small["messages"])


def test_radius_uses_the_published_position(client, visitor, db):
    """Rows stored before positions were snapped hold the exact spot. A small radius around
    that spot must not find them (that would reveal it); one around the published point does."""
    centre = service.coarse_position(SAPPORO["lat"], SAPPORO["lng"])
    exact = (centre[0] + 60 / 111320.0,
             centre[1] + 60 / (111320.0 * math.cos(math.radians(centre[0]))))  # ~85 m off
    assert service.coarse_position(*exact) == centre
    message_id = new_id("msg")
    db.execute("INSERT INTO chat_messages (id, user_id, body, lat, lng, area_label, author_role, created_at)"
               " VALUES (?, 'u_leo', 'stored exactly', ?, ?, 'Sapporo', 'traveler', ?)",
               (message_id, exact[0], exact[1], now_iso()))
    db.commit()
    try:
        at_exact = nearby(client, visitor, {"lat": exact[0], "lng": exact[1]}, radius_m=50)["messages"]
        assert message_id not in [m["id"] for m in at_exact]
        at_centre = nearby(client, visitor, {"lat": centre[0], "lng": centre[1]}, radius_m=50)["messages"]
        assert [m["distance_m"] for m in at_centre if m["id"] == message_id] == [0]
    finally:
        db.execute("DELETE FROM chat_messages WHERE id = ?", (message_id,))
        db.commit()


def test_nearby_limit_returns_newest_oldest_first(client, visitor):
    full = nearby(client, visitor, DEMACHI)["messages"]
    last3 = nearby(client, visitor, DEMACHI, limit=3)["messages"]
    assert [m["id"] for m in last3] == [m["id"] for m in full[-3:]]


def test_nearby_empty_area(client, visitor):
    data = nearby(client, visitor, NO_KNOWN_AREA)
    assert data["messages"] == []
    assert data["online_count"] == 0
    assert data["area_label"] == "44.350, 143.350"  # no known area nearby: the coordinates


def test_nearby_areas_do_not_leak(client, visitor):
    demachi_ids = {m["id"] for m in nearby(client, visitor, DEMACHI)["messages"]}
    fushimi_ids = {m["id"] for m in nearby(client, visitor, FUSHIMI)["messages"]}
    assert demachi_ids and fushimi_ids and not (demachi_ids & fushimi_ids)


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
def test_nearby_validation(client, visitor, params):
    assert client.get(f"{API}/chat/nearby", params=params, headers=visitor).status_code == 422


# ---- POST /chat/messages ------------------------------------------------------
def test_post_creates_message(client, visitor, auth):
    res = post(client, auth("u_leo"), "  Hello Demachiyanagi!  ", DEMACHI)
    assert res.status_code == 201, res.text
    msg = res.json()["message"]
    assert set(msg) == MESSAGE_KEYS
    assert msg["body"] == "Hello Demachiyanagi!"  # trimmed
    assert msg["user"]["id"] == "u_leo"
    assert set(msg["user"]) == USER_KEYS
    assert msg["area_label"] == "Kyoto · Demachiyanagi"
    # The published position is snapped to a ~150 m grid (privacy), never the exact spot.
    assert msg["distance_m"] <= 110
    assert (msg["lat"], msg["lng"]) == service.coarse_position(DEMACHI["lat"], DEMACHI["lng"])
    assert msg["created_at"].endswith("Z")
    assert msg["room_id"] == SAKYO
    # visible in its room (and the deprecated nearby list) as the newest message
    assert room_messages(client, visitor, SAKYO, DEMACHI)["messages"][-1]["id"] == msg["id"]
    assert nearby(client, visitor, DEMACHI)["messages"][-1]["id"] == msg["id"]


def test_post_room_follows_the_position_and_keeps_the_hint_near_borders(client, auth):
    """You post into the room you are in. The client's current room is kept up to 300 m
    past its border (no flip-flopping on a bridge); farther away, or unknown, it is ignored."""
    assert post(client, auth("u_mika"), "west bank", WEST_200).json()["message"]["room_id"] == KAMIGYO
    assert post(client, auth("u_mika"), "on the bridge", WEST_200, SAKYO).json()["message"]["room_id"] == SAKYO
    assert post(client, auth("u_mika"), "far west", WEST_700, SAKYO).json()["message"]["room_id"] == KAMIGYO
    assert post(client, auth("u_mika"), "from Kyoto", DEMACHI, SETAGAYA).json()["message"]["room_id"] == SAKYO
    assert post(client, auth("u_mika"), "made up", DEMACHI, "room_jp_99999").json()["message"]["room_id"] == SAKYO
    assert post(client, auth("u_mika"), "too long", DEMACHI, "x" * 41).status_code == 422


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


def test_author_role_is_a_snapshot(client, visitor, auth, db):
    msg = post(client, auth("u_leo"), "a traveler's view", DEMACHI).json()["message"]
    assert msg["author_role"] == "traveler"
    with moved_home(db, "u_leo", DEMACHI["lat"], DEMACHI["lng"]):
        stored = [m for m in nearby(client, visitor, DEMACHI)["messages"] if m["id"] == msg["id"]][0]
        assert stored["author_role"] == "traveler"  # unchanged after "moving"
        newer = post(client, auth("u_leo"), "now a local", DEMACHI).json()["message"]
        assert newer["author_role"] == "local"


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
    res = post(client, auth("u_an"), "é" * 500, SAPPORO)  # counted in characters, not bytes
    assert res.status_code == 201
    assert len(res.json()["message"]["body"]) == 500


def test_post_body_is_stored_verbatim(client, auth):
    body = "<script>alert(1)</script> & 'quotes'"
    msg = post(client, auth("u_an"), body, SAPPORO).json()["message"]
    assert msg["body"] == body  # escaping is the frontend's job (textContent)


def test_create_message_does_not_commit(db):
    """Services never commit: the router's transaction() owns the unit of work."""
    user = dict(db.execute("SELECT * FROM users WHERE id = 'u_an'").fetchone())
    msg = service.create_message(db, user, "uncommitted", SAPPORO["lat"], SAPPORO["lng"])
    other = get_conn()
    try:
        seen = other.execute("SELECT 1 FROM chat_messages WHERE id = ?", (msg["id"],)).fetchone()
        assert seen is None, "create_message must not commit"
    finally:
        other.close()
    db.rollback()
    assert db.execute("SELECT 1 FROM chat_messages WHERE id = ?", (msg["id"],)).fetchone() is None


def test_post_is_committed_before_broadcast(client, auth):
    msg = post(client, auth("u_an"), "committed", SAPPORO).json()["message"]
    other = get_conn()
    try:
        assert other.execute("SELECT 1 FROM chat_messages WHERE id = ?", (msg["id"],)).fetchone()
    finally:
        other.close()


# ---- WebSocket ----------------------------------------------------------------
@pytest.mark.parametrize("headers", [{}, {"cookie": "stratum_session="}, {"cookie": "stratum_session=bogus"}])
def test_ws_rejects_missing_or_bad_session(client, headers):
    with client.websocket_connect(f"{API}/chat/ws", headers=headers) as ws:
        with pytest.raises(WebSocketDisconnect) as exc:
            ws.receive_json()
    assert exc.value.code == 4401


def test_ws_ignores_token_in_url(client, auth):
    """Tokens must not travel in URLs (logs, history): ?token= no longer authenticates."""
    token = auth.token("u_an")
    with client.websocket_connect(f"{API}/chat/ws?token={token}") as ws:
        with pytest.raises(WebSocketDisconnect) as exc:
            ws.receive_json()
    assert exc.value.code == 4401


def test_ws_refuses_foreign_origin_but_allows_own(client, auth):
    with ws_connect(client, auth, "u_an", origin="https://evil.example") as ws:
        with pytest.raises(WebSocketDisconnect) as exc:
            ws.receive_json()
    assert exc.value.code == 4401
    with ws_connect(client, auth, "u_an", origin="http://testserver") as ws:
        ws.send_json({"type": "ping"})
        assert ws.receive_json() == {"type": "pong"}


def test_ws_ping_pong(client, auth):
    with ws_connect(client, auth, "u_an") as ws:
        ws.send_json({"type": "ping"})
        assert ws.receive_json() == {"type": "pong"}


def test_ws_ignores_malformed_frames(client, auth):
    with ws_connect(client, auth, "u_an") as ws:
        ws.send_text("not json")
        ws.send_json(["a", "list"])
        ws.send_json({"type": "unknown"})
        ws.send_json({"type": "position", "lat": 999, "lng": 0})       # out of range
        ws.send_json({"type": "position", "lat": "x", "lng": 0})       # not a number
        ws.send_json({"type": "ping"})
        assert ws.receive_json() == {"type": "pong"}  # nothing else was sent before


def test_ws_presence_and_room_broadcast(client, visitor, auth):
    """mika + leo in Sakyo, an in Setagaya. Each connection is told its room; presence counts
    per room; a message from leo reaches the two Sakyo sockets (distance per recipient) but not an."""
    with ws_connect(client, auth, "u_mika") as mika, \
            ws_connect(client, auth, "u_leo") as leo, \
            ws_connect(client, auth, "u_an") as an:
        send_position(mika, DEMACHI)
        assert receive_room(mika) == SAKYO
        assert mika.receive_json() == {"type": "presence", "online_count": 1}

        leo_pos = {"lat": DEMACHI["lat"] + 0.002, "lng": DEMACHI["lng"]}  # ~220 m north
        send_position(leo, leo_pos)
        assert receive_room(leo) == SAKYO
        assert leo.receive_json() == {"type": "presence", "online_count": 2}
        assert mika.receive_json() == {"type": "presence", "online_count": 2}

        send_position(an, SHIMOKITA)
        assert receive_room(an) == SETAGAYA
        assert an.receive_json() == {"type": "presence", "online_count": 1}

        # the room endpoint and the deprecated GET /chat/nearby report live presence too
        assert room_messages(client, visitor, SAKYO, DEMACHI)["online_count"] == 2
        assert room_messages(client, visitor, SETAGAYA, SHIMOKITA)["online_count"] == 1
        assert nearby(client, visitor, DEMACHI)["online_count"] == 2
        assert nearby(client, visitor, SHIMOKITA)["online_count"] == 1

        res = post(client, auth("u_leo"), "Anyone down by the Kamo River?", leo_pos, SAKYO)
        assert res.status_code == 201
        msg_id = res.json()["message"]["id"]

        got_leo = leo.receive_json()
        assert got_leo["type"] == "message"
        assert got_leo["message"]["id"] == msg_id
        assert got_leo["message"]["distance_m"] <= 110  # snapped position, not the exact spot
        assert got_leo["message"]["author_role"] == "traveler"

        got_mika = mika.receive_json()
        assert got_mika["message"]["id"] == msg_id
        assert 220 - 110 < got_mika["message"]["distance_m"] < 220 + 110
        assert set(got_mika["message"]) == MESSAGE_KEYS

        an.send_json({"type": "ping"})
        assert an.receive_json() == {"type": "pong"}  # an (Tokyo) got no message

    # all sockets closed -> nobody online
    assert room_messages(client, visitor, SAKYO, DEMACHI)["online_count"] == 0
    assert nearby(client, visitor, DEMACHI)["online_count"] == 0
    assert manager.connection_count() == 0


def test_ws_presence_counts_distinct_users_and_leave(client, visitor, auth):
    with ws_connect(client, auth, "u_mika") as mika:
        send_position(mika, DEMACHI)
        receive_room(mika)
        assert mika.receive_json()["online_count"] == 1
        with ws_connect(client, auth, "u_jay") as jay, \
                ws_connect(client, auth, "u_jay") as jay2:  # 2 tabs, 1 user
            send_position(jay, DEMACHI)
            receive_room(jay)
            assert jay.receive_json()["online_count"] == 2
            assert mika.receive_json()["online_count"] == 2
            send_position(jay2, DEMACHI)
            receive_room(jay2)
            assert jay2.receive_json()["online_count"] == 2  # still 2 distinct users
            assert room_messages(client, visitor, SAKYO, DEMACHI)["online_count"] == 2
        # both jay sockets left -> mika is told (count changes 2 -> 1 once)
        assert mika.receive_json() == {"type": "presence", "online_count": 1}


def test_ws_move_changes_the_room(client, auth):
    with ws_connect(client, auth, "u_an") as an:
        send_position(an, SHIMOKITA)
        assert receive_room(an) == SETAGAYA
        assert an.receive_json()["online_count"] == 1
        send_position(an, DEMACHI)
        assert receive_room(an) == SAKYO  # a new room is announced
        assert an.receive_json() == {"type": "presence", "online_count": 1}  # always re-sent after a move
        post(client, auth("u_mika"), "Hello everyone in Demachiyanagi", DEMACHI)
        got = an.receive_json()
        assert got["type"] == "message" and got["message"]["user"]["id"] == "u_mika"
        # across the river (another room), though only ~200 m away -> not delivered
        post(client, auth("u_mika"), "Over here on the west bank", WEST_200)
        an.send_json({"type": "ping"})
        assert an.receive_json() == {"type": "pong"}


def test_ws_keeps_the_room_near_its_border(client, auth):
    """Without a hint the connection keeps its own room near the border; no new room frame."""
    with ws_connect(client, auth, "u_an") as an:
        send_position(an, DEMACHI)
        assert receive_room(an) == SAKYO
        an.receive_json()  # presence
        send_position(an, WEST_200)
        assert an.receive_json() == {"type": "presence", "online_count": 1}  # still Sakyo: no room frame
        send_position(an, WEST_700)
        assert receive_room(an) == KAMIGYO
        an.receive_json()  # presence
        send_position(an, WEST_200, room_id=SAKYO)  # the client's room wins near the border
        assert receive_room(an) == SAKYO


def test_ws_unpositioned_connection_gets_no_messages(client, visitor, auth):
    with ws_connect(client, auth, "u_an") as an:
        post(client, auth("u_mika"), "anyone?", DEMACHI)
        an.send_json({"type": "ping"})
        assert an.receive_json() == {"type": "pong"}
        assert room_messages(client, visitor, SAKYO, DEMACHI)["online_count"] == 0  # not positioned -> not counted
        assert nearby(client, visitor, DEMACHI)["online_count"] == 0


def test_presence_counts_the_snapped_position_only(client, visitor, auth):
    """The deprecated nearby online_count is visible to every signed-in user: a 50 m circle
    around someone's real spot must not find them. They are counted at their position snapped to PRESENCE_GRID_M."""
    from backend.app.features.chat.ws import PRESENCE_GRID_M
    centre = service.coarse_position(DEMACHI["lat"], DEMACHI["lng"], PRESENCE_GRID_M)
    exact = {"lat": centre[0] + 400 / 111320.0, "lng": centre[1]}  # ~400 m from its presence point
    assert service.coarse_position(exact["lat"], exact["lng"], PRESENCE_GRID_M) == centre
    with ws_connect(client, auth, "u_mika") as mika:
        send_position(mika, exact)
        receive_room(mika)
        assert mika.receive_json() == {"type": "presence", "online_count": 1}
        assert nearby(client, visitor, exact, radius_m=50)["online_count"] == 0
        assert nearby(client, visitor, {"lat": centre[0], "lng": centre[1]}, radius_m=50)["online_count"] == 1


def test_parse_position():
    assert parse_position({"lat": 35, "lng": 135}) == {"lat": 35.0, "lng": 135.0, "radius_m": 3000.0}
    assert parse_position({"lat": 35, "lng": 135, "radius_m": 10})["radius_m"] == 50
    assert parse_position({"lat": 35, "lng": 135, "radius_m": 0})["radius_m"] == 50  # 0 clamps, not default
    assert parse_position({"lat": 35, "lng": 135, "radius_m": None})["radius_m"] == 3000
    assert parse_position({"lat": 35, "lng": 135, "radius_m": 10 ** 9})["radius_m"] == 50_000
    assert parse_position({"lat": "35.5", "lng": "135"})["lat"] == 35.5
    assert parse_position({"lat": 35, "lng": 135, "room_id": SAKYO})["room_id"] == SAKYO
    assert "room_id" not in parse_position({"lat": 35, "lng": 135, "room_id": 5})
    for bad in ({}, {"lat": 35}, {"lat": None, "lng": 1}, {"lat": True, "lng": 1},
                {"lat": float("nan"), "lng": 1}, {"lat": 91, "lng": 0}, {"lat": 0, "lng": -181}):
        assert parse_position(bad) is None


# ---- seed ---------------------------------------------------------------------
@pytest.mark.parametrize("point", [DEMACHI, FUSHIMI, SHIMOKITA, ONOMICHI])
def test_seed_areas_have_a_lively_chat(client, visitor, point):
    msgs = nearby(client, visitor, point)["messages"]
    assert 8 <= len(msgs) <= 12
    assert len({m["user"]["id"] for m in msgs}) >= 3
    newest = msgs[-1]["created_at"]
    oldest = msgs[0]["created_at"]
    now = time.time()
    assert now - parse_iso(newest).timestamp() < 3600       # last message within the hour
    assert now - parse_iso(oldest).timestamp() < 24 * 3600  # minutes-to-hours ago


def test_seed_roles(client, visitor):
    demachi = nearby(client, visitor, DEMACHI)["messages"]
    roles = {(m["user"]["id"], m["author_role"]) for m in demachi}
    assert ("u_mika", "local") in roles
    assert ("u_leo", "traveler") in roles
    assert ("u_m_kamo", "merchant") in roles
    shimokita = nearby(client, visitor, SHIMOKITA)["messages"]
    assert ("u_an", "local") in {(m["user"]["id"], m["author_role"]) for m in shimokita}
    for m in demachi + shimokita:
        if m["user"]["account_type"] == "merchant":
            assert m["author_role"] == "merchant"



# ---- demo auto-reply (prototype-only) -----------------------------------------
QUICK_PROMPTS = [  # the chat panel's quick questions, en, zh-TW and ja, with the expected topic
    ("Any breakfast recommendations?", "breakfast"),
    ("Is it crowded right now?", "crowds"),
    ("Is there a quiet café nearby?", "coffee"),
    ("Any spots only locals know?", "local tips"),
    ("\u6709\u63a8\u85a6\u7684\u65e9\u9910\u55ce\uff1f", "breakfast"),
    ("\u73fe\u5728\u4eba\u591a\u55ce\uff1f", "crowds"),
    ("\u9644\u8fd1\u6709\u5b89\u975c\u7684\u5496\u5561\u5ef3\u55ce\uff1f", "coffee"),
    ("\u6709\u4ec0\u9ebc\u5728\u5730\u4eba\u624d\u77e5\u9053\u7684\u5730\u65b9\uff1f", "local tips"),
    # ja (web/js/features/chat/i18n.js): breakfast, crowded now, quiet cafe, hidden gems only locals know
    ("\u304a\u3059\u3059\u3081\u306e\u671d\u3054\u306f\u3093\u306f\u3042\u308a\u307e\u3059\u304b\uff1f", "breakfast"),
    ("\u4eca\u3001\u6df7\u3093\u3067\u3044\u307e\u3059\u304b\uff1f", "crowds"),
    ("\u8fd1\u304f\u306b\u9759\u304b\u306a\u30ab\u30d5\u30a7\u306f\u3042\u308a\u307e\u3059\u304b\uff1f", "coffee"),
    ("\u5730\u5143\u306e\u4eba\u3060\u3051\u304c\u77e5\u3063\u3066\u3044\u308b\u7a74\u5834\u306f\u3042\u308a\u307e\u3059\u304b\uff1f", "local tips"),
]


def test_is_question():
    assert demo_autoreply.is_question("crowded?")
    assert demo_autoreply.is_question("\u6709\u63a8\u85a6\u7684\u65e9\u9910\u55ce\uff1f")  # zh-TW, full-width "?"
    assert demo_autoreply.is_question("\u304a\u3059\u3059\u3081\u306e\u30e9\u30fc\u30e1\u30f3\u306f\uff1f")  # ja, full-width "?"
    assert not demo_autoreply.is_question("Lovely weather today")
    assert not demo_autoreply.is_question("\u4eca\u5929\u5929\u6c23\u5f88\u597d")  # zh-TW statement


@pytest.mark.parametrize("question,topic", QUICK_PROMPTS + [
    ("Where can I get good RAMEN?", "food"),
    ("Will it rain later?", "rain"),
    ("\u304a\u3059\u3059\u3081\u306e\u30e9\u30fc\u30e1\u30f3\u306f\uff1f", "food"),  # ja: recommended ramen? (food wins over tips)
    ("\u96e8\u304c\u964d\u3063\u3066\u304d\u305f\u3001\u3069\u3053\u306b\u884c\u3051\u3070\u3044\u3044\uff1f", "rain"),  # ja: it started raining
    ("\u671d\u3054\u306f\u3093\u306f\u3069\u3053\u304c\u3044\u3044\uff1f", "breakfast"),  # ja: where for breakfast?
])
def test_match_topic_english_and_cjk(question, topic):
    found = demo_autoreply.match_topic(question)
    assert found is not None and found.name == topic, question


def test_match_topic_english_is_word_prefix_only():
    assert demo_autoreply.match_topic("Is this a great place?") is None  # "eat" inside "great"
    assert demo_autoreply.match_topic("hi?") is None


def test_canned_replies_are_english():
    replies = list(demo_autoreply.GENERIC_REPLIES) + [demo_autoreply.MERCHANT_SUFFIX]
    for topic in demo_autoreply.TOPICS:
        replies += topic.replies
    for text in replies:
        assert not CJK.search(text), text


def test_pick_reply_matches_keywords():
    member = {"account_type": "member", "display_name": "Mika"}
    merchant = {"account_type": "merchant", "display_name": "Kamo Pour-Over Coffee (owner)"}
    rng = random.Random(1)
    area = "Kyoto · Demachiyanagi"
    breakfast = [r.replace("{area}", area) for r in demo_autoreply.TOPICS[0].replies]
    assert demo_autoreply.pick_reply("Any breakfast recommendations?", member, area, rng) in breakfast
    assert demo_autoreply.pick_reply("\u6709\u63a8\u85a6\u7684\u65e9\u9910\u55ce\uff1f", member, area, rng) in breakfast
    generic = demo_autoreply.pick_reply("hi?", member, "x", rng)
    assert generic in demo_autoreply.GENERIC_REPLIES
    shop_reply = demo_autoreply.pick_reply("Is it crowded right now?", merchant, "x", rng)
    assert shop_reply.endswith("drop in at Kamo Pour-Over Coffee and say hi!)")
    assert "(owner)" not in shop_reply
    assert "{" not in shop_reply


def test_find_demo_responders(db):
    near_demachi = [u["id"] for u in service.find_demo_responders(db, DEMACHI["lat"], DEMACHI["lng"], 3000, "u_leo")]
    assert "u_mika" in near_demachi and "u_m_kamo" in near_demachi
    assert "u_leo" not in near_demachi and "u_an" not in near_demachi
    mika_excluded = service.find_demo_responders(db, DEMACHI["lat"], DEMACHI["lng"], 3000, "u_mika")
    assert "u_mika" not in [u["id"] for u in mika_excluded]
    shimokita = [u["id"] for u in service.find_demo_responders(db, SHIMOKITA["lat"], SHIMOKITA["lng"], 3000, "u_an")]
    assert shimokita == ["u_m_shimokita", "u_sora"]  # nearest first: the shop, then Sora's home in Daita
    onomichi = [u["id"] for u in service.find_demo_responders(db, ONOMICHI["lat"], ONOMICHI["lng"], 3000, "u_jay")]
    assert onomichi == ["u_m_onomichi"]
    fushimi = [u["id"] for u in service.find_demo_responders(db, FUSHIMI["lat"], FUSHIMI["lng"], 3000, "u_an")]
    assert fushimi == ["u_m_fushimi"]
    assert service.find_demo_responders(db, SAPPORO["lat"], SAPPORO["lng"], 3000) == []


def test_real_accounts_never_reply_for_the_demo(db):
    """A real account (Supabase-linked) living next to the question must not be picked:
    the auto-reply would post canned text under that person's name."""
    db.execute("INSERT INTO users (id, account_type, display_name, avatar, color, created_at,"
               " auth_user_id, home_lat, home_lng) VALUES ('u_real_neighbour', 'member', 'Neighbour',"
               " '🙂', '#2563eb', ?, '00000000-0000-4000-8000-00000000a11e', ?, ?)", (now_iso(), SAPPORO["lat"], SAPPORO["lng"]))
    db.commit()
    try:
        assert service.find_demo_responders(db, SAPPORO["lat"], SAPPORO["lng"], 3000) == []
    finally:
        db.execute("DELETE FROM users WHERE id = 'u_real_neighbour'")
        db.commit()


def test_autoreply_disabled_in_tests(client, auth):
    post(client, auth("u_an"), "Any breakfast recommendations?", SHIMOKITA)
    assert not demo_autoreply._pending


@pytest.mark.parametrize("question", ["Is there a quiet café nearby?", "\u9644\u8fd1\u6709\u5b89\u975c\u7684\u5496\u5561\u5ef3\u55ce\uff1f"])
def test_autoreply_posts_local_answer(client, auth, db, monkeypatch, question):
    monkeypatch.setenv("STRATUM_DEMO_AUTOREPLY", "1")
    monkeypatch.setattr(demo_autoreply, "REPLY_DELAY_S", 0.0)
    # Several locals could answer in Shimokitazawa; pick the nearest (the shop) deterministically.
    monkeypatch.setattr(demo_autoreply.random, "choice", lambda seq: seq[0])
    with ws_connect(client, auth, "u_an") as an:
        send_position(an, SHIMOKITA)
        receive_room(an)
        an.receive_json()  # presence
        asked = post(client, auth("u_an"), question, SHIMOKITA).json()["message"]
        assert an.receive_json()["message"]["id"] == asked["id"]
        reply = an.receive_json()["message"]  # broadcast by the auto-reply task
    assert reply["user"]["id"] == "u_m_shimokita"
    assert reply["author_role"] == "merchant"
    assert "Shimokita Vintage & Vinyl" in reply["body"]
    coffee = [r.replace("{area}", reply["area_label"]) for r in demo_autoreply.match_topic(question).replies]
    assert any(reply["body"].startswith(r) for r in coffee)
    assert reply["created_at"] >= asked["created_at"]
    assert reply["room_id"] == asked["room_id"] == SETAGAYA  # answered in the question's room
    # committed before it was broadcast: visible to a fresh connection
    assert db.execute("SELECT 1 FROM chat_messages WHERE id = ?", (reply["id"],)).fetchone()


def test_autoreply_skips_merchants_statements_and_lonely_places(client, monkeypatch, caplog):
    monkeypatch.setenv("STRATUM_DEMO_AUTOREPLY", "1")
    message = {"body": "Anyone around?", "lat": SAPPORO["lat"], "lng": SAPPORO["lng"],
               "area_label": "Sapporo", "user": {"id": "u_an"}}

    async def run():
        assert demo_autoreply.maybe_schedule(message, {"account_type": "merchant"}) is None
        assert demo_autoreply.maybe_schedule(dict(message, body="statement"), {"account_type": "member"}) is None
        return await demo_autoreply.reply_to(message, delay_s=0)  # nobody local near Sapporo

    assert asyncio.run(run()) is None
    assert "demo auto-reply failed" not in caplog.text  # None because nobody answered, not an error


# ---- privacy: chat is public, so positions are approximate ------------------------------
@pytest.mark.parametrize("lat,lng", [(35.0301, 135.7721), (-33.8688, 151.2093), (64.1466, -21.9426), (0.0, 179.9995)])
def test_coarse_position_is_close_but_not_exact_and_stable(lat, lng):
    c = service.coarse_position(lat, lng)
    assert haversine_m(lat, lng, *c) <= 106.1
    assert service.coarse_position(*c) == c
    assert -180.0 <= c[1] < 180.0


def test_nearby_posts_share_one_published_point():
    a = service.coarse_position(35.03000, 135.77200)
    b = service.coarse_position(35.03010, 135.77210)  # ~15 m away
    assert a == b


def test_stored_message_has_only_the_coarse_position(client, auth, db):
    exact = {"lat": DEMACHI["lat"] + 0.00037, "lng": DEMACHI["lng"] + 0.00041}
    msg = post(client, auth("u_leo"), "where am I?", exact).json()["message"]
    db.rollback()
    row = db.execute("SELECT lat, lng FROM chat_messages WHERE id = ?", (msg["id"],)).fetchone()
    assert (row["lat"], row["lng"]) == service.coarse_position(exact["lat"], exact["lng"])
    assert (row["lat"], row["lng"]) != (exact["lat"], exact["lng"])


ASAHIKAWA = {"lat": 43.77062, "lng": 142.36498}  # outside every known area: labels are coordinates


def test_area_label_is_computed_from_the_published_position(client, visitor, auth):
    """Outside the known areas the label is a coordinate: it must be the snapped point's,
    or it would say where the author stood more precisely than lat/lng do."""
    published = service.coarse_position(ASAHIKAWA["lat"], ASAHIKAWA["lng"])
    assert area_label_for(*published) != area_label_for(ASAHIKAWA["lat"], ASAHIKAWA["lng"])
    msg = post(client, auth("u_leo"), "Anyone around?", ASAHIKAWA).json()["message"]
    assert msg["area_label"] == area_label_for(*published)
    listed = nearby(client, visitor, ASAHIKAWA)["messages"]
    assert [m["area_label"] for m in listed if m["id"] == msg["id"]] == [area_label_for(*published)]


def test_old_exact_coordinate_labels_are_relabelled(client, visitor, db):
    """Rows written before the fix hold the exact spot (lat/lng and a coordinate label);
    both are published from the snapped point only."""
    message_id = new_id("msg")
    db.execute("INSERT INTO chat_messages (id, user_id, body, lat, lng, area_label, author_role, created_at)"
               " VALUES (?, 'u_leo', 'stored exactly', ?, ?, ?, 'traveler', ?)",
               (message_id, ASAHIKAWA["lat"], ASAHIKAWA["lng"],
                area_label_for(ASAHIKAWA["lat"], ASAHIKAWA["lng"]), now_iso()))
    db.commit()
    published = service.coarse_position(ASAHIKAWA["lat"], ASAHIKAWA["lng"])
    listed = [m for m in nearby(client, visitor, ASAHIKAWA)["messages"] if m["id"] == message_id]
    assert [(m["lat"], m["lng"], m["area_label"]) for m in listed] == [
        (published[0], published[1], area_label_for(*published))]
