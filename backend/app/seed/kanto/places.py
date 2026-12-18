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
import json
from typing import Any, Dict, List

from ...core.areas import area_label_for
from ...core.db import Connection
from ...features.users import role_service

# (id, owner_user_id, name, category, description, lat, lng, address, created_at)
MERCHANTS = [
    ("m_ookayama", "u_m_ookayama", "Hillside Sourdough", "food",
     "A six-loaf-a-batch sourdough bakery halfway up Ookayama's north shopping street. The baker "
     "came to the neighbourhood as a student, never left, and still knows which lab works late "
     "by who buys the last walnut loaf.",
     35.6098, 139.6858, "3 min walk from Ookayama Station north exit, Kita-senzoku, Ota, Tokyo",
     "2025-09-01T00:00:00Z"),
    ("m_jiyugaoka", "u_m_jiyugaoka", "Sunset Lane Chestnut Atelier", "food",
     "A chestnut-only patisserie with four seats, on a side lane off Sunset Alley. The owner grew up "
     "in Okusawa, trained in pastry across town and came home to make one thing well: Mont Blanc, "
     "in a different form every season.",
     35.6095, 139.6688, "4 min walk from Jiyugaoka Station main exit, Jiyugaoka, Meguro, Tokyo",
     "2025-09-01T00:00:00Z"),
    ("m_funabashi", "u_m_funabashi", "Ebigawa Chowder Stand", "food",
     "A takeaway counter by the Ebi River serving chowder made with hon-binos clams from the "
     "Sanbanze flats and Funabashi carrots. The owner's family has fished the bay for three "
     "generations; the chowder was her own idea.",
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
            "Walk a few minutes north of the station, turn down what looks like someone's driveway and take "
            "the stone steps into the hollow: Shimizukubo Benzaiten has a spring-fed waterfall and a little "
            "bridge. This spring is one of the sources of Senzoku-ike, and its water once irrigated the rice "
            "paddies that used to be here. Come in daylight, because the waterfall is switched off in the "
            "evening. People live right above, so keep your voice down."
        ),
        "reviews": [
            ("u_tomas", 5, "2026-03-14T00:40:00Z",
             "Lived here half a year before a neighbour pointed me down these steps. A waterfall, in "
             "Ookayama. I now take every visitor here and pretend I found it myself."),
            ("u_haru", 5, "2025-08-03T22:15:00Z",
             "This spring feeds my pond. On the hottest mornings it's a few degrees cooler down in the "
             "hollow. Bow at the little shrine and keep it quiet."),
            ("u_sam", 4, "2025-04-05T02:10:00Z",
             "Would have walked straight past it. Tiny, but the sound of falling water in the middle of a "
             "residential block is worth the detour."),
        ],
    },
    {
        "id": "plc_ooka_fujibridge", "merchant_id": "m_ookayama", "category": "nature",
        "name": "The Fuji-view footbridge on campus", "lat": 35.6071, "lng": 139.6834,
        "hidden_gem": True, "tags": ["Mt. Fuji", "winter", "sunset", "free"],
        "created_at": "2025-09-03T00:00:00Z",
        "description": (
            "The campus footbridge in front of the Health Center is officially one of the Kanto region's "
            "hundred best places to see Mt. Fuji, and almost nobody stops on it. On a clear winter morning "
            "Fuji floats above the rooftops to the west; at dusk it becomes a dark cut-out against an orange "
            "sky. In summer the haze hides it. The campus is open to the public: just keep it quiet near "
            "the labs."
        ),
        "reviews": [
            ("u_tomas", 5, "2026-01-08T23:30:00Z",
             "Crossed this bridge every day for three months before I looked left on a cold January "
             "morning. Fuji, right there. Now I'm late for the lab every clear day."),
            ("u_haru", 4, "2025-12-20T07:50:00Z",
             "Thirty years in this neighbourhood and I learned about this bridge from the student next "
             "door. Winter only; in summer the haze swallows the mountain."),
        ],
    },
    {
        "id": "plc_ooka_sakura", "merchant_id": "m_ookayama", "category": "nature",
        "name": "Cherry walk to the old Main Building", "lat": 35.6045, "lng": 139.6843,
        "hidden_gem": False, "tags": ["cherry blossoms", "campus", "picnic", "spring"],
        "created_at": "2025-09-04T00:00:00Z",
        "description": (
            "Sixteen Somei-Yoshino cherry trees planted in 1950 line the walk to the university's 1934 Main "
            "Building, with a wooden deck running between them. In early April students eat lunch on the "
            "deck and nap on the grassy slope, and half the neighbourhood wanders in after work. The trees "
            "are old and have been pruned hard to keep them going, so please don't pull the branches down "
            "for photos. Weekday mornings are calmest."
        ),
        "reviews": [
            ("u_tomas", 5, "2026-04-02T03:20:00Z",
             "Lunch on the deck under the blossoms, then back to the lab. Hard to complain about student "
             "life this week."),
            ("u_sam", 5, "2025-04-05T01:45:00Z",
             "Came on a Saturday expecting crowds and found picnic mats, a dog in a raincoat and maybe "
             "twenty people. Much nicer than the famous spots."),
            ("u_kenji", 4, "2026-04-04T05:00:00Z",
             "Biked over from Jiyugaoka and somehow I'd never been. The old building behind the trees is "
             "the best backdrop in Meguro."),
            ("u_megan", 4, "2026-05-09T04:00:00Z",
             "Five weeks too late for the blossoms, but Tomás insisted on the tour. Even in green it's a "
             "lovely walk."),
        ],
    },
    {
        "id": "plc_ooka_kitaguchi", "merchant_id": "m_ookayama", "category": "shop",
        "name": "Ookayama Kitaguchi Shotengai", "lat": 35.6091, "lng": 139.6852,
        "hidden_gem": False, "tags": ["shopping street", "retro", "cheap eats", "festival"],
        "created_at": "2025-09-05T00:00:00Z",
        "description": (
            "Ookayama's north shopping street runs about 500 metres from the station, with around 120 shops. "
            "In the Showa years it was the neighbourhood's kitchen: butchers, fishmongers, greengrocers. "
            "Today it's mostly places to eat, but the old guard is still here: set meals under a thousand yen, "
            "croquettes fried to order, a summer bon-odori with a children's mikoshi. Come hungry around 6 "
            "p.m., when the labs empty out. We're halfway up, on the left."
        ),
        "reviews": [
            ("u_haru", 4, "2025-07-27T10:30:00Z",
             "When I moved here it was all fish and vegetables. Now it's ramen and curry, but the summer "
             "bon-odori is exactly the same, and so is the butcher's croquette."),
            ("u_tomas", 5, "2026-02-19T10:40:00Z",
             "The cafeteria closes at two, so this street is my dinner plan. Free extra toppings if you look "
             "like a student. I look like a student."),
            ("u_megan", 4, "2026-05-09T05:10:00Z",
             "Came over from Funabashi to see Tomás's lab town. Smaller and gentler than our station "
             "streets, and nobody tried to pull me into a bar."),
        ],
    },
    {
        "id": "plc_ooka_myofukuji", "merchant_id": "m_ookayama", "category": "culture",
        "name": "Myofukuji's bamboo lane and the robe pine", "lat": 35.6011, "lng": 139.6920,
        "hidden_gem": True, "tags": ["temple", "legend", "bamboo", "history"],
        "created_at": "2025-09-06T00:00:00Z",
        "description": (
            "On the quiet south-east side of Senzoku-ike, an old wooden gate opens onto a bamboo-lined path. "
            "Legend says the monk Nichiren washed his feet in the pond here (senzoku means 'washing feet') "
            "and hung his robe on a pine. The pine you see now is the third generation; Hiroshige drew its "
            "ancestor. Most people circling the pond never look up the lane."
        ),
        "reviews": [
            ("u_haru", 5, "2025-11-15T22:20:00Z",
             "I tell every visitor the foot-washing story and they never believe me. It's on the sign. Go "
             "on a weekday morning, when the bamboo is the only sound."),
            ("u_sam", 4, "2025-04-05T04:10:00Z",
             "A hidden temple lane five minutes from a busy pond. The pine is smaller than in the print, "
             "but so is everything in real life."),
        ],
    },
    # ---- Ookayama + Senzoku-ike, added by locals ----------------------------------------
    {
        "id": "plc_ooka_senzokuike", "added_by": "u_haru", "category": "nature",
        "name": "Senzoku-ike pond loop", "lat": 35.6016, "lng": 139.6902,
        "created_at": "2025-06-01T21:30:00Z",
        "description": (
            "A spring-fed pond with a 1.2 km loop path, about thirty minutes at a walk. Hiroshige drew it, "
            "Katsu Kaishu loved it enough to build a villa here, and in 2019 it became Ota ward's first Tokyo "
            "scenic site. Rowboats and swan boats go out on fine days. The best moment is sunset from the "
            "boardwalk on the east side."
        ),
        "reviews": [
            ("u_haru", 5, "2025-06-01T21:30:00Z",
             "Thirty years of morning loops. Six ducklings this year; I counted them every morning until "
             "they could fly."),
            ("u_tomas", 5, "2026-04-05T08:00:00Z",
             "Rowed a swan boat badly under the cherry trees. The koi were unimpressed."),
            ("u_sam", 4, "2025-04-05T06:30:00Z",
             "Lovely loop, and the sunset from the east boardwalk is everything the locals promised."),
            ("u_megan", 5, "2026-05-09T07:20:00Z",
             "Tomás timed it perfectly: sunset on the boardwalk, then the train home. Funabashi has the "
             "sea, but we don't have this."),
        ],
    },
    {
        "id": "plc_ooka_katsu", "added_by": "u_haru", "category": "culture",
        "name": "Katsu Kaishu's grave by the pond", "lat": 35.6024, "lng": 139.6922,
        "created_at": "2025-09-21T01:00:00Z",
        "description": (
            "The Edo-era statesman Katsu Kaishu built a villa on this shore and is buried here. At his wife's "
            "request, the grave faces Mt. Fuji. The small memorial museum next door is in an old library "
            "building, and a stone for his friend Saigo Takamori stands nearby."
        ),
        "reviews": [
            ("u_haru", 4, "2025-09-21T01:00:00Z",
             "The museum is small and good. The grave I like better: quiet, facing Fuji, a bench nearby "
             "where I rest halfway round the loop."),
        ],
    },
    {
        "id": "plc_ooka_centennial", "added_by": "u_tomas", "category": "culture",
        "name": "Centennial Hall, the 'robot' by the station", "lat": 35.6068, "lng": 139.6848,
        "created_at": "2025-10-18T08:30:00Z",
        "description": (
            "Kazuo Shinohara's Centennial Hall stands by the university's main gate, topped by a silver "
            "half-cylinder that locals call the robot or the spaceship. It houses the university museum. "
            "The best photo is from the station exit at dusk."
        ),
        "reviews": [
            ("u_tomas", 4, "2025-10-18T08:30:00Z",
             "First thing I saw when I came out of the station on day one. I thought it was a lab. It's "
             "a museum. Still looks like it might take off."),
        ],
    },
    # ---- Jiyugaoka + Okusawa + Kuhonbutsu (m_jiyugaoka) ------------------------------------
    {
        "id": "plc_jiyu_sunset", "merchant_id": "m_jiyugaoka", "category": "shop",
        "name": "Sunset Alley's pink stone lane", "lat": 35.6093, "lng": 139.6691,
        "hidden_gem": True, "tags": ["stone paving", "cafés", "crafts", "photo spot"],
        "created_at": "2025-09-02T00:00:00Z",
        "description": (
            "A short lane a few minutes north of the main shops, paved in pinkish porphyry. Small cafés, "
            "craft and ceramic shops and a florist, run mostly by first-time shop owners who chose it over "
            "the main streets for the gentler rent and pace. We're on a side lane just off it. Late "
            "afternoon is best, when the low sun turns the stones pink."
        ),
        "reviews": [
            ("u_kenji", 5, "2025-10-04T07:30:00Z",
             "Grew up two streets from here. Half the shops change every few years, but the stones and the "
             "light at five o'clock never do."),
            ("u_megan", 4, "2026-10-11T06:10:00Z",
             "Came for the festival, escaped the crowds and found this. Quieter, prettier, and the coffee "
             "was cheaper than by the station."),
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
            "Jiyugaoka's guardian shrine is three minutes from the shopping streets, and the noise drops "
            "away as soon as you pass the torii. A sacred zelkova and a big ginkgo shade the grounds, and in "
            "early December the ginkgo drops a yellow carpet. In September the mikoshi go out through the "
            "shopping streets. Locals cut through on the way to the station, so bow at the gate like they do."
        ),
        "reviews": [
            ("u_kenji", 5, "2025-09-07T02:00:00Z",
             "Carried the mikoshi for the first time at fourteen and I still do. This is where the whole "
             "shopping street meets once a year."),
            ("u_yui", 4, "2026-12-05T01:30:00Z",
             "Our winter ritual: the kids kick through the ginkgo leaves, I drink hot tea from a vending "
             "machine on the steps. Five minutes from the crowds and nobody here."),
        ],
    },
    {
        "id": "plc_jiyu_serpent", "merchant_id": "m_jiyugaoka", "category": "culture",
        "name": "Okusawa Shrine's straw serpent", "lat": 35.6054, "lng": 139.6713,
        "hidden_gem": True, "tags": ["shrine", "folklore", "festival", "goshuin"],
        "created_at": "2025-09-04T00:00:00Z",
        "description": (
            "A straw serpent about ten metres long wraps the torii of Okusawa Shrine, and a newer one rests "
            "inside the worship hall. On the second Saturday of September the neighbourhood carries a fresh "
            "serpent on a four-kilometre parade through Okusawa, Midorigaoka and Kuhonbutsu; it's a Tokyo "
            "intangible folk cultural property. The serpent goshuin stamp is a favourite with collectors. "
            "Two minutes from Okusawa Station, five from Jiyugaoka's south exit."
        ),
        "reviews": [
            ("u_yui", 5, "2026-09-12T03:10:00Z",
             "My youngest was terrified of the snake last year and begged to walk next to it this year. We "
             "followed the parade almost to Kuhonbutsu."),
            ("u_kenji", 4, "2025-09-13T02:30:00Z",
             "Everyone talks about Jiyugaoka's festivals, but the serpent parade is the oldest thing around "
             "here, and the most fun."),
        ],
    },
    {
        "id": "plc_jiyu_kuhonbutsu", "merchant_id": "m_jiyugaoka", "category": "culture",
        "name": "Kuhonbutsu Joshinji in leaf season", "lat": 35.6081, "lng": 139.6610,
        "hidden_gem": False, "tags": ["temple", "autumn leaves", "ginkgo", "history"],
        "created_at": "2025-09-05T00:00:00Z",
        "description": (
            "A Jodo-sect temple finished in 1698 on the site of Okusawa Castle, a ten-minute walk west along "
            "the greenway. Three halls each hold three Amida statues, nine in all: the 'Kuhonbutsu' of the "
            "name. They are being restored one at a time, so not every statue is on view. The grounds are "
            "free and open early. The ginkgo turns first; the maples by the main hall are usually best in the "
            "first week of December."
        ),
        "reviews": [
            ("u_yui", 5, "2025-12-02T02:00:00Z",
             "Every year we bring the stroller and come home with a bag of leaves. The ginkgo was nearly "
             "bare, but the maples by the main hall were glowing."),
            ("u_sam", 5, "2025-12-06T02:40:00Z",
             "Walked over from Jiyugaoka along the greenway. Came for the leaves, stayed an hour on a bench "
             "by the gate. Early December really is the time."),
            ("u_haru", 4, "2025-12-02T01:00:00Z",
             "Two stops from home and I'd never been in autumn. My knees like flat temples, and this is one."),
        ],
    },
    {
        "id": "plc_jiyu_greenway", "merchant_id": "m_jiyugaoka", "category": "nature",
        "name": "Kuhonbutsu River greenway", "lat": 35.6072, "lng": 139.6700,
        "hidden_gem": False, "tags": ["walk", "benches", "cherry blossoms", "people watching"],
        "created_at": "2025-09-06T00:00:00Z",
        "description": (
            "The Kuhonbutsu River was covered over in 1974 and its old course became this promenade. By the "
            "south exit it's lined with terraces and benches where everyone sits with takeaway coffee and "
            "sweets; past the Oimachi Line crossing it turns residential, with cherry and dogwood trees, "
            "almost a kilometre to Kuhonbutsu. There are hardly any bins, so take your wrappers home."
        ),
        "reviews": [
            ("u_yui", 5, "2026-04-01T00:30:00Z",
             "Stroller rush hour is 9 a.m. We nod at each other like commuters."),
            ("u_megan", 4, "2026-10-11T04:50:00Z",
             "Sat on a bench with a chestnut tart while the festival went past. Couldn't find a bin "
             "anywhere, so I carried my wrapper home to Funabashi."),
        ],
    },
    # ---- Jiyugaoka, added by locals -------------------------------------------------------
    {
        "id": "plc_jiyu_nekojarashi", "added_by": "u_yui", "category": "nature",
        "name": "Nekojarashi Park", "lat": 35.6098, "lng": 139.6595,
        "created_at": "2026-03-03T01:00:00Z",
        "description": (
            "A grassy park with no play equipment, designed by residents in a 1994 workshop and still looked "
            "after by them. There's a mosaic stream, a toilet building with a funny shape and olive trees. "
            "Bring a picnic and take your rubbish home."
        ),
        "reviews": [
            ("u_yui", 5, "2026-03-03T01:00:00Z",
             "No swings, and the kids don't miss them: the mosaic stream keeps them busy for an hour. "
             "Neighbours mow the grass, so be kind to it."),
            ("u_kenji", 4, "2026-06-01T05:50:00Z",
             "Yui's picnic spot. Quietest grass within walking distance of the station."),
        ],
    },
    {
        "id": "plc_jiyu_hikarigai", "added_by": "u_kenji", "category": "shop",
        "name": "Hikari-gai arcade", "lat": 35.6093, "lng": 139.6697,
        "created_at": "2025-10-04T03:00:00Z",
        "description": (
            "A covered Showa-era arcade from 1948, one minute from the station along the Toyoko Line tracks. "
            "Small independent shops, some in the same family for generations. Good on rainy days. Most "
            "shops close on Wednesdays."
        ),
        "reviews": [
            ("u_kenji", 5, "2025-10-04T03:00:00Z",
             "My grandfather opened our rice shop here. The buildings are old and everyone argues about "
             "the future, but come and see it as it is."),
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
            "Funabashi Daijingu is the city's oldest shrine, ten minutes east of Keisei Funabashi. In the "
            "grounds stands the Tōmyōdai, a wooden lighthouse from 1880: two Japanese-style floors with a "
            "Western-style lamp room on top. Boats steered by it until 1895, and today it's lit once a year, "
            "at the January coming-of-age festival. Look for the shrine to the boat spirits: Funabashi was a "
            "fishing town long before it was a commuter town."
        ),
        "reviews": [
            ("u_aoi", 5, "2026-01-12T09:30:00Z",
             "My grandfather claimed he steered home by this light. Every January when they light it, the "
             "whole fishing co-op turns up."),
            ("u_megan", 4, "2025-10-20T03:00:00Z",
             "Stumbled into the October festival. There was sumo. At a shrine. In my neighbourhood. Nobody "
             "had told me."),
            ("u_tomas", 4, "2026-05-03T07:40:00Z",
             "Detour on the way back from clam digging. A wooden lighthouse in the middle of a shrine. "
             "Funabashi keeps surprising me."),
        ],
    },
    {
        "id": "plc_funa_boatbridge", "merchant_id": "m_funabashi", "category": "culture",
        "name": "The 'boat bridge' stone at Ebigawa Bridge", "lat": 35.6970, "lng": 139.9904,
        "hidden_gem": True, "tags": ["history", "river walk", "bridges", "Edo"],
        "created_at": "2025-09-03T00:00:00Z",
        "description": (
            "Funabashi means 'boat bridge': boats were once lined up across the Ebi River so travellers could "
            "cross. A stone by the Ebigawa Bridge on Honcho-dori marks the spot, and each of the dozen or so "
            "small bridges along the river has its own relief or statue, so kids here do a 'bridge hunt'. This "
            "was the heart of Funabashi-juku, an old post town on the road to Narita. Our stand is a minute "
            "upstream."
        ),
        "reviews": [
            ("u_megan", 5, "2026-03-21T05:00:00Z",
             "Did the bridge hunt with my Saturday class. Every bridge has a statue, and one very proud "
             "ten-year-old found them all first."),
            ("u_daichi", 4, "2026-03-29T01:00:00Z",
             "Lived here ten years before I knew the city was named after a row of boats."),
        ],
    },
    {
        "id": "plc_funa_market", "merchant_id": "m_funabashi", "category": "food",
        "name": "Breakfast in the wholesale market canteens", "lat": 35.7055, "lng": 139.9953,
        "hidden_gem": True, "tags": ["market", "breakfast", "seafood", "early morning"],
        "created_at": "2025-09-04T00:00:00Z",
        "description": (
            "Funabashi's wholesale market is mainly for trade buyers, but the canteens inside open around five "
            "in the morning and anyone can eat there: rice bowls piled with whatever came in overnight, miso "
            "soup, a pot of tea. Aim for 8 to 10 a.m., once the buyers have gone. Every other month the "
            "market opens its doors for a public market day, and half the city queues for it. Fifteen "
            "minutes on foot from the station along the Ebi River."
        ),
        "reviews": [
            ("u_aoi", 5, "2026-06-14T23:30:00Z",
             "The fish in these bowls went past our boat a few hours earlier. Come after the buyers leave "
             "and the cooks have time to talk."),
            ("u_sam", 5, "2026-04-28T23:10:00Z",
             "Seafood bowl at 8 a.m. next to men in rubber boots. Best breakfast I've had east of the "
             "Sumida River."),
            ("u_daichi", 4, "2025-11-08T23:40:00Z",
             "My Saturday reward after a week on the Tozai Line. Go to a public market day once, but bring "
             "patience."),
        ],
    },
    {
        "id": "plc_funa_port", "merchant_id": "m_funabashi", "category": "culture",
        "name": "Funabashi's working fishing port", "lat": 35.6889, "lng": 139.9830,
        "hidden_gem": True, "tags": ["fishing", "harbour", "nori", "sea bass"],
        "created_at": "2025-09-05T00:00:00Z",
        "description": (
            "Funabashi still has a working harbour. On winter mornings the nori farmers head out into the "
            "freezing bay before six; only a handful of families still farm nori. The port is proud of its "
            "sea bass, and the fishers' own shop sells the day's catch, but call ahead: if the sea was rough, "
            "there's nothing to sell. Watch the boats come in from the quay and stay out of the forklifts' way."
        ),
        "reviews": [
            ("u_aoi", 5, "2025-12-14T21:30:00Z",
             "Our boat leaves at 5:40 in nori season. If you see someone on the quay waving with a "
             "thermos, that's my mother."),
            ("u_megan", 4, "2026-02-28T01:00:00Z",
             "My students told me I live in a fishing town. I didn't believe them until I walked down here "
             "on a Saturday morning."),
        ],
    },
    {
        "id": "plc_funa_sanbanze", "merchant_id": "m_funabashi", "category": "nature",
        "name": "Clam digging on the Sanbanze flats", "lat": 35.6727, "lng": 139.9666,
        "hidden_gem": False, "tags": ["clam digging", "tidal flat", "birdwatching", "Mt. Fuji"],
        "created_at": "2025-09-06T00:00:00Z",
        "description": (
            "The closest tidal flat to central Tokyo where you can dig for clams. In 2026 the season ran from "
            "mid-April to the end of May. Tickets come only from 7-Eleven machines, you pay for what you dig "
            "by weight, and the hours follow the tide, so check the day before. Most of what you'll find are "
            "hon-binos clams, the city's adopted specialty. Out of season it's a birdwatching spot, and on "
            "clear winter days Mt. Fuji stands across the bay. Take the bus from Keisei Funabashi: it's not a "
            "walk."
        ),
        "reviews": [
            ("u_tomas", 5, "2026-05-03T05:30:00Z",
             "Took Megan's advice, bought the tickets at a 7-Eleven the week before, dug for two hours and "
             "came home with a kilo of clams and a sunburn. Worth the bus."),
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
            "Open a map and look north-west of the station: the road around Gyoda Park is a perfect circle. "
            "It traces the Imperial Navy's wireless station, built in 1915, whose tall tower sent the coded "
            "order that started the attack on Pearl Harbor. The towers came down in 1971 and only a memorial "
            "stone remains. On foot it's just a park and a housing estate, which is exactly what makes it "
            "strange."
        ),
        "reviews": [
            ("u_daichi", 5, "2026-08-15T00:30:00Z",
             "Walked the whole circle on the anniversary. Ordinary flats, an ordinary playground, and then "
             "the memorial stone. Quietly unsettling."),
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
            "Paths on both banks of the Ebi River, lined with hundreds of cherry trees that are lit up in "
            "late March. The rest of the year it's joggers, dog walkers and herons."
        ),
        "reviews": [
            ("u_megan", 5, "2025-10-20T05:00:00Z",
             "My running route. In blossom season it's packed; in October it's me, a heron and a man who "
             "walks his cat on a lead."),
            ("u_aoi", 4, "2026-06-15T00:30:00Z",
             "Walk it upstream from the market after breakfast. Flat, shady, and nobody's in a hurry."),
        ],
    },
    {
        "id": "plc_funa_kinrin", "added_by": "u_daichi", "category": "nature",
        "name": "Nishi-Funabashi Kinrin Park", "lat": 35.7049, "lng": 139.9656,
        "created_at": "2026-02-01T01:00:00Z",
        "description": (
            "A neighbourhood park five minutes from Nishi-Funabashi's north exit, right beside the Sobu "
            "Line. Lots of play equipment, cherry trees in spring, and trains every few minutes."
        ),
        "reviews": [
            ("u_daichi", 4, "2026-02-01T01:00:00Z",
             "Weekday me rides these trains; weekend me sits here and watches them. Good hanami spot "
             "without the crowds."),
        ],
    },
    {
        "id": "plc_funa_hokekyoji", "added_by": "u_daichi", "category": "culture",
        "name": "Nakayama Hokekyo-ji", "lat": 35.7203, "lng": 139.9482,
        "created_at": "2026-02-01T05:00:00Z",
        "description": (
            "A head temple of the Nichiren school, up a stone-paved approach from Keisei Nakayama Station, "
            "with a vermilion five-storey pagoda. From November 1 to February 10 its monks keep a hundred-day "
            "winter austerity: you may hear the water-purification chanting. Be quiet and respectful."
        ),
        "reviews": [
            ("u_daichi", 5, "2026-02-01T05:00:00Z",
             "Heard the monks' cold-water chanting through the wall on a freezing February morning. Ten "
             "minutes from my flat and it felt like another century."),
            ("u_megan", 4, "2026-07-04T03:00:00Z",
             "Daichi's tip. The pagoda against a summer sky is ridiculous, and the approach has a great "
             "old sweets shop."),
        ],
    },
]

# Trips: reviews on existing places (discover seed). (place_id, user_id, rating, created_at, body)
EXTRA_REVIEWS = [
    ("plc_fushimi_backtrail", "u_tomas", 5, "2025-11-22T04:30:00Z",
     "Went down the back way like the tip said and had the whole forest to myself. Better than the famous "
     "tunnel, and I'd walked the famous tunnel twice."),
    ("plc_fushimi_okusha", "u_tomas", 4, "2025-11-22T01:00:00Z",
     "Lifted the stone, guessed wrong, lifted it again. The wish is between me and the stone."),
    ("plc_fushimi_tofukuji", "u_tomas", 5, "2025-11-23T01:20:00Z",
     "Late November and the maple valley under the bridge was red all the way down. Get there right at "
     "opening, it filled up by ten."),
    ("plc_kamo_masugata", "u_kenji", 5, "2026-02-24T04:00:00Z",
     "Shopkeeper's kid from a Tokyo arcade, comparing notes. Same worries, same regulars, better rice "
     "crackers. I could have stayed all day."),
    ("plc_nishi_tenjin", "u_kenji", 5, "2026-02-25T01:30:00Z",
     "Came on the 25th for the market and the plum blossoms were out too. Bought my mother a secondhand "
     "kimono sash and ate my way along every stall."),
    ("plc_ono_ferry", "u_megan", 5, "2025-10-10T23:30:00Z",
     "Wheeled my bike on with the commuters, paid with a coin, was across before I'd finished my coffee. "
     "Best start to a cycling day."),
    ("plc_ono_nekonohosomichi", "u_megan", 4, "2025-10-12T01:30:00Z",
     "Counted eleven cats. My legs, still recovering from the day before on the bike, counted every step."),
]


def _insert_merchants(conn: Connection) -> None:
    conn.executemany(
        "INSERT INTO merchants (id, owner_user_id, name, category, description, lat, lng,"
        " address, area_label, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
        " ON CONFLICT DO NOTHING",
        [m[:8] + (area_label_for(m[5], m[6]), m[8]) for m in MERCHANTS],
    )


def _insert_place(conn: Connection, place: Dict[str, Any]) -> None:
    local_spot = "added_by" in place
    conn.execute(
        "INSERT INTO places (id, merchant_id, added_by_user_id, name, category, description, lat, lng,"
        " area_label, hidden_gem, tags, photo_url, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?) ON CONFLICT DO NOTHING",
        (
            place["id"], place.get("merchant_id"), place.get("added_by"), place["name"], place["category"],
            place["description"], place["lat"], place["lng"], area_label_for(place["lat"], place["lng"]),
            0 if local_spot else (1 if place["hidden_gem"] else 0),
            "[]" if local_spot else json.dumps(place["tags"], ensure_ascii=False),
            place["created_at"],
        ),
    )


def _insert_review(conn: Connection, review_id: str, place: Dict[str, Any], user: Dict[str, Any],
                   rating: int, created_at: str, body: str) -> None:
    role = role_service.role_for(conn, user, place["lat"], place["lng"])
    conn.execute(
        "INSERT INTO reviews (id, place_id, user_id, rating, body, author_role, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
        (review_id, place["id"], user["id"], rating, body, role, created_at),
    )


def seed(conn: Connection) -> None:
    users = {r["id"]: dict(r) for r in conn.execute("SELECT * FROM users")}
    _insert_merchants(conn)
    for place in PLACES:
        _insert_place(conn, place)
        for i, (user_id, rating, created_at, body) in enumerate(place["reviews"], start=1):
            _insert_review(conn, f"rev_{place['id'][4:]}_{i}", place, users[user_id], rating, created_at, body)
    for place_id, user_id, rating, created_at, body in EXTRA_REVIEWS:
        row = conn.execute("SELECT id, lat, lng FROM places WHERE id = ?", (place_id,)).fetchone()
        if row is None:
            continue  # the first cast's discover seed did not run: nothing to review
        _insert_review(conn, f"rev_{place_id[4:]}_{user_id[2:]}", dict(row), users[user_id],
                       rating, created_at, body)
