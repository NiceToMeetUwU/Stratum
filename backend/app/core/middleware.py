"""ASGI middleware shared by the whole app."""
import json
from typing import Any, Awaitable, Callable, Dict, List, Mapping, Optional, Tuple

from fastapi import HTTPException
from fastapi.concurrency import run_in_threadpool
from starlette.requests import Request

from .db import get_conn
from .security import SESSION_COOKIE, user_from_token

Scope = Dict[str, Any]
Message = Dict[str, Any]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]
RouteKey = Tuple[str, str]  # (method, path), e.g. ("POST", "/api/v1/footprints/import")
AllowLarge = Callable[[Scope], Awaitable[bool]]

NOT_AUTHENTICATED = "Not authenticated"  # same detail as security.get_current_user


def _too_large_detail(max_bytes: int) -> str:
    if max_bytes >= 1024 * 1024:
        limit = f"{max_bytes // (1024 * 1024)} MB"
    elif max_bytes >= 1024:
        limit = f"{max_bytes // 1024} KB"
    else:
        limit = f"{max_bytes} bytes"
    return f"Request body is too large (limit {limit})."


class BodyRejected(HTTPException):
    """Raised from the wrapped `receive` once a streamed body passes its limit.

    It is an HTTPException on purpose: FastAPI turns any *other* exception raised
    while reading the body into a generic 400, but re-raises HTTPExceptions, so
    the client gets the proper status whichever layer happens to be reading.
    """

    def headers_list(self) -> List[Tuple[bytes, bytes]]:
        return [(k.lower().encode(), v.encode()) for k, v in (self.headers or {}).items()]


class BodyTooLarge(BodyRejected):
    def __init__(self, max_bytes: int) -> None:
        super().__init__(status_code=413, detail=_too_large_detail(max_bytes))


class BodyNeedsSession(BodyRejected):
    """A body above the default limit, sent to a route that allows more only to a
    signed-in user, without a live session: 401, as the route itself would answer."""

    def __init__(self) -> None:
        super().__init__(status_code=401, detail=NOT_AUTHENTICATED,
                         headers={"WWW-Authenticate": "Bearer"})


class BodySizeLimitMiddleware:
    """Reject HTTP request bodies larger than their limit before FastAPI parses them.

    FastAPI reads and parses a JSON body before it runs dependencies such as
    `get_current_user`, so this limit is what an anonymous client can make the server
    hold in memory. `max_bytes` applies to every request. `route_limits` raises it
    for (method, path) pairs; a path segment "*" matches any one segment (e.g.
    "/api/v1/chat/popups/*/messages"), and an exact path wins over a pattern. When `allow_large` is given, a raised limit only
    applies once `allow_large(scope)` returns True (e.g. the request has a live
    session). Otherwise a body above `max_bytes` gets 401.

    Checks Content-Length up front, and also counts streamed (chunked) bodies,
    so an oversized upload is cut off before it is read into memory.
    """

    def __init__(
        self,
        app: Callable,
        max_bytes: int,
        route_limits: Optional[Mapping[RouteKey, int]] = None,
        allow_large: Optional[AllowLarge] = None,
    ) -> None:
        self.app = app
        self.max_bytes = max_bytes
        self.route_limits = {k: v for k, v in (route_limits or {}).items() if "*" not in k[1].split("/")}
        self.route_patterns = [(method, path.split("/"), v) for (method, path), v in (route_limits or {}).items()
                               if "*" in path.split("/")]
        self.allow_large = allow_large

    def _raised_limit(self, method: str, path: str) -> Optional[int]:
        exact = self.route_limits.get((method, path))
        if exact is not None:
            return exact
        parts = path.split("/")
        for p_method, p_parts, limit in self.route_patterns:
            if p_method == method and len(p_parts) == len(parts) and all(
                    want == "*" and got != "" or want == got for want, got in zip(p_parts, parts)):
                return limit
        return None

    async def _limit_for(self, scope: Scope) -> Tuple[int, bool]:
        """(limit, needs_session): needs_session means a body above `limit` would have
        been allowed with a live session, so it gets 401 instead of 413."""
        raised = self._raised_limit(scope.get("method", ""), scope.get("path", ""))
        if raised is None or raised <= self.max_bytes:
            return self.max_bytes, False
        if self.allow_large is None or await self.allow_large(scope):
            return raised, False
        return self.max_bytes, True

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit, needs_session = await self._limit_for(scope)

        def rejection() -> BodyRejected:
            return BodyNeedsSession() if needs_session else BodyTooLarge(limit)

        for name, value in scope.get("headers", []):
            if name == b"content-length":
                try:
                    too_big = int(value) > limit
                except ValueError:
                    too_big = False
                if too_big:
                    await self._reject(send, rejection())
                    return

        received = 0
        response_started = False

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    raise rejection()
            return message

        async def tracking_send(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracking_send)
        except BodyRejected as exc:
            # Only reached if no inner layer turned it into a response already.
            if not response_started:
                await self._reject(send, exc)

    @staticmethod
    async def _reject(send: Send, exc: BodyRejected) -> None:
        body = json.dumps({"detail": exc.detail}).encode()
        await send({
            "type": "http.response.start",
            "status": exc.status_code,
            "headers": [(b"content-type", b"application/json"),
                        (b"content-length", str(len(body)).encode())] + exc.headers_list(),
        })
        await send({"type": "http.response.body", "body": body})


# ---- allow_large for the app: a live session ------------------------------------------
def _scope_token(scope: Scope) -> Optional[str]:
    """The session token as security.request_token reads it: Bearer header, else cookie.
    (The CSRF header check stays with the route, which refuses such a request anyway.)"""
    request = Request(scope)  # reads headers only, never the body
    scheme, _, credentials = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() == "bearer" and credentials.strip():
        return credentials.strip()
    return request.cookies.get(SESSION_COOKIE) or None


def _token_user(token: str) -> Optional[Dict[str, Any]]:
    conn = get_conn()
    try:
        return user_from_token(conn, token)
    finally:
        conn.close()


def _token_is_live(token: str) -> bool:
    return _token_user(token) is not None


async def has_live_session(scope: Scope) -> bool:
    """True when the request carries the token of a live session (one DB lookup)."""
    token = _scope_token(scope)
    if token is None:
        return False
    return await run_in_threadpool(_token_is_live, token)


async def has_developer_session(scope: Scope) -> bool:
    """True when the request carries the token of a live developer account's session
    (ARCHITECTURE §4 "Developer accounts"). One DB lookup."""
    token = _scope_token(scope)
    if token is None:
        return False
    user = await run_in_threadpool(_token_user, token)
    return bool(user and user.get("is_developer"))
