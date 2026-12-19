"""users feature: HTTP layer. Paths are at the API root (no prefix), see docs/API.md.

Accounts (docs/ARCHITECTURE.md "Authentication"): a username and a password, checked
here against the scrypt hash in users.password_hash; we then issue our own session
token. Demo login only for seed users (no password_hash) and only while
config.demo_login_enabled().

Every write is wrapped in `with transaction(conn):` here; services never commit.
"""
from typing import Annotated, Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse

from ...core import access, config
from ...core.areas import PRESETS, area_label_for
from ...core.db import Connection, conn_dep, transaction
from ...core.schemas import Context, QLat, QLng, UserMe, UserPublic, user_me, user_public
from ...core.security import (
    clear_session_cookie, get_current_user, get_developer_user, request_token, set_session_cookie,
)
from . import passwords, role_service, service
from .schemas import (
    AuthConfigOut, DemoLoginIn, FriendRequestIn, FriendRequestsOut, FriendStatusOut,
    LoginIn, Preset, ProfileIn, SessionOut, SignupIn, UserSearchResult,
)
from .usernames import INVALID_MESSAGE, normalize_username

router = APIRouter(tags=["users"])



@router.get("/health")
def health() -> Dict[str, str]:
    return {"status": "ok", "version": config.APP_VERSION}


# ---- accounts (username + password) -------------------------------------------
WRONG_CREDENTIALS = "Wrong username or password"
USERNAME_TAKEN = "This username is taken"


def _issue_session(request: Request, response: Response, conn: Connection,
                   user: Dict[str, Any]) -> Dict[str, Any]:
    """Start a session for `user` (call inside the request's transaction): sets the cookie
    and returns the response body."""
    set_session_cookie(response, request, service.create_session(conn, user["id"]))
    return {"user": user_me(user)}


@router.get("/auth/config", response_model=AuthConfigOut)
def auth_config() -> Dict[str, bool]:
    return {"demo_login": config.demo_login_enabled(), "accounts": True}


@router.post("/auth/signup", response_model=SessionOut, status_code=201)
def signup(body: SignupIn, request: Request, response: Response, conn: Connection = Depends(conn_dep)) -> Dict[str, Any]:
    username = normalize_username(body.username)
    if username is None:
        raise HTTPException(status_code=422, detail=INVALID_MESSAGE)
    display_name = (body.display_name or "").strip() or body.username.strip()
    password_hash = passwords.hash_password(body.password)  # slow: before the transaction
    with transaction(conn):
        user = service.create_account_user(conn, username, password_hash, display_name[:40],
                                           body.is_shop_owner)
        if user is None:
            raise HTTPException(status_code=409, detail=USERNAME_TAKEN)
        service.befriend_admins(conn, user["id"])  # every new account starts as the admins' friend
        return _issue_session(request, response, conn, user)


@router.post("/auth/login", response_model=SessionOut)
def login(body: LoginIn, request: Request, response: Response, conn: Connection = Depends(conn_dep)) -> Dict[str, Any]:
    """One answer for an unknown username, a wrong password and a demo account (no
    password: those use /auth/demo-login); each costs one scrypt run."""
    username = normalize_username(body.username)
    user = service.get_user_by_username(conn, username) if username else None
    if user is None or not user["password_hash"]:
        passwords.burn_time(body.password)
        raise HTTPException(status_code=401, detail=WRONG_CREDENTIALS)
    if not passwords.verify_password(body.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail=WRONG_CREDENTIALS)
    with transaction(conn):
        return _issue_session(request, response, conn, user)


@router.post("/auth/logout")
def logout(
    request: Request,
    response: Response,
    token: Optional[str] = Depends(request_token),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, bool]:
    """Ends the session (if any) and clears the cookie; always succeeds, so signing
    out also works with an expired cookie."""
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
    with transaction(conn):
        return _issue_session(request, response, conn, user)


@router.get("/me", response_model=UserMe)
def me(user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    return user_me(user)


@router.get("/me/context", response_model=Context)
def me_context(
    lat: QLat,
    lng: QLng,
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
    if "is_shop_owner" in sent:
        if body.is_shop_owner is None:
            raise HTTPException(status_code=422, detail="is_shop_owner must be true or false")
        if not body.is_shop_owner and user["account_type"] == "merchant":
            raise HTTPException(status_code=409, detail="This account is a shop")
        changes["is_shop_owner"] = int(body.is_shop_owner)
    with transaction(conn):
        row = service.update_profile(conn, user["id"], changes)
    return user_me(row)


# ---- friends ---------------------------------------------------------------------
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
    return service.friend_requests(conn, user["id"])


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
    if access.are_friends(conn, me_id, other):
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


@router.get("/presets", response_model=Dict[str, List[Preset]], dependencies=[Depends(get_developer_user)])
def presets() -> Dict[str, Any]:
    """Location simulator presets: a developer tool (403 for other accounts)."""
    return {"presets": PRESETS}


@router.get("/areas/label", dependencies=[Depends(get_current_user)])
def area_label(lat: QLat, lng: QLng) -> Dict[str, str]:
    return {"area_label": area_label_for(lat, lng)}
