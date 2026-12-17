"""users feature: HTTP layer. Paths are at the API root (no prefix), see docs/API.md.

Every write is wrapped in `with transaction(conn):` here; services never commit.
"""
import sqlite3
from typing import Annotated, Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from ...core import config
from ...core.areas import PRESETS, area_label_for
from ...core.db import conn_dep, transaction
from ...core.schemas import Context, UserMe, UserPublic, user_me, user_public
from ...core.security import get_current_user
from . import role_service, service

router = APIRouter(tags=["users"])

Lat = Annotated[float, Query(ge=-90, le=90)]
Lng = Annotated[float, Query(ge=-180, le=180)]


# ---- request / response models (for validation + OpenAPI docs) ----------
class DemoLoginIn(BaseModel):
    user_id: str = Field(..., min_length=1)


class DemoLoginOut(BaseModel):
    token: str
    user: UserMe


class Preset(BaseModel):
    id: str
    label: str
    lat: float
    lng: float


# ---- endpoints ----------------------------------------------------------
@router.get("/health")
def health() -> Dict[str, str]:
    return {"status": "ok", "version": config.APP_VERSION}


@router.get("/auth/demo-accounts", response_model=Dict[str, List[UserPublic]])
def demo_accounts(conn: sqlite3.Connection = Depends(conn_dep)) -> Dict[str, Any]:
    return {"accounts": [user_public(u) for u in service.list_demo_accounts(conn)]}


@router.post("/auth/demo-login", response_model=DemoLoginOut)
def demo_login(body: DemoLoginIn, conn: sqlite3.Connection = Depends(conn_dep)) -> Dict[str, Any]:
    user = service.get_user(conn, body.user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    with transaction(conn):
        token = service.create_session(conn, user["id"])
    return {"token": token, "user": user_me(user)}


@router.get("/me", response_model=UserMe)
def me(user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    return user_me(user)


@router.get("/me/context", response_model=Context)
def me_context(
    lat: Lat,
    lng: Lng,
    user: Dict[str, Any] = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    return role_service.compute_context(conn, user, lat, lng)


@router.get("/me/friends", response_model=Dict[str, List[UserPublic]])
def me_friends(
    user: Dict[str, Any] = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    return {"friends": [user_public(f) for f in service.list_friends(conn, user["id"])]}


@router.get("/presets", response_model=Dict[str, List[Preset]])
def presets() -> Dict[str, Any]:
    return {"presets": PRESETS}


@router.get("/areas/label")
def area_label(lat: Lat, lng: Lng) -> Dict[str, str]:
    return {"area_label": area_label_for(lat, lng)}
