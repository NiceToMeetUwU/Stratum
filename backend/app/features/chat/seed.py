"""chat feature: demo seed — a lively-looking chat around four demo areas.

Idempotent: skipped when chat_messages already has rows. created_at is relative
to *now* (minutes to hours ago) so the chat looks live right after a fresh seed
(STRATUM_RESET_DB=1). author_role is snapshotted with role_service, exactly
like a real post (u_mika in 出町柳 -> local, u_an in 下北沢 -> local, ...).
"""
import math
import sqlite3
from datetime import datetime, timedelta, timezone

from ...core.areas import area_label_for, preset_by_id
from ...core.ids import new_id, to_iso
from ..users import role_service

# Area centers (ARCHITECTURE §6 presets).
DEMACHI = preset_by_id("kyoto_demachi")
FUSHIMI = preset_by_id("kyoto_fushimi")
SHIMOKITA = preset_by_id("home_shimokita")
ONOMICHI = preset_by_id("onomichi")

# (center, author, metres north, metres east, minutes ago, body)
MESSAGES = [
    # ---- 京都・出町柳 ----
    (DEMACHI, "u_leo", 120, -80, 185, "Hi! 第一次來出町柳，鴨川的烏龜石在哪邊呀？"),
    (DEMACHI, "u_mika", 40, 30, 181, "就在出町柳站出來的三角洲那邊～ 往河堤走下去就看到了，小心別滑倒 😆"),
    (DEMACHI, "u_leo", 110, -70, 176, "找到了！真的超可愛，謝謝 🙏"),
    (DEMACHI, "u_m_kamo", -50, -80, 140, "鴨川手沖咖啡今日限定：京都宇治抹茶拿鐵，前 20 杯送手工餅乾 ☕"),
    (DEMACHI, "u_an", 300, 150, 95, "請問這附近有推薦的早餐嗎？最好八點前就開的"),
    (DEMACHI, "u_mika", 30, 20, 91, "商店街裡的出町ふたば七點半就開始排隊了，豆大福一定要吃！早餐的話對面麵包店 7 點開"),
    (DEMACHI, "u_jay", -400, 600, 64, "下鴨神社現在人多嗎？想去糺之森走走"),
    (DEMACHI, "u_mika", 20, 10, 60, "這個時間還好，平日早上幾乎都是在地人在散步，糺之森很涼很舒服"),
    (DEMACHI, "u_m_nishijin", -300, -1900, 33, "西陣町家茶房今天有新做的栗子羊羹，逛完下鴨神社可以搭公車過來喝杯茶 🍵"),
    (DEMACHI, "u_leo", 150, -60, 12, "鴨川邊現在好多人在野餐，有在地人推薦的外帶便當嗎？"),
    (DEMACHI, "u_m_kamo", -40, -70, 8, "店裡有賣三明治可以外帶喔，加一杯冰咖啡剛好坐河邊吃 😊"),
    # ---- 京都・伏見稻荷 ----
    (FUSHIMI, "u_an", 50, -120, 230, "千本鳥居現在人超多…有沒有人少一點的路線？"),
    (FUSHIMI, "u_jay", 200, 80, 226, "三年前我來的時候是繼續往上爬到四ツ辻，過了那邊人就少一半了"),
    (FUSHIMI, "u_leo", -60, -200, 205, "Anyone know if the summit is worth it? It's getting hot"),
    (FUSHIMI, "u_jay", 210, 90, 200, "四ツ辻的景色已經很值得了，山頂其實看不到什麼，帶水就好"),
    (FUSHIMI, "u_an", 30, -150, 120, "稻荷壽司好吃的店有人知道嗎？"),
    (FUSHIMI, "u_jay", -150, -300, 116, "參道上那間老店的稻荷壽司是甜口的，三年前吃過一次念念不忘～ 外帶比較快"),
    (FUSHIMI, "u_leo", -80, -250, 70, "狐狸造型的繪馬好可愛，大家都寫什麼？"),
    (FUSHIMI, "u_an", 40, -140, 66, "我畫了狐狸的臉哈哈，旁邊還有人畫成皮卡丘"),
    (FUSHIMI, "u_jay", 180, 60, 25, "剛下山，JR 稻荷站月台現在很擠，建議走到京阪伏見稻荷站搭車"),
    # ---- 東京・下北沢 ----
    (SHIMOKITA, "u_leo", 150, 200, 300, "週末來下北沢逛古著，有推薦的店嗎？"),
    (SHIMOKITA, "u_an", 60, -40, 296, "一番街那邊小店比較便宜，南口的大型連鎖選擇多，看你喜歡哪種風格～"),
    (SHIMOKITA, "u_m_shimokita", -60, 50, 240, "下北沢古著與唱片今天黑膠全面 8 折！80 年代日本 City Pop 剛進一批 💿"),
    (SHIMOKITA, "u_mika", 250, 100, 180, "第一次來東京這邊，這裡的咖哩名店要排很久嗎？"),
    (SHIMOKITA, "u_an", 20, -30, 175, "平日中午大概排 20 分鐘，下午兩點後去幾乎不用等"),
    (SHIMOKITA, "u_jay", -200, 300, 110, "下北線路街那邊現在有市集嗎？"),
    (SHIMOKITA, "u_an", 30, -20, 104, "有喔！週末都有，今天好像是手作和古書，在 reload 旁邊"),
    (SHIMOKITA, "u_mika", 240, 110, 47, "現在下雨了，有可以躲雨順便逛的地方嗎？"),
    (SHIMOKITA, "u_m_shimokita", -70, 40, 43, "可以來我們店裡聽聽黑膠躲雨，地下室很安靜 ☔"),
    (SHIMOKITA, "u_an", 10, -10, 6, "晚上本多劇場附近的小酒館有爵士現場，有興趣的旅人可以去看看 🎷"),
    # ---- 尾道 ----
    (ONOMICHI, "u_jay", -120, 80, 260, "尾道的貓之細道要從哪裡開始走？"),
    (ONOMICHI, "u_m_onomichi", 30, -40, 255, "從千光寺纜車山頂站往下走最輕鬆，沿路會經過我們書房，貓咪今天在門口曬太陽 🐈"),
    (ONOMICHI, "u_leo", -300, -150, 190, "Rented a bike for Shimanami Kaido tomorrow, any tips?"),
    (ONOMICHI, "u_m_onomichi", 40, -30, 184, "早上出發比較涼，向島的渡輪 100 円就能載腳踏車，記得帶零錢！"),
    (ONOMICHI, "u_mika", -250, 200, 130, "尾道拉麵有推薦的店嗎？不想排太久"),
    (ONOMICHI, "u_jay", -110, 90, 126, "我昨天吃車站旁邊那間，背脂很香，平日 11 點前去不用排"),
    (ONOMICHI, "u_an", 100, 50, 75, "千光寺的夕陽幾點最好看？"),
    (ONOMICHI, "u_m_onomichi", 30, -35, 70, "這個季節大約五點左右，展望台人多的話往旁邊的文學小道走，角度一樣漂亮"),
    (ONOMICHI, "u_m_onomichi", 35, -40, 20, "尾道坂道書房今天有舊書市集，絕版的文庫本一本 100 円 📚"),
]


def _offset(lat: float, lng: float, north_m: float, east_m: float):
    """Shift a point by metres north / east (small distances)."""
    dlat = north_m / 111320.0
    dlng = east_m / (111320.0 * math.cos(math.radians(lat)))
    return round(lat + dlat, 6), round(lng + dlng, 6)


def seed(conn: sqlite3.Connection) -> None:
    if conn.execute("SELECT 1 FROM chat_messages LIMIT 1").fetchone():
        return  # already seeded
    users = {r["id"]: dict(r) for r in conn.execute("SELECT * FROM users")}
    now = datetime.now(timezone.utc)
    rows = []
    for center, user_id, north_m, east_m, minutes_ago, body in MESSAGES:
        user = users.get(user_id)
        if user is None:
            continue  # users seed missing (should not happen)
        lat, lng = _offset(center["lat"], center["lng"], north_m, east_m)
        rows.append((
            new_id("msg"), user_id, body, lat, lng, area_label_for(lat, lng),
            role_service.role_for(conn, user, lat, lng),
            to_iso(now - timedelta(minutes=minutes_ago)),
        ))
    conn.executemany(
        "INSERT INTO chat_messages (id, user_id, body, lat, lng, area_label, author_role, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        rows,
    )
