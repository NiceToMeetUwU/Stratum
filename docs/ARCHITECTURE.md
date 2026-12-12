# Stratum 架構說明（Architecture）

> 本文件是多人協作的「單一事實來源」。改動任何跨模組的約定（資料表、API 形狀、前端 core 介面、seed ID）時，請先改這份文件與 `docs/API.md`，再改程式碼。

## 1. 產品概念

Stratum 一打開就是一張地圖，有兩種模式，可隨時切換：

| 模式 | 用途 | 資料來源 |
|---|---|---|
| 🧭 **探索 Discover**（公開） | 在地商家推薦的私房景點、評論、附近群聊 | 合作商家（商家提供在地推薦，我們提供曝光） |
| 👣 **足跡 Footprints**（私密） | 自己與朋友的旅行足跡、時空膠囊 | 使用者匯入的 Google 時間軸、使用者建立的膠囊 |

### 帳號類型與角色

- **帳號類型 `account_type`**：`member`（一般使用者）或 `merchant`（商家）。
- **情境角色 `role`**（只有 member 會變動，依「目前位置」即時判斷）：
  - `local` 在地人：在「家」附近，或在「很常去的地方」。
  - `traveler` 旅人：其他地方。
  - `merchant` 商家：商家帳號固定為此角色。
- 角色差異**只**表現在：留評論時顯示的徽章、群聊訊息顯示的徽章（以及據此做的篩選／統計）。
- 角色在寫入當下**快照**到資料（`reviews.author_role`、`chat_messages.author_role`），之後不會因使用者搬家而改變。

### 角色判斷規則（`backend/app/features/users/role_service.py`）

1. `account_type == 'merchant'` → `merchant`，reason=`merchant`
2. 與 home 距離 ≤ `HOME_RADIUS_M`（5000 m）→ `local`，reason=`home`
3. 使用者自己的 `footprint_points` 中，距離目前位置 ≤ `FREQUENT_RADIUS_M`（1500 m）的點，分布在 ≥ `FREQUENT_MIN_DAYS`（4）個不同日期 → `local`，reason=`frequent`
4. 其他 → `traveler`，reason=`away`

常數放在 `backend/app/core/config.py`。

## 2. 技術選型（刻意保持「零建置」）

- **後端**：Python 3.10+、FastAPI、SQLite（標準庫 `sqlite3`），不使用 ORM。
- **前端**：原生 ES Modules（`<script type="module">`），不需 Node / 打包工具；Leaflet 1.9（CDN）；底圖用 CARTO Voyager。
- **測試**：pytest + FastAPI TestClient。
- 之後要做 App：API-first，前端已是 mobile-first + PWA manifest；未來可用 Capacitor 包 web、或用 React Native/Flutter 重寫 UI 共用同一套 `/api/v1`。見 `docs/ROADMAP.md`。

## 3. 目錄結構（以「功能」為單位切分，方便分工）

```
stratum/
├─ run.py                         # 啟動：python run.py → http://127.0.0.1:8000
├─ requirements.txt / requirements-dev.txt
├─ docs/  ARCHITECTURE.md  API.md  ROADMAP.md
├─ CONTRIBUTING.md
├─ samples/google-timeline/      # 可拿來測試匯入的範例檔
├─ legacy/v0/                    # 舊版 prototype（僅供參考，不再維護）
├─ backend/
│  ├─ app/
│  │  ├─ main.py                 # create_app()：掛 router、靜態檔、啟動時 migrate+seed
│  │  ├─ core/                   # 跨功能共用（只有 core owner 改；改了要通知大家）
│  │  │  ├─ config.py            # 路徑、常數（半徑、門檻）
│  │  │  ├─ db.py                # get_conn()、migrate()、transaction helper、row→dict
│  │  │  ├─ ids.py               # new_id(prefix)、now_iso()
│  │  │  ├─ geo.py               # haversine_m()、bbox、downsample
│  │  │  ├─ areas.py             # 已知地區清單 + area_label_for(lat,lng) + PRESETS
│  │  │  ├─ security.py          # get_current_user / get_optional_user（Bearer token）
│  │  │  └─ schemas.py           # UserPublic 等共用 pydantic model + user_public(row)
│  │  ├─ db/migrations/001_init.sql
│  │  ├─ seed/
│  │  │  ├─ __init__.py          # run_seed(conn)：依序呼叫各 feature 的 seed
│  │  │  └─ users.py             # 使用者、好友、商家帳號（固定 ID，見 §6）
│  │  └─ features/
│  │     ├─ users/   router.py role_service.py service.py   # auth、me、context、friends、presets
│  │     ├─ discover/router.py schemas.py service.py seed.py   # 推薦地點、評論、商家後台
│  │     ├─ chat/    router.py service.py ws.py seed.py    # 附近群聊 + WebSocket
│  │     │           demo_autoreply.py                     #   prototype 專用：在地人自動回覆（STRATUM_DEMO_AUTOREPLY）
│  │     ├─ footprints/router.py schemas.py service.py parsers.py seed.py
│  │     │           routes.py                             #   足跡匯入/查詢、附近回憶；routes.py = seed 用的路線產生器
│  │     └─ capsules/router.py schemas.py service.py seed.py   # 時空膠囊、留言、反應
│  └─ tests/  conftest.py  test_users.py  test_discover.py  test_chat.py  test_footprints.py  test_capsules.py
└─ web/                          # 由 FastAPI 以靜態檔提供（/）
   ├─ index.html  manifest.webmanifest
   ├─ css/  tokens.css  base.css  shell.css  features/<feature>.css
   └─ js/
      ├─ main.js                 # 啟動流程，依序 init 各 feature
      ├─ core/  api.js store.js events.js map.js i18n.js geo.js dom.js ui.js
      ├─ i18n/  core.js           # core／app shell 的字串（"core." keys，共用區）
      └─ features/
         ├─ session/   index.js i18n.js position.js simulator.js role.js account.js
         │                                 # 帳號切換、位置模擬器、角色徽章
         ├─ discover/  index.js i18n.js shared.js toolbar.js markers.js detail.js merchant.js nearby.js console.js
         │                                 # 探索圖層、地點卡、評論、商家頁與商家後台
         ├─ chat/      index.js i18n.js view.js socket.js messages.js
         │                                 # 附近群聊面板 + WebSocket 連線
         ├─ footprints/index.js i18n.js filterbar.js trails.js memories.js mine.js importer.js format.js viewport.js
         │                                 # 足跡圖層、好友篩選、附近回憶、我的匯入、匯入
         └─ capsules/  index.js i18n.js markers.js list.js detail.js form.js util.js
                                           # 膠囊圖層、清單、詳情、建立、留言／反應
```

> 每個 feature 除了必備的 `index.js`（匯出 `init(ctx)`）與 `i18n.js`，其餘檔案由該 feature owner 自行切分；只能透過 `ctx` 使用 core，不要直接 import 其他 feature。唯一例外：feature 的 `i18n.js`（以及需要切換語言的 session）可以直接 `import { registerMessages, getLang, setLang } from '../../core/i18n.js'`（同樣的函式也在 `ctx.i18n`）。

**所有權規則**：每個 feature 資料夾（前後端各一）通常由一人負責；`core/`、`index.html`、`main.js`、`001_init.sql` 屬共用區，修改需在 PR 說明中標註。新增資料表請新增 `002_xxx.sql`，**不要改**已合併的 migration。

## 4. 後端慣例

- 所有 API 前綴 `/api/v1`，JSON in/out，錯誤用 FastAPI 預設 `{"detail": "..."}`。
- 每個 feature 的 `router.py` 匯出 `router = APIRouter(prefix="/xxx", tags=["xxx"])`，在 `main.py` 統一 `app.include_router(router, prefix="/api/v1")`。**例外**：`users`（`/health`、`/auth/…`、`/me…`、`/presets`、`/areas/…`）與 `discover`（`/places…`、`/merchants/…`、`/merchant/…`）的 router 沒有 prefix、直接掛在 `/api/v1` 下，路徑以 `docs/API.md` 為準。新 feature 請用 prefix。
- 寫入與 commit（目前有兩種寫法，**每個 service.py 的 docstring 要寫明是哪一種**）：
  - discover、chat、capsules、users：每個寫入用的 service 函式本身就是一個完整的 unit of work，**自己 `conn.commit()`**。不要把多個這種呼叫包進 `transaction()` 期待整體原子性（中途已 commit）。
  - footprints：service 函式**不 commit**，呼叫端（router、script）必須用 `with core.db.transaction(conn): ...`，否則連線關閉時寫入會遺失；seed runner 最後統一 commit。
  - 新 feature 建議用後者（router 擁有 transaction），一個 request 一個 transaction。
- 分層：`router.py`（HTTP、驗證、權限）→ `service.py`（商業邏輯 + SQL）。純函式（如 parser、角色判斷）要可單獨測試。
- DB：`core.db.get_conn()` 回傳 `sqlite3.Connection`（`row_factory=sqlite3.Row`、`PRAGMA foreign_keys=ON`）。FastAPI dependency `core.db.conn_dep` 每個 request 一個連線並在結束時關閉。
- ID：`core.ids.new_id("plc")` → `plc_` + 12 位 hex。時間一律 UTC ISO8601 字串，結尾 `Z`（`core.ids.now_iso()`）。
- 布林存 0/1，API 回傳 true/false；JSON 陣列欄位（如 `tags`）以 TEXT 存 JSON。
- 位置在 prototype 階段由客戶端傳入（位置模擬器）。正式版需改為伺服器端驗證／防偽，見 ROADMAP。
- 環境變數：`STRATUM_DB_PATH`（預設 `backend/stratum.db`）、`STRATUM_RESET_DB=1`（啟動時刪庫重建 + seed）。測試使用暫存 DB。

### 驗證（prototype）

- `POST /api/v1/auth/demo-login {user_id}` 取得 token（存於 `sessions` 表），之後 `Authorization: Bearer <token>`。WebSocket 用 query `?token=`。
- `core.security.get_current_user` → 回傳 user dict（DB row），未登入 401。
- 正式版會換成真正的註冊／OAuth；API 形狀不變。

## 5. 前端慣例

- 不使用框架，每個 feature 匯出 `export function init(ctx)`，由 `main.js` 呼叫。`ctx = { api, store, events, map, ui, t, i18n, geo, dom }`（各 core 模組；`i18n = {t, registerMessages, getLang, setLang}`）。
- **啟動順序**：`main.js` 先 `await session.init(ctx)`（登入 → 發出第一次 `session:changed`），之後才依序呼叫各 feature 的 `init(ctx)`。所以 feature **在 `init()` 裡要直接讀 `store.get().me`／`token`** 來載入使用者相關資料，`session:changed` 只用來處理之後的帳號切換。所有 feature init 完後，main.js 會發出一次 `position:changed {source:'init'}`。
- **core 介面（feature 只能依賴這些）**：
  - `api.get(path, params?)`、`api.post(path, body?)`、`api.patch(path, body)`、`api.del(path)`：自動加 `/api/v1` 前綴與 token；非 2xx 丟 `ApiError {status, detail}`。`api.wsUrl(path)` 產生含 token 的 ws URL。
  - `store`：`store.get()` 取整個 state、`store.set(partial)`、`store.subscribe(fn(state, changedKeys))` 回傳 unsubscribe。
    - 持久化：`store.persistKeys`（Set）裡的 key 會同步到 localStorage。feature 要保存自己的 key 時，在 `init()` 裡 `store.persistKeys.add('discover.category'); store.restore(['discover.category']);`。跟帳號有關的偏好請以 `me.id` 分開存（例如 `footprints.hiddenUserIds = {[meId]: [...]}`）。
    - 共用 state key：`token`、`me`（UserMe|null）、`friends`（UserPublic[]）、`position`（`{lat,lng}`）、`context`（`/me/context` 回傳）、`mode`（`'discover'|'footprints'`）、`lang`（`'zh-TW'|'en'`）、`pickingLocation`（bool）。
    - feature 自己的 state 用自己的前綴，例如 `discover.category`、`footprints.visibleUserIds`。
  - `events`：`events.on(name, fn)` 回傳 off、`events.emit(name, payload)`。標準事件：
    - `session:changed` `{me}` — 登入／切換帳號後（第一次發生在任何 feature init 之前，見上方「啟動順序」）
    - `position:changed` `{lat, lng, source}` — 位置改變（模擬器、真實 GPS、點地圖）
    - `context:changed` `{context}` — 角色／地區重新計算後
    - `mode:changed` `{mode, prev}`
    - `map:pick` `{lat, lng}` — 在 `pickingLocation` 模式點地圖時（建立膠囊／商家新增地點用）
    - `data:changed` `{kind}` — 例如 `{kind:'capsules'}` 讓相關圖層重抓
  - `map`：`map.leaflet`（L.Map 實體）、`map.registerMode({id, label, icon, accent, onEnter(), onExit()})`、`map.setMode(id)`、`map.layer(name)`（取得／建立具名 `L.layerGroup`，模式切換時由 feature 自行 add/remove）、`map.flyTo(lat,lng,zoom?)`、`map.startPick(promptText)` → Promise<{lat,lng}|null>。
  - `ui`：`ui.toast(msg, {type})`、`ui.openPanel({id, title, content, onClose, wide})`（手機為 bottom sheet、桌機為右側面板；同時只開一個）、`ui.closePanel(id?)`、`ui.openModal({title, content, onClose})`、`ui.closeModal()`、`ui.confirm(msg)` → Promise<bool>、`ui.addFab({id, icon, label, onClick, modes:['discover']})`（依模式自動顯示）、`ui.roleBadge(role)` → HTMLElement、`ui.avatar(user, size)` → HTMLElement、`ui.timeAgo(iso)` → 字串、`ui.stars(rating)` → HTMLElement。
  - `t(key, vars?)`：i18n；`registerMessages({ 'zh-TW': {...}, en: {...} })` 由各 feature 在 `i18n.js` 呼叫。key 用 feature 前綴，例如 `discover.writeReview`。
  - `dom.h(tag, attrs, ...children)` 建立元素（attrs 支援 `class`、`style`、`on:click` 等）；`dom.esc(str)` 跳脫 HTML。**插入使用者內容一律用 textContent 或 h()，不要用未跳脫的 innerHTML。**
  - `geo.distanceM(a, b)`、`geo.formatDistance(m)`。
  - 額外可用（向下相容的擴充）：`map.getMode/hasMode/listModes/cancelPick`；`ui.toastError(err)`、`ui.currentPanel()`、`ui.formatDate(iso)`、`ui.starInput(n)`；`openPanel` 回傳 `{el, body, close, setTitle}`、`openModal` 接受 `actions: Node[]`；`ui.addFab` 回傳 `{el, setBadge, setActive, remove}`；`events.once`；`geo.offsetM`；`i18n.getLang/setLang`（切語言會重新載入頁面）。
  - 被 `map.startPick` 吃掉的地圖點擊會帶 `e.handledByPick = true`，其他 Leaflet click 監聽者應忽略這種事件。
- CSS：設計 token 在 `tokens.css`（CSS 變數），feature 樣式寫在 `css/features/<feature>.css`，class 以 feature 名為前綴（`.discover-…`、`.fp-…`、`.capsule-…`、`.chat-…`）。
- 兩種模式有各自的 accent：探索 `--accent-discover`（teal）、足跡 `--accent-footprints`（暖琥珀）；`body[data-mode]` 會切換，足跡模式底圖會套上較暗的懷舊濾鏡。

## 6. Seed 資料（固定 ID，跨 feature 共用）

示範情境：使用者「小安」住東京下北沢；好友「阿哲」三年前（2023-11）去過京都，匯入了 Google 足跡並在伏見稻荷附近留了膠囊；好友「美香」住京都出町柳。

| id | 顯示名稱 | 類型 | home | 顏色 | 說明 |
|---|---|---|---|---|---|
| `u_an` | 小安 An | member | 東京・下北沢 35.6618,139.6675 | #2563eb | 主角，好友：jay、mika |
| `u_jay` | 阿哲 Jay | member | 台北 25.0330,121.5654 | #ea580c | 2023-11-18~20 京都足跡 |
| `u_mika` | 美香 Mika | member | 京都・出町柳 35.0300,135.7720 | #db2777 | 京都在地人 |
| `u_leo` | Leo | member | 大阪 34.6937,135.5023 | #16a34a | 非好友，群聊中的陌生旅人 |
| `u_m_kamo` | 鴨川手沖咖啡（店主） | merchant | 京都 | #0f766e | merchant id `m_kamo` |
| `u_m_nishijin` | 西陣町家茶房（店主） | merchant | 京都 | #7c3aed | merchant id `m_nishijin` |
| `u_m_onomichi` | 尾道坂道書房（店主） | merchant | 尾道 | #b45309 | merchant id `m_onomichi` |
| `u_m_shimokita` | 下北沢古著與唱片（店主） | merchant | 東京・下北沢 | #be123c | merchant id `m_shimokita` |

好友關係（雙向）：an–jay、an–mika、jay–mika。商家皆為虛構店家。

位置模擬器預設點（`core/areas.py` 的 `PRESETS`）：

| id | label | lat,lng |
|---|---|---|
| `home_shimokita` | 🏠 下北沢（小安的家） | 35.6618, 139.6675 |
| `kyoto_demachi` | 京都・出町柳 | 35.0300, 135.7720 |
| `kyoto_fushimi` | 京都・伏見稻荷 | 34.9671, 135.7727 |
| `kyoto_nishijin` | 京都・西陣 | 35.0335, 135.7475 |
| `onomichi` | 尾道・千光寺坂道 | 34.4090, 133.2050 |

Seed 執行順序：`users` → `discover` → `footprints` → `capsules` → `chat`。每個 seed 必須是 idempotent（表格已有資料就跳過）。

其他固定 seed ID（測試與示範會用到；seed 用可讀的固定 ID，執行期新建的資料一律用 `new_id()`）：

| 類型 | ID | 說明 |
|---|---|---|
| 足跡匯入 | `imp_jay_kyoto2023` | 阿哲 2023-11-18~20 京都（friends） |
| | `imp_an_tokyo2026` | 小安 2026 東京日常，24 天（含 7 天在吉祥寺） |
| | `imp_an_onomichi25` | 小安 2025 夏天尾道（來自 `samples/google-timeline/sample_route.gpx`） |
| | `imp_mika_kyoto` | 美香 京都日常 |
| | `imp_leo_kobe_priv` | Leo 私密匯入（任何人都看不到，用來測可見性） |
| 膠囊 | `cap_jay_fushimi` | 阿哲在伏見稻荷的膠囊（friends，示範主角） |
| | `cap_jay_demachi`、`cap_mika_delta` | 出町柳／鴨川三角洲 |
| | `cap_an_future` | 小安在家附近、`open_at` 2027-02-28T15:00Z（示範 `not_yet`） |
| | `cap_an_onomichi` | 小安在尾道 |
| | `cap_leo_demachi` | Leo（非小安好友）→ 小安看不到 |
| 地點／評論 | `plc_…`、`rev_…` | 可讀的固定 ID，例如 `plc_kamo_turtles`、`rev_kamo_turtles_1` |

注意：因為 `imp_an_tokyo2026`，**小安在 東京・吉祥寺 會被判定為在地人（reason=`frequent`）**；在渋谷等地依足跡天數而定。寫測試時不要假設她在東京任何地方都是旅人。
