"""discover feature: HTTP layer (docs/API.md "discover").

Serves /places, /merchants and /merchant (no router prefix). Auth, permission
checks and input validation live here; SQL and logic live in service.py.
Every write runs inside `with transaction(conn):` (services never commit).

Hidden gems are gated by the viewer's position (unlock on site, docs/API.md):
the public read endpoints take optional lat/lng and an optional token and pass
the viewer's position and own merchant id to the service.
"""
import hmac
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from ...core import config
from ...core.access import require_found, require_owner
from ...core.db import Connection, conn_dep, transaction
from ...core.security import get_current_user, get_optional_user
from ..users import role_service
from . import service
from .schemas import (
    LocalSpotIn,
    LocalSpotPatch,
    LocalSpotOut,
    MerchantJoinIn,
    MerchantOut,
    MerchantPlacesOut,
    PlaceDetailOut,
    PlaceIn,
    PlaceOut,
    PlacePatch,
    PlacesOut,
    ReviewIn,
    ReviewOut,
    ReviewRoleFilter,
    ReviewsOut,
)

router = APIRouter(tags=["discover"])

MAX_RADIUS_M = 50_000

OptLat = Query(None, ge=-90, le=90)
OptLng = Query(None, ge=-180, le=180)

LOCKED_GEM_DETAIL = (
    f"This hidden gem is still locked: get within {config.HIDDEN_GEM_REVEAL_RADIUS_M} m to reveal it"
)


# ---- helpers -----------------------------------------------------------------
def _check_latlng_pair(lat: Optional[float], lng: Optional[float]) -> None:
    if (lat is None) != (lng is None):
        raise HTTPException(status_code=400, detail="lat and lng must be given together")


def _parse_category(category: Optional[str]) -> Optional[str]:
    """'' means 'no filter'; anything else must be a known category (422)."""
    if not category:
        return None
    if category not in service.CATEGORIES:
        raise HTTPException(
            status_code=422,
            detail=f"Unknown category '{category}'. Expected one of: {', '.join(service.CATEGORIES)}",
        )
    return category


def _viewer_merchant_id(conn: Connection, user: Optional[Dict[str, Any]]) -> Optional[str]:
    """The merchant the (optional) viewer owns, so they always see their own places."""
    if user is None or user["account_type"] != "merchant":
        return None
    merchant = service.get_merchant_by_owner(conn, user["id"])
    return merchant["id"] if merchant else None


class _Viewer:
    """Who is looking: the merchant they own (always sees its places) and the gems
    they unlocked before (permanent unlocks, ARCHITECTURE §1). Anonymous: neither."""

    def __init__(self, conn: Connection, user: Optional[Dict[str, Any]]) -> None:
        self.user = user
        self.merchant_id = _viewer_merchant_id(conn, user)
        self.unlocked = service.unlocked_place_ids(conn, user["id"]) if user else frozenset()

    def remember(self, conn: Connection, places: List[Dict[str, Any]]) -> None:
        """Store the gems these places show revealed for the first time (signed-in only)."""
        if self.user is None:
            return
        new = service.newly_unlocked(places, self.unlocked, self.merchant_id)
        if new:
            with transaction(conn):
                service.record_unlocks(conn, self.user["id"], new)


def _require_place(conn: Connection, place_id: str) -> None:
    if not service.place_exists(conn, place_id):
        raise HTTPException(status_code=404, detail="Place not found")


def require_merchant(
    user: Dict[str, Any] = Depends(get_current_user),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    """Dependency: the caller's Merchant dict. 403 for member accounts."""
    if user["account_type"] != "merchant":
        raise HTTPException(status_code=403, detail="Merchant account required")
    merchant = service.get_merchant_by_owner(conn, user["id"])
    if merchant is None:
        raise HTTPException(status_code=404, detail="Merchant profile not found")
    return merchant


def _require_own_place(conn: Connection, place_id: str, merchant: Dict[str, Any]) -> None:
    source = require_found(service.place_source(conn, place_id), "Place not found")
    # A local spot (merchant_id NULL) is public, so it is "not yours" (403) too, not missing.
    # The owner is a merchant, not a user: require_owner compares user ids.
    if source["merchant_id"] != merchant["id"]:
        raise HTTPException(status_code=403, detail="You can only change your own places")


# ---- public: places & reviews ---------------------------------------------------
@router.get("/places", response_model=PlacesOut)
def list_places(
    lat: Optional[float] = OptLat,
    lng: Optional[float] = OptLng,
    radius_m: float = Query(service.DEFAULT_RADIUS_M, gt=0, le=MAX_RADIUS_M),
    category: Optional[str] = Query(None),
    hidden_gem: Optional[bool] = Query(None),
    user: Optional[Dict[str, Any]] = Depends(get_optional_user),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    _check_latlng_pair(lat, lng)
    viewer = _Viewer(conn, user)
    places = service.list_places(
        conn, lat, lng, radius_m, category=_parse_category(category), hidden_gem=hidden_gem,
        viewer_merchant_id=viewer.merchant_id, unlocked=viewer.unlocked,
    )
    viewer.remember(conn, places)
    return {"places": places}


@router.get("/places/{place_id}", response_model=PlaceDetailOut)
def get_place(
    place_id: str,
    lat: Optional[float] = OptLat,
    lng: Optional[float] = OptLng,
    user: Optional[Dict[str, Any]] = Depends(get_optional_user),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    _check_latlng_pair(lat, lng)
    viewer = _Viewer(conn, user)
    place = service.get_place(conn, place_id, lat, lng, viewer.merchant_id, viewer.unlocked)
    if place is None:
        raise HTTPException(status_code=404, detail="Place not found")
    viewer.remember(conn, [place])
    return {
        "place": place,
        # A locked hidden gem does not reveal who runs it.
        # A local spot (added_by set) has no merchant.
        "merchant": None if place["locked"] or place["merchant"] is None
        else service.get_merchant(conn, place["merchant"]["id"]),
        # What a review by this viewer would be recorded as (null when anonymous).
        "viewer_role": service.review_role(conn, place_id, user) if user else None,
    }


@router.get("/places/{place_id}/reviews", response_model=ReviewsOut)
def list_reviews(
    place_id: str,
    role: ReviewRoleFilter = Query("all"),
    lat: Optional[float] = OptLat,
    lng: Optional[float] = OptLng,
    user: Optional[Dict[str, Any]] = Depends(get_optional_user),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    _check_latlng_pair(lat, lng)
    viewer = _Viewer(conn, user)
    place = service.get_place(conn, place_id, lat, lng, viewer.merchant_id, viewer.unlocked)
    if place is None:
        raise HTTPException(status_code=404, detail="Place not found")
    viewer.remember(conn, [place])
    if place["locked"]:
        raise HTTPException(status_code=403, detail=LOCKED_GEM_DETAIL)
    return {"reviews": service.list_reviews(conn, place_id, role)}


@router.post("/places/{place_id}/reviews", status_code=201, response_model=ReviewOut)
def create_review(
    place_id: str,
    body: ReviewIn,
    user: Dict[str, Any] = Depends(get_current_user),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    if user["account_type"] == "merchant":
        raise HTTPException(status_code=403, detail="Merchant accounts cannot write reviews")
    _require_place(conn, place_id)
    # body.lat / body.lng are accepted for backward compatibility but ignored:
    # the author's role is computed relative to the place's location.
    with transaction(conn):
        review = service.create_review(conn, place_id, user, body.rating, body.body)
    return {"review": review}


NOT_LOCAL_DETAIL = ("You can only add spots where you are a local. Set your home area in your account,"
                    " or add places you visit often.")
DUPLICATE_DETAIL = "This place is already on the map: recommend it there instead"


@router.post("/places", status_code=201, response_model=LocalSpotOut)
def add_local_spot(
    body: LocalSpotIn,
    user: Dict[str, Any] = Depends(get_current_user),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    """A local adds a spot with their first recommendation (docs/API.md, ARCHITECTURE §1)."""
    if user["account_type"] == "merchant":
        raise HTTPException(status_code=403, detail="Merchant accounts add places in the merchant console")
    if role_service.role_for(conn, user, body.lat, body.lng) != "local":
        raise HTTPException(status_code=403, detail=NOT_LOCAL_DETAIL)
    existing = service.find_duplicate_place(conn, body.name, body.lat, body.lng)
    if existing is not None:
        raise HTTPException(status_code=409, detail=DUPLICATE_DETAIL, headers={"X-Existing-Place": existing})
    with transaction(conn):
        place_id = service.create_local_spot(conn, user, body.model_dump())
        review = service.create_review(conn, place_id, user, body.rating, body.review)
    place = service.get_place(conn, place_id, body.lat, body.lng)
    return {"place": place, "review": review}


def _require_own_spot(conn: Connection, place_id: str, user: Dict[str, Any]) -> Dict[str, Any]:
    source = require_found(service.place_source(conn, place_id), "Place not found")
    require_owner(source["added_by_user_id"], user, "You can only change local spots you added")
    return source


@router.patch("/places/{place_id}", response_model=PlaceOut)
def update_local_spot(
    place_id: str,
    body: LocalSpotPatch,
    user: Dict[str, Any] = Depends(get_current_user),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    source = _require_own_spot(conn, place_id, user)
    updates = body.model_dump(exclude_unset=True)
    nulls = sorted(k for k, v in updates.items() if v is None)
    if nulls:
        raise HTTPException(status_code=422, detail=f"Fields cannot be null: {', '.join(nulls)}")
    if "lat" in updates or "lng" in updates:
        lat, lng = updates.get("lat", source["lat"]), updates.get("lng", source["lng"])
        if role_service.role_for(conn, user, lat, lng) != "local":
            raise HTTPException(status_code=403, detail=NOT_LOCAL_DETAIL)
    with transaction(conn):
        service.update_place(conn, place_id, updates)
    return {"place": service.get_place(conn, place_id)}


@router.delete("/places/{place_id}")
def delete_local_spot(
    place_id: str,
    user: Dict[str, Any] = Depends(get_current_user),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, bool]:
    _require_own_spot(conn, place_id, user)
    with transaction(conn):
        service.delete_place(conn, place_id)
    return {"ok": True}


@router.get("/merchants/{merchant_id}", response_model=MerchantPlacesOut)
def get_merchant(
    merchant_id: str,
    lat: Optional[float] = OptLat,
    lng: Optional[float] = OptLng,
    user: Optional[Dict[str, Any]] = Depends(get_optional_user),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    _check_latlng_pair(lat, lng)
    merchant = service.get_merchant(conn, merchant_id)
    if merchant is None:
        raise HTTPException(status_code=404, detail="Merchant not found")
    viewer = _Viewer(conn, user)
    places = service.list_merchant_places(conn, merchant_id, lat, lng, viewer.merchant_id, viewer.unlocked)
    viewer.remember(conn, places)
    return {"merchant": merchant, "places": places}


# ---- shop sign-up ---------------------------------------------------------------
@router.post("/merchant/join", status_code=201, response_model=MerchantOut)
def join_as_merchant(
    body: MerchantJoinIn,
    user: Dict[str, Any] = Depends(get_current_user),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    """A signed-in member with a shop code from the team turns this account into a shop.

    Demo (seed) accounts are refused: they are shared by everyone on the public demo, so turning
    one into a shop would change the demo for all visitors."""
    if user["account_type"] == "merchant":
        raise HTTPException(status_code=409, detail="This account is already a shop")
    if user.get("auth_user_id") is None:
        raise HTTPException(status_code=403, detail="Demo accounts cannot become shops: create your own account first")
    codes = config.shop_codes()
    if not codes:
        raise HTTPException(status_code=403, detail="Shop sign-up is not open on this server")
    code = config.normalize_shop_code(body.code)
    if not any(hmac.compare_digest(code.encode("utf-8"), c.encode("utf-8")) for c in codes):
        raise HTTPException(status_code=403, detail="This shop code is not valid")
    with transaction(conn):
        merchant = service.create_merchant_for_user(conn, user["id"], body.model_dump())
    if merchant is None:
        raise HTTPException(status_code=409, detail="This account is already a shop")
    return {"merchant": merchant}


# ---- merchant dashboard ---------------------------------------------------------
@router.get("/merchant/me", response_model=MerchantPlacesOut)
def merchant_me(
    merchant: Dict[str, Any] = Depends(require_merchant),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    places = service.list_merchant_places(conn, merchant["id"], viewer_merchant_id=merchant["id"])
    return {"merchant": merchant, "places": places}


@router.post("/merchant/places", status_code=201, response_model=PlaceOut)
def create_place(
    body: PlaceIn,
    merchant: Dict[str, Any] = Depends(require_merchant),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    with transaction(conn):
        place = service.create_place(conn, merchant["id"], body.model_dump())
    return {"place": place}


@router.patch("/merchant/places/{place_id}", response_model=PlaceOut)
def update_place(
    place_id: str,
    body: PlacePatch,
    merchant: Dict[str, Any] = Depends(require_merchant),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    _require_own_place(conn, place_id, merchant)
    updates = body.model_dump(exclude_unset=True)
    nulls = sorted(k for k, v in updates.items() if v is None)
    if nulls:
        raise HTTPException(status_code=422, detail=f"Fields cannot be null: {', '.join(nulls)}")
    with transaction(conn):
        place = service.update_place(conn, place_id, updates)
    return {"place": place}


@router.delete("/merchant/places/{place_id}")
def delete_place(
    place_id: str,
    merchant: Dict[str, Any] = Depends(require_merchant),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, bool]:
    _require_own_place(conn, place_id, merchant)
    with transaction(conn):
        service.delete_place(conn, place_id)
    return {"ok": True}
