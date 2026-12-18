"""Second demo cast: footprint imports (everyday walks at home + trips around Japan).

Role math (config.HOME_RADIUS_M / FREQUENT_*): everyone is a local within 5 km of home.
Trips last at most 3 days and Sam visits each home area on at most 2 days, so nobody
becomes a 'frequent' local away from home (that needs 4 days within 1.5 km).
Stations, streets, parks, shrines and temples are real; the shops are the fictional
merchants from places.py, and homes are only described, never named.
"""
import random
from datetime import date

from ...core.db import Connection
from ...features.footprints import service
from ...features.footprints.routes import day_points

# ---- Ookayama + Senzoku-ike ----------------------------------------------------------
OOKAYAMA = {
    "ook_st": ("Ookayama Station", 35.6074, 139.6857),
    "tomas_home": ("A 1K flat in Kita-senzoku", 35.6105, 139.6878),
    "gate": ("Science Tokyo main gate", 35.6066, 139.6852),
    "sakura": ("Main Building cherry walk", 35.6045, 139.6843),
    "library": ("Science Tokyo Library", 35.6063, 139.6840),
    "lab": ("A materials lab on the west campus", 35.6040, 139.6815),
    "bridge": ("Fuji-view footbridge on campus", 35.6071, 139.6834),
    "kitaguchi": ("Ookayama Kitaguchi Shotengai", 35.6091, 139.6852),
    "bakery": ("Hillside Sourdough", 35.6098, 139.6858),
    "benzaiten": ("Shimizukubo Benzaiten", 35.6115, 139.6869),
    "ikezuki": ("Ikezuki Bridge, Senzoku-ike", 35.6017, 139.6894),
    "boardwalk": ("Senzoku-ike east boardwalk", 35.6020, 139.6915),
    "katsu": ("Katsu Kaishu Memorial Museum", 35.6021, 139.6923),
    "benten": ("Senzoku-ike Benzaiten", 35.6027, 139.6902),
    "myofukuji": ("Myofukuji and the Kesakake Pine", 35.6011, 139.6920),
    "senzoku_st": ("Senzokuike Station", 35.6005, 139.6911),
    "haru_home": ("Home, two streets from the pond", 35.6035, 139.6935),
    "hachiman": ("Senzoku Hachiman Shrine", 35.6021, 139.6890),
}
# Station -> pond along the Sakura Promenade side streets.
OOK_TO_POND = [(35.6060, 139.6870), (35.6040, 139.6885)]

OOKAYAMA_PLANS = {
    # Tomás: lab day, dinner on the shotengai.
    "tomas_lab": [("tomas_home", 20), ("walk", 8, [(35.6090, 139.6866)]), ("ook_st", 3), ("walk", 4, None),
                  ("gate", 2), ("walk", 6, None), ("lab", 420), ("walk", 6, None), ("library", 90),
                  ("walk", 8, None), ("kitaguchi", 50), ("walk", 4, None), ("tomas_home", 10)],
    # Tomás: Saturday bakery, waterfall shrine, pond.
    "tomas_weekend": [("tomas_home", 10), ("walk", 6, None), ("bakery", 20), ("walk", 5, None),
                      ("benzaiten", 20), ("walk", 25, [(35.6080, 139.6890), (35.6045, 139.6895)]),
                      ("ikezuki", 30), ("walk", 10, None), ("boardwalk", 40),
                      ("walk", 25, [(35.6045, 139.6895), (35.6080, 139.6885)]), ("tomas_home", 5)],
    # Tomás: cold morning, Fuji from the footbridge.
    "tomas_fuji": [("tomas_home", 5), ("walk", 10, [(35.6090, 139.6866)]), ("bridge", 25),
                   ("walk", 6, None), ("lab", 300), ("walk", 8, None), ("tomas_home", 5)],
    # Haru: the morning loop.
    "haru_loop": [("haru_home", 5), ("walk", 6, None), ("boardwalk", 20), ("walk", 6, None), ("katsu", 10),
                  ("walk", 5, None), ("benten", 15), ("walk", 6, None), ("ikezuki", 20), ("walk", 5, None),
                  ("hachiman", 10), ("walk", 8, None), ("myofukuji", 15), ("walk", 8, None), ("haru_home", 5)],
    # Haru: loop plus shopping in Ookayama.
    "haru_shops": [("haru_home", 5), ("walk", 8, None), ("ikezuki", 15), ("walk", 20, list(reversed(OOK_TO_POND))),
                   ("ook_st", 5), ("walk", 5, None), ("kitaguchi", 60), ("walk", 5, None), ("bakery", 15),
                   ("walk", 25, OOK_TO_POND), ("haru_home", 5)],
}
TOMAS_DAYS = [
    (2025, 10, 18, "tomas_weekend", "09:30"), (2025, 11, 6, "tomas_lab", "09:00"),
    (2026, 1, 9, "tomas_fuji", "07:40"), (2026, 2, 19, "tomas_lab", "09:30"),
    (2026, 3, 14, "tomas_weekend", "09:00"), (2026, 4, 2, "tomas_lab", "09:00"),
    (2026, 4, 5, "tomas_weekend", "13:00"), (2026, 6, 20, "tomas_weekend", "10:00"),
    (2026, 10, 3, "tomas_lab", "09:15"), (2026, 12, 5, "tomas_fuji", "07:30"),
]
HARU_DAYS = [
    (2025, 5, 18, "haru_loop", "06:00"), (2025, 6, 2, "haru_loop", "05:45"),
    (2025, 7, 27, "haru_shops", "17:00"), (2025, 8, 4, "haru_loop", "05:30"),
    (2025, 9, 21, "haru_loop", "06:15"), (2025, 11, 16, "haru_loop", "06:30"),
    (2025, 12, 20, "haru_shops", "14:30"), (2026, 3, 30, "haru_loop", "06:00"),
    (2026, 5, 21, "haru_loop", "05:45"), (2026, 11, 22, "haru_loop", "06:30"),
]

# ---- Jiyugaoka + Okusawa + Kuhonbutsu -------------------------------------------------
JIYUGAOKA = {
    "jiyu_st": ("Jiyugaoka Station", 35.6078, 139.6685),
    "greenway": ("Kuhonbutsu River greenway", 35.6072, 139.6700),
    "greenway_west": ("Greenway, west of the Oimachi Line", 35.6080, 139.6650),
    "hikari": ("Hikari-gai arcade", 35.6093, 139.6697),
    "kenji_home": ("Home above the family shop", 35.6098, 139.6702),
    "sunset": ("Sunset Alley", 35.6093, 139.6691),
    "atelier": ("Sunset Lane Chestnut Atelier", 35.6095, 139.6688),
    "kumano": ("Kumano Shrine", 35.6106, 139.6689),
    "lavita": ("La Vita", 35.6108, 139.6682),
    "okusawa_shrine": ("Okusawa Shrine", 35.6054, 139.6713),
    "yui_home": ("Home in Okusawa", 35.6046, 139.6700),
    "nekojarashi": ("Nekojarashi Park", 35.6098, 139.6595),
    "kuhonbutsu": ("Kuhonbutsu Joshinji", 35.6081, 139.6610),
    "kuhonbutsu_st": ("Kuhonbutsu Station", 35.6054, 139.6612),
    "tomoe": ("Tomoe Gakuen memorial stone", 35.6077, 139.6666),
}
JIYUGAOKA_PLANS = {
    "yui_greenway": [("yui_home", 10), ("walk", 6, None), ("okusawa_shrine", 10), ("walk", 8, None),
                     ("greenway", 30), ("walk", 12, None), ("greenway_west", 10), ("walk", 10, None),
                     ("nekojarashi", 70), ("walk", 20, [(35.6075, 139.6640), (35.6060, 139.6680)]), ("yui_home", 5)],
    "yui_temple": [("yui_home", 10), ("walk", 20, [(35.6060, 139.6680), (35.6075, 139.6640)]), ("kuhonbutsu", 75),
                   ("walk", 8, None), ("nekojarashi", 40), ("walk", 20, [(35.6075, 139.6640), (35.6060, 139.6680)]),
                   ("yui_home", 5)],
    "kenji_shop": [("kenji_home", 30), ("walk", 2, None), ("hikari", 360), ("walk", 4, None), ("kumano", 15),
                   ("walk", 4, None), ("kenji_home", 5)],
    "kenji_evening": [("hikari", 240), ("walk", 3, None), ("sunset", 20), ("walk", 2, None), ("atelier", 15),
                      ("walk", 4, None), ("lavita", 10), ("walk", 6, None), ("jiyu_st", 5), ("walk", 6, None),
                      ("kenji_home", 5)],
    "kenji_park": [("kenji_home", 10), ("walk", 4, None), ("hikari", 180),
                   ("walk", 25, [(35.6075, 139.6640)]), ("nekojarashi", 60),
                   ("walk", 25, [(35.6075, 139.6640)]), ("kenji_home", 5)],
    "kenji_matsuri": [("kenji_home", 20), ("walk", 4, None), ("jiyu_st", 180), ("walk", 6, None),
                      ("greenway", 60), ("walk", 6, None), ("kumano", 30), ("walk", 4, None), ("kenji_home", 5)],
}
YUI_DAYS = [
    (2025, 12, 2, "yui_temple", "10:00"), (2026, 3, 3, "yui_greenway", "09:00"),
    (2026, 4, 1, "yui_greenway", "08:50"), (2026, 5, 17, "yui_greenway", "10:30"),
    (2026, 9, 12, "yui_greenway", "09:30"), (2026, 12, 5, "yui_temple", "10:00"),
]
KENJI_DAYS = [
    (2025, 9, 7, "kenji_matsuri", "09:00"), (2025, 10, 4, "kenji_evening", "12:30"),
    (2026, 1, 17, "kenji_shop", "08:00"), (2026, 6, 1, "kenji_park", "11:00"),
    (2026, 10, 11, "kenji_matsuri", "11:00"), (2026, 10, 12, "kenji_shop", "08:00"),
]

# ---- Funabashi -------------------------------------------------------------------------
FUNABASHI = {
    "funa_st": ("Funabashi Station", 35.7013, 139.9854),
    "keisei_st": ("Keisei Funabashi Station", 35.6995, 139.9861),
    "megan_home": ("Flat between JR and Keisei", 35.6995, 139.9880),
    "nakadori": ("Naka-dori alley bars", 35.6990, 139.9873),
    "chowder": ("Ebigawa Chowder Stand", 35.6975, 139.9895),
    "ebi_bridge": ("Ebigawa Bridge (where the name comes from)", 35.6970, 139.9904),
    "daijingu": ("Funabashi Daijingu and the Tōmyōdai", 35.6962, 139.9930),
    "ebi_road": ("Ebigawa jogging road", 35.7084, 139.9980),
    "market": ("Funabashi wholesale market", 35.7055, 139.9953),
    "port": ("Funabashi fishing port", 35.6889, 139.9830),
    "aoi_home": ("Home near the port", 35.6935, 139.9845),
    "shinsui": ("Funabashi Port Shinsui Park", 35.6877, 139.9872),
    "sanbanze": ("Sanbanze tidal flat", 35.6727, 139.9666),
    "gyoda": ("Gyoda Park (the circle)", 35.7200, 139.9711),
    "nishi_st": ("Nishi-Funabashi Station", 35.7075, 139.9590),
    "daichi_home": ("Home north of Nishi-Funabashi", 35.7100, 139.9560),
    "kinrin": ("Nishi-Funabashi Kinrin Park", 35.7049, 139.9656),
    "hokekyoji": ("Nakayama Hokekyo-ji", 35.7203, 139.9482),
    "racecourse": ("Funabashi Racecourse", 35.6899, 139.9980),
}
SOBU_NISHI_FUNA = [(35.7060, 139.9680), (35.7035, 139.9770)]   # JR Sobu, Nishi-Funabashi -> Funabashi
TO_SANBANZE = [(35.6960, 139.9820), (35.6860, 139.9760), (35.6780, 139.9700)]  # Keisei bus, roughly
FUNABASHI_PLANS = {
    "megan_town": [("megan_home", 20), ("walk", 4, None), ("chowder", 30), ("walk", 3, None), ("ebi_bridge", 10),
                   ("walk", 6, None), ("daijingu", 30), ("walk", 25, [(35.7000, 139.9940)]), ("ebi_road", 30),
                   ("walk", 25, [(35.7030, 139.9900)]), ("funa_st", 5), ("walk", 5, None), ("nakadori", 90),
                   ("walk", 4, None), ("megan_home", 5)],
    "megan_gyoda": [("megan_home", 10), ("walk", 5, None), ("funa_st", 5), ("bus", 20, [(35.7100, 139.9800)]),
                    ("gyoda", 60), ("bus", 20, [(35.7100, 139.9800)]), ("funa_st", 5), ("walk", 5, None),
                    ("megan_home", 5)],
    "aoi_port": [("aoi_home", 10), ("walk", 8, None), ("port", 240), ("walk", 10, None), ("shinsui", 20),
                 ("walk", 15, [(35.6920, 139.9870)]), ("aoi_home", 5)],
    "aoi_town": [("aoi_home", 10), ("walk", 15, [(35.6950, 139.9880)]), ("daijingu", 60), ("walk", 6, None),
                 ("ebi_bridge", 5), ("walk", 20, [(35.7020, 139.9930)]), ("market", 60),
                 ("walk", 25, [(35.7000, 139.9890)]), ("aoi_home", 5)],
    "daichi_weekend": [("daichi_home", 10), ("walk", 8, None), ("nishi_st", 5), ("walk", 12, None), ("kinrin", 40),
                       ("walk", 25, [(35.7100, 139.9560)]), ("daichi_home", 30), ("walk", 30, [(35.7160, 139.9500)]),
                       ("hokekyoji", 60), ("walk", 30, [(35.7160, 139.9500)]), ("daichi_home", 5)],
    "daichi_market": [("daichi_home", 5), ("walk", 8, None), ("nishi_st", 3), ("train", 4, SOBU_NISHI_FUNA),
                      ("funa_st", 3), ("walk", 20, [(35.7040, 139.9920)]), ("market", 60),
                      ("walk", 15, [(35.7010, 139.9915)]), ("ebi_bridge", 10), ("walk", 12, None), ("funa_st", 3),
                      ("train", 4, list(reversed(SOBU_NISHI_FUNA))), ("nishi_st", 3), ("walk", 8, None),
                      ("daichi_home", 5)],
    "daichi_gyoda": [("daichi_home", 5), ("walk", 35, [(35.7150, 139.9640)]), ("gyoda", 50),
                     ("walk", 35, [(35.7150, 139.9640)]), ("daichi_home", 5)],
}
MEGAN_DAYS = [
    (2025, 10, 20, "megan_town", "10:00"), (2026, 1, 12, "megan_town", "15:00"),
    (2026, 2, 8, "megan_gyoda", "11:00"), (2026, 3, 21, "megan_town", "11:30"),
    (2026, 7, 4, "megan_town", "16:00"),
]
AOI_DAYS = [
    (2025, 12, 15, "aoi_port", "05:20"), (2026, 1, 12, "aoi_town", "17:30"),
    (2026, 1, 25, "aoi_port", "05:30"), (2026, 6, 15, "aoi_town", "07:00"),
    (2026, 11, 29, "aoi_port", "05:40"),
]
DAICHI_DAYS = [
    (2025, 11, 9, "daichi_market", "07:30"), (2026, 2, 1, "daichi_weekend", "09:00"),
    (2026, 3, 29, "daichi_market", "08:00"), (2026, 8, 15, "daichi_gyoda", "08:30"),
    (2026, 11, 14, "daichi_weekend", "09:30"),
]

# ---- Cross-visits inside the cast ------------------------------------------------------
# Tomás digs clams with Megan (2026-05-03); Megan visits Ookayama (2026-05-09) and the
# Megami Matsuri in Jiyugaoka (2026-10-11); Kenji bikes over for the campus cherries (2026-04-04).
VISITS = {**OOKAYAMA, **JIYUGAOKA, **FUNABASHI}
VISIT_PLANS = {
    "tomas_clams": [("keisei_st", 10), ("bus", 25, TO_SANBANZE), ("sanbanze", 150),
                    ("bus", 25, list(reversed(TO_SANBANZE))), ("keisei_st", 5), ("walk", 8, None),
                    ("daijingu", 25), ("walk", 6, None), ("chowder", 40), ("walk", 6, None), ("funa_st", 5)],
    "megan_ookayama": [("ook_st", 5), ("walk", 4, None), ("gate", 5), ("walk", 6, None), ("sakura", 20),
                       ("walk", 6, None), ("kitaguchi", 60), ("walk", 6, None), ("benzaiten", 20),
                       ("walk", 25, [(35.6080, 139.6890), (35.6045, 139.6895)]), ("boardwalk", 50),
                       ("walk", 8, None), ("senzoku_st", 5)],
    "megan_matsuri": [("jiyu_st", 60), ("walk", 5, None), ("greenway", 50), ("walk", 6, None), ("sunset", 40),
                      ("walk", 2, None), ("atelier", 20), ("walk", 6, None), ("jiyu_st", 5)],
    "kenji_sakura": [("kenji_home", 5), ("walk", 25, [(35.6085, 139.6740), (35.6066, 139.6790)]), ("sakura", 60),
                     ("walk", 6, None), ("benzaiten", 20), ("walk", 25, [(35.6066, 139.6790), (35.6085, 139.6740)]),
                     ("kenji_home", 5)],
}
MEGAN_TOKYO_DAYS = [(2026, 5, 9, "megan_ookayama", "12:30"), (2026, 10, 11, "megan_matsuri", "13:00")]

# Sam: one day in each home area of the cast (so a traveler in all three).
SAM_PLANS = {
    "ookayama": [("ook_st", 5), ("walk", 5, None), ("sakura", 50), ("walk", 8, None), ("benzaiten", 20),
                 ("walk", 25, [(35.6080, 139.6890), (35.6045, 139.6895)]), ("ikezuki", 30), ("walk", 6, None),
                 ("myofukuji", 25), ("walk", 6, None), ("boardwalk", 50), ("walk", 6, None), ("senzoku_st", 5)],
    "jiyugaoka": [("jiyu_st", 5), ("walk", 4, None), ("greenway", 15), ("walk", 12, None), ("nekojarashi", 15),
                  ("walk", 6, None), ("kuhonbutsu", 70), ("walk", 4, None), ("kuhonbutsu_st", 5),
                  ("walk", 20, [(35.6075, 139.6640)]), ("sunset", 40), ("walk", 2, None), ("atelier", 25),
                  ("walk", 6, None), ("jiyu_st", 5)],
    "funabashi": [("funa_st", 5), ("walk", 20, [(35.7040, 139.9920)]), ("market", 60),
                  ("walk", 15, [(35.7010, 139.9915)]), ("ebi_bridge", 10), ("walk", 6, None), ("daijingu", 30),
                  ("walk", 6, None), ("chowder", 40), ("walk", 8, None), ("funa_st", 5)],
}
SAM_DAYS = [(2025, 4, 5, "ookayama", "10:00"), (2025, 12, 6, "jiyugaoka", "10:30"),
            (2026, 4, 29, "funabashi", "07:40")]

# ---- Trips around Japan ------------------------------------------------------------
KYOTO = {
    "kyoto_st": ("Kyoto Station", 34.9858, 135.7588),
    "inari_st": ("JR Inari Station", 34.9671, 135.7707),
    "senbon": ("Senbon Torii", 34.9676, 135.7745),
    "okusha": ("Okusha and the omokaru-ishi stones", 34.9666, 135.7757),
    "yotsutsuji": ("Yotsutsuji lookout", 34.9649, 135.7822),
    "backtrail": ("Inari's back trail by Tanaka Shrine", 34.9708, 135.7832),
    "tofukuji": ("Tofukuji, Tsutenkyo bridge", 34.9768, 135.7740),
    "demachi_st": ("Demachiyanagi Station", 35.0307, 135.7732),
    "masugata": ("Demachi Masugata Shopping Street", 35.0302, 135.7688),
    "delta": ("Kamo River delta", 35.0297, 135.7720),
    "asagiri": ("Asagiri Bakery", 35.0328, 135.7752),
    "kitano": ("Kitano Tenmangu (Tenjin-san market)", 35.0312, 135.7351),
    "kamishichiken": ("Kamishichiken", 35.0283, 135.7408),
    "orimono": ("Nishijin Textile Center", 35.0306, 135.7506),
}
TO_INARI = [(34.9800, 135.7620), (34.9720, 135.7680)]          # JR Nara line, roughly
IMADEGAWA = [(35.0298, 135.7650), (35.0300, 135.7590), (35.0302, 135.7530)]
KYOTO_PLANS = {
    "tomas_inari": [("kyoto_st", 15), ("train", 6, TO_INARI), ("inari_st", 5), ("walk", 6, None), ("senbon", 30),
                    ("walk", 15, None), ("okusha", 15), ("walk", 45, [(34.9655, 135.7790)]), ("yotsutsuji", 40),
                    ("walk", 50, [(34.9690, 135.7840)]), ("backtrail", 20),
                    ("walk", 35, [(34.9720, 135.7780)]), ("inari_st", 5), ("train", 6, list(reversed(TO_INARI))),
                    ("kyoto_st", 10)],
    "tomas_tofukuji": [("kyoto_st", 10), ("train", 5, [(34.9810, 135.7660)]), ("tofukuji", 120),
                       ("walk", 25, [(34.9720, 135.7720)]), ("inari_st", 10), ("train", 6, list(reversed(TO_INARI))),
                       ("kyoto_st", 10)],
    "kenji_demachi": [("kyoto_st", 10), ("bus", 35, [(35.0037, 135.7597), (35.0295, 135.7595)]),
                      ("demachi_st", 5), ("walk", 6, None), ("masugata", 90), ("walk", 6, None), ("delta", 30),
                      ("walk", 8, None), ("asagiri", 20), ("walk", 10, None), ("demachi_st", 5)],
    "kenji_tenjin": [("masugata", 10), ("bus", 25, IMADEGAWA), ("orimono", 40), ("walk", 20, None),
                     ("kitano", 150), ("walk", 8, None), ("kamishichiken", 40),
                     ("bus", 40, [(35.0100, 135.7500), (34.9950, 135.7590)]), ("kyoto_st", 10)],
}
ONOMICHI = {
    "onomichi_st": ("Onomichi Station", 34.4040, 133.1950),
    "ferry": ("Mukaishima ferry pier", 34.4078, 133.1995),
    "mukaishima": ("Mukaishima harbour", 34.4000, 133.2010),
    "senkoji": ("Senkoji slope", 34.4103, 133.2018),
    "neko": ("Neko no Hosomichi (Cat Alley)", 34.4097, 133.2032),
    "nami": ("Rice-ball stand halfway up the slope", 34.4086, 133.2058),
    "innoshima": ("Innoshima Bridge viewpoint", 34.3420, 133.1860),
}
ONOMICHI_PLANS = {
    "megan_bike": [("onomichi_st", 15), ("walk", 8, None), ("ferry", 15), ("ferry", 5, None), ("mukaishima", 10),
                   ("bike", 90, [(34.3800, 133.1950), (34.3600, 133.1900)]), ("innoshima", 40),
                   ("bike", 90, [(34.3600, 133.1900), (34.3800, 133.1950)]), ("mukaishima", 5),
                   ("ferry", 5, None), ("ferry", 5), ("walk", 10, None), ("onomichi_st", 5)],
    "megan_slope": [("onomichi_st", 10), ("walk", 15, [(34.4070, 133.1990)]), ("senkoji", 40), ("walk", 10, None),
                    ("neko", 40), ("walk", 8, None), ("nami", 25), ("walk", 20, [(34.4060, 133.2000)]),
                    ("onomichi_st", 10)],
}
KAMAKURA = {
    "kamakura_st": ("Kamakura Station", 35.3190, 139.5506),
    "komachi": ("Komachi-dori", 35.3206, 139.5520),
    "hachimangu": ("Tsurugaoka Hachimangu", 35.3260, 139.5563),
    "hase_st": ("Hase Station", 35.3117, 139.5355),
    "hasedera": ("Hasedera hydrangea path", 35.3124, 139.5331),
    "daibutsu": ("Great Buddha of Kamakura", 35.3167, 139.5358),
    "yuigahama": ("Yuigahama beach", 35.3110, 139.5420),
}
ENODEN = [(35.3170, 139.5470), (35.3140, 139.5400)]
KAMAKURA_PLANS = {
    "yui_kamakura": [("kamakura_st", 10), ("walk", 12, None), ("komachi", 40), ("walk", 10, None),
                     ("hachimangu", 50), ("walk", 20, [(35.3220, 139.5530)]), ("kamakura_st", 10),
                     ("train", 8, ENODEN), ("hase_st", 5), ("walk", 6, None), ("hasedera", 90), ("walk", 10, None),
                     ("daibutsu", 30), ("walk", 15, [(35.3125, 139.5380)]), ("yuigahama", 70),
                     ("walk", 12, None), ("hase_st", 5)],
}
HAKONE = {
    "yumoto": ("Hakone-Yumoto Station", 35.2328, 139.1067),
    "gora": ("Gora", 35.2501, 139.0469),
    "owakudani": ("Owakudani", 35.2440, 139.0198),
    "togendai": ("Togendai port, Lake Ashi", 35.2390, 139.0230),
    "hakone_machi": ("Hakone-machi port", 35.1968, 139.0255),
    "torii": ("Hakone Shrine's lakeside torii", 35.2047, 139.0254),
    "cedars": ("Old Tokaido cedar avenue", 35.1990, 139.0280),
    "ryokan": ("A small ryokan above the lake", 35.2080, 139.0300),
}
HAKONE_PLANS = {
    "daichi_up": [("yumoto", 15), ("train", 40, [(35.2380, 139.0800), (35.2450, 139.0600)]), ("gora", 30),
                  ("cable", 30, [(35.2480, 139.0350)]), ("owakudani", 60), ("cable", 15, None), ("togendai", 15),
                  ("boat", 40, [(35.2200, 139.0170)]), ("hakone_machi", 10), ("walk", 20, [(35.2010, 139.0270)]),
                  ("torii", 40), ("walk", 15, None), ("ryokan", 60)],
    "daichi_down": [("ryokan", 30), ("walk", 25, [(35.2020, 139.0290)]), ("cedars", 40), ("walk", 12, None),
                    ("hakone_machi", 10), ("bus", 50, [(35.2100, 139.0600), (35.2250, 139.0900)]), ("yumoto", 30)],
}
KANAZAWA = {
    "kanazawa_st": ("Kanazawa Station", 36.5781, 136.6478),
    "omicho": ("Omicho Market", 36.5712, 136.6566),
    "kenrokuen": ("Kenrokuen, the Kotoji lantern", 36.5621, 136.6623),
    "museum": ("21st Century Museum of Contemporary Art", 36.5609, 136.6582),
    "nagamachi": ("Nagamachi samurai district", 36.5626, 136.6492),
    "higashi": ("Higashi Chaya district", 36.5724, 136.6665),
    "kazuemachi": ("Kazuemachi riverside", 36.5698, 136.6630),
}
KANAZAWA_PLANS = {
    "haru_day1": [("kanazawa_st", 20), ("bus", 15, None), ("omicho", 70), ("walk", 25, [(36.5660, 136.6580)]),
                  ("kenrokuen", 120), ("walk", 10, None), ("museum", 60)],
    "haru_day2": [("nagamachi", 60), ("walk", 30, [(36.5660, 136.6550)]), ("omicho", 30),
                  ("walk", 25, [(36.5715, 136.6620)]), ("kazuemachi", 30), ("walk", 8, None), ("higashi", 90)],
    "haru_day3": [("kenrokuen", 60), ("walk", 30, [(36.5700, 136.6540)]), ("omicho", 40), ("bus", 15, None),
                  ("kanazawa_st", 20)],
}
SAPPORO = {
    "sapporo_st": ("Sapporo Station", 43.0687, 141.3508),
    "odori": ("Odori Park (Snow Festival)", 43.0605, 141.3488),
    "tv_tower": ("Sapporo TV Tower", 43.0611, 141.3564),
    "nijo": ("Nijo Market", 43.0583, 141.3577),
    "susukino": ("Susukino", 43.0553, 141.3536),
    "clock": ("Sapporo Clock Tower", 43.0626, 141.3536),
}
SAPPORO_PLANS = {
    "aoi_day1": [("sapporo_st", 20), ("walk", 15, None), ("clock", 15), ("walk", 6, None), ("odori", 120),
                 ("walk", 10, None), ("susukino", 90)],
    "aoi_day2": [("nijo", 60), ("walk", 8, None), ("tv_tower", 30), ("walk", 6, None), ("odori", 150),
                 ("walk", 12, None), ("susukino", 60)],
    "aoi_day3": [("nijo", 40), ("walk", 15, None), ("odori", 40), ("walk", 15, None), ("sapporo_st", 20)],
}

# (import id, user, title, created_at, days, plans, spots, rng seed)
IMPORTS = [
    ("imp_tomas_ookayama", "u_tomas", "Everyday Ookayama", "2026-12-06T12:00:00Z",
     TOMAS_DAYS, OOKAYAMA_PLANS, OOKAYAMA, 101),
    ("imp_tomas_kyoto25", "u_tomas", "Fushimi Inari weekend, autumn 2025", "2025-11-30T10:00:00Z",
     [(2025, 11, 22, "tomas_inari", "08:30"), (2025, 11, 23, "tomas_tofukuji", "09:00")], KYOTO_PLANS, KYOTO, 102),
    ("imp_tomas_clams26", "u_tomas", "Clam digging in Funabashi with Megan", "2026-05-05T09:00:00Z",
     [(2026, 5, 3, "tomas_clams", "10:30")], VISIT_PLANS, VISITS, 103),
    ("imp_haru_senzoku", "u_haru", "Morning loops of Senzoku-ike", "2026-11-23T08:00:00Z",
     HARU_DAYS, OOKAYAMA_PLANS, OOKAYAMA, 201),
    ("imp_haru_kanazawa25", "u_haru", "Kanazawa before the snow, 2025", "2025-12-05T09:00:00Z",
     [(2025, 11, 29, "haru_day1", "10:30"), (2025, 11, 30, "haru_day2", "09:00"),
      (2025, 12, 1, "haru_day3", "08:30")], KANAZAWA_PLANS, KANAZAWA, 202),
    ("imp_yui_okusawa", "u_yui", "Greenway mornings", "2026-12-06T11:00:00Z",
     YUI_DAYS, JIYUGAOKA_PLANS, JIYUGAOKA, 301),
    ("imp_yui_kamakura26", "u_yui", "Kamakura with the kids, hydrangea season", "2026-06-20T12:00:00Z",
     [(2026, 6, 14, "yui_kamakura", "09:30")], KAMAKURA_PLANS, KAMAKURA, 302),
    ("imp_kenji_jiyugaoka", "u_kenji", "Arcade, shrine, festival", "2026-10-20T12:00:00Z",
     KENJI_DAYS, JIYUGAOKA_PLANS, JIYUGAOKA, 401),
    ("imp_kenji_sakura26", "u_kenji", "Cherry blossoms on the Ookayama campus", "2026-04-06T12:00:00Z",
     [(2026, 4, 4, "kenji_sakura", "13:00")], VISIT_PLANS, VISITS, 402),
    ("imp_kenji_kyoto26", "u_kenji", "Kyoto's old shopping streets", "2026-03-01T12:00:00Z",
     [(2026, 2, 24, "kenji_demachi", "11:00"), (2026, 2, 25, "kenji_tenjin", "08:30")], KYOTO_PLANS, KYOTO, 403),
    ("imp_daichi_funabashi", "u_daichi", "Nishi-Funabashi weekends", "2026-11-20T12:00:00Z",
     DAICHI_DAYS, FUNABASHI_PLANS, FUNABASHI, 501),
    ("imp_daichi_hakone26", "u_daichi", "Hakone after a long quarter", "2026-07-25T12:00:00Z",
     [(2026, 7, 18, "daichi_up", "09:00"), (2026, 7, 19, "daichi_down", "09:30")], HAKONE_PLANS, HAKONE, 502),
    ("imp_aoi_funabashi", "u_aoi", "Port mornings", "2026-12-01T12:00:00Z",
     AOI_DAYS, FUNABASHI_PLANS, FUNABASHI, 601),
    ("imp_aoi_sapporo26", "u_aoi", "Sapporo Snow Festival 2026", "2026-02-12T12:00:00Z",
     [(2026, 2, 5, "aoi_day1", "11:00"), (2026, 2, 6, "aoi_day2", "09:00"), (2026, 2, 7, "aoi_day3", "08:30")],
     SAPPORO_PLANS, SAPPORO, 602),
    ("imp_megan_funabashi", "u_megan", "My Funabashi", "2026-07-10T12:00:00Z",
     MEGAN_DAYS, FUNABASHI_PLANS, FUNABASHI, 701),
    ("imp_megan_tokyo26", "u_megan", "Visiting friends in Tokyo", "2026-10-15T12:00:00Z",
     MEGAN_TOKYO_DAYS, VISIT_PLANS, VISITS, 702),
    ("imp_megan_onomichi25", "u_megan", "Shimanami Kaido by bike, autumn 2025", "2025-10-15T12:00:00Z",
     [(2025, 10, 11, "megan_bike", "08:00"), (2025, 10, 12, "megan_slope", "09:30")],
     ONOMICHI_PLANS, ONOMICHI, 703),
    ("imp_sam_walks", "u_sam", "Weekend walks, east and west", "2026-05-01T12:00:00Z",
     SAM_DAYS, SAM_PLANS, VISITS, 801),
]


def points_for(days, plans, spots, rng_seed: int):
    rng = random.Random(rng_seed)
    points = []
    for *ymd, plan_key, start in days:
        points.extend(day_points(date(*ymd), start, plans[plan_key], spots, rng=rng))
    return points


def seed(conn: Connection) -> None:
    for imp_id, user_id, title, created_at, days, plans, spots, rng_seed in IMPORTS:
        if conn.execute("SELECT 1 FROM footprint_imports WHERE id = ?", (imp_id,)).fetchone():
            continue
        service.create_import(conn, user_id, points_for(days, plans, spots, rng_seed), source="seed",
                              title=title, visibility="friends", import_id=imp_id, created_at=created_at)
