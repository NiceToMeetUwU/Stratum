"""Second demo cast: people, merchant owners, friendships (ARCHITECTURE §6, "Second cast").

Homes are in Ookayama, Jiyugaoka and Funabashi (docs/research/areas/). Nobody here is a
friend of An: her friend list is part of the first demo story, and the two casts only
meet as strangers (public capsules, the nearby chat).
"""
from ...core.db import Connection

SEED_CREATED_AT = "2023-01-01T00:00:00Z"

# (id, account_type, display_name, avatar, color, home_label, home_lat, home_lng, bio)
USERS = [
    ("u_tomas", "member", "Tomás", "🔬", "#0d9488",
     "Tokyo · Ookayama", 35.6105, 139.6878,
     "Exchange student from Valencia in a materials lab at Science Tokyo. Ranks every bakery in Ookayama."),
    ("u_haru", "member", "Haru", "🦆", "#65a30d",
     "Tokyo · Senzoku-ike", 35.6035, 139.6935,
     "Has walked the Senzoku-ike loop every morning for thirty years. Counts the ducklings each May."),
    ("u_yui", "member", "Yui", "🧺", "#e11d48",
     "Tokyo · Jiyugaoka", 35.6046, 139.6700,
     "Two kids, one stroller, the greenway to Kuhonbutsu every morning. Knows which bakery sells out by eleven."),
    ("u_kenji", "member", "Kenji", "🍙", "#a16207",
     "Tokyo · Jiyugaoka", 35.6098, 139.6702,
     "Third generation at the family rice shop in the Hikari-gai arcade. Carries the shrine's mikoshi every September."),
    ("u_daichi", "member", "Daichi", "🚇", "#4f46e5",
     "Funabashi · Nishi-Funabashi", 35.7100, 139.9560,
     "Rides the Tozai Line to Otemachi every weekday. Calls himself a Chiba-dwelling Tokyoite, only half joking."),
    ("u_aoi", "member", "Aoi", "🌊", "#0284c7",
     "Funabashi", 35.6935, 139.9845,
     "Grew up in a nori-farming family at Funabashi port. Still out on the bay before six on winter mornings."),
    ("u_megan", "member", "Megan", "🍜", "#c2410c",
     "Funabashi", 35.6995, 139.9880,
     "English teacher from Manchester. Moved to Funabashi for a bigger room and stayed for the sauce ramen."),
    ("u_sam", "member", "Sam", "👟", "#475569",
     "Tokyo · Ochanomizu", 35.6996, 139.7650,
     "Lives in central Tokyo and spends weekends walking the neighbourhoods nobody puts on a list."),
    # Merchant owners (the merchants rows are seeded in places.py). All three shops are fictional.
    ("u_m_ookayama", "merchant", "Hillside Sourdough (owner)", "🥖", "#92400e",
     "Tokyo · Ookayama", 35.6098, 139.6858,
     "A tiny sourdough bakery on Ookayama's north shopping street. Opens at 7, sells out by 2."),
    ("u_m_jiyugaoka", "merchant", "Sunset Lane Chestnut Atelier (owner)", "🌰", "#78350f",
     "Tokyo · Jiyugaoka", 35.6095, 139.6688,
     "A chestnut-only patisserie on a side lane off Sunset Alley."),
    ("u_m_funabashi", "merchant", "Ebigawa Chowder Stand (owner)", "🐚", "#0e7490",
     "Funabashi", 35.6975, 139.9895,
     "Hon-binos clam chowder by the Ebi River, made with clams from the bay four kilometres away."),
]

# Stored in both directions. Three neighbourhood clusters joined by a few bridges.
FRIEND_PAIRS = [
    ("u_tomas", "u_haru"),     # the student and the retiree next door to the pond
    ("u_yui", "u_kenji"),      # Jiyugaoka neighbours
    ("u_daichi", "u_aoi"),     # Funabashi school friends
    ("u_daichi", "u_megan"),
    ("u_aoi", "u_megan"),
    ("u_tomas", "u_megan"),    # met at an English-language meetup
    ("u_tomas", "u_kenji"),    # Tomás buys his rice in the Hikari-gai arcade
    ("u_sam", "u_kenji"),
    ("u_sam", "u_daichi"),
]

# Pending requests (from, to, created_at): Haru met Yui at the Kuhonbutsu leaves.
FRIEND_REQUESTS = [("u_haru", "u_yui", "2025-12-02T03:00:00Z")]


def seed(conn: Connection) -> None:
    conn.executemany(
        "INSERT INTO users (id, account_type, display_name, avatar, color,"
        " home_label, home_lat, home_lng, bio, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
        [u + (SEED_CREATED_AT,) for u in USERS],
    )
    pairs = FRIEND_PAIRS + [(b, a) for a, b in FRIEND_PAIRS]
    conn.executemany(
        "INSERT INTO friendships (user_id, friend_id, created_at) VALUES (?, ?, ?)"
        " ON CONFLICT DO NOTHING",
        [(a, b, SEED_CREATED_AT) for a, b in pairs],
    )
    conn.executemany(
        "INSERT INTO friend_requests (from_user_id, to_user_id, created_at) VALUES (?, ?, ?)"
        " ON CONFLICT DO NOTHING",
        FRIEND_REQUESTS,
    )
