"""capsules feature: request/response models (shapes follow docs/API.md "capsules")."""
from typing import Annotated, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ...core.ids import parse_iso, to_iso
from ...core.schemas import UserPublic

# Allowed reactions, in display order (docs/API.md).
HEART = "\u2764\ufe0f"  # red heart + emoji variation selector
ALLOWED_EMOJI = (HEART, "🥹", "😂", "🙌", "🌸")
Emoji = Literal["❤️", "🥹", "😂", "🙌", "🌸"]
Visibility = Literal["friends", "private", "public"]
Relation = Literal["mine", "friend", "stranger"]
LockReason = Literal["too_far", "not_yet"]

TITLE_MAX = 80
BODY_MAX = 2000
COMMENT_MAX = 500
PLACE_LABEL_MAX = 80
RADIUS_MIN, RADIUS_MAX, RADIUS_DEFAULT = 50, 1000, 150

Lat = Annotated[float, Field(ge=-90, le=90)]
Lng = Annotated[float, Field(ge=-180, le=180)]


# ---- requests -------------------------------------------------------------
class _In(BaseModel):
    # Trim surrounding whitespace so "   " fails min_length=1.
    model_config = ConfigDict(str_strip_whitespace=True)


class PhotoIn(BaseModel):
    # base64 of a JPEG / PNG / WebP (or a data: URL); checked in photos.decode.
    data: str = Field(..., min_length=1, max_length=8 * 1024 * 1024)


class CapsuleCreateIn(_In):
    title: str = Field(..., min_length=1, max_length=TITLE_MAX)
    body: str = Field(..., min_length=1, max_length=BODY_MAX)
    lat: Lat
    lng: Lng
    place_label: Optional[str] = Field(None, max_length=PLACE_LABEL_MAX)
    unlock_radius_m: int = Field(RADIUS_DEFAULT, ge=RADIUS_MIN, le=RADIUS_MAX)
    visibility: Visibility = "friends"
    open_at: Optional[str] = None
    photo: Optional[PhotoIn] = None

    @field_validator("open_at")
    @classmethod
    def _normalize_open_at(cls, value: Optional[str]) -> Optional[str]:
        """Accept any ISO8601 date/datetime; store as UTC '...Z'. Empty -> None.

        "Must be in the future" depends on the clock, so the router checks it at
        creation time (against service.utcnow(), which tests can monkeypatch).
        """
        if value is None or value == "":
            return None
        try:
            return to_iso(parse_iso(value))
        except (ValueError, OverflowError):
            raise ValueError("open_at must be an ISO8601 date or datetime") from None


class CommentIn(_In):
    body: str = Field(..., min_length=1, max_length=COMMENT_MAX)
    lat: Lat
    lng: Lng


class ReactionIn(_In):
    emoji: Emoji
    lat: Lat
    lng: Lng

    @field_validator("emoji", mode="before")
    @classmethod
    def _add_heart_variation_selector(cls, value):
        # Some keyboards send a bare U+2764 without the emoji variation selector.
        return HEART if value == "\u2764" else value


# ---- responses --------------------------------------------------------------
class Comment(BaseModel):
    id: str
    user: UserPublic
    body: str
    created_at: str


class CapsuleSummary(BaseModel):
    id: str
    user: UserPublic
    title: str
    place_label: str
    lat: float
    lng: float
    unlock_radius_m: int
    visibility: Visibility
    approx_radius_m: Optional[int]  # set while the real spot is hidden: lat/lng is then a circle centre
    open_at: Optional[str]
    created_at: str
    distance_m: int
    is_unlocked: bool
    lock_reason: Optional[LockReason]
    is_mine: bool
    relation: Relation
    comment_count: int
    reaction_counts: Dict[str, int]
    body: Optional[str]
    has_photo: bool


class CapsuleDetail(CapsuleSummary):
    comments: List[Comment]
    my_reactions: List[str]
    photo_url: Optional[str]  # signed, short-lived; only while unlocked


class CapsuleListOut(BaseModel):
    capsules: List[CapsuleSummary]


class CapsuleOut(BaseModel):
    capsule: CapsuleDetail


class CommentOut(BaseModel):
    comment: Comment


class ReactionsOut(BaseModel):
    reaction_counts: Dict[str, int]
    my_reactions: List[str]
