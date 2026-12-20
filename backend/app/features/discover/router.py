"""discover feature: HTTP layer (docs/API.md "discover").

Serves /places, /merchants and /merchant (no router prefix). Auth, permission
checks and input validation live here; SQL and logic live in service.py.
Every write runs inside `with transaction(conn):` (services never commit).

Hidden gems are gated by the viewer's position (unlock on site, docs/API.md):
the public read endpoints take optional lat/lng and an optional session and pass
the viewer's position and own merchant id to the service.
"""
import hmac
import logging
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from ...core import config, live, storage, unlocks
from ...core.access import require_found, require_owner
from ...core.db import Connection, conn_dep, transaction
from ...core.schemas import OptQLat, OptQLng
from ...core.security import get_current_user
from . import photos, service
from .schemas import (
    CATEGORIES,
    EVENT,
    LocalSpotIn,
    LocalSpotPatch,
    LocalSpotOut,
    MerchantJoinIn,
    MerchantOut,
    MerchantPlacesOut,
    AreasOut,
    PlaceDetailOut,
    PlaceIn,
    PlaceOut,
    PlacePatch,
    PlacesOut,
    ReviewIn,
    ReviewOut,
    ReviewPatch,
    ReviewRoleFilter,
    ReviewsOut,
)

router = APIRouter(tags=["discover"])
log = logging.getLogger("stratum.discover")

PLACE_NOT_FOUND = "Place not found"
PHOTOS_NOT_CONFIGURED = "Photo uploads are not available on this server right now"
PHOTO_UPLOAD_FAILED = "The photo could not be saved. Please try again"
LOCKED_GEM_DETAIL = (
    f"This hidden gem is still locked: get within {config.HIDDEN_GEM_REVEAL_RADIUS_M} m to reveal it"
)


# ---- helpers -----------------------------------------------------------------
def _announce(place_id: str, kind: str, *spots: Optional[Dict[str, Any]]) -> None:
    """Live updates (docs/API.md): tell viewers of the place, and the map near each of
    `spots` ({lat, lng} dicts; None skipped). Call after the transaction committed."""
    live.publish(f"place:{place_id}", {"kind": kind, "place_id": place_id})
    seen = set()
    for spot in spots:
        if not spot or spot.get("lat") is None:
            continue
        key = (round(spot["lat"], 4), round(spot["lng"], 4))
        if key not in seen:
            seen.add(key)
            live.publish_near(spot["lat"], spot["lng"], {"kind": "places_changed"})


def _announce_reviews(conn: Connection, place_id: str) -> None:
    """A review was added or edited. On a user-added spot a local review can verify it
    (pin style), so the map nearby hears about it too."""
    source = service.place_source(conn, place_id)
    near = source if source and source["merchant_id"] is None else None
    _announce(place_id, "reviews_changed", near)


def _check_latlng_pair(lat: Optional[float], lng: Optional[float]) -> None:
    if (lat is None) != (lng is None):
        raise HTTPException(status_code=400, detail="lat and lng must be given together")


def _reject_nulls(updates: Dict[str, Any]) -> None:
    """422 for fields a PATCH sets to null explicitly: every one of them is NOT NULL."""
    nulls = sorted(k for k, v in updates.items() if v is None)
    if nulls:
        raise HTTPException(status_code=422, detail=f"Fields cannot be null: {', '.join(nulls)}")


def _parse_category(category: Optional[str]) -> Optional[str]:
    """'' means 'no filter'; anything else must be a known category (422)."""
    if not category:
        return None
    if category not in CATEGORIES:
        raise HTTPException(
            status_code=422,
            detail=f"Unknown category '{category}'. Expected one of: {', '.join(CATEGORIES)}",
        )
    return category


def _viewer_merchant_id(conn: Connection, user: Optional[Dict[str, Any]]) -> Optional[str]:
    """The merchant the (optional) viewer owns, so they always see their own places."""
    if user is None or user["account_type"] != "merchant":
        return None
    merchant = service.get_merchant_by_owner(conn, user["id"])
    return merchant["id"] if merchant else None


class _Viewer:
    """Who is looking: the merchant they own (always sees its places), and the gems they
    unlocked before (permanent unlocks, ARCHITECTURE §1) plus the local spots they added
    (always revealed to them, like a shop's places). Anonymous: none of these."""

    def __init__(self, conn: Connection, user: Optional[Dict[str, Any]]) -> None:
        self.user = user
        self.merchant_id = _viewer_merchant_id(conn, user)
        self.unlocked = (unlocks.unlocked_ids(conn, "place", user["id"]) | service.own_spot_ids(conn, user["id"])
                         if user else frozenset())

    def remember(self, conn: Connection, places: List[Dict[str, Any]]) -> None:
        """Store the gems these places show revealed for the first time (signed-in only)."""
        if self.user is None:
            return
        new = service.newly_unlocked(places, self.unlocked, self.merchant_id)
        if new:
            with transaction(conn):
                unlocks.record_unlocks(conn, "place", self.user["id"], new)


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


def _require_own_place(conn: Connection, place_id: str, merchant: Dict[str, Any]) -> Dict[str, Any]:
    source = require_found(service.place_source(conn, place_id), PLACE_NOT_FOUND)
    # A local spot (merchant_id NULL) is public, so it is "not yours" (403) too, not missing.
    # The owner is a merchant, not a user: require_owner compares user ids.
    if source["merchant_id"] != merchant["id"]:
        raise HTTPException(status_code=403, detail="You can only change your own places")
    return source


def _check_event_patch(source: Dict[str, Any], updates: Dict[str, Any]) -> None:
    """An event stays an event (and nothing else becomes one); only events take duration_days."""
    is_event = source["category"] == EVENT
    if "category" in updates and (updates["category"] == EVENT) != is_event:
        raise HTTPException(status_code=422, detail=EVENT_CATEGORY_DETAIL)
    if "duration_days" in updates and not is_event:
        raise HTTPException(status_code=422, detail="duration_days is only for events")


def _viewed_place(conn: Connection, place_id: str, lat: Optional[float], lng: Optional[float],
                  user: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """The place as this viewer sees it (404 if unknown); remembers a gem it reveals."""
    _check_latlng_pair(lat, lng)
    viewer = _Viewer(conn, user)
    place = require_found(
        service.get_place(conn, place_id, lat, lng, viewer.merchant_id, viewer.unlocked), PLACE_NOT_FOUND
    )
    viewer.remember(conn, [place])
    return place


# ---- public: places & reviews ---------------------------------------------------
@router.get("/places", response_model=PlacesOut)
def list_places(
    lat: OptQLat = None,
    lng: OptQLng = None,
    radius_m: float = Query(service.DEFAULT_RADIUS_M, gt=0, le=config.MAX_QUERY_RADIUS_M),
    category: Optional[str] = Query(None),
    hidden_gem: Optional[bool] = Query(None),
    user: Dict[str, Any] = Depends(get_current_user),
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


# Before /places/{place_id}, which would otherwise take "areas" as an id.
@router.get("/places/areas", response_model=AreasOut, dependencies=[Depends(get_current_user)])
def list_areas(
    category: Optional[str] = Query(None),
    hidden_gem: Optional[bool] = Query(None),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    """Area markers: counts and public positions only, the same for every viewer (no unlocks)."""
    return {"areas": service.list_areas(conn, category=_parse_category(category), hidden_gem=hidden_gem)}


@router.get("/places/{place_id}", response_model=PlaceDetailOut)
def get_place(
    place_id: str,
    lat: OptQLat = None,
    lng: OptQLng = None,
    user: Dict[str, Any] = Depends(get_current_user),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    place = _viewed_place(conn, place_id, lat, lng, user)
    return {
        "place": place,
        # A locked hidden gem does not reveal who runs it.
        # A local spot (added_by set) has no merchant.
        "merchant": None if place["locked"] or place["merchant"] is None
        else service.get_merchant(conn, place["merchant"]["id"]),
        # What a review by this viewer would be recorded as (null when anonymous).
        "viewer_role": service.review_role(conn, place_id, user) if user else None,
        "my_review": None if user is None or place["locked"] else service.get_my_review(conn, place_id, user["id"]),
    }


@router.get("/places/{place_id}/reviews", response_model=ReviewsOut)
def list_reviews(
    place_id: str,
    role: ReviewRoleFilter = Query("all"),
    lat: OptQLat = None,
    lng: OptQLng = None,
    user: Dict[str, Any] = Depends(get_current_user),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    place = _viewed_place(conn, place_id, lat, lng, user)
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
    # body.lat / body.lng are accepted for backward compatibility but ignored:
    # the author's role is computed relative to the place's location.
    try:
        with transaction(conn):
            review = require_found(service.create_review(conn, place_id, user, body.rating, body.body),
                                   PLACE_NOT_FOUND)
    except service.DuplicateReview as dup:
        raise HTTPException(status_code=409, detail=DUPLICATE_REVIEW_DETAIL,
                            headers={"X-Existing-Review": dup.review_id})
    _announce_reviews(conn, place_id)
    return {"review": review}


@router.patch("/places/{place_id}/reviews/{review_id}", response_model=ReviewOut)
def update_review(
    place_id: str,
    review_id: str,
    body: ReviewPatch,
    user: Dict[str, Any] = Depends(get_current_user),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    existing = service.get_review(conn, review_id)
    if existing is None or existing["place_id"] != place_id:
        raise HTTPException(status_code=404, detail="Review not found")
    require_owner(existing["user"]["id"], user, "You can only edit your own review")
    updates = body.model_dump(exclude_unset=True)
    _reject_nulls(updates)
    with transaction(conn):
        review = require_found(service.update_review(conn, review_id, place_id, user, updates), PLACE_NOT_FOUND)
    _announce_reviews(conn, place_id)
    return {"review": review}


DUPLICATE_REVIEW_DETAIL = "You already reviewed this place: edit your review instead"
EVENT_CATEGORY_DETAIL = "An event stays an event, and a place cannot become one: add a new place instead"
TOO_FAR_DETAIL = (f"Too far away: you can only add a spot within {service.ADD_SPOT_RADIUS_M} m"
                  " of where you are")
DUPLICATE_DETAIL = "This place is already on the map: recommend it there instead"


def _require_within_reach(lat: float, lng: float, here_lat: float, here_lng: float) -> None:
    """The 50 m rule (ARCHITECTURE §1 "Local spots"): 403 unless the spot is near the user."""
    if not service.within_reach(lat, lng, here_lat, here_lng):
        raise HTTPException(status_code=403, detail=TOO_FAR_DETAIL)


@router.post("/places", status_code=201, response_model=LocalSpotOut)
def add_local_spot(
    body: LocalSpotIn,
    user: Dict[str, Any] = Depends(get_current_user),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    """A member (local or traveler) adds a spot where they are, with their first
    recommendation (docs/API.md, ARCHITECTURE §1 "Local spots"). Whether it is verified
    follows from that review's role (service.VERIFIED_SQL)."""
    if user["account_type"] == "merchant":
        raise HTTPException(status_code=403, detail="Merchant accounts add places in the merchant console")
    _require_within_reach(body.lat, body.lng, body.here_lat, body.here_lng)
    existing = service.find_duplicate_place(conn, body.name, body.lat, body.lng)
    if existing is not None:
        raise HTTPException(status_code=409, detail=DUPLICATE_DETAIL, headers={"X-Existing-Place": existing})
    photo = None
    if body.photo is not None:
        try:
            photo = photos.decode(body.photo.data)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from None
        if not storage.configured():
            raise HTTPException(status_code=503, detail=PHOTOS_NOT_CONFIGURED)
    uploaded: Optional[str] = None
    try:
        with transaction(conn):
            place_id = service.create_local_spot(conn, user, body.model_dump(exclude={"photo"}))
            review = service.create_review(conn, place_id, user, body.rating, body.review)
            if photo is not None:
                path = photos.object_path(place_id, photo.ext)
                storage.upload(config.PLACE_PHOTO_BUCKET, path, photo.data, photo.content_type)
                uploaded = path
                service.set_photo_url(conn, place_id, storage.public_url(config.PLACE_PHOTO_BUCKET, path))
    except storage.StorageError as exc:
        log.warning("Spot photo upload failed: %s", exc)
        raise HTTPException(status_code=502, detail=PHOTO_UPLOAD_FAILED) from None
    except Exception:
        if uploaded:  # the rows were rolled back: do not leave the photo behind
            _delete_photo(uploaded)
        raise
    _announce(place_id, "place_changed", {"lat": body.lat, "lng": body.lng})
    place = service.get_place(conn, place_id, body.lat, body.lng)
    return {"place": place, "review": review}


def _require_own_spot(conn: Connection, place_id: str, user: Dict[str, Any]) -> Dict[str, Any]:
    source = require_found(service.place_source(conn, place_id), PLACE_NOT_FOUND)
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
    # Where the user is now: only for the 50 m rule, never stored.
    here_lat, here_lng = updates.pop("here_lat", None), updates.pop("here_lng", None)
    _reject_nulls(updates)
    _check_event_patch(source, updates)
    if "lat" in updates or "lng" in updates:
        # LocalSpotPatch requires here_lat / here_lng with a move (422 otherwise).
        lat, lng = updates.get("lat", source["lat"]), updates.get("lng", source["lng"])
        _require_within_reach(lat, lng, here_lat, here_lng)
    with transaction(conn):
        place = service.update_place(conn, place_id, updates)
    _announce(place_id, "place_changed", source, place)
    return {"place": place}


@router.delete("/places/{place_id}")
def delete_local_spot(
    place_id: str,
    user: Dict[str, Any] = Depends(get_current_user),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, bool]:
    source = _require_own_spot(conn, place_id, user)
    with transaction(conn):
        service.delete_place(conn, place_id)
    path = photos.stored_path(source.get("photo_url"))
    if path:
        _delete_photo(path)
    _announce(place_id, "place_deleted", source)
    return {"ok": True}


def _delete_photo(path: str) -> None:
    """Best effort: a leftover object is only wasted space (the row is gone)."""
    try:
        storage.delete(config.PLACE_PHOTO_BUCKET, [path])
    except storage.StorageError as exc:
        log.warning("Could not delete spot photo %s: %s", path, exc)


@router.get("/merchants/{merchant_id}", response_model=MerchantPlacesOut)
def get_merchant(
    merchant_id: str,
    lat: OptQLat = None,
    lng: OptQLng = None,
    user: Dict[str, Any] = Depends(get_current_user),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    _check_latlng_pair(lat, lng)
    merchant = require_found(service.get_merchant(conn, merchant_id), "Merchant not found")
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
    if user.get("password_hash") is None:  # a seeded demo account (no password)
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
    _announce(place["id"], "place_changed", place)
    return {"place": place}


@router.patch("/merchant/places/{place_id}", response_model=PlaceOut)
def update_place(
    place_id: str,
    body: PlacePatch,
    merchant: Dict[str, Any] = Depends(require_merchant),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, Any]:
    source = _require_own_place(conn, place_id, merchant)
    updates = body.model_dump(exclude_unset=True)
    _reject_nulls(updates)
    _check_event_patch(source, updates)
    with transaction(conn):
        place = service.update_place(conn, place_id, updates)
    _announce(place_id, "place_changed", source, place)
    return {"place": place}


@router.delete("/merchant/places/{place_id}")
def delete_place(
    place_id: str,
    merchant: Dict[str, Any] = Depends(require_merchant),
    conn: Connection = Depends(conn_dep),
) -> Dict[str, bool]:
    source = _require_own_place(conn, place_id, merchant)
    with transaction(conn):
        service.delete_place(conn, place_id)
    _announce(place_id, "place_deleted", source)
    return {"ok": True}
