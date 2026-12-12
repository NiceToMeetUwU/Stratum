"""PROTOTYPE-ONLY: canned "local" replies so the nearby chat feels alive in demos.

When a member posts a question ("?" or "？") and STRATUM_DEMO_AUTOREPLY is on
(core.config.demo_autoreply(), default on; tests turn it off), we wait ~2.5 s and
post a reply as a seeded local member or merchant who lives / has a shop within
REPLY_RADIUS_M of the question. If nobody local is near, nothing happens.

Delete this module (and its single call in router.py) when real users exist.
"""
import asyncio
import logging
import random
from typing import Any, Dict, List, Mapping, Optional, Set

from fastapi.concurrency import run_in_threadpool

from ...core import config
from ...core.db import get_conn
from . import service
from .ws import manager

log = logging.getLogger("stratum.chat.demo")

REPLY_DELAY_S = 2.5
REPLY_RADIUS_M = service.DEFAULT_RADIUS_M

# (keywords, replies). The first entry with a matching keyword wins.
# {area} is replaced by the question's area label.
KEYWORD_REPLIES = [
    (("早餐", "早午餐", "早飯", "breakfast", "朝ごはん"), [
        "{area}車站附近的麵包店七點就開了，剛出爐的紅豆奶油麵包很推！",
        "想吃日式早餐的話，商店街裡有間定食屋八點開，烤魚定食很實在。",
        "我們在地人早上都去巷口那間喫茶店，厚片吐司配咖啡，一個人 600 円左右。",
    ]),
    (("咖啡", "コーヒー", "カフェ", "coffee", "cafe", "café", "安靜", "quiet"), [
        "往河邊或住宅區走一點，有幾間小咖啡店，平日下午幾乎沒人，很適合坐著發呆。",
        "推薦巷子裡那間只有六個位子的自家烘焙咖啡，老闆話不多但手沖很穩。",
        "如果要安靜，避開大馬路旁的連鎖店，往小巷裡找掛著布簾的那種就對了。",
    ]),
    (("人多", "擁擠", "排隊", "人潮", "混", "crowd", "busy"), [
        "現在這個時間還好，大概再一小時觀光客會變多，要拍照建議趁現在。",
        "週末下午人比較多，往主街後面的巷子走，人會少很多，風景也不輸。",
        "我剛經過，排隊大概十分鐘左右，還可以接受。",
    ]),
    (("雨", "傘", "rain", "umbrella"), [
        "下雨的話可以去有屋頂的商店街逛，便利商店的透明傘大概 500 円。",
        "雨天其實很有氣氛，寺廟和老街人都變少了，帶把傘慢慢走很舒服。",
    ]),
    (("吃", "餐廳", "午餐", "晚餐", "拉麵", "居酒屋", "eat", "food", "lunch", "dinner"), [
        "在地人常去的是車站後面那排小店，沒有英文菜單但老闆都很熱情。",
        "推薦去吃定食，{area}這一帶的家庭小館份量大、價格也很佛心。",
    ]),
    (("推薦", "好玩", "景點", "私房", "在地", "知道", "recommend", "hidden"), [
        "傍晚可以去河邊或坡道上看夕陽，在地人都在那裡散步，觀光客反而很少。",
        "{area}巷子裡有不少沒有招牌的小店，看到門口有盆栽、有燈就推門進去看看吧！",
        "早上七點前去神社或寺廟走走，幾乎只有在地人在散步，氣氛完全不一樣。",
    ]),
]

GENERIC_REPLIES = [
    "我住這附近，有什麼想問的都可以問我喔！",
    "這一帶我蠻熟的，可以再說具體一點想找什麼嗎？",
]

MERCHANT_SUFFIX = "（有經過的話也歡迎來{shop}坐坐～）"

_pending: Set[asyncio.Task] = set()  # strong refs so tasks are not garbage-collected


def is_question(body: str) -> bool:
    return "?" in body or "？" in body


def pick_reply(body: str, responder: Mapping[str, Any], area_label: str, rng=random) -> str:
    """Choose a canned zh-TW reply that fits the question's keywords."""
    lowered = body.lower()
    options: List[str] = GENERIC_REPLIES
    for keywords, replies in KEYWORD_REPLIES:
        if any(k in lowered for k in keywords):
            options = replies
            break
    text = rng.choice(options).replace("{area}", area_label)
    if responder["account_type"] == "merchant":
        shop = responder["display_name"].replace("（店主）", "")
        text += MERCHANT_SUFFIX.replace("{shop}", shop)
    return text


def maybe_schedule(message: Mapping[str, Any], author: Mapping[str, Any]) -> Optional[asyncio.Task]:
    """Called after every POST /chat/messages. Schedules a reply when appropriate."""
    if not config.demo_autoreply():
        return None
    if author["account_type"] != "member" or not is_question(message["body"]):
        return None
    task = asyncio.get_running_loop().create_task(reply_to(dict(message)))
    _pending.add(task)
    task.add_done_callback(_pending.discard)
    return task


async def reply_to(question: Dict[str, Any], delay_s: Optional[float] = None) -> Optional[Dict[str, Any]]:
    """Wait, then post + broadcast a local's answer. Returns the reply message (or None).

    delay_s defaults to REPLY_DELAY_S read at call time (so tests can patch it).
    """
    await asyncio.sleep(REPLY_DELAY_S if delay_s is None else delay_s)
    try:
        # Blocking sqlite3 work runs in a worker thread, not on the event loop.
        reply = await run_in_threadpool(_create_reply, question)
    except Exception:  # never let a demo nicety crash anything
        log.exception("demo auto-reply failed")
        return None
    if reply is not None:
        await manager.broadcast_message(reply)
    return reply


def _create_reply(question: Mapping[str, Any]) -> Optional[Dict[str, Any]]:
    conn = get_conn()
    try:
        responders = service.find_demo_responders(
            conn, question["lat"], question["lng"], REPLY_RADIUS_M,
            exclude_user_id=question["user"]["id"],
        )
        if not responders:
            return None
        responder = random.choice(responders)
        body = pick_reply(question["body"], responder, question["area_label"])
        return service.create_message(conn, responder, body, responder["at_lat"], responder["at_lng"])
    finally:
        conn.close()
