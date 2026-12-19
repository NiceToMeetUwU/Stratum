"""stamps feature: HTTP layer (docs/API.md "stamps").

Every endpoint needs a session. POST /stamps/check is the only write a client asks for;
ensure_daily_picks may also rank the day first (service.ensure_today). Both run inside
`with transaction(conn):`; the service never commits.
"""
from typing import Any, Dict

from fastapi import APIRouter, Depends

from ...core.db import Connection, conn_dep, transaction
from ...core.security import get_current_user
from . import service
from .schemas import CheckIn, CheckOut, StampListOut


def ensure_daily_picks(
    _user: Dict[str, Any] = Depends(get_current_user),
    conn: Connection = Depends(conn_dep),
) -> None:
    """Dependency of every route that reads the day's stamps or hidden gems (this router,
    and the discover routes through main.py): ranks the day if nobody has yet, so a
    server that slept over midnight is right on its first request. Usually one lookup.
    Signed-out requests get their 401 first and never rank."""
    with transaction(conn):
        service.ensure_today(conn)


router = APIRouter(prefix="/stamps", tags=["stamps"], dependencies=[Depends(ensure_daily_picks)])


@router.get("", response_model=StampListOut)
def list_stamps(
    user: Dict[str, Any] = Depends(get_current_user),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    return {"areas": service.list_progress(conn, user["id"])}


@router.post("/check", response_model=CheckOut)
def check_stamps(
    body: CheckIn,
    user: Dict[str, Any] = Depends(get_current_user),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    with transaction(conn):
        result = service.collect_nearby(conn, user["id"], body.lat, body.lng)
    return result
