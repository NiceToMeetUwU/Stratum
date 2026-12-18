"""users feature: HTTP layer. Paths are at the API root (no prefix), see docs/API.md.

Accounts (docs/ARCHITECTURE.md "Authentication"): Supabase Auth checks email and
password; we then issue our own session token. Demo login only for seed users and
only while config.demo_login_enabled().

Every write is wrapped in `with transaction(conn):` here; services never commit.
"""
import logging
from typing import Annotated, Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field

from ...core import config, supabase_auth
from ...core.areas import PRESETS, area_label_for
from ...core.db import Connection, conn_dep, transaction
from ...core.schemas import Context, UserMe, UserPublic, user_me, user_public
from ...core.security import clear_session_cookie, get_current_user, request_token, set_session_cookie
from . import role_service, service

router = APIRouter(tags=["users"])
log = logging.getLogger("stratum.users")
_bearer = HTTPBearer(auto_error=False)

Lat = Annotated[float, Query(ge=-90, le=90)]
Lng = Annotated[float, Query(ge=-180, le=180)]


# ---- request / response models (for validation + OpenAPI docs) ----------
class DemoLoginIn(BaseModel):
    user_id: str = Field(..., min_length=1)


class SessionOut(BaseModel):
    """The session token itself only travels in the HttpOnly cookie (core.security)."""
    user: UserMe


class _AuthIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)


class LoginIn(_AuthIn):
    email: str = Field(..., min_length=3, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(..., min_length=1, max_length=72)


class SignupIn(LoginIn):
    password: str = Field(..., min_length=8, max_length=72)
    display_name: str = Field(..., min_length=1, max_length=40)


class CallbackIn(BaseModel):
    access_token: str = Field(..., min_length=10, max_length=8192)


class AuthConfigOut(BaseModel):
    demo_login: bool
    accounts: bool


class Preset(BaseModel):
    id: str
    label: str
    lat: float
    lng: float


# ---- endpoints ----------------------------------------------------------
@router.get("/health")
def health() -> Dict[str, str]:
    return {"status": "ok", "version": config.APP_VERSION}


# ---- accounts (Supabase Auth) ------------------------------------------------
NOT_CONFIGURED = "Accounts are not available on this server right now"
AUTH_ERRORS = {
    # supabase_auth code -> (status, message)
    "invalid_credentials": (401, "Wrong email or password"),
    "email_not_confirmed": (403, "Please confirm your email first: check your inbox for the link"),
    "user_exists": (409, "An account with this email already exists. Sign in instead"),
    "weak_password": (422, "Please choose a stronger password (at least 8 characters)"),
    "invalid_email": (422, "Please enter a valid email address"),
    "rate_limited": (429, "Too many attempts. Please wait a moment and try again"),
    "invalid_token": (401, "This sign-in link is invalid or has expired"),
    "not_configured": (503, NOT_CONFIGURED),
    "unavailable": (502, "The account service is not reachable right now. Please try again"),
}


def _auth_http_error(exc: supabase_auth.AuthError) -> HTTPException:
    status_code, detail = AUTH_ERRORS.get(exc.code, AUTH_ERRORS["unavailable"])
    if status_code >= 500:
        log.warning("Supabase Auth failed: %s", exc)
    return HTTPException(status_code=status_code, detail=detail)


def _issue_session(conn: Connection, request: Request, response: Response, user_id: str) -> None:
    with transaction(conn):
        token = service.create_session(conn, user_id)
    set_session_cookie(response, request, token)


def _start_session(conn: Connection, request: Request, response: Response,
                   account: supabase_auth.AuthUser, fallback_name: str = "") -> Dict[str, Any]:
    name = account.display_name or fallback_name or account.email.split("@")[0] or "Traveler"
    with transaction(conn):
        user = service.get_or_create_account_user(conn, account.id, name[:40])
    _issue_session(conn, request, response, user["id"])
    return {"user": user_me(user)}


@router.get("/auth/config", response_model=AuthConfigOut)
def auth_config() -> Dict[str, bool]:
    return {"demo_login": config.demo_login_enabled(), "accounts": supabase_auth.configured()}


@router.post("/auth/signup", response_model=SessionOut, status_code=201,
             responses={202: {"description": "Confirmation mail sent: {\"status\": \"confirm_email\"}"}})
def signup(body: SignupIn, request: Request, response: Response, conn: Connection = Depends(conn_dep)) -> Any:
    try:
        result = supabase_auth.sign_up(body.email, body.password, body.display_name,
                                       redirect_to=str(request.base_url))
    except supabase_auth.AuthError as exc:
        raise _auth_http_error(exc) from None
    if not result.has_session:
        return JSONResponse(status_code=202, content={"status": "confirm_email"})
    return _start_session(conn, request, response, result.user, body.display_name)


@router.post("/auth/login", response_model=SessionOut)
def login(body: LoginIn, request: Request, response: Response, conn: Connection = Depends(conn_dep)) -> Dict[str, Any]:
    try:
        result = supabase_auth.sign_in(body.email, body.password)
    except supabase_auth.AuthError as exc:
        raise _auth_http_error(exc) from None
    return _start_session(conn, request, response, result.user)


@router.post("/auth/callback", response_model=SessionOut)
def auth_callback(body: CallbackIn, request: Request, response: Response,
                  conn: Connection = Depends(conn_dep)) -> Dict[str, Any]:
    try:
        account = supabase_auth.user_for_access_token(body.access_token)
    except supabase_auth.AuthError as exc:
        raise _auth_http_error(exc) from None
    return _start_session(conn, request, response, account)


@router.post("/auth/logout")
def logout(
    request: Request,
    response: Response,
    creds: Optional[HTTPAuthorizationCredentials] = Depends(_bearer),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, bool]:
    """Ends the session (if any) and clears the cookie; always succeeds, so signing
    out also works with an expired cookie."""
    token = request_token(request, creds)
    if token:
        with transaction(conn):
            service.delete_session(conn, token)
    clear_session_cookie(response, request)
    return {"ok": True}


# ---- demo login (development only) ----------------------------------------------
def _require_demo_login() -> None:
    if not config.demo_login_enabled():
        raise HTTPException(status_code=404, detail="Not Found")


@router.get("/auth/demo-accounts", response_model=Dict[str, List[UserPublic]],
            dependencies=[Depends(_require_demo_login)])
def demo_accounts(conn: Connection = Depends(conn_dep)) -> Dict[str, Any]:
    return {"accounts": [user_public(u) for u in service.list_demo_accounts(conn)]}


@router.post("/auth/demo-login", response_model=SessionOut, dependencies=[Depends(_require_demo_login)])
def demo_login(body: DemoLoginIn, request: Request, response: Response,
               conn: Connection = Depends(conn_dep)) -> Dict[str, Any]:
    user = service.get_demo_user(conn, body.user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    _issue_session(conn, request, response, user["id"])
    return {"user": user_me(user)}


@router.get("/me", response_model=UserMe)
def me(user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    return user_me(user)


@router.get("/me/context", response_model=Context)
def me_context(
    lat: Lat,
    lng: Lng,
    user: Dict[str, Any] = Depends(get_current_user),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    return role_service.compute_context(conn, user, lat, lng)


@router.get("/me/friends", response_model=Dict[str, List[UserPublic]])
def me_friends(
    user: Dict[str, Any] = Depends(get_current_user),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    return {"friends": [user_public(f) for f in service.list_friends(conn, user["id"])]}


# ---- profile ---------------------------------------------------------------------
class HomeIn(BaseModel):
    lat: float = Field(..., ge=-90, le=90)
    lng: float = Field(..., ge=-180, le=180)
    label: Optional[str] = Field(None, max_length=80)


class ProfileIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    display_name: Optional[str] = Field(None, max_length=40)
    avatar: Optional[str] = Field(None, max_length=8)
    color: Optional[str] = Field(None, pattern=r"^#[0-9a-fA-F]{6}$")
    bio: Optional[str] = Field(None, max_length=200)
    home: Optional[HomeIn] = None


def _required_text(value: Optional[str], field: str) -> str:
    text = (value or "").strip()
    if not text:
        raise HTTPException(status_code=422, detail=f"{field} must not be empty")
    return text


@router.patch("/me", response_model=UserMe)
def update_me(
    body: ProfileIn,
    user: Dict[str, Any] = Depends(get_current_user),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    sent = body.model_fields_set
    changes: Dict[str, Any] = {}
    if "display_name" in sent:
        changes["display_name"] = _required_text(body.display_name, "Name")
    if "avatar" in sent:
        changes["avatar"] = _required_text(body.avatar, "Avatar")
    if "color" in sent:
        changes["color"] = _required_text(body.color, "Color").lower()
    if "bio" in sent:
        changes["bio"] = (body.bio or "").strip()
    if "home" in sent:
        if body.home is None:
            changes.update(home_label=None, home_lat=None, home_lng=None)
        else:
            label = (body.home.label or "").strip() or area_label_for(body.home.lat, body.home.lng)
            changes.update(home_label=label, home_lat=body.home.lat, home_lng=body.home.lng)
    with transaction(conn):
        row = service.update_profile(conn, user["id"], changes)
    return user_me(row)


# ---- friends ---------------------------------------------------------------------
class UserSearchResult(UserPublic):
    friendship: str


class FriendRequestOut(BaseModel):
    user: UserPublic
    created_at: str


class FriendRequestsOut(BaseModel):
    incoming: List[FriendRequestOut]
    outgoing: List[FriendRequestOut]


class FriendRequestIn(BaseModel):
    user_id: str = Field(..., min_length=1, max_length=64)


class FriendStatusOut(BaseModel):
    status: str


def _requests_out(requests: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
    return {kind: [{"user": user_public(r["user"]), "created_at": r["created_at"]} for r in items]
            for kind, items in requests.items()}


@router.get("/users/search", response_model=Dict[str, List[UserSearchResult]])
def search_users(
    q: Annotated[str, Query(min_length=2, max_length=40)],
    user: Dict[str, Any] = Depends(get_current_user),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    query = q.strip()
    if len(query) < 2:
        raise HTTPException(status_code=422, detail="Type at least 2 characters")
    rows = service.search_users(conn, user["id"], query)
    return {"users": [{**user_public(r), "friendship": r["friendship"]} for r in rows]}


@router.get("/me/friend-requests", response_model=FriendRequestsOut)
def my_friend_requests(
    user: Dict[str, Any] = Depends(get_current_user),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    return _requests_out(service.friend_requests(conn, user["id"]))


@router.post("/me/friend-requests", response_model=FriendStatusOut, status_code=201,
             responses={200: {"description": "Already requested, or they asked you first (now friends)"}})
def send_friend_request(
    body: FriendRequestIn,
    user: Dict[str, Any] = Depends(get_current_user),
    conn: Connection = Depends(conn_dep),
) -> Any:
    me_id, other = user["id"], body.user_id
    if other == me_id:
        raise HTTPException(status_code=422, detail="You can't add yourself as a friend")
    if service.get_user(conn, other) is None:
        raise HTTPException(status_code=404, detail="User not found")
    if service.are_friends(conn, me_id, other):
        raise HTTPException(status_code=409, detail="You are already friends")
    if service.has_request(conn, other, me_id):
        with transaction(conn):
            service.make_friends(conn, me_id, other)
        return JSONResponse(status_code=200, content={"status": "friends"})
    if service.has_request(conn, me_id, other):
        return JSONResponse(status_code=200, content={"status": "requested"})
    with transaction(conn):
        service.add_request(conn, me_id, other)
    return {"status": "requested"}


@router.post("/me/friend-requests/{user_id}/accept", response_model=FriendStatusOut)
def accept_friend_request(
    user_id: str,
    user: Dict[str, Any] = Depends(get_current_user),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, str]:
    if not service.has_request(conn, user_id, user["id"]):
        raise HTTPException(status_code=404, detail="No friend request from this user")
    with transaction(conn):
        service.make_friends(conn, user["id"], user_id)
    return {"status": "friends"}


@router.delete("/me/friend-requests/{user_id}")
def delete_friend_request(
    user_id: str,
    user: Dict[str, Any] = Depends(get_current_user),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, bool]:
    with transaction(conn):
        removed = service.delete_requests_between(conn, user["id"], user_id)
    if not removed:
        raise HTTPException(status_code=404, detail="No friend request with this user")
    return {"ok": True}


@router.delete("/me/friends/{user_id}")
def remove_friend(
    user_id: str,
    user: Dict[str, Any] = Depends(get_current_user),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, bool]:
    with transaction(conn):
        removed = service.remove_friend(conn, user["id"], user_id)
    if not removed:
        raise HTTPException(status_code=404, detail="You are not friends")
    return {"ok": True}


@router.get("/presets", response_model=Dict[str, List[Preset]])
def presets() -> Dict[str, Any]:
    return {"presets": PRESETS}


@router.get("/areas/label")
def area_label(lat: Lat, lng: Lng) -> Dict[str, str]:
    return {"area_label": area_label_for(lat, lng)}
