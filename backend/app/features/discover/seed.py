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
     "A six-seat pour-over coffee bar right by the Kamo River delta in Demachiyanagi. "
     "The owner walks the riverbank every morning at dawn and knows the rhythm of this "
     "neighborhood better than anyone.",
     35.0295, 135.7712, "3 min walk from Demachiyanagi Station, Sakyo Ward, Kyoto"),
    ("m_nishijin", "u_m_nishijin", "Nishijin Machiya Tea House", "cafe",
     "A tea house in a hundred-year-old Nishijin weaver's townhouse. The owner's family "
     "has lived in Nishijin for four generations and knows every lane where you can "
     "still hear the looms clacking.",
     35.0338, 135.7478, "Down a side lane near Imadegawa-Omiya, Kamigyo Ward, Kyoto"),
    ("m_onomichi", "u_m_onomichi", "Onomichi Slope Books", "shop",
     "A secondhand bookshop halfway up Mt. Senkoji, where the shop cats patrol the "
     "shelves. The owner has been climbing Onomichi's slopes for twenty years.",
     34.4093, 133.2046, "Midway up the Mt. Senkoji slope, Onomichi, Hiroshima"),
    ("m_shimokita", "u_m_shimokita", "Shimokita Vintage & Vinyl", "shop",
     "A tiny vintage clothing and vinyl shop tucked down a Shimokitazawa lane. The owner "
     "is Setagaya born and bred, and spends most evenings at the little live houses nearby.",
     35.6612, 139.6680, "4 min walk from Shimokitazawa Station West Exit, Kitazawa, Setagaya, Tokyo"),
    ("m_fushimi", "u_m_fushimi", "Inari Lane Sake Kitchen", "food",
     "A seven-seat counter kitchen one lane west of the Fushimi Inari approach, pouring sake from "
     "the Fushimi breweries alongside small seasonal plates. The owner grew up in the lanes below the "
     "mountain and has climbed it more times than he can count.",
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
            "This is where the Kamogawa and Takano rivers meet to become the Kamo River, and that row of "
            "turtle- and plover-shaped stepping stones is where we all grew up hopping across. "
            "Come before 7 a.m.: there's mist on the water, herons hunting breakfast in the shallows, and "
            "the only other people on the delta are joggers. The day after heavy rain the water runs over "
            "the stones, so take the bridge instead. Grab a coffee to go and sit on the grass at the very "
            "tip of the delta: that's a local's morning."
        ),
        "reviews": [
            ("u_mika", 5, "2024-05-12T22:10:00Z",
             "I've been hopping these stones since primary school and I still come and sit here every week. "
             "Early morning really is the best: hardly any people, lots of birds."),
            ("u_jay", 5, "2023-11-20T01:50:00Z",
             "Walked down from Shimogamo Shrine mid-morning and the mist still hadn't quite lifted. "
             "Crossed the whole row of turtles on my own and got strangely emotional."),
            ("u_leo", 4, "2025-08-03T09:20:00Z",
             "Fun little stones! Afternoon was crowded with kids, come early like the tip says."),
            ("u_an", 5, "2025-10-26T00:05:00Z",
             "Sat at the tip of the delta with a coffee, watching two rivers become one. "
             "Finally I get why people in Kyoto love the Kamo River so much."),
        ],
    },
    {
        "id": "plc_kamo_tadasu", "merchant_id": "m_kamo", "category": "nature",
        "name": "Tadasu no Mori forest at Shimogamo Shrine", "lat": 35.0389, "lng": 135.7727,
        "hidden_gem": False,
        "tags": ["forest bathing", "World Heritage", "free"], "created_at": "2023-03-02T00:00:00Z",
        "description": (
            "Tadasu no Mori is a primeval forest that has survived since the Heian period, and in summer the "
            "old trees along the approach keep it several degrees cooler than the city. Most visitors rush "
            "straight to the main hall; we suggest starting at Kawai Shrine at the southern end and wandering "
            "north slowly, listening to the Semi-no-Ogawa stream. Around the Day of the Ox in July, the "
            "Mitarashi Festival lets you wade barefoot into the icy pond for good health: it's how Kyoto "
            "people beat the heat. Neighbors often do their morning exercises among the trees, so tread softly."
        ),
        "reviews": [
            ("u_mika", 5, "2024-07-25T01:30:00Z",
             "I wade in at the Mitarashi Festival every year. My feet go numb with cold, but it keeps me "
             "going for the whole summer."),
            ("u_jay", 4, "2023-11-20T00:50:00Z",
             "The autumn leaves on the approach were beautiful. I walked in from the south like the tip "
             "said, and it got quieter with every step."),
            ("u_an", 5, "2025-10-26T02:40:00Z",
             "So much cooler inside the forest, and the stream is so soothing. "
             "I had no idea a place like this existed in the middle of the city."),
        ],
    },
    {
        "id": "plc_kamo_masugata", "merchant_id": "m_kamo", "category": "shop",
        "name": "Demachi Masugata Shopping Street", "lat": 35.0302, "lng": 135.7688, "hidden_gem": True,
        "tags": ["shopping street", "local life", "rainy day"], "created_at": "2023-03-03T00:00:00Z",
        "description": (
            "This old covered arcade is the neighborhood's kitchen: a tofu maker, dried-goods shops, mackerel "
            "sushi, secondhand books, and a fishmonger covered in handwritten signs. It's liveliest around "
            "4 p.m., when grandmas push their shopping trolleys and chat their way down the street. "
            "Especially pleasant on a rainy day. Give the shopkeepers a nod before you take photos, and buy a "
            "small bag of pickles to take home: it says Kyoto better than any souvenir."
        ),
        "reviews": [
            ("u_mika", 4, "2025-02-08T07:20:00Z",
             "Half of what ends up on my dinner table comes from here. The fishmonger will tell you exactly "
             "how to cook what you buy."),
            ("u_leo", 5, "2025-08-03T06:00:00Z",
             "Rainy day saver. Bought pickles and the shop lady explained each one."),
            ("u_an", 4, "2025-10-25T07:45:00Z",
             "A shopping street full of everyday life. They were so generous with the pickle samples, "
             "and I was still missing them back in Tokyo."),
        ],
    },
    {
        "id": "plc_kamo_koharu", "merchant_id": "m_kamo", "category": "food",
        "name": "Koharu Shokudo by the delta", "lat": 35.0287, "lng": 135.7702, "hidden_gem": True,
        "tags": ["set meals", "lunch", "cash only"], "created_at": "2023-03-04T00:00:00Z",
        "description": (
            "A family-run diner with a single long counter. Every morning the owner sees what fish came into "
            "the market before deciding the day's set meal. Order the grilled fish of the day with a bowl of "
            "miso soup heaped with Kujo green onions; your first rice refill is free. Doors open at 11:30, and "
            "office workers pour in after noon, so come early if you want to take your time. Cash only. When "
            "you finish, slide your dishes to the edge of the counter: it's the house custom."
        ),
        "reviews": [
            ("u_mika", 5, "2024-11-02T03:00:00Z",
             "Her grilled mackerel is the best in Kyoto as far as I'm concerned, and it hasn't changed in "
             "ten years."),
            ("u_jay", 4, "2023-11-20T02:45:00Z",
             "Exactly the kind of place you need when traveling solo. The counter is relaxed and the miso "
             "soup is lovely."),
            ("u_leo", 3, "2025-08-03T03:40:00Z",
             "Tasty and cheap, but the wait after noon was long. Go before 12."),
        ],
    },
    {
        "id": "plc_kamo_takano", "merchant_id": "m_kamo", "category": "nature",
        "name": "Cherry-blossom walk on the Takano River embankment", "lat": 35.0360, "lng": 135.7765,
        "hidden_gem": True,
        "tags": ["cherry blossoms", "walking", "cycling"], "created_at": "2023-03-05T00:00:00Z",
        "description": (
            "While everyone crams onto the Philosopher's Path, Kyoto locals quietly slip off to the Takano "
            "River. Walk north along the east bank from the delta for about 15 minutes and you'll find "
            "Somei-Yoshino and weeping cherries on both banks with barely a crowd in sight. Early April "
            "evenings are the most beautiful, when the sunset tints the blossoms a soft orange. This "
            "embankment is also the locals' cycling commute, so keep to the side when you stroll and leave "
            "the middle for bikes."
        ),
        "reviews": [
            ("u_mika", 5, "2025-04-04T09:10:00Z",
             "This is where Kyoto people actually go for hanami! Bring a bento and sit by the river, "
             "it's never crowded."),
            ("u_an", 4, "2025-10-26T01:00:00Z",
             "A cool October morning walk: the river was so clear I could count the pebbles, and the first "
             "cherry leaves were turning orange. Mika keeps talking about the blossoms here, so I'm coming "
             "back in April. Lots of bikes though, so stay alert."),
        ],
    },
    {
        "id": "plc_kamo_yoakari", "merchant_id": "m_kamo", "category": "nightlife",
        "name": "Yoakari standing bar on Imadegawa", "lat": 35.0293, "lng": 135.7680, "hidden_gem": True,
        "tags": ["standing bar", "sake", "solo friendly"], "created_at": "2023-03-06T00:00:00Z",
        "description": (
            "A standing bar down a lane off Imadegawa-dori with room for just eight people. The chalkboard "
            "changes daily with local sake from Fushimi and Shiga. Start with the three-glass tasting flight "
            "of the day, then add a plate of oden daikon. The regulars love chatting with travelers, but "
            "please don't take loud phone calls inside. Open until 11 p.m., closed Mondays."
        ),
        "reviews": [
            ("u_mika", 4, "2025-06-14T12:30:00Z",
             "My after-work ritual. The owner's sake picks have never let me down."),
            ("u_jay", 5, "2023-11-19T11:40:00Z",
             "The man next to me bought me a glass and we talked for an hour in my broken Japanese. "
             "Best night of the whole trip."),
            ("u_leo", 4, "2025-08-02T12:10:00Z",
             "Tiny standing bar, great sake flight. Locals were super friendly."),
        ],
    },
    {
        "id": "plc_kamo_konoe", "merchant_id": "m_kamo", "category": "nature",
        "name": "Early weeping cherries at the Konoe mansion site, Kyoto Gyoen", "lat": 35.0283,
        "lng": 135.7618, "hidden_gem": False,
        "tags": ["cherry blossoms", "free", "picnic", "early spring"], "created_at": "2023-03-07T00:00:00Z",
        "description": (
            "Fifteen minutes' walk west over the Kamo River, in the north part of the Kyoto Gyoen park, a "
            "group of old weeping cherries leans over a small pond where a noble family's mansion once stood. "
            "They bloom earlier than the Somei-Yoshino, usually in late March, so this is where Kyoto people "
            "have their first hanami of the year. Come at 8 a.m. on a weekday, when it's just photographers "
            "and morning walkers, and look for the branches reflected in the pond. The gravel paths are wide "
            "and flat, fine for strollers. Bring your own picnic and take everything home with you."
        ),
        "reviews": [
            ("u_mika", 5, "2025-03-24T23:30:00Z",
             "My first hanami every year. When these are in full bloom I know the Takano River cherries are "
             "about a week away."),
            ("u_leo", 4, "2026-03-27T01:00:00Z",
             "Came early on a weekday as suggested. Lots of photographers but still calm. Beautiful "
             "reflections in the pond."),
        ],
    },
    {
        "id": "plc_kamo_shokokuji", "merchant_id": "m_kamo", "category": "culture",
        "name": "Shokokuji's quiet pine grounds", "lat": 35.0328, "lng": 135.7619, "hidden_gem": True,
        "tags": ["zen temple", "quiet", "free grounds"], "created_at": "2023-03-08T00:00:00Z",
        "description": (
            "Just north of Imadegawa-dori, behind Doshisha University, Shokokuji is a large Zen temple that "
            "most visitors walk straight past on their way to the palace park. The grounds are free and full "
            "of tall pines, raked gravel and long stone paths, and on a weekday afternoon you can walk from "
            "gate to gate in near silence. The halls only open for the spring and autumn special viewings; "
            "if you catch one, clap your hands under the painted dragon on the Dharma Hall ceiling and listen "
            "to it 'cry' back. Otherwise just come for the quiet: it's where we go when the market street "
            "gets too much."
        ),
        "reviews": [
            ("u_mika", 5, "2024-10-12T06:00:00Z",
             "I cut through here on my way home from the palace park just for the quiet. Time your visit "
             "for the autumn opening and clap under the dragon."),
            ("u_an", 4, "2025-10-25T06:20:00Z",
             "Mika walked me through on the way from Nishijin to her place. Pines, gravel and silence, "
             "five minutes from a busy road."),
            ("u_leo", 4, "2025-08-02T05:30:00Z",
             "Shade under the pines on a 35-degree day. The halls were closed but the grounds alone were "
             "worth it."),
        ],
    },
    {
        "id": "plc_kamo_asagiri", "merchant_id": "m_kamo", "category": "food",
        "name": "Asagiri Bakery's 7 a.m. window", "lat": 35.0328, "lng": 135.7752, "hidden_gem": True,
        "tags": ["bakery", "breakfast", "takeaway", "early morning"], "created_at": "2023-03-09T00:00:00Z",
        "description": (
            "A one-man bakery a few lanes from Demachiyanagi Station that sells through a window in the front "
            "wall, because the shop itself is all oven. The first batch comes out at 7 a.m.: get the salted "
            "butter roll and the white-miso and walnut loaf, and if you're lucky, the cinnamon roll spiked "
            "with Kyoto sansho. Walk them down to the river delta with a coffee from us and you have the best "
            "breakfast in Sakyo. Most things are gone by 11 and he closes when the shelves are empty. "
            "Closed Wednesdays."
        ),
        "reviews": [
            ("u_mika", 5, "2024-09-20T22:20:00Z",
             "I've bought the miso-walnut loaf every Saturday for years. He's started setting one aside for "
             "me, which is the highest honor this neighborhood can give."),
            ("u_jay", 4, "2023-11-19T23:30:00Z",
             "Found the window on my last morning in Kyoto. The miso bread was still warm; I ate half of it "
             "before I even reached Shimogamo Shrine."),
            ("u_an", 5, "2025-10-25T23:30:00Z",
             "Mika's Saturday ritual, moved to Sunday for me. A salted butter roll and a coffee on the delta: "
             "now I understand why she'll never move to Tokyo."),
        ],
    },
    {
        "id": "plc_kamo_mizugaki", "merchant_id": "m_kamo", "category": "other",
        "name": "Mizugaki-yu, the neighborhood bathhouse", "lat": 35.0275, "lng": 135.7690,
        "hidden_gem": True,
        "tags": ["sento", "evening", "local life", "budget"], "created_at": "2023-03-10T00:00:00Z",
        "description": (
            "A neighborhood public bath west of the river, with a tiled Mt. Fuji on the wall and an old radio "
            "playing the baseball in the changing room. Entry is the standard Kyoto sento price, and towels "
            "and soap are sold at the front desk, so you can come empty-handed. Wash properly at the low taps "
            "before you get in, keep your towel out of the water, and tie up long hair. The cold plunge after "
            "the hot bath is the regulars' secret. It's quietest after 9 p.m., when the grandparents have gone "
            "home and the students haven't arrived yet."
        ),
        "reviews": [
            ("u_mika", 4, "2025-01-25T12:30:00Z",
             "Winter evenings here are a Demachi institution. The lady at the desk has watched me grow up and "
             "still tells me to dry my hair properly."),
            ("u_an", 5, "2025-10-25T12:40:00Z",
             "My first sento ever, with Mika as my guide. I was nervous about the rules, but everyone was "
             "kind, and the cold plunge was amazing."),
            ("u_leo", 4, "2025-08-02T13:30:00Z",
             "After a hot day and a sake flight, the hot bath was exactly right. Nobody minded the foreigner "
             "figuring out the taps."),
        ],
    },
    {
        "id": "plc_kamo_kawaoto", "merchant_id": "m_kamo", "category": "stay",
        "name": "Kawaoto, a riverside townhouse guesthouse", "lat": 35.0262, "lng": 135.7728,
        "hidden_gem": False,
        "tags": ["machiya", "guesthouse", "river view"], "created_at": "2023-03-11T00:00:00Z",
        "description": (
            "A narrow wooden townhouse on the east bank of the Kamo River with just three guest rooms, two of "
            "them looking straight onto the water. Ask for the upstairs river room and leave the window open "
            "a crack: you'll fall asleep to the sound of the river, which is what the name means. Breakfast "
            "is optional and simple: rice, miso soup and pickles from the Masugata shopping street. The owner "
            "lends out bicycles, which is how you should see this part of the city. Check-in closes at "
            "10 p.m., and the old stairs are steep, so pack light."
        ),
        "reviews": [
            ("u_an", 5, "2025-10-25T22:30:00Z",
             "Mika's flat is tiny, so she booked me in here. Woke up to the river with the window open, and "
             "the borrowed bike made the whole trip."),
            ("u_leo", 4, "2025-08-02T23:30:00Z",
             "Cozy and quiet, steep stairs. Borrowed a bike and was at the delta in two minutes."),
        ],
    },
    # ---- Kyoto · Nishijin (m_nishijin) -----------------------------------------------
    {
        "id": "plc_nishi_senbon", "merchant_id": "m_nishijin", "category": "culture",
        "name": "Senbon Shakado (Daihoonji Temple)", "lat": 35.0317, "lng": 135.7432, "hidden_gem": True,
        "tags": ["national treasure", "quiet", "wooden architecture"], "created_at": "2023-04-01T00:00:00Z",
        "description": (
            "The main hall was built in 1227, making it the oldest wooden building in central Kyoto. It "
            "miraculously survived the fires of the Onin War, and the pillars still bear sword marks from "
            "those days, so get up close and look. Tour groups almost never come here; you can sit quietly "
            "on the hall's veranda and let your mind wander. In early December, the Daikon-daki festival "
            "serves steaming bowls of simmered daikon radish: it's how Nishijin welcomes winter."
        ),
        "reviews": [
            ("u_mika", 5, "2024-12-07T02:00:00Z",
             "I queue for Daikon-daki every year. One bowl of simmered daikon warms you right to your heart."),
            ("u_jay", 4, "2023-11-20T04:15:00Z",
             "It took me ages to find the sword marks on the pillars. An 800-year-old building, just "
             "sitting quietly in a back street."),
            ("u_leo", 4, "2026-03-15T04:10:00Z",
             "Quiet and beautiful. Almost no one there on a weekday."),
        ],
    },
    {
        "id": "plc_nishi_kamishichiken", "merchant_id": "m_nishijin", "category": "culture",
        "name": "Kamishichiken's stone lanes at dusk", "lat": 35.0283, "lng": 135.7408, "hidden_gem": True,
        "tags": ["geisha district", "dusk", "photo etiquette"], "created_at": "2023-04-02T00:00:00Z",
        "description": (
            "Kamishichiken is Kyoto's oldest geisha district, and far quieter than Gion. Around 5:30 p.m. the "
            "teahouses light their lanterns and sprinkle water by the doors, and the stone paving starts to "
            "shimmer. If you meet a geiko on her way to an engagement, smile and step aside; never chase her "
            "for photos or block her path. That is the single most important rule on this street. The summer "
            "beer garden is a rare chance for anyone to step inside a teahouse."
        ),
        "reviews": [
            ("u_mika", 5, "2025-07-19T10:00:00Z",
             "The summer beer garden is a must every year. Drinking beer in a teahouse garden is our "
             "little Kyoto luxury."),
            ("u_an", 4, "2025-10-25T09:00:00Z",
             "The moment the lanterns came on at dusk was gorgeous, and everyone on the street lowered "
             "their voices without a word."),
            ("u_leo", 5, "2026-03-14T09:30:00Z",
             "Much calmer than Gion. Please follow the etiquette tip, it matters."),
        ],
    },
    {
        "id": "plc_nishi_funaoka", "merchant_id": "m_nishijin", "category": "nature",
        "name": "Sunset from Funaokayama", "lat": 35.0388, "lng": 135.7432, "hidden_gem": True,
        "tags": ["sunset", "free", "short hike"], "created_at": "2023-04-03T00:00:00Z",
        "description": (
            "A little hill only 112 meters high, yet it takes in the whole city and the Higashiyama range in "
            "one view. Climb the stone steps from Kenkun Shrine for about 10 minutes; the big rock at the top "
            "is where high-schoolers and elderly couples have always watched the sunset. On the night of "
            "Gozan no Okuribi on August 16 you can see several of the bonfire characters at once, but come "
            "very early to claim a spot. There are no lights on the path, so bring a flashlight for the walk "
            "down after dark."
        ),
        "reviews": [
            ("u_mika", 5, "2024-08-16T10:30:00Z",
             "Came with my family on Okuribi night and saw several characters at once. A spot only Kyoto "
             "people know about."),
            ("u_jay", 5, "2023-11-18T07:35:00Z",
             "Ten minutes of climbing for a sunset over all of Kyoto. It won me over on the first day of "
             "my trip."),
            ("u_an", 4, "2025-10-26T08:20:00Z",
             "An easy little hill. It really is dark on the way down; glad I saw the reminder to bring "
             "a flashlight."),
        ],
    },
    {
        "id": "plc_nishi_tenjin", "merchant_id": "m_nishijin", "category": "shop",
        "name": "Tenjin-san market at Kitano Tenmangu", "lat": 35.0312, "lng": 135.7351, "hidden_gem": False,
        "tags": ["market", "25th of each month", "antiques"], "created_at": "2023-04-04T00:00:00Z",
        "description": (
            "On the 25th of every month, more than a thousand stalls fill the grounds of Kitano Tenmangu and "
            "the streets around it: old kimono fabric, antique ceramics, handmade sweets, bonsai and much more. "
            "The local trick is to arrive before 8 a.m., before collectors snap up the best pieces. Haggling is "
            "fine, but do it with a smile and one offer at a time. The February market during plum-blossom "
            "season is the liveliest; when your feet get tired, a skewer of grilled mochi by the approach is "
            "how Nishijin people spend Tenjin day."
        ),
        "reviews": [
            ("u_mika", 4, "2025-02-25T00:30:00Z",
             "Getting there before 8 really makes a difference. I found a beautiful piece of old "
             "Nishijin brocade."),
            ("u_leo", 3, "2025-05-25T03:00:00Z",
             "Interesting market but very crowded by 11am. Prices for tourists can be high."),
        ],
    },
    {
        "id": "plc_nishi_itoya", "merchant_id": "m_nishijin", "category": "food",
        "name": "Itoya Udon", "lat": 35.0346, "lng": 135.7462, "hidden_gem": True,
        "tags": ["udon", "yuba", "loom sounds"], "created_at": "2023-04-05T00:00:00Z",
        "description": (
            "A tiny udon shop hidden among the weaving workshops; the name comes from the owner's grandfather, "
            "who once sold silk thread. The signature bowl is Kinugasa udon, topped with sweet simmered Kyoto "
            "yuba in a clear broth with deep kombu flavor. Listen while you eat: you can still hear the clatter "
            "of the loom next door. Lunch runs only until the broth sells out, usually around 1:30 p.m."
        ),
        "reviews": [
            ("u_mika", 4, "2025-01-18T03:10:00Z",
             "A bowl of Kinugasa udon in winter, and I drank the broth down to the last drop."),
            ("u_jay", 5, "2023-11-20T03:50:00Z",
             "I could hear the loom next door while I ate. You only get that in Nishijin."),
            ("u_an", 5, "2025-10-25T03:15:00Z",
             "Sweet yuba, a clean broth. Worth the 20-minute wait."),
        ],
    },
    {
        "id": "plc_nishi_seimei", "merchant_id": "m_nishijin", "category": "culture",
        "name": "Seimei Shrine and Ichijo Modoribashi", "lat": 35.0278, "lng": 135.7512,
        "hidden_gem": False,
        "tags": ["shrine", "history", "free", "short walk"], "created_at": "2023-04-06T00:00:00Z",
        "description": (
            "Seimei Shrine on Horikawa-dori honors Abe no Seimei, the Heian-era court diviner, and you'll "
            "spot his five-pointed star on the lanterns and the gate. It's small and fills up with fans of "
            "the novels and films about him, so come before 10 a.m. Afterwards walk two minutes south to the "
            "little Ichijo Modoribashi bridge over the Horikawa, then follow the stream-side path for a quiet "
            "stretch most visitors never see. From here it's a ten-minute walk west into the weaving lanes "
            "of Nishijin."
        ),
        "reviews": [
            ("u_mika", 4, "2025-01-04T01:00:00Z",
             "I come every New Year for a charm. The bridge and the stream path are the part locals "
             "actually love."),
            ("u_an", 4, "2025-10-25T01:30:00Z",
             "A friend in Tokyo made me promise to bring back a star charm. Small shrine, big crowd by 11, "
             "glad we came early."),
            ("u_leo", 3, "2026-03-15T01:00:00Z",
             "Interesting but tiny and full of tour groups. The stream path south was the nicer part."),
        ],
    },
    {
        "id": "plc_nishi_imamiya", "merchant_id": "m_nishijin", "category": "culture",
        "name": "Aburi-mochi at Imamiya Shrine's east gate", "lat": 35.0457, "lng": 135.7432,
        "hidden_gem": True,
        "tags": ["shrine", "sweets", "old Kyoto"], "created_at": "2023-04-07T00:00:00Z",
        "description": (
            "Just north-west of Daitokuji, Imamiya Shrine has an east approach where two very old aburi-mochi "
            "shops face each other across the stone path, each fanning its charcoal and calling you in. "
            "The idea is the same on both sides: thumb-sized rice cakes on bamboo skewers, toasted and "
            "covered in sweet white-miso sauce, eaten on a bench with a pot of tea. Locals never pick a side "
            "out loud. The shrine itself is quiet and leafy, and the walk back south through Daitokuji's "
            "walled lanes is one of the nicest in the north of the city. Come mid-afternoon on a weekday."
        ),
        "reviews": [
            ("u_mika", 5, "2024-04-20T06:00:00Z",
             "My grandmother had her favorite side and so do I; I'm not telling which. The charcoal smell "
             "and the sweet miso are what spring tastes like to me."),
            ("u_an", 5, "2025-10-26T06:30:00Z",
             "Mika made me choose a side without looking at the signs. Tiny mochi, smoky and sweet, eaten "
             "in the sun before we walked to Funaokayama for the sunset."),
            ("u_leo", 4, "2025-05-25T05:30:00Z",
             "Walked up here after the Tenjin market. One plate is not enough, I ordered two."),
        ],
    },
    {
        "id": "plc_nishi_hatamoto", "merchant_id": "m_nishijin", "category": "shop",
        "name": "Hatamoto weaving workshop", "lat": 35.0352, "lng": 135.7455, "hidden_gem": True,
        "tags": ["crafts", "workshop", "Nishijin-ori", "rainy day"], "created_at": "2023-04-08T00:00:00Z",
        "description": (
            "Down a lane where you can still hear the looms, a third-generation weaving family opens the "
            "front of their workshop to visitors, Monday to Saturday. Watch the big jacquard loom work "
            "through its punched pattern cards, then sit at a small hand loom and weave a coaster-sized piece "
            "of silk yourself in about 40 minutes. It's a working workshop, not a museum, so book a day ahead "
            "and keep your voice down near the loom room. The offcut basket by the door sells scraps of real "
            "Nishijin brocade for a few hundred yen; they make perfect bookmarks."
        ),
        "reviews": [
            ("u_an", 5, "2025-10-25T04:30:00Z",
             "Wove my own little square of silk in forty minutes. Hearing the big loom clatter next door "
             "while you work is something else."),
            ("u_mika", 4, "2024-12-14T02:00:00Z",
             "Lived in Kyoto all my life and had never tried weaving. The offcut basket is dangerous: "
             "I left with twelve scraps."),
            ("u_leo", 4, "2026-03-14T05:30:00Z",
             "Booked a day ahead, glad I did. Patient teacher, and a real working shop, not a tourist show."),
        ],
    },
    {
        "id": "plc_nishi_kotone", "merchant_id": "m_nishijin", "category": "food",
        "name": "Kotone, an obanzai counter", "lat": 35.0320, "lng": 135.7492, "hidden_gem": True,
        "tags": ["obanzai", "dinner", "home cooking", "sake"], "created_at": "2023-04-09T00:00:00Z",
        "description": (
            "Obanzai is everyday Kyoto home cooking, and at this eight-seat counter the owner lines up a dozen "
            "big bowls of it every evening: simmered daikon, okara, eggplant with sesame, whatever the "
            "greengrocer had that morning. Point at four or five and she'll plate them with rice and miso "
            "soup, or with a carafe of warm sake if you'd rather drink. Ask which dish she's proudest of "
            "today; she'll pretend not to have one. Doors open at 6 p.m. and the best bowls are gone by 8. "
            "Solo walk-ins usually find a seat."
        ),
        "reviews": [
            ("u_mika", 5, "2025-03-07T10:30:00Z",
             "The okara here tastes like my grandmother's, and I don't say that lightly. Go early, the "
             "eggplant is always gone by eight."),
            ("u_an", 5, "2025-10-25T10:00:00Z",
             "After the lanterns in Kamishichiken, Mika brought me here for dinner. Pointing at bowls is the "
             "best way to order when you can't read the menu."),
            ("u_leo", 4, "2026-03-14T10:30:00Z",
             "Homey food in small portions, so I ordered six. The owner was very sweet."),
        ],
    },
    {
        "id": "plc_nishi_orime", "merchant_id": "m_nishijin", "category": "stay",
        "name": "Orime, a weaver's townhouse inn", "lat": 35.0310, "lng": 135.7450, "hidden_gem": False,
        "tags": ["machiya", "inn", "one group a night"], "created_at": "2023-04-10T00:00:00Z",
        "description": (
            "A long, narrow weaver's townhouse that once had looms in the front room, restored as an inn for "
            "one group a night. The old loom room is now a high-ceilinged tatami living room under a "
            "skylight, and the tiny inner garden glows when it rains. You get the whole house, a deep wooden "
            "bath and a hand-drawn map of the lanes from the owners, who live two doors down. Kitano "
            "Tenmangu is a ten-minute walk, so book the night of the 24th if you want to be first at the "
            "Tenjin market. Old houses are cold in winter: use the heated carpet and ask for an extra quilt."
        ),
        "reviews": [
            ("u_leo", 5, "2026-03-14T23:00:00Z",
             "Had the whole house to myself. Deep wooden bath, silent lanes, and the owners dropped by with "
             "a map. Best place I've stayed in Kyoto."),
            ("u_mika", 4, "2024-11-24T02:00:00Z",
             "Booked it for my parents' anniversary and ended up staying for tea. The skylight in the old "
             "loom room is beautiful in the morning."),
        ],
    },
    # ---- Kyoto · Fushimi Inari (m_kamo / m_nishijin / m_fushimi) ---------------------------
    {
        "id": "plc_fushimi_backtrail", "merchant_id": "m_nishijin", "category": "nature",
        "name": "Inari's quiet back trail (via Tanaka Shrine)", "lat": 34.9708, "lng": 135.7832,
        "hidden_gem": True,
        "tags": ["hiking", "avoid crowds", "early morning"], "created_at": "2023-05-01T00:00:00Z",
        "description": (
            "Most of the Senbon Torii crowds turn back at the Yotsutsuji crossroads. From there, head north "
            "instead, past Tanaka Shrine and onto the fork toward Kojin Peak: the gates thin out, bamboo takes "
            "over, and it gets so quiet you can hear only crows and your own footsteps. A small lookout near "
            "Kojin Peak gives you a view over southern Kyoto. The full loop takes about two hours with plenty "
            "of stone steps, so wear good shoes and bring water. It gets very dark on the mountain after "
            "sunset; start heading down before 4 p.m."
        ),
        "reviews": [
            ("u_jay", 5, "2023-11-19T07:20:00Z",
             "The first half was shoulder to shoulder, then I turned onto this path and had the whole "
             "mountain to myself. My favorite hike ever."),
            ("u_leo", 4, "2025-11-23T01:00:00Z",
             "Great escape from the crowds. Steep stairs, bring water."),
        ],
    },
    {
        "id": "plc_fushimi_kitsune", "merchant_id": "m_kamo", "category": "food",
        "name": "Kogitsune standing udon", "lat": 34.9661, "lng": 135.7702, "hidden_gem": True,
        "tags": ["standing counter", "kitsune udon", "budget"], "created_at": "2023-05-02T00:00:00Z",
        "description": (
            "Leave the Inari shrine approach and walk two lanes west to find this standing-only udon counter. "
            "In Fushimi you have to try kitsune udon, the fox's favorite: two sheets of sweet fried tofu laid "
            "over the noodles, all for under 600 yen. It opens at 7 a.m. and plenty of locals slurp a bowl on "
            "their way to work. Standing-bar manners: finish within ten minutes or so and make room for the "
            "next person."
        ),
        "reviews": [
            ("u_jay", 4, "2023-11-19T08:30:00Z",
             "Just right after climbing the mountain. The fried tofu is so sweet, and eating standing up "
             "has its own charm."),
            ("u_leo", 5, "2026-01-02T23:20:00Z",
             "Best cheap breakfast near Inari. In and out in 10 minutes."),
        ],
    },
    {
        "id": "plc_fushimi_sekihoji", "merchant_id": "m_nishijin", "category": "culture",
        "name": "The 500 Rakan of Sekihoji", "lat": 34.9612, "lng": 135.7745, "hidden_gem": True,
        "tags": ["quiet", "bamboo grove", "no photos"], "created_at": "2023-05-03T00:00:00Z",
        "description": (
            "Five minutes south of Fushimi Inari, through the red Ryugu-style gate at the top of the stone "
            "steps, are the five hundred stone Rakan disciples designed by the Edo painter Ito Jakuchu in his "
            "later years. Every face is different: some laughing, some dozing, some wrapped in moss. Photos "
            "are not allowed here, which somehow makes you really look. There's a small admission fee, very "
            "few visitors, and the moss is at its best just after rain."
        ),
        "reviews": [
            ("u_jay", 5, "2023-11-19T05:05:00Z",
             "Not being allowed to take photos made me remember it more clearly. Each Rakan in the "
             "bamboo grove is cuter than the last."),
            ("u_mika", 5, "2024-06-15T02:30:00Z",
             "My rainy-season secret. The moss on the Rakan is at its greenest in June, and I usually have "
             "the bamboo grove to myself."),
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
            "Walk through the first double tunnel of the Senbon Torii and you come out at the Okusha "
            "Hohaisho, the inner prayer hall, where most day-trippers take their photo and turn back. Look "
            "for the stone lanterns beside it with a round stone on top: make a wish, then lift the stone. If "
            "it feels lighter than you expected, the wish is said to come true; if it feels heavy, you have "
            "some work to do. Before 8 a.m. you'll have the gates almost to yourself and the vermilion glows "
            "in the low sun. Set the stone down gently."
        ),
        "reviews": [
            ("u_jay", 4, "2023-11-19T06:20:00Z",
             "Lifted it and it was much heavier than I expected. Guess I have work to do. The tunnel of gates "
             "before it was packed, but it thinned out right after."),
            ("u_mika", 5, "2024-01-06T23:30:00Z",
             "I come to lift the stone every January, once the New Year crowds have gone home. It's been "
             "light three years running, so no complaints."),
            ("u_leo", 3, "2025-11-23T00:20:00Z",
             "Fun ritual, but there was a queue for the stone by 9. Go early."),
        ],
    },
    {
        "id": "plc_fushimi_tofukuji", "merchant_id": "m_fushimi", "category": "nature",
        "name": "Tofukuji's Tsutenkyo bridge and maple valley", "lat": 34.9768, "lng": 135.7740,
        "hidden_gem": False,
        "tags": ["autumn leaves", "temple", "one stop from Inari"], "created_at": "2023-05-05T00:00:00Z",
        "description": (
            "One stop north of Inari on the JR Nara Line, or a 15-minute walk, Tofukuji's covered wooden "
            "bridge, Tsutenkyo, spans a valley full of maples. In mid-to-late November the whole gorge turns "
            "red and the crowds arrive before the gates open, so come right at opening time on a weekday. In "
            "early summer the same maples are soft green and you can stand on the bridge in near silence. "
            "There's an admission fee for the bridge and garden area. Pair it with the shrine: Tofukuji in "
            "the morning, then walk south and climb Inari in the afternoon light."
        ),
        "reviews": [
            ("u_jay", 5, "2023-11-19T04:10:00Z",
             "Started here and walked south to Inari like the tip says. The leaves were at their peak and so "
             "were the crowds, but looking down from the bridge was worth every shuffle."),
            ("u_mika", 4, "2024-06-08T00:30:00Z",
             "Kyoto people like it better in June than in November. Green maples, no queue, and the moss "
             "still wet from the rainy season."),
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
            "Two lanes north of the main shrine approach, behind a sliding wooden door with no sign, only a "
            "small paper lantern, an old couple has been brewing siphon coffee for decades. Order the morning "
            "set before 10 a.m.: thick toast with butter and sweet red-bean paste, a boiled egg and coffee, for "
            "less than a bowl of ramen. Sit at the counter and watch the siphons bubble. They open at 7, which "
            "makes this the best place to warm up before climbing the mountain. Cash only, no Wi-Fi, no laptops."
        ),
        "reviews": [
            ("u_mika", 5, "2024-04-06T00:20:00Z",
             "My grandfather brought me here when I was small and the toast tastes exactly the same. Sit at "
             "the counter, not by the window, and the owner will talk you through the beans."),
            ("u_jay", 4, "2023-11-19T04:45:00Z",
             "Wandered in on the walk down from Tofukuji because the lantern looked warm. Too late for the "
             "morning set, but the coffee was the best of my trip."),
            ("u_leo", 4, "2026-01-03T00:30:00Z",
             "Second breakfast after the standing udon place. Very old-school, very quiet. Bring cash."),
        ],
    },
    {
        "id": "plc_fushimi_komakura", "merchant_id": "m_fushimi", "category": "food",
        "name": "Komakura inari-zushi window by JR Inari Station", "lat": 34.9676, "lng": 135.7708,
        "hidden_gem": False,
        "tags": ["inari-zushi", "takeaway", "picnic"], "created_at": "2023-05-07T00:00:00Z",
        "description": (
            "Inari-zushi is named for the fox messengers of Inari, who are said to love fried tofu, and this "
            "little takeaway window just north of JR Inari Station fills the tofu pockets fresh every morning. "
            "Get the mixed box: the classic sweet one, one with sansho pepper and yuzu peel, and one with "
            "sesame and burdock. They travel well, so buy a box on the way in and eat it at a rest stop "
            "halfway up the mountain. The window opens at 8 and the sansho ones are usually gone by 1 p.m. "
            "Bins are scarce on the mountain, so carry your rubbish back down."
        ),
        "reviews": [
            ("u_jay", 4, "2023-11-19T13:10:00Z",
             "By late afternoon the sansho ones were long gone, but the classic box was still great on the "
             "train back to my inn."),
            ("u_mika", 4, "2025-03-15T02:30:00Z",
             "Whenever friends visit Kyoto I walk them past here. The yuzu one is the house secret: ask for it "
             "even if it's not on the board."),
            ("u_leo", 5, "2026-01-03T02:30:00Z",
             "Bought a mixed box at 8, ate it at a rest stop halfway up. The sesame-burdock one surprised me "
             "the most."),
        ],
    },
    {
        "id": "plc_fushimi_kogane", "merchant_id": "m_fushimi", "category": "shop",
        "name": "Kogane fox-mask atelier", "lat": 34.9705, "lng": 135.7710, "hidden_gem": True,
        "tags": ["crafts", "souvenir", "workshop"], "created_at": "2023-05-08T00:00:00Z",
        "description": (
            "On the quiet stretch between Tofukuji and the shrine, a mask painter works in her front room "
            "with the door open. Every fox mask is papier-mache, shaped and painted by hand, and no two have "
            "the same eyes. Skip the plastic ones on the approach: these cost more, but you can watch the "
            "brushwork, and if you book a day ahead she'll let you paint your own blank mask in about 90 "
            "minutes. Closed on rainy days because the paint won't dry, and she breaks for lunch from noon "
            "to one."
        ),
        "reviews": [
            ("u_jay", 5, "2023-11-19T04:30:00Z",
             "I only stopped because the door was open. Watched her paint the eyes on a mask for ten minutes "
             "and then of course I bought it. It hangs on my wall in Taipei now."),
            ("u_mika", 5, "2025-12-20T05:00:00Z",
             "Bought New Year masks for my nieces here, and she painted each of their names inside in tiny "
             "brushstrokes. Book the paint-your-own slot if you have a free afternoon."),
        ],
    },
    {
        "id": "plc_fushimi_ishidan", "merchant_id": "m_fushimi", "category": "food",
        "name": "Ishidan Chaya, a tea stop below Yotsutsuji", "lat": 34.9648, "lng": 135.7812,
        "hidden_gem": True,
        "tags": ["hiking", "rest stop", "amazake", "view"], "created_at": "2023-05-09T00:00:00Z",
        "description": (
            "About forty minutes up the mountain, just below the Yotsutsuji crossroads, a family teahouse "
            "feeds tired hikers at a wooden counter that looks out over southern Kyoto. Have hot amazake in "
            "winter or shaved ice with green-tea syrup in summer, and if you're hungry, soba topped with sweet "
            "fried tofu. Prices are higher than at the bottom because everything is carried up by hand, so "
            "think of it as a thank-you to whoever carried it. Take the bench on the far left: it has the "
            "best view and catches the late-afternoon sun. Last orders around 4:30 p.m., earlier in winter."
        ),
        "reviews": [
            ("u_jay", 4, "2023-11-19T06:45:00Z",
             "Thirty seconds after I sat down my legs stopped shaking. Hot amazake with the whole city spread "
             "out below me."),
            ("u_mika", 4, "2024-11-30T06:30:00Z",
             "The prices are fair once you remember someone carries every bottle up those steps. I always "
             "stop for the soba on my autumn climb."),
            ("u_leo", 4, "2025-11-23T00:40:00Z",
             "Perfect stop before the back trail. Shaved ice even in November, no regrets."),
        ],
    },
    {
        "id": "plc_fushimi_kurakage", "merchant_id": "m_fushimi", "category": "nightlife",
        "name": "Kurakage, a sake bar in an old rice storehouse", "lat": 34.9630, "lng": 135.7690,
        "hidden_gem": True,
        "tags": ["sake", "evening", "small plates"], "created_at": "2023-05-10T00:00:00Z",
        "description": (
            "We pour Fushimi sake ourselves, but after we close, this is where we drink: a rice storehouse in "
            "Fukakusa turned into a twelve-seat bar. The owner serves only sake from the Fushimi brewing "
            "district a few stations south, and lines up three cups from three breweries so you can taste the "
            "difference. Ask for it warm in winter; the house pairing is grilled fresh tofu with white miso. "
            "JR Inari is a short walk away and Kyoto Station two stops up the line, so it's a perfect last "
            "stop before an evening train. Doors open at 5 p.m.; closed Tuesdays."
        ),
        "reviews": [
            ("u_mika", 5, "2025-02-14T11:00:00Z",
             "The three-cup flight taught me more about Fushimi sake than twenty years of living in Kyoto. "
             "Warm, with the grilled tofu, in February: perfect."),
            ("u_leo", 4, "2025-11-23T09:00:00Z",
             "Tiny and warm, with great sake. I'd come back to Fushimi just for this."),
        ],
    },
    # ---- Onomichi (m_onomichi) ---------------------------------------------------------
    {
        "id": "plc_ono_senkoji", "merchant_id": "m_onomichi", "category": "culture",
        "name": "Senkoji slope (walk up, skip the ropeway)", "lat": 34.4103, "lng": 133.2018,
        "hidden_gem": False,
        "tags": ["slopes", "sea views", "on foot"], "created_at": "2023-06-01T00:00:00Z",
        "description": (
            "Most people ride the ropeway up and walk down. We suggest the opposite: climb slowly from the "
            "shopping street at the bottom, past the eaves of people's homes, cats on the stone walls, and "
            "the Onomichi Channel suddenly appearing in the gaps between roofs. At the Tama-no-iwa rock beside "
            "Senkoji's main hall, turn around and the islands of the Seto Inland Sea are spread out behind "
            "you. The light is softest at 7 a.m. The slope is steeper than it looks, so bring water."
        ),
        "reviews": [
            ("u_an", 5, "2024-09-14T23:30:00Z",
             "Climbed up at dawn and it was just me and the cats. The sea was sparkling, totally worth "
             "every one of those steps."),
            ("u_leo", 4, "2025-05-04T01:20:00Z",
             "Steeper than expected but the view at the top is unreal."),
            ("u_mika", 4, "2026-05-03T00:40:00Z",
             "Even steeper than Kyoto's hills! But there's a surprise around every corner."),
        ],
    },
    {
        "id": "plc_ono_nekonohosomichi", "merchant_id": "m_onomichi", "category": "culture",
        "name": "Neko no Hosomichi (Cat Alley)", "lat": 34.4097, "lng": 133.2032, "hidden_gem": True,
        "tags": ["cats", "back alleys", "quiet"], "created_at": "2023-06-02T00:00:00Z",
        "description": (
            "A narrow stone path behind Ushitora Shrine, lined with round 'lucky stone cats' painted on rocks, "
            "while the real cats sunbathe on the roofs above. Please don't feed or pick up the cats; the "
            "neighbors look after them together. People live on both sides of the path, so keep your voice "
            "down and don't let tripods block the way. After 3 p.m., when the sun comes in low, the cats are "
            "much more willing to come out for a stroll."
        ),
        "reviews": [
            ("u_an", 5, "2024-09-15T06:30:00Z",
             "A ginger cat walked me down the whole alley. It felt like being personally shown around."),
            ("u_jay", 4, "2024-03-21T07:00:00Z",
             "The path is really narrow and everyone was quietly watching the cats. Lovely atmosphere."),
            ("u_leo", 3, "2025-05-04T03:00:00Z",
             "Cute, but only saw two cats at noon. Come later in the afternoon."),
        ],
    },
    {
        "id": "plc_ono_ushitora", "merchant_id": "m_onomichi", "category": "culture",
        "name": "The great camphor tree at Ushitora Shrine", "lat": 34.4094, "lng": 133.2041,
        "hidden_gem": True,
        "tags": ["shrine", "ancient tree", "free"], "created_at": "2023-06-03T00:00:00Z",
        "description": (
            "One of Onomichi's oldest shrines. The great camphor tree in its grounds is said to be nine hundred "
            "years old and wraps the whole precinct in green shade; the ropeway cabins skim right over its "
            "crown. Sit here for a while in summer and you'll feel how much cooler it is than the slopes. At "
            "New Year, locals pray here first and then walk all the way up to Senkoji."
        ),
        "reviews": [
            ("u_an", 4, "2024-09-15T05:40:00Z",
             "Looking up to see the ropeway glide over the giant tree felt like magic."),
            ("u_mika", 5, "2026-05-03T02:10:00Z",
             "Such a huge, peaceful tree. The best rest stop on the way up."),
        ],
    },
    {
        "id": "plc_ono_ferry", "merchant_id": "m_onomichi", "category": "other",
        "name": "Mukaishima ferry (the 100-yen sea commute)", "lat": 34.4078, "lng": 133.1995,
        "hidden_gem": True,
        "tags": ["ferry", "cycling", "budget"], "created_at": "2023-06-04T00:00:00Z",
        "description": (
            "A few little ferries link the two shores of the Onomichi Channel, and in five minutes you're on "
            "Mukaishima. High-schoolers and cyclists ride them every day to school and work. Tickets are just "
            "over a hundred yen and you can wheel your bike straight on. Our favorite: in the early evening, "
            "look back from Mukaishima at the hillside town as its lights come on one by one. Boats run so "
            "often there's no need for a timetable; just wait at the pier and one will come."
        ),
        "reviews": [
            ("u_an", 5, "2024-09-15T09:10:00Z",
             "Watching the lights come on one by one across the hills of Onomichi from Mukaishima. "
             "I wanted to move here on the spot."),
            ("u_jay", 5, "2024-03-21T08:30:00Z",
             "Crossed the water with a boatload of high-schoolers. A tiny five-minute journey."),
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
            "An elderly couple runs this rice-ball stand from the front entrance of their own home, using "
            "Seto Inland Sea nori and rice grown nearby, and they keep shaping onigiri every morning until "
            "they sell out. Try the baby sardine with sansho pepper and the soy-marinated Spanish mackerel, "
            "then take them up to a bench at Senkoji to eat with a view of the sea. Cash only, closed "
            "Wednesdays, and usually sold out before 11."
        ),
        "reviews": [
            ("u_an", 5, "2024-09-15T00:20:00Z",
             "Bought two before the climb and ate them at the top with the sea view. The nori smelled amazing."),
            ("u_mika", 4, "2026-05-03T00:10:00Z",
             "The grandma kept telling me to eat more. The Spanish mackerel one was really unusual."),
        ],
    },
    {
        "id": "plc_ono_ukigumo", "merchant_id": "m_onomichi", "category": "stay",
        "name": "Ukigumo, an old house inn at the top of the slope", "lat": 34.4112, "lng": 133.2063,
        "hidden_gem": True,
        "tags": ["old house", "sea views", "one group a night"], "created_at": "2023-06-06T00:00:00Z",
        "description": (
            "An early-Showa wooden house at the very top of the slope, turned into an inn that takes just one "
            "group a night. You'll carry your own luggage up more than a hundred stone steps, and in return "
            "you get the whole Onomichi Channel and the shipyard lights outside the upstairs window. You wake "
            "to ferry horns and temple bells. There's no TV; borrow any book from the shelves and just put it "
            "back when you check out."
        ),
        "reviews": [
            ("u_an", 5, "2024-09-15T13:00:00Z",
             "Spent the evening gazing at the shipyard lights and woke to temple bells. The quietest night "
             "of my life."),
            ("u_leo", 4, "2025-05-04T12:30:00Z",
             "Lovely old house. Carrying luggage up the stairs is a workout though."),
        ],
    },
    # ---- Tokyo · Shimokitazawa (m_shimokita) -------------------------------------------
    {
        "id": "plc_shimo_ichibangai", "merchant_id": "m_shimokita", "category": "shop",
        "name": "Shimokitazawa Ichibangai shopping street", "lat": 35.6637, "lng": 139.6693,
        "hidden_gem": False,
        "tags": ["shopping street", "vintage", "strolling"], "created_at": "2023-07-01T00:00:00Z",
        "description": (
            "The area around the South Exit is always packed, so locals tend to use Ichibangai to the north: "
            "an old-school greengrocer, a public bathhouse, secondhand furniture and brand-new little vintage "
            "shops all side by side. Weekend afternoons feel the most lived-in, and in the evening the "
            "izakaya put their tables out on the street. Most vintage shops don't open until after noon, so "
            "don't come too early."
        ),
        "reviews": [
            ("u_an", 4, "2025-06-21T05:00:00Z",
             "Everyone who lives around here walks this street! The greengrocer next to the bathhouse "
             "always sneaks an extra tomato into my bag."),
            ("u_jay", 5, "2024-12-14T04:30:00Z",
             "So much nicer to browse than the South Exit. Dug up an old jacket I really love."),
            ("u_mika", 4, "2025-04-05T04:00:00Z",
             "Wandered here while visiting An in Tokyo. So many vintage shops, but remember to come "
             "after noon."),
        ],
    },
    {
        "id": "plc_shimo_senrogai", "merchant_id": "m_shimokita", "category": "culture",
        "name": "Shimokita Senrogai: walking the old railway line", "lat": 35.6608, "lng": 139.6640,
        "hidden_gem": True,
        "tags": ["strolling", "architecture", "free"], "created_at": "2023-07-02T00:00:00Z",
        "description": (
            "When the Odakyu Line moved underground, the old tracks above became a long walkway linking "
            "Higashi-Kitazawa, Shimokitazawa and Setagaya-Daita. Along the way there are little plazas, "
            "planting and low-slung shop buildings, and it's where neighbors walk their dogs and take the "
            "kids out. Setagaya-Daita is just a 10-minute walk west, and on a clear day you might spot Mt. "
            "Fuji from the overpass near Daita."
        ),
        "reviews": [
            ("u_an", 5, "2025-01-03T00:30:00Z",
             "My weekend morning walk. On a crisp winter day you really can see Mt. Fuji!"),
            ("u_leo", 4, "2025-09-20T04:00:00Z",
             "Nice modern walkway, good coffee stands along the way."),
        ],
    },
    {
        "id": "plc_shimo_hachiman", "merchant_id": "m_shimokita", "category": "culture",
        "name": "Kitazawa Hachiman Shrine", "lat": 35.6662, "lng": 139.6634, "hidden_gem": True,
        "tags": ["shrine", "quiet", "festival"], "created_at": "2023-07-03T00:00:00Z",
        "description": (
            "Eight minutes from the station and up a flight of stone steps, busy Shimokitazawa suddenly goes "
            "quiet. This is the guardian shrine of the neighborhood, with benches under the big trees where "
            "plenty of locals stop to rest after a day of wandering. At the grand festival in early September, "
            "portable shrines are paraded through the shopping streets: the one day of the year that feels "
            "most like old Shimokita."
        ),
        "reviews": [
            ("u_an", 5, "2025-09-06T08:00:00Z",
             "Every year I follow the portable shrine around at the grand festival. This is the "
             "Shimokitazawa I know."),
            ("u_jay", 4, "2024-12-15T01:00:00Z",
             "An brought me here. I'd never have guessed lively Shimokitazawa had such a quiet corner."),
            ("u_mika", 4, "2025-04-06T03:00:00Z",
             "Up the steps and the scenery changes completely. It feels a lot like a little Kyoto shrine."),
        ],
    },
    {
        "id": "plc_shimo_bside", "merchant_id": "m_shimokita", "category": "nightlife",
        "name": "B-Side, a late-night record bar", "lat": 35.6609, "lng": 139.6671, "hidden_gem": True,
        "tags": ["vinyl", "whisky", "late night"], "created_at": "2023-07-04T00:00:00Z",
        "description": (
            "A ten-seat record bar in a basement, with three thousand LPs on the walls, every one picked by "
            "the owner. To request a song, write it on a slip of paper and hand it to the bar; don't pull "
            "records off the shelf yourself. Wednesday is B-Side Night, when only B-side tracks get played. "
            "Doors open after 8 p.m.; one drink gets you in, and coming alone is not awkward at all."
        ),
        "reviews": [
            ("u_an", 5, "2025-11-12T13:30:00Z",
             "Wednesday B-Side Night is how I recharge. The owner's picks always surprise me."),
            ("u_jay", 4, "2024-12-14T15:00:00Z",
             "I requested a really obscure track, the owner's eyes lit up, and we ended up talking for ages."),
            ("u_leo", 5, "2025-09-20T13:00:00Z",
             "Incredible record collection. Felt like a secret club."),
        ],
    },
    {
        "id": "plc_shimo_kozo", "merchant_id": "m_shimokita", "category": "food",
        "name": "Kozo soup curry at the end of the alley", "lat": 35.6624, "lng": 139.6662,
        "hidden_gem": True,
        "tags": ["soup curry", "lunch", "expect a queue"], "created_at": "2023-07-05T00:00:00Z",
        "description": (
            "Shimokitazawa is curry battleground, but the place locals keep coming back to is this "
            "counter-only shop at the end of an alley. Order the chicken leg and vegetable soup curry at "
            "spice level 3, and add a side of fried maitake mushrooms. On weekends there's a line before it "
            "opens at 11:30; on weekdays it's easiest to get a seat after 2 p.m. When you finish, tell the "
            "owner \"gochisosama\" (thanks for the meal) and he'll light up."
        ),
        "reviews": [
            ("u_an", 4, "2025-03-08T05:20:00Z",
             "Spice level 3 is just right, and you have to add the fried maitake. No queue on weekday "
             "afternoons."),
            ("u_mika", 5, "2025-04-05T02:45:00Z",
             "Such a rich, fragrant broth. An brought me here and I haven't stopped thinking about it."),
            ("u_leo", 4, "2025-09-20T02:40:00Z",
             "Waited 30 min on Saturday but worth it."),
            ("u_jay", 5, "2024-12-15T04:00:00Z",
             "The best soup curry I've had in Tokyo. Every vegetable was fried to perfection."),
        ],
    },
    {
        "id": "plc_shimo_ryokudo", "merchant_id": "m_shimokita", "category": "nature",
        "name": "Cherry-blossom path along the Kitazawa River greenway", "lat": 35.6563, "lng": 139.6698,
        "hidden_gem": True,
        "tags": ["cherry blossoms", "strolling", "family"], "created_at": "2023-07-06T00:00:00Z",
        "description": (
            "Ten minutes' walk south of Shimokitazawa is a greenway built over a buried river: a slender "
            "stream, wooden boardwalks and cherry trees stretching along both sides. From late March to "
            "early April it's the neighborhood's private hanami spot, nothing like the crush at the Meguro "
            "River. On early-summer nights you may even see fireflies; please don't shine a flashlight at them."
        ),
        "reviews": [
            ("u_an", 5, "2026-03-29T01:00:00Z",
             "In my opinion the best cherry-blossom walk in Tokyo. Bring a coffee and take your time."),
            ("u_jay", 4, "2024-12-15T03:00:00Z",
             "Not a tourist in sight, just residents walking their dogs, and bare cherry branches over the "
             "path in the winter sun. An says it turns into a tunnel of pink in April."),
        ],
    },
    {
        "id": "plc_shimo_camii", "merchant_id": "m_shimokita", "category": "culture",
        "name": "Tokyo Camii, the mosque on Inokashira-dori", "lat": 35.6681, "lng": 139.6764,
        "hidden_gem": False,
        "tags": ["architecture", "free", "Yoyogi-Uehara"], "created_at": "2023-07-07T00:00:00Z",
        "description": (
            "A 15-minute walk north-east of Shimokitazawa, near Yoyogi-Uehara Station, a white dome and a "
            "slender minaret suddenly rise above the traffic on Inokashira-dori. Tokyo Camii is a working "
            "mosque built in the Ottoman style, and visitors are welcome in the prayer hall outside prayer "
            "times. Dress modestly, take your shoes off at the entrance, and women should cover their hair; "
            "keep your voice low and don't photograph people at prayer. Come on a sunny afternoon and look "
            "up: the light pouring in under the dome is the reason we send every visiting friend here."
        ),
        "reviews": [
            ("u_jay", 5, "2024-12-14T06:00:00Z",
             "An walked me up here from Shimokitazawa. I never expected anything like this on a Tokyo main "
             "road. Sitting quietly under that dome was the calmest hour of my trip."),
            ("u_an", 4, "2025-05-17T05:00:00Z",
             "I pass it on my runs along Inokashira-dori and still look up every time. Visitors really are "
             "welcome, just follow the dress rules."),
            ("u_leo", 4, "2025-09-20T07:30:00Z",
             "Beautiful interior. A quick, peaceful stop between Shimokita and Shibuya."),
        ],
    },
    {
        "id": "plc_shimo_hanegi", "merchant_id": "m_shimokita", "category": "nature",
        "name": "Plum blossoms on Hanegi Park's hill", "lat": 35.6586, "lng": 139.6553,
        "hidden_gem": False,
        "tags": ["plum blossoms", "park", "family", "February"], "created_at": "2023-07-08T00:00:00Z",
        "description": (
            "Twenty minutes' walk west, between Higashi-Matsubara and Umegaoka stations, Hanegi Park climbs a "
            "gentle hill planted with hundreds of plum trees. In February and early March the slope turns "
            "white and pink weeks before any cherry blossom, and the neighborhood holds its plum festival "
            "with stalls selling plum juice and sweets. Weekday mornings are calm; weekend afternoons belong "
            "to families. The park also has one of Tokyo's best-loved adventure playgrounds, where kids "
            "build, dig and climb, so it's worth the walk with children any time of year."
        ),
        "reviews": [
            ("u_an", 5, "2025-02-22T01:00:00Z",
             "My February ritual: plum blossoms, a cup of hot plum juice, and a slow walk home along the old "
             "railway path."),
            ("u_mika", 4, "2025-04-05T07:30:00Z",
             "We were a month too late for the plums, but An wanted to show me the hill anyway. The "
             "adventure playground was wonderful chaos."),
            ("u_leo", 4, "2026-02-28T02:30:00Z",
             "Festival weekend: crowded but cheerful, and the whole hill smelled of plum blossom."),
        ],
    },
    {
        "id": "plc_shimo_hashigo", "merchant_id": "m_shimokita", "category": "cafe",
        "name": "Kissa Hashigo, up the stairs in Ikenoue", "lat": 35.6626, "lng": 139.6728,
        "hidden_gem": True,
        "tags": ["kissaten", "breakfast", "coffee jelly", "no laptops"], "created_at": "2023-07-09T00:00:00Z",
        "description": (
            "Above a bicycle repair shop near Ikenoue Station, a staircase as steep as a ladder leads to an "
            "eight-seat coffee house with a window right over the Inokashira Line. The owner roasts in small "
            "batches and makes a dark, barely sweet coffee jelly that regulars order with cream on the side. "
            "Come before 10 for thick toast while the trains rattle past at eye level. There's a shelf of old "
            "photo books you can take to your seat, but no laptops. Mind the stairs on the way down, "
            "especially after the second cup."
        ),
        "reviews": [
            ("u_an", 5, "2025-11-30T00:30:00Z",
             "My Sunday-morning hideout. The coffee jelly is half the reason I live within walking distance."),
            ("u_jay", 4, "2024-12-15T00:10:00Z",
             "An's favorite breakfast spot, and now I see why: trains rolling past the window at eye level "
             "while you eat your toast."),
            ("u_mika", 5, "2025-04-05T23:30:00Z",
             "The coffee jelly is as good as anything in Kyoto, and I don't say that easily. Climbing those "
             "stairs felt like sneaking into someone's attic."),
        ],
    },
    {
        "id": "plc_shimo_corneramp", "merchant_id": "m_shimokita", "category": "nightlife",
        "name": "Corner Amp, a forty-person live house", "lat": 35.6628, "lng": 139.6652,
        "hidden_gem": True,
        "tags": ["live music", "indie", "late night"], "created_at": "2023-07-10T00:00:00Z",
        "description": (
            "Shimokitazawa grew up on small live houses, and this is one of the smallest: a basement that "
            "fits about forty people standing, where new bands play some of their first shows. Check the "
            "hand-written schedule taped by the stairs; weeknight shows are cheap and usually four bands "
            "with short sets. Expect a one-drink charge at the door on top of the ticket. Stand at the back "
            "left if you want to hear the vocals over the drums. Earplugs are sold at the bar for 100 yen, "
            "and the regulars use them."
        ),
        "reviews": [
            ("u_an", 5, "2025-07-11T13:00:00Z",
             "I've seen three bands play here before they got big. Weeknight shows are the best deal in the "
             "neighborhood."),
            ("u_jay", 5, "2024-12-14T13:00:00Z",
             "Four bands, forty people, one sweaty basement, and An knew the drummer of the second band. "
             "Unforgettable night."),
            ("u_leo", 4, "2025-09-20T11:00:00Z",
             "Loud, cheap, fun. Then I walked over to the record bar. A very Shimokita night."),
        ],
    },
    {
        "id": "plc_shimo_daitawindow", "merchant_id": "m_shimokita", "category": "stay",
        "name": "Daita Window, a six-room guesthouse", "lat": 35.6600, "lng": 139.6605,
        "hidden_gem": False,
        "tags": ["guesthouse", "quiet", "near the station"], "created_at": "2023-07-11T00:00:00Z",
        "description": (
            "A six-room guesthouse in a converted 1970s apartment block near Setagaya-Daita Station, ten "
            "minutes' walk along the old railway path from Shimokitazawa. It's the right base if you want our "
            "neighborhood's evenings without sleeping above a bar: the streets around Daita go quiet by 11. "
            "Rooms are small but bright, with the big windows that give the place its name. The shared "
            "kitchen has a rice cooker and a shelf of local maps marked up by past guests. Ask for the top "
            "floor: on clear winter mornings you might see Mt. Fuji."
        ),
        "reviews": [
            ("u_jay", 5, "2024-12-15T02:00:00Z",
             "Stayed here to be near An. Quiet, clean, and the maps from past guests were gold. Saw Fuji from "
             "the top floor on my last morning!"),
            ("u_mika", 4, "2025-04-06T01:30:00Z",
             "An's sofa is too short for guests, so I stayed here. Small room, lots of light, and a pretty "
             "walk to her flat along the old railway path."),
            ("u_leo", 3, "2025-09-20T23:00:00Z",
             "Fine for a night, but the rooms are really small. Good location though."),
        ],
    },
    {
        "id": "plc_shimo_kamiyui", "merchant_id": "m_shimokita", "category": "shop",
        "name": "Kamiyui Letterpress", "lat": 35.6652, "lng": 139.6718, "hidden_gem": False,
        "tags": ["stationery", "letterpress", "souvenir", "workshop"], "created_at": "2023-07-12T00:00:00Z",
        "description": (
            "A letterpress studio towards Higashi-Kitazawa Station, where the shop counter stands right next "
            "to a heavy old platen press that's still in daily use. Postcards, notebooks and little calendars "
            "are printed here in small runs, many with Setagaya street scenes. On Saturday afternoons you can "
            "print your own set of postcards in about an hour; book ahead. It's the souvenir we recommend most "
            "to visiting friends: light to carry, and made in the neighborhood."
        ),
        "reviews": [
            ("u_an", 4, "2025-06-14T05:00:00Z",
             "Every New Year card I send comes from here. The owner remembers which paper I like."),
            ("u_mika", 5, "2025-04-05T06:00:00Z",
             "An booked us the Saturday postcard session. I printed a card for my mother with Shimokita's "
             "rooftops on it, and it's on her fridge now."),
            ("u_leo", 4, "2025-09-20T06:00:00Z",
             "Bought a calendar and some cards, and watched the press for a while. Lovely little shop."),
        ],
    },
    {
        "id": "plc_shimo_hoshikuzu", "merchant_id": "m_shimokita", "category": "food",
        "name": "Hoshikuzu gyoza counter, Yoyogi-Uehara", "lat": 35.6693, "lng": 139.6790,
        "hidden_gem": True,
        "tags": ["gyoza", "dinner", "counter", "cheap eats"], "created_at": "2023-07-13T00:00:00Z",
        "description": (
            "A twelve-seat counter down a side street near Yoyogi-Uehara Station, where the owner pleats every "
            "dumpling by hand while you watch. Order the pan-fried gyoza with their crisp lacy skirt, a plate "
            "of the boiled shiso ones and the house cucumber pickles: dinner for two for under 3,000 yen. "
            "There's no English menu, but the dishes are numbered on the wall. It's busiest at 7 p.m.; come "
            "at 6 or after 9 to walk straight in. Closed Mondays."
        ),
        "reviews": [
            ("u_jay", 5, "2024-12-14T10:30:00Z",
             "Better gyoza than at home in Taipei, and I don't say that lightly. An ordered for both of us by "
             "pointing at the numbers on the wall."),
            ("u_an", 4, "2025-08-06T12:15:00Z",
             "My go-to when I'm too tired to cook. After 9 there's always a counter seat, and the owner "
             "slips you an extra pickle."),
            ("u_mika", 5, "2025-04-06T10:00:00Z",
             "After a day of cherry blossoms in Yoyogi Park, An brought me here. The shiso gyoza were the "
             "surprise of the trip."),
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
