"""Sessions: opaque tokens, stored hashed in the `sessions` table (ARCHITECTURE "Authentication").

Browsers get the token as an HttpOnly cookie (SESSION_COOKIE) that page scripts cannot
read; API clients and tests may send it as `Authorization: Bearer <token>` instead.
Only sha256(token) is stored, so a leaked database copy holds no usable tokens.

Cross-site protection for the cookie: SameSite=Lax, plus every unsafe request
(POST/PUT/PATCH/DELETE) authenticated by the cookie must carry the header
`X-Requested-With: stratum`, which another site cannot add without a CORS preflight.
The chat WebSocket accepts the cookie only from our own origin.

HTTP:      user: dict = Depends(get_current_user)    # 401 if missing/invalid
           user: dict = Depends(get_developer_user)  # also 403 unless a developer account
           user: dict | None = Depends(get_optional_user)
           token: str | None = Depends(request_token) # the raw token (logout)
WebSocket: user_from_websocket(conn, websocket)       # None if invalid, expired or cross-site
"""
import hashlib
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional
from urllib.parse import urlparse

from fastapi import Depends, HTTPException, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from starlette.websockets import WebSocket

from . import config
from .db import Connection, conn_dep
from .ids import to_iso

SESSION_COOKIE = "stratum_session"
CSRF_HEADER = "X-Requested-With"
CSRF_VALUE = "stratum"
_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

# auto_error=False so we control the error (always 401) and allow optional auth.
_bearer = HTTPBearer(auto_error=False)


def hash_token(token: str) -> str:
    """What the sessions table stores for a token (hex sha256)."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def session_cutoff_iso() -> str:
    """Sessions created before this instant are expired (config.SESSION_TTL_DAYS)."""
    return to_iso(datetime.now(timezone.utc) - timedelta(days=config.SESSION_TTL_DAYS))


def user_from_token(conn: Connection, token: Optional[str]) -> Optional[Dict[str, Any]]:
    """The account of a live session, or None. A seed user's session (demo login, no
    password_hash) only counts while demo login is on: switching it off ends them all."""
    if not token:
        return None
    row = conn.execute(
        "SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id"
        " WHERE s.token = ? AND s.created_at >= ?",
        (hash_token(token), session_cutoff_iso()),
    ).fetchone()
    if row is None or (row["password_hash"] is None and not config.demo_login_enabled()):
        return None
    return dict(row)


# ---- cookie ---------------------------------------------------------------------
def set_session_cookie(response: Response, request: Request, token: str) -> None:
    response.set_cookie(
        SESSION_COOKIE, token,
        max_age=config.SESSION_TTL_DAYS * 24 * 3600,
        httponly=True,
        secure=request.url.scheme == "https",  # Render terminates TLS; uvicorn trusts its proxy headers
        samesite="lax",
        path="/",
    )


def clear_session_cookie(response: Response, request: Request) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True,
                           secure=request.url.scheme == "https", samesite="lax")


def request_token(
    request: Request,
    creds: Optional[HTTPAuthorizationCredentials] = Depends(_bearer),
) -> Optional[str]:
    """The session token of a request: the Bearer header if sent, else the cookie.

    A cookie-authenticated unsafe request without the CSRF header is refused (403):
    only our own frontend sets that header.
    """
    if creds is not None:
        return creds.credentials
    token = request.cookies.get(SESSION_COOKIE)
    if token and request.method not in _SAFE_METHODS and request.headers.get(CSRF_HEADER) != CSRF_VALUE:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail="Missing X-Requested-With header")
    return token


def get_optional_user(
    token: Optional[str] = Depends(request_token),
    conn: Connection = Depends(conn_dep),
) -> Optional[Dict[str, Any]]:
    return user_from_token(conn, token)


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


DEVELOPER_ONLY = "Developer tools are only available to developer accounts"


def get_developer_user(
    user: Dict[str, Any] = Depends(get_current_user),
) -> Dict[str, Any]:
    """The signed-in account if it is a developer account (ARCHITECTURE §4 "Developer
    accounts"); 401 when signed out, 403 for everyone else."""
    if not user.get("is_developer"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=DEVELOPER_ONLY)
    return user


# ---- WebSocket ------------------------------------------------------------------
def same_origin(websocket: WebSocket) -> bool:
    """Browsers always send Origin on WebSocket handshakes; it must be our own host,
    or another site could open a socket that carries our cookie. Clients without an
    Origin (scripts, tests) are allowed: they have no ambient cookie to abuse."""
    origin = websocket.headers.get("origin")
    if origin is None:
        return True
    return urlparse(origin).netloc == websocket.headers.get("host")


def user_from_websocket(conn: Connection, websocket: WebSocket) -> Optional[Dict[str, Any]]:
    if not same_origin(websocket):
        return None
    return user_from_token(conn, websocket.cookies.get(SESSION_COOKIE))
