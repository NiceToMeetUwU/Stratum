"""Seed users, merchant owner accounts and friendships (fixed IDs, ARCHITECTURE §6).

The `merchants` rows (m_kamo, ...) are seeded by the discover feature; here we
only create the owner user accounts (u_m_*), homed at their shop's area.
"""
from ..core.db import Connection

SEED_CREATED_AT = "2023-01-01T00:00:00Z"

# (id, account_type, display_name, avatar, color, home_label, home_lat, home_lng, bio)
USERS = [
    ("u_an", "member", "An", "🐰", "#2563eb",
     "Tokyo · Shimokitazawa", 35.6618, 139.6675,
     "Lives in Shimokitazawa. Into vintage clothes, coffee and empty back alleys."),
    ("u_jay", "member", "Jay", "🧢", "#ea580c",
     "Taipei", 25.0330, 121.5654, "From Taipei. Walked Kyoto solo in autumn 2023."),
    ("u_mika", "member", "Mika", "🌸", "#db2777",
     "Kyoto · Demachiyanagi", 35.0300, 135.7720,
     "Born and raised in Kyoto. The Kamo River is my backyard."),
    ("u_leo", "member", "Leo", "🎸", "#16a34a",
     "Osaka", 34.6937, 135.5023, "Osaka-based. Weekend trips everywhere."),
    # Strangers to An (no friendships): they leave PUBLIC capsules for the
    # "Show strangers' capsules" switch in Footprints.
    ("u_sora", "member", "Sora", "🛹", "#0891b2",
     "Tokyo · Shimokitazawa", 35.6627, 139.6601,
     "Grew up in Daita. Skates to the record shops, knows every shortcut."),
    ("u_noor", "member", "Noor", "🎒", "#9333ea",
     "Kuala Lumpur", 3.1390, 101.6869, "Slow traveler from Kuala Lumpur. Leaves notes wherever she sleeps."),
    ("u_elena", "member", "Elena", "📷", "#ca8a04",
     "Barcelona", 41.3874, 2.1686, "Photographer from Barcelona. Came to Kyoto for a week, stayed a month."),
    ("u_m_kamo", "merchant", "Kamo Pour-Over Coffee (owner)", "☕", "#0f766e",
     "Kyoto · Demachiyanagi", 35.0295, 135.7712, "A tiny coffee bar by the Kamo River delta."),
    ("u_m_nishijin", "merchant", "Nishijin Machiya Tea House (owner)", "🍵", "#7c3aed",
     "Kyoto · Nishijin", 35.0338, 135.7478, "A tea house in a century-old machiya townhouse."),
    ("u_m_onomichi", "merchant", "Onomichi Slope Books (owner)", "📚", "#b45309",
     "Onomichi", 34.4093, 133.2046, "A used bookshop on the hillside. More cats than customers."),
    ("u_m_shimokita", "merchant", "Shimokita Vintage & Vinyl (owner)", "💿", "#be123c",
     "Tokyo · Shimokitazawa", 35.6612, 139.6680, "Vintage clothing and records, down a Shimokitazawa lane."),
    ("u_m_fushimi", "merchant", "Inari Lane Sake Kitchen (owner)", "🍶", "#9a3412",
     "Kyoto · Fushimi Inari", 34.9668, 135.7703, "A counter kitchen pouring Fushimi sake, one lane from the shrine."),
]

# Stored in both directions.
FRIEND_PAIRS = [("u_an", "u_jay"), ("u_an", "u_mika"), ("u_jay", "u_mika")]


def seed(conn: Connection) -> None:
    if conn.execute("SELECT 1 FROM users LIMIT 1").fetchone():
        return  # already seeded
    conn.executemany(
        "INSERT INTO users (id, account_type, display_name, avatar, color,"
        " home_label, home_lat, home_lng, bio, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [u + (SEED_CREATED_AT,) for u in USERS],
    )
    pairs = FRIEND_PAIRS + [(b, a) for a, b in FRIEND_PAIRS]
    conn.executemany(
        "INSERT INTO friendships (user_id, friend_id, created_at) VALUES (?, ?, ?)"
        " ON CONFLICT DO NOTHING",
        [(a, b, SEED_CREATED_AT) for a, b in pairs],
    )
