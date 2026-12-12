"""Seed users, merchant owner accounts and friendships (fixed IDs, ARCHITECTURE §6).

The `merchants` rows (m_kamo, ...) are seeded by the discover feature; here we
only create the owner user accounts (u_m_*), homed at their shop's area.
"""
import sqlite3

SEED_CREATED_AT = "2023-01-01T00:00:00Z"

# (id, account_type, display_name, avatar, color, home_label, home_lat, home_lng, bio)
USERS = [
    ("u_an", "member", "小安 An", "🐰", "#2563eb",
     "東京・下北沢", 35.6618, 139.6675, "住在下北沢，喜歡古著、咖啡和沒人去的小巷。"),
    ("u_jay", "member", "阿哲 Jay", "🧢", "#ea580c",
     "台北", 25.0330, 121.5654, "台北人。2023 秋天一個人走了一趟京都。"),
    ("u_mika", "member", "美香 Mika", "🌸", "#db2777",
     "京都・出町柳", 35.0300, 135.7720, "土生土長的京都人，鴨川是我家後院。"),
    ("u_leo", "member", "Leo", "🎸", "#16a34a",
     "大阪", 34.6937, 135.5023, "Osaka-based. Weekend trips everywhere."),
    ("u_m_kamo", "merchant", "鴨川手沖咖啡（店主）", "☕", "#0f766e",
     "京都・出町柳", 35.0295, 135.7712, "鴨川三角洲旁的小咖啡店。"),
    ("u_m_nishijin", "merchant", "西陣町家茶房（店主）", "🍵", "#7c3aed",
     "京都・西陣", 35.0338, 135.7478, "百年町家改建的茶房。"),
    ("u_m_onomichi", "merchant", "尾道坂道書房（店主）", "📚", "#b45309",
     "尾道", 34.4093, 133.2046, "坡道上的二手書店，貓比客人多。"),
    ("u_m_shimokita", "merchant", "下北沢古著與唱片（店主）", "💿", "#be123c",
     "東京・下北沢", 35.6612, 139.6680, "古著與黑膠，下北沢巷弄裡。"),
]

# Stored in both directions.
FRIEND_PAIRS = [("u_an", "u_jay"), ("u_an", "u_mika"), ("u_jay", "u_mika")]


def seed(conn: sqlite3.Connection) -> None:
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
        "INSERT OR IGNORE INTO friendships (user_id, friend_id, created_at) VALUES (?, ?, ?)",
        [(a, b, SEED_CREATED_AT) for a, b in pairs],
    )
