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
     "First time in Demachiyanagi! Where are the turtle stepping stones?"),
    (DEMACHI, "u_mika", 40, 30, 181,
     "Right at the delta, just out of the station. Walk down the bank and you'll see them. Careful, "
     "they're slippery 😆"),
    (DEMACHI, "u_leo", 110, -70, 176, "Found them! So cute, arigatou 🙏"),
    (DEMACHI, "u_m_kamo", -50, -80, 140,
     "Today only: Uji matcha latte, and the first 20 cups come with a homemade cookie ☕"),
    (DEMACHI, "u_an", 300, 150, 95,
     "Breakfast around here? Somewhere open before 8 ideally"),
    (DEMACHI, "u_mika", 30, 20, 91,
     "Demachi Futaba in the arcade gets a line from about 7:30, get the mame daifuku! For actual "
     "breakfast, the bakery across the street opens at 7"),
    (DEMACHI, "u_jay", -400, 600, 64,
     "Is Shimogamo Shrine busy right now? Want a walk through Tadasu no Mori"),
    (DEMACHI, "u_mika", 20, 10, 60,
     "Pretty calm at this hour. Weekday mornings it's mostly locals out walking, and the forest is lovely "
     "and cool"),
    (DEMACHI, "u_m_nishijin", -300, -1900, 33,
     "Fresh chestnut yokan today 🍵 After Shimogamo, hop on the bus and come over for tea"),
    (DEMACHI, "u_leo", 150, -60, 12,
     "Everyone's picnicking by the river. Where do locals get takeout bento?"),
    (DEMACHI, "u_m_kamo", -40, -70, 8,
     "We do sandwiches to go! Add an iced coffee and lunch by the river is sorted 😊"),
    # ---- Kyoto · Fushimi Inari ----
    (FUSHIMI, "u_an", 50, -120, 230,
     "Senbon Torii is packed right now… is there a quieter way up?"),
    (FUSHIMI, "u_jay", 200, 80, 226,
     "When I was here three years ago I kept going up to Yotsutsuji. The crowds drop by half after that"),
    (FUSHIMI, "u_leo", -60, -200, 205, "Is the summit worth it? It's getting hot"),
    (FUSHIMI, "u_jay", 210, 90, 200,
     "The view at Yotsutsuji is the payoff. Honestly not much to see at the summit. Bring water"),
    (FUSHIMI, "u_an", 30, -150, 120, "Anyone know a good place for inari sushi?"),
    (FUSHIMI, "u_jay", -150, -300, 116,
     "The old shop on the approach does a sweet one. Had it once three years ago and still think about it. "
     "Takeout is quicker"),
    (FUSHIMI, "u_leo", -80, -250, 70,
     "The fox-shaped ema are adorable. What's everyone writing on theirs?"),
    (FUSHIMI, "u_an", 40, -140, 66,
     "I drew a fox face haha. The person next to me turned theirs into Pikachu"),
    (FUSHIMI, "u_jay", 180, 60, 25,
     "Just came down. JR Inari platform is jammed, walk over to Keihan Fushimi-Inari instead"),
    # ---- Tokyo · Shimokitazawa ----
    (SHIMOKITA, "u_leo", 150, 200, 300,
     "Vintage shopping in Shimokita this weekend. Any shops you'd recommend?"),
    (SHIMOKITA, "u_an", 60, -40, 296,
     "The little shops on Ichibangai are cheaper, the big ones by the South Exit have more choice. Depends "
     "on your style!"),
    (SHIMOKITA, "u_m_shimokita", -60, 50, 240,
     "20% off all vinyl today! A fresh batch of 80s Japanese city pop just came in 💿"),
    (SHIMOKITA, "u_mika", 250, 100, 180,
     "First time on this side of Tokyo. Are the waits long at the famous curry places?"),
    (SHIMOKITA, "u_an", 20, -30, 175,
     "About 20 min at weekday lunch. After 2 you barely wait"),
    (SHIMOKITA, "u_jay", -200, 300, 110, "Is the Senrogai market on right now?"),
    (SHIMOKITA, "u_an", 30, -20, 104,
     "Yep, every weekend! Handmade stuff and old books today, right next to reload"),
    (SHIMOKITA, "u_mika", 240, 110, 47,
     "It just started raining. Anywhere to hide and browse at the same time?"),
    (SHIMOKITA, "u_m_shimokita", -70, 40, 43,
     "Come wait out the rain with us and listen to some records. The basement's nice and quiet ☔"),
    (SHIMOKITA, "u_an", 10, -10, 6,
     "Live jazz in the little bars around Honda Theater tonight. Worth it if you're visiting 🎷"),
    # ---- Onomichi ----
    (ONOMICHI, "u_jay", -120, 80, 260, "Where do I start Cat Alley?"),
    (ONOMICHI, "u_m_onomichi", 30, -40, 255,
     "Easiest: ropeway up to Senkoji, then walk down. You'll pass our shop, and the cat's sunbathing by "
     "the door today 🐈"),
    (ONOMICHI, "u_leo", -300, -150, 190, "Rented a bike for the Shimanami Kaido tomorrow, any tips?"),
    (ONOMICHI, "u_m_onomichi", 40, -30, 184,
     "Leave early while it's cool. The Mukaishima ferry takes bikes for about 100 yen, so bring coins!"),
    (ONOMICHI, "u_mika", -250, 200, 130,
     "Onomichi ramen without a huge queue?"),
    (ONOMICHI, "u_jay", -110, 90, 126,
     "Went to the one by the station yesterday. Rich pork-fat broth, no line on a weekday before 11"),
    (ONOMICHI, "u_an", 100, 50, 75, "What time's the sunset best from Senkoji?"),
    (ONOMICHI, "u_m_onomichi", 30, -35, 70,
     "Around 5 this time of year. If the deck is crowded, walk the Path of Literature next to it. Same "
     "view"),
    (ONOMICHI, "u_m_onomichi", 35, -40, 20,
     "Used book market today: out-of-print paperbacks, 100 yen each 📚"),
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
