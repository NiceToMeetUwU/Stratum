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

Strangers' public capsules (visibility='public'; An sees them only with the Footprints
"Show strangers' capsules" switch on, within 10 km):
- Sora (u_sora) grew up in Daita: cap_sora_daita (~670 m from An's home; opens there only if home falls inside its circle)
  and cap_sora_hanegi (~1.1 km, an approximate circle from home). cap_sora_crew is
  'friends' only and must stay invisible to An even with the switch on.
- Noor (u_noor), a slow traveler: Kyoto in January 2026 (cap_noor_demachi, cap_noor_fushimi),
  then a room in Ikenoue in February-March 2026 (cap_noor_ikenoue). She comments on the
  public capsules she passes, so they read like guestbooks.
- Elena (u_elena), a photographer, spent Oct-Nov 2025 in Kyoto: cap_elena_nishijin
  (~430 m from the Nishijin preset) and cap_elena_yotsutsuji up the mountain (~1 km from the
  Fushimi preset: approximate until you climb).
- An's own public capsule cap_an_station (opens at home) got replies from Noor and Sora.
- Mika and Leo comment on strangers' public capsules in Kyoto (they were there).

Seed rows bypass the API, so they may carry any open_at (the API only accepts future ones).
Never call conn.commit() here: run_seed() commits once for all seeds.
"""

from typing import Sequence

from ...core.db import Connection
from ...core.seeding import insert_rows, table_is_empty
from .schemas import HEART

CAPSULE_COLUMNS = ("id", "user_id", "title", "body", "lat", "lng", "place_label",
                   "unlock_radius_m", "visibility", "open_at", "created_at")
COMMENT_COLUMNS = ("id", "capsule_id", "user_id", "body", "created_at")
REACTION_COLUMNS = ("capsule_id", "user_id", "emoji", "created_at")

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

AN_STATION_BODY = """If you just got off the train and have no idea where to go: welcome. Shimokitazawa looks like a maze, but it's small. You can't get properly lost.

- Turn your back on the new station building and walk into the side streets. That's where the town actually is.
- Secondhand clothes: start cheap on the south side, end expensive on the north side. Not the other way round.
- When your legs give up, the green path along the old train line goes all the way to Setagaya-Daita. Benches everywhere.

I've lived here six years and I still find a new shop every month. Leave a comment if you find one I should know about.
— An"""

SORA_DAITA_BODY = """Grew up two streets from here. This lane is the flattest, smoothest asphalt between Daita and Shimokita, and no cars fit down it, so it has been my skate route since middle school.

Rules of the lane: slow down for the grandmother with the shiba at 7 a.m. and 6 p.m. (she has been walking him at exactly those times for ten years). The vending machine at the end sells warm corn soup in winter. Shake the can before you open it or the corn stays at the bottom."""

SORA_HANEGI_BODY = """Everyone waits for the cherry blossoms. Locals go to Hanegi Park a month earlier, in February, when the plum trees on this hill bloom. Six hundred of them, white and pink, and the smell is the best part.

Come on a weekday morning. Bring a canned coffee from the machine at the bottom of the steps and sit on the wall facing the tennis courts. That's my spot. You can have it on weekdays."""

SORA_CREW_BODY = """Crew: Saturday session moved to the parking lot behind the supermarket. Bring the spare wheels, Kenta."""

NOOR_IKENOUE_BODY = """For three weeks this was my home: a six-tatami room above a dry cleaner, a window that faced a wall, and the best neighbourhood I have ever lived in.

Things I learned:
- The sento two streets east is open until 1 a.m. After a long day of walking, nothing is better.
- The old man at the dry cleaner will fold your clothes even if you only came to ask for directions.
- Nobody here is in a hurry. Try it.

If you are a traveler reading this: stay longer than you planned. I did, twice.
— Noor, from Kuala Lumpur"""

NOOR_DEMACHI_BODY = """Breakfast by the Kamo River: a sandwich from the bakery behind me, a coffee, and the river making all the noise.

One warning, learned the hard way. The black kites (tobi) circling above are not admiring the view. They are waiting for your sandwich, and they come from behind. Eat under the trees, or hold your food close to your chest like a local grandmother."""

NOOR_FUSHIMI_BODY = """Day one of my month in Kyoto, and I almost didn't come up here because of the crowds. Then I walked twenty minutes past the first torii gates and the crowds just... thinned out.

Look at the fox statues as you climb. Each one holds something in its mouth: a key, a jewel, a scroll, a sheaf of rice. I started counting the keys and lost count at forty. If you find one holding something else, leave a comment. I want to know."""

ELENA_NISHIJIN_BODY = """I came to Kyoto for one week to photograph temples, and ended up spending a month photographing this street instead.

Stand here at around four in the afternoon in autumn. The sun comes in low through the wooden lattices (koshi) and draws thin gold lines across the lane. They move as you walk. It lasts about fifteen minutes.

I took two hundred photos. None of them is as good as just standing here.
— Elena, Barcelona"""

ELENA_YOTSUTSUJI_BODY = """You made it up. Sit down, you've earned it.

I came up here every evening for a week to catch the moment the city lights come on. It happens all at once, from south to north, like someone running down a corridor flipping switches.

If you have a camera: set it on the stone wall, long exposure, and photograph the torii on the way down with the city behind. If you don't: even better. Just watch."""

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
    # Public capsules (strangers' ones need the Footprints switch).
    ("cap_an_station", "u_an", "New to Shimokita? Start here", AN_STATION_BODY, 35.6613, 139.6683,
     "Shimokitazawa · by the station", 150, "public", None, "2026-01-18T04:30:00Z"),
    ("cap_sora_daita", "u_sora", "The skate lane to Daita", SORA_DAITA_BODY, 35.6645, 139.6608,
     "Daita · the lane with no cars", 120, "public", None, "2025-09-07T09:15:00Z"),
    ("cap_sora_hanegi", "u_sora", "Plum blossoms come first", SORA_HANEGI_BODY, 35.6590, 139.6558,
     "Hanegi Park · the plum hill", 150, "public", None, "2025-02-22T01:40:00Z"),
    ("cap_sora_crew", "u_sora", "Saturday session", SORA_CREW_BODY, 35.6631, 139.6652,
     "Shimokitazawa · behind the supermarket", 100, "friends", None, "2026-06-01T03:00:00Z"),
    ("cap_noor_ikenoue", "u_noor", "Three weeks in a six-tatami room", NOOR_IKENOUE_BODY, 35.6604, 139.6731,
     "Ikenoue · above the dry cleaner", 150, "public", None, "2026-03-02T11:20:00Z"),
    ("cap_noor_demachi", "u_noor", "Breakfast with the kites", NOOR_DEMACHI_BODY, 35.0296, 135.7725,
     "Kamo River · the bench below Demachi bridge", 150, "public", None, "2026-01-13T23:50:00Z"),
    ("cap_noor_fushimi", "u_noor", "Count the keys", NOOR_FUSHIMI_BODY, 34.9672, 135.7713,
     "Fushimi Inari · the first fox gates", 150, "public", None, "2026-01-16T02:10:00Z"),
    ("cap_elena_nishijin", "u_elena", "Gold lines through the lattice", ELENA_NISHIJIN_BODY, 35.0315, 135.7433,
     "Nishijin · a lane of wooden lattices", 150, "public", None, "2025-10-20T07:05:00Z"),
    ("cap_elena_yotsutsuji", "u_elena", "Golden hour at Yotsutsuji", ELENA_YOTSUTSUJI_BODY, 34.9655, 135.7840,
     "Fushimi Inari · the Yotsutsuji lookout", 150, "public", None, "2025-11-08T07:40:00Z"),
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
    # Public capsules: Elena in Kyoto (Oct-Nov 2025), Mika passing by
    ("cmt_seed_lattice_1", "cap_elena_nishijin", "u_mika",
     "Local here. My grandmother grew up three houses down this lane. She would love that a "
     "photographer from Barcelona spent a month on it. Try the tofu shop at the corner before you leave.",
     "2025-10-30T07:30:00Z"),
    ("cmt_seed_lattice_2", "cap_elena_nishijin", "u_elena",
     "I did! Silken tofu, eaten standing up, in the rain. Best thing in Kyoto. Thank you.",
     "2025-11-02T03:12:00Z"),
    ("cmt_seed_yotsutsuji_1", "cap_elena_yotsutsuji", "u_mika",
     "Lived in Kyoto my whole life and never stayed up here for the lights. Did it tonight because "
     "of you. South to north, exactly like you said.",
     "2025-11-23T09:05:00Z"),
    # Noor in Kyoto (Jan 2026)
    ("cmt_seed_lattice_3", "cap_elena_nishijin", "u_noor",
     "January, four o'clock, no sun at all. I'll come back in autumn just for the gold lines.",
     "2026-01-20T07:00:00Z"),
    ("cmt_seed_yotsutsuji_2", "cap_elena_yotsutsuji", "u_noor",
     "Climbed up at 4:30 in January and nearly froze, but the lights came on at 5:10, south to north. "
     "I clapped. Alone. On a mountain.",
     "2026-01-17T08:20:00Z"),
    ("cmt_seed_kites_1", "cap_noor_demachi", "u_leo",
     "Osaka guy here, can confirm. A kite took half my croquette in 2019 and I still think about it.",
     "2026-01-24T03:40:00Z"),
    ("cmt_seed_keys_1", "cap_noor_fushimi", "u_leo",
     "Found one holding a ball, near the Kumataka pond. Not a jewel, a ball. I'm sure of it.",
     "2026-02-01T05:25:00Z"),
    ("cmt_seed_keys_2", "cap_noor_fushimi", "u_noor",
     "A ball?! I'm going back with a camera. Thank you, stranger.",
     "2026-02-01T11:02:00Z"),
    # Noor in Tokyo (Feb-Mar 2026), Sora's neighbourhood
    ("cmt_seed_station_1", "cap_an_station", "u_noor",
     "Day one in Tokyo and this note saved me. Walked south first, like you said. "
     "Bought a jacket for 800 yen. The north side is too expensive for me, you were right.",
     "2026-02-10T06:45:00Z"),
    ("cmt_seed_station_2", "cap_an_station", "u_sora",
     "Grew up in Daita, approve of this note. One addition: the green path has a skate lane at the "
     "Daita end. Watch out for me.",
     "2026-02-11T10:30:00Z"),
    ("cmt_seed_station_3", "cap_an_station", "u_an",
     "Noor, 800 yen is a local-level score. Sora, noted. I'll walk on the other side.",
     "2026-02-12T12:15:00Z"),
    ("cmt_seed_hanegi_1", "cap_sora_hanegi", "u_noor",
     "Came on a Tuesday, sat on your wall, drank your coffee. The smell! Nobody told me plum "
     "blossoms smell like that.",
     "2026-02-24T01:50:00Z"),
    ("cmt_seed_hanegi_2", "cap_sora_hanegi", "u_sora",
     "Told you. Weekdays only, though. Saturdays it's mine.",
     "2026-02-25T09:10:00Z"),
    ("cmt_seed_daita_1", "cap_sora_daita", "u_noor",
     "Walked it, no skateboard. Met the grandmother and the shiba at 6:00 exactly. "
     "The corn soup trick works.",
     "2026-02-15T09:05:00Z"),
    ("cmt_seed_ikenoue_1", "cap_noor_ikenoue", "u_sora",
     "The dry cleaner man is my uncle's friend. He asked about you last week. Come back.",
     "2026-03-20T08:40:00Z"),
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
    ("cap_elena_nishijin", "u_mika", "🙌", "2025-10-30T07:30:00Z"),
    ("cap_elena_yotsutsuji", "u_mika", HEART, "2025-11-23T09:05:00Z"),
    ("cap_elena_yotsutsuji", "u_noor", "🥹", "2026-01-17T08:20:00Z"),
    ("cap_noor_demachi", "u_leo", "😂", "2026-01-24T03:40:00Z"),
    ("cap_noor_fushimi", "u_leo", "🙌", "2026-02-01T05:25:00Z"),
    ("cap_an_station", "u_noor", HEART, "2026-02-10T06:45:00Z"),
    ("cap_an_station", "u_sora", "🙌", "2026-02-11T10:30:00Z"),
    ("cap_sora_hanegi", "u_noor", "🌸", "2026-02-24T01:50:00Z"),
    ("cap_sora_daita", "u_noor", "😂", "2026-02-15T09:05:00Z"),
    ("cap_noor_ikenoue", "u_sora", "🥹", "2026-03-20T08:40:00Z"),
]


def insert_capsules(conn: Connection, capsules: Sequence[tuple], comments: Sequence[tuple],
                    reactions: Sequence[tuple]) -> None:
    """Capsules, comments and reactions as tuples in the *_COLUMNS order (also used by the
    second cast, backend/app/seed/kanto/capsules.py)."""
    insert_rows(conn, "capsules", CAPSULE_COLUMNS, capsules)
    insert_rows(conn, "capsule_comments", COMMENT_COLUMNS, comments)
    insert_rows(conn, "capsule_reactions", REACTION_COLUMNS, reactions)


def seed(conn: Connection) -> None:
    if not table_is_empty(conn, "capsules"):
        return  # already seeded (or users created their own capsules)
    insert_capsules(conn, CAPSULES, COMMENTS, REACTIONS)
