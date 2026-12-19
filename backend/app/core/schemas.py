"""Shared pydantic models + helpers that turn DB rows into API objects.

Features embed users as `"user": user_public(row)` (a plain dict). When a query
joins the users table with a column prefix, use user_columns() in the SELECT and
pass the same prefix to user_public(row, prefix="u_").
"""
from typing import Annotated, Any, Dict, Literal, Mapping, Optional

from fastapi import Query
from pydantic import BaseModel, Field

AccountType = Literal["member", "merchant"]
Role = Literal["local", "traveler", "merchant"]
RoleReason = Literal["home", "frequent", "away", "merchant", "curator"]

# Coordinates, validated the same way everywhere: Lat / Lng for body fields, QLat / QLng
# for query parameters, OptQLat / OptQLng for optional ones (give them `= None`).
Lat = Annotated[float, Field(ge=-90, le=90)]
Lng = Annotated[float, Field(ge=-180, le=180)]
QLat = Annotated[float, Query(ge=-90, le=90)]
QLng = Annotated[float, Query(ge=-180, le=180)]
OptQLat = Annotated[Optional[float], Query(ge=-90, le=90)]
OptQLng = Annotated[Optional[float], Query(ge=-180, le=180)]

_PUBLIC_FIELDS = ("id", "display_name", "avatar", "color", "account_type")
_ME_EXTRA_FIELDS = ("home_label", "home_lat", "home_lng", "bio")


class UserPublic(BaseModel):
    id: str
    display_name: str
    avatar: str
    color: str
    account_type: AccountType


class UserMe(UserPublic):
    home_label: Optional[str] = None
    home_lat: Optional[float] = None
    home_lng: Optional[float] = None
    bio: str = ""
    is_shop_owner: bool = False
    # Developer account (ARCHITECTURE §4 "Developer accounts"): gets the development tools.
    is_developer: bool = False
    is_curator: bool = False


class Context(BaseModel):
    role: Role
    reason: RoleReason
    area_label: str
    distance_from_home_m: Optional[int] = None  # null for merchants / users without home
    home_label: Optional[str] = None


def user_columns(alias: str = "u", prefix: str = "u_") -> str:
    """SQL select-list fragment for UserPublic fields, e.g. 'u.id AS u_id, ...'."""
    return ", ".join(f"{alias}.{f} AS {prefix}{f}" for f in _PUBLIC_FIELDS)


def user_public(row: Mapping[str, Any], prefix: str = "") -> Dict[str, Any]:
    return {f: row[prefix + f] for f in _PUBLIC_FIELDS}


def user_me(row: Mapping[str, Any]) -> Dict[str, Any]:
    data = user_public(row)
    data.update({f: row[f] for f in _ME_EXTRA_FIELDS})
    # "I'm a shop owner" (users.is_shop_owner, 0/1); a merchant always is one.
    data["is_shop_owner"] = bool(row["is_shop_owner"]) or row["account_type"] == "merchant"
    data["is_developer"] = bool(row["is_developer"])
    data["is_curator"] = bool(row.get("is_curator"))
    return data
