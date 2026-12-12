"""
SQLite Database and Seed Data for Stratum.
Stores districts, live commons chat, resident guidebooks, and spatial anchor notes.
"""
import sqlite3
import json
import os
from typing import List, Dict, Any, Optional
from datetime import datetime, timezone, timedelta
from .models import District, Coordinate, Guidebook, GuidebookStop, GuestbookNote
from .zk_auth import haversine_distance_meters

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "stratum.db")

# Define Tokyo Districts with real polygon boundaries and centers
TOKYO_DISTRICTS: List[District] = [
    District(
        id="shibuya",
        name="Shibuya Commons",
        japanese_name="渋谷コモンズ",
        description="The neon epicenter of Tokyo. Back-alley izakayas in Nonbei Yokocho, hidden vinyl bars in Dogenzaka, and the quiet banks of Shibuya Stream.",
        center=Coordinate(lat=35.6595, lng=139.7005),
        polygon=[
            [35.6630, 139.6970],
            [35.6635, 139.7040],
            [35.6560, 139.7060],
            [35.6550, 139.6980]
        ],
        unlock_radius_m=650.0,
        active_citizens_count=184,
        vibe_tag="Hyper-Pulse & Neon Echoes",
        ambient_soundtrack="Rain on Center-Gai Neon"
    ),
    District(
        id="harajuku",
        name="Harajuku & Cat Street Commons",
        japanese_name="原宿・キャットストリート",
        description="Past the crowded crepe stalls lies Ura-Harajuku: quiet cobblestone alleys, single-origin roasters, courtyard shrines, and archive vintage.",
        center=Coordinate(lat=35.6690, lng=139.7075),
        polygon=[
            [35.6730, 139.7030],
            [35.6735, 139.7120],
            [35.6650, 139.7125],
            [35.6645, 139.7040]
        ],
        unlock_radius_m=600.0,
        active_citizens_count=112,
        vibe_tag="Subcultural Quietude & Espresso",
        ambient_soundtrack="Cat Street Vinyl Breeze"
    ),
    District(
        id="shinjuku",
        name="Shinjuku Golden Gai & Omoide",
        japanese_name="新宿ゴールデン街・思い出横丁",
        description="Six miniature wooden alleys housing 200 shoebox bars. Film directors, jazz aficionados, and midnight wanderers sharing 5-stool counters.",
        center=Coordinate(lat=35.6938, lng=139.7045),
        polygon=[
            [35.6965, 139.7010],
            [35.6970, 139.7085],
            [35.6905, 139.7080],
            [35.6900, 139.7015]
        ],
        unlock_radius_m=550.0,
        active_citizens_count=146,
        vibe_tag="Analog Smoke & Midnight Jazz",
        ambient_soundtrack="Shinjuku Rain & Saxophone"
    ),
    District(
        id="shimokitazawa",
        name="Shimokitazawa Indie Circuit",
        japanese_name="下北沢インディーズ",
        description="The bohemian heart of Tokyo. Labyrinthine streets with secondhand record stores, nel-drip kissatens, micro-theaters, and curated 80s workwear.",
        center=Coordinate(lat=35.6618, lng=139.6675),
        polygon=[
            [35.6655, 139.6630],
            [35.6660, 139.6720],
            [35.6580, 139.6725],
            [35.6575, 139.6635]
        ],
        unlock_radius_m=600.0,
        active_citizens_count=89,
        vibe_tag="Retro Tape & Aged Roast Beans",
        ambient_soundtrack="Nel-Drip & Cassette Hum"
    )
]

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    """Create tables and populate seed data if database is fresh."""
    conn = get_db()
    cursor = conn.cursor()
    
    # Chat messages table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS chat_messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        district_id TEXT NOT NULL,
        user_handle TEXT NOT NULL,
        user_badge TEXT NOT NULL,
        original_text TEXT NOT NULL,
        original_lang TEXT NOT NULL,
        translated_text TEXT NOT NULL,
        target_lang TEXT NOT NULL,
        tag TEXT,
        created_at TEXT NOT NULL,
        upvotes INTEGER DEFAULT 0,
        is_resident_verified INTEGER DEFAULT 0
    )
    """)
    
    # Guidebooks table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS guidebooks (
        id TEXT PRIMARY KEY,
        district_id TEXT NOT NULL,
        title TEXT NOT NULL,
        japanese_title TEXT NOT NULL,
        curator_name TEXT NOT NULL,
        curator_role TEXT NOT NULL,
        curator_avatar TEXT NOT NULL,
        curator_bio TEXT NOT NULL,
        summary TEXT NOT NULL,
        cover_image TEXT NOT NULL,
        dispersion_score INTEGER NOT NULL,
        stops_count INTEGER NOT NULL,
        unlocked_by_count INTEGER DEFAULT 0,
        tip_amount_yen INTEGER DEFAULT 300,
        stops_json TEXT NOT NULL
    )
    """)
    
    # Guestbook spatial notes table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS guestbook_notes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        district_id TEXT NOT NULL,
        author_handle TEXT NOT NULL,
        author_origin TEXT NOT NULL,
        lat REAL NOT NULL,
        lng REAL NOT NULL,
        location_name TEXT NOT NULL,
        memory_text TEXT NOT NULL,
        category TEXT NOT NULL,
        photo_url TEXT,
        unlock_radius_m REAL DEFAULT 40.0,
        created_at TEXT NOT NULL,
        epoch_category TEXT NOT NULL,
        resonances INTEGER DEFAULT 0
    )
    """)
    
    conn.commit()
    
    # Check if seed data exists
    cursor.execute("SELECT COUNT(*) FROM guidebooks")
    if cursor.fetchone()[0] == 0:
        _seed_initial_data(conn)
        
    conn.close()

def _seed_initial_data(conn):
    cursor = conn.cursor()
    now = datetime.now(timezone.utc)
    
    # 1. Seed Guidebooks
    guidebooks = [
        {
            "id": "shibuya-midnight-ramen",
            "district_id": "shibuya",
            "title": "Midnight Ramen & Secret Alley Standbars",
            "japanese_title": "深夜の路地裏ラーメンと隠れ家立ち飲み",
            "curator_name": "Kenji Sato",
            "curator_role": "11-Year Shibuya Resident & Vinyl Archivist",
            "curator_avatar": "https://images.unsplash.com/photo-1534528741775-53994a69daeb?auto=format&fit=crop&w=150&q=80",
            "curator_bio": "Born in Meguro, lived on the slope above Dogenzaka for over a decade. I avoid the 80-person tourist queues and eat where local bartenders go after their shifts.",
            "summary": "Skip the commercial chains. Explore 4 micro-spots tucked beneath vintage overpasses and back lanes with zero crowd stress and authentic dashi broths.",
            "cover_image": "https://images.unsplash.com/photo-1569718212165-3a8278d5f624?auto=format&fit=crop&w=600&q=80",
            "dispersion_score": 96,
            "stops_count": 4,
            "unlocked_by_count": 342,
            "tip_amount_yen": 300,
            "stops": [
                {
                    "id": "stop-1",
                    "title": "Chuka Soba Kiraku (Since 1952)",
                    "japanese_title": "喜楽（創業1952年）",
                    "lat": 35.6598,
                    "lng": 139.6978,
                    "category": "Ramen",
                    "insider_tip": "Order the Wonton Ramen with deep-fried shallots. No English menu; just ask the auntie for 'Wonton-men kudasai'. Cash only.",
                    "photo_url": "https://images.unsplash.com/photo-1557872943-16a5ac26437e?auto=format&fit=crop&w=500&q=80",
                    "crowd_level": "Quiet & Secret",
                    "audio_note_title": "Kenji on why crispy shallots make the soup transcendent"
                },
                {
                    "id": "stop-2",
                    "title": "Standing Bar Fujiya Honten Basement",
                    "japanese_title": "富士屋本店 地下立ち飲み",
                    "lat": 35.6575,
                    "lng": 139.7022,
                    "category": "Izakaya",
                    "insider_tip": "Walk down the steep steps into the concrete basement. Order a glass of Hoppy and the simmered beef tendon (gyusuji). Pure Showa Tokyo.",
                    "photo_url": "https://images.unsplash.com/photo-1517248135467-4c7edcad34c4?auto=format&fit=crop&w=500&q=80",
                    "crowd_level": "Low Crowd",
                    "audio_note_title": "How to order Hoppy like a native salaryman"
                },
                {
                    "id": "stop-3",
                    "title": "Bar Bossa: Quiet Bossa Nova & Natural Wine",
                    "japanese_title": "バール・ボッサ",
                    "lat": 35.6612,
                    "lng": 139.6985,
                    "category": "Cocktails",
                    "insider_tip": "Strict silence policy for groups. Perfect for solo travelers or couples wanting to decompress under wooden warm lamps.",
                    "photo_url": "https://images.unsplash.com/photo-1510812431401-41d2bd2722f3?auto=format&fit=crop&w=500&q=80",
                    "crowd_level": "Quiet & Secret",
                    "audio_note_title": "The master's 3,000 original Brazilian vinyl collection"
                },
                {
                    "id": "stop-4",
                    "title": "Nonbei Yokocho Micro-Counter 'Kiku'",
                    "japanese_title": "のんべい横丁『きく』",
                    "lat": 35.6601,
                    "lng": 139.7018,
                    "category": "Yakitori",
                    "insider_tip": "Only 5 seats. If the red lantern is lit and the sliding door is cracked open 2 inches, you are welcome to slide in.",
                    "photo_url": "https://images.unsplash.com/photo-1579027989536-b7b1f875659b?auto=format&fit=crop&w=500&q=80",
                    "crowd_level": "Quiet & Secret",
                    "audio_note_title": "Whispers from the 1950 post-war black market days"
                }
            ]
        },
        {
            "id": "harajuku-ura-vintage",
            "district_id": "harajuku",
            "title": "Quiet Ura-Harajuku: Courtyard Kissaten & 90s Archives",
            "japanese_title": "裏原宿の静寂：中庭喫茶と90年代アーカイブ",
            "curator_name": "Aoi Takahashi",
            "curator_role": "Vintage Fashion Archivist & Stylist",
            "curator_avatar": "https://images.unsplash.com/photo-1544005313-94ddf0286df2?auto=format&fit=crop&w=150&q=80",
            "curator_bio": "Grew up skateboarding the backstreets behind Meiji-dori before high-fashion took over. I champion independent vintage curators and tucked-away gardens.",
            "summary": "Escape Takeshita Street's sensory overload. Discover the calm, artistic soul of Jingumae: secret bonsai courtyards, rare Japanese denim, and aged nel-drip coffee.",
            "cover_image": "https://images.unsplash.com/photo-1490481651871-ab68de25d43d?auto=format&fit=crop&w=600&q=80",
            "dispersion_score": 93,
            "stops_count": 3,
            "unlocked_by_count": 218,
            "tip_amount_yen": 300,
            "stops": [
                {
                    "id": "h-stop-1",
                    "title": "Café Re-Nature Courtyard",
                    "japanese_title": "カフェ リ・ネイチャー中庭",
                    "lat": 35.6685,
                    "lng": 139.7082,
                    "category": "Shrine / Culture",
                    "insider_tip": "Hidden behind a bamboo gate. Organic matcha latte served with homemade warabi-mochi in a stone terrace.",
                    "photo_url": "https://images.unsplash.com/photo-1501339847302-ac426a4a7cbb?auto=format&fit=crop&w=500&q=80",
                    "crowd_level": "Quiet & Secret",
                    "audio_note_title": "Listening to the shishi-odoshi water fountain"
                },
                {
                    "id": "h-stop-2",
                    "title": "Boy Vintage Archive Basement",
                    "japanese_title": "BOY ヴィンテージ地下",
                    "lat": 35.6698,
                    "lng": 139.7065,
                    "category": "Vintage",
                    "insider_tip": "Curated by local DJ Tomoyuki. Specializes in 80s-90s Japanese avant-garde and European band tees.",
                    "photo_url": "https://images.unsplash.com/photo-1489987707025-afc232f7ea0f?auto=format&fit=crop&w=500&q=80",
                    "crowd_level": "Low Crowd",
                    "audio_note_title": "The history of Ura-Hara streetwear rebellion"
                },
                {
                    "id": "h-stop-3",
                    "title": "Chatei Hatou (Border stop)",
                    "japanese_title": "茶亭 羽當",
                    "lat": 35.6610,
                    "lng": 139.7032,
                    "category": "Food",
                    "insider_tip": "The master matches your cup to your mood and posture from a wall of 500 hand-painted Noritake porcelain cups.",
                    "photo_url": "https://images.unsplash.com/photo-1442512595331-e89e73853f31?auto=format&fit=crop&w=500&q=80",
                    "crowd_level": "Moderate",
                    "audio_note_title": "The 15-minute hand drip extraction method"
                }
            ]
        },
        {
            "id": "shinjuku-golden-gai-codes",
            "district_id": "shinjuku",
            "title": "Golden Gai 6-Seat Micro-Bars: The Unwritten Etiquette",
            "japanese_title": "新宿ゴールデン街：6席バーの粋な作法",
            "curator_name": "Hiroshi Mori",
            "curator_role": "Bar Master & Playwright (18 years in Gai)",
            "curator_avatar": "https://images.unsplash.com/photo-1507003211169-0a1dd7228f2d?auto=format&fit=crop&w=150&q=80",
            "curator_bio": "I have bartended on 1-chome through Tokyo's boom and rain. Golden Gai isn't a theme park; it's a neighborhood of friends who like honesty.",
            "summary": "How to navigate the 200 tiny wooden bars with respect, warmth, and ease. Learn cover charges, drink ordering, and where English-speaking artists hang out.",
            "cover_image": "https://images.unsplash.com/photo-1503899036084-c55cdd92da26?auto=format&fit=crop&w=600&q=80",
            "dispersion_score": 95,
            "stops_count": 3,
            "unlocked_by_count": 489,
            "tip_amount_yen": 300,
            "stops": [
                {
                    "id": "s-stop-1",
                    "title": "Bar Albatross G",
                    "japanese_title": "アルバトロス G",
                    "lat": 35.6942,
                    "lng": 139.7042,
                    "category": "Cocktails",
                    "insider_tip": "Three narrow floors connected by wooden ladders. Velvet chandeliers and welcoming bartenders fluent in Japanese and English.",
                    "photo_url": "https://images.unsplash.com/photo-1514933651103-005eec06c04b?auto=format&fit=crop&w=500&q=80",
                    "crowd_level": "Moderate",
                    "audio_note_title": "Navigating cover charges (Otoshi) with grace"
                },
                {
                    "id": "s-stop-2",
                    "title": "The Open Book (Craft Lemon Sour)",
                    "japanese_title": "オープンブック",
                    "lat": 35.6935,
                    "lng": 139.7048,
                    "category": "Cocktails",
                    "insider_tip": "Dedicated to Naoki Prize author Komimasa Tanaka. Try their signature highball infused with hand-grated Hiroshima lemons.",
                    "photo_url": "https://images.unsplash.com/photo-1551024709-8f23befc6f87?auto=format&fit=crop&w=500&q=80",
                    "crowd_level": "Quiet & Secret",
                    "audio_note_title": "Why writers gathered in Shinjuku after midnight"
                },
                {
                    "id": "s-stop-3",
                    "title": "Hanazono Shrine Night Lantern Path",
                    "japanese_title": "花園神社 夜の提灯小道",
                    "lat": 35.6931,
                    "lng": 139.7055,
                    "category": "Shrine / Culture",
                    "insider_tip": "Right behind Golden Gai. When the bars close at 3 AM, rest on the stone benches under red torii gates. Total tranquility in Shinjuku.",
                    "photo_url": "https://images.unsplash.com/photo-1493976040374-85c8e12f0c0e?auto=format&fit=crop&w=500&q=80",
                    "crowd_level": "Quiet & Secret",
                    "audio_note_title": "Actors and performers' sacred blessing shrine"
                }
            ]
        },
        {
            "id": "shimokitazawa-analog-tapes",
            "district_id": "shimokitazawa",
            "title": "Analog Shimokitazawa: Nel-Drip Coffee & Underground Tapes",
            "japanese_title": "アナログ下北沢：深煎りネルドリップと自主制作カセット",
            "curator_name": "Yuka Endo",
            "curator_role": "Indie Musician & Vintage Selector",
            "curator_avatar": "https://images.unsplash.com/photo-1517841905240-472988babdf9?auto=format&fit=crop&w=150&q=80",
            "curator_bio": "Playing bass in underground Tokyo clubs since 2016. Shimokita is the last sanctuary of pure DIY youth culture.",
            "summary": "Walk the railway track park, discover cassette label shops, and sit in smoke-free vintage cafes where time completely stops.",
            "cover_image": "https://images.unsplash.com/photo-1461360370896-922624d12aa1?auto=format&fit=crop&w=600&q=80",
            "dispersion_score": 98,
            "stops_count": 3,
            "unlocked_by_count": 174,
            "tip_amount_yen": 300,
            "stops": [
                {
                    "id": "sk-stop-1",
                    "title": "Café Trois Chambres",
                    "japanese_title": "カフェ・トロワ・シャンブル",
                    "lat": 35.6614,
                    "lng": 139.6682,
                    "category": "Food",
                    "insider_tip": "Order the 'Niel-Drip Dark Blend' and cheesecake. Dark mahogany wood, Miles Davis vinyl, warm amber lighting.",
                    "photo_url": "https://images.unsplash.com/photo-1447933601403-0c6688de566e?auto=format&fit=crop&w=500&q=80",
                    "crowd_level": "Quiet & Secret",
                    "audio_note_title": "The art of aged coffee beans in Shimokita"
                },
                {
                    "id": "sk-stop-2",
                    "title": "Waltz Cassette & Boombox Sanctuary",
                    "japanese_title": "ワルツ カセットテープ専門店",
                    "lat": 35.6628,
                    "lng": 139.6662,
                    "category": "Vinyl / Music",
                    "insider_tip": "Thousands of vintage cassettes from around the globe, fully playable on serviced portable Walkmans.",
                    "photo_url": "https://images.unsplash.com/photo-1546707012-c46675f12716?auto=format&fit=crop&w=500&q=80",
                    "crowd_level": "Quiet & Secret",
                    "audio_note_title": "Why physical analog tape is reviving Tokyo"
                },
                {
                    "id": "sk-stop-3",
                    "title": "Flash Disc Ranch (Hidden 2F Record Loft)",
                    "japanese_title": "フラッシュディスクランチ",
                    "lat": 35.6610,
                    "lng": 139.6688,
                    "category": "Vinyl / Music",
                    "insider_tip": "Climb the narrow metal stairway with CD sleeves stapled to the wall. Cheap 45s and funk gems galore.",
                    "photo_url": "https://images.unsplash.com/photo-1483412033650-1015ddeb83d1?auto=format&fit=crop&w=500&q=80",
                    "crowd_level": "Low Crowd",
                    "audio_note_title": "Crate digging secrets from DJ Flash"
                }
            ]
        }
    ]
    
    for gb in guidebooks:
        cursor.execute("""
        INSERT INTO guidebooks (
            id, district_id, title, japanese_title, curator_name, curator_role, curator_avatar,
            curator_bio, summary, cover_image, dispersion_score, stops_count, unlocked_by_count,
            tip_amount_yen, stops_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            gb["id"], gb["district_id"], gb["title"], gb["japanese_title"], gb["curator_name"],
            gb["curator_role"], gb["curator_avatar"], gb["curator_bio"], gb["summary"],
            gb["cover_image"], gb["dispersion_score"], gb["stops_count"], gb["unlocked_by_count"],
            gb["tip_amount_yen"], json.dumps(gb["stops"])
        ))
        
    # 2. Seed Live Commons Chat Messages
    chat_seed = [
        # Shibuya Commons
        ("shibuya", "Kenji Sato (Curator)", "Local Resident", "のんべい横丁の『きく』、いま2席だけ空いてるよ！", "ja", "At Nonbei Yokocho's 'Kiku', 2 seats just opened up right now!", "en", "queue", (now - timedelta(minutes=4)).isoformat(), 14, 1),
        ("shibuya", "Midnight Drifter #204", "Wanderer", "ハチ公前、急に雨降ってきた。地下道に入った方がいいよ。", "ja", "Sudden rain started at Hachiko. Better head down into the underground passage.", "en", "rain", (now - timedelta(minutes=11)).isoformat(), 9, 0),
        ("shibuya", "Elena (Munich)", "Wanderer", "Is the line long at Hachiko ramen right now?", "en", "ハチ公前のラーメン屋、いま行列どのくらいですか？", "ja", "queue", (now - timedelta(minutes=16)).isoformat(), 5, 0),
        ("shibuya", "Takuya (Shibuya Keeper)", "Neighborhood Keeper", "いま待ち時間は10分くらい。回転早いからすぐ入れますよ！", "ja", "Wait time right now is only about 10 minutes. Fast turnover, you'll get in quickly!", "en", "queue", (now - timedelta(minutes=14)).isoformat(), 12, 1),
        ("shibuya", "Solar Voyager #55", "Wanderer", "今、センター街のタワーレコード前、ゲリラライブやってて凄い人だかり！", "ja", "Right now in front of Tower Records on Center-gai, there's a surprise street gig and a huge crowd!", "en", "festival", (now - timedelta(minutes=2)).isoformat(), 23, 0),
        
        # Harajuku Commons
        ("harajuku", "Aoi Takahashi (Curator)", "Local Resident", "キャットストリート奥のコーヒースタンド、今日限定のエチオピア豆出してる☕", "ja", "The coffee stand deep in Cat Street has limited Ethiopian roast beans today ☕", "en", "cafe", (now - timedelta(minutes=25)).isoformat(), 18, 1),
        ("harajuku", "Liam (Sydney)", "Wanderer", "Is Cat Street crowded right now? Looking for quiet courtyard.", "en", "キャットストリートは今混んでますか？静かな中庭を探しています。", "ja", "cafe", (now - timedelta(minutes=20)).isoformat(), 4, 0),
        ("harajuku", "Harajuku Echo #91", "Wanderer", "明治通りの裏道、静かで落ち着く隠れ家カフェ見つけた。電源Wi-Fiあります。", "ja", "Found a quiet secret hideaway cafe behind Meiji-dori. Has power outlets and fast Wi-Fi.", "en", "cafe", (now - timedelta(minutes=15)).isoformat(), 15, 0),

        # Shinjuku Commons
        ("shinjuku", "Hiroshi Mori (Curator)", "Local Resident", "ゴールデン街1番街、今夜はジャズのレコード流れてて最高の雰囲気。チャージなし！", "ja", "Golden Gai 1-chome has vintage jazz records playing tonight, vibe is unreal. No cover charge!", "en", "festival", (now - timedelta(minutes=8)).isoformat(), 31, 1),
        ("shinjuku", "Chloe (Montreal)", "Wanderer", "Any recommended bars in Golden Gai where English is spoken?", "en", "新宿ゴールデン街で、英語が通じるおすすめのバーはありますか？", "ja", "general", (now - timedelta(minutes=30)).isoformat(), 7, 0),
        ("shinjuku", "Master Ken (Bar 3F)", "Neighborhood Keeper", "『Albatross』か『Open Book』が親切で外国人ウェルカムだよ。レモンサワーが絶品！", "ja", "Try 'Albatross' or 'Open Book' - very friendly and traveler-welcoming. The craft lemon sour is top tier!", "en", "general", (now - timedelta(minutes=27)).isoformat(), 28, 1),

        # Shimokitazawa Commons
        ("shimokitazawa", "Yuka Endo (Curator)", "Local Resident", "下北沢のヴィンテージ古着屋、南口で半額セールやってる！", "ja", "Shimokitazawa vintage shop by the South Exit is having an unannounced 50% flash sale!", "en", "alert", (now - timedelta(minutes=45)).isoformat(), 22, 1),
        ("shimokitazawa", "Mateo (Madrid)", "Wanderer", "Looking for a quiet kissaten in Shimokitazawa where I can read a book.", "en", "下北沢で落ち着いて本が読める喫茶店を探しています。", "ja", "cafe", (now - timedelta(minutes=40)).isoformat(), 6, 0),
        ("shimokitazawa", "Analog Citizen #12", "Wanderer", "『カフェ・トロワ・シャンブル』がおすすめ。オールドビーンズの深煎りネルドリップが染みます。", "ja", "I recommend 'Café Trois Chambres'. Their dark roast aged-bean nel-drip coffee is sublime.", "en", "cafe", (now - timedelta(minutes=35)).isoformat(), 19, 0),
    ]
    
    for row in chat_seed:
        cursor.execute("""
        INSERT INTO chat_messages (
            district_id, user_handle, user_badge, original_text, original_lang,
            translated_text, target_lang, tag, created_at, upvotes, is_resident_verified
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, row)
        
    # 3. Seed Spatial Anchor Notes (The Digital Guestbook)
    # Note: Shibuya default coords is (35.6595, 139.7005).
    # Some notes are located ~15-25m away (UNLOCKED immediately), some ~60-180m away (LOCKED until walking closer).
    guestbook_seed = [
        # Unlocked anchor near Shibuya center (approx 18m away)
        {
            "district_id": "shibuya",
            "author_handle": "Elena & Jun",
            "author_origin": "Berlin / Kyoto",
            "lat": 35.6596,
            "lng": 139.7006,
            "location_name": "Shibuya Scramble Underpass",
            "memory_text": "We stood under this neon awning on an October night while a sudden autumn thunderstorm cleared the crossing. For five minutes, Shibuya was completely silent except for the rain hitting the asphalt. Cherish this stillness.",
            "category": "memory",
            "photo_url": "https://images.unsplash.com/photo-1542051841857-5f90071e7989?auto=format&fit=crop&w=600&q=80",
            "unlock_radius_m": 45.0,
            "created_at": (now - timedelta(days=2)).strftime("%b %d, %Y • 23:42"),
            "epoch_category": "recent",
            "resonances": 47
        },
        # Unlocked anchor at Nonbei entrance (approx 30m away)
        {
            "district_id": "shibuya",
            "author_handle": "Kenji Sato",
            "author_origin": "Shibuya Local (Resident)",
            "lat": 35.6597,
            "lng": 139.7003,
            "location_name": "Nonbei Yokocho North Archway",
            "memory_text": "The wooden poles here were salvaged from post-war timber in 1951. If you run your hand along the pillar by the 2nd lantern, you can still feel the carpenter's chisel marks. Don't take flash photography; just breathe the charcoal smoke.",
            "category": "historical_echo",
            "photo_url": "https://images.unsplash.com/photo-1579027989536-b7b1f875659b?auto=format&fit=crop&w=600&q=80",
            "unlock_radius_m": 40.0,
            "created_at": "Autumn 2024 • 1 Year Ago",
            "epoch_category": "1_year_ago",
            "resonances": 182
        },
        # Locked anchor further down Dogenzaka (approx 160m away, requires walking)
        {
            "district_id": "shibuya",
            "author_handle": "Marcus Thorne",
            "author_origin": "London, UK",
            "lat": 35.6582,
            "lng": 139.6988,
            "location_name": "Secret Stairwell to Lion Kissaten",
            "memory_text": "🔒 [LOCKED MEMORY CAPSULE] Stand directly on the steps of the lion statue to unlock. The interior is a two-story cathedral dedicated purely to European orchestral vinyl. Speaking is strictly forbidden. The coffee takes 20 minutes to brew.",
            "category": "secret_tip",
            "photo_url": "https://images.unsplash.com/photo-1511671782779-c97d3d27a1d4?auto=format&fit=crop&w=600&q=80",
            "unlock_radius_m": 35.0,
            "created_at": "May 14, 2023 • Time-Travel Anchor",
            "epoch_category": "time_travel",
            "resonances": 310
        },
        # Locked anchor at Shibuya Stream footbridge (approx 210m away)
        {
            "district_id": "shibuya",
            "author_handle": "Hana & Sora",
            "author_origin": "Tokyo, Japan",
            "lat": 35.6578,
            "lng": 139.7028,
            "location_name": "Shibuya Stream Water Reflection",
            "memory_text": "🔒 [LOCKED MEMORY CAPSULE] Walk to the edge of the daylight canal. We said our vows here right as the midnight bell chimed across the Yamanote line.",
            "category": "memory",
            "photo_url": "https://images.unsplash.com/photo-1503899036084-c55cdd92da26?auto=format&fit=crop&w=600&q=80",
            "unlock_radius_m": 30.0,
            "created_at": "Dec 31, 2021 • Time-Travel Anchor",
            "epoch_category": "time_travel",
            "resonances": 254
        },
        # Harajuku anchor
        {
            "district_id": "harajuku",
            "author_handle": "Sophie Martin",
            "author_origin": "Paris, France",
            "lat": 35.6692,
            "lng": 139.7076,
            "location_name": "Cat Street Narrow Alley Bench",
            "memory_text": "Sitting here with iced black coffee while vintage Honda Super Cubs rolled by. The gentlest corner in all of Tokyo. Look up at the ivy crawling over the 1970s modernist concrete balcony.",
            "category": "memory",
            "photo_url": "https://images.unsplash.com/photo-1490481651871-ab68de25d43d?auto=format&fit=crop&w=600&q=80",
            "unlock_radius_m": 40.0,
            "created_at": (now - timedelta(hours=3)).strftime("%b %d, %Y • %H:%M"),
            "epoch_category": "live",
            "resonances": 39
        },
        # Shinjuku Golden Gai anchor
        {
            "district_id": "shinjuku",
            "author_handle": "David K.",
            "author_origin": "Chicago, IL",
            "lat": 35.6939,
            "lng": 139.7046,
            "location_name": "Golden Gai 3-Chome Corner Lantern",
            "memory_text": "Met an 82-year-old scriptwriter who showed me handwritten notes from Akira Kurosawa's assistant. You cannot buy this on any tour booking site. Speak quietly, drink what the master pours, and be grateful for the roof over your head.",
            "category": "historical_echo",
            "photo_url": "https://images.unsplash.com/photo-1514933651103-005eec06c04b?auto=format&fit=crop&w=600&q=80",
            "unlock_radius_m": 35.0,
            "created_at": "Autumn 2025 • 1 Year Ago",
            "epoch_category": "1_year_ago",
            "resonances": 412
        },
        # Shimokitazawa anchor
        {
            "district_id": "shimokitazawa",
            "author_handle": "Ken & Nao",
            "author_origin": "Osaka, Japan",
            "lat": 35.6619,
            "lng": 139.6676,
            "location_name": "Old Railroad Tracks Plaza",
            "memory_text": "Before the train line moved underground, the crossing gates would ring here for 40 minutes an hour. Now children draw with chalk and jazz musicians busk in the twilight. Tokyo changes, but its spirit stays warm.",
            "category": "memory",
            "photo_url": "https://images.unsplash.com/photo-1461360370896-922624d12aa1?auto=format&fit=crop&w=600&q=80",
            "unlock_radius_m": 40.0,
            "created_at": (now - timedelta(hours=6)).strftime("%b %d, %Y • %H:%M"),
            "epoch_category": "live",
            "resonances": 65
        }
    ]
    
    for note in guestbook_seed:
        cursor.execute("""
        INSERT INTO guestbook_notes (
            district_id, author_handle, author_origin, lat, lng, location_name,
            memory_text, category, photo_url, unlock_radius_m, created_at,
            epoch_category, resonances
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            note["district_id"], note["author_handle"], note["author_origin"],
            note["lat"], note["lng"], note["location_name"], note["memory_text"],
            note["category"], note["photo_url"], note["unlock_radius_m"],
            note["created_at"], note["epoch_category"], note["resonances"]
        ))
        
    conn.commit()

# Database Query Functions

def get_districts() -> List[District]:
    return TOKYO_DISTRICTS

def get_district_by_id(district_id: str) -> Optional[District]:
    for d in TOKYO_DISTRICTS:
        if d.id == district_id:
            return d
    return None

def get_chat_messages(district_id: str, limit: int = 50) -> List[Dict[str, Any]]:
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("""
    SELECT id, district_id, user_handle, user_badge, original_text, original_lang,
           translated_text, target_lang, tag, created_at, upvotes, is_resident_verified
    FROM chat_messages
    WHERE district_id = ?
    ORDER BY id ASC
    LIMIT ?
    """, (district_id, limit))
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]

def add_chat_message(district_id: str, user_handle: str, user_badge: str,
                     original_text: str, original_lang: str, translated_text: str,
                     target_lang: str, tag: str, is_resident_verified: bool = False) -> Dict[str, Any]:
    conn = get_db()
    cursor = conn.cursor()
    now_str = datetime.now(timezone.utc).isoformat()
    cursor.execute("""
    INSERT INTO chat_messages (
        district_id, user_handle, user_badge, original_text, original_lang,
        translated_text, target_lang, tag, created_at, upvotes, is_resident_verified
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
    """, (
        district_id, user_handle, user_badge, original_text, original_lang,
        translated_text, target_lang, tag, now_str, 1 if is_resident_verified else 0
    ))
    new_id = cursor.lastrowid
    conn.commit()
    conn.close()
    
    return {
        "id": new_id,
        "district_id": district_id,
        "user_handle": user_handle,
        "user_badge": user_badge,
        "original_text": original_text,
        "original_lang": original_lang,
        "translated_text": translated_text,
        "target_lang": target_lang,
        "tag": tag,
        "created_at": now_str,
        "upvotes": 0,
        "is_resident_verified": is_resident_verified
    }

def upvote_chat_message(msg_id: int) -> int:
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("UPDATE chat_messages SET upvotes = upvotes + 1 WHERE id = ?", (msg_id,))
    cursor.execute("SELECT upvotes FROM chat_messages WHERE id = ?", (msg_id,))
    row = cursor.fetchone()
    count = row[0] if row else 0
    conn.commit()
    conn.close()
    return count

def get_guidebooks(district_id: Optional[str] = None) -> List[Dict[str, Any]]:
    conn = get_db()
    cursor = conn.cursor()
    if district_id:
        cursor.execute("SELECT * FROM guidebooks WHERE district_id = ?", (district_id,))
    else:
        cursor.execute("SELECT * FROM guidebooks")
    rows = cursor.fetchall()
    conn.close()
    
    result = []
    for r in rows:
        d = dict(r)
        d["stops"] = json.loads(d["stops_json"])
        del d["stops_json"]
        result.append(d)
    return result

def get_guidebook_by_id(guidebook_id: str) -> Optional[Dict[str, Any]]:
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM guidebooks WHERE id = ?", (guidebook_id,))
    row = cursor.fetchone()
    conn.close()
    if not row:
        return None
    d = dict(row)
    d["stops"] = json.loads(d["stops_json"])
    del d["stops_json"]
    return d

def tip_guidebook_curator(guidebook_id: str, amount_yen: int = 300) -> Dict[str, Any]:
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("""
    UPDATE guidebooks
    SET unlocked_by_count = unlocked_by_count + 1
    WHERE id = ?
    """, (guidebook_id,))
    cursor.execute("SELECT unlocked_by_count, curator_name FROM guidebooks WHERE id = ?", (guidebook_id,))
    row = cursor.fetchone()
    conn.commit()
    conn.close()
    return {
        "status": "success",
        "guidebook_id": guidebook_id,
        "curator_name": row[1] if row else "Curator",
        "unlocked_by_count": row[0] if row else 0,
        "amount_tipped": amount_yen
    }

def add_guidebook(district_id: str, title: str, japanese_title: str,
                  curator_name: str, curator_role: str, curator_avatar: str,
                  curator_bio: str, summary: str, cover_image: str,
                  dispersion_score: int, stops: list, tip_amount_yen: int = 300) -> Dict[str, Any]:
    conn = get_db()
    cursor = conn.cursor()
    gb_id = f"{district_id}-{int(datetime.now(timezone.utc).timestamp())}"
    cursor.execute("""
    INSERT INTO guidebooks (
        id, district_id, title, japanese_title, curator_name, curator_role, curator_avatar,
        curator_bio, summary, cover_image, dispersion_score, stops_count, unlocked_by_count,
        tip_amount_yen, stops_json
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
    """, (
        gb_id, district_id, title, japanese_title, curator_name, curator_role,
        curator_avatar or "https://images.unsplash.com/photo-1535713875002-d1d0cf377fde?auto=format&fit=crop&w=150&q=80",
        curator_bio, summary,
        cover_image or "https://images.unsplash.com/photo-1503899036084-c55cdd92da26?auto=format&fit=crop&w=600&q=80",
        dispersion_score, len(stops), tip_amount_yen, json.dumps(stops)
    ))
    conn.commit()
    conn.close()
    return {
        "id": gb_id,
        "district_id": district_id,
        "title": title,
        "japanese_title": japanese_title,
        "curator_name": curator_name,
        "curator_role": curator_role,
        "curator_avatar": curator_avatar,
        "curator_bio": curator_bio,
        "summary": summary,
        "cover_image": cover_image,
        "dispersion_score": dispersion_score,
        "stops_count": len(stops),
        "unlocked_by_count": 0,
        "tip_amount_yen": tip_amount_yen,
        "stops": stops
    }

def get_guestbook_notes(user_lat: float, user_lng: float,
                        district_id: Optional[str] = None,
                        epoch: Optional[str] = None,
                        category: Optional[str] = None,
                        sort: Optional[str] = "distance_asc") -> List[Dict[str, Any]]:
    conn = get_db()
    cursor = conn.cursor()
    
    query = "SELECT * FROM guestbook_notes WHERE 1=1"
    params = []
    if district_id:
        query += " AND district_id = ?"
        params.append(district_id)
    if epoch and epoch != "all":
        query += " AND epoch_category = ?"
        params.append(epoch)
    if category and category != "all":
        query += " AND category = ?"
        params.append(category)
        
    query += " ORDER BY id DESC"
    cursor.execute(query, params)
    rows = cursor.fetchall()
    conn.close()
    
    notes = []
    for r in rows:
        n = dict(r)
        # Compute exact spatial distance from current user coordinates
        dist = haversine_distance_meters(user_lat, user_lng, n["lat"], n["lng"])
        n["distance_m"] = round(dist, 1)
        # Determine if note is physically unlocked
        is_unlocked = dist <= n["unlock_radius_m"]
        n["is_unlocked"] = is_unlocked
        
        # If locked, redact the memory text for zero-knowledge spatial enforcement!
        if not is_unlocked:
            n["display_text"] = f"🔒 Spatial Anchor Locked • Stand within {int(n['unlock_radius_m'])}m of {n['location_name']} to decrypt this memory."
        else:
            n["display_text"] = n["memory_text"]
            
        notes.append(n)
        
    # Sort notes according to requested sort option
    if sort == "distance_asc":
        notes.sort(key=lambda x: x["distance_m"])
    elif sort == "distance_desc":
        notes.sort(key=lambda x: x["distance_m"], reverse=True)
    elif sort == "resonances":
        notes.sort(key=lambda x: x.get("resonances", 0), reverse=True)
    elif sort == "newest":
        notes.sort(key=lambda x: x["id"], reverse=True)
        
    return notes

def add_guestbook_note(district_id: str, author_handle: str, author_origin: str,
                       lat: float, lng: float, location_name: str, memory_text: str,
                       category: str, photo_url: Optional[str] = None,
                       unlock_radius_m: float = 40.0) -> Dict[str, Any]:
    conn = get_db()
    cursor = conn.cursor()
    now_str = datetime.now(timezone.utc).strftime("%b %d, %Y • %H:%M")
    cursor.execute("""
    INSERT INTO guestbook_notes (
        district_id, author_handle, author_origin, lat, lng, location_name,
        memory_text, category, photo_url, unlock_radius_m, created_at,
        epoch_category, resonances
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'live', 1)
    """, (
        district_id, author_handle, author_origin, lat, lng, location_name,
        memory_text, category, photo_url, unlock_radius_m, now_str
    ))
    new_id = cursor.lastrowid
    conn.commit()
    conn.close()
    
    return {
        "id": new_id,
        "district_id": district_id,
        "author_handle": author_handle,
        "author_origin": author_origin,
        "lat": lat,
        "lng": lng,
        "location_name": location_name,
        "memory_text": memory_text,
        "category": category,
        "photo_url": photo_url,
        "unlock_radius_m": unlock_radius_m,
        "created_at": now_str,
        "epoch_category": "live",
        "resonances": 1,
        "is_unlocked": True,
        "distance_m": 0.0,
        "display_text": memory_text
    }

def resonate_guestbook_note(note_id: int) -> int:
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("UPDATE guestbook_notes SET resonances = resonances + 1 WHERE id = ?", (note_id,))
    cursor.execute("SELECT resonances FROM guestbook_notes WHERE id = ?", (note_id,))
    row = cursor.fetchone()
    count = row[0] if row else 0
    conn.commit()
    conn.close()
    return count
