"""core.live: the "something changed" WebSocket (docs/API.md "Live updates")."""
import asyncio
import threading

import pytest
from starlette.websockets import WebSocketDisconnect

from backend.app.core import live
from conftest import API, OOKAYAMA, at


class FakeSocket:
    def __init__(self, fail=False):
        self.sent = []
        self.fail = fail

    async def send_json(self, payload):
        if self.fail:
            raise RuntimeError("closed")
        self.sent.append(payload)


def run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


# ---- hub logic (no database) ------------------------------------------------------
def test_subscribe_keeps_valid_topics_only_and_caps_them():
    hub = live.LiveHub()
    conn = live.LiveConnection(websocket=FakeSocket(), user_id="u_a")
    hub.subscribe(conn, ["place:plc_a", "capsule:cap_b", "nope", "place:", 7, "place:" + "x" * 65])
    assert conn.topics == {"place:plc_a", "capsule:cap_b"}
    hub.subscribe(conn, ["place:p%d" % i for i in range(50)])
    assert len(conn.topics) == live.MAX_TOPICS
    hub.subscribe(conn, "place:plc_a")  # not a list: ignored
    assert len(conn.topics) == live.MAX_TOPICS
    hub.subscribe(conn, [])
    assert conn.topics == set()


def test_recipients_by_topic_and_by_distance():
    hub = live.LiveHub()

    async def scenario():
        a = hub.add(FakeSocket(), "u_a")
        b = hub.add(FakeSocket(), "u_b")
        c = hub.add(FakeSocket(), "u_c")
        hub.subscribe(a, ["place:plc_x"])
        hub.set_position(b, 35.6618, 139.6675)        # Tokyo
        hub.set_position(c, 34.9671, 135.7727)        # Kyoto: far away
        hub.set_position(a, "35", 139)                # invalid: ignored
        assert hub.recipients(topic="place:plc_x") == [a]
        near = hub.recipients(near={"lat": 35.6700, "lng": 139.6700})
        assert near == [b]
        sent = await hub.send_event("place:plc_x", {"kind": "reviews_changed", "place_id": "plc_x"})
        assert sent == 1
        assert a.websocket.sent == [{"type": "event", "topic": "place:plc_x",
                                     "event": {"kind": "reviews_changed", "place_id": "plc_x"}}]
        sent = await hub.send_event(None, {"kind": "places_changed"}, near={"lat": 35.67, "lng": 139.67})
        assert sent == 1 and b.websocket.sent[0]["event"] == {"kind": "places_changed"}
        assert c.websocket.sent == []

    run(scenario())


def test_dead_socket_is_dropped():
    hub = live.LiveHub()

    async def scenario():
        dead = hub.add(FakeSocket(fail=True), "u_a")
        hub.subscribe(dead, ["place:plc_x"])
        assert await hub.send_event("place:plc_x", {"kind": "x"}) == 0
        assert hub.connection_count() == 0

    run(scenario())


def test_publish_from_a_worker_thread_reaches_the_loop():
    """Routers are sync and run in a thread pool: publish() must hop onto the event loop."""
    hub = live.LiveHub()
    loop = asyncio.new_event_loop()

    async def scenario():
        conn = hub.add(FakeSocket(), "u_a")
        hub.subscribe(conn, ["capsule:cap_1"])
        worker = threading.Thread(target=hub.publish, args=("capsule:cap_1", {"kind": "comments_changed"}))
        worker.start()
        await loop.run_in_executor(None, worker.join)
        for _ in range(50):
            if conn.websocket.sent:
                break
            await asyncio.sleep(0.01)
        return conn.websocket.sent

    sent = loop.run_until_complete(scenario())
    loop.close()
    assert sent == [{"type": "event", "topic": "capsule:cap_1", "event": {"kind": "comments_changed"}}]


def test_publish_without_listeners_is_a_quiet_noop(recwarn):
    hub = live.LiveHub()
    hub.publish("place:plc_x", {"kind": "x"})
    hub.publish_near(35.0, 139.0, {"kind": "x"})
    hub.publish_near(float("nan"), 139.0, {"kind": "x"})
    assert not [w for w in recwarn if "never awaited" in str(w.message)]


# ---- WebSocket (database: session cookie) ------------------------------------------
def live_connect(client, user):
    """The live socket as `user` (a make_user dict), authenticated by its session cookie."""
    return client.websocket_connect(f"{API}/live", headers={"cookie": f"stratum_session={user['token']}"})


def sync(ws):
    """Frames are handled in order: a pong means everything sent before it was applied."""
    ws.send_json({"type": "ping"})
    assert ws.receive_json() == {"type": "pong"}


@pytest.mark.parametrize("headers", [{}, {"cookie": "stratum_session=bogus"}])
def test_live_ws_rejects_missing_or_bad_session(client, headers):
    with client.websocket_connect(f"{API}/live", headers=headers) as ws:
        with pytest.raises(WebSocketDisconnect) as exc:
            ws.receive_json()
    assert exc.value.code == 4401


def test_live_ws_delivers_topic_and_nearby_events(client, make_user):
    with live_connect(client, make_user("Listener")) as ws:
        ws.send_json({"type": "subscribe", "topics": ["place:plc_live_test"]})
        ws.send_json({"type": "position", "lat": 35.6618, "lng": 139.6675})
        ws.send_text("not json")  # ignored
        sync(ws)
        live.publish("place:plc_live_test", {"kind": "reviews_changed", "place_id": "plc_live_test"})
        assert ws.receive_json() == {"type": "event", "topic": "place:plc_live_test",
                                     "event": {"kind": "reviews_changed", "place_id": "plc_live_test"}}
        live.publish_near(35.6650, 139.6700, {"kind": "places_changed"})
        assert ws.receive_json() == {"type": "event", "topic": None, "event": {"kind": "places_changed"}}
        ws.send_json({"type": "subscribe", "topics": []})
        sync(ws)
        live.publish("place:plc_live_test", {"kind": "reviews_changed"})
        sync(ws)  # the next frame is our pong, not the event: unsubscribed


# ---- feature hooks: writes publish after they commit --------------------------------
def test_review_edit_reaches_viewers_of_the_place(client, make_user, make_place):
    reviewer = make_user("Reviewer", home=OOKAYAMA)
    viewer = make_user("Viewer")
    place_id = make_place(OOKAYAMA["lat"], OOKAYAMA["lng"], added_by=reviewer["id"],
                          reviews=[(reviewer["id"], 4, "local")])
    mine = client.get(f"{API}/places/{place_id}", params=at(OOKAYAMA), headers=reviewer["headers"]).json()["my_review"]
    assert mine is not None
    with live_connect(client, viewer) as ws:
        ws.send_json({"type": "subscribe", "topics": [f"place:{place_id}"]})
        sync(ws)
        res = client.patch(f"{API}/places/{place_id}/reviews/{mine['id']}",
                           json={"rating": mine["rating"]}, headers=reviewer["headers"])
        assert res.status_code == 200, res.text
        assert ws.receive_json() == {"type": "event", "topic": f"place:{place_id}",
                                     "event": {"kind": "reviews_changed", "place_id": place_id}}


def test_capsule_comment_reaches_viewers_of_the_capsule(client, make_user, befriend, make_capsule):
    author = make_user("Author", home=OOKAYAMA)
    friend = make_user("Friend", home=OOKAYAMA)
    befriend(author["id"], friend["id"])
    c = make_capsule(author["id"], visibility="friends")
    with live_connect(client, author) as ws:
        ws.send_json({"type": "subscribe", "topics": [f"capsule:{c['id']}"]})
        sync(ws)
        res = client.post(f"{API}/capsules/{c['id']}/comments",
                          json={"body": "live!", **at(OOKAYAMA)}, headers=friend["headers"])
        assert res.status_code == 201, res.text
        assert ws.receive_json() == {"type": "event", "topic": f"capsule:{c['id']}",
                                     "event": {"kind": "comments_changed", "capsule_id": c["id"]}}
