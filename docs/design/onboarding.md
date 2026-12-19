# Design: new-user onboarding

Status: **built** (`web/js/features/onboarding/`). Scope, presentation, copy and the open points were agreed with the project owner on 2026-12-19. It follows the demo-stage rule: client-side only, no new tables, no API change, no work for the server.

## Problem

Stratum has a lot on one screen: two map modes, five or six emoji buttons, a role chip, toolbars that change per mode, and an account panel with seven or more entries. Its core idea, "the map is free but details open only on site" (ARCHITECTURE §1 "Unlock on site"), is new to most people and easy to miss. Today a new user gets one line on the sign-in wall ("Sign in to see local picks, trails and capsules around you") and nothing after that.

What a new user meets today (read from the code on `origin/main` d9e5133):

| Where | What | Teaching text already there |
|---|---|---|
| Top bar | 🧭 Discover / 👣 Footprints switch, role chip (Local / Traveler / Merchant · area), avatar | Role chip opens the rules (`session.role.rule*`) |
| Discover | Category chips, "Hidden gems" toggle; FABs 📋 Nearby picks, ➕ Add local spot (members), 💬 Area chat (pop-up chats inside), ★ Stamps (only inside a stamp area), ◎ Back to my location | Locked gem card (`discover.locked.hint`, `.hidden`); `discover.spot.notLocal`; `discover.nearby.emptyHint` already points at the simulator |
| Footprints | All / Friends / Me, 👣 Trails, Trips ▾, memory card, 💌 capsule list, ✍️ Leave a capsule | `footprints.hint.explain`, `capsules.locked.explain`, capsule visibility hints, `footprints.emptyHint`, `capsules.list.empty` |
| Account panel | Profile (avatar, colour, bio, **home area**), friends, My footprints, Import, My stamps, shop sign-up / merchant console, language, sign out | `session.friends.empty`, `footprints.mine.emptyCta`, `stamps.overview.intro`, import dialog privacy lines |
| Bottom left | Location simulator "(dev)": presets, tap map to move, nudge, one-shot real GPS | `session.sim.keysHint` |

Findings that shape the design:

1. **In this build the simulator is the only way to move.** Real GPS is a one-shot button inside it, and everyone starts at the default position (Shimokitazawa, `main.js`). The simulator is a development tool: the production app has none, so the tutorial never mentions it.
2. **A new email account has no home.** It is a traveler everywhere (role rule 2 needs a home) and cannot add local spots. Nothing asks the user to set one.
3. **Footprint imports default to `friends`, not private.** Strangers never see trails, and friends only see points within 5 km of themselves. Capsules can be private, friends or public. "Footprints are private" is the wrong mental model, and the tutorial must not teach it.
4. **FABs are emoji only on phones** (the text label is for screen readers).
5. **There is no first-run or "seen" mechanism** anywhere in the client.

## Decisions

| Question | Decision |
|---|---|
| Overall format | **A short welcome sheet plus one-time contextual tips.** The sheet is shown once after sign-in. Each tip appears the first time the user meets its feature. Both can be replayed from the account panel. |
| Not chosen | A coach-mark tour with text bubbles anchored to buttons and a heavy dark overlay (FABs come and go, so anchors break; it hides the map; text length differs a lot across en / zh-TW / ja; focus handling is hard). A sample or demo trip (the seeded demo accounts already tell a full story; real accounts get better empty states instead). |
| Visual focus (added after the first build, from team feedback) | **A ring plus a light dim.** While a card or tip is up, the real UI it talks about gets a pulsing ring and the rest of the screen is dimmed a little (about 25 %). The text stays in the sheet or tip card; nothing is anchored to the target, and everything stays clickable. Both the welcome cards and the tips use it. |
| Card 2: how unlocking looks | **A looping simulation on the map**, labelled "Example": a "you" dot walks into a locked gem's dashed circle, the "?" turns into a revealed pin and "Unlocked!" pops up. It sits on the visible part of the map while card 2 is up and is removed afterwards. It always plays (a real locked gem cannot be shown unlocking), so no feature needs to mark its pins. |
| First 60 seconds | Three cards: **two modes**, **details unlock on site**, **Local / Traveler**. |
| Location simulator | **Never taught.** It exists only in the development build. "Walk there and it unlocks" is shown instead by a small on-map simulation on card 2 (see Spotlight). An earlier `move` tip that pointed at the simulator was dropped. |
| Home area | **A reminder, not a form.** Card 3 tells the user that setting a home area makes them a local there, where to do it (profile, account menu) and that it is optional. Some people only use Stratum when they travel and do not want to give a home. No picker opens from onboarding, and onboarding never writes `me`. |
| Home picker (profile) | The profile's "Use my position" takes the **simulator** position, which for a new user is the default spot (Shimokitazawa), so everyone who tapped it would live there. In the build PR the profile offers **pick on the map** and **use my real location (GPS)** instead (a small change in `session/profile.js`). |
| "Seen" state | **localStorage, on the device.** Real accounts: one record per account (keyed by `me.id`). **Demo accounts share one record per device**, so a presenter switching between `an`, `mika`, ... sees the sheet and each tip once. No server cost, no migration, no API change. Downside: a new device or cleared storage shows it again, and it can be skipped. |

## Content

### Welcome sheet (first 60 seconds)

Three cards, each a title and two or three short sentences. Card 3 has three variants: a member gets `card3.body` followed by `card3.noHome` or `card3.hasHome` (from `me.home_label`); a merchant gets `card3.merchant` instead of both. The last card's button is **Start exploring**.

### Contextual tips (learn when you meet it)

One small card each, shown once (per account, or per device for demo accounts). At most one tip at a time; a second waits until the first is dismissed.

| Id | Shown when | Who triggers it |
|---|---|---|
| `footprints` | First entry into Footprints mode | onboarding itself (`mode:changed`) |
| `chat` | First time the area chat panel opens | chat (`onboarding:moment`) |
| `stamps` | First time the ★ stamp button appears | stamps (`onboarding:moment`) |

Already covered by existing text, so no tip: the hidden gem card, the capsule lock card, the import dialog (on-device reading, nothing uploaded yet, visibility per trip), the capsule "Public" hint, the pop-up chat form, and ➕ for a traveler (`discover.spot.notLocal` already says to set a home area).

### Copy

Terms follow the existing dictionaries: Discover 探索 / 探す, Footprints 足跡 / 足あと, hidden gem 私房景點 / 穴場, time capsule 時空膠囊 / タイムカプセル, Local 在地人 / 地元, Traveler 旅人 / 旅行者, Merchant 商家 / お店, area chat 地區聊天 / エリアチャット, pop-up chat 限時聊天 / 期間限定チャット, stamps 集章 / スタンプ, location simulator 位置模擬 / 位置シミュレーター, home area 居住區域 / 自宅のエリア. `{home}` is `me.home_label`.

| Key | en | zh-TW | ja |
|---|---|---|---|
| `onboarding.welcome.title` | Welcome to Stratum | 歡迎來到 Stratum | Stratum へようこそ |
| `onboarding.card1.title` | Two maps in one | 一張地圖，兩種玩法 | 1つの地図、2つの楽しみ方 |
| `onboarding.card1.body` | 🧭 Discover is everyone's map: spots that locals and shops recommend, reviews and the area chat. 👣 Footprints is yours: your trips, your friends' trips and time capsules. | 🧭 探索是大家共用的地圖：在地人和商家推薦的地點、評論，還有地區聊天。👣 足跡是你自己的：你和朋友的旅程，以及時空膠囊。 | 🧭 探すはみんなの地図。地元の人やお店のおすすめ、レビュー、エリアチャットがあります。👣 足あとはあなたの地図。あなたと友だちの旅、そしてタイムカプセル。 |
| `onboarding.card2.title` | Look anywhere, unlock on site | 哪裡都能看，到現場才解鎖 | どこでも見られる、開くのは現地で |
| `onboarding.card2.body` | You can explore the whole map from home. Hidden gems, friends' trails and capsules only open when you get there, and they stay open after that. | 整張地圖在家就能逛。私房景點、朋友的足跡和時空膠囊，要走到現場才會打開；打開之後就一直是你的。 | 地図は家からでも自由に見られます。穴場、友だちの足あと、タイムカプセルは現地に行くと開き、その後もずっと開いたままです。 |
| `onboarding.card2.example` | Example | 示範 | 例 |
| `onboarding.card2.unlocked` | Unlocked! | 解鎖了！ | 解除！ |
| `onboarding.card3.title` | Local or traveler? | 在地人還是旅人？ | 地元？それとも旅行者？ |
| `onboarding.card3.body` | Near home, or somewhere you go often, you're a 🏠 Local; anywhere else, a 🧳 Traveler. It only shows on your reviews and chat messages. | 在家附近或常去的地方，你是 🏠 在地人；其他地方是 🧳 旅人。這只會顯示在你的評論和聊天訊息上。 | 自宅の近くやよく行く場所では 🏠 地元、それ以外では 🧳 旅行者。表示されるのはあなたのレビューとチャットだけです。 |
| `onboarding.card3.noHome` | Want to be a local near home? Set a home area in your profile (account menu, top right). It's optional and nobody else sees it. Just here to travel? Skip it. | 想在家附近當在地人？可以在個人資料（右上角帳號選單）設定居住區域。這是選填的，其他人看不到。只是來旅行的話，不設也沒關係。 | 地元として参加したいなら、プロフィール（右上のアカウントメニュー）で自宅のエリアを設定できます。任意で、ほかの人には見えません。旅行だけなら設定しなくて大丈夫です。 |
| `onboarding.card3.hasHome` | Your home area is {home}, so you're a local around there. | 你的居住區域是 {home}，所以在那一帶你是在地人。 | 自宅のエリアは {home} なので、その周辺ではあなたは地元です。 |
| `onboarding.card3.merchant` | Shop accounts always show as 🏪 Merchant. Add your recommendations in the merchant console (account menu). | 商家帳號一律顯示為 🏪 商家。可以在商家後台（帳號選單）新增你的推薦。 | お店のアカウントはいつも 🏪 お店と表示されます。おすすめはお店の管理画面（アカウントメニュー）から追加できます。 |
| `onboarding.next` | Next | 下一步 | 次へ |
| `onboarding.back` | Back | 上一步 | 戻る |
| `onboarding.skip` | Skip | 跳過 | スキップ |
| `onboarding.done` | Start exploring | 開始探索 | さっそく探す |
| `onboarding.progress` | Step {n} of {total} | 第 {n} 步，共 {total} 步 | {total} 中 {n} |
| `onboarding.tip.footprints` | All / Friends / Me picks whose trails and capsules you see. Your trips are shared with friends (you can make any trip private), and they only see the parts near them. Strangers only see capsules you make public. | 「全部／朋友／我」決定要看誰的足跡和膠囊。你的旅程預設給朋友看（每一趟都可以改成只有自己），而且他們只看得到自己附近的部分。陌生人只看得到你設為公開的膠囊。 | 「すべて／友だち／自分」で、だれの足あととカプセルを表示するか選べます。あなたの旅は友だちに共有されます（旅ごとに非公開にもできます）が、友だちに見えるのは近くの部分だけ。知らない人に見えるのは、公開にしたカプセルだけです。 |
| `onboarding.tip.chat` | Each ward has its own chat room: walk into the next ward and you're in a new room. Every message shows a Local / Traveler / Merchant badge. Pop-up chats disappear, messages and all, when time runs out. | 每個區都有自己的聊天室，走到隔壁區就會換到新的聊天室。每則訊息都會標示在地人／旅人／商家。限時聊天時間一到，連同訊息會整個消失。 | 区ごとにチャットルームがあり、隣の区に入ると新しいルームに切り替わります。メッセージには地元／旅行者／お店のバッジが付きます。期間限定チャットは時間になると、メッセージごと消えます。 |
| `onboarding.tip.stamps` | You're in a stamp area! Stamps hide at the spots people love most. Walk within 150 m of one to collect it. Tap ★ to see your progress. | 你進入集章區了！章藏在大家最愛的地點，走到 150 公尺內就能收集。點 ★ 查看進度。 | スタンプエリアに入りました！スタンプはみんなに愛される場所に隠れています。150 m 以内まで近づくと集められます。★ で進み具合を確認できます。 |
| `onboarding.tip.dismiss` | Got it | 知道了 | OK |
| `onboarding.help.group` | Help | 說明 | ヘルプ |
| `onboarding.help.replay` | How Stratum works | Stratum 怎麼玩 | Stratum の使い方 |
| `onboarding.help.resetTips` | Show tips again | 重新顯示提示 | ヒントをもう一度表示 |
| `onboarding.help.tipsReset` | Tips will show again | 提示會再次出現 | ヒントがまた表示されます |

### Empty states that teach (small copy changes in their own features)

- **Footprints with no trips** (every new account): the line becomes a **⬆ Import a trip** button (footprints owns the import dialog) plus "Add friends in the account menu to see their trips here." Features cannot open each other's panels, so friends get a pointer, not a button.
- **Discover with nothing nearby:** keep `discover.nearby.emptyHint`, which already points at the simulator presets.

### Never taught

The location simulator (development build only), the language switch (on the sign-in wall and in the account panel), category chips, ◎, the review form, demo account switching, shop sign-up (has its own intro), the event-duration slider, My stamps (has its own intro).

## Presentation

### Welcome sheet

- Uses `ui.openPanel`: a bottom sheet on phones, the right-hand panel on desktop. On phones it takes **at most about 45 % of the height**, so the map (and the user's pin) stays visible above it.
- Pager dots, **Next** / **Back**, and a **Skip** button visible on every card. Closing the panel (✕, Escape, swipe down) counts as skipped. Skipped and finished are both stored as seen.
- Shown after the first `position:changed {source:'init'}`, so the map is already drawn behind it, and only when no other panel is open (the sign-in wall's "Email confirmed" flow, for example).

### Tips

- A non-modal card in a fixed slot just below the mode toolbar, full width on phones and narrow on desktop. Tips are **not** anchored to the button they talk about, so a FAB that moves or disappears cannot break them.
- Dismissed by **Got it**. A tip also closes when the user changes mode, but not when a panel opens (two tips are triggered by opening one). It does not time out (people read at different speeds). It counts as seen once shown.

### Spotlight (visual focus)

| Shown | Ringed | Found by |
|---|---|---|
| Card 1 | The mode switch | `#mode-switch` (shell) |
| Card 2 | The unlock simulation | onboarding's own marker (`demo.js`) |
| Card 3 | Role chip and avatar | `#role-slot`, `#account-slot` (shell) |
| Tip `footprints` | All / Friends / Me | `data-onboarding-target="footprintsScope"` (footprints) |
| Tip `stamps` | The ★ button | `[data-fab="stamps"]` (core FAB id) |
| Tip `chat` | Nothing: the chat panel is already open | |

- One fixed layer just below panels: a full-screen SVG mask dims everything except holes around the targets and the tip card; each target gets a ring that follows the element's own corner radius (round FABs get round rings). `pointer-events: none`, so the map and the ringed control keep working.
- The layer follows its targets every animation frame while it is up (the map pans, panels open). A target that is hidden or covered (checked with `elementFromPoint`, e.g. a FAB under a bottom sheet) is skipped; with no target in view nothing is dimmed.
- With `prefers-reduced-motion`, the ring does not pulse, the dim does not fade in, and the simulation holds still on its end state (you inside the circle, the gem revealed).

### Replay

- An account-panel entry (`ui.addAccountItem`, group "Help"): **❓ How Stratum works** reopens the welcome sheet; a second line, **Show tips again**, clears the seen tips (for this account, or for every demo account on this device).

### Accessibility

- The sheet is a `ui.openPanel` panel (`role="dialog"`, `aria-labelledby` its title). Focus goes to **Next** when it opens and back to where it was afterwards; the buttons are relabelled, not rebuilt, so focus stays put while the cards change. The card is a polite live region, with a screen-reader-only "Step n of 3". Escape skips it. Every control is a real `<button>`.
- Tips use `role="status"` inside a polite live region, so screen readers read them, and they **never take focus**.
- With `prefers-reduced-motion`, the cards switch without sliding and tips appear without animation (the base CSS already has a reduced-motion block).
- Contrast and tap sizes follow `tokens.css`; tap targets at least 44 px.
- All text goes through `t('onboarding.*')` in en, zh-TW and ja; emoji are decoration (`aria-hidden`) next to the words, never instead of them.

## Implementation

- New feature `web/js/features/onboarding/` (`index.js`, `welcome.js`, `tips.js`, `i18n.js`) and `web/css/features/onboarding.css`, initialized **last** in `main.js` (a shared file: call it out in the PR).
- **Seen state:** one store key, `onboarding.seen`, added to `store.persistKeys` and keyed by account like other per-account preferences: `{[recordId]: {v: 1, welcome: true, tips: {chat: true, ...}}}`. `recordId` is `me.id` for a real account and `"demo"` for every demo account. Raising `v` re-shows the welcome sheet after a big change; new tips just get new ids.
- **Telling demo accounts apart:** `UserMe` has no demo flag. In demo mode the onboarding feature reads `GET /auth/demo-accounts` once (a 404 means demo login is off, so every account is real) and treats `me.id` in that list as a demo account. Until it answers, nothing is shown.
- **Triggers without cross-feature imports** (ARCHITECTURE §5): the onboarding feature listens to standard events it can read itself (`mode:changed` for `footprints`, `session:changed` to reload per-account state). For moments only another feature knows about (a locked item opened, chat opened, stamp button shown), that feature emits a new event, `onboarding:moment {id}`, and the onboarding feature decides whether to show anything. A feature never checks seen state itself. The new event goes into ARCHITECTURE §5 "Standard events" in the same PR.
- Onboarding only **points** at the home setting (card 3 text), so it needs no picker of its own and no event to the session feature. Separately, `session/profile.js` swaps "Use my position" (the simulator position) for "Use my real location" (one `navigator.geolocation.getCurrentPosition`, like the simulator's GPS button) next to "Pick on the map"; new i18n keys in the session dictionary.
- No backend change, no migration, no API change.
- Checks: `scripts/check_js.py` (ES2018), `scripts/check_i18n.py` (same keys in the three languages); walk the flow on a phone-sized viewport with a stubbed sign-in, since signing in writes a session row to the shared database.

## Open points

None left for the design. Settled with the owner on 2026-12-19: the copy above, demo accounts share one record per device, home is a reminder only (no picker in onboarding), the profile drops the simulator-based "Use my position", and the simulator tip is text only. Copy can still be polished while building.
