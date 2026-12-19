"""chat feature: pop-up chats (docs/API.md "Pop-up chats"): creating, listing, the 1 km
posting rule, closing, ending by time, and the popup_* WebSocket frames."""
import asyncio

import pytest

from backend.app.core.areas import preset_by_id
from backend.app.core.ids import now_iso
from backend.app.features.chat import popups, popups_router, service
from backend.app.features.chat.ws import manager
from conftest import API

DEMACHI = preset_by_id("kyoto_demachi")
FUSHIMI = preset_by_id("kyoto_fushimi")  # ~8 km south of Demachiyanagi
SHIMOKITA = preset_by_id("home_shimokita")
NORTH_500 = {"lat": DEMACHI["lat"] + 500 / 111320.0, "lng": DEMACHI["lng"]}
NORTH_1500 = {"lat": DEMACHI["lat"] + 1500 / 111320.0, "lng": DEMACHI["lng"]}
POPUP_KEYS = {"id", "topic", "creator", "creator_role", "is_event", "lat", "lng", "distance_m", "can_post",
              "member_count", "created_at", "expires_at"}
MESSAGE_KEYS = {"id", "popup_id", "user", "body", "author_role", "created_at"}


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


def ws_connect(client, auth, user_id):
    return client.websocket_connect(f"{API}/chat/ws", headers={"cookie": f"stratum_session={auth.token(user_id)}"})


def expire(db, popup_id):
    db.execute("UPDATE chat_popups SET expires_at = ? WHERE id = ?", ("2000-01-01T00:00:00.000Z", popup_id))
    db.commit()


# ---- create ---------------------------------------------------------------------
def test_create_shape(client, auth):
    popup = created(client, auth("u_mika"), topic="  Ramen run, anyone?  ")
    assert set(popup) == POPUP_KEYS
    assert popup["id"].startswith("pop_")
    assert popup["topic"] == "Ramen run, anyone?"  # trimmed
    assert popup["creator"]["id"] == "u_mika" and popup["creator_role"] == "local"
    assert popup["is_event"] is False
    assert (popup["lat"], popup["lng"]) == service.coarse_position(DEMACHI["lat"], DEMACHI["lng"])  # snapped
    assert popup["distance_m"] <= 110 and popup["can_post"] is True and popup["member_count"] == 0
    minutes = (popups_router.parse_iso(popup["expires_at"]) - popups_router.parse_iso(popup["created_at"])).total_seconds() / 60
    assert minutes == 30 and popup["expires_at"].endswith("Z")


@pytest.mark.parametrize("duration", [15, 60])
def test_create_durations(client, auth, duration):
    popup = created(client, auth("u_leo"), duration_min=duration)
    minutes = (popups_router.parse_iso(popup["expires_at"]) - popups_router.parse_iso(popup["created_at"])).total_seconds() / 60
    assert minutes == duration


def test_merchant_popup_is_an_event(client, auth):
    popup = created(client, auth("u_m_kamo"), topic="Half-price sake until 3")
    assert popup["is_event"] is True and popup["creator_role"] == "merchant"


def test_one_active_popup_per_user(client, auth):
    first = created(client, auth("u_mika"))
    res = create(client, auth("u_mika"), topic="Another one")
    assert res.status_code == 409
    assert res.headers["X-Existing-Popup"] == first["id"]
    assert created(client, auth("u_leo"))["id"] != first["id"]  # others are not affected


def test_an_ended_popup_frees_the_slot(client, auth, db):
    first = created(client, auth("u_mika"))
    expire(db, first["id"])
    assert created(client, auth("u_mika"))["id"] != first["id"]
    assert db.execute("SELECT 1 FROM chat_popups WHERE id = ?", (first["id"],)).fetchone() is None  # deleted


@pytest.mark.parametrize("payload", [
    {"topic": "   "}, {"topic": "x" * 41}, {"topic": ""}, {"duration_min": 20}, {"duration_min": 0},
    {"lat": 91}, {"lng": 181},
])
def test_create_validation(client, auth, payload):
    body = {"topic": "Hi", "duration_min": 30, "lat": DEMACHI["lat"], "lng": DEMACHI["lng"]}
    body.update(payload)
    assert client.post(f"{API}/chat/popups", json=body, headers=auth("u_leo")).status_code == 422


def test_topic_of_40_chars_is_fine(client, auth):
    assert created(client, auth("u_leo"), topic="x" * 40)["topic"] == "x" * 40


# ---- list -------------------------------------------------------------------------
def test_list_is_by_distance_and_skips_ended(client, auth, db):
    near = created(client, auth("u_mika"))
    far = created(client, auth("u_an"), point=SHIMOKITA)
    ended = created(client, auth("u_leo"))
    expire(db, ended["id"])
    ids = [p["id"] for p in listed(client, auth("u_jay"), NORTH_500)]
    assert ids == [near["id"]]
    assert far["id"] in [p["id"] for p in listed(client, auth("u_jay"), SHIMOKITA)]
    got = listed(client, auth("u_jay"), NORTH_1500)[0]
    assert got["can_post"] is False and 1300 < got["distance_m"] < 1700  # visible, read-only
    assert db.execute("SELECT 1 FROM chat_popups WHERE id = ?", (ended["id"],)).fetchone() is None
    assert [p["id"] for p in listed(client, auth("u_jay"), FUSHIMI, radius_m=1000)] == []


@pytest.mark.parametrize("params", [{}, {"lat": 35}, {"lat": 35, "lng": 135, "radius_m": 49},
                                    {"lat": 35, "lng": 135, "radius_m": 20001}])
def test_list_validation(client, auth, params):
    assert client.get(f"{API}/chat/popups", params=params, headers=auth("u_leo")).status_code == 422


def test_signed_out_users_see_nothing(client, auth):
    popup = created(client, auth("u_mika"))
    assert client.get(f"{API}/chat/popups", params={"lat": 35.03, "lng": 135.77}).status_code == 401
    assert client.get(f"{API}/chat/popups/{popup['id']}", params={"lat": 35.03, "lng": 135.77}).status_code == 401


# ---- messages ------------------------------------------------------------------------
def test_post_and_read_messages(client, auth):
    popup = created(client, auth("u_mika"))
    res = post(client, auth("u_leo"), popup["id"], "  I'm in!  ", NORTH_500)
    assert res.status_code == 201, res.text
    msg = res.json()["message"]
    assert set(msg) == MESSAGE_KEYS  # no position
    assert msg["body"] == "I'm in!" and msg["author_role"] == "traveler" and msg["popup_id"] == popup["id"]
    post(client, auth("u_mika"), popup["id"], "Great, see you at the bridge", DEMACHI)
    data = detail(client, auth("u_jay"), popup["id"]).json()
    assert data["popup"]["id"] == popup["id"]
    assert [m["body"] for m in data["messages"]] == ["I'm in!", "Great, see you at the bridge"]


def test_posting_needs_you_within_1_km(client, auth):
    popup = created(client, auth("u_mika"))
    res = post(client, auth("u_leo"), popup["id"], "hello from afar", NORTH_1500)
    assert res.status_code == 403
    assert res.json()["detail"] == "Get within 1 km of this chat to post"
    assert detail(client, auth("u_leo"), popup["id"], NORTH_1500).json()["messages"] == []  # reading is fine


@pytest.mark.parametrize("body", ["", "   ", "x" * 501])
def test_post_validation(client, auth, body):
    popup = created(client, auth("u_mika"))
    assert post(client, auth("u_leo"), popup["id"], body, DEMACHI).status_code == 422


def test_ended_or_unknown_popup_is_404(client, auth, db):
    popup = created(client, auth("u_mika"))
    post(client, auth("u_mika"), popup["id"], "first", DEMACHI)
    expire(db, popup["id"])
    assert detail(client, auth("u_leo"), popup["id"]).status_code == 404
    assert post(client, auth("u_leo"), popup["id"], "late", DEMACHI).status_code == 404
    assert detail(client, auth("u_leo"), "pop_nope").status_code == 404
    assert detail(client, auth("u_leo"), "x" * 41).status_code == 422


# ---- close ----------------------------------------------------------------------------
def test_only_the_creator_closes_it_and_everything_is_deleted(client, auth, db):
    popup = created(client, auth("u_mika"))
    post(client, auth("u_leo"), popup["id"], "hi", DEMACHI)
    assert client.delete(f"{API}/chat/popups/{popup['id']}", headers=auth("u_leo")).status_code == 404
    res = client.delete(f"{API}/chat/popups/{popup['id']}", headers=auth("u_mika"))
    assert res.status_code == 200 and res.json() == {"ok": True}
    assert detail(client, auth("u_leo"), popup["id"]).status_code == 404
    assert db.execute("SELECT 1 FROM chat_popup_messages WHERE popup_id = ?", (popup["id"],)).fetchone() is None
    assert client.delete(f"{API}/chat/popups/{popup['id']}", headers=auth("u_mika")).status_code == 404


def test_create_does_not_commit(db):
    user = dict(db.execute("SELECT * FROM users WHERE id = 'u_leo'").fetchone())
    popup = popups.create_popup(db, user, "Tea?", 15, DEMACHI["lat"], DEMACHI["lng"])
    db.rollback()
    assert db.execute("SELECT 1 FROM chat_popups WHERE id = ?", (popup["id"],)).fetchone() is None


# ---- WebSocket --------------------------------------------------------------------------
def test_ws_join_members_messages_and_leave(client, auth):
    popup = created(client, auth("u_mika"))
    with ws_connect(client, auth, "u_mika") as mika, \
            ws_connect(client, auth, "u_leo") as leo, \
            ws_connect(client, auth, "u_an") as an:
        mika.send_json({"type": "popup_join", "popup_id": popup["id"]})
        assert mika.receive_json() == {"type": "popup_joined", "popup_id": popup["id"], "member_count": 1}
        leo.send_json({"type": "popup_join", "popup_id": popup["id"]})
        assert leo.receive_json() == {"type": "popup_joined", "popup_id": popup["id"], "member_count": 2}
        assert mika.receive_json() == {"type": "popup_members", "popup_id": popup["id"], "member_count": 2}
        assert listed(client, auth("u_jay"), DEMACHI)[0]["member_count"] == 2

        msg = post(client, auth("u_leo"), popup["id"], "On my way", DEMACHI).json()["message"]
        assert leo.receive_json() == {"type": "popup_message", "message": msg}
        assert mika.receive_json() == {"type": "popup_message", "message": msg}
        an.send_json({"type": "ping"})
        assert an.receive_json() == {"type": "pong"}  # not a member: nothing

        leo.send_json({"type": "popup_leave"})
        assert mika.receive_json() == {"type": "popup_members", "popup_id": popup["id"], "member_count": 1}
    assert manager.popup_member_count(popup["id"]) == 0


def test_ws_join_unknown_or_ended(client, auth, db):
    popup = created(client, auth("u_mika"))
    expire(db, popup["id"])
    with ws_connect(client, auth, "u_leo") as leo:
        for popup_id in (popup["id"], "pop_nope"):
            leo.send_json({"type": "popup_join", "popup_id": popup_id})
            assert leo.receive_json() == {"type": "popup_ended", "popup_id": popup_id, "reason": "expired"}
        for bad in ({"type": "popup_join"}, {"type": "popup_join", "popup_id": 5},
                    {"type": "popup_join", "popup_id": "x" * 41}, {"type": "popup_leave"}):
            leo.send_json(bad)  # ignored
        leo.send_json({"type": "ping"})
        assert leo.receive_json() == {"type": "pong"}


def test_ws_close_tells_members_and_nearby_maps(client, auth):
    popup = created(client, auth("u_mika"))
    with ws_connect(client, auth, "u_leo") as leo, ws_connect(client, auth, "u_an") as an:
        leo.send_json({"type": "popup_join", "popup_id": popup["id"]})
        leo.receive_json()  # popup_joined
        an.send_json({"type": "position", "lat": DEMACHI["lat"], "lng": DEMACHI["lng"]})
        an.receive_json()  # room
        an.receive_json()  # presence
        client.delete(f"{API}/chat/popups/{popup['id']}", headers=auth("u_mika"))
        assert leo.receive_json() == {"type": "popup_ended", "popup_id": popup["id"], "reason": "closed"}
        assert an.receive_json() == {"type": "popups_changed"}  # nearby map: refetch


def test_ws_new_popup_hints_nearby_maps_only(client, auth):
    with ws_connect(client, auth, "u_leo") as leo, ws_connect(client, auth, "u_an") as an:
        leo.send_json({"type": "position", "lat": NORTH_500["lat"], "lng": NORTH_500["lng"]})
        leo.receive_json()
        leo.receive_json()
        an.send_json({"type": "position", "lat": SHIMOKITA["lat"], "lng": SHIMOKITA["lng"]})
        an.receive_json()
        an.receive_json()
        created(client, auth("u_mika"))
        assert leo.receive_json() == {"type": "popups_changed"}
        an.send_json({"type": "ping"})
        assert an.receive_json() == {"type": "pong"}  # Tokyo: no hint


def test_time_up_ends_the_popup_for_its_members(client, auth, db):
    popup = created(client, auth("u_mika"))
    post(client, auth("u_mika"), popup["id"], "soon gone", DEMACHI)
    with ws_connect(client, auth, "u_leo") as leo:
        leo.send_json({"type": "popup_join", "popup_id": popup["id"]})
        leo.receive_json()
        expire(db, popup["id"])
        assert client.portal.call(popups_router.end_due_popups) == 1  # what the timer runs
        assert leo.receive_json() == {"type": "popup_ended", "popup_id": popup["id"], "reason": "expired"}
    assert db.execute("SELECT COUNT(*) FROM chat_popup_messages").fetchone()[0] == 0


def test_timer_is_scheduled_for_the_expiry():
    async def run():
        task = popups_router.schedule_end({"expires_at": now_iso()})
        assert task in popups_router._timers
        task.cancel()

    asyncio.run(run())
