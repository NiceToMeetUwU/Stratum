"""PROTOTYPE-ONLY: canned "local" replies so the nearby chat feels alive in demos.

When a member posts a question ("?" or the full-width question mark) and
STRATUM_DEMO_AUTOREPLY is on (core.config.demo_autoreply(), default on; tests
turn it off), we wait ~2.5 s and post a reply as a seeded local member or
merchant who lives / has a shop within REPLY_RADIUS_M of the question. If nobody
local is near, nothing happens.

Replies are English. Questions may be English, Chinese or Japanese: each topic
lists English keywords plus a few CJK *input* keywords so questions typed with
the zh-TW UI (or in Japanese) still find the right topic.

Delete this module (and its single call in router.py) when real users exist.
"""
import asyncio
import logging
import random
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Set, Tuple

from fastapi.concurrency import run_in_threadpool

from ...core import config
from ...core.db import get_conn, transaction
from . import service
from .ws import manager

log = logging.getLogger("stratum.chat.demo")

REPLY_DELAY_S = 2.5
REPLY_RADIUS_M = service.DEFAULT_RADIUS_M

FULLWIDTH_QUESTION_MARK = "\uff1f"
OWNER_SUFFIX = " (owner)"  # merchant display names are "<shop name> (owner)"


class Topic:
    """One family of questions and the canned replies that answer it.

    english:  lowercase words matched at the start of a word ("crowd" matches
              "crowded", "eat" does not match "great").
    cjk:      Chinese / Japanese INPUT keywords, matched as plain substrings
              (no spaces between words in CJK). They are written as backslash-u escapes
              so this source file stays English-only; the comment next to each
              one says what it means.
    replies:  English replies; "{area}" is replaced by the question's area label.
    """

    def __init__(self, name: str, english: Sequence[str], cjk: Sequence[Tuple[str, str]],
                 replies: Sequence[str]) -> None:
        self.name = name
        self.cjk = tuple(keyword for keyword, _meaning in cjk)
        self.replies = list(replies)
        self._english = re.compile(
            r"(?<![a-z])(?:" + "|".join(re.escape(w) for w in english) + ")"
        )

    def matches(self, lowered: str) -> bool:
        return bool(self._english.search(lowered)) or any(k in lowered for k in self.cjk)


# The first matching topic wins, so the specific ones come before the broad ones
# ("Any breakfast recommendations?" is about breakfast, not generic tips).
TOPICS: List[Topic] = [
    Topic(
        "breakfast",
        ("breakfast", "brunch", "bakery", "bakeries", "morning set"),
        (
            ("\u65e9\u9910", "zh: breakfast"),
            ("\u65e9\u5348\u9910", "zh: brunch"),
            ("\u671d\u3054\u306f\u3093", "ja: asagohan, breakfast"),
            ("\u671d\u98df", "ja: choshoku, breakfast"),
            ("\u30e2\u30fc\u30cb\u30f3\u30b0", "ja: moningu, cafe breakfast set"),
        ),
        (
            "The bakery by the station in {area} opens at 7. Grab an anpan with butter "
            "while it's still warm, it's the best way to start the day!",
            "If you want a proper Japanese breakfast, there's a little teishoku place in "
            "the shopping arcade that opens at 8. The grilled fish set is simple, honest "
            "and very filling.",
            "Most of us locals start the day at the old kissaten on the corner: thick "
            "toast and a drip coffee for about 600 yen. Sit by the window if you can.",
        ),
    ),
    Topic(
        "coffee",
        ("coffee", "cafe", "caf\u00e9", "espresso", "latte", "pour-over", "quiet"),
        (
            ("\u5496\u5561", "zh: coffee"),
            ("\u5b89\u975c", "zh: quiet"),
            ("\u30b3\u30fc\u30d2\u30fc", "ja: kohi, coffee"),
            ("\u30ab\u30d5\u30a7", "ja: kafe, cafe"),
            ("\u559c\u8336", "ja: kissa, old-style coffee shop"),
            ("\u9759\u304b", "ja: shizuka, quiet"),
        ),
        (
            "Walk a few minutes toward the river or into the residential streets. There "
            "are a few tiny cafes there that are nearly empty on weekday afternoons, "
            "perfect for sitting and doing nothing at all.",
            "Try the six-seat roastery down the side lane. The owner doesn't say much, "
            "but the pour-over is spot on every single time.",
            "If you want quiet, skip the chains on the main road and look for a cloth "
            "noren curtain hanging in the back alleys. That's where the good ones hide.",
        ),
    ),
    Topic(
        "crowds",
        ("crowd", "busy", "packed", "queue", "line up", "lines", "wait time"),
        (
            ("\u4eba\u591a", "zh: lots of people"),
            ("\u64c1\u64e0", "zh: crowded"),
            ("\u6392\u968a", "zh: queue"),
            ("\u4eba\u6f6e", "zh: crowds"),
            ("\u6df7", "zh/ja: crowded (konzatsu, konderu)"),
            ("\u4e26\u3076", "ja: narabu, to queue"),
            ("\u884c\u5217", "ja: gyoretsu, a line"),
        ),
        (
            "It's not too bad right now. The tour groups usually arrive in about an "
            "hour, so if you want photos, go now.",
            "Weekend afternoons get busy. Slip into the lanes behind the main street and "
            "the crowds thin out fast, and the views are just as lovely.",
            "I just walked past and the line was about ten minutes. Totally doable!",
        ),
    ),
    Topic(
        "rain",
        ("rain", "umbrella", "storm", "wet weather"),
        (
            ("\u96e8", "zh/ja: rain (ame)"),
            ("\u5098", "zh/ja: umbrella (kasa)"),
        ),
        (
            "If it's raining, the covered shopping arcade is a nice place to wander. "
            "Any convenience store sells clear umbrellas for around 500 yen.",
            "Honestly, rain suits this place. The temples and old streets empty out, so "
            "grab an umbrella and take it slow. It's really atmospheric.",
        ),
    ),
    Topic(
        "food",
        ("eat", "food", "lunch", "dinner", "ramen", "restaurant", "hungry", "izakaya",
         "sushi", "bento", "takeout", "take-out"),
        (
            ("\u5403", "zh: to eat"),
            ("\u9910\u5ef3", "zh: restaurant"),
            ("\u5348\u9910", "zh: lunch"),
            ("\u665a\u9910", "zh: dinner"),
            ("\u62c9\u9eb5", "zh: ramen"),
            ("\u5c45\u9152\u5c4b", "zh/ja: izakaya"),
            ("\u30e9\u30fc\u30e1\u30f3", "ja: ramen"),
            ("\u30e9\u30f3\u30c1", "ja: ranchi, lunch"),
            ("\u3054\u98ef", "ja: gohan, a meal"),
            ("\u98df\u3079", "ja: tabe-, to eat"),
        ),
        (
            "Locals tend to go to the row of tiny places behind the station. There's no "
            "English menu, but the owners are lovely and happy to help you point and order.",
            "Go for a teishoku set meal. The family-run spots around {area} serve big "
            "portions at very kind prices.",
        ),
    ),
    Topic(
        "local tips",
        ("recommend", "hidden", "secret", "local", "spot", "must-see", "worth",
         "tips", "know"),
        (
            ("\u63a8\u85a6", "zh: recommend"),
            ("\u597d\u73a9", "zh: fun"),
            ("\u666f\u9ede", "zh: sights"),
            ("\u79c1\u623f", "zh: insider"),
            ("\u5728\u5730", "zh: local"),
            ("\u77e5\u9053", "zh: to know"),
            ("\u304a\u3059\u3059\u3081", "ja: osusume, recommendation"),
            ("\u7a74\u5834", "ja: anaba, hidden gem"),
        ),
        (
            "Head down to the river or up the slopes around sunset. That's where locals "
            "take their evening walk, and you'll hardly see another tourist.",
            "{area} is full of tiny shops with no sign out front. If there's a potted "
            "plant and a light on by the door, slide it open and have a look!",
            "Visit a shrine or temple before 7 in the morning. It's just locals out for "
            "a stroll, and the whole place feels completely different.",
        ),
    ),
]

GENERIC_REPLIES = [
    "I live just around here, so feel free to ask me anything!",
    "I know this neighborhood pretty well. Can you tell me a bit more about what "
    "you're looking for?",
]

MERCHANT_SUFFIX = " (And if you're passing by, drop in at {shop} and say hi!)"

_pending: Set[asyncio.Task] = set()  # strong refs so tasks are not garbage-collected


def is_question(body: str) -> bool:
    return "?" in body or FULLWIDTH_QUESTION_MARK in body


def match_topic(body: str) -> Optional[Topic]:
    """The first topic whose keywords appear in the question, or None."""
    lowered = body.lower()
    for topic in TOPICS:
        if topic.matches(lowered):
            return topic
    return None


def shop_name(display_name: str) -> str:
    """'Kamo Pour-Over Coffee (owner)' -> 'Kamo Pour-Over Coffee'."""
    if display_name.endswith(OWNER_SUFFIX):
        return display_name[: -len(OWNER_SUFFIX)]
    return display_name


def pick_reply(body: str, responder: Mapping[str, Any], area_label: str, rng=random) -> str:
    """Choose a canned English reply that fits the question's keywords."""
    topic = match_topic(body)
    options: List[str] = topic.replies if topic else GENERIC_REPLIES
    text = rng.choice(options).replace("{area}", area_label)
    if responder["account_type"] == "merchant":
        text += MERCHANT_SUFFIX.replace("{shop}", shop_name(responder["display_name"]))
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
        # Blocking database work runs in a worker thread, not on the event loop.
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
        with transaction(conn):  # commit before reply_to() broadcasts it
            # The reply goes into the question's room, even if the responder lives next door.
            return service.create_message(conn, responder, body, responder["at_lat"], responder["at_lng"],
                                          room_id=question.get("room_id"), keep_room=True)
    finally:
        conn.close()
