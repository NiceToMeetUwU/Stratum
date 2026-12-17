"""chat feature: HTTP + WebSocket layer for the nearby group chat (docs/API.md "chat").

  GET  /chat/nearby     public; recent messages around a point + online count
  POST /chat/messages   🔒 post a message (author_role snapshot), broadcast over WS
  WS   /chat/ws?token=  live messages + presence for the connection's circle
"""
import json
import sqlite3
from typing import Annotated, Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Query, WebSocket
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, field_validator

from ...core.db import conn_dep, get_conn, transaction
from ...core.schemas import Role, UserPublic, user_public
from ...core.areas import area_label_for
from ...core.security import get_current_user, user_from_token
from . import demo_autoreply, service
from .ws import manager, parse_position

router = APIRouter(prefix="/chat", tags=["chat"])

MAX_BODY_CHARS = 500
WS_CLOSE_UNAUTHORIZED = 4401

Lat = Annotated[float, Query(ge=-90, le=90)]
Lng = Annotated[float, Query(ge=-180, le=180)]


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
    created_at: str


class NearbyOut(BaseModel):
    area_label: str
    radius_m: int
    online_count: int
    messages: List[ChatMessageOut]


class MessageIn(BaseModel):
    body: str = Field(..., min_length=1, max_length=MAX_BODY_CHARS)
    lat: float = Field(..., ge=-90, le=90)
    lng: float = Field(..., ge=-180, le=180)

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
@router.get("/nearby", response_model=NearbyOut)
def nearby(
    lat: Lat,
    lng: Lng,
    radius_m: Annotated[int, Query(ge=50, le=50_000)] = service.DEFAULT_RADIUS_M,
    limit: Annotated[int, Query(ge=1, le=200)] = service.DEFAULT_LIMIT,
    conn: sqlite3.Connection = Depends(conn_dep),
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
    conn: sqlite3.Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    # sqlite3 blocks (up to the 10 s lock timeout): keep it off the event loop
    # so WebSockets stay responsive while another request holds the write lock.
    message = await run_in_threadpool(
        _create_message_tx, conn, user, payload.body, payload.lat, payload.lng
    )
    # Broadcast only after the commit, so a client that refetches /chat/nearby
    # right after receiving the WS frame always finds the message.
    await manager.broadcast_message(message)
    demo_autoreply.maybe_schedule(message, user)  # prototype-only, no-op unless enabled
    return {"message": message}


def _create_message_tx(
    conn: sqlite3.Connection, user: Dict[str, Any], body: str, lat: float, lng: float
) -> Dict[str, Any]:
    """One unit of work: insert the message and commit (rolled back on error)."""
    with transaction(conn):
        return service.create_message(conn, user, body, lat, lng)


# ---- WebSocket ----------------------------------------------------------------
def _ws_user(token: Optional[str]) -> Optional[Dict[str, Any]]:
    conn = get_conn()
    try:
        return user_from_token(conn, token)
    finally:
        conn.close()


@router.websocket("/ws")
async def chat_ws(websocket: WebSocket, token: Optional[str] = Query(None)) -> None:
    # Accept first so browsers actually see our 4401 close code (a close
    # before accept becomes an HTTP 403 and the client only sees 1006).
    await websocket.accept()
    user = await run_in_threadpool(_ws_user, token)  # DB lookup off the event loop
    if user is None:
        await websocket.close(code=WS_CLOSE_UNAUTHORIZED, reason="invalid token")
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
            await manager.update_position(conn, pos["lat"], pos["lng"], pos["radius_m"])
