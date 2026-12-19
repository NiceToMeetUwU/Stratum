"""chat feature: HTTP + WebSocket layer for the area chat rooms (docs/API.md "chat").

  GET  /chat/rooms/current              public; the room for a position
  GET  /chat/rooms/{room_id}/messages   public; a room's recent messages + online count
  POST /chat/messages                   🔒 post into your room (author_role snapshot), broadcast over WS
  WS   /chat/ws                         your room, its live messages + presence (session cookie);
                                        also pop-up chat membership (popups_router.py: /chat/popups)
  GET  /chat/nearby                     deprecated: messages around a point (before rooms)
"""
import json
from typing import Annotated, Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Path, Query, WebSocket
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, field_validator

from ...core.db import Connection, conn_dep, get_conn, transaction
from ...core.schemas import Lat, Lng, QLat, QLng, Role, UserPublic, user_public
from ...core.areas import area_label_for
from ...core.config import MAX_QUERY_RADIUS_M
from ...core.security import get_current_user, user_from_websocket
from . import demo_autoreply, popups_router, rooms, service
from .ws import MIN_RADIUS_M, manager, parse_position

router = APIRouter(prefix="/chat", tags=["chat"])
router.include_router(popups_router.router)  # /chat/popups: pop-up chats

MAX_BODY_CHARS = 500
MAX_ROOM_ID_CHARS = 40
WS_CLOSE_UNAUTHORIZED = 4401



# ---- request / response models (validation + OpenAPI docs) ------------------
class ChatMessageOut(BaseModel):
    id: str
    user: UserPublic
    body: str
    author_role: Role
    area_label: str
    lat: float
    lng: float
    distance_m: int
    room_id: str
    created_at: str


class ChatRoomOut(BaseModel):
    id: str
    kind: str  # "area" | "cell"
    names: Dict[str, str]  # en, ja, zh-TW


class CurrentRoomOut(BaseModel):
    room: ChatRoomOut


class RoomMessagesOut(BaseModel):
    room: ChatRoomOut
    online_count: int
    messages: List[ChatMessageOut]


class NearbyOut(BaseModel):
    area_label: str
    radius_m: int
    online_count: int
    messages: List[ChatMessageOut]


class MessageIn(BaseModel):
    body: str = Field(..., min_length=1, max_length=MAX_BODY_CHARS)
    lat: Lat
    lng: Lng
    room_id: Optional[str] = Field(default=None, max_length=MAX_ROOM_ID_CHARS)  # the client's current room: kept while the position is near it

    @field_validator("body")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("body must not be blank")
        return value


class MessageCreatedOut(BaseModel):
    message: ChatMessageOut


# ---- HTTP ---------------------------------------------------------------------
@router.get("/rooms/current", response_model=CurrentRoomOut, dependencies=[Depends(get_current_user)])
def current_room(
    lat: QLat,
    lng: QLng,
    current_room_id: Annotated[Optional[str], Query(max_length=MAX_ROOM_ID_CHARS)] = None,
) -> Dict[str, Any]:
    return {"room": rooms.room_for(lat, lng, current_room_id)}


@router.get("/rooms/{room_id}/messages", response_model=RoomMessagesOut, dependencies=[Depends(get_current_user)])
def room_messages(
    room_id: Annotated[str, Path(max_length=MAX_ROOM_ID_CHARS)],
    lat: QLat,
    lng: QLng,
    limit: Annotated[int, Query(ge=1, le=200)] = service.DEFAULT_LIMIT,
    conn: Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    room = rooms.room_by_id(room_id)
    if room is None:
        raise HTTPException(status_code=404, detail="Unknown chat room")
    return {
        "room": room,
        "online_count": manager.room_online_count(room_id),
        "messages": service.list_room(conn, room_id, lat, lng, limit),
    }


@router.get("/nearby", response_model=NearbyOut, dependencies=[Depends(get_current_user)])
def nearby(
    lat: QLat,
    lng: QLng,
    radius_m: Annotated[int, Query(ge=MIN_RADIUS_M, le=MAX_QUERY_RADIUS_M)] = service.DEFAULT_RADIUS_M,
    limit: Annotated[int, Query(ge=1, le=200)] = service.DEFAULT_LIMIT,
    conn: Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    return {
        "area_label": area_label_for(lat, lng),
        "radius_m": radius_m,
        "online_count": manager.online_count(lat, lng, radius_m),
        "messages": service.list_nearby(conn, lat, lng, radius_m, limit),
    }


@router.post("/messages", status_code=201, response_model=MessageCreatedOut)
async def post_message(
    payload: MessageIn,
    user: Dict[str, Any] = Depends(get_current_user),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    # Database calls block: keep them off the event loop so WebSockets stay responsive.
    message = await run_in_threadpool(
        _create_message_tx, conn, user, payload.body, payload.lat, payload.lng, payload.room_id
    )
    # Broadcast only after the commit, so a client that refetches the room
    # right after receiving the WS frame always finds the message.
    await manager.broadcast_message(message)
    demo_autoreply.maybe_schedule(message, user)  # prototype-only, no-op unless enabled
    return {"message": message}


def _create_message_tx(
    conn: Connection, user: Dict[str, Any], body: str, lat: float, lng: float, room_id: Optional[str]
) -> Dict[str, Any]:
    """One unit of work: insert the message and commit (rolled back on error)."""
    with transaction(conn):
        return service.create_message(conn, user, body, lat, lng, room_id)


# ---- WebSocket ----------------------------------------------------------------
def _ws_user(websocket: WebSocket) -> Optional[Dict[str, Any]]:
    conn = get_conn()
    try:
        return user_from_websocket(conn, websocket)
    finally:
        conn.close()


@router.websocket("/ws")
async def chat_ws(websocket: WebSocket) -> None:
    # Accept first so browsers actually see our 4401 close code (a close
    # before accept becomes an HTTP 403 and the client only sees 1006).
    await websocket.accept()
    user = await run_in_threadpool(_ws_user, websocket)  # DB lookup off the event loop
    if user is None:
        await websocket.close(code=WS_CLOSE_UNAUTHORIZED, reason="not signed in")
        return

    conn = manager.add(websocket, user_public(user))
    try:
        while True:
            frame = await websocket.receive()
            if frame["type"] == "websocket.disconnect":
                break
            await _handle_frame(conn, frame.get("text") or "")
    finally:
        await manager.remove(conn)


async def _handle_frame(conn, text: str) -> None:
    """Dispatch one client frame. Malformed / unknown frames are ignored."""
    try:
        data = json.loads(text)
    except ValueError:
        return
    if not isinstance(data, dict):
        return
    kind = data.get("type")
    if kind == "ping":
        await manager.send_pong(conn)
    elif kind == "position":
        pos = parse_position(data)
        if pos is not None:
            await manager.update_position(conn, pos["lat"], pos["lng"], pos["radius_m"], pos.get("room_id"))
    elif kind == "popup_join":
        popup_id = data.get("popup_id")
        if not isinstance(popup_id, str) or not popup_id or len(popup_id) > popups_router.MAX_POPUP_ID_CHARS:
            return
        if await run_in_threadpool(popups_router.popup_is_active, popup_id):
            await manager.join_popup(conn, popup_id)
        else:
            await manager.send_popup_gone(conn, popup_id)
    elif kind == "popup_leave":
        await manager.leave_popup(conn)
