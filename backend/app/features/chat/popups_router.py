"""chat feature: HTTP layer for pop-up chats (docs/API.md "Pop-up chats"). Every route needs sign-in.

  GET    /chat/popups                      active pop-ups near a point
  POST   /chat/popups                      open one (one active per user) → timer ends it
  GET    /chat/popups/{popup_id}           a pop-up + its messages
  POST   /chat/popups/{popup_id}/messages  post (within 1 km), sent to its members over WS
  DELETE /chat/popups/{popup_id}           creator closes it early → {"ok": true}

Included into the chat router (router.py), which also handles the popup_* WebSocket frames.
"""
import asyncio
import logging
from typing import Annotated, Any, Dict, List, Literal, Set

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, field_validator

from ...core.db import Connection, conn_dep, get_conn, transaction
from ...core.ids import now_iso, parse_iso
from ...core.schemas import Lat, Lng, QLat, QLng, Role, UserPublic
from ...core.security import get_current_user
from . import popups
from .ws import MIN_RADIUS_M, manager

log = logging.getLogger("stratum.chat")

router = APIRouter(prefix="/popups")

MAX_BODY_CHARS = 500
MAX_POPUP_ID_CHARS = 40
TOO_FAR = "Get within 1 km of this chat to post"
NOT_FOUND = "This chat has ended"
ALREADY_OPEN = "You already have an active pop-up chat"

PopupId = Annotated[str, Path(max_length=MAX_POPUP_ID_CHARS)]


# ---- models ---------------------------------------------------------------------
class ChatPopupOut(BaseModel):
    id: str
    topic: str
    creator: UserPublic
    creator_role: Role
    is_event: bool
    lat: float
    lng: float
    distance_m: int
    can_post: bool
    member_count: int
    created_at: str
    expires_at: str


class ChatPopupMessageOut(BaseModel):
    id: str
    popup_id: str
    user: UserPublic
    body: str
    author_role: Role
    created_at: str


class PopupListOut(BaseModel):
    popups: List[ChatPopupOut]


class PopupOut(BaseModel):
    popup: ChatPopupOut


class PopupDetailOut(BaseModel):
    popup: ChatPopupOut
    messages: List[ChatPopupMessageOut]


class PopupMessageOut(BaseModel):
    message: ChatPopupMessageOut


def _trimmed(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("must not be blank")
    return value


class PopupIn(BaseModel):
    topic: str = Field(..., min_length=1, max_length=popups.TOPIC_MAX_CHARS)
    duration_min: Literal[15, 30, 60] = 30
    lat: Lat
    lng: Lng

    @field_validator("topic")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        return _trimmed(value)


class PopupMessageIn(BaseModel):
    body: str = Field(..., min_length=1, max_length=MAX_BODY_CHARS)
    lat: Lat
    lng: Lng

    @field_validator("body")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        return _trimmed(value)


def _with_members(popup: Dict[str, Any]) -> Dict[str, Any]:
    popup["member_count"] = manager.popup_member_count(popup["id"])
    return popup


# ---- ending ---------------------------------------------------------------------
_timers: Set[asyncio.Task] = set()


def _delete_ended() -> List[Dict[str, Any]]:
    conn = get_conn()
    try:
        with transaction(conn):
            return popups.delete_ended(conn)
    finally:
        conn.close()


async def end_due_popups() -> int:
    """Delete the pop-ups whose time is up and tell the sockets. Returns how many ended."""
    ended = await run_in_threadpool(_delete_ended)
    for popup in ended:
        await manager.popup_ended(popup["id"], "expired")
        await manager.popups_changed(popup["lat"], popup["lng"])
    return len(ended)


async def _end_at(expires_at: str) -> None:
    delay = (parse_iso(expires_at) - parse_iso(now_iso())).total_seconds()
    await asyncio.sleep(max(delay, 0) + 0.5)  # a little after, so expires_at <= now holds
    try:
        await end_due_popups()
    except Exception:  # never let a timer crash anything; the lazy delete still applies
        log.exception("ending pop-up chats failed")


def schedule_end(popup: Dict[str, Any]) -> asyncio.Task:
    """End the pop-up at its expires_at (in memory: a restart forgets the timer)."""
    task = asyncio.get_running_loop().create_task(_end_at(popup["expires_at"]))
    _timers.add(task)
    task.add_done_callback(_timers.discard)
    return task


# ---- routes -----------------------------------------------------------------------
def _list_tx(conn: Connection, lat: float, lng: float, radius_m: int) -> List[Dict[str, Any]]:
    with transaction(conn):
        popups.delete_ended(conn)
    return popups.list_popups(conn, lat, lng, radius_m)


@router.get("", response_model=PopupListOut)
def list_popups(
    lat: QLat,
    lng: QLng,
    radius_m: Annotated[int, Query(ge=MIN_RADIUS_M, le=popups.MAX_LIST_RADIUS_M)] = popups.DEFAULT_LIST_RADIUS_M,
    user: Dict[str, Any] = Depends(get_current_user),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    return {"popups": [_with_members(p) for p in _list_tx(conn, lat, lng, radius_m)]}


def _create_tx(conn: Connection, user: Dict[str, Any], payload: PopupIn) -> Dict[str, Any]:
    with transaction(conn):
        popups.delete_ended(conn)
        existing = popups.active_popup_id_of(conn, user["id"])
        if existing:
            raise HTTPException(status.HTTP_409_CONFLICT, ALREADY_OPEN, headers={"X-Existing-Popup": existing})
        return popups.create_popup(conn, user, payload.topic, payload.duration_min, payload.lat, payload.lng)


@router.post("", status_code=201, response_model=PopupOut)
async def create_popup(
    payload: PopupIn,
    user: Dict[str, Any] = Depends(get_current_user),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    popup = await run_in_threadpool(_create_tx, conn, user, payload)
    schedule_end(popup)
    await manager.popups_changed(popup["lat"], popup["lng"])
    return {"popup": _with_members(popup)}


@router.get("/{popup_id}", response_model=PopupDetailOut)
def get_popup(
    popup_id: PopupId,
    lat: QLat,
    lng: QLng,
    user: Dict[str, Any] = Depends(get_current_user),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    popup = popups.get_popup(conn, popup_id, lat, lng)
    if popup is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND)
    return {"popup": _with_members(popup), "messages": popups.list_messages(conn, popup_id)}


def _post_tx(conn: Connection, user: Dict[str, Any], popup_id: str, payload: PopupMessageIn) -> Dict[str, Any]:
    with transaction(conn):
        popup = popups.active_popup_row(conn, popup_id)
        if popup is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND)
        if not popups.can_post_from(popup, payload.lat, payload.lng):
            raise HTTPException(status.HTTP_403_FORBIDDEN, TOO_FAR)
        return popups.create_message(conn, popup_id, user, payload.body, payload.lat, payload.lng)


@router.post("/{popup_id}/messages", status_code=201, response_model=PopupMessageOut)
async def post_popup_message(
    popup_id: PopupId,
    payload: PopupMessageIn,
    user: Dict[str, Any] = Depends(get_current_user),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    message = await run_in_threadpool(_post_tx, conn, user, popup_id, payload)
    await manager.broadcast_popup_message(message)  # after the commit
    return {"message": message}


def _delete_tx(conn: Connection, user: Dict[str, Any], popup_id: str) -> Dict[str, Any]:
    with transaction(conn):
        row = popups.active_popup_row(conn, popup_id)
        if row is None or row["u_id"] != user["id"]:
            raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND)  # others: as if unseen
        popups.delete_popup(conn, popup_id)
        return {"lat": row["lat"], "lng": row["lng"]}


@router.delete("/{popup_id}")
async def close_popup(
    popup_id: PopupId,
    user: Dict[str, Any] = Depends(get_current_user),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, bool]:
    where = await run_in_threadpool(_delete_tx, conn, user, popup_id)
    await manager.popup_ended(popup_id, "closed")
    await manager.popups_changed(where["lat"], where["lng"])
    return {"ok": True}


# ---- WebSocket helper -----------------------------------------------------------------
def popup_is_active(popup_id: str) -> bool:
    conn = get_conn()
    try:
        return popups.active_popup_row(conn, popup_id) is not None
    finally:
        conn.close()
