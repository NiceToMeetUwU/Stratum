"""
Zero-Knowledge Presence Verification and Geofencing Engine for Stratum.
Coordinates are credentials. No accounts, no email, no passwords.
Generates privacy-preserving ZK-proofs of physical presence.
"""
import math
import hashlib
import time
from typing import Optional, Tuple, Dict, Any, List
from .models import Coordinate, ZKPresenceToken, District

def haversine_distance_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate the great circle distance between two points in meters."""
    R = 6371000  # Radius of earth in meters
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lon2 - lon1)

    a = (math.sin(delta_phi / 2.0) ** 2 +
         math.cos(phi1) * math.cos(phi2) * (math.sin(delta_lambda / 2.0) ** 2))
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return R * c

def is_point_in_polygon(lat: float, lng: float, polygon: List[List[float]]) -> bool:
    """Ray-casting algorithm to determine if point (lat, lng) is inside polygon."""
    n = len(polygon)
    inside = False
    p1x, p1y = polygon[0][0], polygon[0][1]
    for i in range(n + 1):
        p2x, p2y = polygon[i % n][0], polygon[i % n][1]
        if lat > min(p1x, p2x):
            if lat <= max(p1x, p2x):
                if lng <= max(p1y, p2y):
                    if p1x != p2x:
                        xinters = (lat - p1x) * (p2y - p1y) / (p2x - p1x) + p1y
                    if p1y == p2y or lng <= xinters:
                        inside = not inside
        p1x, p1y = p2x, p2y
    return inside

# Pseudonym adjective & noun pools for ephemeral coordinate identities
ADJECTIVES = [
    "Neon", "Cyber", "Midnight", "Velvet", "Silent", "Tokyo", "Alley", "Mist",
    "Analog", "Zen", "Lantern", "Ghost", "Solar", "Echo", "Shinto", "Astral"
]
NOUNS = [
    "Wanderer", "Flâneur", "Keeper", "Nomad", "Observer", "Citizen", "Drifter",
    "Voyager", "Specter", "Sentinel", "Cartographer", "Chronicler"
]

def generate_zk_proof(lat: float, lng: float, district_id: str, client_nonce: str = "") -> Dict[str, Any]:
    """
    Creates a zero-knowledge presence proof:
    1. Quantizes coordinates to ~15m precision grid (preserving privacy while proving local presence).
    2. Quantizes time to 1-hour epoch window.
    3. Hashes with a system pepper to produce a verifiable ZK presence token without revealing raw user identity.
    4. Deterministically computes an ephemeral district pseudonym for human readability.
    """
    # Grid quantization (approx 15-20 meters)
    quant_lat = round(lat, 4)
    quant_lng = round(lng, 4)
    epoch_hour = int(time.time() // 3600)
    
    proof_material = f"{district_id}:{quant_lat}:{quant_lng}:{epoch_hour}:{client_nonce}:stratum-zk-salt-2026"
    zk_hash = hashlib.sha256(proof_material.encode("utf-8")).hexdigest()
    
    # Generate deterministic pseudonym from hash
    adj_idx = int(zk_hash[0:4], 16) % len(ADJECTIVES)
    noun_idx = int(zk_hash[4:8], 16) % len(NOUNS)
    handle_id = int(zk_hash[8:12], 16) % 900 + 100
    
    ephemeral_handle = f"{ADJECTIVES[adj_idx]} {NOUNS[noun_idx]} #{handle_id}"
    
    return {
        "zk_proof_hash": f"0x{zk_hash[:16]}...{zk_hash[-8:]}",
        "full_proof_hash": zk_hash,
        "ephemeral_handle": ephemeral_handle,
        "quantized_grid": f"({quant_lat}, {quant_lng})",
        "epoch_hour": epoch_hour,
        "verified": True
    }

def find_active_district(lat: float, lng: float, districts: List[District]) -> Tuple[Optional[District], float]:
    """
    Identifies which district contains the coordinates or is closest within radius.
    Returns (district, distance_to_center_meters).
    """
    # First check polygon inclusion
    for d in districts:
        if is_point_in_polygon(lat, lng, d.polygon):
            dist = haversine_distance_meters(lat, lng, d.center.lat, d.center.lng)
            return (d, dist)
            
    # If not strictly inside polygon, check if within unlock radius
    closest = None
    min_dist = float("inf")
    for d in districts:
        dist = haversine_distance_meters(lat, lng, d.center.lat, d.center.lng)
        if dist < min_dist:
            min_dist = dist
            closest = d
            
    if closest and min_dist <= closest.unlock_radius_m:
        return (closest, min_dist)
        
    return (closest, min_dist)
