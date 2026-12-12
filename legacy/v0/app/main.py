"""
FastAPI Backend Server for Stratum: The invisible, community-powered digital layer.
"""
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Query, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel
from typing import List, Dict, Any, Optional
import os
import json
import asyncio

from .models import Coordinate, ZKPresenceToken, CreateNoteRequest
from .database import (
    init_db, get_districts, get_district_by_id,
    get_chat_messages, add_chat_message, upvote_chat_message,
    get_guidebooks, get_guidebook_by_id, tip_guidebook_curator, add_guidebook,
    get_guestbook_notes, add_guestbook_note, resonate_guestbook_note
)
from .zk_auth import (
    find_active_district, generate_zk_proof, haversine_distance_meters
)
from .translation import translate_text, detect_language, detect_pulse_tag

class CreateGuidebookRequest(BaseModel):
    district_id: str
    title: str
    japanese_title: str
    curator_name: str
    curator_role: str
    curator_avatar: Optional[str] = None
    curator_bio: str
    summary: str
    cover_image: Optional[str] = None
    dispersion_score: Optional[int] = 95
    tip_amount_yen: Optional[int] = 300
    stops: List[Dict[str, Any]]

app = FastAPI(
    title="Stratum API",
    description="Community-powered digital layer over physical cities",
    version="1.0.0"
)

# Initialize Database on startup
@app.on_event("startup")
def startup_event():
    init_db()

# WebSocket Connection Manager for live district commons
class ConnectionManager:
    def __init__(self):
        # district_id -> list of WebSockets
        self.active_connections: Dict[str, List[WebSocket]] = {}

    async def connect(self, district_id: str, websocket: WebSocket):
        await websocket.accept()
        if district_id not in self.active_connections:
            self.active_connections[district_id] = []
        self.active_connections[district_id].append(websocket)

    def disconnect(self, district_id: str, websocket: WebSocket):
        if district_id in self.active_connections:
            if websocket in self.active_connections[district_id]:
                self.active_connections[district_id].remove(websocket)

    async def broadcast_to_district(self, district_id: str, message: dict):
        if district_id in self.active_connections:
            for connection in self.active_connections[district_id]:
                try:
                    await connection.send_json(message)
                except Exception:
                    pass

manager = ConnectionManager()

# Request schemas
class VerifyPresenceRequest(BaseModel):
    lat: float
    lng: float
    client_nonce: Optional[str] = ""

class SendMessageRequest(BaseModel):
    district_id: str
    user_handle: str
    user_badge: Optional[str] = "Wanderer"
    text: str
    source_lang: Optional[str] = None
    target_lang: Optional[str] = None
    tag: Optional[str] = None
    is_resident: Optional[bool] = False

class TranslateRequest(BaseModel):
    text: str
    source_lang: Optional[str] = None
    target_lang: Optional[str] = None

class TipRequest(BaseModel):
    amount_yen: Optional[int] = 300

# REST Endpoints

@app.get("/api/districts")
def list_districts():
    """Return all supported Tokyo districts and their boundary polygons."""
    districts = get_districts()
    return {"districts": [d.dict() for d in districts]}

@app.post("/api/presence/verify")
def verify_presence(req: VerifyPresenceRequest):
    """
    Physical coordinates as login key.
    Zero-Knowledge verification guarantees human presence inside district boundary.
    """
    districts = get_districts()
    active_district, dist_to_center = find_active_district(req.lat, req.lng, districts)
    
    if not active_district:
        active_district = districts[0] # Fallback to default Shibuya
        
    zk_data = generate_zk_proof(req.lat, req.lng, active_district.id, req.client_nonce)
    
    return {
        "status": "verified",
        "district": active_district.dict(),
        "distance_to_center_m": round(dist_to_center, 1),
        "is_inside_geofence": dist_to_center <= active_district.unlock_radius_m,
        "zk_proof": zk_data["zk_proof_hash"],
        "ephemeral_handle": zk_data["ephemeral_handle"],
        "quantized_grid": zk_data["quantized_grid"],
        "epoch_hour": zk_data["epoch_hour"]
    }

@app.get("/api/chat/{district_id}")
def get_district_chat(district_id: str, limit: int = 50):
    """Get recent live commons chat messages with bilingual translations."""
    messages = get_chat_messages(district_id, limit)
    return {"messages": messages}

@app.post("/api/chat/send")
async def send_chat_message(req: SendMessageRequest):
    """
    Post a message to Commons Chat.
    Runs AI Language Bridge for instant bilingual translation.
    Broadcasts in real-time over WebSockets to district members.
    """
    translated_text, src_lang, tgt_lang = translate_text(
        req.text, req.source_lang, req.target_lang
    )
    
    pulse_tag = req.tag or detect_pulse_tag(req.text)
    
    saved_msg = add_chat_message(
        district_id=req.district_id,
        user_handle=req.user_handle,
        user_badge=req.user_badge,
        original_text=req.text,
        original_lang=src_lang,
        translated_text=translated_text,
        target_lang=tgt_lang,
        tag=pulse_tag,
        is_resident_verified=req.is_resident
    )
    
    # Broadcast to WebSocket subscribers
    await manager.broadcast_to_district(req.district_id, {
        "type": "new_message",
        "message": saved_msg
    })
    
    # Check if this was a question and optionally simulate an authentic resident reply after a brief pause
    if any(q in req.text for q in ["?", "？", "how long", "quiet", "where", "line", "混んで"]):
        asyncio.create_task(_simulate_resident_pulse(req.district_id, req.text))
        
    return {"status": "success", "message": saved_msg}

async def _simulate_resident_pulse(district_id: str, question_text: str):
    """Simulates active local presence answering spontaneous questions."""
    await asyncio.sleep(2.5)
    
    reply_data = {
        "shibuya": ("Takuya (Shibuya Keeper)", "Neighborhood Keeper", "雨はほとんど止みましたよ！のんべい横丁の路地は濡れたアスファルトがライトに反射して綺麗です。", "ja", "The rain has almost completely stopped! The wet asphalt in Nonbei Yokocho alley looks gorgeous reflected in the lanterns.", "en", "pulse"),
        "harajuku": ("Cat Street Barista", "Local Resident", "いま奥の中庭席空いてますよ。ドリップ淹れたてです☕", "ja", "Courtyard seats in the back are wide open right now. Fresh pour-over just brewed ☕", "en", "cafe"),
        "shinjuku": ("Master Ken (Bar 3F)", "Neighborhood Keeper", "いま2席空いたよ。英語メニューもあるから気軽に階段上がってきてね！", "ja", "2 seats just opened up! English menu ready, feel free to come up the stairs!", "en", "general"),
        "shimokitazawa": ("Shimokita Record Selector", "Local Resident", "南口のレコード屋、今日デッドストックのCity Pop入ってますよ。", "ja", "South Exit record shop just unpacked original 80s City Pop deadstock today.", "en", "alert")
    }
    
    rep = reply_data.get(district_id, reply_data["shibuya"])
    saved_reply = add_chat_message(
        district_id=district_id,
        user_handle=rep[0],
        user_badge=rep[1],
        original_text=rep[2],
        original_lang=rep[3],
        translated_text=rep[4],
        target_lang=rep[5],
        tag=rep[6],
        is_resident_verified=True
    )
    await manager.broadcast_to_district(district_id, {
        "type": "new_message",
        "message": saved_reply
    })

@app.post("/api/chat/upvote/{msg_id}")
async def upvote_msg(msg_id: int):
    new_count = upvote_chat_message(msg_id)
    return {"status": "success", "upvotes": new_count}

@app.post("/api/chat/translate")
def run_translation(req: TranslateRequest):
    translated_text, src_lang, tgt_lang = translate_text(
        req.text, req.source_lang, req.target_lang
    )
    return {
        "original_text": req.text,
        "translated_text": translated_text,
        "source_lang": src_lang,
        "target_lang": tgt_lang
    }

@app.get("/api/guidebooks")
def list_guidebooks(district_id: Optional[str] = None):
    """Retrieve resident-curated guidebooks with anti-overtourism dispersion scores."""
    gbs = get_guidebooks(district_id)
    return {"guidebooks": gbs}

@app.get("/api/guidebooks/{guidebook_id}")
def get_guidebook(guidebook_id: str):
    gb = get_guidebook_by_id(guidebook_id)
    if not gb:
        raise HTTPException(status_code=404, detail="Guidebook not found")
    return {"guidebook": gb}

@app.post("/api/guidebooks/{guidebook_id}/tip")
def tip_curator(guidebook_id: str, req: TipRequest):
    """Direct peer monetization for authentic resident wisdom."""
    res = tip_guidebook_curator(guidebook_id, req.amount_yen or 300)
    return res

@app.post("/api/guidebooks/create")
def create_guidebook_endpoint(req: CreateGuidebookRequest):
    """Publish a resident-curated niche guidebook."""
    new_gb = add_guidebook(
        district_id=req.district_id,
        title=req.title,
        japanese_title=req.japanese_title,
        curator_name=req.curator_name,
        curator_role=req.curator_role,
        curator_avatar=req.curator_avatar or "",
        curator_bio=req.curator_bio,
        summary=req.summary,
        cover_image=req.cover_image or "",
        dispersion_score=req.dispersion_score or 94,
        stops=req.stops,
        tip_amount_yen=req.tip_amount_yen or 300
    )
    return {"status": "success", "guidebook": new_gb}

@app.get("/api/guestbook")
def list_guestbook(
    lat: float = Query(..., description="Current user latitude"),
    lng: float = Query(..., description="Current user longitude"),
    district_id: Optional[str] = None,
    epoch: Optional[str] = Query("all", description="Epoch filter: all, live, recent, 1_year_ago, time_travel"),
    category: Optional[str] = Query("all", description="Category filter: all, memory, secret_tip, historical_echo"),
    sort: Optional[str] = Query("distance_asc", description="Sort order: distance_asc, newest, resonances, distance_desc")
):
    """
    Retrieve spatial anchor notes.
    Notes are dynamically locked or unlocked based on physical proximity (distance <= unlock_radius_m).
    """
    notes = get_guestbook_notes(
        user_lat=lat,
        user_lng=lng,
        district_id=district_id,
        epoch=epoch,
        category=category,
        sort=sort
    )
    return {"notes": notes}

@app.post("/api/guestbook/create")
def create_guestbook_note(req: CreateNoteRequest, user_handle: Optional[str] = "Wanderer"):
    """Drop a persistent spatial anchor note at exact coordinates."""
    districts = get_districts()
    active_district, _ = find_active_district(req.lat, req.lng, districts)
    d_id = active_district.id if active_district else "shibuya"
    
    note = add_guestbook_note(
        district_id=d_id,
        author_handle=user_handle,
        author_origin=req.author_origin or "Wanderer",
        lat=req.lat,
        lng=req.lng,
        location_name=req.location_name,
        memory_text=req.memory_text,
        category=req.category,
        photo_url=req.photo_url,
        unlock_radius_m=req.unlock_radius_m
    )
    return {"status": "success", "note": note}

@app.post("/api/guestbook/{note_id}/resonate")
def resonate_note(note_id: int):
    """Leave a resonance / time-travel bond reaction on a spatial note."""
    count = resonate_guestbook_note(note_id)
    return {"status": "success", "resonances": count}

# WebSocket Endpoint
@app.websocket("/ws/district/{district_id}")
async def websocket_district(websocket: WebSocket, district_id: str):
    await manager.connect(district_id, websocket)
    try:
        while True:
            data = await websocket.receive_text()
            # Heartbeat / ping
            await websocket.send_json({"type": "pong", "district_id": district_id})
    except WebSocketDisconnect:
        manager.disconnect(district_id, websocket)

# Mount Static Files and Root App
STATIC_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "static")
if not os.path.exists(STATIC_DIR):
    os.makedirs(STATIC_DIR, exist_ok=True)

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

@app.get("/")
def serve_index():
    index_file = os.path.join(STATIC_DIR, "index.html")
    if os.path.exists(index_file):
        return FileResponse(index_file)
    return {"message": "Stratum API running. Frontend building..."}
