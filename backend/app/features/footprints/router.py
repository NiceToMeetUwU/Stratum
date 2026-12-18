"""footprints feature: HTTP layer (docs/API.md "footprints").

Auth + validation + permission checks live here; SQL lives in service.py and
format parsing in parsers.py.
"""
from typing import Annotated, Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status

from ...core.access import are_friends, require_found, require_owner
from ...core.db import Connection, conn_dep, transaction
from ...core.security import get_current_user
from . import parsers, service
from .schemas import (ImportCreatedOut, ImportIn, ImportOut, ImportPatchIn, ImportsOut,
                      MemoriesOut, TrailsOut)

router = APIRouter(prefix="/footprints", tags=["footprints"])

User = Annotated[Dict[str, Any], Depends(get_current_user)]
Conn = Annotated[Connection, Depends(conn_dep)]


def _parse_bbox(value: Optional[str]) -> Optional[service.Bbox]:
    """'minLat,minLng,maxLat,maxLng' -> tuple; 400 on malformed input."""
    if not value:
        return None
    try:
        parts = [float(x) for x in value.split(",")]
    except ValueError:
        parts = []
    if len(parts) != 4:
        raise HTTPException(400, "bbox must be 'minLat,minLng,maxLat,maxLng'")
    min_lat, min_lng, max_lat, max_lng = parts
    if not (-90 <= min_lat <= max_lat <= 90) or not all(-180 <= x <= 180 for x in (min_lng, max_lng)):
        raise HTTPException(400, "bbox out of range (lat -90..90, lng -180..180, minLat <= maxLat)")
    return min_lat, min_lng, max_lat, max_lng


def _parse_user_ids(value: Optional[str]) -> Optional[List[str]]:
    if value is None or not value.strip():
        return None  # default: me + all friends
    return [x.strip() for x in value.split(",") if x.strip()]


def _owned_import(conn: Connection, import_id: str, user: Dict[str, Any]) -> Dict[str, Any]:
    """The import if `user` owns it. 404 if missing or not visible to `user` (someone
    else's private import, or a stranger's); 403 if visible but not theirs (a friend's)."""
    imp = service.get_import(conn, import_id)
    if imp is not None and imp["user_id"] != user["id"]:
        visible = imp["visibility"] == "friends" and are_friends(conn, user["id"], imp["user_id"])
        if not visible:
            imp = None
    imp = require_found(imp, "Import not found")
    require_owner(imp["user_id"], user, "Only the owner can change this import")
    return imp


def _public(imp: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in imp.items() if k != "user_id"}


# ---- endpoints ----------------------------------------------------------------
@router.get("", response_model=TrailsOut)
def list_trails(
    user: User,
    conn: Conn,
    user_ids: Optional[str] = Query(None, description="Comma-separated user ids (default: me + friends)"),
    bbox: Optional[str] = Query(None, description="minLat,minLng,maxLat,maxLng"),
    max_points: int = Query(1500, ge=10, le=20000, description="Per-trail sampling budget (visits always kept)"),
    lat: Optional[float] = Query(None, ge=-90, le=90, description="Viewer position (reveals friends' points nearby)"),
    lng: Optional[float] = Query(None, ge=-180, le=180),
) -> Dict[str, Any]:
    if (lat is None) != (lng is None):
        raise HTTPException(400, "Send both lat and lng, or neither")
    position = (lat, lng) if lat is not None and lng is not None else None
    trails = service.list_trails(conn, user["id"], _parse_user_ids(user_ids), _parse_bbox(bbox),
                                 max_points, position)
    return {"trails": trails}


@router.get("/imports", response_model=ImportsOut)
def my_imports(user: User, conn: Conn) -> Dict[str, Any]:
    return {"imports": service.list_user_imports(conn, user["id"])}


@router.post("/import", response_model=ImportCreatedOut, status_code=status.HTTP_201_CREATED)
def create_import(body: ImportIn, user: User, conn: Conn) -> Dict[str, Any]:
    try:
        if body.points is not None:
            result = parsers.from_points((p.model_dump() for p in body.points), body.source)
        else:
            result = parsers.parse(body.data, body.date_from, body.date_to)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    with transaction(conn):
        imp_id = service.create_import(
            conn, user["id"], result["points"],
            source=result["format"], title=body.title, visibility=body.visibility,
        )
    return {"import": _public(service.get_import(conn, imp_id)), "stats": result["stats"]}


@router.patch("/imports/{import_id}", response_model=ImportOut)
def update_import(import_id: str, body: ImportPatchIn, user: User, conn: Conn) -> Dict[str, Any]:
    _owned_import(conn, import_id, user)
    with transaction(conn):
        service.update_import(conn, import_id, body.model_dump(exclude_none=True))
    return {"import": _public(service.get_import(conn, import_id))}


@router.delete("/imports/{import_id}")
def delete_import(import_id: str, user: User, conn: Conn) -> Dict[str, bool]:
    _owned_import(conn, import_id, user)
    with transaction(conn):
        service.delete_import(conn, import_id)
    return {"ok": True}


@router.get("/nearby-memories", response_model=MemoriesOut)
def nearby_memories(
    user: User,
    conn: Conn,
    lat: float = Query(..., ge=-90, le=90),
    lng: float = Query(..., ge=-180, le=180),
    radius_m: float = Query(1500, gt=0, le=50000),
) -> Dict[str, Any]:
    return {"memories": service.nearby_memories(conn, user["id"], lat, lng, radius_m)}
