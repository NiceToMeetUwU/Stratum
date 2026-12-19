"""discover feature: demo seed data (merchants, their recommended places, reviews).

Idempotent: skipped when the merchants table already has rows. Never commits
(run_seed commits once at the end).
Merchant IDs and owner users are fixed (docs/ARCHITECTURE.md §6). Places mix
real public spots (landmarks, streets, nature) with FICTIONAL small shops.
Each review's author_role is computed with the same rule as live reviews
(service.review_role): the author's role relative to the PLACE's location.
Every place of this first cast gets an illustration at photo_url() (web/assets/places/<id>.svg).
insert_merchants / insert_place / insert_reviews / insert_review also seed the second cast
(backend/app/seed/kanto/places.py).
"""
import json
from typing import Any, Dict, List, Mapping, Optional, Sequence

from ...core.db import Connection
from ...core.areas import area_label_for
from ...core.seeding import SEED_CREATED_AT, insert_rows, table_is_empty, users_by_id
from ..users import role_service

MERCHANT_COLUMNS = ("id", "owner_user_id", "name", "category", "description", "lat", "lng",
                    "address", "area_label", "created_at")
PLACE_COLUMNS = ("id", "merchant_id", "added_by_user_id", "name", "category", "description", "lat", "lng",
                 "area_label", "hidden_gem", "tags", "photo_url", "created_at")
REVIEW_COLUMNS = ("id", "place_id", "user_id", "rating", "body", "author_role", "created_at")


def photo_url(place_id: str) -> str:
    """Seeded places use a bundled illustration, served from web/assets/places/."""
    return f"/assets/places/{place_id}.svg"


# (id, owner_user_id, name, category, description, lat, lng, address)
MERCHANTS = [
    ("m_kamo", "u_m_kamo", "Kamo Pour-Over Coffee", "cafe",
     "Six-seat pour-over bar by the Kamo delta. The owner walks the riverbank every morning at dawn.",
     35.0295, 135.7712, "3 min walk from Demachiyanagi Station, Sakyo Ward, Kyoto"),
    ("m_nishijin", "u_m_nishijin", "Nishijin Machiya Tea House", "cafe",
     "Tea house in a 100-year-old weaver's townhouse. Four generations in Nishijin, and we know every lane "
     "where the looms still clack.",
     35.0338, 135.7478, "Down a side lane near Imadegawa-Omiya, Kamigyo Ward, Kyoto"),
    ("m_onomichi", "u_m_onomichi", "Onomichi Slope Books", "shop",
     "Secondhand books halfway up Mt. Senkoji. The shop cats run the place.",
     34.4093, 133.2046, "Midway up the Mt. Senkoji slope, Onomichi, Hiroshima"),
    ("m_shimokita", "u_m_shimokita", "Shimokita Vintage & Vinyl", "shop",
     "Tiny vintage and vinyl shop down a Shimokita lane. Setagaya born, most nights at the little live "
     "houses.",
     35.6612, 139.6680, "4 min walk from Shimokitazawa Station West Exit, Kitazawa, Setagaya, Tokyo"),
    ("m_fushimi", "u_m_fushimi", "Inari Lane Sake Kitchen", "food",
     "Seven-seat counter one lane west of the Inari approach: Fushimi sake and small seasonal plates. The "
     "owner grew up below the mountain.",
     34.9668, 135.7703, "1 min walk from JR Inari Station, Fukakusa, Fushimi Ward, Kyoto"),
]

# Each place: reviews are (user_id, rating, created_at, body).
PLACES: List[Dict[str, Any]] = [
    # ---- Kyoto · Demachiyanagi (m_kamo) ---------------------------------------------
    {
        "id": "plc_kamo_turtles", "merchant_id": "m_kamo", "category": "nature",
        "name": "Turtle stepping stones on the Kamo River delta", "lat": 35.0297, "lng": 135.7723,
        "hidden_gem": True,
        "tags": ["early morning", "free", "family", "photo spot"], "created_at": "2023-03-01T00:00:00Z",
        "description": (
            "Where the Kamo and Takano rivers meet. Hop across on the turtle stones (after heavy rain, "
            "take the bridge). Come before 7: mist, herons, just a few joggers. Coffee on the grass at the "
            "tip of the delta is a proper local morning."
        ),
        "reviews": [
            ("u_mika", 5, "2024-05-12T22:10:00Z",
             "Been hopping these since primary school and I still come most weeks. Early morning is best: "
             "no people, lots of birds."),
            ("u_jay", 5, "2023-11-20T01:50:00Z",
             "Walked down from Shimogamo and the mist was still on the water. Crossed every turtle on my "
             "own and got weirdly emotional."),
            ("u_leo", 4, "2025-08-03T09:20:00Z",
             "Fun stones! Packed with kids in the afternoon, so come early like the tip says."),
            ("u_an", 5, "2025-10-26T00:05:00Z",
             "Coffee at the tip of the delta, two rivers turning into one. Now I get why Kyoto loves this "
             "river."),
        ],
    },
    {
        "id": "plc_kamo_tadasu", "merchant_id": "m_kamo", "category": "nature",
        "name": "Tadasu no Mori forest at Shimogamo Shrine", "lat": 35.0389, "lng": 135.7727,
        "hidden_gem": False,
        "tags": ["forest bathing", "World Heritage", "free"], "created_at": "2023-03-02T00:00:00Z",
        "description": (
            "Ancient forest on the way to Shimogamo Shrine, a few degrees cooler in summer. Start at Kawai "
            "Shrine in the south and wander north along the stream. In July the Mitarashi Festival has "
            "everyone wading barefoot in the icy pond."
        ),
        "reviews": [
            ("u_mika", 5, "2024-07-25T01:30:00Z",
             "I wade in at Mitarashi every year. Feet go numb, summer gets easier."),
            ("u_jay", 4, "2023-11-20T00:50:00Z",
             "Gorgeous autumn colours. Walked in from the south like the tip said and it got quieter with "
             "every step."),
            ("u_an", 5, "2025-10-26T02:40:00Z",
             "So much cooler under the trees. Can't believe this is in the middle of the city."),
        ],
    },
    {
        "id": "plc_kamo_masugata", "merchant_id": "m_kamo", "category": "shop",
        "name": "Demachi Masugata Shopping Street", "lat": 35.0302, "lng": 135.7688, "hidden_gem": True,
        "tags": ["shopping street", "local life", "rainy day"], "created_at": "2023-03-03T00:00:00Z",
        "description": (
            "Old covered arcade: tofu, pickles, mackerel sushi, a fishmonger with handwritten signs. "
            "Liveliest around 4 p.m., great on a rainy day. Nod before you take photos, and take home some "
            "pickles."
        ),
        "reviews": [
            ("u_mika", 4, "2025-02-08T07:20:00Z",
             "Half my dinners start here. The fishmonger tells you exactly how to cook what you buy."),
            ("u_leo", 5, "2025-08-03T06:00:00Z",
             "Saved a rainy day. The pickle lady explained every single one."),
            ("u_an", 4, "2025-10-25T07:45:00Z",
             "So much everyday life. Generous pickle samples, and I missed them back in Tokyo."),
        ],
    },
    {
        "id": "plc_kamo_koharu", "merchant_id": "m_kamo", "category": "food",
        "name": "Koharu Shokudo by the delta", "lat": 35.0287, "lng": 135.7702, "hidden_gem": True,
        "tags": ["set meals", "lunch", "cash only"], "created_at": "2023-03-04T00:00:00Z",
        "description": (
            "Family-run counter diner. Get the grilled fish of the day; the miso soup comes loaded with "
            "Kujo onions and the first rice refill is free. Opens 11:30, packed after noon. Cash only."
        ),
        "reviews": [
            ("u_mika", 5, "2024-11-02T03:00:00Z",
             "Best grilled mackerel in Kyoto. Hasn't changed in ten years."),
            ("u_jay", 4, "2023-11-20T02:45:00Z",
             "Perfect when you're traveling solo. Relaxed counter, lovely miso soup."),
            ("u_leo", 3, "2025-08-03T03:40:00Z",
             "Tasty and cheap, but a long wait after noon. Go before 12."),
        ],
    },
    {
        "id": "plc_kamo_takano", "merchant_id": "m_kamo", "category": "nature",
        "name": "Cherry-blossom walk on the Takano River embankment", "lat": 35.0360, "lng": 135.7765,
        "hidden_gem": True,
        "tags": ["cherry blossoms", "walking", "cycling"], "created_at": "2023-03-05T00:00:00Z",
        "description": (
            "Locals skip the Philosopher's Path and come here. Walk 15 minutes north up the east bank: "
            "cherries on both sides, hardly anyone around. Early April evenings are the best. It's a bike "
            "commute too, so keep to the side."
        ),
        "reviews": [
            ("u_mika", 5, "2025-04-04T09:10:00Z",
             "Where Kyoto people actually do hanami! Bring a bento, sit by the water, never crowded."),
            ("u_an", 4, "2025-10-26T01:00:00Z",
             "October, so no blossoms, but the river was crystal clear and the cherry leaves were turning. "
             "Mika won't stop talking about April, so I'll be back. Watch out for bikes."),
        ],
    },
    {
        "id": "plc_kamo_yoakari", "merchant_id": "m_kamo", "category": "nightlife",
        "name": "Yoakari standing bar on Imadegawa", "lat": 35.0293, "lng": 135.7680, "hidden_gem": True,
        "tags": ["standing bar", "sake", "solo friendly"], "created_at": "2023-03-06T00:00:00Z",
        "description": (
            "Eight-person standing bar off Imadegawa. Start with the three-glass sake flight and some oden "
            "daikon. Regulars love a chat, just no loud phone calls. Open till 11, closed Mondays."
        ),
        "reviews": [
            ("u_mika", 4, "2025-06-14T12:30:00Z",
             "My after-work stop. Never had a bad pick from the owner."),
            ("u_jay", 5, "2023-11-19T11:40:00Z",
             "The guy next to me bought me a glass and we talked for an hour in my bad Japanese. Best "
             "night of the trip."),
            ("u_leo", 4, "2025-08-02T12:10:00Z",
             "Tiny bar, great sake flight, super friendly locals."),
        ],
    },
    {
        "id": "plc_kamo_konoe", "merchant_id": "m_kamo", "category": "nature",
        "name": "Early weeping cherries at the Konoe mansion site, Kyoto Gyoen", "lat": 35.0283,
        "lng": 135.7618, "hidden_gem": False,
        "tags": ["cherry blossoms", "free", "picnic", "early spring"], "created_at": "2023-03-07T00:00:00Z",
        "description": (
            "Old weeping cherries over a pond in the north of Kyoto Gyoen. They bloom in late March, "
            "before everything else, so it's our first hanami of the year. Come at 8 on a weekday. Flat "
            "paths, fine for strollers."
        ),
        "reviews": [
            ("u_mika", 5, "2025-03-24T23:30:00Z",
             "My first hanami every year. When these peak, the Takano River ones are a week away."),
            ("u_leo", 4, "2026-03-27T01:00:00Z",
             "Came early on a weekday as suggested. Lots of photographers but still calm. Great "
             "reflections in the pond."),
        ],
    },
    {
        "id": "plc_kamo_shokokuji", "merchant_id": "m_kamo", "category": "culture",
        "name": "Shokokuji's quiet pine grounds", "lat": 35.0328, "lng": 135.7619, "hidden_gem": True,
        "tags": ["zen temple", "quiet", "free grounds"], "created_at": "2023-03-08T00:00:00Z",
        "description": (
            "Big Zen temple behind Doshisha that most people walk straight past. Free grounds, tall pines, "
            "near silence on weekdays. If the halls are open (spring and autumn), clap under the dragon on "
            "the ceiling and listen."
        ),
        "reviews": [
            ("u_mika", 5, "2024-10-12T06:00:00Z",
             "My shortcut home, just for the quiet. Come for the autumn opening and clap under the dragon."),
            ("u_an", 4, "2025-10-25T06:20:00Z",
             "Mika walked me through on the way back from Nishijin. Pines, gravel, silence, five minutes "
             "off a busy road."),
            ("u_leo", 4, "2025-08-02T05:30:00Z",
             "Shade under the pines on a 35-degree day. Halls were closed, grounds still worth it."),
        ],
    },
    {
        "id": "plc_kamo_asagiri", "merchant_id": "m_kamo", "category": "food",
        "name": "Asagiri Bakery's 7 a.m. window", "lat": 35.0328, "lng": 135.7752, "hidden_gem": True,
        "tags": ["bakery", "breakfast", "takeaway", "early morning"], "created_at": "2023-03-09T00:00:00Z",
        "description": (
            "One-man bakery that sells through a window. First batch at 7: get the salted butter roll and "
            "the miso-walnut loaf, then take them to the delta with one of our coffees. Mostly gone by 11. "
            "Closed Wednesdays."
        ),
        "reviews": [
            ("u_mika", 5, "2024-09-20T22:20:00Z",
             "Miso-walnut loaf every Saturday for years. He sets one aside for me now, which is the "
             "highest honor around here."),
            ("u_jay", 4, "2023-11-19T23:30:00Z",
             "Found the window on my last morning. Miso bread still warm, half gone before I reached "
             "Shimogamo."),
            ("u_an", 5, "2025-10-25T23:30:00Z",
             "Mika's Saturday ritual, moved to Sunday for me. Butter roll and coffee on the delta. I get "
             "why she won't move to Tokyo."),
        ],
    },
    {
        "id": "plc_kamo_mizugaki", "merchant_id": "m_kamo", "category": "other",
        "name": "Mizugaki-yu, the neighborhood bathhouse", "lat": 35.0275, "lng": 135.7690,
        "hidden_gem": True,
        "tags": ["sento", "evening", "local life", "budget"], "created_at": "2023-03-10T00:00:00Z",
        "description": (
            "Old neighborhood sento with a tiled Mt. Fuji on the wall. Towels and soap at the desk. Wash "
            "first, keep your towel out of the water, then hot bath and cold plunge. Quietest after 9 p.m."
        ),
        "reviews": [
            ("u_mika", 4, "2025-01-25T12:30:00Z",
             "Winter evenings here are a Demachi thing. The desk lady watched me grow up and still tells "
             "me to dry my hair."),
            ("u_an", 5, "2025-10-25T12:40:00Z",
             "First sento ever, with Mika as my guide. Was nervous about the rules, but everyone was kind. "
             "That cold plunge!"),
            ("u_leo", 4, "2025-08-02T13:30:00Z",
             "Perfect after a hot day and a sake flight. Nobody minded me figuring out the taps."),
        ],
    },
    {
        "id": "plc_kamo_kawaoto", "merchant_id": "m_kamo", "category": "stay",
        "name": "Kawaoto, a riverside townhouse guesthouse", "lat": 35.0262, "lng": 135.7728,
        "hidden_gem": False,
        "tags": ["machiya", "guesthouse", "river view"], "created_at": "2023-03-11T00:00:00Z",
        "description": (
            "Three-room townhouse inn right on the river. Ask for the upstairs river room and sleep with "
            "the window open a crack. The owner lends out bikes. Steep stairs, so pack light. Check-in "
            "until 10 p.m."
        ),
        "reviews": [
            ("u_an", 5, "2025-10-25T22:30:00Z",
             "Mika's flat is tiny, so she booked me in here. Woke up to the river, and the borrowed bike "
             "made the trip."),
            ("u_leo", 4, "2025-08-02T23:30:00Z",
             "Cozy, quiet, steep stairs. Bike to the delta in two minutes."),
        ],
    },
    # ---- Kyoto · Nishijin (m_nishijin) -----------------------------------------------
    {
        "id": "plc_nishi_senbon", "merchant_id": "m_nishijin", "category": "culture",
        "name": "Senbon Shakado (Daihoonji Temple)", "lat": 35.0317, "lng": 135.7432, "hidden_gem": True,
        "tags": ["national treasure", "quiet", "wooden architecture"], "created_at": "2023-04-01T00:00:00Z",
        "description": (
            "Main hall from 1227, the oldest wooden building in central Kyoto. Look for the sword marks on "
            "the pillars. Hardly any tour groups. In early December, Daikon-daki: steaming bowls of "
            "simmered daikon."
        ),
        "reviews": [
            ("u_mika", 5, "2024-12-07T02:00:00Z",
             "I queue for Daikon-daki every year. One bowl and you're warm all the way through."),
            ("u_jay", 4, "2023-11-20T04:15:00Z",
             "Took me ages to find the sword marks. 800 years old, just sitting in a back street."),
            ("u_leo", 4, "2026-03-15T04:10:00Z",
             "Quiet and beautiful. Nobody there on a weekday."),
        ],
    },
    {
        "id": "plc_nishi_kamishichiken", "merchant_id": "m_nishijin", "category": "culture",
        "name": "Kamishichiken's stone lanes at dusk", "lat": 35.0283, "lng": 135.7408, "hidden_gem": True,
        "tags": ["geisha district", "dusk", "photo etiquette"], "created_at": "2023-04-02T00:00:00Z",
        "description": (
            "Kyoto's oldest geisha district, much quieter than Gion. Lanterns go on around 5:30. If you "
            "meet a geiko, smile and step aside. Never chase anyone for photos. In summer the teahouse "
            "beer garden is open to everyone."
        ),
        "reviews": [
            ("u_mika", 5, "2025-07-19T10:00:00Z",
             "Summer beer garden, every year. Beer in a teahouse garden is our little luxury."),
            ("u_an", 4, "2025-10-25T09:00:00Z",
             "The lanterns came on at dusk and the whole street went quiet without anyone saying a word."),
            ("u_leo", 5, "2026-03-14T09:30:00Z",
             "Way calmer than Gion. Follow the etiquette tip, it matters."),
        ],
    },
    {
        "id": "plc_nishi_funaoka", "merchant_id": "m_nishijin", "category": "nature",
        "name": "Sunset from Funaokayama", "lat": 35.0388, "lng": 135.7432, "hidden_gem": True,
        "tags": ["sunset", "free", "short hike"], "created_at": "2023-04-03T00:00:00Z",
        "description": (
            "A 112 m hill with the whole city in view. Ten minutes up the steps from Kenkun Shrine; the "
            "big rock at the top is the sunset spot. On August 16 you can see several Okuribi fires at "
            "once. No lights on the path, so bring a flashlight."
        ),
        "reviews": [
            ("u_mika", 5, "2024-08-16T10:30:00Z",
             "Okuribi night with my family, several of the fires at once. A real Kyoto-people spot."),
            ("u_jay", 5, "2023-11-18T07:35:00Z",
             "Ten minutes of stairs for a sunset over all of Kyoto. Won me over on day one."),
            ("u_an", 4, "2025-10-26T08:20:00Z",
             "Easy little hill. Really dark on the way down, glad I read the flashlight tip."),
        ],
    },
    {
        "id": "plc_nishi_tenjin", "merchant_id": "m_nishijin", "category": "shop",
        "name": "Tenjin-san market at Kitano Tenmangu", "lat": 35.0312, "lng": 135.7351, "hidden_gem": False,
        "tags": ["market", "25th of each month", "antiques"], "created_at": "2023-04-04T00:00:00Z",
        "description": (
            "Flea market at Kitano Tenmangu on the 25th of every month: old kimono, ceramics, sweets, "
            "bonsai. Get there before 8, before the collectors. Haggle with a smile. February, with the "
            "plum blossoms, is the best."
        ),
        "reviews": [
            ("u_mika", 4, "2025-02-25T00:30:00Z",
             "Before 8 really makes a difference. Found a gorgeous piece of old Nishijin brocade."),
            ("u_leo", 3, "2025-05-25T03:00:00Z",
             "Interesting, but packed by 11am and tourist prices."),
        ],
    },
    {
        "id": "plc_nishi_itoya", "merchant_id": "m_nishijin", "category": "food",
        "name": "Itoya Udon", "lat": 35.0346, "lng": 135.7462, "hidden_gem": True,
        "tags": ["udon", "yuba", "loom sounds"], "created_at": "2023-04-05T00:00:00Z",
        "description": (
            "Tiny udon shop among the weaving workshops. Get the Kinugasa udon with sweet yuba. You can "
            "hear the loom next door while you eat. Lunch only, until the broth runs out (usually around "
            "1:30)."
        ),
        "reviews": [
            ("u_mika", 4, "2025-01-18T03:10:00Z",
             "Kinugasa udon in winter. Drank every drop of the broth."),
            ("u_jay", 5, "2023-11-20T03:50:00Z",
             "Loom clacking next door while I ate. Only in Nishijin."),
            ("u_an", 5, "2025-10-25T03:15:00Z",
             "Sweet yuba, clean broth. Worth the 20-minute wait."),
        ],
    },
    {
        "id": "plc_nishi_seimei", "merchant_id": "m_nishijin", "category": "culture",
        "name": "Seimei Shrine and Ichijo Modoribashi", "lat": 35.0278, "lng": 135.7512,
        "hidden_gem": False,
        "tags": ["shrine", "history", "free", "short walk"], "created_at": "2023-04-06T00:00:00Z",
        "description": (
            "Small, busy shrine to the Heian diviner Abe no Seimei, with his star everywhere. Come before "
            "10. Then walk two minutes south to the little Ichijo Modoribashi bridge and follow the stream "
            "path."
        ),
        "reviews": [
            ("u_mika", 4, "2025-01-04T01:00:00Z",
             "I get a charm here every New Year. The bridge and the stream path are what locals actually "
             "love."),
            ("u_an", 4, "2025-10-25T01:30:00Z",
             "Promised a friend in Tokyo a star charm. Tiny shrine, packed by 11, glad we came early."),
            ("u_leo", 3, "2026-03-15T01:00:00Z",
             "Tiny and full of tour groups. The stream path was the nicer part."),
        ],
    },
    {
        "id": "plc_nishi_imamiya", "merchant_id": "m_nishijin", "category": "culture",
        "name": "Aburi-mochi at Imamiya Shrine's east gate", "lat": 35.0457, "lng": 135.7432,
        "hidden_gem": True,
        "tags": ["shrine", "sweets", "old Kyoto"], "created_at": "2023-04-07T00:00:00Z",
        "description": (
            "Two old aburi-mochi shops face each other at Imamiya Shrine's east gate. Tiny "
            "charcoal-grilled rice cakes in sweet white miso, with a pot of tea. Locals never say which "
            "side they prefer. Weekday afternoons are best."
        ),
        "reviews": [
            ("u_mika", 5, "2024-04-20T06:00:00Z",
             "My grandmother had a favorite side and so do I. Not telling. Charcoal and sweet miso taste "
             "like spring to me."),
            ("u_an", 5, "2025-10-26T06:30:00Z",
             "Mika made me pick a side without looking. Smoky, sweet, eaten in the sun before we walked to "
             "Funaokayama for the sunset."),
            ("u_leo", 4, "2025-05-25T05:30:00Z",
             "Came up after the Tenjin market. One plate is not enough. Had two."),
        ],
    },
    {
        "id": "plc_nishi_hatamoto", "merchant_id": "m_nishijin", "category": "shop",
        "name": "Hatamoto weaving workshop", "lat": 35.0352, "lng": 135.7455, "hidden_gem": True,
        "tags": ["crafts", "workshop", "Nishijin-ori", "rainy day"], "created_at": "2023-04-08T00:00:00Z",
        "description": (
            "A weaving family's workshop, open Monday to Saturday. Watch the big jacquard loom, then weave "
            "a little silk square yourself (about 40 minutes). Book a day ahead. The scrap basket by the "
            "door has real Nishijin brocade for a few hundred yen."
        ),
        "reviews": [
            ("u_an", 5, "2025-10-25T04:30:00Z",
             "Wove my own little silk square in forty minutes, with the big loom clattering next door."),
            ("u_mika", 4, "2024-12-14T02:00:00Z",
             "Lived in Kyoto all my life and never tried weaving. The scrap basket is dangerous: I left "
             "with twelve."),
            ("u_leo", 4, "2026-03-14T05:30:00Z",
             "Booked a day ahead, glad I did. Patient teacher, real working shop."),
        ],
    },
    {
        "id": "plc_nishi_kotone", "merchant_id": "m_nishijin", "category": "food",
        "name": "Kotone, an obanzai counter", "lat": 35.0320, "lng": 135.7492, "hidden_gem": True,
        "tags": ["obanzai", "dinner", "home cooking", "sake"], "created_at": "2023-04-09T00:00:00Z",
        "description": (
            "Eight-seat counter with a dozen bowls of obanzai, everyday Kyoto home cooking. Point at four "
            "or five and get them with rice, or with warm sake. Opens at 6; the best bowls are gone by 8."
        ),
        "reviews": [
            ("u_mika", 5, "2025-03-07T10:30:00Z",
             "The okara tastes like my grandmother's. Go early, the eggplant is always gone by eight."),
            ("u_an", 5, "2025-10-25T10:00:00Z",
             "Dinner after the Kamishichiken lanterns. Pointing at bowls is the best menu ever."),
            ("u_leo", 4, "2026-03-14T10:30:00Z",
             "Small portions of home cooking, so I ordered six. Lovely owner."),
        ],
    },
    {
        "id": "plc_nishi_orime", "merchant_id": "m_nishijin", "category": "stay",
        "name": "Orime, a weaver's townhouse inn", "lat": 35.0310, "lng": 135.7450, "hidden_gem": False,
        "tags": ["machiya", "inn", "one group a night"], "created_at": "2023-04-10T00:00:00Z",
        "description": (
            "Weaver's townhouse for one group a night. The old loom room is now a tatami living room under "
            "a skylight, and there's a deep wooden bath. The owners live two doors down and leave you a "
            "hand-drawn map. Cold in winter, ask for an extra quilt."
        ),
        "reviews": [
            ("u_leo", 5, "2026-03-14T23:00:00Z",
             "Whole house to myself. Wooden bath, silent lanes, and the owners dropped by with a map. Best "
             "stay in Kyoto."),
            ("u_mika", 4, "2024-11-24T02:00:00Z",
             "Booked it for my parents' anniversary and ended up staying for tea. That skylight in the "
             "morning!"),
        ],
    },
    # ---- Kyoto · Fushimi Inari (m_kamo / m_nishijin / m_fushimi) ---------------------------
    {
        "id": "plc_fushimi_backtrail", "merchant_id": "m_nishijin", "category": "nature",
        "name": "Inari's quiet back trail (via Tanaka Shrine)", "lat": 34.9708, "lng": 135.7832,
        "hidden_gem": True,
        "tags": ["hiking", "avoid crowds", "early morning"], "created_at": "2023-05-01T00:00:00Z",
        "description": (
            "Most people turn back at Yotsutsuji. Head north instead, past Tanaka Shrine toward Kojin "
            "Peak: fewer gates, bamboo, just crows and your footsteps. About two hours of stone steps. "
            "Bring water and start down before 4."
        ),
        "reviews": [
            ("u_jay", 5, "2023-11-19T07:20:00Z",
             "Shoulder to shoulder at first, then I turned onto this path and had the mountain to myself. "
             "Favorite hike ever."),
            ("u_leo", 4, "2025-11-23T01:00:00Z",
             "Great escape from the crowds. Steep stairs, bring water."),
        ],
    },
    {
        "id": "plc_fushimi_kitsune", "merchant_id": "m_kamo", "category": "food",
        "name": "Kogitsune standing udon", "lat": 34.9661, "lng": 135.7702, "hidden_gem": True,
        "tags": ["standing counter", "kitsune udon", "budget"], "created_at": "2023-05-02T00:00:00Z",
        "description": (
            "Standing-only udon two lanes west of the shrine approach. Kitsune udon, sweet fried tofu on "
            "top, under 600 yen. Opens at 7. Eat up and make room for the next person."
        ),
        "reviews": [
            ("u_jay", 4, "2023-11-19T08:30:00Z",
             "Just right after the mountain. Super sweet tofu, and eating standing up is half the fun."),
            ("u_leo", 5, "2026-01-02T23:20:00Z",
             "Best cheap breakfast near Inari. In and out in 10 minutes."),
        ],
    },
    {
        "id": "plc_fushimi_sekihoji", "merchant_id": "m_nishijin", "category": "culture",
        "name": "The 500 Rakan of Sekihoji", "lat": 34.9612, "lng": 135.7745, "hidden_gem": True,
        "tags": ["quiet", "bamboo grove", "no photos"], "created_at": "2023-05-03T00:00:00Z",
        "description": (
            "Five minutes south of Inari: 500 stone disciples designed by Ito Jakuchu, every face "
            "different, lots of moss. No photos allowed. Small fee, very few visitors. Best right after "
            "rain."
        ),
        "reviews": [
            ("u_jay", 5, "2023-11-19T05:05:00Z",
             "No photos, so I actually remember it. Each one in the bamboo grove is cuter than the last."),
            ("u_mika", 5, "2024-06-15T02:30:00Z",
             "My rainy-season secret. The moss is greenest in June and I usually have the bamboo grove to "
             "myself."),
        ],
    },
    # (m_fushimi) Hidden gems sit at different distances from the shrine (~150 m to ~1 km), so a
    # walk from the station up the mountain reveals them one by one.
    {
        "id": "plc_fushimi_okusha", "merchant_id": "m_fushimi", "category": "culture",
        "name": "Omokaru-ishi wishing stones at the Okusha", "lat": 34.9666, "lng": 135.7757,
        "hidden_gem": False,
        "tags": ["shrine", "make a wish", "free", "early morning"], "created_at": "2023-05-04T00:00:00Z",
        "description": (
            "Past the first tunnel of gates, find the stone lanterns with round stones on top. Make a wish "
            "and lift: lighter than you thought means yes, heavier means keep working on it. Almost empty "
            "before 8. Put it down gently."
        ),
        "reviews": [
            ("u_jay", 4, "2023-11-19T06:20:00Z",
             "Way heavier than I expected. Guess I have work to do. The gates were packed before it, "
             "quieter right after."),
            ("u_mika", 5, "2024-01-06T23:30:00Z",
             "I lift it every January once the New Year crowds are gone. Light three years running, no "
             "complaints."),
            ("u_leo", 3, "2025-11-23T00:20:00Z",
             "Fun, but there was a queue for the stone by 9. Go early."),
        ],
    },
    {
        "id": "plc_fushimi_tofukuji", "merchant_id": "m_fushimi", "category": "nature",
        "name": "Tofukuji's Tsutenkyo bridge and maple valley", "lat": 34.9768, "lng": 135.7740,
        "hidden_gem": False,
        "tags": ["autumn leaves", "temple", "one stop from Inari"], "created_at": "2023-05-05T00:00:00Z",
        "description": (
            "One stop north of Inari. Tofukuji's Tsutenkyo bridge looks down on a valley of maples. "
            "Mid-to-late November is red and packed, so come at opening. Our plan: Tofukuji in the "
            "morning, then walk south and climb Inari in the afternoon."
        ),
        "reviews": [
            ("u_jay", 5, "2023-11-19T04:10:00Z",
             "Started here and walked south to Inari like the tip says. Peak leaves, peak crowds, still "
             "worth every shuffle."),
            ("u_mika", 4, "2024-06-08T00:30:00Z",
             "Kyoto people like it better in June. Green maples, no queue."),
            ("u_leo", 4, "2025-11-22T23:50:00Z",
             "Got there at opening and it was already busy. Did Inari's back trail the same morning. Great "
             "day trip from Osaka."),
        ],
    },
    {
        "id": "plc_fushimi_hakobune", "merchant_id": "m_fushimi", "category": "cafe",
        "name": "Kissa Hakobune, siphon coffee behind a lantern", "lat": 34.9683, "lng": 135.7716,
        "hidden_gem": True,
        "tags": ["kissaten", "breakfast", "siphon coffee", "cash only"], "created_at": "2023-05-06T00:00:00Z",
        "description": (
            "No sign, just a paper lantern, two lanes north of the approach. An old couple has been making "
            "siphon coffee here for decades. Morning set before 10: thick toast with red bean, an egg, "
            "coffee. Opens at 7. Cash only, no laptops."
        ),
        "reviews": [
            ("u_mika", 5, "2024-04-06T00:20:00Z",
             "My grandfather brought me here as a kid and the toast hasn't changed. Sit at the counter, "
             "not the window, and the owner will talk you through the beans."),
            ("u_jay", 4, "2023-11-19T04:45:00Z",
             "Walked in on the way down from Tofukuji because the lantern looked warm. Missed the morning "
             "set, but best coffee of the trip."),
            ("u_leo", 4, "2026-01-03T00:30:00Z",
             "Second breakfast after the standing udon place. Old-school and quiet. Bring cash."),
        ],
    },
    {
        "id": "plc_fushimi_komakura", "merchant_id": "m_fushimi", "category": "food",
        "name": "Komakura inari-zushi window by JR Inari Station", "lat": 34.9676, "lng": 135.7708,
        "hidden_gem": False,
        "tags": ["inari-zushi", "takeaway", "picnic"], "created_at": "2023-05-07T00:00:00Z",
        "description": (
            "Takeaway inari-zushi just north of JR Inari Station. Get the mixed box (classic, sansho-yuzu, "
            "sesame-burdock) and eat it halfway up the mountain. Opens at 8; the sansho ones are gone by "
            "1. Take your trash back down."
        ),
        "reviews": [
            ("u_jay", 4, "2023-11-19T13:10:00Z",
             "Sansho ones long gone by late afternoon, but the classic box was great on the train back."),
            ("u_mika", 4, "2025-03-15T02:30:00Z",
             "I walk every visiting friend past here. Ask for the yuzu one even if it's not on the board."),
            ("u_leo", 5, "2026-01-03T02:30:00Z",
             "Mixed box at 8, eaten halfway up. The sesame-burdock one surprised me most."),
        ],
    },
    {
        "id": "plc_fushimi_kogane", "merchant_id": "m_fushimi", "category": "shop",
        "name": "Kogane fox-mask atelier", "lat": 34.9705, "lng": 135.7710, "hidden_gem": True,
        "tags": ["crafts", "souvenir", "workshop"], "created_at": "2023-05-08T00:00:00Z",
        "description": (
            "A mask painter works in her front room with the door open. Hand-made papier-mache fox masks, "
            "no two alike. Book a day ahead to paint your own (about 90 minutes). Closed when it rains, "
            "since the paint won't dry."
        ),
        "reviews": [
            ("u_jay", 5, "2023-11-19T04:30:00Z",
             "Only stopped because the door was open. Watched her paint the eyes for ten minutes, then "
             "obviously bought it. It's on my wall in Taipei now."),
            ("u_mika", 5, "2025-12-20T05:00:00Z",
             "Got New Year masks for my nieces and she painted their names inside. Book the paint-your-own "
             "if you have a free afternoon."),
        ],
    },
    {
        "id": "plc_fushimi_ishidan", "merchant_id": "m_fushimi", "category": "food",
        "name": "Ishidan Chaya, a tea stop below Yotsutsuji", "lat": 34.9648, "lng": 135.7812,
        "hidden_gem": True,
        "tags": ["hiking", "rest stop", "amazake", "view"], "created_at": "2023-05-09T00:00:00Z",
        "description": (
            "Family teahouse just below Yotsutsuji, looking out over southern Kyoto. Hot amazake in "
            "winter, shaved ice in summer, soba if you're hungry. A bit pricier, since it's all carried up "
            "by hand. Take the far-left bench. Last orders around 4:30."
        ),
        "reviews": [
            ("u_jay", 4, "2023-11-19T06:45:00Z",
             "Sat down and my legs finally stopped shaking. Hot amazake, the whole city below."),
            ("u_mika", 4, "2024-11-30T06:30:00Z",
             "Fair prices once you remember someone carries it all up. My soba stop on the autumn climb."),
            ("u_leo", 4, "2025-11-23T00:40:00Z",
             "Perfect stop before the back trail. Shaved ice in November, no regrets."),
        ],
    },
    {
        "id": "plc_fushimi_kurakage", "merchant_id": "m_fushimi", "category": "nightlife",
        "name": "Kurakage, a sake bar in an old rice storehouse", "lat": 34.9630, "lng": 135.7690,
        "hidden_gem": True,
        "tags": ["sake", "evening", "small plates"], "created_at": "2023-05-10T00:00:00Z",
        "description": (
            "Where we drink after closing: an old rice storehouse turned twelve-seat sake bar. Fushimi "
            "sake only, three cups from three breweries. Warm in winter, with grilled tofu. From 5 p.m., "
            "closed Tuesdays."
        ),
        "reviews": [
            ("u_mika", 5, "2025-02-14T11:00:00Z",
             "The three-cup flight taught me more about Fushimi sake than twenty years in Kyoto. Warm, "
             "with the grilled tofu, in February: perfect."),
            ("u_leo", 4, "2025-11-23T09:00:00Z",
             "Tiny, warm, great sake. I'd come back to Fushimi just for this."),
        ],
    },
    # ---- Onomichi (m_onomichi) ---------------------------------------------------------
    {
        "id": "plc_ono_senkoji", "merchant_id": "m_onomichi", "category": "culture",
        "name": "Senkoji slope (walk up, skip the ropeway)", "lat": 34.4103, "lng": 133.2018,
        "hidden_gem": False,
        "tags": ["slopes", "sea views", "on foot"], "created_at": "2023-06-01T00:00:00Z",
        "description": (
            "Skip the ropeway and walk up from the shopping street: cats on the walls, the channel between "
            "the roofs. Turn around at Senkoji for the islands. Softest light at 7. Bring water, it's "
            "steeper than it looks."
        ),
        "reviews": [
            ("u_an", 5, "2024-09-14T23:30:00Z",
             "Climbed up at dawn, just me and the cats. Sparkling sea, worth every step."),
            ("u_leo", 4, "2025-05-04T01:20:00Z",
             "Steeper than expected but the view at the top is unreal."),
            ("u_mika", 4, "2026-05-03T00:40:00Z",
             "Even steeper than Kyoto's hills! Something new around every corner."),
        ],
    },
    {
        "id": "plc_ono_nekonohosomichi", "merchant_id": "m_onomichi", "category": "culture",
        "name": "Neko no Hosomichi (Cat Alley)", "lat": 34.4097, "lng": 133.2032, "hidden_gem": True,
        "tags": ["cats", "back alleys", "quiet"], "created_at": "2023-06-02T00:00:00Z",
        "description": (
            "Narrow path behind Ushitora Shrine, lined with painted lucky-cat stones, real cats on the "
            "roofs. Don't feed or pick them up. People live here, so keep it down. The cats come out after "
            "3."
        ),
        "reviews": [
            ("u_an", 5, "2024-09-15T06:30:00Z",
             "A ginger cat walked me down the whole alley. Private tour."),
            ("u_jay", 4, "2024-03-21T07:00:00Z",
             "Really narrow, everyone quietly watching the cats. Lovely."),
            ("u_leo", 3, "2025-05-04T03:00:00Z",
             "Cute, but only two cats at noon. Come later in the afternoon."),
        ],
    },
    {
        "id": "plc_ono_ushitora", "merchant_id": "m_onomichi", "category": "culture",
        "name": "The great camphor tree at Ushitora Shrine", "lat": 34.4094, "lng": 133.2041,
        "hidden_gem": True,
        "tags": ["shrine", "ancient tree", "free"], "created_at": "2023-06-03T00:00:00Z",
        "description": (
            "One of Onomichi's oldest shrines. The camphor tree is said to be 900 years old, and the "
            "ropeway skims right over it. Noticeably cooler in summer."
        ),
        "reviews": [
            ("u_an", 4, "2024-09-15T05:40:00Z",
             "Watching the ropeway glide over that giant tree felt like magic."),
            ("u_mika", 5, "2026-05-03T02:10:00Z",
             "Huge, peaceful tree. Best rest stop on the way up."),
        ],
    },
    {
        "id": "plc_ono_ferry", "merchant_id": "m_onomichi", "category": "other",
        "name": "Mukaishima ferry (the 100-yen sea commute)", "lat": 34.4078, "lng": 133.1995,
        "hidden_gem": True,
        "tags": ["ferry", "cycling", "budget"], "created_at": "2023-06-04T00:00:00Z",
        "description": (
            "Five-minute ferries to Mukaishima, full of students and cyclists. Just over 100 yen, bikes "
            "roll straight on. No timetable needed. At dusk, look back at the hillside lights."
        ),
        "reviews": [
            ("u_an", 5, "2024-09-15T09:10:00Z",
             "Watched the lights come on across the hills from Mukaishima. Wanted to move here on the "
             "spot."),
            ("u_jay", 5, "2024-03-21T08:30:00Z",
             "Crossed with a boatload of high-schoolers. Five minutes, loved it."),
            ("u_leo", 4, "2025-05-04T08:00:00Z",
             "Took my bike across for the Shimanami route. Super easy."),
        ],
    },
    {
        "id": "plc_ono_nami", "merchant_id": "m_onomichi", "category": "food",
        "name": "Namioto rice-ball stand, halfway up the slope", "lat": 34.4086, "lng": 133.2058,
        "hidden_gem": True,
        "tags": ["onigiri", "takeaway", "breakfast"], "created_at": "2023-06-05T00:00:00Z",
        "description": (
            "An elderly couple selling onigiri from their front door. Get the baby sardine with sansho and "
            "the Spanish mackerel, then eat them up at Senkoji. Cash only, closed Wednesdays, usually gone "
            "before 11."
        ),
        "reviews": [
            ("u_an", 5, "2024-09-15T00:20:00Z",
             "Bought two before the climb and ate them at the top looking at the sea. That nori smell."),
            ("u_mika", 4, "2026-05-03T00:10:00Z",
             "Grandma kept telling me to eat more. The Spanish mackerel one was a first for me."),
        ],
    },
    {
        "id": "plc_ono_ukigumo", "merchant_id": "m_onomichi", "category": "stay",
        "name": "Ukigumo, an old house inn at the top of the slope", "lat": 34.4112, "lng": 133.2063,
        "hidden_gem": True,
        "tags": ["old house", "sea views", "one group a night"], "created_at": "2023-06-06T00:00:00Z",
        "description": (
            "Early-Showa house at the very top of the slope, one group a night. A hundred-plus steps with "
            "your bags, then the channel and shipyard lights from upstairs. No TV; borrow any book off the "
            "shelf."
        ),
        "reviews": [
            ("u_an", 5, "2024-09-15T13:00:00Z",
             "Shipyard lights all evening, temple bells in the morning. Quietest night of my life."),
            ("u_leo", 4, "2025-05-04T12:30:00Z",
             "Lovely old house. Hauling luggage up the stairs is a workout though."),
        ],
    },
    # ---- Tokyo · Shimokitazawa (m_shimokita) -------------------------------------------
    {
        "id": "plc_shimo_ichibangai", "merchant_id": "m_shimokita", "category": "shop",
        "name": "Shimokitazawa Ichibangai shopping street", "lat": 35.6637, "lng": 139.6693,
        "hidden_gem": False,
        "tags": ["shopping street", "vintage", "strolling"], "created_at": "2023-07-01T00:00:00Z",
        "description": (
            "Locals skip the South Exit crowds for Ichibangai up north: a greengrocer, a bathhouse, old "
            "furniture, new vintage shops. Most vintage opens after noon."
        ),
        "reviews": [
            ("u_an", 4, "2025-06-21T05:00:00Z",
             "Everyone around here walks this street! The greengrocer by the bathhouse always sneaks me an "
             "extra tomato."),
            ("u_jay", 5, "2024-12-14T04:30:00Z",
             "Way nicer to browse than the South Exit. Found an old jacket I love."),
            ("u_mika", 4, "2025-04-05T04:00:00Z",
             "Wandered here while visiting An. So much vintage, just come after noon."),
        ],
    },
    {
        "id": "plc_shimo_senrogai", "merchant_id": "m_shimokita", "category": "culture",
        "name": "Shimokita Senrogai: walking the old railway line", "lat": 35.6608, "lng": 139.6640,
        "hidden_gem": True,
        "tags": ["strolling", "architecture", "free"], "created_at": "2023-07-02T00:00:00Z",
        "description": (
            "The old Odakyu tracks are now a long walkway from Higashi-Kitazawa to Setagaya-Daita. Dogs, "
            "kids, little plazas. On a clear day you might see Mt. Fuji from the overpass near Daita."
        ),
        "reviews": [
            ("u_an", 5, "2025-01-03T00:30:00Z",
             "My weekend morning walk. You really can see Fuji on a crisp winter day!"),
            ("u_leo", 4, "2025-09-20T04:00:00Z",
             "Nice walkway, good coffee stands along it."),
        ],
    },
    {
        "id": "plc_shimo_hachiman", "merchant_id": "m_shimokita", "category": "culture",
        "name": "Kitazawa Hachiman Shrine", "lat": 35.6662, "lng": 139.6634, "hidden_gem": True,
        "tags": ["shrine", "quiet", "festival"], "created_at": "2023-07-03T00:00:00Z",
        "description": (
            "Up the stone steps and Shimokita suddenly goes quiet. Our neighborhood shrine, with benches "
            "under big trees. At the festival in early September the mikoshi go through the shopping "
            "streets."
        ),
        "reviews": [
            ("u_an", 5, "2025-09-06T08:00:00Z",
             "I follow the mikoshi around every year at the festival. This is my Shimokita."),
            ("u_jay", 4, "2024-12-15T01:00:00Z",
             "An brought me here. Didn't think Shimokita had a corner this quiet."),
            ("u_mika", 4, "2025-04-06T03:00:00Z",
             "Up the steps and everything changes. Feels like a little Kyoto shrine."),
        ],
    },
    {
        "id": "plc_shimo_bside", "merchant_id": "m_shimokita", "category": "nightlife",
        "name": "B-Side, a late-night record bar", "lat": 35.6609, "lng": 139.6671, "hidden_gem": True,
        "tags": ["vinyl", "whisky", "late night"], "created_at": "2023-07-04T00:00:00Z",
        "description": (
            "Ten-seat basement bar, 3,000 records, every one picked by the owner. Write requests on a "
            "slip, don't touch the shelves. Wednesday is B-Side Night. From 8 p.m., one drink minimum, "
            "totally fine to come alone."
        ),
        "reviews": [
            ("u_an", 5, "2025-11-12T13:30:00Z",
             "Wednesday B-Side Night is how I recharge. The owner always surprises me."),
            ("u_jay", 4, "2024-12-14T15:00:00Z",
             "Requested something really obscure, the owner's eyes lit up, and we talked for ages."),
            ("u_leo", 5, "2025-09-20T13:00:00Z",
             "Incredible collection. Felt like a secret club."),
        ],
    },
    {
        "id": "plc_shimo_kozo", "merchant_id": "m_shimokita", "category": "food",
        "name": "Kozo soup curry at the end of the alley", "lat": 35.6624, "lng": 139.6662,
        "hidden_gem": True,
        "tags": ["soup curry", "lunch", "expect a queue"], "created_at": "2023-07-05T00:00:00Z",
        "description": (
            "Counter-only soup curry at the end of an alley. Chicken and vegetables, spice level 3, add "
            "the fried maitake. Weekend queue before the 11:30 opening; weekdays after 2 are easy. Say "
            "\"gochisosama\" on the way out."
        ),
        "reviews": [
            ("u_an", 4, "2025-03-08T05:20:00Z",
             "Level 3 is just right, and get the maitake. No queue on weekday afternoons."),
            ("u_mika", 5, "2025-04-05T02:45:00Z",
             "So rich and fragrant. An brought me here and I keep thinking about it."),
            ("u_leo", 4, "2025-09-20T02:40:00Z",
             "Waited 30 min on Saturday but worth it."),
            ("u_jay", 5, "2024-12-15T04:00:00Z",
             "Best soup curry I've had in Tokyo. Every vegetable fried perfectly."),
        ],
    },
    {
        "id": "plc_shimo_ryokudo", "merchant_id": "m_shimokita", "category": "nature",
        "name": "Cherry-blossom path along the Kitazawa River greenway", "lat": 35.6563, "lng": 139.6698,
        "hidden_gem": True,
        "tags": ["cherry blossoms", "strolling", "family"], "created_at": "2023-07-06T00:00:00Z",
        "description": (
            "Ten minutes south: a greenway over a buried river, with a little stream and cherry trees on "
            "both sides. Late March to early April it's our quiet hanami spot. Fireflies in early summer, "
            "so no flashlights please."
        ),
        "reviews": [
            ("u_an", 5, "2026-03-29T01:00:00Z",
             "Best cherry walk in Tokyo, if you ask me. Grab a coffee and go slow."),
            ("u_jay", 4, "2024-12-15T03:00:00Z",
             "No tourists, just dog walkers and bare cherry branches in the winter sun. An says it turns "
             "pink in April."),
        ],
    },
    {
        "id": "plc_shimo_camii", "merchant_id": "m_shimokita", "category": "culture",
        "name": "Tokyo Camii, the mosque on Inokashira-dori", "lat": 35.6681, "lng": 139.6764,
        "hidden_gem": False,
        "tags": ["architecture", "free", "Yoyogi-Uehara"], "created_at": "2023-07-07T00:00:00Z",
        "description": (
            "A white dome and minaret on Inokashira-dori, 15 minutes from Shimokita. Tokyo Camii is a "
            "working mosque, and visitors are welcome outside prayer times. Dress modestly, shoes off, "
            "women cover their hair, no photos of people praying. Look up on a sunny afternoon."
        ),
        "reviews": [
            ("u_jay", 5, "2024-12-14T06:00:00Z",
             "An walked me up from Shimokita. Didn't expect this on a Tokyo main road. Calmest hour of my "
             "trip."),
            ("u_an", 4, "2025-05-17T05:00:00Z",
             "I pass it on my runs and still look up every time. Visitors are welcome, just follow the "
             "dress rules."),
            ("u_leo", 4, "2025-09-20T07:30:00Z",
             "Beautiful inside. Quick, peaceful stop between Shimokita and Shibuya."),
        ],
    },
    {
        "id": "plc_shimo_hanegi", "merchant_id": "m_shimokita", "category": "nature",
        "name": "Plum blossoms on Hanegi Park's hill", "lat": 35.6586, "lng": 139.6553,
        "hidden_gem": False,
        "tags": ["plum blossoms", "park", "family", "February"], "created_at": "2023-07-08T00:00:00Z",
        "description": (
            "Hundreds of plum trees on a hill, 20 minutes west. They bloom in February, weeks before the "
            "cherries, and there's a plum festival. Weekday mornings are calm. The adventure playground is "
            "great for kids any time of year."
        ),
        "reviews": [
            ("u_an", 5, "2025-02-22T01:00:00Z",
             "My February ritual: plum blossoms, hot plum juice, slow walk home along the old tracks."),
            ("u_mika", 4, "2025-04-05T07:30:00Z",
             "A month too late for the plums, but An showed me the hill anyway. The adventure playground "
             "was wonderful chaos."),
            ("u_leo", 4, "2026-02-28T02:30:00Z",
             "Festival weekend. Crowded but cheerful, and the whole hill smelled of plum."),
        ],
    },
    {
        "id": "plc_shimo_hashigo", "merchant_id": "m_shimokita", "category": "cafe",
        "name": "Kissa Hashigo, up the stairs in Ikenoue", "lat": 35.6626, "lng": 139.6728,
        "hidden_gem": True,
        "tags": ["kissaten", "breakfast", "coffee jelly", "no laptops"], "created_at": "2023-07-09T00:00:00Z",
        "description": (
            "Up a ladder-steep staircase above a bike shop near Ikenoue: eight seats and a window right "
            "over the Inokashira Line. Get the coffee jelly with cream, and toast before 10. No laptops. "
            "Careful on the stairs."
        ),
        "reviews": [
            ("u_an", 5, "2025-11-30T00:30:00Z",
             "My Sunday-morning hideout. The coffee jelly is half the reason I live nearby."),
            ("u_jay", 4, "2024-12-15T00:10:00Z",
             "An's breakfast spot, and now I get it: trains rolling past at eye level while you eat your "
             "toast."),
            ("u_mika", 5, "2025-04-05T23:30:00Z",
             "Coffee jelly as good as anything in Kyoto, and I don't say that lightly. Felt like sneaking "
             "into someone's attic."),
        ],
    },
    {
        "id": "plc_shimo_corneramp", "merchant_id": "m_shimokita", "category": "nightlife",
        "name": "Corner Amp, a forty-person live house", "lat": 35.6628, "lng": 139.6652,
        "hidden_gem": True,
        "tags": ["live music", "indie", "late night"], "created_at": "2023-07-10T00:00:00Z",
        "description": (
            "Basement live house for about forty people, where new bands play their first shows. The "
            "schedule is taped by the stairs. Weeknights are cheap, one drink at the door. Earplugs at the "
            "bar for 100 yen."
        ),
        "reviews": [
            ("u_an", 5, "2025-07-11T13:00:00Z",
             "Saw three bands here before they got big. Weeknight shows are the best deal around."),
            ("u_jay", 5, "2024-12-14T13:00:00Z",
             "Four bands, forty people, one sweaty basement, and An knew the drummer. Unforgettable."),
            ("u_leo", 4, "2025-09-20T11:00:00Z",
             "Loud, cheap, fun. Then over to the record bar. Very Shimokita night."),
        ],
    },
    {
        "id": "plc_shimo_daitawindow", "merchant_id": "m_shimokita", "category": "stay",
        "name": "Daita Window, a six-room guesthouse", "lat": 35.6600, "lng": 139.6605,
        "hidden_gem": False,
        "tags": ["guesthouse", "quiet", "near the station"], "created_at": "2023-07-11T00:00:00Z",
        "description": (
            "Six-room guesthouse in an old 1970s block by Setagaya-Daita, ten minutes along the old "
            "tracks. Our neighborhood without sleeping above a bar: Daita goes quiet by 11. Small, bright "
            "rooms, a shared kitchen and maps from past guests. Top floor for winter Fuji views."
        ),
        "reviews": [
            ("u_jay", 5, "2024-12-15T02:00:00Z",
             "Stayed here to be near An. Quiet, clean, the old guests' maps were gold. Saw Fuji from the "
             "top floor on my last morning!"),
            ("u_mika", 4, "2025-04-06T01:30:00Z",
             "An's sofa is too short, so I stayed here. Small room, lots of light, pretty walk to her "
             "place."),
            ("u_leo", 3, "2025-09-20T23:00:00Z",
             "Fine for a night, but the rooms are tiny. Good location though."),
        ],
    },
    {
        "id": "plc_shimo_kamiyui", "merchant_id": "m_shimokita", "category": "shop",
        "name": "Kamiyui Letterpress", "lat": 35.6652, "lng": 139.6718, "hidden_gem": False,
        "tags": ["stationery", "letterpress", "souvenir", "workshop"], "created_at": "2023-07-12T00:00:00Z",
        "description": (
            "Letterpress studio near Higashi-Kitazawa, with an old press still running next to the "
            "counter. Postcards and notebooks with Setagaya street scenes. Saturday afternoons you can "
            "print your own (book ahead). Our favorite souvenir."
        ),
        "reviews": [
            ("u_an", 4, "2025-06-14T05:00:00Z",
             "All my New Year cards come from here. The owner remembers which paper I like."),
            ("u_mika", 5, "2025-04-05T06:00:00Z",
             "An booked us the Saturday session. Printed my mom a card with Shimokita's rooftops, and it's "
             "on her fridge now."),
            ("u_leo", 4, "2025-09-20T06:00:00Z",
             "Bought a calendar and some cards, watched the press for a bit. Lovely shop."),
        ],
    },
    {
        "id": "plc_shimo_hoshikuzu", "merchant_id": "m_shimokita", "category": "food",
        "name": "Hoshikuzu gyoza counter, Yoyogi-Uehara", "lat": 35.6693, "lng": 139.6790,
        "hidden_gem": True,
        "tags": ["gyoza", "dinner", "counter", "cheap eats"], "created_at": "2023-07-13T00:00:00Z",
        "description": (
            "Twelve-seat gyoza counter near Yoyogi-Uehara, every dumpling pleated by hand. Pan-fried "
            "gyoza, the boiled shiso ones and cucumber pickles. Dishes are numbered on the wall. Come at 6 "
            "or after 9. Closed Mondays."
        ),
        "reviews": [
            ("u_jay", 5, "2024-12-14T10:30:00Z",
             "Better than the gyoza back home in Taipei, and I don't say that lightly. An ordered by "
             "pointing at the numbers."),
            ("u_an", 4, "2025-08-06T12:15:00Z",
             "My too-tired-to-cook place. Always a seat after 9, and the owner slips you an extra pickle."),
            ("u_mika", 5, "2025-04-06T10:00:00Z",
             "After cherry blossoms in Yoyogi Park, An brought me here. The shiso gyoza were the surprise "
             "of the trip."),
        ],
    },
]


def insert_merchants(conn: Connection, merchants: Sequence[tuple], skip_existing: bool = False) -> None:
    """Merchants given as (id, owner_user_id, name, category, description, lat, lng, address,
    created_at); area_label comes from the location."""
    insert_rows(conn, "merchants", MERCHANT_COLUMNS,
                [m[:8] + (area_label_for(m[5], m[6]), m[8]) for m in merchants], skip_existing)


def insert_place(conn: Connection, place: Mapping[str, Any], photo: Optional[str] = None,
                 skip_existing: bool = False) -> None:
    """One place dict. A merchant's place has merchant_id; a local's spot has added_by
    instead, and is never a hidden gem and has no tags."""
    local_spot = "added_by" in place
    insert_rows(conn, "places", PLACE_COLUMNS, [(
        place["id"], place.get("merchant_id"), place.get("added_by"), place["name"], place["category"],
        place["description"], place["lat"], place["lng"], area_label_for(place["lat"], place["lng"]),
        0 if local_spot else (1 if place["hidden_gem"] else 0),
        "[]" if local_spot else json.dumps(place["tags"], ensure_ascii=False),
        photo, place["created_at"],
    )], skip_existing)


def insert_review(conn: Connection, review_id: str, place: Mapping[str, Any], user: Mapping[str, Any],
                  rating: int, created_at: str, body: str, skip_existing: bool = False) -> None:
    """One review. Same rule as live reviews (service.review_role): the author's role
    relative to the place's location, wherever they happened to be."""
    role = role_service.role_for(conn, user, place["lat"], place["lng"])
    insert_rows(conn, "reviews", REVIEW_COLUMNS,
                [(review_id, place["id"], user["id"], rating, body, role, created_at)], skip_existing)


def insert_reviews(conn: Connection, place: Mapping[str, Any], users: Mapping[str, Mapping[str, Any]],
                   skip_existing: bool = False) -> None:
    """The place's own reviews, (user_id, rating, created_at, body), as rev_<place>_<n>."""
    for i, (user_id, rating, created_at, body) in enumerate(place["reviews"], start=1):
        insert_review(conn, f"rev_{place['id'][4:]}_{i}", place, users[user_id], rating, created_at, body,
                      skip_existing)


def seed(conn: Connection) -> None:
    if not table_is_empty(conn, "merchants"):
        return  # already seeded
    users = users_by_id(conn)
    insert_merchants(conn, [m + (SEED_CREATED_AT,) for m in MERCHANTS])
    for place in PLACES:
        insert_place(conn, place, photo=photo_url(place["id"]))
        insert_reviews(conn, place, users)
