"""capsules feature: demo seed data (ARCHITECTURE §6 story). Idempotent: skips if any capsule exists.

Demo beats:
- Jay (u_jay) left a capsule on a side path at Fushimi Inari Taisha in 2023-11 -> An unlocks it at preset kyoto_fushimi.
- Jay + Mika left capsules by the Kamo River near Demachiyanagi -> they unlock at preset kyoto_demachi.
- An's private "To me, one year from now" near home opens 2027-03-14 (one year after she wrote it)
  -> demonstrates lock_reason "not_yet" at preset home_shimokita.
- Leo (not An's friend) has a 'friends' capsule in Demachiyanagi -> must stay invisible to An.

Seed rows bypass the API, so they may carry any open_at (the API only accepts future ones).
Never call conn.commit() here: run_seed() commits once for all seeds.
"""
import sqlite3

from . import service
from .schemas import HEART

CAPSULE_COLUMNS = ("id", "user_id", "title", "body", "lat", "lng", "place_label",
                   "unlock_radius_m", "visibility", "open_at", "created_at")

FUSHIMI_BODY = """Hi, whoever you are. If you can read this, it means you found this little path too.

Most people take their photos in the Senbon Torii tunnel and turn back. Please keep climbing. Stop at the lookout at Yotsutsuji: around dusk the whole of Kyoto lights up below you, one window at a time. It was the quietest ten minutes of my whole trip.

A few tips from me to you:
- Bring water. The vending machines on the mountain cost a little more than the ones at the bottom.
- The teahouse next to the Yotsutsuji lookout sells ice-cold hiyashi-ame. It tastes like the malt candy drinks I had as a kid.
- It gets dark fast on the way down, so save some phone battery for the flashlight.

I walked it alone that day. My legs ached, but my heart was full. I hope yours is too.
— Jay, autumn 2023"""

DEMACHI_BODY = """These are the famous turtle stepping stones at Demachiyanagi. You hop across the river one turtle (and one plover-shaped stone) at a time. I almost fell in, and the schoolkids next to me laughed even harder than I did 😂

Once you're across, walk a little north and you'll find a pour-over coffee stand. Grab a cup and drink it on the riverbank, it's perfect. And if Mika brought you here, make her pay."""

MIKA_BODY = """In April the Kamo River delta turns pink: a whole row of cherry trees blooms along the embankment, and every gust of wind sends petals drifting down the water.

I grew up right here, and I still never get tired of it. If it's your first time: buy a mame-mochi from Demachi Futaba, find a flat stone to sit on, and do absolutely nothing for a while. It's the best thing you can do here.

To my friends: let's have a picnic here next spring 🌸"""

AN_FUTURE_BODY = """Dear me, one year from now:

Are you still living in Shimokitazawa? Still working late every night?
I hope you finally made it to Kyoto, and that you followed Jay's capsule all the way up Fushimi Inari.

Whatever happened this year, please be a little kinder to yourself.
— An, March 2026"""

AN_ONOMICHI_BODY = """The slopes in Onomichi are steeper than I expected, but around every corner there's another cat.
On the way down from Senkoji there's a little secondhand bookshop. The owner told me it gets more cats than customers, and honestly, it's true.
If you come in summer, bring a fan. The sea breeze doesn't make it up the hill until evening."""

LEO_BODY = """From an Osaka guy: the best kissaten around here has no sign at all. Look for the green door, push it open, and order the thick-cut toast with your coffee. Trust me."""

CAPSULES = [
    ("cap_jay_fushimi", "u_jay", "For whoever comes to Fushimi next", FUSHIMI_BODY, 34.9676, 135.7733,
     "Fushimi Inari · side path by the Senbon Torii", 150, "friends", None, "2023-11-19T07:52:00Z"),
    ("cap_jay_demachi", "u_jay", "Turtle stones on the Kamo: don't fall in", DEMACHI_BODY, 35.0294, 135.7712,
     "Kamo River · turtle stepping stones at Demachiyanagi", 200, "friends", None, "2023-11-20T02:15:00Z"),
    ("cap_mika_delta", "u_mika", "Cherry blossom season on the delta", MIKA_BODY, 35.0303, 135.7724,
     "Kamo River delta", 150, "friends", None, "2025-04-05T01:30:00Z"),
    ("cap_an_future", "u_an", "To me, one year from now", AN_FUTURE_BODY, 35.6620, 139.6672,
     "Shimokitazawa · near home", 300, "private", "2027-03-14T11:00:00Z", "2026-03-14T11:00:00Z"),
    ("cap_an_onomichi", "u_an", "Cats on the slopes", AN_ONOMICHI_BODY, 34.4095, 133.2045,
     "Onomichi · Senkoji slope", 150, "friends", None, "2025-08-12T08:30:00Z"),
    ("cap_leo_demachi", "u_leo", "The green door with no sign", LEO_BODY, 35.0308, 135.7712,
     "Kyoto · Demachiyanagi", 200, "friends", None, "2025-10-03T05:00:00Z"),
]

COMMENTS = [
    ("cmt_seed_fushimi_1", "cap_jay_fushimi", "u_mika",
     "I followed your directions up to Yotsutsuji and got there right at sunset. When the whole "
     "city lit up I almost cried. Got my hiyashi-ame too!",
     "2024-04-06T09:12:00Z"),
    ("cmt_seed_fushimi_2", "cap_jay_fushimi", "u_jay",
     "Haha, so glad you made it! Next time you're taking me out for inari sushi.",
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
