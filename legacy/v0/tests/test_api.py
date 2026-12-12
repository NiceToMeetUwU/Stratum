import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient
from app.main import app
from app.database import init_db
from app.zk_auth import haversine_distance_meters, is_point_in_polygon

client = TestClient(app)

def test_startup_and_districts():
    init_db()
    res = client.get("/api/districts")
    assert res.status_code == 200
    data = res.json()
    assert "districts" in data
    assert len(data["districts"]) >= 4
    district_ids = [d["id"] for d in data["districts"]]
    assert "shibuya" in district_ids
    assert "harajuku" in district_ids
    assert "shinjuku" in district_ids
    assert "shimokitazawa" in district_ids

def test_zk_presence_verification():
    # Coords for Shibuya crossing
    res = client.post("/api/presence/verify", json={
        "lat": 35.6595,
        "lng": 139.7005,
        "client_nonce": "test-device-uuid-123"
    })
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "verified"
    assert data["district"]["id"] == "shibuya"
    assert "0x" in data["zk_proof"]
    assert "ephemeral_handle" in data
    assert data["is_inside_geofence"] is True

def test_chat_and_translation():
    # Fetch initial chat
    res = client.get("/api/chat/shibuya")
    assert res.status_code == 200
    msgs = res.json()["messages"]
    assert len(msgs) > 0
    
    # Send a message
    send_res = client.post("/api/chat/send", json={
        "district_id": "shibuya",
        "user_handle": "Test Wanderer",
        "user_badge": "Wanderer",
        "text": "Is the line long at Hachiko?",
        "source_lang": "en",
        "target_lang": "ja"
    })
    assert send_res.status_code == 200
    msg_data = send_res.json()["message"]
    assert msg_data["tag"] == "queue"
    assert "行列" in msg_data["translated_text"] or "待ち" in msg_data["translated_text"]

def test_guidebooks_and_anti_overtourism_dispersion():
    res = client.get("/api/guidebooks")
    assert res.status_code == 200
    gbs = res.json()["guidebooks"]
    assert len(gbs) >= 4
    shibuya_gb = [g for g in gbs if g["id"] == "shibuya-midnight-ramen"][0]
    assert shibuya_gb["dispersion_score"] >= 90
    assert len(shibuya_gb["stops"]) == 4

    # Test tipping curator
    tip_res = client.post(f"/api/guidebooks/{shibuya_gb['id']}/tip", json={"amount_yen": 500})
    assert tip_res.status_code == 200
    assert tip_res.json()["status"] == "success"

    # Test creating new resident guidebook
    create_res = client.post("/api/guidebooks/create", json={
        "district_id": "shibuya",
        "title": "Hidden Vinyl Bars & Late Night Dashi",
        "japanese_title": "隠れ家レコードバーと深夜の出汁",
        "curator_name": "Reiko (Vinyl DJ)",
        "curator_role": "6-Yr Resident",
        "curator_bio": "Vinyl collector and night owl.",
        "summary": "Skip tourist clubs. Experience intimate 5-seat listening rooms.",
        "dispersion_score": 97,
        "tip_amount_yen": 300,
        "stops": [
            {
                "id": "stop-new-1",
                "title": "Bar Music Dogenzaka",
                "japanese_title": "バー・ミュージック",
                "lat": 35.6591,
                "lng": 139.6982,
                "category": "Vinyl / Music",
                "insider_tip": "High quality rotary mixer and custom wooden horn speakers.",
                "photo_url": "https://images.unsplash.com/photo-1510812431401-41d2bd2722f3?auto=format&fit=crop&w=500&q=80",
                "crowd_level": "Quiet & Secret"
            }
        ]
    })
    assert create_res.status_code == 200
    assert create_res.json()["status"] == "success"
    assert create_res.json()["guidebook"]["dispersion_score"] == 97

def test_guestbook_spatial_lock_and_unlock():
    # User standing right next to Shibuya Scramble (lat: 35.6595, lng: 139.7005)
    # The note at (35.6596, 139.7006) is ~15m away, unlock radius is 45m -> MUST BE UNLOCKED
    res = client.get("/api/guestbook?lat=35.6595&lng=139.7005&district_id=shibuya")
    assert res.status_code == 200
    notes = res.json()["notes"]
    assert len(notes) > 0

    unlocked_notes = [n for n in notes if n["is_unlocked"]]
    locked_notes = [n for n in notes if not n["is_unlocked"]]

    assert len(unlocked_notes) >= 1
    assert len(locked_notes) >= 1
    # Verify locked note text is redacted with spatial warning
    assert "Spatial Anchor Locked" in locked_notes[0]["display_text"]

    # Now simulate user moving to the locked note's coordinates (35.6582, 139.6988)
    res_near = client.get("/api/guestbook?lat=35.6582&lng=139.6988&district_id=shibuya")
    assert res_near.status_code == 200
    notes_near = res_near.json()["notes"]
    lion_note = [n for n in notes_near if "Lion Kissaten" in n["location_name"]][0]
    assert lion_note["is_unlocked"] is True
    assert "cathedral dedicated purely to European orchestral vinyl" in lion_note["display_text"]

if __name__ == "__main__":
    test_startup_and_districts()
    test_zk_presence_verification()
    test_chat_and_translation()
    test_guidebooks_and_anti_overtourism_dispersion()
    test_guestbook_spatial_lock_and_unlock()
    print("All backend tests PASSED successfully!")
