"""chat feature: pop-up chats (docs/API.md "Pop-up chats"): creating, listing, the 1 km
posting rule, closing, ending by time, and the popup_* WebSocket frames."""
import asyncio

import pytest

from backend.app.core.ids import now_iso
from backend.app.features.chat import popups, popups_router, service
from backend.app.features.chat.ws import manager
from conftest import API, OOKAYAMA

# Plain coordinates: the tests make the people who stand there.
DEMACHI = {"lat": 35.0300, "lng": 135.7720}  # Kyoto · Demachiyanagi
FUSHIMI = {"lat": 34.9671, "lng": 135.7727}  # ~7 km south of Demachiyanagi
TOKYO = OOKAYAMA  # ~370 km away
NORTH_500 = {"lat": DEMACHI["lat"] + 500 / 111320.0, "lng": DEMACHI["lng"]}
NORTH_1500 = {"lat": DEMACHI["lat"] + 1500 / 111320.0, "lng": DEMACHI["lng"]}
POPUP_KEYS = {"id", "topic", "creator", "creator_role", "is_event", "lat", "lng", "distance_m", "can_post",
              "member_count", "created_at", "expires_at"}
MESSAGE_KEYS = {"id", "popup_id", "user", "body", "photo_url", "author_role", "created_at"}


@pytest.fixture(autouse=True)
def _cleanup_popups(request):
    """Pop-ups are only ever made by tests: delete them all afterwards."""
    if "client" not in request.fixturenames:
        yield
        return
    db = request.getfixturevalue("db")
    yield
    db.execute("DELETE FROM chat_popups")
    db.commit()


@pytest.fixture
def local(make_user):
    """Lives at Demachiyanagi: a local there."""
    return make_user("Local", home=DEMACHI)


@pytest.fixture
def traveler(make_user):
    """Lives in Tokyo: a traveler in Kyoto."""
    return make_user("Traveler", home=TOKYO)


@pytest.fixture
def tokyo(make_user):
    """Another Tokyo resident, standing in Tokyo in these tests."""
    return make_user("Tokyo Local", home=TOKYO)


@pytest.fixture
def reader(make_user):
    """Anyone else: only reads."""
    return make_user("Reader")


def create(client, headers, point=DEMACHI, topic="Ramen run, anyone?", duration_min=30):
    return client.post(f"{API}/chat/popups", headers=headers,
                       json={"topic": topic, "duration_min": duration_min, "lat": point["lat"], "lng": point["lng"]})


def created(client, headers, **kwargs):
    res = create(client, headers, **kwargs)
    assert res.status_code == 201, res.text
    return res.json()["popup"]


def listed(client, headers, point, **params):
    query = {"lat": point["lat"], "lng": point["lng"]}
    query.update(params)
    res = client.get(f"{API}/chat/popups", params=query, headers=headers)
    assert res.status_code == 200, res.text
    return res.json()["popups"]


def post(client, headers, popup_id, body, point):
    return client.post(f"{API}/chat/popups/{popup_id}/messages", headers=headers,
                       json={"body": body, "lat": point["lat"], "lng": point["lng"]})


def detail(client, headers, popup_id, point=DEMACHI):
    return client.get(f"{API}/chat/popups/{popup_id}", params={"lat": point["lat"], "lng": point["lng"]},
                      headers=headers)


def ws_connect(client, user):
    return client.websocket_connect(f"{API}/chat/ws", headers={"cookie": f"stratum_session={user['token']}"})


def expire(db, popup_id):
    db.execute("UPDATE chat_popups SET expires_at = ? WHERE id = ?", ("2000-01-01T00:00:00.000Z", popup_id))
    db.commit()


# ---- create ---------------------------------------------------------------------
def test_create_shape(client, local):
    popup = created(client, local["headers"], topic="  Ramen run, anyone?  ")
    assert set(popup) == POPUP_KEYS
    assert popup["id"].startswith("pop_")
    assert popup["topic"] == "Ramen run, anyone?"  # trimmed
    assert popup["creator"]["id"] == local["id"] and popup["creator_role"] == "local"
    assert popup["is_event"] is False
    assert (popup["lat"], popup["lng"]) == service.coarse_position(DEMACHI["lat"], DEMACHI["lng"])  # snapped
    assert popup["distance_m"] <= 110 and popup["can_post"] is True and popup["member_count"] == 0
    minutes = (popups_router.parse_iso(popup["expires_at"]) - popups_router.parse_iso(popup["created_at"])).total_seconds() / 60
    assert minutes == 30 and popup["expires_at"].endswith("Z")


@pytest.mark.parametrize("duration", [15, 60, 120, 720])
def test_create_durations(client, traveler, duration):
    popup = created(client, traveler["headers"], duration_min=duration)
    minutes = (popups_router.parse_iso(popup["expires_at"]) - popups_router.parse_iso(popup["created_at"])).total_seconds() / 60
    assert minutes == duration


def test_merchant_popup_is_an_event(client, make_merchant):
    shop = make_merchant("Shop", DEMACHI["lat"], DEMACHI["lng"])
    popup = created(client, shop["headers"], topic="Half-price sake until 3")
    assert popup["is_event"] is True and popup["creator_role"] == "merchant"


def test_one_active_popup_per_user(client, local, traveler):
    first = created(client, local["headers"])
    res = create(client, local["headers"], topic="Another one")
    assert res.status_code == 409
    assert res.headers["X-Existing-Popup"] == first["id"]
    assert created(client, traveler["headers"])["id"] != first["id"]  # others are not affected


def test_an_ended_popup_frees_the_slot(client, local, db):
    first = created(client, local["headers"])
    expire(db, first["id"])
    assert created(client, local["headers"])["id"] != first["id"]
    assert db.execute("SELECT 1 FROM chat_popups WHERE id = ?", (first["id"],)).fetchone() is None  # deleted


@pytest.mark.parametrize("payload", [
    {"topic": "   "}, {"topic": "x" * 41}, {"topic": ""}, {"duration_min": 20}, {"duration_min": 0},
    {"lat": 91}, {"lng": 181},
])
def test_create_validation(client, traveler, payload):
    body = {"topic": "Hi", "duration_min": 30, "lat": DEMACHI["lat"], "lng": DEMACHI["lng"]}
    body.update(payload)
    assert client.post(f"{API}/chat/popups", json=body, headers=traveler["headers"]).status_code == 422


def test_topic_of_40_chars_is_fine(client, traveler):
    assert created(client, traveler["headers"], topic="x" * 40)["topic"] == "x" * 40


# ---- list -------------------------------------------------------------------------
def test_list_is_by_distance_and_skips_ended(client, local, traveler, tokyo, reader, db):
    near = created(client, local["headers"])
    far = created(client, tokyo["headers"], point=TOKYO)
    ended = created(client, traveler["headers"])
    expire(db, ended["id"])
    ids = [p["id"] for p in listed(client, reader["headers"], NORTH_500)]
    assert ids == [near["id"]]
    assert far["id"] in [p["id"] for p in listed(client, reader["headers"], TOKYO)]
    got = [p for p in listed(client, reader["headers"], NORTH_1500) if p["id"] == near["id"]][0]
    assert got["can_post"] is False and 1300 < got["distance_m"] < 1700  # visible, read-only
    assert db.execute("SELECT 1 FROM chat_popups WHERE id = ?", (ended["id"],)).fetchone() is None
    assert [p["id"] for p in listed(client, reader["headers"], FUSHIMI, radius_m=1000)] == []


@pytest.mark.parametrize("params", [{}, {"lat": 35}, {"lat": 35, "lng": 135, "radius_m": 49},
                                    {"lat": 35, "lng": 135, "radius_m": 20001}])
def test_list_validation(client, traveler, params):
    assert client.get(f"{API}/chat/popups", params=params, headers=traveler["headers"]).status_code == 422


def test_signed_out_users_see_nothing(client, local):
    popup = created(client, local["headers"])
    assert client.get(f"{API}/chat/popups", params={"lat": 35.03, "lng": 135.77}).status_code == 401
    assert client.get(f"{API}/chat/popups/{popup['id']}", params={"lat": 35.03, "lng": 135.77}).status_code == 401


# ---- messages ------------------------------------------------------------------------
def test_post_and_read_messages(client, local, traveler, reader):
    popup = created(client, local["headers"])
    res = post(client, traveler["headers"], popup["id"], "  I'm in!  ", NORTH_500)
    assert res.status_code == 201, res.text
    msg = res.json()["message"]
    assert set(msg) == MESSAGE_KEYS  # no position
    assert msg["body"] == "I'm in!" and msg["author_role"] == "traveler" and msg["popup_id"] == popup["id"]
    post(client, local["headers"], popup["id"], "Great, see you at the bridge", DEMACHI)
    data = detail(client, reader["headers"], popup["id"]).json()
    assert data["popup"]["id"] == popup["id"]
    assert [m["body"] for m in data["messages"]] == ["I'm in!", "Great, see you at the bridge"]


def test_posting_needs_you_within_1_km(client, local, traveler):
    popup = created(client, local["headers"])
    res = post(client, traveler["headers"], popup["id"], "hello from afar", NORTH_1500)
    assert res.status_code == 403
    assert res.json()["detail"] == "Get within 1 km of this chat to post"
    assert detail(client, traveler["headers"], popup["id"], NORTH_1500).json()["messages"] == []  # reading is fine


@pytest.mark.parametrize("duration", [0, 45, 90, 600, 721, 1440])
def test_create_rejects_other_durations(client, traveler, duration):
    assert create(client, traveler["headers"], duration_min=duration).status_code == 422


@pytest.mark.parametrize("body", ["", "   ", "x" * 501])
def test_post_validation(client, local, traveler, body):
    popup = created(client, local["headers"])
    assert post(client, traveler["headers"], popup["id"], body, DEMACHI).status_code == 422


def test_ended_or_unknown_popup_is_404(client, local, traveler, db):
    popup = created(client, local["headers"])
    post(client, local["headers"], popup["id"], "first", DEMACHI)
    expire(db, popup["id"])
    assert detail(client, traveler["headers"], popup["id"]).status_code == 404
    assert post(client, traveler["headers"], popup["id"], "late", DEMACHI).status_code == 404
    assert detail(client, traveler["headers"], "pop_nope").status_code == 404
    assert detail(client, traveler["headers"], "x" * 41).status_code == 422


# ---- close ----------------------------------------------------------------------------
def test_only_the_creator_closes_it_and_everything_is_deleted(client, local, traveler, db):
    popup = created(client, local["headers"])
    post(client, traveler["headers"], popup["id"], "hi", DEMACHI)
    assert client.delete(f"{API}/chat/popups/{popup['id']}", headers=traveler["headers"]).status_code == 404
    res = client.delete(f"{API}/chat/popups/{popup['id']}", headers=local["headers"])
    assert res.status_code == 200 and res.json() == {"ok": True}
    assert detail(client, traveler["headers"], popup["id"]).status_code == 404
    assert db.execute("SELECT 1 FROM chat_popup_messages WHERE popup_id = ?", (popup["id"],)).fetchone() is None
    assert client.delete(f"{API}/chat/popups/{popup['id']}", headers=local["headers"]).status_code == 404


def test_create_does_not_commit(db, traveler):
    user = dict(db.execute("SELECT * FROM users WHERE id = ?", (traveler["id"],)).fetchone())
    popup = popups.create_popup(db, user, "Tea?", 15, DEMACHI["lat"], DEMACHI["lng"])
    db.rollback()
    assert db.execute("SELECT 1 FROM chat_popups WHERE id = ?", (popup["id"],)).fetchone() is None


# ---- WebSocket --------------------------------------------------------------------------
def test_ws_join_members_messages_and_leave(client, local, traveler, tokyo, reader):
    popup = created(client, local["headers"])
    with ws_connect(client, local) as host, \
            ws_connect(client, traveler) as guest, \
            ws_connect(client, tokyo) as other:
        host.send_json({"type": "popup_join", "popup_id": popup["id"]})
        assert host.receive_json() == {"type": "popup_joined", "popup_id": popup["id"], "member_count": 1}
        guest.send_json({"type": "popup_join", "popup_id": popup["id"]})
        assert guest.receive_json() == {"type": "popup_joined", "popup_id": popup["id"], "member_count": 2}
        assert host.receive_json() == {"type": "popup_members", "popup_id": popup["id"], "member_count": 2}
        assert [p["member_count"] for p in listed(client, reader["headers"], DEMACHI)
                if p["id"] == popup["id"]] == [2]

        msg = post(client, traveler["headers"], popup["id"], "On my way", DEMACHI).json()["message"]
        assert guest.receive_json() == {"type": "popup_message", "message": msg}
        assert host.receive_json() == {"type": "popup_message", "message": msg}
        other.send_json({"type": "ping"})
        assert other.receive_json() == {"type": "pong"}  # not a member: nothing

        guest.send_json({"type": "popup_leave"})
        assert host.receive_json() == {"type": "popup_members", "popup_id": popup["id"], "member_count": 1}
    assert manager.popup_member_count(popup["id"]) == 0


def test_ws_join_unknown_or_ended(client, local, traveler, db):
    popup = created(client, local["headers"])
    expire(db, popup["id"])
    with ws_connect(client, traveler) as guest:
        for popup_id in (popup["id"], "pop_nope"):
            guest.send_json({"type": "popup_join", "popup_id": popup_id})
            assert guest.receive_json() == {"type": "popup_ended", "popup_id": popup_id, "reason": "expired"}
        for bad in ({"type": "popup_join"}, {"type": "popup_join", "popup_id": 5},
                    {"type": "popup_join", "popup_id": "x" * 41}, {"type": "popup_leave"}):
            guest.send_json(bad)  # ignored
        guest.send_json({"type": "ping"})
        assert guest.receive_json() == {"type": "pong"}


def test_ws_close_tells_members_and_nearby_maps(client, local, traveler, tokyo):
    popup = created(client, local["headers"])
    with ws_connect(client, traveler) as guest, ws_connect(client, tokyo) as other:
        guest.send_json({"type": "popup_join", "popup_id": popup["id"]})
        guest.receive_json()  # popup_joined
        other.send_json({"type": "position", "lat": DEMACHI["lat"], "lng": DEMACHI["lng"]})
        other.receive_json()  # room
        other.receive_json()  # presence
        client.delete(f"{API}/chat/popups/{popup['id']}", headers=local["headers"])
        assert guest.receive_json() == {"type": "popup_ended", "popup_id": popup["id"], "reason": "closed"}
        assert other.receive_json() == {"type": "popups_changed"}  # nearby map: refetch


def test_ws_new_popup_hints_nearby_maps_only(client, local, traveler, tokyo):
    with ws_connect(client, traveler) as guest, ws_connect(client, tokyo) as other:
        guest.send_json({"type": "position", "lat": NORTH_500["lat"], "lng": NORTH_500["lng"]})
        guest.receive_json()
        guest.receive_json()
        other.send_json({"type": "position", "lat": TOKYO["lat"], "lng": TOKYO["lng"]})
        other.receive_json()
        other.receive_json()
        created(client, local["headers"])
        assert guest.receive_json() == {"type": "popups_changed"}
        other.send_json({"type": "ping"})
        assert other.receive_json() == {"type": "pong"}  # Tokyo: no hint


def test_time_up_ends_the_popup_for_its_members(client, local, traveler, db):
    popup = created(client, local["headers"])
    post(client, local["headers"], popup["id"], "soon gone", DEMACHI)
    with ws_connect(client, traveler) as guest:
        guest.send_json({"type": "popup_join", "popup_id": popup["id"]})
        guest.receive_json()
        expire(db, popup["id"])
        assert client.portal.call(popups_router.end_due_popups) == 1  # what the timer runs
        assert guest.receive_json() == {"type": "popup_ended", "popup_id": popup["id"], "reason": "expired"}
    assert db.execute("SELECT COUNT(*) FROM chat_popup_messages WHERE popup_id = ?",
                      (popup["id"],)).fetchone()[0] == 0


def test_timer_is_scheduled_for_the_expiry():
    async def run():
        task = popups_router.schedule_end({"expires_at": now_iso()})
        assert task in popups_router._timers
        task.cancel()

    asyncio.run(run())


def test_start_timers_ends_overdue_and_rearms_the_rest(client, local, traveler, db):
    """At start-up: pop-ups that ran out while the server was down end now; the others get
    their end timer back (a 12-hour pop-up easily outlives a deploy)."""
    overdue = created(client, local["headers"])
    expire(db, overdue["id"])
    alive = created(client, traveler["headers"], duration_min=720)
    before = set(popups_router._timers)
    client.portal.call(popups_router.start_timers)
    new = set(popups_router._timers) - before
    assert len(new) == 1  # only the live one is re-armed
    assert [r["id"] for r in db.execute("SELECT id FROM chat_popups")] == [alive["id"]]
    for task in new:
        client.portal.call(lambda t=task: _cancel(t))


async def _cancel(task):
    task.cancel()


def test_detail_returns_the_newest_messages(client, local, monkeypatch):
    monkeypatch.setattr(popups, "MAX_MESSAGES", 3)
    popup = created(client, local["headers"])
    for i in range(5):
        assert post(client, local["headers"], popup["id"], f"m{i}", DEMACHI).status_code == 201
    bodies = [m["body"] for m in detail(client, local["headers"], popup["id"]).json()["messages"]]
    assert bodies == ["m2", "m3", "m4"]  # the newest three, oldest first
