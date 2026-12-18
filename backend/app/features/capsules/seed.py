"""capsules feature: demo seed data (ARCHITECTURE §6 story). Idempotent: skips if any capsule exists.

Demo beats:
- Jay (u_jay) left a capsule on a side path at Fushimi Inari Taisha in 2023-11 -> An unlocks it at preset kyoto_fushimi.
- Jay + Mika left capsules by the Kamo River near Demachiyanagi -> they unlock at preset kyoto_demachi.
- An's private "To me, one year from now" near home opens 2027-03-14 (one year after she wrote it)
  -> demonstrates lock_reason "not_yet" at preset home_shimokita.
- Leo (not An's friend) has a 'friends' capsule in Demachiyanagi -> must stay invisible to An.

Friends' memories (timeline shared with the footprints seed):
- Mika left cap_mika_shimokita ~80 m from An's home on her cherry-blossom weekend (2025-04-06)
  -> it opens right away at preset home_shimokita.
- Jay left cap_jay_uehara at Yoyogi-Uehara on his layover (2024-12-14), ~1.35 km from An's home
  -> from home it is an approximate circle; walking over reveals it, then it opens on the spot.
  Mika found it in 2025, An never has (yet).
- Mika's cap_mika_nishijin opens at preset kyoto_nishijin.
- An's Kyoto trip with Mika (2025-10-25..27) left comments on the Demachiyanagi capsules, but they
  ran out of time for Fushimi Inari: cap_jay_fushimi has nothing from An, so unlocking it at
  preset kyoto_fushimi is her first discovery in the live demo.
Comments and reactions only come from people who could be on site at that time
(Jay passed through Tokyo again on 2026-08-22..23, a layover he never imported).

Seed rows bypass the API, so they may carry any open_at (the API only accepts future ones).
Never call conn.commit() here: run_seed() commits once for all seeds.
"""

from ...core.db import Connection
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
I hope you made it back to Kyoto, and that this time you followed Jay's capsule all the way up Fushimi Inari.

Whatever happened this year, please be a little kinder to yourself.
— An, March 2026"""

AN_ONOMICHI_BODY = """The slopes in Onomichi are steeper than I expected, but around every corner there's another cat.
On the way down from Senkoji there's a little secondhand bookshop. The owner told me it gets more cats than customers, and honestly, it's true.
If you come in summer, bring a fan. The sea breeze doesn't make it up the hill until evening."""

LEO_BODY = """From an Osaka guy: the best kissaten around here has no sign at all. Look for the green door, push it open, and order the thick-cut toast with your coffee. Trust me."""

MIKA_SHIMOKITA_BODY = """An, you ran off to buy us drinks for the train, so I'm leaving this here instead of making a speech at the ticket gates.

Thank you for the weekend: the play I understood about half of, the izakaya where you ordered for both of us without asking (all correct), and the cherry tunnel on the Kitazawa green path this morning. I've lived next to the Kamo my whole life and I still stood there with my mouth open.

One tip from a visitor to a local, because you never believe me: the little bakery behind the station puts its melon pan out at 7 a.m. sharp. By eight it's gone. Get up early once, for me.

Come to Kyoto this autumn. My turn to show you around.
— Mika"""

JAY_UEHARA_BODY = """Too wired from Golden Gai to sleep, so at eleven I just started walking. Past Higashi-Kitazawa, along the tracks, until a yellow light and a cloud of steam stopped me.

Eight stools. One cook. He nodded at the ticket machine and didn't say a word for twenty minutes, which was exactly what I needed. Shoyu ramen, extra nori, and a soft egg I'm still thinking about.

If it's late and you can't sleep either: it's on this street, the noren is a faded orange, and last orders are at 1 a.m. Take the stool at the end of the counter so you can watch him work.
— Jay, December 2024"""

MIKA_NISHIJIN_BODY = """Stand still here for a minute and listen. Behind one of these wooden lattices someone is still working a handloom: clack, shhh, clack. My grandmother said you could tell which house wove obi and which wove kimono cloth just from the rhythm. I never learned the trick, but I've loved this sound since I was small.

There are fewer looms every year. Some of the machiya are cafés now, some stand empty, and a few still weave. Walk slowly, keep your voice down, and look up at the second floors: those long, low windows were made to let the light fall on the work.

When the clacking stops, it's lunchtime. That's your cue to go and find some tea.
— Mika"""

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
    ("cap_mika_shimokita", "u_mika", "Thank you for the weekend, An", MIKA_SHIMOKITA_BODY, 35.6624, 139.6680,
     "Shimokitazawa · the corner with the blue vending machine", 150, "friends", None, "2025-04-06T07:10:00Z"),
    ("cap_jay_uehara", "u_jay", "Ramen at midnight", JAY_UEHARA_BODY, 35.6697, 139.6789,
     "Yoyogi-Uehara · a side street by the station", 120, "friends", None, "2024-12-14T14:58:00Z"),
    ("cap_mika_nishijin", "u_mika", "Listen for the looms", MIKA_NISHIJIN_BODY, 35.0329, 135.7468,
     "Nishijin · the old weaving lanes", 150, "friends", None, "2025-05-10T05:50:00Z"),
]

COMMENTS = [
    ("cmt_seed_fushimi_1", "cap_jay_fushimi", "u_mika",
     "I followed your directions up to Yotsutsuji and got there right at sunset. When the whole "
     "city lit up I almost cried. Got my hiyashi-ame too!",
     "2024-04-06T09:12:00Z"),
    ("cmt_seed_fushimi_2", "cap_jay_fushimi", "u_jay",
     "Haha, so glad you made it! Next time you're taking me out for inari sushi.",
     "2024-04-07T13:40:00Z"),
    # Mika's weekend in Tokyo (2025-04-05..06)
    ("cmt_seed_uehara_1", "cap_jay_uehara", "u_mika",
     "Found it on our way to Yoyogi Park! An was too busy choosing onigiri to notice 😂 "
     "An, you live fifteen minutes from the best bowl in Tokyo and you've never been. Fix that.",
     "2025-04-06T02:16:00Z"),
    ("cmt_seed_shimokita_1", "cap_mika_shimokita", "u_an",
     "I've walked past this corner a thousand times and never knew it could make me cry. "
     "Kyoto in October, it's a promise. (I'll try the melon pan. No promises about 7 a.m.)",
     "2025-04-06T13:20:00Z"),
    # An's Kyoto trip with Mika (2025-10-25..27)
    ("cmt_seed_demachi_1", "cap_jay_demachi", "u_an",
     "Made it across every turtle without falling in. Mika brought me here and no, she did not pay. "
     "She says that's your job.",
     "2025-10-25T02:40:00Z"),
    ("cmt_seed_demachi_2", "cap_jay_demachi", "u_mika",
     "Kyoto rules: whoever falls in pays. Nobody fell in, so the coffee is on Jay.",
     "2025-10-25T02:44:00Z"),
    ("cmt_seed_delta_1", "cap_mika_delta", "u_an",
     "No blossoms in October, but I followed the rest of the instructions: mame-mochi from Demachi Futaba, "
     "a flat stone, and absolutely nothing for an hour. Booking the spring picnic now.",
     "2025-10-25T06:30:00Z"),
    ("cmt_seed_nishijin_1", "cap_mika_nishijin", "u_an",
     "We stood here for a whole minute and Mika was right: clack, shhh, clack. Then it stopped, "
     "and two seconds later her stomach growled. Best tour guide in Kyoto.",
     "2025-10-26T03:20:00Z"),
    ("cmt_seed_nishijin_2", "cap_mika_nishijin", "u_mika",
     "For the record, that was the loom's fault, not mine. Tea house is around the corner.",
     "2025-10-26T03:23:00Z"),
    # Jay passes through Tokyo again (2026-08-22..23)
    ("cmt_seed_uehara_2", "cap_jay_uehara", "u_jay",
     "Back on another layover. Same eight stools, same silent cook, same egg. "
     "An, I saved you the end stool. One day you'll actually sit on it.",
     "2026-08-22T14:40:00Z"),
    ("cmt_seed_shimokita_2", "cap_mika_shimokita", "u_jay",
     "Mika, I took your advice: melon pan at 7:04 a.m., and it was the second-to-last one. "
     "You were right. An was still asleep.",
     "2026-08-22T22:10:00Z"),
]

REACTIONS = [
    ("cap_jay_fushimi", "u_mika", HEART, "2024-04-06T09:13:00Z"),
    ("cap_jay_fushimi", "u_mika", "🥹", "2024-04-06T09:13:00Z"),
    ("cap_jay_demachi", "u_mika", "😂", "2024-05-01T03:00:00Z"),
    ("cap_mika_delta", "u_jay", "🌸", "2025-04-06T12:00:00Z"),
    ("cap_jay_uehara", "u_mika", "😂", "2025-04-06T02:16:00Z"),
    ("cap_jay_uehara", "u_mika", "🙌", "2025-04-06T02:16:00Z"),
    ("cap_mika_shimokita", "u_an", HEART, "2025-04-06T13:18:00Z"),
    ("cap_mika_shimokita", "u_an", "🥹", "2025-04-06T13:18:00Z"),
    ("cap_jay_demachi", "u_an", "😂", "2025-10-25T02:40:00Z"),
    ("cap_mika_delta", "u_an", "🌸", "2025-10-25T06:30:00Z"),
    ("cap_mika_nishijin", "u_an", "🥹", "2025-10-26T03:20:00Z"),
    ("cap_mika_shimokita", "u_jay", "🙌", "2026-08-22T22:10:00Z"),
]


def seed(conn: Connection) -> None:
    if conn.execute("SELECT 1 FROM capsules LIMIT 1").fetchone():
        return  # already seeded (or users created their own capsules)
    service.insert_rows(conn, "capsules", CAPSULE_COLUMNS, CAPSULES)
    service.insert_rows(conn, "capsule_comments",
                        ("id", "capsule_id", "user_id", "body", "created_at"), COMMENTS)
    service.insert_rows(conn, "capsule_reactions",
                        ("capsule_id", "user_id", "emoji", "created_at"), REACTIONS)
