"""Prototype auth: opaque bearer tokens stored in the `sessions` table.

HTTP:      user: dict = Depends(get_current_user)    # 401 if missing/invalid
           user: dict | None = Depends(get_optional_user)
WebSocket: user_from_token(conn, token)               # None if invalid
"""
import sqlite3
from typing import Any, Dict, Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .db import conn_dep

# auto_error=False so we control the error (always 401) and allow optional auth.
_bearer = HTTPBearer(auto_error=False)


def user_from_token(conn: sqlite3.Connection, token: Optional[str]) -> Optional[Dict[str, Any]]:
    if not token:
        return None
    row = conn.execute(
        "SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token = ?",
        (token,),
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
