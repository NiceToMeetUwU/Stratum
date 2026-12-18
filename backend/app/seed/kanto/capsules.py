"""Second demo cast: time capsules, comments and reactions.

Every capsule sits where its author's footprints were on that day (trails.py), and
comments come only from people who were there (a friend for 'friends' capsules).
Public capsules near Ookayama and Jiyugaoka are about 6 km from An's home, so An
sees them with "Show strangers' capsules" on: that is where the two casts meet.
"""
from ...core.db import Connection
from ...features.capsules import service
from ...features.capsules.schemas import HEART

COLUMNS = ("id", "user_id", "title", "body", "lat", "lng", "place_label",
           "unlock_radius_m", "visibility", "open_at", "created_at")

TOMAS_BENZAITEN = """If you found this, you found the waterfall. Most people walk past the driveway at the top and never know.

The spring under your feet feeds Senzoku-ike, a kilometre south. A neighbour told me the whole valley used to be rice paddies watered from here. Stand still for a minute: the waterfall, a crow, someone's washing machine upstairs. That is Ookayama.

Come back in daylight if it's dark. They switch the water off at night."""

HARU_DUCKLINGS = """Tomás, you asked why I walk the same loop every morning.

Six ducklings this year. On the first day they could barely keep up with their mother; this week the smallest one swam out alone to the boathouse and came back. Thirty years of this pond and that still makes my morning.

Walk it with me on Sunday. Six o'clock, east boardwalk. I'll bring the tea."""

YUI_NEKOJARASHI = """Picnic rules of Nekojarashi Park, as taught by a four-year-old and a six-year-old:

1. Shoes off on the grass, on in the mosaic stream (it's slippery).
2. The funny-shaped toilet building is a castle.
3. The neighbours mow the grass, so we say thank you to the grass.
4. Everything we bring, we take home. There are no bins, and that is the point.

Enjoy it. It's the quietest lawn near the station."""

KENJI_FUTURE = """To me, a year from now:

Grandfather opened the shop in this arcade, and everyone has an opinion about what happens to these old buildings next. By the time you read this, you will know more than I do today.

Whatever happened: you still know every regular's rice by heart, and the Megami Matsuri still ends with you on the shop step with a beer. Don't forget the sound of the shutters going up at eight."""

AOI_TOMYODAI = """This wooden lighthouse was built in 1880, when the fishing boats came home by its lamp. My grandfather swore he steered by it as a boy; my mother says he's off by thirty years. Both of them are proud of it anyway.

They light it once a year now, at the January coming-of-age festival. If you're reading this in winter, come back on that evening. When the lamp comes on, the whole crowd goes quiet for a second, like the boats are still out there."""

MEGAN_GYODA = """You are standing inside a circle. You can't see it from here: open your map.

This round road traces a navy radio station built in 1915. A tower taller than anything around here once stood in the middle, and it sent the message that started the war in the Pacific. They took it down in 1971 and built flats and a playground.

I teach English three streets away. Half my students live inside the circle and had never noticed. Now you have."""

HARU_KANAZAWA = """The gardeners were tying the snow ropes on the pines when I arrived: hundreds of straw lines from the top of each tree, like tent poles. They do it every November before the heavy snow.

I'm seventy-one and it was my first time in Kanazawa. Don't wait as long as I did. Come early, before the tour groups, and sit by the lantern while the gardeners work."""

YUI_KAMAKURA = """Hydrangea season tips from a mum who queued with two kids:

Get to Hasedera before nine. The hydrangea path has timed tickets on weekends, and they run out by mid-morning. The cave at the bottom is cool on hot days, and the kids loved the little stone statues.

Afterwards, walk down to Yuigahama and let everyone fall asleep on the train home."""

DAICHI_HAKONE = """No email at the lake. That was the rule for this trip.

Three months of the Tozai Line at 7:42, and then this: the red torii standing in the water, mist on Lake Ashi, a boat that looks like a pirate ship going past.

Aoi, Megan: next quarter we all come. I'll book the ryokan."""

AOI_SAPPORO = """Snow, but the dry kind! It squeaks under your boots. In Funabashi we get slush twice a year and call it winter.

The ice sculptures in Odori Park are taller than our boathouse. Bought soup curry for the whole family at the airport and ate one on the bench before boarding."""

MEGAN_FERRY = """Cyclists: buy your ferry ticket on board with a coin, roll your bike to the front, and enjoy the shortest sea crossing of your life.

I did the Shimanami Kaido as far as the Innoshima Bridge and back. My legs are still angry. The view from the bridge is worth every hill."""

CAPSULES = [
    ("cap_tomas_benzaiten", "u_tomas", "If you found the waterfall", TOMAS_BENZAITEN, 35.6114, 139.6870,
     "Ookayama · Shimizukubo Benzaiten", 100, "public", None, "2026-03-14T01:00:00Z"),
    ("cap_haru_ducklings", "u_haru", "Ducklings, year thirty", HARU_DUCKLINGS, 35.6020, 139.6914,
     "Senzoku-ike · east boardwalk", 150, "friends", None, "2026-05-20T21:40:00Z"),
    ("cap_yui_nekojarashi", "u_yui", "Picnic rules of Nekojarashi Park", YUI_NEKOJARASHI, 35.6097, 139.6597,
     "Jiyugaoka · Nekojarashi Park", 120, "public", None, "2026-05-17T02:30:00Z"),
    ("cap_kenji_future", "u_kenji", "To me, a year from now", KENJI_FUTURE, 35.6093, 139.6697,
     "Jiyugaoka · Hikari-gai arcade", 150, "private", "2027-10-12T00:00:00Z", "2026-10-12T00:00:00Z"),
    ("cap_aoi_tomyodai", "u_aoi", "The light my grandfather steered by", AOI_TOMYODAI, 35.6962, 139.9931,
     "Funabashi · Daijingu lighthouse", 150, "public", None, "2026-01-12T09:40:00Z"),
    ("cap_megan_gyoda", "u_megan", "You are standing inside a circle", MEGAN_GYODA, 35.7199, 139.9712,
     "Funabashi · Gyoda Park", 200, "public", None, "2026-02-08T03:30:00Z"),
    ("cap_haru_kanazawa", "u_haru", "Snow ropes at Kenrokuen", HARU_KANAZAWA, 36.5621, 136.6623,
     "Kanazawa · Kenrokuen", 150, "public", None, "2025-11-29T04:30:00Z"),
    ("cap_yui_kamakura", "u_yui", "Hydrangea queue tips", YUI_KAMAKURA, 35.3124, 139.5331,
     "Kamakura · Hasedera", 150, "public", None, "2026-06-14T04:00:00Z"),
    ("cap_daichi_hakone", "u_daichi", "No email at the lake", DAICHI_HAKONE, 35.2047, 139.0254,
     "Hakone · Lake Ashi torii", 150, "friends", None, "2026-07-18T05:00:00Z"),
    ("cap_aoi_sapporo", "u_aoi", "Snow, but the dry kind", AOI_SAPPORO, 43.0605, 141.3488,
     "Sapporo · Odori Park", 200, "friends", None, "2026-02-06T02:00:00Z"),
    ("cap_megan_ferry", "u_megan", "Cyclists: coins ready", MEGAN_FERRY, 34.4078, 133.1995,
     "Onomichi · Mukaishima ferry pier", 150, "public", None, "2025-10-10T23:20:00Z"),
]

# (id, capsule_id, user_id, body, created_at)
COMMENTS = [
    ("cmt_kanto_ducklings_1", "cap_haru_ducklings", "u_tomas",
     "Counted five on my way to the lab this morning. Where is number six?", "2026-05-21T21:10:00Z"),
    ("cmt_kanto_ducklings_2", "cap_haru_ducklings", "u_haru",
     "Under the reeds by the boathouse. She's the shy one. Sunday, six o'clock.", "2026-05-21T22:00:00Z"),
    ("cmt_kanto_benzaiten_1", "cap_tomas_benzaiten", "u_kenji",
     "Found it on my way back from the campus cherries. You did not discover this, my grandmother did.",
     "2026-04-04T06:00:00Z"),
    ("cmt_kanto_benzaiten_2", "cap_tomas_benzaiten", "u_megan",
     "Tomás made me promise to read this before he'd show me the pond. Worth it.", "2026-05-09T05:40:00Z"),
    ("cmt_kanto_tomyodai_1", "cap_aoi_tomyodai", "u_megan",
     "I was there! The lamp came on and the whole crowd went quiet, exactly like you said.",
     "2026-01-12T10:10:00Z"),
    ("cmt_kanto_gyoda_1", "cap_megan_gyoda", "u_daichi",
     "Walked the whole circle on August 15th. Your note was the only other person there.",
     "2026-08-15T00:50:00Z"),
    ("cmt_kanto_nekojarashi_1", "cap_yui_nekojarashi", "u_kenji",
     "Sat on your grass, said thank you to it, took my trash home. Rule 4 is the hardest.",
     "2026-06-01T06:00:00Z"),
]

REACTIONS = [
    ("cap_haru_ducklings", "u_tomas", HEART, "2026-05-21T21:10:00Z"),
    ("cap_tomas_benzaiten", "u_kenji", "😂", "2026-04-04T06:00:00Z"),
    ("cap_tomas_benzaiten", "u_megan", "🙌", "2026-05-09T05:40:00Z"),
    ("cap_aoi_tomyodai", "u_megan", "🥹", "2026-01-12T10:10:00Z"),
    ("cap_megan_gyoda", "u_daichi", "🙌", "2026-08-15T00:50:00Z"),
    ("cap_yui_nekojarashi", "u_kenji", HEART, "2026-06-01T06:00:00Z"),
]


def seed(conn: Connection) -> None:
    existing = {r["id"] for r in conn.execute("SELECT id FROM capsules WHERE id LIKE 'cap_%'")}
    service.insert_rows(conn, "capsules", COLUMNS, [c for c in CAPSULES if c[0] not in existing])
    new = {c[0] for c in CAPSULES} - existing
    service.insert_rows(conn, "capsule_comments", ("id", "capsule_id", "user_id", "body", "created_at"),
                        [c for c in COMMENTS if c[1] in new])
    service.insert_rows(conn, "capsule_reactions", ("capsule_id", "user_id", "emoji", "created_at"),
                        [r for r in REACTIONS if r[0] in new])
