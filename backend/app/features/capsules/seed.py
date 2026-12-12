"""capsules feature: demo seed data (ARCHITECTURE §6 story). Idempotent: skips if any capsule exists.

Demo beats:
- 阿哲 (u_jay) left a capsule on the 伏見稻荷 side path in 2023-11 -> 小安 unlocks it at preset kyoto_fushimi.
- 阿哲 + 美香 left capsules by the 鴨川 near 出町柳 -> unlock at preset kyoto_demachi.
- 小安's private "給一年後的自己" at home opens 2027-03-01 (JST) -> demonstrates lock_reason "not_yet".
- Leo (not 小安's friend) has a 'friends' capsule in 出町柳 -> must stay invisible to 小安.
"""
import sqlite3

from . import service
from .schemas import HEART

CAPSULE_COLUMNS = ("id", "user_id", "title", "body", "lat", "lng", "place_label",
                   "unlock_radius_m", "visibility", "open_at", "created_at")

FUSHIMI_BODY = """嗨，不管你是誰，如果你讀得到這段話，代表你也走到這條小路了。

大部分人在千本鳥居拍完照就回頭了，但請繼續往上爬。在「四ツ辻」的觀景台停一下——傍晚的時候，整個京都會一盞一盞慢慢亮起來，那是我這趟旅行最安靜的十分鐘。

幾個小提醒：
・帶一瓶水，山上的自動販賣機比山下貴一點
・四ツ辻旁邊的茶屋有冰涼的冷やしあめ，喝起來很像小時候的麥芽糖水
・下山時天黑得很快，記得留一點手機電量開手電筒

我那天一個人走，腿很痠，但心裡很滿。希望你也是。
—— 阿哲，2023 年秋天"""

DEMACHI_BODY = """出町柳這裡的「跳烏龜」，烏龜跟千鳥形狀的石頭要一顆一顆跳過去。我差點掉下去，旁邊的小學生笑得比我還大聲 😂

過河之後往北走一點有家手沖咖啡，買一杯坐在鴨川邊喝最剛好。如果是美香帶你來的，記得叫她請客。"""

MIKA_BODY = """四月的鴨川三角洲，櫻花一整排開在河堤上，風一吹，花瓣就落在水面上慢慢漂走。

我從小在這裡長大，每年看還是看不膩。第一次來的話：買一份出町ふたば的豆餅，找一塊石頭坐下來，什麼都不做也很好。

給我的朋友們：明年一起來野餐吧 🌸"""

AN_FUTURE_BODY = """一年後的我：

現在的你還住在下北沢嗎？還是每天加班到很晚？
希望你已經去過京都，照著阿哲的膠囊爬上了伏見稻荷。

不管怎麼樣，記得對自己好一點。
—— 2026 年 3 月的小安"""

AN_ONOMICHI_BODY = """尾道的坡道比想像中陡，但每轉一個彎就會遇到一隻貓。
千光寺走下來的路上有一間二手書店，老闆說貓比客人多，是真的。
夏天來記得帶扇子，海風要到傍晚才會吹上坡。"""

LEO_BODY = """From an Osaka guy: the best kissaten around here has no sign. Look for the green door.
大阪人的私房：這附近最好的喫茶店沒有招牌，找那扇綠色的門。"""

CAPSULES = [
    ("cap_jay_fushimi", "u_jay", "給下次來伏見的你", FUSHIMI_BODY, 34.9676, 135.7733,
     "伏見稻荷・千本鳥居旁的小路", 150, "friends", None, "2023-11-19T07:52:00Z"),
    ("cap_jay_demachi", "u_jay", "鴨川跳烏龜，小心別掉下去", DEMACHI_BODY, 35.0294, 135.7712,
     "鴨川・出町柳的跳烏龜石", 200, "friends", None, "2023-11-20T02:15:00Z"),
    ("cap_mika_delta", "u_mika", "三角洲的櫻花季", MIKA_BODY, 35.0303, 135.7724,
     "鴨川三角洲", 150, "friends", None, "2025-04-05T01:30:00Z"),
    ("cap_an_future", "u_an", "給一年後的自己", AN_FUTURE_BODY, 35.6620, 139.6672,
     "下北沢・家附近", 300, "private", "2027-02-28T15:00:00Z", "2026-03-14T11:00:00Z"),
    ("cap_an_onomichi", "u_an", "坂道上的貓", AN_ONOMICHI_BODY, 34.4095, 133.2045,
     "尾道・千光寺坂道", 150, "friends", None, "2025-08-12T08:30:00Z"),
    ("cap_leo_demachi", "u_leo", "沒有招牌的綠色門", LEO_BODY, 35.0308, 135.7712,
     "京都・出町柳", 200, "friends", None, "2025-10-03T05:00:00Z"),
]

COMMENTS = [
    ("cmt_seed_fushimi_1", "cap_jay_fushimi", "u_mika",
     "照著你說的爬到四ツ辻，剛好遇到夕陽，整個城市亮起來的時候差點哭出來。冷やしあめ也喝到了！",
     "2024-04-06T09:12:00Z"),
    ("cmt_seed_fushimi_2", "cap_jay_fushimi", "u_jay",
     "哈哈太好了！下次換你帶我去吃稻荷壽司。",
     "2024-04-07T13:40:00Z"),
]

REACTIONS = [
    ("cap_jay_fushimi", "u_mika", HEART, "2024-04-06T09:13:00Z"),
    ("cap_jay_fushimi", "u_mika", "🥹", "2024-04-06T09:13:00Z"),
    ("cap_jay_demachi", "u_mika", "😂", "2024-05-01T03:00:00Z"),
    ("cap_mika_delta", "u_jay", "🌸", "2025-04-06T12:00:00Z"),
]


def seed(conn: sqlite3.Connection) -> None:
    if conn.execute("SELECT 1 FROM capsules LIMIT 1").fetchone():
        return  # already seeded (or users created their own capsules)
    service.insert_rows(conn, "capsules", CAPSULE_COLUMNS, CAPSULES)
    service.insert_rows(conn, "capsule_comments",
                        ("id", "capsule_id", "user_id", "body", "created_at"), COMMENTS)
    service.insert_rows(conn, "capsule_reactions",
                        ("capsule_id", "user_id", "emoji", "created_at"), REACTIONS)
