// features/onboarding/i18n.js — strings for the welcome sheet, the one-time tips and the
// "Help" entries in the account panel. Keys are prefixed with "onboarding.".

import { registerMessages } from '../../core/i18n.js';

const messages = {
  en: {
    'onboarding.welcome.title': 'Welcome to Stratum',
    'onboarding.card1.title': 'Two maps in one',
    'onboarding.card1.body': "🧭 Discover is everyone's map: spots that locals and shops recommend, reviews and the area chat. 👣 Footprints is yours: your trips, your friends' trips and time capsules.",
    'onboarding.card2.title': 'Look anywhere, unlock on site',
    'onboarding.card2.body': "You can explore the whole map from home. Hidden gems, friends' trails and capsules only open when you get there, and they stay open after that.",
    'onboarding.card2.example': 'Example',
    'onboarding.card2.unlocked': 'Unlocked!',
    'onboarding.card3.title': 'Local or traveler?',
    'onboarding.card3.body': "Near home, or somewhere you go often, you're a 🏠 Local; anywhere else, a 🧳 Traveler. It only shows on your reviews and chat messages.",
    'onboarding.card3.noHome': "Want to be a local near home? Set a home area in your profile (account menu, top right). It's optional and nobody else sees it. Just here to travel? Skip it.",
    'onboarding.card3.hasHome': "Your home area is {home}, so you're a local around there.",
    'onboarding.card3.merchantTitle': 'Your shop on the map',
    'onboarding.card3.merchant': 'Shop accounts always show as 🏪 Merchant. Add your recommendations in the merchant console (account menu).',
    'onboarding.next': 'Next',
    'onboarding.back': 'Back',
    'onboarding.skip': 'Skip',
    'onboarding.done': 'Start exploring',
    'onboarding.progress': 'Step {n} of {total}',

    'onboarding.tip.label': 'Tip',
    'onboarding.tip.footprints': 'All / Friends / Me picks whose trails and capsules you see. Your trips are shared with friends (you can make any trip private), and they only see the parts near them. Strangers only see capsules you make public.',
    'onboarding.tip.chat': "Each ward has its own chat room: walk into the next ward and you're in a new room. Every message shows a Local / Traveler / Merchant badge. Pop-up chats disappear, messages and all, when time runs out.",
    'onboarding.tip.stamps': "You're in a stamp area! Stamps hide at the spots people love most. Walk within 150 m of one to collect it. Tap ★ to see your progress.",
    'onboarding.tip.dismiss': 'Got it',

    'onboarding.help.group': 'Help',
    'onboarding.help.replay': 'How Stratum works',
    'onboarding.help.resetTips': 'Show tips again',
    'onboarding.help.tipsReset': 'Tips will show again',
  },
  'zh-TW': {
    'onboarding.welcome.title': '歡迎來到 Stratum',
    'onboarding.card1.title': '一張地圖，兩種玩法',
    'onboarding.card1.body': '🧭 探索是大家共用的地圖：在地人和商家推薦的地點、評論，還有地區聊天。👣 足跡是你自己的：你和朋友的旅程，以及時空膠囊。',
    'onboarding.card2.title': '哪裡都能看，到現場才解鎖',
    'onboarding.card2.body': '整張地圖在家就能逛。私房景點、朋友的足跡和時空膠囊，要走到現場才會打開；打開之後就一直是你的。',
    'onboarding.card2.example': '示範',
    'onboarding.card2.unlocked': '解鎖了！',
    'onboarding.card3.title': '在地人還是旅人？',
    'onboarding.card3.body': '在家附近或常去的地方，你是 🏠 在地人；其他地方是 🧳 旅人。這只會顯示在你的評論和聊天訊息上。',
    'onboarding.card3.noHome': '想在家附近當在地人？可以在個人資料（右上角帳號選單）設定居住區域。這是選填的，其他人看不到。只是來旅行的話，不設也沒關係。',
    'onboarding.card3.hasHome': '你的居住區域是 {home}，所以在那一帶你是在地人。',
    'onboarding.card3.merchantTitle': '你的店在地圖上',
    'onboarding.card3.merchant': '商家帳號一律顯示為 🏪 商家。可以在商家後台（帳號選單）新增你的推薦。',
    'onboarding.next': '下一步',
    'onboarding.back': '上一步',
    'onboarding.skip': '跳過',
    'onboarding.done': '開始探索',
    'onboarding.progress': '第 {n} 步，共 {total} 步',

    'onboarding.tip.label': '小提示',
    'onboarding.tip.footprints': '「全部／朋友／我」決定要看誰的足跡和膠囊。你的旅程預設給朋友看（每一趟都可以改成只有自己），而且他們只看得到自己附近的部分。陌生人只看得到你設為公開的膠囊。',
    'onboarding.tip.chat': '每個區都有自己的聊天室，走到隔壁區就會換到新的聊天室。每則訊息都會標示在地人／旅人／商家。限時聊天時間一到，連同訊息會整個消失。',
    'onboarding.tip.stamps': '你進入集章區了！章藏在大家最愛的地點，走到 150 公尺內就能收集。點 ★ 查看進度。',
    'onboarding.tip.dismiss': '知道了',

    'onboarding.help.group': '說明',
    'onboarding.help.replay': 'Stratum 怎麼玩',
    'onboarding.help.resetTips': '重新顯示提示',
    'onboarding.help.tipsReset': '提示會再次出現',
  },
  ja: {
    'onboarding.welcome.title': 'Stratum へようこそ',
    'onboarding.card1.title': '1つの地図、2つの楽しみ方',
    'onboarding.card1.body': '🧭 探すはみんなの地図。地元の人やお店のおすすめ、レビュー、エリアチャットがあります。👣 足あとはあなたの地図。あなたと友だちの旅、そしてタイムカプセル。',
    'onboarding.card2.title': 'どこでも見られる、開くのは現地で',
    'onboarding.card2.body': '地図は家からでも自由に見られます。穴場、友だちの足あと、タイムカプセルは現地に行くと開き、その後もずっと開いたままです。',
    'onboarding.card2.example': '例',
    'onboarding.card2.unlocked': '解除！',
    'onboarding.card3.title': '地元？それとも旅行者？',
    'onboarding.card3.body': '自宅の近くやよく行く場所では 🏠 地元、それ以外では 🧳 旅行者。表示されるのはあなたのレビューとチャットだけです。',
    'onboarding.card3.noHome': '地元として参加したいなら、プロフィール（右上のアカウントメニュー）で自宅のエリアを設定できます。任意で、ほかの人には見えません。旅行だけなら設定しなくて大丈夫です。',
    'onboarding.card3.hasHome': '自宅のエリアは {home} なので、その周辺ではあなたは地元です。',
    'onboarding.card3.merchantTitle': '地図の上のあなたのお店',
    'onboarding.card3.merchant': 'お店のアカウントはいつも 🏪 お店と表示されます。おすすめはお店の管理画面（アカウントメニュー）から追加できます。',
    'onboarding.next': '次へ',
    'onboarding.back': '戻る',
    'onboarding.skip': 'スキップ',
    'onboarding.done': 'さっそく探す',
    'onboarding.progress': '{total} 中 {n}',

    'onboarding.tip.label': 'ヒント',
    'onboarding.tip.footprints': '「すべて／友だち／自分」で、だれの足あととカプセルを表示するか選べます。あなたの旅は友だちに共有されます（旅ごとに非公開にもできます）が、友だちに見えるのは近くの部分だけ。知らない人に見えるのは、公開にしたカプセルだけです。',
    'onboarding.tip.chat': '区ごとにチャットルームがあり、隣の区に入ると新しいルームに切り替わります。メッセージには地元／旅行者／お店のバッジが付きます。期間限定チャットは時間になると、メッセージごと消えます。',
    'onboarding.tip.stamps': 'スタンプエリアに入りました！スタンプはみんなに愛される場所に隠れています。150 m 以内まで近づくと集められます。★ で進み具合を確認できます。',
    'onboarding.tip.dismiss': 'OK',

    'onboarding.help.group': 'ヘルプ',
    'onboarding.help.replay': 'Stratum の使い方',
    'onboarding.help.resetTips': 'ヒントをもう一度表示',
    'onboarding.help.tipsReset': 'ヒントがまた表示されます',
  },
};

export function registerOnboardingMessages() {
  registerMessages(messages);
}
