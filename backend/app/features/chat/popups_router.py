"""chat feature: HTTP layer for pop-up chats (docs/API.md "Pop-up chats"). Every route needs sign-in.

  GET    /chat/popups                      active pop-ups near a point
  POST   /chat/popups                      open one (one active per user) → timer ends it
  GET    /chat/popups/{popup_id}           a pop-up + its messages
  POST   /chat/popups/{popup_id}/messages  post text and/or a photo (within 1 km), sent to its members over WS
  DELETE /chat/popups/{popup_id}           creator closes it early → {"ok": true}

Included into the chat router (router.py), which also handles the popup_* WebSocket frames.
Photos (photos.py) go to Supabase Storage inside the posting transaction, so a failed upload
posts nothing; every way a pop-up ends deletes its photos after the commit (best effort).
"""
import asyncio
import logging
from typing import Annotated, Any, Dict, Iterable, List, Literal, Optional, Set

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, field_validator, model_validator

from ...core import storage
from ...core.config import CHAT_PHOTO_BUCKET
from ...core.db import Connection, conn_dep, get_conn, transaction
from ...core.ids import now_iso, parse_iso
from ...core.schemas import Lat, Lng, QLat, QLng, Role, UserPublic
from ...core.security import get_current_user
from . import photos, popups
from .ws import MIN_RADIUS_M, manager

log = logging.getLogger("stratum.chat")

router = APIRouter(prefix="/popups")

MAX_BODY_CHARS = 500
MAX_POPUP_ID_CHARS = 40
TOO_FAR = "Get within 1 km of this chat to post"
NOT_FOUND = "This chat has ended"
ALREADY_OPEN = "You already have an active pop-up chat"
EMPTY_MESSAGE = "Write something or add a photo"
PHOTOS_NOT_CONFIGURED = "Photo uploads are not available on this server right now"
PHOTO_UPLOAD_FAILED = "The photo could not be saved. Please try again"
PHOTO_URL_MARGIN_S = 600  # photo links outlive the pop-up a little (its photos are deleted then)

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
    body: str  # "" for a photo without a caption
    photo_url: Optional[str] = None  # signed link, valid until a little after the pop-up ends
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
    duration_min: Literal[15, 30, 60, 120, 720] = 30  # minutes: up to 12 hours
    lat: Lat
    lng: Lng

    @field_validator("topic")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        return _trimmed(value)


class PhotoIn(BaseModel):
    data: str = Field(..., min_length=1)  # base64 JPEG, optionally a data: URL


class PopupMessageIn(BaseModel):
    body: str = Field("", max_length=MAX_BODY_CHARS)
    photo: Optional[PhotoIn] = None
    lat: Lat
    lng: Lng

    @field_validator("body")
    @classmethod
    def _strip(cls, value: str) -> str:
        return value.strip()

    @model_validator(mode="after")
    def _body_or_photo(self) -> "PopupMessageIn":
        if not self.body and self.photo is None:
            raise ValueError(EMPTY_MESSAGE)
        return self


def _with_members(popup: Dict[str, Any]) -> Dict[str, Any]:
    popup["member_count"] = manager.popup_member_count(popup["id"])
    return popup


# ---- photos ---------------------------------------------------------------------
def _with_photo_urls(messages: List[Dict[str, Any]], expires_at: str) -> List[Dict[str, Any]]:
    """Swap each message's internal photo_path for a signed photo_url (one Storage request
    for all of them). If Storage fails, the messages still load, without their pictures."""
    paths = [m["photo_path"] for m in messages if m.get("photo_path")]
    urls: Dict[str, str] = {}
    if paths:
        ttl = (parse_iso(expires_at) - parse_iso(now_iso())).total_seconds() + PHOTO_URL_MARGIN_S
        try:
            urls = storage.signed_urls(CHAT_PHOTO_BUCKET, paths, max(60, int(ttl)))
        except storage.StorageError as exc:
            log.warning("Could not sign pop-up chat photos: %s", exc)
    for message in messages:
        path = message.pop("photo_path", None)
        message["photo_url"] = urls.get(path) if path else None
    return messages


def _forget_photos(paths: Iterable[str]) -> None:
    """Best effort: a leftover object is only wasted space (its message is gone)."""
    paths = list(paths)
    if not paths or not storage.configured():
        return
    try:
        storage.delete(CHAT_PHOTO_BUCKET, paths)
    except storage.StorageError as exc:
        log.warning("Could not delete %d pop-up chat photo(s): %s", len(paths), exc)


def _paths_of(ended: List[Dict[str, Any]]) -> List[str]:
    return [path for popup in ended for path in popup.get("photo_paths", [])]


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
    await run_in_threadpool(_forget_photos, _paths_of(ended))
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


def _active_popups() -> List[Dict[str, Any]]:
    conn = get_conn()
    try:
        return popups.active_popups(conn)
    finally:
        conn.close()


async def start_timers() -> None:
    """At server start (main.lifespan): end the pop-ups that ran out while the server was
    down, and re-arm the end timer of every other one (timers live in memory, and a
    12-hour pop-up easily outlives a deploy)."""
    try:
        await end_due_popups()
        for popup in await run_in_threadpool(_active_popups):
            schedule_end(popup)
    except Exception:  # never block start-up; the lazy delete still applies
        log.exception("re-arming pop-up chat timers failed")


def _end_due_tx(conn: Connection) -> None:
    """The lazy delete at the start of a pop-up request, committed on its own."""
    with transaction(conn):
        ended = popups.delete_ended(conn)
    _forget_photos(_paths_of(ended))


# ---- routes -----------------------------------------------------------------------
def _list_tx(conn: Connection, lat: float, lng: float, radius_m: int) -> List[Dict[str, Any]]:
    _end_due_tx(conn)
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
    _end_due_tx(conn)
    with transaction(conn):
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
    messages = _with_photo_urls(popups.list_messages(conn, popup_id), popup["expires_at"])
    return {"popup": _with_members(popup), "messages": messages}


def _post_tx(conn: Connection, user: Dict[str, Any], popup_id: str, payload: PopupMessageIn,
             photo: Optional[bytes]) -> Dict[str, Any]:
    uploaded: Optional[str] = None
    try:
        with transaction(conn):
            popup = popups.active_popup_row(conn, popup_id)
            if popup is None:
                raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND)
            if not popups.can_post_from(popup, payload.lat, payload.lng):
                raise HTTPException(status.HTTP_403_FORBIDDEN, TOO_FAR)
            message_id = popups.new_message_id()
            path = None
            if photo is not None:
                path = photos.object_path(popup_id, message_id)
                storage.upload(CHAT_PHOTO_BUCKET, path, photo, photos.CONTENT_TYPE)
                uploaded = path
            message = popups.create_message(conn, popup_id, user, payload.body, payload.lat, payload.lng,
                                            message_id=message_id, photo_path=path)
    except storage.StorageError as exc:
        log.warning("Pop-up chat photo upload failed: %s", exc)
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, PHOTO_UPLOAD_FAILED) from None
    except Exception:
        if uploaded:  # the message was rolled back: do not leave its photo behind
            _forget_photos([uploaded])
        raise
    return _with_photo_urls([message], popup["expires_at"])[0]


@router.post("/{popup_id}/messages", status_code=201, response_model=PopupMessageOut)
async def post_popup_message(
    popup_id: PopupId,
    payload: PopupMessageIn,
    user: Dict[str, Any] = Depends(get_current_user),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    photo = None
    if payload.photo is not None:
        try:
            photo = photos.decode(payload.photo.data)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        if not storage.configured():
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, PHOTOS_NOT_CONFIGURED)
    message = await run_in_threadpool(_post_tx, conn, user, popup_id, payload, photo)
    await manager.broadcast_popup_message(message)  # after the commit
    return {"message": message}


def _delete_tx(conn: Connection, user: Dict[str, Any], popup_id: str) -> Dict[str, Any]:
    with transaction(conn):
        row = popups.active_popup_row(conn, popup_id)
        if row is None or row["u_id"] != user["id"]:
            raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND)  # others: as if unseen
        paths = popups.delete_popup(conn, popup_id)
        return {"lat": row["lat"], "lng": row["lng"], "photo_paths": paths}


@router.delete("/{popup_id}")
async def close_popup(
    popup_id: PopupId,
    user: Dict[str, Any] = Depends(get_current_user),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, bool]:
    where = await run_in_threadpool(_delete_tx, conn, user, popup_id)
    await run_in_threadpool(_forget_photos, where["photo_paths"])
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
