"""chat feature: WebSocket connection registry + radius-based fan-out.

Protocol (docs/API.md):
  client -> server  {"type":"position","lat","lng","radius_m"?}   {"type":"ping"}
  server -> client  {"type":"message","message": ChatMessage}      (distance_m per recipient)
                    {"type":"presence","online_count": n}           {"type":"pong"}

One process-wide `manager` holds every open connection. It lives in memory, so
it only works with a single server process (fine for the prototype; a real
deployment would fan out via Redis pub/sub or similar — see ROADMAP).
"""
import logging
import math
from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional

from fastapi import WebSocket

from ...core.config import MAX_QUERY_RADIUS_M
from ...core.geo import haversine_m
from . import service

log = logging.getLogger("stratum.chat")

MIN_RADIUS_M = 50


@dataclass(eq=False)  # identity equality: two connections are never "equal"
class ChatConnection:
    websocket: WebSocket
    user: Dict[str, Any]  # UserPublic dict of the authenticated user
    lat: Optional[float] = None
    lng: Optional[float] = None
    radius_m: float = service.DEFAULT_RADIUS_M
    last_presence: Optional[int] = None  # last online_count sent, to skip duplicates

    @property
    def has_position(self) -> bool:
        return self.lat is not None and self.lng is not None

    def covers(self, lat: float, lng: float) -> bool:
        """True if (lat, lng) lies inside this connection's circle."""
        return self.has_position and haversine_m(self.lat, self.lng, lat, lng) <= self.radius_m


class ConnectionManager:
    def __init__(self) -> None:
        self._connections: List[ChatConnection] = []

    # ---- registry -----------------------------------------------------------
    def add(self, websocket: WebSocket, user: Dict[str, Any]) -> ChatConnection:
        conn = ChatConnection(websocket=websocket, user=user)
        self._connections.append(conn)
        return conn

    async def remove(self, conn: ChatConnection) -> None:
        """Forget a connection and tell everyone else their new online count.

        Presence is pushed even if _send() already dropped the dead socket,
        because the others' counts changed either way (unchanged counts are skipped).
        """
        if conn in self._connections:
            self._connections.remove(conn)
        await self.push_presence()

    def connection_count(self) -> int:
        return len(self._connections)

    async def update_position(
        self, conn: ChatConnection, lat: float, lng: float, radius_m: float
    ) -> None:
        conn.lat, conn.lng, conn.radius_m = lat, lng, radius_m
        await self.push_presence(always_for=conn)

    # ---- presence -------------------------------------------------------------
    def online_count(self, lat: float, lng: float, radius_m: float) -> int:
        """Distinct users with a connection positioned within radius_m of (lat, lng)."""
        users = {
            c.user["id"]
            for c in self._connections
            if c.has_position and haversine_m(lat, lng, c.lat, c.lng) <= radius_m
        }
        return len(users)

    async def push_presence(self, always_for: Optional[ChatConnection] = None) -> None:
        """Send each positioned connection its online count when it changed
        (and always to `always_for`, the connection that just moved/joined)."""
        for conn in list(self._connections):
            if not conn.has_position:
                continue
            count = self.online_count(conn.lat, conn.lng, conn.radius_m)
            if count == conn.last_presence and conn is not always_for:
                continue
            conn.last_presence = count
            await self._send(conn, {"type": "presence", "online_count": count})

    # ---- messages -------------------------------------------------------------
    async def broadcast_message(self, message: Mapping[str, Any]) -> int:
        """Send a new ChatMessage to every connection whose circle contains it.

        distance_m is recomputed per recipient. Returns the number of recipients.
        """
        sent = 0
        for conn in list(self._connections):
            if not conn.covers(message["lat"], message["lng"]):
                continue
            payload = {"type": "message", "message": service.with_distance(message, conn.lat, conn.lng)}
            if await self._send(conn, payload):
                sent += 1
        return sent

    async def send_pong(self, conn: ChatConnection) -> None:
        await self._send(conn, {"type": "pong"})

    async def _send(self, conn: ChatConnection, payload: Dict[str, Any]) -> bool:
        """Send JSON; a dead socket is dropped silently (its handler will clean up too)."""
        try:
            await conn.websocket.send_json(payload)
            return True
        except Exception:  # closed / broken socket
            log.debug("dropping dead chat connection of %s", conn.user.get("id"))
            if conn in self._connections:
                self._connections.remove(conn)
            return False


manager = ConnectionManager()


def parse_position(data: Mapping[str, Any]) -> Optional[Dict[str, float]]:
    """Validate a client 'position' frame. Returns {lat, lng, radius_m} or None if invalid.

    radius_m is optional (default 3000) and clamped to [MIN_RADIUS_M, MAX_QUERY_RADIUS_M].
    """
    try:
        lat = float(data["lat"])
        lng = float(data["lng"])
        raw_radius = data.get("radius_m")  # only a missing/null radius means "default"; 0 clamps to 50
        radius = float(service.DEFAULT_RADIUS_M if raw_radius is None else raw_radius)
    except (KeyError, TypeError, ValueError):
        return None
    if isinstance(data["lat"], bool) or isinstance(data["lng"], bool):
        return None
    if not all(math.isfinite(v) for v in (lat, lng, radius)):
        return None
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        return None
    radius = min(max(radius, MIN_RADIUS_M), MAX_QUERY_RADIUS_M)
    return {"lat": lat, "lng": lng, "radius_m": radius}
