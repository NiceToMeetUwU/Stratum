"""footprints feature: request/response models (validation + OpenAPI docs).

Shapes follow docs/API.md exactly; change the doc first if you change these.
"""
from datetime import date
from typing import Any, Dict, List, Literal, Optional, Union

from pydantic import BaseModel, Field, field_validator, model_validator

from ...core.schemas import UserPublic
from .parsers import parse_client_time

Visibility = Literal["friends", "private"]
Source = Literal["google_semantic", "google_records", "google_device", "google_ios", "gpx", "seed", "manual"]
FileFormat = Literal["google_semantic", "google_records", "google_device", "google_ios", "gpx"]
PLACE_NAME_MAX = 200
TITLE_MAX = 80


def _strip_or_none(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    text = " ".join(value.split())
    return text or None


# ---- objects -------------------------------------------------------------------
class FootprintImport(BaseModel):
    id: str
    user: UserPublic
    title: str
    source: Source
    started_at: Optional[str] = None
    ended_at: Optional[str] = None
    point_count: int
    visit_count: int
    visibility: Visibility
    created_at: str
    # Approximate UTC offset (hours) at the trip: round(mean longitude / 15).
    # Format started_at / ended_at with it to show the trip's local dates.
    utc_offset_hours: int = 0


class TrailPoint(BaseModel):
    lat: float
    lng: float
    t: str
    kind: Literal["visit", "path"]
    place_name: Optional[str] = None


class TrailHint(BaseModel):
    """Where a friend's withheld points are, roughly: their mean rounded to HINT_GRID_DEG."""
    lat: float
    lng: float
    area_label: str


class Trail(FootprintImport):
    points: List[TrailPoint]
    # Friends' points inside bbox withheld because they are farther than
    # FRIEND_TRAIL_REVEAL_RADIUS_M from the viewer (always 0 / None for own trails).
    hidden_point_count: int = 0
    hint: Optional[TrailHint] = None


class ImportStats(BaseModel):
    detected_format: str
    points: int
    visits: int
    paths: int
    skipped: int


class Memory(BaseModel):
    user: UserPublic
    import_id: str
    import_title: str
    place_name: Optional[str] = None
    lat: float
    lng: float
    recorded_at: str
    distance_m: int


# ---- requests --------------------------------------------------------------------
class PointIn(BaseModel):
    """One point of a trip the client picked on the device (points mode)."""
    lat: float = Field(..., ge=-90, le=90, allow_inf_nan=False)
    lng: float = Field(..., ge=-180, le=180, allow_inf_nan=False)
    t: str = Field(..., max_length=40)
    kind: Literal["visit", "path"]
    place_name: Optional[str] = Field(None, max_length=PLACE_NAME_MAX)

    @field_validator("t")
    @classmethod
    def _time_with_offset(cls, value: str) -> str:
        if parse_client_time(value) is None:
            raise ValueError("t must be an ISO 8601 time with an offset or Z")
        return value

    @model_validator(mode="after")
    def _not_null_island(self) -> "PointIn":
        if self.lat == 0 and self.lng == 0:
            raise ValueError("lat and lng must not both be 0")
        return self


class ImportIn(BaseModel):
    # Preferred: the raw file text (JSON or GPX) as one string; the web client
    # sends this so big exports are never re-parsed / re-serialised in the browser.
    # Already-parsed JSON (object or top-level array) is still accepted.
    # str is listed first: a large string is validated as-is, without copying.
    data: Optional[Union[str, Dict[str, Any], List[Any]]] = None
    # Points mode: one trip picked on the device (docs/design/trip-import.md).
    # Exactly one of data / points; source (the file's format) is required with points.
    points: Optional[List[PointIn]] = Field(None, min_length=1)
    source: Optional[FileFormat] = None
    filename: Optional[str] = Field(None, max_length=255)
    title: Optional[str] = Field(None, max_length=TITLE_MAX)
    visibility: Visibility = "friends"
    # Optional inclusive local-date range ('YYYY-MM-DD'): import one trip out of
    # a whole multi-year timeline instead of sharing everything.
    date_from: Optional[date] = None
    date_to: Optional[date] = None

    @field_validator("title")
    @classmethod
    def _strip_title(cls, value: Optional[str]) -> Optional[str]:
        return _strip_or_none(value)  # blank -> None -> server picks a date-based title

    @model_validator(mode="after")
    def _one_mode(self) -> "ImportIn":
        if (self.data is None) == (self.points is None):
            raise ValueError("send exactly one of data or points")
        if self.points is not None:
            if self.source is None:
                raise ValueError("source is required with points")
            if self.date_from is not None or self.date_to is not None:
                raise ValueError("date_from / date_to are only allowed with data")
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("date_from must not be after date_to")
        return self


class ImportPatchIn(BaseModel):
    title: Optional[str] = Field(None, max_length=TITLE_MAX)
    visibility: Optional[Visibility] = None

    @field_validator("title")
    @classmethod
    def _title_not_blank(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        text = _strip_or_none(value)
        if text is None:
            raise ValueError("title must not be blank")
        return text


# ---- responses -------------------------------------------------------------------
class TrailsOut(BaseModel):
    trails: List[Trail]


class ImportsOut(BaseModel):
    imports: List[FootprintImport]


class ImportOut(BaseModel):
    model_config = {"populate_by_name": True}
    import_: FootprintImport = Field(..., alias="import")


class ImportCreatedOut(ImportOut):
    stats: ImportStats


class MemoriesOut(BaseModel):
    memories: List[Memory]
