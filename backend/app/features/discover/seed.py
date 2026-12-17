"""discover feature: demo seed data (merchants, their recommended places, reviews).

Idempotent: skipped when the merchants table already has rows. Never commits
(run_seed commits once at the end).
Merchant IDs and owner users are fixed (docs/ARCHITECTURE.md §6). Places mix
real public spots (landmarks, streets, nature) with FICTIONAL small shops.
Each review's author_role is computed with the same rule as live reviews
(service.review_role): the author's role relative to the PLACE's location.
"""
import json
import sqlite3
from typing import Any, Dict, List

from ...core.areas import area_label_for
from ..users import role_service

SEED_CREATED_AT = "2023-01-01T00:00:00Z"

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
            ("u_jay", 5, "2023-11-18T23:40:00Z",
             "Came first thing like the tip said, the mist hadn't lifted yet. Crossed the whole row of "
             "turtles on my own and got strangely emotional."),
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
            ("u_jay", 4, "2023-11-19T01:15:00Z",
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
            ("u_jay", 4, "2023-11-20T03:20:00Z",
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
            ("u_an", 4, "2026-04-03T08:30:00Z",
             "Crowds are my biggest fear in Kyoto during cherry-blossom season, and this place had none. "
             "Lots of bikes though, so stay alert."),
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
            ("u_jay", 5, "2023-11-19T12:50:00Z",
             "The man next to me bought me a glass and we talked for an hour in my broken Japanese. "
             "Best night of the whole trip."),
            ("u_leo", 4, "2025-08-02T12:10:00Z",
             "Tiny standing bar, great sake flight. Locals were super friendly."),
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
            ("u_jay", 4, "2023-11-19T05:30:00Z",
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
            ("u_jay", 5, "2023-11-18T07:50:00Z",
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
            ("u_jay", 5, "2023-11-19T03:40:00Z",
             "I could hear the loom next door while I ate. You only get that in Nishijin."),
            ("u_an", 5, "2025-10-25T03:15:00Z",
             "Sweet yuba, a clean broth. Worth the 20-minute wait."),
        ],
    },
    # ---- Kyoto · Fushimi Inari (m_kamo / m_nishijin) ---------------------------------------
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
            ("u_jay", 5, "2023-11-19T00:30:00Z",
             "The first half was shoulder to shoulder, then I turned onto this path and had the whole "
             "mountain to myself. My favorite hike ever."),
            ("u_leo", 4, "2025-11-23T01:00:00Z",
             "Great escape from the crowds. Steep stairs, bring water."),
            ("u_an", 5, "2025-10-27T00:50:00Z",
             "Followed Jay's footprints all the way up here. The view from the lookout was so worth it."),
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
            ("u_jay", 4, "2023-11-19T04:30:00Z",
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
            ("u_jay", 5, "2023-11-20T01:10:00Z",
             "Not being allowed to take photos made me remember it more clearly. Each Rakan in the "
             "bamboo grove is cuter than the last."),
            ("u_an", 4, "2025-10-27T04:00:00Z",
             "So close to Fushimi Inari and yet so quiet. Coming right after the rain was really atmospheric."),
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
            ("u_jay", 5, "2024-12-28T06:10:00Z",
             "So much nicer to browse than the South Exit. Dug up an old jacket I really love."),
            ("u_mika", 4, "2026-02-11T05:30:00Z",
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
            ("u_jay", 4, "2024-12-29T02:00:00Z",
             "An brought me here. I'd never have guessed lively Shimokitazawa had such a quiet corner."),
            ("u_mika", 4, "2026-02-11T07:00:00Z",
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
            ("u_jay", 4, "2024-12-28T14:00:00Z",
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
            ("u_mika", 5, "2026-02-11T03:00:00Z",
             "Such a rich, fragrant broth. An brought me here and I haven't stopped thinking about it."),
            ("u_leo", 4, "2025-09-20T02:40:00Z",
             "Waited 30 min on Saturday but worth it."),
            ("u_jay", 5, "2024-12-29T04:00:00Z",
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
            ("u_jay", 4, "2025-04-01T02:30:00Z",
             "Not a tourist in sight, just residents walking their dogs, and the cherry blossoms."),
        ],
    },
]


def _insert_merchants(conn: sqlite3.Connection) -> None:
    conn.executemany(
        "INSERT INTO merchants (id, owner_user_id, name, category, description, lat, lng,"
        " address, area_label, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [m + (area_label_for(m[5], m[6]), SEED_CREATED_AT) for m in MERCHANTS],
    )


def _insert_place(conn: sqlite3.Connection, place: Dict[str, Any]) -> None:
    conn.execute(
        "INSERT INTO places (id, merchant_id, name, category, description, lat, lng,"
        " area_label, hidden_gem, tags, photo_url, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?)",
        (
            place["id"], place["merchant_id"], place["name"], place["category"],
            place["description"], place["lat"], place["lng"],
            area_label_for(place["lat"], place["lng"]),
            1 if place["hidden_gem"] else 0,
            json.dumps(place["tags"], ensure_ascii=False),
            place["created_at"],
        ),
    )


def _insert_reviews(conn: sqlite3.Connection, place: Dict[str, Any], users: Dict[str, Any]) -> None:
    for i, (user_id, rating, created_at, body) in enumerate(place["reviews"], start=1):
        # Same rule as live reviews (service.review_role): the author's role
        # relative to the place's location, wherever they happened to be.
        role = role_service.role_for(conn, users[user_id], place["lat"], place["lng"])
        conn.execute(
            "INSERT INTO reviews (id, place_id, user_id, rating, body, author_role, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (f"rev_{place['id'][4:]}_{i}", place["id"], user_id, rating, body, role, created_at),
        )


def seed(conn: sqlite3.Connection) -> None:
    if conn.execute("SELECT 1 FROM merchants LIMIT 1").fetchone():
        return  # already seeded
    users = {r["id"]: dict(r) for r in conn.execute("SELECT * FROM users")}
    _insert_merchants(conn)
    for place in PLACES:
        _insert_place(conn, place)
        _insert_reviews(conn, place, users)
