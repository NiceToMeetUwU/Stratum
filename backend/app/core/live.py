"""core.live: one WebSocket that tells open views when what they show changed (docs/API.md
"Live updates").

Events are invalidation signals, never content: {"kind": "...", ...ids}. A client that
receives one refetches through the normal REST endpoint, so every visibility rule
(locked gems, capsule access, roles) still applies on the server. Two ways to address
connections:

  publish(topic, event)                 every connection subscribed to `topic`
                                        (e.g. "place:plc_x", "capsule:cap_y")
  publish_near(lat, lng, event)         every connection whose last reported position
                                        is within NEAR_RADIUS_M of (lat, lng)

Both are called from synchronous routers AFTER their transaction committed; they hand
the sends to the event loop and return at once (no-op when nobody is connected).

Protocol on GET /api/v1/live (WebSocket, session cookie, same origin):
  client -> server  {"type":"subscribe","topics":[...]}   (replaces the set; <= MAX_TOPICS)
                    {"type":"position","lat","lng"}         {"type":"ping"}
  server -> client  {"type":"event","topic": str|null,"event": {...}}   {"type":"pong"}
Close code 4401 = not signed in.

Like the chat manager, the registry lives in memory: one server process only (see
ROADMAP for a pub/sub fan-out).
"""
import asyncio
import json
import logging
import math
import re
from dataclasses import dataclass, field
from typing import Any, Dict, Mapping, Optional, Set

from fastapi import APIRouter, WebSocket
from starlette.concurrency import run_in_threadpool

from .db import get_conn
from .geo import haversine_m
from .security import user_from_websocket

log = logging.getLogger("stratum.live")

router = APIRouter(tags=["live"])

WS_CLOSE_UNAUTHORIZED = 4401
MAX_TOPICS = 20
TOPIC_RE = re.compile(r"^[a-z]+:[A-Za-z0-9_-]{1,64}$")
# A change near (lat, lng) reaches everyone who could have it on their map: the
# discover query radius is at most 20 km (core.config.MAX_QUERY_RADIUS_M).
NEAR_RADIUS_M = 20_000


@dataclass(eq=False)  # identity equality
class LiveConnection:
    websocket: WebSocket
    user_id: str
    topics: Set[str] = field(default_factory=set)
    lat: Optional[float] = None
    lng: Optional[float] = None


class LiveHub:
    def __init__(self) -> None:
        self._connections: Set[LiveConnection] = set()
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    # ---- registry (event loop only) ---------------------------------------------
    def add(self, websocket: WebSocket, user_id: str) -> LiveConnection:
        self._loop = asyncio.get_running_loop()
        conn = LiveConnection(websocket=websocket, user_id=user_id)
        self._connections.add(conn)
        return conn

    def remove(self, conn: LiveConnection) -> None:
        self._connections.discard(conn)

    def connection_count(self) -> int:
        return len(self._connections)

    @staticmethod
    def subscribe(conn: LiveConnection, topics: Any) -> None:
        """Replace the connection's topics with the valid ones in `topics` (a list)."""
        if not isinstance(topics, list):
            return
        valid = [t for t in topics if isinstance(t, str) and TOPIC_RE.match(t)]
        conn.topics = set(valid[:MAX_TOPICS])

    @staticmethod
    def set_position(conn: LiveConnection, lat: Any, lng: Any) -> None:
        if not _valid_latlng(lat, lng):
            return
        conn.lat, conn.lng = float(lat), float(lng)

    def recipients(self, topic: Optional[str] = None, near: Optional[Mapping[str, float]] = None):
        """Connections a publish would reach (used by the sends and by tests)."""
        out = []
        for conn in list(self._connections):
            if topic is not None and topic in conn.topics:
                out.append(conn)
            elif near is not None and conn.lat is not None and \
                    haversine_m(conn.lat, conn.lng, near["lat"], near["lng"]) <= NEAR_RADIUS_M:
                out.append(conn)
        return out

    async def send_event(self, topic: Optional[str], event: Mapping[str, Any],
                         near: Optional[Mapping[str, float]] = None) -> int:
        frame = {"type": "event", "topic": topic, "event": dict(event)}
        sent = 0
        for conn in self.recipients(topic if near is None else None, near):
            try:
                await conn.websocket.send_json(frame)
                sent += 1
            except Exception:  # closed / broken socket: its handler cleans up
                self._connections.discard(conn)
        return sent

    # ---- publishing (any thread) ------------------------------------------------
    def _dispatch(self, coro) -> None:
        loop = self._loop
        if loop is None or loop.is_closed() or not self._connections:
            coro.close()  # nobody listening: drop it without a "never awaited" warning
            return
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is loop:
            loop.create_task(coro)
        else:
            asyncio.run_coroutine_threadsafe(coro, loop)

    def publish(self, topic: str, event: Mapping[str, Any]) -> None:
        """Tell subscribers of `topic` that it changed. Call after the commit."""
        self._dispatch(self.send_event(topic, event))

    def publish_near(self, lat: float, lng: float, event: Mapping[str, Any]) -> None:
        """Tell connections positioned near (lat, lng) that something there changed."""
        if not _valid_latlng(lat, lng):
            return
        self._dispatch(self.send_event(None, event, near={"lat": float(lat), "lng": float(lng)}))


hub = LiveHub()
publish = hub.publish
publish_near = hub.publish_near


def _valid_latlng(lat: Any, lng: Any) -> bool:
    if isinstance(lat, bool) or isinstance(lng, bool) or not isinstance(lat, (int, float)) \
            or not isinstance(lng, (int, float)):
        return False
    if not (math.isfinite(lat) and math.isfinite(lng)):
        return False
    return -90 <= lat <= 90 and -180 <= lng <= 180


# ---- WebSocket ------------------------------------------------------------------
def _ws_user_id(websocket: WebSocket) -> Optional[str]:
    conn = get_conn()
    try:
        user = user_from_websocket(conn, websocket)
        return user["id"] if user else None
    finally:
        conn.close()


@router.websocket("/live")
async def live_ws(websocket: WebSocket) -> None:
    await websocket.accept()  # accept first so the browser sees the 4401 close code
    user_id = await run_in_threadpool(_ws_user_id, websocket)
    if user_id is None:
        await websocket.close(code=WS_CLOSE_UNAUTHORIZED, reason="not signed in")
        return
    conn = hub.add(websocket, user_id)
    try:
        while True:
            frame = await websocket.receive()
            if frame["type"] == "websocket.disconnect":
                break
            await handle_frame(conn, frame.get("text") or "")
    finally:
        hub.remove(conn)


async def handle_frame(conn: LiveConnection, text: str) -> None:
    """Apply one client frame; malformed or unknown frames are ignored."""
    try:
        data = json.loads(text)
    except ValueError:
        return
    if not isinstance(data, dict):
        return
    kind = data.get("type")
    if kind == "subscribe":
        hub.subscribe(conn, data.get("topics"))
    elif kind == "position":
        hub.set_position(conn, data.get("lat"), data.get("lng"))
    elif kind == "ping":
        try:
            await conn.websocket.send_json({"type": "pong"})
        except Exception:
            hub.remove(conn)
