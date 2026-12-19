"""Second demo cast: merchants, places and reviews in Ookayama, Jiyugaoka and Funabashi.

Content comes from docs/research/areas/ (paraphrased, real public spots only). The three
merchants are fictional; real businesses named in the research never appear here.
Places come from two sources, as in the live app:
- recommended by a merchant (may be hidden gems), and
- added by a local (added_by_user_id; never a hidden gem, no tags, no photo; the
  first review is the adder's).
New places have no illustration (photo_url NULL), like places locals add in the app.
Trips also leave reviews on existing Kyoto and Onomichi places (EXTRA_REVIEWS).
Review roles come from role_service, relative to the place (CLAUDE.md "Roles").
"""
from typing import Any, Dict, List

from ...core.db import Connection
from ...core.seeding import users_by_id
from ...features.discover.seed import insert_merchants, insert_place, insert_review, insert_reviews

# (id, owner_user_id, name, category, description, lat, lng, address, created_at)
MERCHANTS = [
    ("m_ookayama", "u_m_ookayama", "Hillside Sourdough", "food",
     "Small-batch sourdough halfway up Ookayama's north shopping street. The baker came here as a student "
     "and never left, and can tell which lab is working late by who buys the last walnut loaf.",
     35.6098, 139.6858, "3 min walk from Ookayama Station north exit, Kita-senzoku, Ota, Tokyo",
     "2025-09-01T00:00:00Z"),
    ("m_jiyugaoka", "u_m_jiyugaoka", "Sunset Lane Chestnut Atelier", "food",
     "Four-seat, chestnut-only patisserie off Sunset Alley. The owner grew up in Okusawa and makes one "
     "thing: Mont Blanc, different every season.",
     35.6095, 139.6688, "4 min walk from Jiyugaoka Station main exit, Jiyugaoka, Meguro, Tokyo",
     "2025-09-01T00:00:00Z"),
    ("m_funabashi", "u_m_funabashi", "Ebigawa Chowder Stand", "food",
     "Takeaway chowder by the Ebi River: hon-binos clams from the Sanbanze flats and Funabashi carrots. "
     "Three generations of fishers, and the chowder was her idea.",
     35.6975, 139.9895, "6 min walk from Keisei Funabashi Station, Honcho, Funabashi, Chiba",
     "2025-09-01T00:00:00Z"),
]

# Each place: merchant_id or added_by; reviews are (user_id, rating, created_at, body).
PLACES: List[Dict[str, Any]] = [
    # ---- Ookayama + Senzoku-ike (m_ookayama) -----------------------------------------
    {
        "id": "plc_ooka_benzaiten", "merchant_id": "m_ookayama", "category": "culture",
        "name": "Shimizukubo Benzaiten, the waterfall shrine", "lat": 35.6115, "lng": 139.6869,
        "hidden_gem": True, "tags": ["spring water", "waterfall", "quiet", "shrine"],
        "created_at": "2025-09-02T00:00:00Z",
        "description": (
            "A few minutes north of the station, down what looks like someone's driveway: stone steps, a "
            "spring-fed waterfall and a little bridge. This spring feeds Senzoku-ike. Come in daylight, "
            "the waterfall is switched off in the evening. People live right above, so keep it quiet."
        ),
        "reviews": [
            ("u_tomas", 5, "2026-03-14T00:40:00Z",
             "Half a year here before a neighbour pointed me down these steps. A waterfall, in Ookayama. "
             "Now I bring every visitor and pretend I found it."),
            ("u_haru", 5, "2025-08-03T22:15:00Z",
             "This spring feeds my pond. On hot mornings it's a few degrees cooler down here. Bow at the "
             "shrine, keep it quiet."),
            ("u_sam", 4, "2025-04-05T02:10:00Z",
             "Would've walked right past it. Tiny, but falling water in the middle of a residential block "
             "is worth the detour."),
        ],
    },
    {
        "id": "plc_ooka_fujibridge", "merchant_id": "m_ookayama", "category": "nature",
        "name": "The Fuji-view footbridge on campus", "lat": 35.6071, "lng": 139.6834,
        "hidden_gem": True, "tags": ["Mt. Fuji", "winter", "sunset", "free"],
        "created_at": "2025-09-03T00:00:00Z",
        "description": (
            "The campus footbridge by the Health Center is officially one of Kanto's hundred best Fuji "
            "views, and almost nobody stops. Clear winter mornings: Fuji over the rooftops to the west. At "
            "dusk, a silhouette against orange sky. Hidden by haze in summer. The campus is open, just "
            "keep it quiet near the labs."
        ),
        "reviews": [
            ("u_tomas", 5, "2026-01-08T23:30:00Z",
             "Crossed this bridge every day for three months before I looked left one cold January "
             "morning. Fuji, right there. Now I'm late to the lab every clear day."),
            ("u_haru", 4, "2025-12-20T07:50:00Z",
             "Thirty years here and I learned about this bridge from the student next door. Winter only, "
             "the summer haze swallows it."),
        ],
    },
    {
        "id": "plc_ooka_sakura", "merchant_id": "m_ookayama", "category": "nature",
        "name": "Cherry walk to the old Main Building", "lat": 35.6045, "lng": 139.6843,
        "hidden_gem": False, "tags": ["cherry blossoms", "campus", "picnic", "spring"],
        "created_at": "2025-09-04T00:00:00Z",
        "description": (
            "Sixteen old cherry trees (planted in 1950) line the walk to the 1934 Main Building, with a "
            "wooden deck between them. Early April, students eat lunch on the deck and half the "
            "neighbourhood drops by after work. Please don't pull branches down for photos. Weekday "
            "mornings are calmest."
        ),
        "reviews": [
            ("u_tomas", 5, "2026-04-02T03:20:00Z",
             "Lunch on the deck under the blossoms, then back to the lab. Hard to complain this week."),
            ("u_sam", 5, "2025-04-05T01:45:00Z",
             "Came on a Saturday expecting crowds. Found picnic mats, a dog in a raincoat and maybe twenty "
             "people. Way nicer than the famous spots."),
            ("u_kenji", 4, "2026-04-04T05:00:00Z",
             "Biked over from Jiyugaoka and somehow I'd never been. That old building behind the trees is "
             "the best backdrop in Meguro."),
            ("u_megan", 4, "2026-05-09T04:00:00Z",
             "Five weeks too late for the blossoms, but Tomás insisted on the tour. Still a lovely walk in "
             "green."),
        ],
    },
    {
        "id": "plc_ooka_kitaguchi", "merchant_id": "m_ookayama", "category": "shop",
        "name": "Ookayama Kitaguchi Shotengai", "lat": 35.6091, "lng": 139.6852,
        "hidden_gem": False, "tags": ["shopping street", "retro", "cheap eats", "festival"],
        "created_at": "2025-09-05T00:00:00Z",
        "description": (
            "Ookayama's north shopping street: about 500 m and 120 shops. Mostly places to eat now, but "
            "the old guard is still here: set meals under 1,000 yen, croquettes fried to order, a summer "
            "bon-odori. Come hungry around 6, when the labs empty out. We're halfway up on the left."
        ),
        "reviews": [
            ("u_haru", 4, "2025-07-27T10:30:00Z",
             "When I moved here it was fish and vegetables. Now it's ramen and curry, but the bon-odori "
             "and the butcher's croquette haven't changed."),
            ("u_tomas", 5, "2026-02-19T10:40:00Z",
             "Cafeteria closes at two, so this street is my dinner plan. Free extra toppings if you look "
             "like a student. I look like a student."),
            ("u_megan", 4, "2026-05-09T05:10:00Z",
             "Came over from Funabashi to see Tomás's lab town. Smaller and gentler than our station "
             "streets, and nobody tried to drag me into a bar."),
        ],
    },
    {
        "id": "plc_ooka_myofukuji", "merchant_id": "m_ookayama", "category": "culture",
        "name": "Myofukuji's bamboo lane and the robe pine", "lat": 35.6011, "lng": 139.6920,
        "hidden_gem": True, "tags": ["temple", "legend", "bamboo", "history"],
        "created_at": "2025-09-06T00:00:00Z",
        "description": (
            "On the quiet south-east side of Senzoku-ike, an old wooden gate opens onto a bamboo-lined "
            "path. Legend says Nichiren washed his feet in the pond here (senzoku means 'washing feet') "
            "and hung his robe on a pine. Today's pine is the third generation; Hiroshige drew its "
            "ancestor."
        ),
        "reviews": [
            ("u_haru", 5, "2025-11-15T22:20:00Z",
             "I tell every visitor the foot-washing story and nobody believes me. It's on the sign. Go on "
             "a weekday morning, when the bamboo is the only sound."),
            ("u_sam", 4, "2025-04-05T04:10:00Z",
             "Hidden temple lane five minutes from a busy pond. The pine's smaller than in the print, but "
             "so is everything in real life."),
        ],
    },
    # ---- Ookayama + Senzoku-ike, added by locals ----------------------------------------
    {
        "id": "plc_ooka_senzokuike", "added_by": "u_haru", "category": "nature",
        "name": "Senzoku-ike pond loop", "lat": 35.6016, "lng": 139.6902,
        "created_at": "2025-06-01T21:30:00Z",
        "description": (
            "Spring-fed pond with a 1.2 km loop, about thirty minutes on foot. Hiroshige drew it and Katsu "
            "Kaishu had a villa here. Rowboats and swan boats on fine days. Best moment: sunset from the "
            "east boardwalk."
        ),
        "reviews": [
            ("u_haru", 5, "2025-06-01T21:30:00Z",
             "Thirty years of morning loops. Six ducklings this year. I counted them every morning until "
             "they could fly."),
            ("u_tomas", 5, "2026-04-05T08:00:00Z",
             "Rowed a swan boat badly under the cherry trees. The koi were not impressed."),
            ("u_sam", 4, "2025-04-05T06:30:00Z",
             "Lovely loop, and the sunset from the east boardwalk is everything the locals promised."),
            ("u_megan", 5, "2026-05-09T07:20:00Z",
             "Tomás timed it perfectly: sunset on the boardwalk, then the train home. Funabashi has the "
             "sea, but not this."),
        ],
    },
    {
        "id": "plc_ooka_katsu", "added_by": "u_haru", "category": "culture",
        "name": "Katsu Kaishu's grave by the pond", "lat": 35.6024, "lng": 139.6922,
        "created_at": "2025-09-21T01:00:00Z",
        "description": (
            "Katsu Kaishu built a villa on this shore and is buried here, his grave facing Mt. Fuji as his "
            "wife asked. Small memorial museum next door, and a stone for his friend Saigo Takamori "
            "nearby."
        ),
        "reviews": [
            ("u_haru", 4, "2025-09-21T01:00:00Z",
             "The museum is small and good. I like the grave more: quiet, facing Fuji, with a bench where "
             "I rest halfway round the loop."),
        ],
    },
    {
        "id": "plc_ooka_centennial", "added_by": "u_tomas", "category": "culture",
        "name": "Centennial Hall, the 'robot' by the station", "lat": 35.6068, "lng": 139.6848,
        "created_at": "2025-10-18T08:30:00Z",
        "description": (
            "Kazuo Shinohara's Centennial Hall by the university's main gate, topped with a silver "
            "half-cylinder locals call the robot. It's the university museum. Best photo from the station "
            "exit at dusk."
        ),
        "reviews": [
            ("u_tomas", 4, "2025-10-18T08:30:00Z",
             "First thing I saw coming out of the station on day one. Thought it was a lab. It's a museum. "
             "Still looks ready for take-off."),
        ],
    },
    # ---- Jiyugaoka + Okusawa + Kuhonbutsu (m_jiyugaoka) ------------------------------------
    {
        "id": "plc_jiyu_sunset", "merchant_id": "m_jiyugaoka", "category": "shop",
        "name": "Sunset Alley's pink stone lane", "lat": 35.6093, "lng": 139.6691,
        "hidden_gem": True, "tags": ["stone paving", "cafés", "crafts", "photo spot"],
        "created_at": "2025-09-02T00:00:00Z",
        "description": (
            "Short lane north of the main shops, paved in pinkish stone. Small cafés, ceramics and a "
            "florist, mostly run by first-time shop owners. We're on a side lane just off it. Best in late "
            "afternoon, when the stones turn pink."
        ),
        "reviews": [
            ("u_kenji", 5, "2025-10-04T07:30:00Z",
             "Grew up two streets away. Half the shops change every few years, but the stones and the five "
             "o'clock light never do."),
            ("u_megan", 4, "2026-10-11T06:10:00Z",
             "Came for the festival, escaped the crowds, found this. Quieter, prettier, and cheaper coffee "
             "than by the station."),
            ("u_sam", 4, "2025-12-06T06:40:00Z",
             "The best street in Jiyugaoka is the one with no big names on it."),
        ],
    },
    {
        "id": "plc_jiyu_kumano", "merchant_id": "m_jiyugaoka", "category": "culture",
        "name": "Kumano Shrine, three minutes from the crowds", "lat": 35.6106, "lng": 139.6689,
        "hidden_gem": True, "tags": ["shrine", "quiet", "ginkgo", "festival"],
        "created_at": "2025-09-03T00:00:00Z",
        "description": (
            "Jiyugaoka's guardian shrine, three minutes from the shops, and the noise drops the moment you "
            "pass the torii. Big ginkgo and zelkova; in early December the ginkgo leaves a yellow carpet. "
            "Mikoshi go out in September. Locals bow at the gate as they cut through."
        ),
        "reviews": [
            ("u_kenji", 5, "2025-09-07T02:00:00Z",
             "Carried the mikoshi for the first time at fourteen and I still do. The whole shopping street "
             "meets here once a year."),
            ("u_yui", 4, "2026-12-05T01:30:00Z",
             "Winter ritual: the kids kick through the ginkgo leaves, I drink vending-machine tea on the "
             "steps. Five minutes from the crowds and nobody here."),
        ],
    },
    {
        "id": "plc_jiyu_serpent", "merchant_id": "m_jiyugaoka", "category": "culture",
        "name": "Okusawa Shrine's straw serpent", "lat": 35.6054, "lng": 139.6713,
        "hidden_gem": True, "tags": ["shrine", "folklore", "festival", "goshuin"],
        "created_at": "2025-09-04T00:00:00Z",
        "description": (
            "A ten-metre straw serpent wraps the torii of Okusawa Shrine. On the second Saturday of "
            "September the neighbourhood parades a fresh one four kilometres through Okusawa, Midorigaoka "
            "and Kuhonbutsu. The serpent goshuin stamp is a collectors' favourite. Two minutes from "
            "Okusawa Station."
        ),
        "reviews": [
            ("u_yui", 5, "2026-09-12T03:10:00Z",
             "Last year my youngest was terrified of the snake. This year she begged to walk next to it. "
             "We followed the parade almost to Kuhonbutsu."),
            ("u_kenji", 4, "2025-09-13T02:30:00Z",
             "Everyone talks about Jiyugaoka's festivals, but the serpent parade is the oldest thing "
             "around here. And the most fun."),
        ],
    },
    {
        "id": "plc_jiyu_kuhonbutsu", "merchant_id": "m_jiyugaoka", "category": "culture",
        "name": "Kuhonbutsu Joshinji in leaf season", "lat": 35.6081, "lng": 139.6610,
        "hidden_gem": False, "tags": ["temple", "autumn leaves", "ginkgo", "history"],
        "created_at": "2025-09-05T00:00:00Z",
        "description": (
            "Temple from 1698, ten minutes west along the greenway. Three halls with three Amida statues "
            "each, restored one at a time, so not all are on view. Free grounds, open early. The ginkgo "
            "turns first; the maples by the main hall are usually best in early December."
        ),
        "reviews": [
            ("u_yui", 5, "2025-12-02T02:00:00Z",
             "Every year we bring the stroller and leave with a bag of leaves. Ginkgo nearly bare, but the "
             "maples by the main hall were glowing."),
            ("u_sam", 5, "2025-12-06T02:40:00Z",
             "Walked over along the greenway. Came for the leaves, stayed an hour on a bench by the gate. "
             "Early December really is the time."),
            ("u_haru", 4, "2025-12-02T01:00:00Z",
             "Two stops from home and I'd never been in autumn. My knees like flat temples, and this is "
             "one."),
        ],
    },
    {
        "id": "plc_jiyu_greenway", "merchant_id": "m_jiyugaoka", "category": "nature",
        "name": "Kuhonbutsu River greenway", "lat": 35.6072, "lng": 139.6700,
        "hidden_gem": False, "tags": ["walk", "benches", "cherry blossoms", "people watching"],
        "created_at": "2025-09-06T00:00:00Z",
        "description": (
            "The old Kuhonbutsu River, covered over in 1974, is now a promenade. By the south exit it's "
            "benches and takeaway coffee; past the Oimachi Line it turns residential, with cherry and "
            "dogwood trees, almost a kilometre to Kuhonbutsu. Hardly any bins, take your wrappers home."
        ),
        "reviews": [
            ("u_yui", 5, "2026-04-01T00:30:00Z",
             "Stroller rush hour is 9 a.m. We nod at each other like commuters."),
            ("u_megan", 4, "2026-10-11T04:50:00Z",
             "Chestnut tart on a bench while the festival went past. Couldn't find a bin anywhere, so my "
             "wrapper came home with me to Funabashi."),
        ],
    },
    # ---- Jiyugaoka, added by locals -------------------------------------------------------
    {
        "id": "plc_jiyu_nekojarashi", "added_by": "u_yui", "category": "nature",
        "name": "Nekojarashi Park", "lat": 35.6098, "lng": 139.6595,
        "created_at": "2026-03-03T01:00:00Z",
        "description": (
            "Grassy park with no play equipment, designed by residents in 1994 and still looked after by "
            "them. Mosaic stream, a funny-shaped toilet building, olive trees. Bring a picnic and take "
            "your trash home."
        ),
        "reviews": [
            ("u_yui", 5, "2026-03-03T01:00:00Z",
             "No swings and the kids don't miss them: the mosaic stream keeps them busy for an hour. "
             "Neighbours mow the grass, so be kind to it."),
            ("u_kenji", 4, "2026-06-01T05:50:00Z",
             "Yui's picnic spot. Quietest grass near the station."),
        ],
    },
    {
        "id": "plc_jiyu_hikarigai", "added_by": "u_kenji", "category": "shop",
        "name": "Hikari-gai arcade", "lat": 35.6093, "lng": 139.6697,
        "created_at": "2025-10-04T03:00:00Z",
        "description": (
            "Covered Showa-era arcade from 1948, a minute from the station along the Toyoko Line. Small "
            "family shops, some there for generations. Good on rainy days. Most shops close on Wednesdays."
        ),
        "reviews": [
            ("u_kenji", 5, "2025-10-04T03:00:00Z",
             "My grandfather opened our rice shop here. The buildings are old and everyone argues about "
             "what's next, but come and see it as it is."),
            ("u_tomas", 4, "2026-06-20T07:00:00Z",
             "I come all the way from Ookayama for rice and gossip. Both excellent."),
        ],
    },
    # ---- Funabashi (m_funabashi) ----------------------------------------------------------
    {
        "id": "plc_funa_tomyodai", "merchant_id": "m_funabashi", "category": "culture",
        "name": "Funabashi Daijingu and its wooden lighthouse", "lat": 35.6962, "lng": 139.9930,
        "hidden_gem": False, "tags": ["shrine", "lighthouse", "history", "festival"],
        "created_at": "2025-09-02T00:00:00Z",
        "description": (
            "Funabashi Daijingu, the city's oldest shrine, ten minutes east of Keisei Funabashi. In the "
            "grounds: a wooden lighthouse from 1880, lit once a year at the January coming-of-age "
            "festival. Look for the shrine to the boat spirits. This was a fishing town long before it was "
            "a commuter town."
        ),
        "reviews": [
            ("u_aoi", 5, "2026-01-12T09:30:00Z",
             "Grandpa claimed he steered home by this light. Every January when they light it, the whole "
             "fishing co-op shows up."),
            ("u_megan", 4, "2025-10-20T03:00:00Z",
             "Stumbled into the October festival. There was sumo. At a shrine. In my neighbourhood. Nobody "
             "told me."),
            ("u_tomas", 4, "2026-05-03T07:40:00Z",
             "Detour on the way back from clam digging. A wooden lighthouse inside a shrine. Funabashi "
             "keeps surprising me."),
        ],
    },
    {
        "id": "plc_funa_boatbridge", "merchant_id": "m_funabashi", "category": "culture",
        "name": "The 'boat bridge' stone at Ebigawa Bridge", "lat": 35.6970, "lng": 139.9904,
        "hidden_gem": True, "tags": ["history", "river walk", "bridges", "Edo"],
        "created_at": "2025-09-03T00:00:00Z",
        "description": (
            "Funabashi means 'boat bridge': boats were lined up across the Ebi River so travellers could "
            "cross. A stone by Ebigawa Bridge marks the spot, and every little bridge along the river has "
            "its own statue, so kids here do a 'bridge hunt'. Our stand is a minute upstream."
        ),
        "reviews": [
            ("u_megan", 5, "2026-03-21T05:00:00Z",
             "Did the bridge hunt with my Saturday class. Every bridge has a statue, and one very proud "
             "ten-year-old found them all first."),
            ("u_daichi", 4, "2026-03-29T01:00:00Z",
             "Ten years here before I knew the city was named after a row of boats."),
        ],
    },
    {
        "id": "plc_funa_market", "merchant_id": "m_funabashi", "category": "food",
        "name": "Breakfast in the wholesale market canteens", "lat": 35.7055, "lng": 139.9953,
        "hidden_gem": True, "tags": ["market", "breakfast", "seafood", "early morning"],
        "created_at": "2025-09-04T00:00:00Z",
        "description": (
            "The wholesale market is for trade buyers, but anyone can eat at the canteens inside from "
            "about 5 a.m.: rice bowls piled with whatever came in overnight. Aim for 8 to 10, once the "
            "buyers are gone. Every other month there's a public market day. Fifteen minutes from the "
            "station along the Ebi River."
        ),
        "reviews": [
            ("u_aoi", 5, "2026-06-14T23:30:00Z",
             "The fish in these bowls went past our boat a few hours earlier. Come after the buyers leave "
             "and the cooks have time to chat."),
            ("u_sam", 5, "2026-04-28T23:10:00Z",
             "Seafood bowl at 8 a.m. next to guys in rubber boots. Best breakfast I've had east of the "
             "Sumida."),
            ("u_daichi", 4, "2025-11-08T23:40:00Z",
             "My Saturday reward after a week on the Tozai Line. Try a public market day once, but bring "
             "patience."),
        ],
    },
    {
        "id": "plc_funa_port", "merchant_id": "m_funabashi", "category": "culture",
        "name": "Funabashi's working fishing port", "lat": 35.6889, "lng": 139.9830,
        "hidden_gem": True, "tags": ["fishing", "harbour", "nori", "sea bass"],
        "created_at": "2025-09-05T00:00:00Z",
        "description": (
            "Yes, Funabashi still has a working port. On winter mornings the last few nori families head "
            "out before six. The port is proud of its sea bass, and the fishers' own shop sells the day's "
            "catch, but call ahead: rough sea, nothing to sell. Watch the boats from the quay and stay out "
            "of the forklifts' way."
        ),
        "reviews": [
            ("u_aoi", 5, "2025-12-14T21:30:00Z",
             "Our boat leaves at 5:40 in nori season. Someone on the quay waving a thermos? That's my "
             "mother."),
            ("u_megan", 4, "2026-02-28T01:00:00Z",
             "My students told me I live in a fishing town. Didn't believe them until I walked down here "
             "one Saturday morning."),
        ],
    },
    {
        "id": "plc_funa_sanbanze", "merchant_id": "m_funabashi", "category": "nature",
        "name": "Clam digging on the Sanbanze flats", "lat": 35.6727, "lng": 139.9666,
        "hidden_gem": False, "tags": ["clam digging", "tidal flat", "birdwatching", "Mt. Fuji"],
        "created_at": "2025-09-06T00:00:00Z",
        "description": (
            "The closest clam-digging flats to central Tokyo. In 2026 the season ran mid-April to the end "
            "of May. Tickets only from 7-Eleven machines, you pay by weight, and the hours follow the "
            "tide. Mostly hon-binos clams. Off season it's birds, and Fuji across the bay on clear winter "
            "days. Take the bus from Keisei Funabashi, it's not a walk."
        ),
        "reviews": [
            ("u_tomas", 5, "2026-05-03T05:30:00Z",
             "Took Megan's advice and got tickets at a 7-Eleven the week before. Two hours of digging, a "
             "kilo of clams and a sunburn. Worth the bus."),
            ("u_megan", 5, "2026-05-03T06:00:00Z",
             "Bring a bucket, a hat and a friend who doesn't mind mud. Tomás did not know he minded mud."),
            ("u_aoi", 4, "2026-01-25T02:30:00Z",
             "In winter the flats are ours again: birds, wind and Fuji across the water."),
        ],
    },
    {
        "id": "plc_funa_gyoda", "merchant_id": "m_funabashi", "category": "culture",
        "name": "Gyoda Park's perfect circle", "lat": 35.7200, "lng": 139.9711,
        "hidden_gem": True, "tags": ["history", "WWII", "map oddity", "park"],
        "created_at": "2025-09-07T00:00:00Z",
        "description": (
            "Look at a map: the road around Gyoda Park is a perfect circle. It traces a 1915 navy radio "
            "station whose tower sent the coded order that started the attack on Pearl Harbor. The towers "
            "came down in 1971 and only a memorial stone is left. On foot it's just a park and flats, "
            "which makes it stranger."
        ),
        "reviews": [
            ("u_daichi", 5, "2026-08-15T00:30:00Z",
             "Walked the whole circle on the anniversary. Ordinary flats, an ordinary playground, then the "
             "memorial stone. Quietly unsettling."),
            ("u_megan", 4, "2026-02-08T04:00:00Z",
             "Used it for a map lesson. Half my students had lived inside the circle all their lives and "
             "never noticed."),
        ],
    },
    # ---- Funabashi, added by locals -------------------------------------------------------
    {
        "id": "plc_funa_ebigawa", "added_by": "u_megan", "category": "nature",
        "name": "Ebigawa riverside path", "lat": 35.7084, "lng": 139.9980,
        "created_at": "2025-10-20T05:00:00Z",
        "description": (
            "Paths on both banks of the Ebi River, with hundreds of cherry trees lit up in late March. The "
            "rest of the year: joggers, dog walkers, herons."
        ),
        "reviews": [
            ("u_megan", 5, "2025-10-20T05:00:00Z",
             "My running route. Packed in blossom season; in October it's me, a heron and a man walking "
             "his cat on a lead."),
            ("u_aoi", 4, "2026-06-15T00:30:00Z",
             "Walk it upstream from the market after breakfast. Flat, shady, nobody's in a hurry."),
        ],
    },
    {
        "id": "plc_funa_kinrin", "added_by": "u_daichi", "category": "nature",
        "name": "Nishi-Funabashi Kinrin Park", "lat": 35.7049, "lng": 139.9656,
        "created_at": "2026-02-01T01:00:00Z",
        "description": (
            "Neighbourhood park five minutes from Nishi-Funabashi's north exit, right by the Sobu Line. "
            "Lots of play equipment, cherries in spring, trains every few minutes."
        ),
        "reviews": [
            ("u_daichi", 4, "2026-02-01T01:00:00Z",
             "Weekday me rides these trains, weekend me sits here watching them. Good hanami, no crowds."),
        ],
    },
    {
        "id": "plc_funa_hokekyoji", "added_by": "u_daichi", "category": "culture",
        "name": "Nakayama Hokekyo-ji", "lat": 35.7203, "lng": 139.9482,
        "created_at": "2026-02-01T05:00:00Z",
        "description": (
            "Head temple of the Nichiren school, up a stone approach from Keisei Nakayama, with a "
            "vermilion five-storey pagoda. From November 1 to February 10 the monks do a hundred-day "
            "winter austerity, and you may hear the cold-water chanting. Be quiet and respectful."
        ),
        "reviews": [
            ("u_daichi", 5, "2026-02-01T05:00:00Z",
             "Heard the monks' cold-water chanting through the wall on a freezing February morning. Ten "
             "minutes from my flat and it felt like another century."),
            ("u_megan", 4, "2026-07-04T03:00:00Z",
             "Daichi's tip. The pagoda against a summer sky is ridiculous, and there's a great old sweets "
             "shop on the approach."),
        ],
    },
]

# Trips: reviews on existing places (discover seed). (place_id, user_id, rating, created_at, body)
EXTRA_REVIEWS = [
    ("plc_fushimi_backtrail", "u_tomas", 5, "2025-11-22T04:30:00Z",
     "Took the back way like the tip said and had the whole forest to myself. Better than the famous "
     "tunnel, and I'd done the tunnel twice."),
    ("plc_fushimi_okusha", "u_tomas", 4, "2025-11-22T01:00:00Z",
     "Lifted the stone, guessed wrong, lifted it again. The wish stays between me and the stone."),
    ("plc_fushimi_tofukuji", "u_tomas", 5, "2025-11-23T01:20:00Z",
     "Late November, the maple valley red all the way down. Go right at opening, it was full by ten."),
    ("plc_kamo_masugata", "u_kenji", 5, "2026-02-24T04:00:00Z",
     "Shopkeeper's kid from a Tokyo arcade, comparing notes. Same worries, same regulars, better rice "
     "crackers. Could've stayed all day."),
    ("plc_nishi_tenjin", "u_kenji", 5, "2026-02-25T01:30:00Z",
     "Came on the 25th for the market and the plums were out too. Got my mother a secondhand kimono sash "
     "and ate my way down every stall."),
    ("plc_ono_ferry", "u_megan", 5, "2025-10-10T23:30:00Z",
     "Wheeled my bike on with the commuters, paid with a coin, across before I'd finished my coffee. Best "
     "start to a ride."),
    ("plc_ono_nekonohosomichi", "u_megan", 4, "2025-10-12T01:30:00Z",
     "Counted eleven cats. My legs, still wrecked from the bike the day before, counted every step."),
]


def seed(conn: Connection) -> None:
    users = users_by_id(conn)
    insert_merchants(conn, MERCHANTS, skip_existing=True)
    for place in PLACES:
        insert_place(conn, place, skip_existing=True)  # no photo: like places locals add
        insert_reviews(conn, place, users, skip_existing=True)
    for place_id, user_id, rating, created_at, body in EXTRA_REVIEWS:
        row = conn.execute("SELECT id, lat, lng FROM places WHERE id = ?", (place_id,)).fetchone()
        if row is None:
            continue  # the first cast's discover seed did not run: nothing to review
        insert_review(conn, f"rev_{place_id[4:]}_{user_id[2:]}", dict(row), users[user_id],
                      rating, created_at, body, skip_existing=True)
