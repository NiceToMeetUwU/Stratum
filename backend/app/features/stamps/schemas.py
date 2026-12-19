"""stamps feature: request/response models (shapes follow docs/API.md "stamps")."""
from typing import List, Optional

from pydantic import BaseModel

from ...core.schemas import Lat, Lng


class CheckIn(BaseModel):
    lat: Lat
    lng: Lng


class CollectedStamp(BaseModel):
    place_id: str
    name: str
    category: str
    collected_at: str


class StampArea(BaseModel):
    id: str
    name: str
    lat: float
    lng: float
    radius_m: int
    total: int
    collected_count: int
    complete: bool
    completed_at: Optional[str] = None
    stamps: List[CollectedStamp]


class StampListOut(BaseModel):
    areas: List[StampArea]


class CheckOut(BaseModel):
    collected: List[CollectedStamp]
    area: Optional[StampArea] = None
