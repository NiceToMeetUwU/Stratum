"""Ten more Funabashi public spots for the second cast (docs/research/areas/funabashi.md §2,
"Second pass, 2026-12-19").

Real public spots within 5 km of JR Funabashi Station: five recommended by the fictional
Ebigawa Chowder Stand (m_funabashi) and five added by Funabashi locals, with reviews by the
cast. As in places.py, no real business gets a review, and new places have no illustration.

Additive on its own: kanto.seed() runs this pack even when the rest of the second cast is
already there, and existing rows are skipped. So `python -m backend.app.seed` adds these places
to a database seeded before this file existed (no --reset), and does nothing after that.
Review roles come from role_service, relative to the place (CLAUDE.md "Roles").
"""
from typing import Any, Dict, List

from ...core.db import Connection
from ...core.seeding import users_by_id
from ...features.discover.seed import insert_place, insert_reviews

# Same shape as places.PLACES: merchant_id or added_by; reviews are (user_id, rating, created_at, body).
PLACES: List[Dict[str, Any]] = [
    # ---- recommended by Ebigawa Chowder Stand (m_funabashi) ----------------------------------
    {
        "id": "plc_funa_honcho", "merchant_id": "m_funabashi", "category": "shop",
        "name": "Honcho-dori, the old post-town street", "lat": 35.69783, "lng": 139.98727,
        "hidden_gem": False, "tags": ["history walk", "old shops", "post town"],
        "created_at": "2026-03-02T00:00:00Z",
        "description": (
            "The main street of old Funabashi-juku, the post town on the road to Narita. A few "
            "long-running family shops hold on between newer buildings, though some closed in 2025. Walk "
            "it in daylight: it links Toshogu, Fudoin and Daijingu on the city's history walk."
        ),
        "reviews": [
            ("u_megan", 4, "2026-03-14T02:00:00Z",
             "My Saturday walk for the old shopfronts. A few more shutters every year, so go while they're "
             "open."),
            ("u_tomas", 4, "2026-05-03T07:15:00Z",
             "Walked it from the bus to the lighthouse shrine. Quiet, old wooden signboards, and a feeling "
             "of the town before the station took over."),
        ],
    },
    {
        "id": "plc_funa_toshogu", "merchant_id": "m_funabashi", "category": "culture",
        "name": "Funabashi Toshogu, the tiny shrine in a side lane", "lat": 35.69887, "lng": 139.98928,
        "hidden_gem": False, "tags": ["shrine", "history", "quiet", "history walk"],
        "created_at": "2026-03-03T00:00:00Z",
        "description": (
            "A doll-sized shrine to Tokugawa Ieyasu at the end of a residential lane, on the site of the "
            "lodge he used for falconry trips around 1614. Locals call it Japan's smallest Toshogu. Five "
            "minutes from the station, and you'll probably have it to yourself. People live right next to "
            "it, so keep your voice down."
        ),
        "reviews": [
            ("u_megan", 5, "2026-03-22T03:00:00Z",
             "Two years around the corner before I found it. My students refused to believe it's a real "
             "Toshogu."),
            ("u_tomas", 4, "2026-05-03T07:32:00Z",
             "One more history-walk sign, one more tiny lane. Blink and you miss it, which is the charm."),
        ],
    },
    {
        "id": "plc_funa_fudoin", "merchant_id": "m_funabashi", "category": "culture",
        "name": "Fudoin's stone Buddha that gets fed rice", "lat": 35.69678, "lng": 139.98702,
        "hidden_gem": False, "tags": ["temple", "history", "festival", "fishing"],
        "created_at": "2026-02-02T00:00:00Z",
        "description": (
            "A small temple off Honcho-dori with a seated stone Buddha put up after a 1746 tsunami. Every "
            "28 February since 1825, people press cooked rice onto its face, in memory of two fishermen's "
            "leaders who died in jail after a fight over fishing rights. Eating the rice is said to keep "
            "you healthy."
        ),
        "reviews": [
            ("u_aoi", 5, "2026-02-28T02:00:00Z",
             "Grandma never misses rice day. The fishermen it remembers fought for the same water we still "
             "farm."),
            ("u_tomas", 4, "2026-05-03T07:25:00Z",
             "Read the board by the Buddha on the way to the lighthouse shrine. A tsunami memorial and "
             "a protest story on one quiet corner."),
        ],
    },
    {
        "id": "plc_funa_keiba", "merchant_id": "m_funabashi", "category": "other",
        "name": "Funabashi Keiba, evening racing by the bay", "lat": 35.68687, "lng": 139.99506,
        "hidden_gem": False, "tags": ["horse racing", "night racing", "family", "summer evenings"],
        "created_at": "2026-03-05T00:00:00Z",
        "description": (
            "The city's own racecourse runs weekday races, with evening meetings in the warm months. Since "
            "the 2025 rebuild there's a lawn and a small mound to watch from, so families come as well as "
            "regulars, with track food and beer. Keisei's Funabashi Keibajo station is next door. Check the "
            "race calendar first."
        ),
        "reviews": [
            ("u_aoi", 4, "2026-07-15T11:00:00Z",
             "Summer night races with my cousins: beer, fried snacks, and everyone shouting at horses they "
             "didn't bet on."),
            ("u_daichi", 4, "2026-08-20T10:30:00Z",
             "Came straight from work for a night meeting. The new lawn is a big upgrade, and nobody minded "
             "that I know nothing about horses."),
        ],
    },
    {
        "id": "plc_funa_yatsurose", "merchant_id": "m_funabashi", "category": "nature",
        "name": "Yatsu Rose Garden", "lat": 35.68121, "lng": 140.00572,
        "hidden_gem": False, "tags": ["roses", "garden", "seasonal", "tidal flat next door"],
        "created_at": "2026-03-06T00:00:00Z",
        "description": (
            "A big city rose garden in Narashino, right next to the Yatsu tidal flat, with about 800 "
            "varieties. Go between mid-May and mid-June, or in October, then walk the bird loop next door. "
            "Entry is cheap, and cheaper off season. Five minutes from Keisei Yatsu; closed Mondays."
        ),
        "reviews": [
            ("u_megan", 5, "2026-05-24T02:00:00Z",
             "Peak week, and the smell hits you at the gate. Did the tidal flat loop after. Perfect "
             "morning."),
            ("u_aoi", 4, "2026-10-25T03:00:00Z",
             "The autumn roses are fewer but calmer. Mum and I come for the quiet, not the photos."),
        ],
    },
    # ---- added by Funabashi locals ---------------------------------------------------------------
    {
        "id": "plc_funa_benten", "added_by": "u_megan", "category": "nature",
        "name": "Tenuma Benten-ike Park", "lat": 35.70501, "lng": 139.98442,
        "created_at": "2026-04-02T03:30:00Z",
        "description": (
            "The nearest green space to JR Funabashi, five minutes from the north exit: a fountain pond, "
            "flower beds, cherry trees and a tiny Benten shrine. Office workers eat lunch on the benches. "
            "In winter the pond is sometimes drained."
        ),
        "reviews": [
            ("u_megan", 4, "2026-04-02T03:30:00Z",
             "My lunch-break spot when the cherries are out. Five minutes from the station, and somehow "
             "quiet."),
            ("u_daichi", 4, "2026-06-06T04:00:00Z",
             "Waited here for a friend instead of in the station crowd. A fountain, a bench, nobody "
             "rushing."),
        ],
    },
    {
        "id": "plc_funa_tobinodai", "added_by": "u_megan", "category": "culture",
        "name": "Tobinodai, the 7,000-year-old village museum", "lat": 35.71081, "lng": 139.97485,
        "created_at": "2025-11-15T02:00:00Z",
        "description": (
            "A small museum on a spot where people lived about 7,000 years ago. It's said to be where some "
            "of the first Jomon fire pits in Japan were found, and there are replica dwellings outside and "
            "weekend craft sessions. Entry is 110 yen. Eight minutes on foot from Shin-Funabashi; closed "
            "Mondays."
        ),
        "reviews": [
            ("u_megan", 5, "2025-11-15T02:00:00Z",
             "Took my Saturday class to a bead-making session. 110 yen, and they still talk about it."),
            ("u_daichi", 4, "2026-01-17T03:00:00Z",
             "Popped in after Gyoda Park. Small, but the houses outside make 7,000 years feel real."),
        ],
    },
    {
        "id": "plc_funa_yatsuhigata", "added_by": "u_aoi", "category": "nature",
        "name": "Yatsu tidal flat", "lat": 35.67543, "lng": 140.00541,
        "created_at": "2025-11-23T01:30:00Z",
        "description": (
            "A protected tidal flat (a Ramsar site) boxed in by housing, where migrating shorebirds rest "
            "within sight of Tokyo. The loop path is flat and quiet, and rangers at the glass-walled nature "
            "centre tell you what's on the mud today. The centre is closed on Mondays. About 20 minutes on "
            "foot from JR Minami-Funabashi."
        ),
        "reviews": [
            ("u_aoi", 5, "2025-11-23T01:30:00Z",
             "The same kind of mud as our nori beds, kept for the birds. Ask the rangers what's in: they "
             "love questions."),
            ("u_megan", 4, "2026-01-11T02:30:00Z",
             "Clear winter morning, borrowed binoculars at the centre. Couldn't name one bird. Loved it."),
        ],
    },
    {
        "id": "plc_funa_higashiyama", "added_by": "u_daichi", "category": "culture",
        "name": "Higashiyama Kaii Memorial Hall", "lat": 35.72314, "lng": 139.94652,
        "created_at": "2026-02-14T04:00:00Z",
        "description": (
            "Ichikawa's small museum for the painter Higashiyama Kaii, in a Western-style house with an "
            "octagonal tower, with his calm blue-green landscapes and a cafe terrace. A good stop after "
            "Hokekyo-ji. Closed Mondays. Fifteen minutes on foot from Keisei Nakayama."
        ),
        "reviews": [
            ("u_daichi", 5, "2026-02-14T04:00:00Z",
             "Fifteen minutes from my flat and I only went this year. Quiet rooms, and those blues are "
             "unreal."),
            ("u_megan", 4, "2026-03-08T05:00:00Z",
             "Hokekyo-ji in the morning, this after. Small enough to see everything without rushing."),
        ],
    },
    {
        "id": "plc_funa_nakayama", "added_by": "u_daichi", "category": "other",
        "name": "Nakayama Racecourse", "lat": 35.72508, "lng": 139.96361,
        "created_at": "2026-03-14T05:00:00Z",
        "description": (
            "The big national racecourse, in Funabashi despite its name. Racing is on meeting weekends, and "
            "the year-end Arima Kinen packs it. Families use the infield playground. Most people come "
            "through the long underground walkway from JR Funabashi-Hoten."
        ),
        "reviews": [
            ("u_daichi", 4, "2026-03-14T05:00:00Z",
             "A normal race day, not a big one: plenty of space, and the infield playground full of kids."),
            ("u_aoi", 4, "2026-04-19T06:00:00Z",
             "Dad takes us once every spring. The walkway from Hoten never ends, but it's a great day "
             "out."),
        ],
    },
]


def seed(conn: Connection) -> None:
    users = users_by_id(conn)
    for place in PLACES:
        insert_place(conn, place, skip_existing=True)  # no photo: like places locals add
        insert_reviews(conn, place, users, skip_existing=True)
