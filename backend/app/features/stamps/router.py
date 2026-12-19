"""stamps feature: HTTP layer (docs/API.md "stamps").

Every endpoint needs a session. POST /stamps/check is the only write: it runs inside
`with transaction(conn):`; the service never commits.
"""
from typing import Any, Dict

from fastapi import APIRouter, Depends

from ...core.db import Connection, conn_dep, transaction
from ...core.security import get_current_user
from . import service
from .schemas import CheckIn, CheckOut, StampListOut

router = APIRouter(prefix="/stamps", tags=["stamps"])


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
