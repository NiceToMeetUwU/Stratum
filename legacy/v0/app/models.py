"""
Data models and schemas for Stratum: The invisible community layer.
"""
from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from datetime import datetime

class Coordinate(BaseModel):
    lat: float
    lng: float

class District(BaseModel):
    id: str
    name: str
    japanese_name: str
    description: str
    center: Coordinate
    polygon: List[List[float]] # GeoJSON polygon coordinates [[lat, lng], ...]
    unlock_radius_m: float = 800.0
    active_citizens_count: int = 42
    vibe_tag: str = "Neon Pulse"
    ambient_soundtrack: str = "Tokyo Lofi Rain"

class ZKPresenceToken(BaseModel):
    zk_proof_hash: str
    district_id: str
    district_name: str
    user_handle: str
    is_verified_present: bool
    coordinates: Coordinate
    accuracy_m: float
    issued_at: datetime
    expires_in_seconds: int = 3600

class ChatMessage(BaseModel):
    id: Optional[int] = None
    district_id: str
    user_handle: str
    user_badge: str # "Local resident", "Wanderer", "Neighborhood Keeper"
    original_text: str
    original_lang: str # "ja", "en", "es", "zh", etc.
    translated_text: str
    target_lang: str = "en"
    tag: Optional[str] = None # "queue", "cafe", "rain", "festival", "alert", "general"
    created_at: Optional[str] = None
    upvotes: int = 0
    is_resident_verified: bool = False

class GuidebookStop(BaseModel):
    id: str
    title: str
    japanese_title: str
    lat: float
    lng: float
    category: str # "Food", "Vinyl / Music", "Vintage", "Shrine / Culture", "Cocktails"
    insider_tip: str
    photo_url: str
    crowd_level: str # "Quiet & Secret", "Low Crowd", "Moderate"
    audio_note_title: Optional[str] = None

class Guidebook(BaseModel):
    id: str
    district_id: str
    title: str
    japanese_title: str
    curator_name: str
    curator_role: str
    curator_avatar: str
    curator_bio: str
    summary: str
    cover_image: str
    dispersion_score: int # e.g. 94 (Anti-overtourism score)
    stops_count: int
    unlocked_by_count: int = 128
    tip_amount_yen: int = 300
    stops: List[GuidebookStop] = []

class GuestbookNote(BaseModel):
    id: Optional[int] = None
    district_id: str
    author_handle: str
    author_origin: str # e.g. "Kyoto, Japan", "Stockholm, Sweden", "Brooklyn, NY"
    lat: float
    lng: float
    location_name: str
    memory_text: str
    category: str # "memory", "secret_tip", "historical_echo", "photo_capsule"
    photo_url: Optional[str] = None
    unlock_radius_m: float = 40.0
    created_at: str
    epoch_category: str # "live", "recent", "1_year_ago", "time_travel"
    resonances: int = 0
    is_unlocked: Optional[bool] = False # calculated relative to current user coords
    distance_m: Optional[float] = None # calculated relative to current user coords

class CreateNoteRequest(BaseModel):
    lat: float
    lng: float
    location_name: str
    memory_text: str
    category: str
    photo_url: Optional[str] = None
    unlock_radius_m: float = 40.0
    author_origin: Optional[str] = "Wanderer"
