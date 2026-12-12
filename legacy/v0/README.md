# STRATUM (階層)
### *The Invisible, Community-Powered Digital Layer Over Physical Cities*

> **"Your physical coordinates are your credentials."**  
> No registration friction. No friend requests. No algorithmic feeds. When you arrive at a neighborhood, Stratum unlocks that physical space's living digital reality.

Built from the ground up to prototype the core product concept and user journey defined in the Stratum Pitch Deck.

---

## 🌟 Overview & Feature Matrix

| Pitch Deck Pillar | Feature in Prototype | Technical Implementation |
|---|---|---|
| **Core Innovation: Location as Login Key** | Zero-Knowledge Presence Verification | Quantized spatial grid hashing + epoch salt (`0x...` ZK-Proof). Generates ephemeral district handles (e.g. `Neon Flâneur #481`) with zero user tracking or account signup. Geofence polygon boundary detection shifts district layer automatically upon entry. |
| **Problem 01: Static Maps vs Living Cities** | Live District Pulse & Dynamic Status | Real-time active citizen counts, neighborhood vibe telemetry, and instant localized alerts vs outdated static databases. |
| **Problem 02: The Social & Language Barrier** | AI Language Bridge | Instant bidirectional Japanese ⇄ English translation. Local Japanese dispatches and foreign queries translate automatically side-by-side. |
| **Core Feature 01: Live Presence Layer** | Commons Chat & Zero-Anxiety Q&A | WebSocket-synced neighborhood chat rooms auto-joined by coordinates. Quick prompt chips (`🍜 Line length?`, `☕ Quiet cafe?`, `☔ Sudden rain?`, `⛩️ Festival?`), helpful upvoting, and simulated active citizen responses. |
| **Core Feature 02: Deep Local Knowledge** | Resident Guidebooks & Anti-Overtourism | Niche curated maps by real multi-year Tokyo residents. **Anti-Overtourism Dispersion Score** (92% - 98%) measuring traffic dispersion into hidden artisan spots. 1-click curator tipping (¥300) to monetize authentic wisdom. |
| **Core Feature 03: Persistent Place Memory** | The Digital Guestbook & Spatial AR | Persistent notes anchored to exact GPS coordinates. **Proximity Unlock Enforcer** (capsules remain encrypted until traveler stands within ≤ 40 meters). **Time-Traveling Bonds** epoch filter (*Live / This Season / 1 Year Ago / Time-Travel*). |
| **User Journey: Stratum in Action** | Stratum AR Lens & GPS Walking Sim | Interactive camera / holographic HUD overlay with floating spatial memory pins, simulated compass heading, D-pad walk controller, and district teleportation. |

---

## 🏙️ Supported Tokyo Districts (Seed Datasets)

1. **Shibuya Commons (渋谷コモンズ)**:
   - *Center*: Shibuya Scramble & Nonbei Yokocho (`35.6595° N, 139.7005° E`)
   - *Curator*: Kenji Sato (11-Year Resident & Vinyl Archivist) — *Midnight Ramen & Secret Alley Standbars* (Dispersion Score: 96%)
   - *Stops*: Chuka Soba Kiraku (1952), Fujiya Honten Basement, Bar Bossa, Nonbei Yokocho Micro-Counter 'Kiku'.
   - *Spatial Memories*: Scramble underpass rain reflection, 1951 timber post history, Lion Kissaten secret stairwell.

2. **Harajuku & Cat Street Commons (原宿・キャットストリート)**:
   - *Center*: Ura-Harajuku Backstreets (`35.6690° N, 139.7075° E`)
   - *Curator*: Aoi Takahashi (Vintage Archivist & Stylist) — *Courtyard Kissaten & 90s Deadstock* (Dispersion Score: 93%)
   - *Stops*: Café Re-Nature Bamboo Courtyard, BOY Vintage Archive, Chatei Hatou hand-drip.

3. **Shinjuku Golden Gai & Omoide (新宿ゴールデン街)**:
   - *Center*: Golden Gai 1-Chome Alley (`35.6938° N, 139.7045° E`)
   - *Curator*: Hiroshi Mori (Bar Master for 18 years) — *6-Seat Micro-Bars: Unwritten Etiquette* (Dispersion Score: 95%)
   - *Stops*: Bar Albatross G, The Open Book Craft Lemon Sour, Hanazono Shrine Night Lantern Path.

4. **Shimokitazawa Indie Circuit (下北沢インディーズ)**:
   - *Center*: Vintage Alley & South Exit (`35.6618° N, 139.6675° E`)
   - *Curator*: Yuka Endo (Indie Musician) — *Nel-Drip Coffee & Underground Tapes* (Dispersion Score: 98%)
   - *Stops*: Café Trois Chambres, Waltz Cassette Sanctuary, Flash Disc Ranch 2F loft.

---

## 🚀 Quickstart Guide

### 1. Prerequisites
- Python 3.10+ (Tested on Python 3.14)
- A modern web browser (Chrome, Edge, Safari, Firefox)

### 2. Environment Setup
The project uses the dedicated virtual environment `.venv`:
```powershell
# Activate the virtual environment
.\.venv\Scripts\Activate.ps1

# (Already installed) Dependencies: fastapi, uvicorn[standard], httpx
```

### 3. Launching the Prototype
```powershell
.\.venv\Scripts\python run.py
```
Open your browser to:
👉 **`http://127.0.0.1:8000`**

### 4. Running the Automated Test Suite
```powershell
.\.venv\Scripts\python tests\test_api.py
```

---

## 🕹️ Interactive Controls & Prototype Walkthrough

1. **Physical Location as Login Key**:
   - Notice the header badge: `ZK-Proof: 0x6305...36ff` and your ephemeral handle (e.g. `Neon Flâneur #481`).
   - Use the **District Selector** at the top right to teleport between *Shibuya*, *Harajuku*, *Shinjuku*, and *Shimokitazawa*. Notice how the room, geofence, and local layer shift instantaneously!
   - Click **"📍 Real GPS"** to sync with your actual device coordinates via the HTML5 Geolocation API.

2. **Walk Simulator (Proximity Unlock Demo)**:
   - Click **"🚶 Simulate Walk"** or use the **D-Pad (or Arrow keys on your keyboard)**.
   - Watch your pulsing cyan location marker move on the map.
   - As your distance to locked spatial notes drops under `40m`, the note status automatically flips from `🔒 Proximity Locked` to `🔓 Decrypted` with live content decrypted in real-time!

3. **Live Commons Chat & AI Language Bridge**:
   - Click any quick chip (e.g. `🍜 Line length?` or `☕ Quiet cafe?`) and hit **Pulse**.
   - Notice the **AI Language Bridge**: Japanese dispatches automatically display in English, and English messages translate to Japanese.
   - Watch active Tokyo residents (like *Takuya, Shibuya Keeper*) respond dynamically to district queries.

4. **Resident Guidebooks & Anti-Overtourism**:
   - Click the **"Local Guides"** tab.
   - Review Kenji Sato's **96% Anti-Overtourism Dispersion Score**.
   - Click **"View Route on Map ↗"** to see all curated stops plotted with purple route pins.
   - Click **"Support Curator (¥300)"** to simulate peer micro-tipping for authentic local wisdom.

5. **Digital Guestbook & Spatial Memory**:
   - Click **"Guestbook AR"**.
   - Toggle epochs: `Live (Today)`, `This Season`, `1 Year Ago`, `Time-Travel`.
   - Click **"Anchor a Memory Here"** to drop your own memory capsule at your current coordinates with custom radius and reflection notes.
   - Click **"❤️ Resonate"** to leave a time-travel bond on a memory left years ago.

6. **👓 Stratum AR Lens**:
   - Click **"👓 AR Lens"** in the top bar.
   - The app attempts to initialize your device camera for real-world spatial augmented reality, or presents an atmospheric simulated Tokyo night scene.
   - Observe the floating holographic anchor capsules with real-time distance counters and decrypted reflections!
