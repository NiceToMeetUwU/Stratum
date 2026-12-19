"""chat feature: demo seed — a lively-looking chat around four demo areas.

Idempotent: skipped when chat_messages already has rows. created_at is relative
to *now* (minutes to hours ago) so the chat looks live right after a fresh seed
(`python -m backend.app.seed --reset`). author_role is snapshotted with role_service, exactly
like a real post (u_mika in Demachiyanagi -> local, u_an in Shimokitazawa ->
local, u_leo in Kyoto -> traveler, ...). insert_messages also seeds the second cast's chat
(backend/app/seed/kanto/chat.py).
"""
import math
from datetime import datetime, timedelta, timezone
from typing import Sequence

from ...core.db import Connection
from ...core.areas import area_label_for, preset_by_id
from ...core.ids import new_id, to_iso
from ...core.seeding import insert_rows, table_is_empty, users_by_id
from ..users import role_service
from . import rooms, service

MESSAGE_COLUMNS = ("id", "user_id", "body", "lat", "lng", "area_label", "author_role", "room_id", "created_at")

# Area centers (ARCHITECTURE §6 presets).
DEMACHI = preset_by_id("kyoto_demachi")
FUSHIMI = preset_by_id("kyoto_fushimi")
SHIMOKITA = preset_by_id("home_shimokita")
ONOMICHI = preset_by_id("onomichi")

# (center, author, metres north, metres east, minutes ago, body)
MESSAGES = [
    # ---- Kyoto · Demachiyanagi ----
    (DEMACHI, "u_leo", 120, -80, 185,
     "Hi! First time in Demachiyanagi. Where are the turtle stepping stones on the Kamo River?"),
    (DEMACHI, "u_mika", 40, 30, 181,
     "Right at the Kamo River delta, just out of Demachiyanagi Station. Walk down the "
     "riverbank and you'll see them. Careful, they get slippery 😆"),
    (DEMACHI, "u_leo", 110, -70, 176, "Found them! So cute, thank you 🙏 arigatou!"),
    (DEMACHI, "u_m_kamo", -50, -80, 140,
     "Today only at Kamo Pour-Over Coffee: Uji matcha latte, and the first 20 cups come "
     "with a homemade cookie ☕"),
    (DEMACHI, "u_an", 300, 150, 95,
     "Any breakfast recommendations around here? Ideally somewhere open before 8"),
    (DEMACHI, "u_mika", 30, 20, 91,
     "The line at Demachi Futaba in the shopping arcade starts around 7:30, and you have "
     "to try their mame daifuku! For breakfast, the bakery across the street opens at 7"),
    (DEMACHI, "u_jay", -400, 600, 64,
     "Is Shimogamo Shrine busy right now? I'd love a walk through Tadasu no Mori"),
    (DEMACHI, "u_mika", 20, 10, 60,
     "It's pretty calm at this hour. On weekday mornings it's mostly locals out for a "
     "walk, and the forest is cool and lovely"),
    (DEMACHI, "u_m_nishijin", -300, -1900, 33,
     "Fresh chestnut yokan at Nishijin Machiya Tea House today. After Shimogamo Shrine, "
     "hop on the bus and come over for a cup of tea 🍵"),
    (DEMACHI, "u_leo", 150, -60, 12,
     "Loads of people picnicking by the Kamo River right now. Any local tips for a "
     "takeout bento?"),
    (DEMACHI, "u_m_kamo", -40, -70, 8,
     "We do sandwiches to go! Add an iced coffee and you're all set for lunch by the river 😊"),
    # ---- Kyoto · Fushimi Inari ----
    (FUSHIMI, "u_an", 50, -120, 230,
     "The Senbon Torii are packed right now… is there a quieter route?"),
    (FUSHIMI, "u_jay", 200, 80, 226,
     "When I was here three years ago I kept climbing up to Yotsutsuji. Past that point "
     "the crowds drop by half"),
    (FUSHIMI, "u_leo", -60, -200, 205, "Anyone know if the summit is worth it? It's getting hot"),
    (FUSHIMI, "u_jay", 210, 90, 200,
     "The view at Yotsutsuji is already worth the climb. There isn't much to see from "
     "the summit, honestly. Just bring water"),
    (FUSHIMI, "u_an", 30, -150, 120, "Does anyone know a good place for inari sushi?"),
    (FUSHIMI, "u_jay", -150, -300, 116,
     "The old shop on the approach does a sweet-style inari sushi. I had it once three "
     "years ago and still think about it. Takeout is quicker"),
    (FUSHIMI, "u_leo", -80, -250, 70,
     "The fox-shaped ema plaques are adorable. What is everyone writing on theirs?"),
    (FUSHIMI, "u_an", 40, -140, 66,
     "I drew a fox face, haha. Someone next to me turned theirs into Pikachu"),
    (FUSHIMI, "u_jay", 180, 60, 25,
     "Just came down the mountain. The JR Inari platform is jammed right now, so walk "
     "over to Keihan Fushimi-Inari Station instead"),
    # ---- Tokyo · Shimokitazawa ----
    (SHIMOKITA, "u_leo", 150, 200, 300,
     "Spending the weekend vintage shopping in Shimokitazawa. Any shops you'd recommend?"),
    (SHIMOKITA, "u_an", 60, -40, 296,
     "The little shops along Ichibangai are cheaper, and the big chains by the South "
     "Exit have more choice. Depends on your style!"),
    (SHIMOKITA, "u_m_shimokita", -60, 50, 240,
     "20% off all vinyl at Shimokita Vintage & Vinyl today! A fresh batch of 80s Japanese "
     "city pop just came in 💿"),
    (SHIMOKITA, "u_mika", 250, 100, 180,
     "First time on this side of Tokyo. Is the wait long at the famous curry places?"),
    (SHIMOKITA, "u_an", 20, -30, 175,
     "On weekdays at lunch it's about 20 minutes. After 2 pm you barely have to wait"),
    (SHIMOKITA, "u_jay", -200, 300, 110, "Is there a market on at Shimokita Senrogai right now?"),
    (SHIMOKITA, "u_an", 30, -20, 104,
     "Yes! There's one every weekend. Today it's handmade crafts and old books, right "
     "next to reload"),
    (SHIMOKITA, "u_mika", 240, 110, 47,
     "It just started raining. Anywhere I can shelter and browse at the same time?"),
    (SHIMOKITA, "u_m_shimokita", -70, 40, 43,
     "Come wait out the rain at our shop and listen to some records. The basement is "
     "nice and quiet ☔"),
    (SHIMOKITA, "u_an", 10, -10, 6,
     "Tonight the little bars around Honda Theater have live jazz. Worth a look if "
     "you're visiting 🎷"),
    # ---- Onomichi ----
    (ONOMICHI, "u_jay", -120, 80, 260, "Where should I start walking Cat Alley in Onomichi?"),
    (ONOMICHI, "u_m_onomichi", 30, -40, 255,
     "Easiest is to take the ropeway up to Senkoji and walk down. You'll pass our "
     "bookshop on the way, and the cat is sunbathing by the door today 🐈"),
    (ONOMICHI, "u_leo", -300, -150, 190, "Rented a bike for Shimanami Kaido tomorrow, any tips?"),
    (ONOMICHI, "u_m_onomichi", 40, -30, 184,
     "Set off early while it's cool. The ferry to Mukaishima takes your bike for about "
     "100 yen, so bring some coins!"),
    (ONOMICHI, "u_mika", -250, 200, 130,
     "Any Onomichi ramen places you'd recommend? I'd rather not queue too long"),
    (ONOMICHI, "u_jay", -110, 90, 126,
     "I went to the one next to the station yesterday. Lovely rich pork-fat broth, and "
     "no line on a weekday before 11"),
    (ONOMICHI, "u_an", 100, 50, 75, "What time is the sunset best from Senkoji?"),
    (ONOMICHI, "u_m_onomichi", 30, -35, 70,
     "This time of year, around 5. If the observation deck is crowded, wander along the "
     "Path of Literature next to it. The view is just as beautiful"),
    (ONOMICHI, "u_m_onomichi", 35, -40, 20,
     "Used book market at Onomichi Slope Books today: out-of-print paperbacks, 100 yen "
     "each 📚"),
]


def _offset(lat: float, lng: float, north_m: float, east_m: float):
    """Shift a point by metres north / east (small distances)."""
    dlat = north_m / 111320.0
    dlng = east_m / (111320.0 * math.cos(math.radians(lat)))
    return round(lat + dlat, 6), round(lng + dlng, 6)


def insert_messages(conn: Connection, messages: Sequence[tuple]) -> None:
    """Messages given as (center, author, metres north, metres east, minutes ago, body),
    timed relative to now."""
    users = users_by_id(conn)
    now = datetime.now(timezone.utc)
    rows = []
    for center, user_id, north_m, east_m, minutes_ago, body in messages:
        user = users.get(user_id)
        if user is None:
            continue  # users seed missing (should not happen)
        lat, lng = _offset(center["lat"], center["lng"], north_m, east_m)
        rows.append((
            new_id("msg"), user_id, body, lat, lng, area_label_for(lat, lng),
            role_service.role_for(conn, user, lat, lng),
            rooms.room_id_for(*service.coarse_position(lat, lng)),
            to_iso(now - timedelta(minutes=minutes_ago)),
        ))
    insert_rows(conn, "chat_messages", MESSAGE_COLUMNS, rows)


def seed(conn: Connection) -> None:
    if not table_is_empty(conn, "chat_messages"):
        return  # already seeded
    insert_messages(conn, MESSAGES)
