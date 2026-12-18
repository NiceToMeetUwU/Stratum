"""users feature: request / response models (validation + OpenAPI docs), see docs/API.md."""
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field

from ...core.schemas import UserMe, UserPublic


# ---- sessions and accounts ---------------------------------------------------------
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


# ---- profile -----------------------------------------------------------------------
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
