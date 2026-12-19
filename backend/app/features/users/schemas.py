"""users feature: request / response models (validation + OpenAPI docs), see docs/API.md."""
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field

from ...core.schemas import Lat, Lng, UserMe, UserPublic


# ---- sessions and accounts ---------------------------------------------------------
class DemoLoginIn(BaseModel):
    user_id: str = Field(..., min_length=1)


class SessionOut(BaseModel):
    """The session token itself only travels in the HttpOnly cookie (core.security)."""
    user: UserMe


class LoginIn(BaseModel):
    """The username is checked and normalized by the router (users/usernames.py), so a bad
    one gets a readable 422. The password is taken exactly as sent (never trimmed): any
    length from empty up to 128, which only bounds the hashing work."""
    username: str = Field(..., max_length=200)
    password: str = Field(..., max_length=128)


class SignupIn(LoginIn):
    display_name: Optional[str] = Field(None, max_length=40)  # default: the username as typed
    is_shop_owner: bool = False  # the "I'm a shop owner" box


class AuthConfigOut(BaseModel):
    demo_login: bool
    accounts: bool


class Preset(BaseModel):
    id: str
    label: str
    lat: float
    lng: float


# ---- profile -----------------------------------------------------------------------
class HomeIn(BaseModel):
    lat: Lat
    lng: Lng
    label: Optional[str] = Field(None, max_length=80)


class ProfileIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    display_name: Optional[str] = Field(None, max_length=40)
    avatar: Optional[str] = Field(None, max_length=8)
    color: Optional[str] = Field(None, pattern=r"^#[0-9a-fA-F]{6}$")
    bio: Optional[str] = Field(None, max_length=200)
    home: Optional[HomeIn] = None
    is_shop_owner: Optional[bool] = None


# ---- friends -----------------------------------------------------------------------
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
