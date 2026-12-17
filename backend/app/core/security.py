"""Prototype auth: opaque bearer tokens stored in the `sessions` table.

HTTP:      user: dict = Depends(get_current_user)    # 401 if missing/invalid
           user: dict | None = Depends(get_optional_user)
WebSocket: user_from_token(conn, token)               # None if invalid or expired
"""
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from . import config
from .db import conn_dep
from .ids import to_iso

# auto_error=False so we control the error (always 401) and allow optional auth.
_bearer = HTTPBearer(auto_error=False)


def session_cutoff_iso() -> str:
    """Sessions created before this instant are expired (config.SESSION_TTL_DAYS)."""
    return to_iso(datetime.now(timezone.utc) - timedelta(days=config.SESSION_TTL_DAYS))


def user_from_token(conn: sqlite3.Connection, token: Optional[str]) -> Optional[Dict[str, Any]]:
    if not token:
        return None
    row = conn.execute(
        "SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id"
        " WHERE s.token = ? AND s.created_at >= ?",
        (token, session_cutoff_iso()),
    ).fetchone()
    return dict(row) if row else None


def get_optional_user(
    creds: Optional[HTTPAuthorizationCredentials] = Depends(_bearer),
    conn: sqlite3.Connection = Depends(conn_dep),
) -> Optional[Dict[str, Any]]:
    return user_from_token(conn, creds.credentials if creds else None)


def get_current_user(
    user: Optional[Dict[str, Any]] = Depends(get_optional_user),
) -> Dict[str, Any]:
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user
