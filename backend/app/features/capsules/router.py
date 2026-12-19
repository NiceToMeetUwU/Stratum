"""capsules feature: HTTP layer (docs/API.md "capsules").

Every endpoint needs auth. Capsules the viewer cannot see answer 404 (never 403),
so their existence is not leaked. Comment / reaction need the capsule unlocked
at the position sent in the body, or opened by the viewer before (403 otherwise).
Permanent unlocks: whenever a read (or the create response) shows a capsule
unlocked to the viewer for the first time, it is recorded in capsule_unlocks.

Every write runs inside `with transaction(conn):`; the service never commits.
A capsule photo is uploaded to Supabase Storage inside the creating transaction,
so a failed upload creates nothing; deleting a capsule also deletes its photo.
"""
import logging
from typing import Any, Dict, Mapping, Optional

from fastapi import APIRouter, Depends, HTTPException, status

from ...core import live, storage, unlocks
from ...core.access import require_found, require_owner
from ...core.config import CAPSULE_PHOTO_BUCKET
from ...core.db import Connection, conn_dep, transaction
from ...core.ids import parse_iso
from ...core.schemas import QLat, QLng
from ...core.security import get_current_user
from . import photos, service
from .schemas import (
    CapsuleCreateIn, CapsuleListOut, CapsuleOut, CommentIn, CommentOut, ReactionIn, ReactionsOut,
)

router = APIRouter(prefix="/capsules", tags=["capsules"])
log = logging.getLogger("stratum.capsules")

NOT_FOUND = "Capsule not found"
ONLY_AUTHOR = "Only the author can delete this capsule"
LOCKED_TOO_FAR = "This capsule is still locked: go back to the spot (within {radius} m) to open it"
LOCKED_NOT_YET = "This capsule hasn't reached its opening time yet. Come back once it opens"
PHOTOS_NOT_CONFIGURED = "Photo uploads are not available on this server right now"
PHOTO_UPLOAD_FAILED = "The photo could not be saved. Please try again"
OPEN_AT_NOT_FUTURE = (
    "open_at must be in the future. Leave it empty if the capsule should open "
    "as soon as someone is on site"
)


def _load_visible(conn: Connection, user: Mapping[str, Any], capsule_id: str) -> Dict[str, Any]:
    return require_found(service.get_visible_capsule(conn, user["id"], capsule_id), NOT_FOUND)


def _remember(conn: Connection, user_id: str, capsules, unlocked) -> None:
    """Store capsules shown unlocked for the first time (permanent unlocks)."""
    new_ids = service.newly_unlocked(capsules, unlocked)
    if new_ids:
        with transaction(conn):
            unlocks.record_unlocks(conn, "capsule", user_id, new_ids)


def _require_unlocked(conn: Connection, user: Mapping[str, Any], row: Mapping[str, Any],
                      lat: float, lng: float) -> None:
    unlocked = unlocks.unlocked_ids(conn, "capsule", user["id"])
    lock = service.evaluate_lock(row, lat, lng, service.utcnow(), unlocked)
    if lock["is_unlocked"]:
        return
    if lock["lock_reason"] == "not_yet":
        detail = LOCKED_NOT_YET
    else:
        detail = LOCKED_TOO_FAR.format(radius=int(round(row["unlock_radius_m"])))
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)


@router.get("", response_model=CapsuleListOut)
def list_capsules(
    lat: QLat,
    lng: QLng,
    include_public: bool = False,
    user: Dict[str, Any] = Depends(get_current_user),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    unlocked = unlocks.unlocked_ids(conn, "capsule", user["id"])
    capsules = service.summaries_for(conn, user["id"], lat, lng, service.utcnow(),
                                     include_public=include_public, unlocked=unlocked)
    _remember(conn, user["id"], capsules, unlocked)
    return {"capsules": capsules}


@router.post("", response_model=CapsuleOut, status_code=status.HTTP_201_CREATED)
def create_capsule(
    body: CapsuleCreateIn,
    user: Dict[str, Any] = Depends(get_current_user),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    now = service.utcnow()
    # A time lock only makes sense in the future (seed data bypasses the API).
    if body.open_at is not None and parse_iso(body.open_at) <= now:
        raise HTTPException(status_code=422, detail=OPEN_AT_NOT_FUTURE)
    photo = None
    if body.photo is not None:
        try:
            photo = photos.decode(body.photo.data)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from None
        if not storage.configured():
            raise HTTPException(status_code=503, detail=PHOTOS_NOT_CONFIGURED)
    uploaded: Optional[str] = None
    try:
        with transaction(conn):
            capsule_id = service.create_capsule(conn, user["id"], body.model_dump(exclude={"photo"}))
            if photo is not None:
                path = photos.object_path(capsule_id, photo.ext)
                storage.upload(CAPSULE_PHOTO_BUCKET, path, photo.data, photo.content_type)
                uploaded = path
                service.set_photo_path(conn, capsule_id, path)
    except storage.StorageError as exc:
        log.warning("Capsule photo upload failed: %s", exc)
        raise HTTPException(status_code=502, detail=PHOTO_UPLOAD_FAILED) from None
    except Exception:
        if uploaded:  # the row was rolled back: do not leave its photo behind
            _delete_photo(uploaded)
        raise
    row = _load_visible(conn, user, capsule_id)
    # Lock state is evaluated at the capsule's own (creation) position.
    capsule = service.detail_for(conn, row, user["id"], body.lat, body.lng, now)
    _remember(conn, user["id"], [capsule], frozenset())
    return {"capsule": capsule}


@router.get("/{capsule_id}", response_model=CapsuleOut)
def get_capsule(
    capsule_id: str,
    lat: QLat,
    lng: QLng,
    user: Dict[str, Any] = Depends(get_current_user),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    row = _load_visible(conn, user, capsule_id)
    unlocked = unlocks.unlocked_ids(conn, "capsule", user["id"])
    capsule = service.detail_for(conn, row, user["id"], lat, lng, service.utcnow(), unlocked)
    _remember(conn, user["id"], [capsule], unlocked)
    return {"capsule": capsule}


@router.delete("/{capsule_id}")
def delete_capsule(
    capsule_id: str,
    user: Dict[str, Any] = Depends(get_current_user),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, bool]:
    row = _load_visible(conn, user, capsule_id)
    require_owner(row["user_id"], user, ONLY_AUTHOR)
    with transaction(conn):
        service.delete_capsule(conn, capsule_id)
    if row.get("photo_path"):
        _delete_photo(row["photo_path"])
    return {"ok": True}


def _delete_photo(path: str) -> None:
    """Best effort: a leftover object is only wasted space (the row is gone)."""
    try:
        storage.delete(CAPSULE_PHOTO_BUCKET, [path])
    except storage.StorageError as exc:
        log.warning("Could not delete capsule photo %s: %s", path, exc)


@router.post("/{capsule_id}/comments", response_model=CommentOut, status_code=status.HTTP_201_CREATED)
def add_comment(
    capsule_id: str,
    body: CommentIn,
    user: Dict[str, Any] = Depends(get_current_user),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    row = _load_visible(conn, user, capsule_id)
    _require_unlocked(conn, user, row, body.lat, body.lng)
    with transaction(conn):
        comment = service.add_comment(conn, capsule_id, user, body.body)
    # Live updates (docs/API.md): open views of this capsule refetch it.
    live.publish(f"capsule:{capsule_id}", {"kind": "comments_changed", "capsule_id": capsule_id})
    return {"comment": comment}


@router.post("/{capsule_id}/reactions", response_model=ReactionsOut)
def toggle_reaction(
    capsule_id: str,
    body: ReactionIn,
    user: Dict[str, Any] = Depends(get_current_user),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    row = _load_visible(conn, user, capsule_id)
    _require_unlocked(conn, user, row, body.lat, body.lng)
    with transaction(conn):
        service.toggle_reaction(conn, capsule_id, user["id"], body.emoji)
    live.publish(f"capsule:{capsule_id}", {"kind": "comments_changed", "capsule_id": capsule_id})
    return service.reaction_state(conn, capsule_id, user["id"])
