"""discover feature: request / response models (docs/API.md "discover").

Response models document the exact API shapes in OpenAPI and guard against
accidental extra/missing fields. Request models do the input validation.
"""
from typing import List, Literal, Optional, get_args

from pydantic import BaseModel, Field, field_validator, model_validator

from ...core.schemas import Lat, Lng, Role, UserPublic

# A shop's category (merchants) and a place's: places may also be a temporary event.
Category = Literal["food", "cafe", "nature", "culture", "shop", "nightlife", "stay", "other"]
PlaceCategory = Literal["food", "cafe", "nature", "culture", "shop", "nightlife", "stay", "other", "event"]
CATEGORIES = get_args(PlaceCategory)
EVENT = "event"
MAX_EVENT_DAYS = 7  # an event stays on the map 1 (default) to 7 days
ReviewRoleFilter = Literal["all", "local", "traveler"]

MAX_TAGS = 10
MAX_TAG_LEN = 24


# ---- responses -------------------------------------------------------------
class MerchantRef(BaseModel):
    id: str
    name: str
    category: str


class ReviewSummary(BaseModel):
    count: int
    avg_rating: Optional[float] = None
    local_count: int
    local_avg: Optional[float] = None
    traveler_count: int
    traveler_avg: Optional[float] = None


class Place(BaseModel):
    """A locked hidden gem (locked=True) has name/description/merchant = null, tags = [],
    and lat/lng = the centre of an approx_radius_m circle containing the real spot."""

    id: str
    name: Optional[str] = None
    category: PlaceCategory
    description: Optional[str] = None
    lat: float
    lng: float
    area_label: str
    hidden_gem: bool
    tags: List[str]
    photo_url: Optional[str] = None
    merchant: Optional[MerchantRef] = None
    added_by: Optional[UserPublic] = None  # local spot: who added it (merchant is then null)
    verified: bool  # false = a local spot no local has reviewed yet (a traveler tip)
    distance_m: Optional[int] = None
    locked: bool
    approx_radius_m: Optional[int] = None
    review_summary: ReviewSummary
    expires_at: Optional[str] = None  # events only: gone from the map after this moment
    created_at: str


class Merchant(BaseModel):
    id: str
    owner_user_id: str
    name: str
    category: str
    description: str
    lat: float
    lng: float
    address: str
    area_label: str
    place_count: int


class Review(BaseModel):
    id: str
    place_id: str
    user: UserPublic
    rating: int
    body: str
    author_role: Role
    created_at: str
    edited_at: Optional[str] = None  # set when the author changed it (PATCH)


class PlacesOut(BaseModel):
    places: List[Place]


class Area(BaseModel):
    """Places per area for the map's area markers; lat/lng = mean of their public positions."""

    label: Optional[str] = None  # a known area (core/areas.py); null for a cell outside them
    lat: float
    lng: float
    count: int


class AreasOut(BaseModel):
    areas: List[Area]


class PlaceDetailOut(BaseModel):
    place: Place
    merchant: Optional[Merchant] = None  # null when the place is a locked hidden gem
    # Role the authenticated viewer would review this place with (relative to the
    # place's location); null for anonymous requests.
    viewer_role: Optional[Role] = None
    # The viewer's own review of this place (one per person), so the client offers
    # "Edit your review" instead of a second one; null when none, anonymous or locked.
    my_review: Optional[Review] = None


class PlaceOut(BaseModel):
    place: Place


class ReviewsOut(BaseModel):
    reviews: List[Review]


class ReviewOut(BaseModel):
    review: Review


class LocalSpotOut(BaseModel):
    place: Place
    review: Review


class MerchantPlacesOut(BaseModel):
    merchant: Merchant
    places: List[Place]


class MerchantOut(BaseModel):
    merchant: Merchant


# ---- requests --------------------------------------------------------------
def _strip_required(value: str) -> str:
    text = value.strip()
    if not text:
        raise ValueError("must not be blank")
    return text


def _clean_tags(tags: List[str]) -> List[str]:
    """Strip, drop blanks, de-duplicate (order kept), enforce limits."""
    seen, out = set(), []
    for tag in tags:
        text = tag.strip()
        if not text or text in seen:
            continue
        if len(text) > MAX_TAG_LEN:
            raise ValueError(f"each tag must be at most {MAX_TAG_LEN} characters")
        seen.add(text)
        out.append(text)
    if len(out) > MAX_TAGS:
        raise ValueError(f"at most {MAX_TAGS} tags")
    return out


class MerchantJoinIn(BaseModel):
    """POST /merchant/join: a shop code from the Stratum team plus the shop's own profile."""

    code: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=80)
    category: Category
    description: str = Field("", max_length=500)
    lat: Lat
    lng: Lng

    @field_validator("code", "name")
    @classmethod
    def _strip_required_text(cls, value: str) -> str:
        return _strip_required(value)

    @field_validator("description")
    @classmethod
    def _strip_description(cls, value: str) -> str:
        return value.strip()


class ReviewIn(BaseModel):
    """lat/lng are optional and IGNORED: author_role depends on the place's location,
    not the reviewer's. They are still accepted (and range-checked) so older clients
    that send them keep working."""

    rating: int = Field(..., ge=1, le=5)
    body: str = Field("", max_length=1000)  # optional: a rating alone is a review
    lat: Optional[Lat] = None
    lng: Optional[Lng] = None

    @field_validator("body")
    @classmethod
    def _strip_body(cls, value: str) -> str:
        return value.strip()


class ReviewPatch(BaseModel):
    """Edit your own review: any of rating / body (body may become "")."""

    rating: Optional[int] = Field(None, ge=1, le=5)
    body: Optional[str] = Field(None, max_length=1000)

    @field_validator("body")
    @classmethod
    def _strip_body(cls, value: Optional[str]) -> Optional[str]:
        return value.strip() if value is not None else None


class _NewPlace(BaseModel):
    """Fields every new place has, whether a local or a merchant adds it. An event also
    has duration_days (1 by default): how long it stays on the map from now."""

    name: str = Field(..., min_length=1, max_length=80)
    category: PlaceCategory
    lat: Lat
    lng: Lng
    duration_days: Optional[int] = Field(None, ge=1, le=MAX_EVENT_DAYS)

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str) -> str:
        return _strip_required(value)

    @model_validator(mode="after")
    def _event_duration(self) -> "_NewPlace":
        if self.category == EVENT and self.duration_days is None:
            self.duration_days = 1
        elif self.category != EVENT and self.duration_days is not None:
            raise ValueError("duration_days is only for events")
        return self


class SpotPhotoIn(BaseModel):
    # base64 of a JPEG / PNG / WebP (or a data: URL); checked in photos.decode.
    data: str = Field(..., min_length=1, max_length=8 * 1024 * 1024)


class LocalSpotIn(_NewPlace):
    """POST /places: a member adds a spot together with their first recommendation. The
    recommendation is the spot's only text (it becomes the first review); the place's
    description stays empty. here_lat / here_lng is where the user is now (50 m rule)."""

    here_lat: Lat
    here_lng: Lng
    rating: int = Field(..., ge=1, le=5)
    review: str = Field(..., min_length=1, max_length=1000)
    photo: Optional["SpotPhotoIn"] = None  # one still image (photos.decode checks it)

    @field_validator("review")
    @classmethod
    def _strip_review(cls, value: str) -> str:
        return _strip_required(value)


class _PlacePatch(BaseModel):
    """Fields both a local spot's and a shop's place PATCH may change (explicit nulls
    rejected in the router)."""

    name: Optional[str] = Field(None, min_length=1, max_length=80)
    category: Optional[PlaceCategory] = None
    description: Optional[str] = Field(None, min_length=1, max_length=2000)
    lat: Optional[Lat] = None
    lng: Optional[Lng] = None
    duration_days: Optional[int] = Field(None, ge=1, le=MAX_EVENT_DAYS)  # events: on the map this long from now

    @field_validator("name", "description")
    @classmethod
    def _strip_text(cls, value: Optional[str]) -> Optional[str]:
        return None if value is None else _strip_required(value)


class LocalSpotPatch(_PlacePatch):
    """PATCH /places/{id}: partial edit of your own local spot. Moving it (lat / lng) needs
    here_lat / here_lng, where the user is now (50 m rule); without a move they are ignored."""

    here_lat: Optional[Lat] = None
    here_lng: Optional[Lng] = None

    @model_validator(mode="after")
    def _here_for_a_move(self) -> "LocalSpotPatch":
        moving = self.lat is not None or self.lng is not None
        if moving and (self.here_lat is None or self.here_lng is None):
            raise ValueError("here_lat and here_lng (where you are now) are required to move a spot")
        return self


class PlaceIn(_NewPlace):
    """POST /merchant/places. No hidden_gem: the daily ranking alone decides which places are
    hidden gems (ARCHITECTURE §1 "Hidden gems & stamps"); one sent by an older client is ignored."""

    description: str = Field(..., min_length=1, max_length=2000)  # the shop's insider tip
    tags: List[str] = Field(default_factory=list)

    @field_validator("description")
    @classmethod
    def _strip_description(cls, value: str) -> str:
        return _strip_required(value)

    @field_validator("tags")
    @classmethod
    def _tags(cls, value: List[str]) -> List[str]:
        return _clean_tags(value)


class PlacePatch(_PlacePatch):
    """Partial update: only fields present in the JSON body are changed.

    Explicit nulls are rejected in the router (every column is NOT NULL). hidden_gem is
    not a field (see PlaceIn): one sent by an older client is ignored.
    """

    tags: Optional[List[str]] = None

    @field_validator("tags")
    @classmethod
    def _tags(cls, value: Optional[List[str]]) -> Optional[List[str]]:
        return None if value is None else _clean_tags(value)
