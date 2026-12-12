"""footprints feature: request/response models (validation + OpenAPI docs).

Shapes follow docs/API.md exactly; change the doc first if you change these.
"""
from datetime import date
from typing import Any, Dict, List, Literal, Optional, Union

from pydantic import BaseModel, Field, field_validator, model_validator

from ...core.schemas import UserPublic

Visibility = Literal["friends", "private"]
Source = Literal["google_semantic", "google_records", "google_device", "google_ios", "gpx", "seed", "manual"]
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


class TrailPoint(BaseModel):
    lat: float
    lng: float
    t: str
    kind: Literal["visit", "path"]
    place_name: Optional[str] = None


class Trail(FootprintImport):
    points: List[TrailPoint]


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
class ImportIn(BaseModel):
    # Parsed Google JSON (object or top-level array) or a GPX / JSON string.
    data: Union[Dict[str, Any], List[Any], str]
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
    def _range_in_order(self) -> "ImportIn":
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
