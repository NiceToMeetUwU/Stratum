"""chat feature: WebSocket connection registry + room-based fan-out.

Protocol (docs/API.md):
  client -> server  {"type":"position","lat","lng","room_id"?}      {"type":"ping"}
  server -> client  {"type":"room","room": ChatRoom}                 (when the connection's room changes)
                    {"type":"message","message": ChatMessage}      (distance_m per recipient)
                    {"type":"presence","online_count": n}           {"type":"pong"}
Pop-up chats (docs/API.md "Pop-up chats"):
  client -> server  {"type":"popup_join","popup_id"}   {"type":"popup_leave"}
  server -> client  {"type":"popup_joined"|"popup_members","popup_id","member_count"}
                    {"type":"popup_message","message"}  {"type":"popup_ended","popup_id","reason"}
                    {"type":"popups_changed"}

Each positioned connection is in one room (rooms.room_for, keeping the client's room_id
while the position is near it). Messages and presence are per room.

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
from . import rooms, service

log = logging.getLogger("stratum.chat")

MIN_RADIUS_M = 50


@dataclass(eq=False)  # identity equality: two connections are never "equal"
class ChatConnection:
    websocket: WebSocket
    user: Dict[str, Any]  # UserPublic dict of the authenticated user
    lat: Optional[float] = None
    lng: Optional[float] = None
    radius_m: float = service.DEFAULT_RADIUS_M
    # Where this connection is counted in presence: (lat, lng) snapped to PRESENCE_GRID_M.
    presence_lat: Optional[float] = None
    presence_lng: Optional[float] = None
    room_id: Optional[str] = None  # the connection's chat room, once positioned
    popup_id: Optional[str] = None  # the pop-up chat it has joined, if any
    last_presence: Optional[int] = None  # last online_count sent, to skip duplicates

    @property
    def has_position(self) -> bool:
        return self.lat is not None and self.lng is not None


# Presence is visible to every signed-in user (GET /chat/nearby), so it never uses where people
# really are: each connection is counted at its position snapped to this grid (at most
# ~707 m off). Otherwise sweeping small circles would locate anyone with the chat open.
PRESENCE_GRID_M = 1000.0
# "popups_changed" hints go to connections within this distance of a pop-up that opened or ended
# (the map lists pop-ups within at most 20 km).
POPUP_HINT_RADIUS_M = 20000.0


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
        popup_id, conn.popup_id = conn.popup_id, None
        if popup_id:
            await self.push_popup_members(popup_id)
        await self.push_presence()

    def connection_count(self) -> int:
        return len(self._connections)

    async def update_position(
        self, conn: ChatConnection, lat: float, lng: float, radius_m: float,
        room_id: Optional[str] = None,
    ) -> None:
        """Move a connection. Its room is the one for (lat, lng), keeping room_id (the
        client's room) or else its current room while the position is near it. A changed
        room is announced with a "room" frame, then the room's online count follows."""
        conn.lat, conn.lng, conn.radius_m = lat, lng, radius_m
        conn.presence_lat, conn.presence_lng = service.coarse_position(lat, lng, PRESENCE_GRID_M)
        room = rooms.room_for(lat, lng, room_id or conn.room_id)
        if room["id"] != conn.room_id:
            conn.room_id = room["id"]
            await self._send(conn, {"type": "room", "room": room})
        await self.push_presence(always_for=conn)

    # ---- presence -------------------------------------------------------------
    def room_online_count(self, room_id: str) -> int:
        """Distinct users with a connection in the room."""
        return len({c.user["id"] for c in self._connections if c.room_id == room_id})

    def online_count(self, lat: float, lng: float, radius_m: float) -> int:
        """For the deprecated GET /chat/nearby: distinct users with a connection whose presence point (its position snapped to
        PRESENCE_GRID_M) is within radius_m of (lat, lng)."""
        users = {
            c.user["id"]
            for c in self._connections
            if c.has_position and haversine_m(lat, lng, c.presence_lat, c.presence_lng) <= radius_m
        }
        return len(users)

    async def push_presence(self, always_for: Optional[ChatConnection] = None) -> None:
        """Send each positioned connection its room's online count when it changed
        (and always to `always_for`, the connection that just moved/joined)."""
        for conn in list(self._connections):
            if conn.room_id is None:
                continue
            count = self.room_online_count(conn.room_id)
            if count == conn.last_presence and conn is not always_for:
                continue
            conn.last_presence = count
            await self._send(conn, {"type": "presence", "online_count": count})

    # ---- messages -------------------------------------------------------------
    async def broadcast_message(self, message: Mapping[str, Any]) -> int:
        """Send a new ChatMessage to every connection in its room.

        distance_m is recomputed per recipient. Returns the number of recipients.
        """
        sent = 0
        for conn in list(self._connections):
            if conn.room_id is None or conn.room_id != message["room_id"]:
                continue
            payload = {"type": "message", "message": service.with_distance(message, conn.lat, conn.lng)}
            if await self._send(conn, payload):
                sent += 1
        return sent

    # ---- pop-up chats ------------------------------------------------------------
    def popup_member_count(self, popup_id: str) -> int:
        """Distinct users with a connection joined to the pop-up."""
        return len({c.user["id"] for c in self._connections if c.popup_id == popup_id})

    async def join_popup(self, conn: ChatConnection, popup_id: str) -> None:
        """Join a pop-up (the caller checked it is active), leaving any other one."""
        previous = conn.popup_id
        conn.popup_id = popup_id
        if previous and previous != popup_id:
            await self.push_popup_members(previous)
        count = self.popup_member_count(popup_id)
        await self._send(conn, {"type": "popup_joined", "popup_id": popup_id, "member_count": count})
        await self.push_popup_members(popup_id, skip=conn)

    async def leave_popup(self, conn: ChatConnection) -> None:
        popup_id, conn.popup_id = conn.popup_id, None
        if popup_id:
            await self.push_popup_members(popup_id)

    async def push_popup_members(self, popup_id: str, skip: Optional[ChatConnection] = None) -> None:
        count = self.popup_member_count(popup_id)
        frame = {"type": "popup_members", "popup_id": popup_id, "member_count": count}
        for conn in list(self._connections):
            if conn.popup_id == popup_id and conn is not skip:
                await self._send(conn, frame)

    async def broadcast_popup_message(self, message: Mapping[str, Any]) -> int:
        """Send a ChatPopupMessage to the pop-up's members. Returns the number of recipients."""
        sent = 0
        frame = {"type": "popup_message", "message": dict(message)}
        for conn in list(self._connections):
            if conn.popup_id == message["popup_id"] and await self._send(conn, frame):
                sent += 1
        return sent

    async def popup_ended(self, popup_id: str, reason: str) -> None:
        """Tell the members a pop-up ended ("expired" | "closed"); they are no longer in it."""
        frame = {"type": "popup_ended", "popup_id": popup_id, "reason": reason}
        for conn in list(self._connections):
            if conn.popup_id == popup_id:
                conn.popup_id = None
                await self._send(conn, frame)

    async def popups_changed(self, lat: float, lng: float) -> None:
        """Hint connections near (lat, lng) to refetch the pop-up list."""
        for conn in list(self._connections):
            if conn.has_position and haversine_m(lat, lng, conn.lat, conn.lng) <= POPUP_HINT_RADIUS_M:
                await self._send(conn, {"type": "popups_changed"})

    async def send_popup_gone(self, conn: ChatConnection, popup_id: str) -> None:
        """Answer to joining an ended or unknown pop-up."""
        await self._send(conn, {"type": "popup_ended", "popup_id": popup_id, "reason": "expired"})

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


def parse_position(data: Mapping[str, Any]) -> Optional[Dict[str, Any]]:
    """Validate a client 'position' frame. Returns {lat, lng, radius_m} (plus room_id when the
    frame names one) or None if invalid.

    radius_m is optional (default 3000) and clamped to [MIN_RADIUS_M, MAX_QUERY_RADIUS_M]; it
    only matters for the deprecated GET /chat/nearby presence. A room_id that is not a
    string is ignored.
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
    pos: Dict[str, Any] = {"lat": lat, "lng": lng, "radius_m": radius}
    if isinstance(data.get("room_id"), str):
        pos["room_id"] = data["room_id"][:40]
    return pos
