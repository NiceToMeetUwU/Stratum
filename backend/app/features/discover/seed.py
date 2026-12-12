"""discover feature: demo seed data (merchants, their recommended places, reviews).

Idempotent: skipped when the merchants table already has rows.
Merchant IDs and owner users are fixed (docs/ARCHITECTURE.md §6). Places mix
real public spots (landmarks, streets, nature) with FICTIONAL small shops.
Each review's author_role is computed by role_service at the place's location,
so seeded roles always follow the same rules as live reviews.
"""
import json
import sqlite3
from typing import Any, Dict, List

from ...core.areas import area_label_for
from ..users import role_service

SEED_CREATED_AT = "2023-01-01T00:00:00Z"

# (id, owner_user_id, name, category, description, lat, lng, address)
MERCHANTS = [
    ("m_kamo", "u_m_kamo", "鴨川手沖咖啡", "cafe",
     "出町柳鴨川三角洲旁只有六個座位的手沖咖啡店。店主每天清晨沿著河堤散步，最懂這一帶的節奏。",
     35.0295, 135.7712, "京都市左京區 出町柳站步行 3 分鐘"),
    ("m_nishijin", "u_m_nishijin", "西陣町家茶房", "cafe",
     "百年西陣織町家改建的茶房。店主一家在西陣住了四代，熟悉每一條還聽得到機織聲的小巷。",
     35.0338, 135.7478, "京都市上京區 今出川大宮附近的小巷內"),
    ("m_onomichi", "u_m_onomichi", "尾道坂道書房", "shop",
     "千光寺山半山腰的二手書店，書架間常有店貓巡邏。店主在尾道的坡道上走了二十年。",
     34.4093, 133.2046, "廣島縣尾道市 千光寺山坡道中段"),
    ("m_shimokita", "u_m_shimokita", "下北沢古著與唱片", "shop",
     "下北沢巷弄裡的古著與黑膠小店。店主是土生土長的世田谷人，晚上常在附近的小 live house 出沒。",
     35.6612, 139.6680, "東京都世田谷區北澤 下北沢站西口步行 4 分鐘"),
]

# Each place: reviews are (user_id, rating, created_at, body).
PLACES: List[Dict[str, Any]] = [
    # ---- 京都・出町柳 (m_kamo) ----------------------------------------------------
    {
        "id": "plc_kamo_turtles", "merchant_id": "m_kamo", "category": "nature",
        "name": "鴨川三角洲的跳烏龜石", "lat": 35.0297, "lng": 135.7723, "hidden_gem": True,
        "tags": ["清晨", "免費", "親子", "拍照"], "created_at": "2023-03-01T00:00:00Z",
        "description": (
            "賀茂川和高野川在這裡匯流成鴨川，河面上那排烏龜和千鳥形狀的踏石，是我們從小跳到大的地方。"
            "建議早上 7 點前來：河面有薄霧、鷺鷥在淺灘找早餐，整片三角洲只有慢跑的人。"
            "下過大雨的隔天水會漫過石面，請改走旁邊的橋。外帶一杯咖啡坐在三角洲最前端的草地上，就是在地人的早晨。"
        ),
        "reviews": [
            ("u_mika", 5, "2024-05-12T22:10:00Z", "從小學就在這裡跳石頭，到現在每週還是會來坐一下。清晨真的最美，人少、鳥多。"),
            ("u_jay", 5, "2023-11-18T23:40:00Z", "一早照著推薦來，霧還沒散，一個人跳完整排烏龜石，莫名感動。"),
            ("u_leo", 4, "2025-08-03T09:20:00Z", "Fun little stones! Afternoon was crowded with kids, come early like the tip says."),
            ("u_an", 5, "2025-10-26T00:05:00Z", "坐在三角洲尖端喝咖啡看兩條河合流，終於懂為什麼京都人那麼愛鴨川。"),
        ],
    },
    {
        "id": "plc_kamo_tadasu", "merchant_id": "m_kamo", "category": "nature",
        "name": "下鴨神社 糺之森", "lat": 35.0389, "lng": 135.7727, "hidden_gem": False,
        "tags": ["森林浴", "世界遺產", "免費"], "created_at": "2023-03-02T00:00:00Z",
        "description": (
            "糺之森是從平安時代留下來的原生林，參道兩側的老樹能讓夏天的氣溫降好幾度。"
            "觀光客多半直奔本殿，我們推薦從南端的河合神社一路慢慢往北走，沿著「瀨見小川」聽水聲。"
            "7 月土用丑日前後的御手洗祭可以赤腳踩進冰涼的池水祈福，是京都人的消暑儀式。早上常有附近居民在林間做體操，請放輕腳步。"
        ),
        "reviews": [
            ("u_mika", 5, "2024-07-25T01:30:00Z", "每年御手洗祭都會來踩水，腳冰到發麻但整個夏天都有精神了。"),
            ("u_jay", 4, "2023-11-19T01:15:00Z", "秋天的參道落葉很美，照建議從南邊走進來，越走越安靜。"),
            ("u_an", 5, "2025-10-26T02:40:00Z", "森林裡比外面涼好多，小溪聲很療癒，沒想到市區裡有這種地方。"),
        ],
    },
    {
        "id": "plc_kamo_masugata", "merchant_id": "m_kamo", "category": "shop",
        "name": "出町桝形商店街", "lat": 35.0302, "lng": 135.7688, "hidden_gem": True,
        "tags": ["商店街", "在地生活", "雨天備案"], "created_at": "2023-03-03T00:00:00Z",
        "description": (
            "這條有拱頂的老商店街是附近居民的廚房：豆腐店、乾貨行、鯖魚壽司、二手書，還有掛滿手寫看板的魚舖。"
            "下午 4 點左右最熱鬧，阿嬤們推著菜籃車邊買邊聊天。下雨天來逛特別舒服。"
            "拍照前先跟店家點個頭，買一小包漬物當伴手禮，比任何紀念品都更像京都。"
        ),
        "reviews": [
            ("u_mika", 4, "2025-02-08T07:20:00Z", "我家的晚餐材料有一半來自這裡，魚舖老闆會教你怎麼煮。"),
            ("u_leo", 5, "2025-08-03T06:00:00Z", "Rainy day saver. Bought pickles and the shop lady explained each one."),
            ("u_an", 4, "2025-10-25T07:45:00Z", "很有生活感的商店街，漬物試吃好大方，回東京後還在想念。"),
        ],
    },
    {
        "id": "plc_kamo_koharu", "merchant_id": "m_kamo", "category": "food",
        "name": "三角洲旁的小晴食堂", "lat": 35.0287, "lng": 135.7702, "hidden_gem": True,
        "tags": ["定食", "午餐", "只收現金"], "created_at": "2023-03-04T00:00:00Z",
        "description": (
            "只有一張長吧台的家庭食堂，老闆娘每天看市場進了什麼魚，才決定當日定食。"
            "推薦「本日烤魚定食」配一碗撒滿九條蔥的味噌湯，白飯可以免費續一次。"
            "11:30 開門，12 點後附近上班族會湧進來，想坐得從容請早點到。只收現金；吃完把碗盤推到吧台邊緣，是這裡的小默契。"
        ),
        "reviews": [
            ("u_mika", 5, "2024-11-02T03:00:00Z", "老闆娘的烤鯖魚是我心中京都第一，十年沒變過味道。"),
            ("u_jay", 4, "2023-11-20T03:20:00Z", "一個人旅行最需要這種店，吧台很自在，味噌湯好喝。"),
            ("u_leo", 3, "2025-08-03T03:40:00Z", "Tasty and cheap, but the wait after noon was long. Go before 12."),
        ],
    },
    {
        "id": "plc_kamo_takano", "merchant_id": "m_kamo", "category": "nature",
        "name": "高野川堤防的櫻花步道", "lat": 35.0360, "lng": 135.7765, "hidden_gem": True,
        "tags": ["櫻花", "散步", "單車"], "created_at": "2023-03-05T00:00:00Z",
        "description": (
            "大家都擠去哲學之道的時候，京都人會悄悄來高野川。從三角洲沿東岸往北走約 15 分鐘，兩岸的染井吉野和枝垂櫻幾乎沒有人潮。"
            "4 月初的傍晚最美，夕陽把花染成淡橘色。這段堤防也是在地人騎單車通勤的路，散步時請靠邊、讓出中間的車道。"
        ),
        "reviews": [
            ("u_mika", 5, "2025-04-04T09:10:00Z", "這才是京都人的賞櫻地點！帶便當坐在河邊，一點都不擠。"),
            ("u_an", 4, "2026-04-03T08:30:00Z", "櫻花季來京都最怕人潮，這裡完全沒問題。單車真的很多，要小心。"),
        ],
    },
    {
        "id": "plc_kamo_yoakari", "merchant_id": "m_kamo", "category": "nightlife",
        "name": "今出川夜燈立飲", "lat": 35.0293, "lng": 135.7680, "hidden_gem": True,
        "tags": ["立飲", "日本酒", "一個人也OK"], "created_at": "2023-03-06T00:00:00Z",
        "description": (
            "今出川通巷子裡只站得下八個人的立飲小酒館，牆上黑板每天換一次伏見與滋賀的地酒。"
            "先點「本日三種飲み比べ」，再配一碟關東煮的大根。熟客很樂意跟旅人聊天，但請不要在店裡大聲講電話。"
            "營業到晚上 11 點，週一公休。"
        ),
        "reviews": [
            ("u_mika", 4, "2025-06-14T12:30:00Z", "下班後的固定行程，老闆挑的酒從沒讓我失望。"),
            ("u_jay", 5, "2023-11-19T12:50:00Z", "旁邊的大叔請我喝了一杯，用破日文聊了一小時，旅程最棒的夜晚。"),
            ("u_leo", 4, "2025-08-02T12:10:00Z", "Tiny standing bar, great sake flight. Locals were super friendly."),
        ],
    },
    # ---- 京都・西陣 (m_nishijin) --------------------------------------------------
    {
        "id": "plc_nishi_senbon", "merchant_id": "m_nishijin", "category": "culture",
        "name": "千本釋迦堂（大報恩寺）", "lat": 35.0317, "lng": 135.7432, "hidden_gem": True,
        "tags": ["國寶", "安靜", "木造建築"], "created_at": "2023-04-01T00:00:00Z",
        "description": (
            "本堂建於 1227 年，是京都市區最古老的木造建築，奇蹟似地躲過了應仁之亂的戰火，柱子上還留著當年的刀痕，請靠近細看。"
            "寺裡幾乎沒有團體客，可以安靜坐在本堂的緣側發呆。12 月上旬的「大根焚」能吃到熱騰騰的燉蘿蔔，是西陣人迎接冬天的方式。"
        ),
        "reviews": [
            ("u_mika", 5, "2024-12-07T02:00:00Z", "每年大根焚都會來排隊，一碗燉蘿蔔暖到心裡。"),
            ("u_jay", 4, "2023-11-19T05:30:00Z", "找了好久才看到柱子上的刀痕，八百年的建築就這樣安靜地在巷子裡。"),
            ("u_leo", 4, "2026-03-15T04:10:00Z", "Quiet and beautiful. Almost no one there on a weekday."),
        ],
    },
    {
        "id": "plc_nishi_kamishichiken", "merchant_id": "m_nishijin", "category": "culture",
        "name": "上七軒的黃昏石板路", "lat": 35.0283, "lng": 135.7408, "hidden_gem": True,
        "tags": ["花街", "黃昏", "拍照禮儀"], "created_at": "2023-04-02T00:00:00Z",
        "description": (
            "上七軒是京都最古老的花街，比祇園安靜許多。傍晚 5 點半左右，茶屋點亮提燈、在門口灑水，石板路會閃著微光。"
            "如果遇到正要赴宴的藝妓，請微笑讓路，千萬不要追著拍照或擋住去路——這是這條街最重要的禮儀。"
            "夏天的啤酒花園是一般人也能走進茶屋的難得機會。"
        ),
        "reviews": [
            ("u_mika", 5, "2025-07-19T10:00:00Z", "夏天的啤酒花園每年必去，在茶屋的庭院喝啤酒是京都人的小奢侈。"),
            ("u_an", 4, "2025-10-25T09:00:00Z", "黃昏提燈亮起來的瞬間好美，街上的人都很有默契地放低音量。"),
            ("u_leo", 5, "2026-03-14T09:30:00Z", "Much calmer than Gion. Please follow the etiquette tip, it matters."),
        ],
    },
    {
        "id": "plc_nishi_funaoka", "merchant_id": "m_nishijin", "category": "nature",
        "name": "船岡山的夕陽", "lat": 35.0388, "lng": 135.7432, "hidden_gem": True,
        "tags": ["夕陽", "免費", "小健行"], "created_at": "2023-04-03T00:00:00Z",
        "description": (
            "標高只有 112 公尺的小山，卻能把京都市區和東山連峰一眼看盡。從建勳神社的石階往上走大約 10 分鐘，"
            "山頂那塊大岩石是附近高中生和老夫妻看夕陽的老位置。8 月 16 日五山送火的晚上，這裡能同時看到好幾座火字，但要很早來佔位。"
            "山路沒有路燈，天黑後請帶手電筒下山。"
        ),
        "reviews": [
            ("u_mika", 5, "2024-08-16T10:30:00Z", "送火的晚上和家人來，一次看到好幾個字，是京都人才知道的位置。"),
            ("u_jay", 5, "2023-11-18T07:50:00Z", "爬十分鐘就有整片京都的夕陽，旅程第一天就被收服。"),
            ("u_an", 4, "2025-10-26T08:20:00Z", "很輕鬆的小山，下山真的很暗，還好有看到提醒帶手電筒。"),
        ],
    },
    {
        "id": "plc_nishi_tenjin", "merchant_id": "m_nishijin", "category": "shop",
        "name": "北野天滿宮的天神市", "lat": 35.0312, "lng": 135.7351, "hidden_gem": False,
        "tags": ["市集", "每月25日", "古董"], "created_at": "2023-04-04T00:00:00Z",
        "description": (
            "每個月 25 日，北野天滿宮境內和周邊會擺滿上千個攤位：舊和服布料、古陶器、手作點心、盆栽應有盡有。"
            "在地人的訣竅是早上 8 點前到，好東西還沒被收藏家挑走；可以殺價，但請帶著笑容、一次只喊一個價。"
            "2 月梅花季的天神市最熱鬧，逛累了在參道邊吃一串烤麻糬，就是西陣人的天神日。"
        ),
        "reviews": [
            ("u_mika", 4, "2025-02-25T00:30:00Z", "8 點前到真的差很多，買到一塊很漂亮的老西陣織布。"),
            ("u_leo", 3, "2025-05-25T03:00:00Z", "Interesting market but very crowded by 11am. Prices for tourists can be high."),
        ],
    },
    {
        "id": "plc_nishi_itoya", "merchant_id": "m_nishijin", "category": "food",
        "name": "糸屋烏龍", "lat": 35.0346, "lng": 135.7462, "hidden_gem": True,
        "tags": ["烏龍麵", "豆皮", "機織聲"], "created_at": "2023-04-05T00:00:00Z",
        "description": (
            "藏在機織工坊之間的小烏龍麵店，店名來自老闆的祖父曾經賣絲線。招牌是鋪滿京都甘煮豆皮的「衣笠烏龍」，湯頭清透、昆布香很深。"
            "吃麵時仔細聽，隔壁工坊還傳得出喀噠喀噠的織布機聲。午餐只做到湯頭賣完為止，通常下午 1 點半就收。"
        ),
        "reviews": [
            ("u_mika", 4, "2025-01-18T03:10:00Z", "冬天一碗衣笠烏龍，湯喝到一滴不剩。"),
            ("u_jay", 5, "2023-11-19T03:40:00Z", "邊吃邊聽到隔壁織布機的聲音，這種體驗只有在西陣才有。"),
            ("u_an", 5, "2025-10-25T03:15:00Z", "豆皮甜甜的、湯很清，排了 20 分鐘也值得。"),
        ],
    },
    # ---- 京都・伏見稻荷 (m_kamo / m_nishijin) ----------------------------------------
    {
        "id": "plc_fushimi_backtrail", "merchant_id": "m_nishijin", "category": "nature",
        "name": "稻荷山後山步道（經田中社的安靜路線）", "lat": 34.9708, "lng": 135.7832, "hidden_gem": True,
        "tags": ["健行", "避開人潮", "清晨"], "created_at": "2023-05-01T00:00:00Z",
        "description": (
            "千本鳥居的人潮大多只到四之辻。從四之辻改往北、經過田中社往荒神峰的岔路，鳥居變少、竹林變多，"
            "安靜得只聽得見烏鴉和自己的腳步聲。荒神峰旁的小展望台可以俯瞰京都南邊的街景。"
            "整圈約 2 小時、石階很多，請穿好走的鞋並自備飲水；日落後山上很暗，請在下午 4 點前開始下山。"
        ),
        "reviews": [
            ("u_jay", 5, "2023-11-19T00:30:00Z", "前半段人擠人，轉進這條路之後整座山都是我的。人生最喜歡的一段健行。"),
            ("u_leo", 4, "2025-11-23T01:00:00Z", "Great escape from the crowds. Steep stairs, bring water."),
            ("u_an", 5, "2025-10-27T00:50:00Z", "沿著阿哲的足跡走到這裡，展望台的風景好值得。"),
        ],
    },
    {
        "id": "plc_fushimi_kitsune", "merchant_id": "m_kamo", "category": "food",
        "name": "小狐立食烏龍", "lat": 34.9661, "lng": 135.7702, "hidden_gem": True,
        "tags": ["立食", "狐狸烏龍", "平價"], "created_at": "2023-05-02T00:00:00Z",
        "description": (
            "離開稻荷大社的參道、往西多走兩條巷子，就是這家只有站位的烏龍麵攤。來伏見當然要吃「狐狸烏龍」："
            "兩片甜甜的炸豆皮蓋在麵上，一碗不到 600 日圓。早上 7 點就開，很多在地人上班前吃一碗就走；"
            "點餐後 10 分鐘內吃完讓位，是立食的禮貌。"
        ),
        "reviews": [
            ("u_jay", 4, "2023-11-19T04:30:00Z", "爬完山來一碗剛剛好，豆皮好甜，站著吃也很有氣氛。"),
            ("u_leo", 5, "2026-01-02T23:20:00Z", "Best cheap breakfast near Inari. In and out in 10 minutes."),
        ],
    },
    {
        "id": "plc_fushimi_sekihoji", "merchant_id": "m_nishijin", "category": "culture",
        "name": "石峰寺的五百羅漢", "lat": 34.9612, "lng": 135.7745, "hidden_gem": True,
        "tags": ["安靜", "竹林", "禁止攝影"], "created_at": "2023-05-03T00:00:00Z",
        "description": (
            "從伏見稻荷往南走 5 分鐘，石階頂端的紅色龍宮門後，是江戶畫家伊藤若冲晚年構想的五百羅漢石像。"
            "每一尊表情都不一樣：有的在笑、有的在打盹、有的長滿青苔。這裡禁止拍照，反而讓人能好好用眼睛看。"
            "需付少許參拜費，遊客很少，雨後青苔最美。"
        ),
        "reviews": [
            ("u_jay", 5, "2023-11-20T01:10:00Z", "不能拍照反而記得更清楚，竹林裡的羅漢一個比一個可愛。"),
            ("u_an", 4, "2025-10-27T04:00:00Z", "離稻荷大社這麼近卻這麼安靜，雨後來真的很有氣氛。"),
        ],
    },
    # ---- 尾道 (m_onomichi) --------------------------------------------------------
    {
        "id": "plc_ono_senkoji", "merchant_id": "m_onomichi", "category": "culture",
        "name": "千光寺坂道（走上去，別搭纜車）", "lat": 34.4103, "lng": 133.2018, "hidden_gem": False,
        "tags": ["坂道", "海景", "步行"], "created_at": "2023-06-01T00:00:00Z",
        "description": (
            "多數人搭纜車上山再走下來，我們反而推薦從山腳的商店街慢慢往上爬：沿途會經過民家屋簷、石牆上的貓，"
            "還有在屋縫間突然出現的尾道水道。走到千光寺本堂旁的「玉之岩」，回頭就是整片瀨戶內海的島影。"
            "清晨 7 點的光線最柔和；坡道比看起來陡，記得帶水。"
        ),
        "reviews": [
            ("u_an", 5, "2024-09-14T23:30:00Z", "清晨爬上去只有我跟貓，海面閃閃發光，完全值得那些階梯。"),
            ("u_leo", 4, "2025-05-04T01:20:00Z", "Steeper than expected but the view at the top is unreal."),
            ("u_mika", 4, "2026-05-03T00:40:00Z", "比京都的坡還陡！但每個轉角都有驚喜。"),
        ],
    },
    {
        "id": "plc_ono_nekonohosomichi", "merchant_id": "m_onomichi", "category": "culture",
        "name": "貓之細道", "lat": 34.4097, "lng": 133.2032, "hidden_gem": True,
        "tags": ["貓", "小巷", "安靜"], "created_at": "2023-06-02T00:00:00Z",
        "description": (
            "艮神社後方一條窄窄的石板小路，石頭上畫著圓滾滾的福石貓，真正的貓咪也常趴在屋簷上曬太陽。"
            "請別餵食、也別抱貓，牠們都是附近居民一起照顧的。小路兩側是住家，請降低音量、腳架不要擋路。"
            "下午 3 點後陽光斜照，貓咪比較願意出來散步。"
        ),
        "reviews": [
            ("u_an", 5, "2024-09-15T06:30:00Z", "遇到一隻橘貓帶路走完整條細道，好像被招待了一樣。"),
            ("u_jay", 4, "2024-03-21T07:00:00Z", "小路很窄，大家都很安靜地在看貓，氣氛很好。"),
            ("u_leo", 3, "2025-05-04T03:00:00Z", "Cute, but only saw two cats at noon. Come later in the afternoon."),
        ],
    },
    {
        "id": "plc_ono_ushitora", "merchant_id": "m_onomichi", "category": "culture",
        "name": "艮神社的大楠樹", "lat": 34.4094, "lng": 133.2041, "hidden_gem": True,
        "tags": ["神社", "老樹", "免費"], "created_at": "2023-06-03T00:00:00Z",
        "description": (
            "尾道最古老的神社之一，境內的大楠樹樹齡據說有九百年，把整個境內罩成一片綠蔭，纜車就從樹梢上方擦過。"
            "夏天來這裡坐一下，溫度明顯比坡道涼爽。在地人過年會先來這裡參拜，再一路走上千光寺。"
        ),
        "reviews": [
            ("u_an", 4, "2024-09-15T05:40:00Z", "抬頭看到纜車從大樹上面經過的畫面好魔幻。"),
            ("u_mika", 5, "2026-05-03T02:10:00Z", "樹好大、好安靜，是爬坡途中最好的休息點。"),
        ],
    },
    {
        "id": "plc_ono_ferry", "merchant_id": "m_onomichi", "category": "other",
        "name": "向島渡船（百圓的海上通勤）", "lat": 34.4078, "lng": 133.1995, "hidden_gem": True,
        "tags": ["渡船", "單車", "平價"], "created_at": "2023-06-04T00:00:00Z",
        "description": (
            "尾道水道兩岸靠幾條小渡船連接，5 分鐘就到對岸的向島，高中生和單車族每天搭它上學、上班。"
            "票價一百多圓，單車可以直接牽上船。推薦傍晚從向島回望尾道的山城，看燈一盞盞亮起來。"
            "船班很密，不用查時刻表，在碼頭等一下就會來。"
        ),
        "reviews": [
            ("u_an", 5, "2024-09-15T09:10:00Z", "傍晚從向島看回尾道，山上的燈一盞盞亮起來，好想住下來。"),
            ("u_jay", 5, "2024-03-21T08:30:00Z", "跟高中生一起搭船過海，五分鐘的小旅行。"),
            ("u_leo", 4, "2025-05-04T08:00:00Z", "Took my bike across for the Shimanami route. Super easy."),
        ],
    },
    {
        "id": "plc_ono_nami", "merchant_id": "m_onomichi", "category": "food",
        "name": "坂道中段的飯糰小舖「波音」", "lat": 34.4086, "lng": 133.2058, "hidden_gem": True,
        "tags": ["飯糰", "外帶", "早餐"], "created_at": "2023-06-05T00:00:00Z",
        "description": (
            "一對老夫婦在自家玄關開的飯糰小舖，用瀨戶內的海苔和附近產的米，每天早上捏到賣完為止。"
            "推薦「小魚乾山椒」和「醬油漬鰆魚」兩種口味，外帶到千光寺的長椅上配海景吃。"
            "只收現金、週三公休，通常 11 點前就賣光。"
        ),
        "reviews": [
            ("u_an", 5, "2024-09-15T00:20:00Z", "爬坡前買兩顆，到山頂配海景吃，海苔香到不行。"),
            ("u_mika", 4, "2026-05-03T00:10:00Z", "老奶奶一直叫我多吃一點，鰆魚口味好特別。"),
        ],
    },
    {
        "id": "plc_ono_ukigumo", "merchant_id": "m_onomichi", "category": "stay",
        "name": "坡頂老屋民宿「浮雲」", "lat": 34.4112, "lng": 133.2063, "hidden_gem": True,
        "tags": ["老屋", "海景", "一晚一組"], "created_at": "2023-06-06T00:00:00Z",
        "description": (
            "坡道最上方一棟昭和初期的木造老屋，改成一天只接一組客人的民宿。行李得自己扛上一百多階石階，"
            "換來的是二樓窗外整片尾道水道與造船廠的燈火。早上會被渡船的汽笛和寺院鐘聲叫醒。"
            "沒有電視，書架上的書歡迎借閱，退房時放回原位就好。"
        ),
        "reviews": [
            ("u_an", 5, "2024-09-15T13:00:00Z", "晚上看著造船廠的燈發呆，早上被鐘聲叫醒，這輩子最安靜的一晚。"),
            ("u_leo", 4, "2025-05-04T12:30:00Z", "Lovely old house. Carrying luggage up the stairs is a workout though."),
        ],
    },
    # ---- 東京・下北沢 (m_shimokita) -------------------------------------------------
    {
        "id": "plc_shimo_ichibangai", "merchant_id": "m_shimokita", "category": "shop",
        "name": "下北沢一番街商店街", "lat": 35.6637, "lng": 139.6693, "hidden_gem": False,
        "tags": ["商店街", "古著", "散步"], "created_at": "2023-07-01T00:00:00Z",
        "description": (
            "站前南口一帶總是人擠人，在地人更常走北邊的一番街：老派蔬果店、澡堂、二手家具和新開的小古著店混在一起。"
            "週末午後最有生活感，傍晚居酒屋會把桌子擺到路邊。古著店多半中午 12 點後才開，太早來會撲空。"
        ),
        "reviews": [
            ("u_an", 4, "2025-06-21T05:00:00Z", "住附近的人都走這條！澡堂旁的蔬果店老闆會偷偷多塞一顆番茄。"),
            ("u_jay", 5, "2024-12-28T06:10:00Z", "比南口好逛太多，挖到一件很喜歡的舊外套。"),
            ("u_mika", 4, "2026-02-11T05:30:00Z", "來東京找小安時逛的，古著店好多，但記得中午後再來。"),
        ],
    },
    {
        "id": "plc_shimo_senrogai", "merchant_id": "m_shimokita", "category": "culture",
        "name": "下北線路街的鐵道舊址散步", "lat": 35.6608, "lng": 139.6640, "hidden_gem": True,
        "tags": ["散步", "建築", "免費"], "created_at": "2023-07-02T00:00:00Z",
        "description": (
            "小田急線地下化之後，地面上原本的鐵軌變成一條長長的散步道，串起東北沢、下北沢到世田谷代田。"
            "沿路有小廣場、植栽和低矮的店鋪建築，是附近居民遛狗、帶小孩散步的地方。"
            "往西走到世田谷代田只要 10 分鐘，天氣好時代田一帶的陸橋上有機會看見富士山。"
        ),
        "reviews": [
            ("u_an", 5, "2025-01-03T00:30:00Z", "週末早上的散步路線，冬天空氣乾淨時真的看得到富士山！"),
            ("u_leo", 4, "2025-09-20T04:00:00Z", "Nice modern walkway, good coffee stands along the way."),
        ],
    },
    {
        "id": "plc_shimo_hachiman", "merchant_id": "m_shimokita", "category": "culture",
        "name": "北澤八幡神社", "lat": 35.6662, "lng": 139.6634, "hidden_gem": True,
        "tags": ["神社", "安靜", "祭典"], "created_at": "2023-07-03T00:00:00Z",
        "description": (
            "從車站走 8 分鐘、爬上一段石階，熱鬧的下北沢瞬間安靜下來。這裡是下北沢一帶的氏神，"
            "境內大樹下有長椅，很多在地人逛累了會來坐坐。9 月初的例大祭會有神轎繞行商店街，是一年裡最有「老下北」味道的日子。"
        ),
        "reviews": [
            ("u_an", 5, "2025-09-06T08:00:00Z", "每年例大祭都跟著神轎走一圈，這才是我認識的下北沢。"),
            ("u_jay", 4, "2024-12-29T02:00:00Z", "小安帶我來的，完全想不到熱鬧的下北沢有這麼安靜的角落。"),
            ("u_mika", 4, "2026-02-11T07:00:00Z", "石階上去風景一變，很像京都的小神社。"),
        ],
    },
    {
        "id": "plc_shimo_bside", "merchant_id": "m_shimokita", "category": "nightlife",
        "name": "深夜唱片酒吧「B 面」", "lat": 35.6609, "lng": 139.6671, "hidden_gem": True,
        "tags": ["黑膠", "威士忌", "深夜"], "created_at": "2023-07-04T00:00:00Z",
        "description": (
            "地下室裡只有十個座位的唱片酒吧，牆上三千張黑膠由老闆一張張親手挑選。點歌的規矩是寫在小紙條上交給吧台，別直接拿唱片。"
            "週三是「B 面之夜」，只放每張專輯的 B 面歌曲。晚上 8 點後開門，入場點一杯飲料即可，一個人來也完全不尷尬。"
        ),
        "reviews": [
            ("u_an", 5, "2025-11-12T13:30:00Z", "週三 B 面之夜是我的充電時間，老闆的選曲永遠有驚喜。"),
            ("u_jay", 4, "2024-12-28T14:00:00Z", "點了一首很冷門的歌，老闆眼睛一亮，聊了好久。"),
            ("u_leo", 5, "2025-09-20T13:00:00Z", "Incredible record collection. Felt like a secret club."),
        ],
    },
    {
        "id": "plc_shimo_kozo", "merchant_id": "m_shimokita", "category": "food",
        "name": "巷底咖哩「小象」", "lat": 35.6624, "lng": 139.6662, "hidden_gem": True,
        "tags": ["湯咖哩", "午餐", "排隊"], "created_at": "2023-07-05T00:00:00Z",
        "description": (
            "下北沢是咖哩激戰區，但在地人最常回訪的是這家巷底只有吧台的小店。推薦「雞腿蔬菜湯咖哩」辣度 3，再加點一份炸舞菇。"
            "週末 11:30 開門前就有人排隊，平日下午 2 點後最好入座。吃完跟老闆說聲「ごちそうさま」，他會很開心。"
        ),
        "reviews": [
            ("u_an", 4, "2025-03-08T05:20:00Z", "辣度 3 剛剛好，炸舞菇一定要加。平日下午來不用排。"),
            ("u_mika", 5, "2026-02-11T03:00:00Z", "湯頭好濃好香，被小安帶來之後念念不忘。"),
            ("u_leo", 4, "2025-09-20T02:40:00Z", "Waited 30 min on Saturday but worth it."),
            ("u_jay", 5, "2024-12-29T04:00:00Z", "東京吃過最好吃的湯咖哩，蔬菜都炸得很香。"),
        ],
    },
    {
        "id": "plc_shimo_ryokudo", "merchant_id": "m_shimokita", "category": "nature",
        "name": "北沢川綠道的櫻花小徑", "lat": 35.6563, "lng": 139.6698, "hidden_gem": True,
        "tags": ["櫻花", "散步", "親子"], "created_at": "2023-07-06T00:00:00Z",
        "description": (
            "從下北沢往南走 10 分鐘，有一條沿著暗渠整理成的綠道：細細的小溪、木棧道，兩旁櫻花樹一路延伸。"
            "3 月底到 4 月初是附近居民的私房賞櫻地，不像目黑川那樣擠。初夏夜晚偶爾能看到螢火蟲，請不要用手電筒照牠們。"
        ),
        "reviews": [
            ("u_an", 5, "2026-03-29T01:00:00Z", "我心中東京最好的賞櫻散步道，帶一杯咖啡慢慢走。"),
            ("u_jay", 4, "2025-04-01T02:30:00Z", "完全沒有觀光客，只有遛狗的居民跟櫻花。"),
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
        # Same rule as live reviews: role of the author standing at the place.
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
