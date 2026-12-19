"""Seed users, merchant owner accounts and friendships (fixed IDs, ARCHITECTURE §6).

The `merchants` rows (m_kamo, ...) are seeded by the discover feature; here we
only create the owner user accounts (u_m_*), homed at their shop's area.
insert_users / insert_friendships also seed the second cast (kanto/people.py).
Every seed user gets a username (usernames.demo_username: u_an -> "an") and no
password_hash: that marks a demo account, which only demo login signs in.
"""
from typing import Sequence, Tuple

from ..core.db import Connection
from ..core.seeding import SEED_CREATED_AT, insert_rows, table_is_empty
from ..features.users.usernames import demo_username

USER_COLUMNS = ("id", "account_type", "display_name", "avatar", "color",
                "home_label", "home_lat", "home_lng", "bio", "created_at", "username",
                "is_developer")

# Developer accounts (ARCHITECTURE §4 "Developer accounts"): they keep the development
# tools. Every other seed user, like every new account, is a normal user.
DEVELOPER_IDS = frozenset({"u_an", "u_mika", "u_sora", "u_megan", "u_sam"})

# (id, account_type, display_name, avatar, color, home_label, home_lat, home_lng, bio)
USERS = [
    ("u_an", "member", "An", "🐰", "#2563eb",
     "Tokyo · Shimokitazawa", 35.6618, 139.6675,
     "Shimokita local. Vintage, coffee, quiet back alleys."),
    ("u_jay", "member", "Jay", "🧢", "#ea580c",
     "Taipei", 25.0330, 121.5654, "From Taipei. Solo trips and late-night ramen."),
    ("u_mika", "member", "Mika", "🌸", "#db2777",
     "Kyoto · Demachiyanagi", 35.0300, 135.7720,
     "Kyoto born and raised. The Kamo River is my backyard."),
    ("u_leo", "member", "Leo", "🎸", "#16a34a",
     "Osaka", 34.6937, 135.5023, "Osaka. Weekend trips anywhere."),
    # Strangers to An (no friendships): they leave PUBLIC capsules for the
    # "Show strangers' capsules" switch in Footprints.
    ("u_sora", "member", "Sora", "🛹", "#0891b2",
     "Tokyo · Shimokitazawa", 35.6627, 139.6601,
     "Daita kid. Skateboard, records, every shortcut."),
    ("u_noor", "member", "Noor", "🎒", "#9333ea",
     "Kuala Lumpur", 3.1390, 101.6869, "Slow traveler from KL. I leave notes wherever I stay."),
    ("u_elena", "member", "Elena", "📷", "#ca8a04",
     "Barcelona", 41.3874, 2.1686, "Photographer, Barcelona. Came to Kyoto for a week, stayed a month."),
    ("u_m_kamo", "merchant", "Kamo Pour-Over Coffee (owner)", "☕", "#0f766e",
     "Kyoto · Demachiyanagi", 35.0295, 135.7712, "Tiny pour-over bar by the Kamo delta."),
    ("u_m_nishijin", "merchant", "Nishijin Machiya Tea House (owner)", "🍵", "#7c3aed",
     "Kyoto · Nishijin", 35.0338, 135.7478, "Tea in a 100-year-old machiya."),
    ("u_m_onomichi", "merchant", "Onomichi Slope Books (owner)", "📚", "#b45309",
     "Onomichi", 34.4093, 133.2046, "Used books halfway up the hill. More cats than customers."),
    ("u_m_shimokita", "merchant", "Shimokita Vintage & Vinyl (owner)", "💿", "#be123c",
     "Tokyo · Shimokitazawa", 35.6612, 139.6680, "Vintage clothes and records, down a Shimokita lane."),
    ("u_m_fushimi", "merchant", "Inari Lane Sake Kitchen (owner)", "🍶", "#9a3412",
     "Kyoto · Fushimi Inari", 34.9668, 135.7703, "Fushimi sake and small plates, one lane from the shrine."),
]

# Stored in both directions.
FRIEND_PAIRS = [("u_an", "u_jay"), ("u_an", "u_mika"), ("u_jay", "u_mika")]


def insert_users(conn: Connection, users: Sequence[tuple], skip_existing: bool = False) -> None:
    """Users given as (id, account_type, display_name, avatar, color, home_label, home_lat,
    home_lng, bio). is_developer follows DEVELOPER_IDS."""
    insert_rows(conn, "users", USER_COLUMNS,
                [u + (SEED_CREATED_AT, demo_username(u[0]), u[0] in DEVELOPER_IDS) for u in users],
                skip_existing)


def insert_friendships(conn: Connection, pairs: Sequence[Tuple[str, str]]) -> None:
    """Each pair is stored in both directions."""
    both = list(pairs) + [(b, a) for a, b in pairs]
    insert_rows(conn, "friendships", ("user_id", "friend_id", "created_at"),
                [(a, b, SEED_CREATED_AT) for a, b in both], skip_existing=True)


def seed(conn: Connection) -> None:
    if not table_is_empty(conn, "users"):
        return  # already seeded
    insert_users(conn, USERS)
    insert_friendships(conn, FRIEND_PAIRS)
