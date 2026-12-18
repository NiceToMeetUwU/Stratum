"""Second demo cast: a lively nearby chat at the three new presets.

Like the first cast's chat seed, times are relative to when the seed runs and roles are
snapshotted with role_service (locals answer, travelers ask, merchants are merchants).
Questions and answers paraphrase docs/research/areas/*.md section 4.
"""
import math
from datetime import datetime, timedelta, timezone

from ...core.areas import area_label_for, preset_by_id
from ...core.db import Connection
from ...core.ids import new_id, to_iso
from ...features.users import role_service

OOKAYAMA = preset_by_id("tokyo_ookayama")
JIYUGAOKA = preset_by_id("tokyo_jiyugaoka")
FUNABASHI = preset_by_id("funabashi")

# (center, author, metres north, metres east, minutes ago, body)
MESSAGES = [
    # ---- Ookayama + Senzoku-ike ----
    (OOKAYAMA, "u_sam", 150, -60, 200,
     "Hi! Walking from Ookayama to Senzoku-ike. Anything worth a detour on the way?"),
    (OOKAYAMA, "u_haru", -500, 600, 196,
     "Take the small street north of the station and look for the steps down to Shimizukubo Benzaiten: "
     "a spring and a little waterfall. Go in daylight, they switch the water off in the evening."),
    (OOKAYAMA, "u_sam", 420, 10, 160, "Found it. Can't believe that's hiding behind a row of houses 🙏"),
    (OOKAYAMA, "u_m_ookayama", 240, 0, 140,
     "Hillside Sourdough: walnut loaves just out of the oven. Students, show your ID for the lab-coat "
     "discount 🥖"),
    (OOKAYAMA, "u_tomas", -250, -150, 115,
     "Cafeteria already closed 😩 Anything decent and cheap near the north exit right now?"),
    (OOKAYAMA, "u_haru", -470, 620, 111,
     "The set-meal place halfway up the north shopping street does lunch until three. And the butcher "
     "fries croquettes to order."),
    (OOKAYAMA, "u_megan", 60, 20, 80,
     "Visiting from Funabashi. Where's the best place to watch the sunset over the pond?"),
    (OOKAYAMA, "u_tomas", -240, -140, 76,
     "East side boardwalk at Senzoku-ike. Get there twenty minutes before sunset and stay on the "
     "boardwalk, not the bridge."),
    (OOKAYAMA, "u_haru", -560, 640, 30, "Boats are out today, the wind has dropped. Swan boats go fast on fine afternoons."),
    # ---- Jiyugaoka + Kuhonbutsu ----
    (JIYUGAOKA, "u_sam", 50, 40, 230, "Is Kuhonbutsu walkable from here, or should I take the train?"),
    (JIYUGAOKA, "u_yui", -300, 150, 226,
     "Easy walk! Follow the greenway west from the south exit, past Nekojarashi Park. 10 to 15 minutes, "
     "flat all the way."),
    (JIYUGAOKA, "u_m_jiyugaoka", 180, 30, 170,
     "Sunset Lane Chestnut Atelier: the chestnut Mont Blanc tart is back today, 30 pieces only 🌰"),
    (JIYUGAOKA, "u_megan", 20, 80, 150, "Where can I sit and eat takeout? Every bench on the greenway is full"),
    (JIYUGAOKA, "u_kenji", 200, 120, 146,
     "Try Kumano Shrine, three minutes north. There's a bench by the ginkgo. Take your trash home, "
     "there are almost no bins in town."),
    (JIYUGAOKA, "u_tomas", 40, 60, 95, "Is the Hikari-gai arcade open today? Need rice, and Kenji said to come by"),
    (JIYUGAOKA, "u_kenji", 210, 110, 91,
     "Open! Only Wednesdays are closed. Second shop from the station end, I'll put the kettle on"),
    (JIYUGAOKA, "u_sam", -260, -820, 45,
     "Got off at Kuhonbutsu Station and my door didn't open?! Had to ride one more stop 😅"),
    (JIYUGAOKA, "u_yui", -320, 160, 41,
     "Classic! The platform is shorter than the train. Move toward the Oimachi end before Kuhonbutsu."),
    # ---- Funabashi ----
    (FUNABASHI, "u_tomas", -60, 120, 250, "Can I walk to the clam-digging beach from Funabashi Station?"),
    (FUNABASHI, "u_megan", -150, 250, 246,
     "Sadly no. Take the bus from Keisei Funabashi to the seaside park. And buy tickets at a 7-Eleven "
     "beforehand, there's no ticket desk at the gate."),
    (FUNABASHI, "u_m_funabashi", -420, 430, 200,
     "Ebigawa Chowder Stand: hon-binos chowder with Funabashi carrots today. Bring your own cup and the "
     "bread is free 🐚"),
    (FUNABASHI, "u_sam", 80, 0, 160, "Breakfast recommendations? Ideally seafood, ideally now"),
    (FUNABASHI, "u_daichi", 400, 1000, 156,
     "The canteens in the wholesale market, fifteen minutes along the river. Go after 8, once the "
     "buyers have left."),
    (FUNABASHI, "u_aoi", -1300, -100, 120,
     "Boats are back in, it was rough this morning. If you're heading to the fishers' shop at the port, "
     "call first: there isn't much today."),
    (FUNABASHI, "u_tomas", -70, 130, 70, "What's actually local food here? Not chain stuff"),
    (FUNABASHI, "u_megan", -140, 260, 66,
     "Hon-binos clams steamed in sake, sauce ramen (yes, Worcester sauce, trust me) and a komatsuna "
     "highball if you're brave"),
    (FUNABASHI, "u_daichi", 350, 950, 25,
     "Heads up: the south exit is busy with touts tonight. Just keep walking, the main street is fine."),
]


def _offset(lat: float, lng: float, north_m: float, east_m: float):
    """Shift a point by metres north / east (small distances)."""
    dlat = north_m / 111320.0
    dlng = east_m / (111320.0 * math.cos(math.radians(lat)))
    return round(lat + dlat, 6), round(lng + dlng, 6)


def seed(conn: Connection) -> None:
    users = {r["id"]: dict(r) for r in conn.execute("SELECT * FROM users")}
    now = datetime.now(timezone.utc)
    rows = []
    for center, user_id, north_m, east_m, minutes_ago, body in MESSAGES:
        lat, lng = _offset(center["lat"], center["lng"], north_m, east_m)
        rows.append((
            new_id("msg"), user_id, body, lat, lng, area_label_for(lat, lng),
            role_service.role_for(conn, users[user_id], lat, lng),
            to_iso(now - timedelta(minutes=minutes_ago)),
        ))
    conn.executemany(
        "INSERT INTO chat_messages (id, user_id, body, lat, lng, area_label, author_role, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        rows,
    )
