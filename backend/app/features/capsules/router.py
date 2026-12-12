"""capsules feature: HTTP layer (docs/API.md "capsules").

Every endpoint needs auth. Capsules the viewer cannot see answer 404 (never 403),
so their existence is not leaked. Comment / reaction need the capsule unlocked
at the position sent in the body (403 otherwise).
"""
import sqlite3
from typing import Any, Dict, Mapping

from fastapi import APIRouter, Depends, HTTPException, Query, status

from ...core.db import conn_dep
from ...core.security import get_current_user
from . import service
from .schemas import (
    CapsuleCreateIn, CapsuleListOut, CapsuleOut, CommentIn, CommentOut, ReactionIn, ReactionsOut,
)

router = APIRouter(prefix="/capsules", tags=["capsules"])

NOT_FOUND = "找不到這個膠囊"
ONLY_AUTHOR = "只有作者可以刪除這個膠囊"
LOCKED_TOO_FAR = "膠囊還沒解鎖：要回到現場（{radius} 公尺內）才能互動"
LOCKED_NOT_YET = "膠囊還沒到開啟的時間，到時候再回來看看吧"

QLat = Query(..., ge=-90, le=90)
QLng = Query(..., ge=-180, le=180)


def _load_visible(conn: sqlite3.Connection, user: Mapping[str, Any], capsule_id: str) -> Dict[str, Any]:
    row = service.get_visible_capsule(conn, user["id"], capsule_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND)
    return row


def _require_unlocked(row: Mapping[str, Any], lat: float, lng: float) -> None:
    lock = service.evaluate_lock(row, lat, lng, service.utcnow())
    if lock["is_unlocked"]:
        return
    if lock["lock_reason"] == "not_yet":
        detail = LOCKED_NOT_YET
    else:
        detail = LOCKED_TOO_FAR.format(radius=int(round(row["unlock_radius_m"])))
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)


@router.get("", response_model=CapsuleListOut)
def list_capsules(
    lat: float = QLat,
    lng: float = QLng,
    user: Dict[str, Any] = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    return {"capsules": service.summaries_for(conn, user["id"], lat, lng, service.utcnow())}


@router.post("", response_model=CapsuleOut, status_code=status.HTTP_201_CREATED)
def create_capsule(
    body: CapsuleCreateIn,
    user: Dict[str, Any] = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    capsule_id = service.create_capsule(conn, user["id"], body.model_dump())
    row = _load_visible(conn, user, capsule_id)
    # Lock state is evaluated at the capsule's own (creation) position.
    return {"capsule": service.detail_for(conn, row, user["id"], body.lat, body.lng, service.utcnow())}


@router.get("/{capsule_id}", response_model=CapsuleOut)
def get_capsule(
    capsule_id: str,
    lat: float = QLat,
    lng: float = QLng,
    user: Dict[str, Any] = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    row = _load_visible(conn, user, capsule_id)
    return {"capsule": service.detail_for(conn, row, user["id"], lat, lng, service.utcnow())}


@router.delete("/{capsule_id}")
def delete_capsule(
    capsule_id: str,
    user: Dict[str, Any] = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(conn_dep),
) -> Dict[str, bool]:
    row = _load_visible(conn, user, capsule_id)
    if row["user_id"] != user["id"]:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=ONLY_AUTHOR)
    service.delete_capsule(conn, capsule_id)
    return {"ok": True}


@router.post("/{capsule_id}/comments", response_model=CommentOut, status_code=status.HTTP_201_CREATED)
def add_comment(
    capsule_id: str,
    body: CommentIn,
    user: Dict[str, Any] = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    row = _load_visible(conn, user, capsule_id)
    _require_unlocked(row, body.lat, body.lng)
    return {"comment": service.add_comment(conn, capsule_id, user, body.body)}


@router.post("/{capsule_id}/reactions", response_model=ReactionsOut)
def toggle_reaction(
    capsule_id: str,
    body: ReactionIn,
    user: Dict[str, Any] = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    row = _load_visible(conn, user, capsule_id)
    _require_unlocked(row, body.lat, body.lng)
    return service.toggle_reaction(conn, capsule_id, user["id"], body.emoji)
