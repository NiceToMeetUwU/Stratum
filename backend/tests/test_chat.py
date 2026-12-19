"""chat feature: area rooms, room and nearby messages, posting + role snapshots, WebSocket
fan-out and presence. See docs/API.md "chat".

There is no seeded chat: every test posts the messages it reads, as people it makes itself.
Kyoto coordinates are plain geography (the room data and the known area labels hold them),
not seed content."""
import math

import pytest
from starlette.websockets import WebSocketDisconnect

from backend.app.core.areas import area_label_for
from backend.app.core.db import get_conn
from backend.app.core.geo import haversine_m
from backend.app.core.ids import new_id, now_iso
from backend.app.features.chat import rooms, service
from backend.app.features.chat.ws import manager, parse_position
from conftest import ADMIN_ID, API, OOKAYAMA, moved_home

DEMACHI = {"lat": 35.0300, "lng": 135.7720}  # Kyoto · Demachiyanagi
FUSHIMI = {"lat": 34.9671, "lng": 135.7727}  # Kyoto · Fushimi Inari, ~7 km south of Demachiyanagi
SHIMOKITAZAWA = {"lat": 35.6618, "lng": 139.6675}
ONOMICHI_SLOPE = {"lat": 34.4090, "lng": 133.2050}
SAPPORO = {"lat": 43.0618, "lng": 141.3545}  # nobody lives here in the tests
NO_KNOWN_AREA = {"lat": 44.35, "lng": 143.35}  # eastern Hokkaido: >200 km from every known area
MESSAGE_KEYS = {"id", "user", "body", "author_role", "area_label", "lat", "lng", "distance_m", "room_id",
                "created_at"}
ROOM_KEYS = {"id", "kind", "names"}
SAKYO, KAMIGYO, SETAGAYA = "room_jp_26103", "room_jp_26102", "room_jp_13112"
OTA = "room_jp_13111"  # Ookayama (preset) lies in Ota ward
# Demachiyanagi lies ~80 m east of the Kamo River border between Sakyo and Kamigyo.
_EAST_M = 111320.0 * math.cos(math.radians(DEMACHI["lat"]))
WEST_200 = {"lat": DEMACHI["lat"], "lng": DEMACHI["lng"] - 200 / _EAST_M}  # Kamigyo, ~120 m past the border
WEST_700 = {"lat": DEMACHI["lat"], "lng": DEMACHI["lng"] - 700 / _EAST_M}  # Kamigyo, ~620 m past it
NORTH_1KM = {"lat": DEMACHI["lat"] + 1000 / 111320.0, "lng": DEMACHI["lng"]}  # still Sakyo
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
    db.rollback()
    after = {r["id"] for r in db.execute("SELECT id FROM chat_messages")}
    new = after - before
    if new:
        db.executemany("DELETE FROM chat_messages WHERE id = ?", [(i,) for i in new])
        db.commit()


@pytest.fixture
def local(make_user):
    """A member who lives at Demachiyanagi: a local there."""
    return make_user("Local", home=DEMACHI)


@pytest.fixture
def traveler(make_user):
    """A member who lives in Tokyo (Ookayama): a traveler in Kyoto."""
    return make_user("Traveler", home=OOKAYAMA)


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


def posted(client, headers, body, point, room_id=None):
    """post() that must succeed: the new message."""
    res = post(client, headers, body, point, room_id)
    assert res.status_code == 201, res.text
    return res.json()["message"]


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


def ids(messages):
    return [m["id"] for m in messages]


def ws_connect(client, user, origin=None):
    """Open the chat socket as `user` (a make_user dict): browsers authenticate it with the session cookie."""
    headers = {"cookie": f"stratum_session={user['token']}"}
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
    (DEMACHI, SAKYO), (SHIMOKITAZAWA, SETAGAYA), (FUSHIMI, "room_jp_26109"), (ONOMICHI_SLOPE, "room_jp_34205"),
    (OOKAYAMA, OTA),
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


def test_room_messages_shape_and_order(client, visitor, local, traveler):
    mine = [posted(client, person["headers"], f"message {i}", DEMACHI)["id"]
            for i, person in enumerate([local, traveler, local, traveler])]
    data = room_messages(client, visitor, SAKYO, DEMACHI)
    assert set(data) == {"room", "online_count", "messages"}
    assert data["room"]["id"] == SAKYO and data["online_count"] == 0
    msgs = data["messages"]
    assert ids(msgs)[-4:] == mine  # oldest -> newest
    assert all(m["room_id"] == SAKYO for m in msgs)
    assert set(msgs[0]) == MESSAGE_KEYS
    times = [m["created_at"] for m in msgs]
    assert times == sorted(times)
    assert ids(room_messages(client, visitor, SAKYO, DEMACHI, limit=3)["messages"]) == mine[-3:]  # the newest 3


def test_rooms_do_not_leak(client, visitor, local):
    """Kamigyo is across the river from Sakyo: its messages stay in its own room."""
    sakyo_msg = posted(client, local["headers"], "east bank", DEMACHI)["id"]
    kamigyo_msg = posted(client, local["headers"], "west bank", WEST_700)["id"]
    tokyo_msg = posted(client, local["headers"], "in Tokyo", SHIMOKITAZAWA)["id"]
    sakyo = ids(room_messages(client, visitor, SAKYO, DEMACHI)["messages"])
    kamigyo = ids(room_messages(client, visitor, KAMIGYO, DEMACHI)["messages"])
    setagaya = ids(room_messages(client, visitor, SETAGAYA, DEMACHI)["messages"])
    assert sakyo_msg in sakyo and kamigyo_msg in kamigyo and tokyo_msg in setagaya
    assert not set(sakyo) & set(kamigyo)
    assert not set(setagaya) & set(sakyo)


def test_room_messages_readable_from_anywhere(client, visitor, make_user):
    """Read-only browsing: any room can be read; distance_m is relative to the reader."""
    author = make_user("Tokyo Local", home=SHIMOKITAZAWA)
    msg_id = posted(client, author["headers"], "Hello Setagaya", SHIMOKITAZAWA)["id"]
    msgs = room_messages(client, visitor, SETAGAYA, DEMACHI)["messages"]
    assert msg_id in ids(msgs)
    assert all(m["distance_m"] > 300_000 for m in msgs)  # Tokyo seen from Kyoto


@pytest.mark.parametrize("room_id,status", [("room_jp_99999", 404), ("bad", 404), ("x" * 41, 422)])
def test_room_messages_unknown_room(client, visitor, room_id, status):
    res = client.get(f"{API}/chat/rooms/{room_id}/messages", params={"lat": 35, "lng": 135}, headers=visitor)
    assert res.status_code == status


@pytest.mark.parametrize("params", [{}, {"lat": 35}, {"lat": 35, "lng": 135, "limit": 0},
                                    {"lat": 35, "lng": 135, "limit": 201}])
def test_room_messages_validation(client, visitor, params):
    assert client.get(f"{API}/chat/rooms/{SAKYO}/messages", params=params, headers=visitor).status_code == 422


def test_cell_room_messages(client, visitor, traveler):
    room = current_room(client, visitor, SAPPORO)
    assert room["kind"] == "cell"
    msg = posted(client, traveler["headers"], "Snow festival today?", SAPPORO)
    assert msg["room_id"] == room["id"]
    assert msg["id"] in ids(room_messages(client, visitor, room["id"], SAPPORO)["messages"])


def test_messages_from_before_rooms_belong_to_their_position(client, visitor, db, local):
    """Rows stored before rooms have no room_id: they are listed in the room of their published point."""
    lat, lng = service.coarse_position(DEMACHI["lat"] + 0.003, DEMACHI["lng"] + 0.003)
    message_id = new_id("msg")
    db.execute("INSERT INTO chat_messages (id, user_id, body, lat, lng, area_label, author_role, created_at)"
               " VALUES (?, ?, 'from before rooms', ?, ?, 'Kyoto', 'local', ?)",
               (message_id, local["id"], lat, lng, now_iso()))
    db.commit()
    got = [m for m in room_messages(client, visitor, SAKYO, DEMACHI)["messages"] if m["id"] == message_id]
    assert len(got) == 1 and got[0]["room_id"] == SAKYO
    assert message_id not in ids(room_messages(client, visitor, KAMIGYO, DEMACHI)["messages"])


# ---- GET /chat/nearby ---------------------------------------------------------
def test_nearby_shape_and_order(client, visitor, local, traveler):
    mine = [posted(client, person["headers"], f"nearby {i}", DEMACHI)["id"]
            for i, person in enumerate([local, traveler, local])]
    data = nearby(client, visitor, DEMACHI)
    assert set(data) == {"area_label", "radius_m", "online_count", "messages"}
    assert data["area_label"] == "Kyoto · Demachiyanagi"
    assert data["radius_m"] == 3000
    assert data["online_count"] == 0
    msgs = data["messages"]
    assert ids(msgs)[-3:] == mine
    assert set(msgs[0]) == MESSAGE_KEYS
    assert set(msgs[0]["user"]) == USER_KEYS
    assert msgs[0]["id"].startswith("msg_")
    times = [m["created_at"] for m in msgs]
    assert times == sorted(times), "oldest -> newest"
    assert all(t.endswith("Z") for t in times)


def test_nearby_distance_is_relative_to_query_point(client, visitor, local):
    posted(client, local["headers"], "here", DEMACHI)
    posted(client, local["headers"], "a bit north", NORTH_1KM)
    msgs = nearby(client, visitor, DEMACHI)["messages"]
    assert len(msgs) >= 2
    for m in msgs:
        expected = round(haversine_m(DEMACHI["lat"], DEMACHI["lng"], m["lat"], m["lng"]))
        assert m["distance_m"] == expected
        assert isinstance(m["distance_m"], int)
        assert m["distance_m"] <= 3000


def test_nearby_radius_filters_exactly(client, visitor, local):
    here = posted(client, local["headers"], "here", DEMACHI)["id"]
    north = posted(client, local["headers"], "a bit north", NORTH_1KM)["id"]
    small = nearby(client, visitor, DEMACHI, radius_m=150)
    assert small["radius_m"] == 150
    big = nearby(client, visitor, DEMACHI)
    assert here in ids(small["messages"]) and north not in ids(small["messages"])
    assert {here, north} <= set(ids(big["messages"]))
    assert all(m["distance_m"] <= 150 for m in small["messages"])


def test_radius_uses_the_published_position(client, visitor, db, traveler):
    """Rows stored before positions were snapped hold the exact spot. A small radius around
    that spot must not find them (that would reveal it); one around the published point does."""
    centre = service.coarse_position(SAPPORO["lat"], SAPPORO["lng"])
    exact = (centre[0] + 60 / 111320.0,
             centre[1] + 60 / (111320.0 * math.cos(math.radians(centre[0]))))  # ~85 m off
    assert service.coarse_position(*exact) == centre
    message_id = new_id("msg")
    db.execute("INSERT INTO chat_messages (id, user_id, body, lat, lng, area_label, author_role, created_at)"
               " VALUES (?, ?, 'stored exactly', ?, ?, 'Sapporo', 'traveler', ?)",
               (message_id, traveler["id"], exact[0], exact[1], now_iso()))
    db.commit()
    at_exact = nearby(client, visitor, {"lat": exact[0], "lng": exact[1]}, radius_m=50)["messages"]
    assert message_id not in ids(at_exact)
    at_centre = nearby(client, visitor, {"lat": centre[0], "lng": centre[1]}, radius_m=50)["messages"]
    assert [m["distance_m"] for m in at_centre if m["id"] == message_id] == [0]


def test_nearby_limit_returns_newest_oldest_first(client, visitor, local):
    for i in range(5):
        posted(client, local["headers"], f"message {i}", DEMACHI)
    full = nearby(client, visitor, DEMACHI)["messages"]
    last3 = nearby(client, visitor, DEMACHI, limit=3)["messages"]
    assert len(last3) == 3
    assert ids(last3) == ids(full[-3:])


def test_nearby_empty_area(client, visitor):
    data = nearby(client, visitor, NO_KNOWN_AREA)
    assert data["messages"] == []
    assert data["online_count"] == 0
    assert data["area_label"] == "44.350, 143.350"  # no known area nearby: the coordinates


def test_nearby_areas_do_not_leak(client, visitor, local):
    posted(client, local["headers"], "Demachiyanagi", DEMACHI)
    posted(client, local["headers"], "Fushimi", FUSHIMI)
    demachi_ids = set(ids(nearby(client, visitor, DEMACHI)["messages"]))
    fushimi_ids = set(ids(nearby(client, visitor, FUSHIMI)["messages"]))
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
def test_post_creates_message(client, visitor, traveler):
    res = post(client, traveler["headers"], "  Hello Demachiyanagi!  ", DEMACHI)
    assert res.status_code == 201, res.text
    msg = res.json()["message"]
    assert set(msg) == MESSAGE_KEYS
    assert msg["body"] == "Hello Demachiyanagi!"  # trimmed
    assert msg["user"]["id"] == traveler["id"]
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


def test_post_room_follows_the_position_and_keeps_the_hint_near_borders(client, local):
    """You post into the room you are in. The client's current room is kept up to 300 m
    past its border (no flip-flopping on a bridge); farther away, or unknown, it is ignored."""
    h = local["headers"]
    assert posted(client, h, "west bank", WEST_200)["room_id"] == KAMIGYO
    assert posted(client, h, "on the bridge", WEST_200, SAKYO)["room_id"] == SAKYO
    assert posted(client, h, "far west", WEST_700, SAKYO)["room_id"] == KAMIGYO
    assert posted(client, h, "from Kyoto", DEMACHI, SETAGAYA)["room_id"] == SAKYO
    assert posted(client, h, "made up", DEMACHI, "room_jp_99999")["room_id"] == SAKYO
    assert post(client, h, "too long", DEMACHI, "x" * 41).status_code == 422


@pytest.mark.parametrize("who,point,role", [
    ("member", OOKAYAMA, "local"),      # at home
    ("member", DEMACHI, "traveler"),    # far from home
    ("no_home", DEMACHI, "traveler"),   # no home, no footprints
    ("curator", DEMACHI, "local"),      # a curator is a local everywhere
    ("merchant", DEMACHI, "merchant"),  # merchants always merchant
    ("merchant", OOKAYAMA, "merchant"),
])
def test_post_author_role(client, make_user, make_merchant, who, point, role):
    if who == "merchant":
        headers = make_merchant("Shop", DEMACHI["lat"], DEMACHI["lng"])["headers"]
    else:
        home = None if who == "no_home" else OOKAYAMA
        headers = make_user({"member": "Member", "no_home": "No Home", "curator": "Curator"}[who], home=home, curator=who == "curator")["headers"]
    assert posted(client, headers, "role check", point)["author_role"] == role


def test_the_seeded_admin_is_a_local_everywhere(client, auth):
    """u_admin is a curator: it posts as a local even far from its Ookayama home."""
    assert posted(client, auth(ADMIN_ID), "role check", DEMACHI)["author_role"] == "local"


def test_author_role_is_a_snapshot(client, visitor, db, traveler):
    msg = posted(client, traveler["headers"], "a traveler's view", DEMACHI)
    assert msg["author_role"] == "traveler"
    with moved_home(db, traveler["id"], DEMACHI["lat"], DEMACHI["lng"]):
        stored = [m for m in nearby(client, visitor, DEMACHI)["messages"] if m["id"] == msg["id"]][0]
        assert stored["author_role"] == "traveler"  # unchanged after "moving"
        newer = posted(client, traveler["headers"], "now a local", DEMACHI)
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
def test_post_validation(client, local, payload):
    assert client.post(f"{API}/chat/messages", json=payload, headers=local["headers"]).status_code == 422


def test_post_max_length_ok(client, local):
    msg = posted(client, local["headers"], "é" * 500, SAPPORO)  # counted in characters, not bytes
    assert len(msg["body"]) == 500


def test_post_body_is_stored_verbatim(client, local):
    body = "<script>alert(1)</script> & 'quotes'"
    msg = posted(client, local["headers"], body, SAPPORO)
    assert msg["body"] == body  # escaping is the frontend's job (textContent)


def test_create_message_does_not_commit(db, local):
    """Services never commit: the router's transaction() owns the unit of work."""
    user = dict(db.execute("SELECT * FROM users WHERE id = ?", (local["id"],)).fetchone())
    msg = service.create_message(db, user, "uncommitted", SAPPORO["lat"], SAPPORO["lng"])
    other = get_conn()
    try:
        seen = other.execute("SELECT 1 FROM chat_messages WHERE id = ?", (msg["id"],)).fetchone()
        assert seen is None, "create_message must not commit"
    finally:
        other.close()
    db.rollback()
    assert db.execute("SELECT 1 FROM chat_messages WHERE id = ?", (msg["id"],)).fetchone() is None


def test_post_is_committed_before_broadcast(client, local):
    msg = posted(client, local["headers"], "committed", SAPPORO)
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


def test_ws_ignores_token_in_url(client, local):
    """Tokens must not travel in URLs (logs, history): ?token= no longer authenticates."""
    with client.websocket_connect(f"{API}/chat/ws?token={local['token']}") as ws:
        with pytest.raises(WebSocketDisconnect) as exc:
            ws.receive_json()
    assert exc.value.code == 4401


def test_ws_refuses_foreign_origin_but_allows_own(client, local):
    with ws_connect(client, local, origin="https://evil.example") as ws:
        with pytest.raises(WebSocketDisconnect) as exc:
            ws.receive_json()
    assert exc.value.code == 4401
    with ws_connect(client, local, origin="http://testserver") as ws:
        ws.send_json({"type": "ping"})
        assert ws.receive_json() == {"type": "pong"}


def test_ws_ping_pong(client, local):
    with ws_connect(client, local) as ws:
        ws.send_json({"type": "ping"})
        assert ws.receive_json() == {"type": "pong"}


def test_ws_ignores_malformed_frames(client, local):
    with ws_connect(client, local) as ws:
        ws.send_text("not json")
        ws.send_json(["a", "list"])
        ws.send_json({"type": "unknown"})
        ws.send_json({"type": "position", "lat": 999, "lng": 0})       # out of range
        ws.send_json({"type": "position", "lat": "x", "lng": 0})       # not a number
        ws.send_json({"type": "ping"})
        assert ws.receive_json() == {"type": "pong"}  # nothing else was sent before


def test_ws_presence_and_room_broadcast(client, visitor, local, traveler, make_user):
    """A local and a traveler in Sakyo, a third person in Setagaya. Each connection is told its
    room; presence counts per room; the traveler's message reaches the two Sakyo sockets
    (distance per recipient) but not the one in Tokyo."""
    tokyo = make_user("Tokyo Local", home=SHIMOKITAZAWA)
    with ws_connect(client, local) as near, \
            ws_connect(client, traveler) as visiting, \
            ws_connect(client, tokyo) as far:
        send_position(near, DEMACHI)
        assert receive_room(near) == SAKYO
        assert near.receive_json() == {"type": "presence", "online_count": 1}

        visiting_pos = {"lat": DEMACHI["lat"] + 0.002, "lng": DEMACHI["lng"]}  # ~220 m north
        send_position(visiting, visiting_pos)
        assert receive_room(visiting) == SAKYO
        assert visiting.receive_json() == {"type": "presence", "online_count": 2}
        assert near.receive_json() == {"type": "presence", "online_count": 2}

        send_position(far, SHIMOKITAZAWA)
        assert receive_room(far) == SETAGAYA
        assert far.receive_json() == {"type": "presence", "online_count": 1}

        # the room endpoint and the deprecated GET /chat/nearby report live presence too
        assert room_messages(client, visitor, SAKYO, DEMACHI)["online_count"] == 2
        assert room_messages(client, visitor, SETAGAYA, SHIMOKITAZAWA)["online_count"] == 1
        assert nearby(client, visitor, DEMACHI)["online_count"] == 2
        assert nearby(client, visitor, SHIMOKITAZAWA)["online_count"] == 1

        msg_id = posted(client, traveler["headers"], "Anyone down by the Kamo River?", visiting_pos, SAKYO)["id"]

        got_visiting = visiting.receive_json()
        assert got_visiting["type"] == "message"
        assert got_visiting["message"]["id"] == msg_id
        assert got_visiting["message"]["distance_m"] <= 110  # snapped position, not the exact spot
        assert got_visiting["message"]["author_role"] == "traveler"

        got_near = near.receive_json()
        assert got_near["message"]["id"] == msg_id
        assert 220 - 110 < got_near["message"]["distance_m"] < 220 + 110
        assert set(got_near["message"]) == MESSAGE_KEYS

        far.send_json({"type": "ping"})
        assert far.receive_json() == {"type": "pong"}  # Tokyo got no message

    # all sockets closed -> nobody online
    assert room_messages(client, visitor, SAKYO, DEMACHI)["online_count"] == 0
    assert nearby(client, visitor, DEMACHI)["online_count"] == 0
    assert manager.connection_count() == 0


def test_ws_presence_counts_distinct_users_and_leave(client, visitor, local, traveler):
    with ws_connect(client, local) as first:
        send_position(first, DEMACHI)
        receive_room(first)
        assert first.receive_json()["online_count"] == 1
        with ws_connect(client, traveler) as tab1, \
                ws_connect(client, traveler) as tab2:  # 2 tabs, 1 user
            send_position(tab1, DEMACHI)
            receive_room(tab1)
            assert tab1.receive_json()["online_count"] == 2
            assert first.receive_json()["online_count"] == 2
            send_position(tab2, DEMACHI)
            receive_room(tab2)
            assert tab2.receive_json()["online_count"] == 2  # still 2 distinct users
            assert room_messages(client, visitor, SAKYO, DEMACHI)["online_count"] == 2
        # both tabs left -> the first user is told (count changes 2 -> 1 once)
        assert first.receive_json() == {"type": "presence", "online_count": 1}


def test_ws_move_changes_the_room(client, local, traveler):
    with ws_connect(client, traveler) as ws:
        send_position(ws, SHIMOKITAZAWA)
        assert receive_room(ws) == SETAGAYA
        assert ws.receive_json()["online_count"] == 1
        send_position(ws, DEMACHI)
        assert receive_room(ws) == SAKYO  # a new room is announced
        assert ws.receive_json() == {"type": "presence", "online_count": 1}  # always re-sent after a move
        posted(client, local["headers"], "Hello everyone in Demachiyanagi", DEMACHI)
        got = ws.receive_json()
        assert got["type"] == "message" and got["message"]["user"]["id"] == local["id"]
        # across the river (another room), though only ~200 m away -> not delivered
        posted(client, local["headers"], "Over here on the west bank", WEST_200)
        ws.send_json({"type": "ping"})
        assert ws.receive_json() == {"type": "pong"}


def test_ws_keeps_the_room_near_its_border(client, local):
    """Without a hint the connection keeps its own room near the border; no new room frame."""
    with ws_connect(client, local) as ws:
        send_position(ws, DEMACHI)
        assert receive_room(ws) == SAKYO
        ws.receive_json()  # presence
        send_position(ws, WEST_200)
        assert ws.receive_json() == {"type": "presence", "online_count": 1}  # still Sakyo: no room frame
        send_position(ws, WEST_700)
        assert receive_room(ws) == KAMIGYO
        ws.receive_json()  # presence
        send_position(ws, WEST_200, room_id=SAKYO)  # the client's room wins near the border
        assert receive_room(ws) == SAKYO


def test_ws_unpositioned_connection_gets_no_messages(client, visitor, local, traveler):
    with ws_connect(client, traveler) as ws:
        posted(client, local["headers"], "anyone?", DEMACHI)
        ws.send_json({"type": "ping"})
        assert ws.receive_json() == {"type": "pong"}
        assert room_messages(client, visitor, SAKYO, DEMACHI)["online_count"] == 0  # not positioned -> not counted
        assert nearby(client, visitor, DEMACHI)["online_count"] == 0


def test_presence_counts_the_snapped_position_only(client, visitor, local):
    """The deprecated nearby online_count is visible to every signed-in user: a 50 m circle
    around someone's real spot must not find them. They are counted at their position snapped to PRESENCE_GRID_M."""
    from backend.app.features.chat.ws import PRESENCE_GRID_M
    centre = service.coarse_position(DEMACHI["lat"], DEMACHI["lng"], PRESENCE_GRID_M)
    exact = {"lat": centre[0] + 400 / 111320.0, "lng": centre[1]}  # ~400 m from its presence point
    assert service.coarse_position(exact["lat"], exact["lng"], PRESENCE_GRID_M) == centre
    with ws_connect(client, local) as ws:
        send_position(ws, exact)
        receive_room(ws)
        assert ws.receive_json() == {"type": "presence", "online_count": 1}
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


def test_stored_message_has_only_the_coarse_position(client, db, traveler):
    exact = {"lat": DEMACHI["lat"] + 0.00037, "lng": DEMACHI["lng"] + 0.00041}
    msg = posted(client, traveler["headers"], "where am I?", exact)
    db.rollback()
    row = db.execute("SELECT lat, lng FROM chat_messages WHERE id = ?", (msg["id"],)).fetchone()
    assert (row["lat"], row["lng"]) == service.coarse_position(exact["lat"], exact["lng"])
    assert (row["lat"], row["lng"]) != (exact["lat"], exact["lng"])


ASAHIKAWA = {"lat": 43.77062, "lng": 142.36498}  # outside every known area: labels are coordinates


def test_area_label_is_computed_from_the_published_position(client, visitor, traveler):
    """Outside the known areas the label is a coordinate: it must be the snapped point's,
    or it would say where the author stood more precisely than lat/lng do."""
    published = service.coarse_position(ASAHIKAWA["lat"], ASAHIKAWA["lng"])
    assert area_label_for(*published) != area_label_for(ASAHIKAWA["lat"], ASAHIKAWA["lng"])
    msg = posted(client, traveler["headers"], "Anyone around?", ASAHIKAWA)
    assert msg["area_label"] == area_label_for(*published)
    listed = nearby(client, visitor, ASAHIKAWA)["messages"]
    assert [m["area_label"] for m in listed if m["id"] == msg["id"]] == [area_label_for(*published)]


def test_old_exact_coordinate_labels_are_relabelled(client, visitor, db, traveler):
    """Rows written before the fix hold the exact spot (lat/lng and a coordinate label);
    both are published from the snapped point only."""
    message_id = new_id("msg")
    db.execute("INSERT INTO chat_messages (id, user_id, body, lat, lng, area_label, author_role, created_at)"
               " VALUES (?, ?, 'stored exactly', ?, ?, ?, 'traveler', ?)",
               (message_id, traveler["id"], ASAHIKAWA["lat"], ASAHIKAWA["lng"],
                area_label_for(ASAHIKAWA["lat"], ASAHIKAWA["lng"]), now_iso()))
    db.commit()
    published = service.coarse_position(ASAHIKAWA["lat"], ASAHIKAWA["lng"])
    listed = [m for m in nearby(client, visitor, ASAHIKAWA)["messages"] if m["id"] == message_id]
    assert [(m["lat"], m["lng"], m["area_label"]) for m in listed] == [
        (published[0], published[1], area_label_for(*published))]
