# 協作指南（Contributing）

先讀 [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)（架構與跨模組約定）與 [`docs/API.md`](docs/API.md)（API 合約）。

## 1. 所有權（Ownership）

以「功能」切分，前後端同名，通常一人（或一組）負責一個功能：

| 區塊 | 後端 | 前端 | 備註 |
|---|---|---|---|
| 帳號／角色／位置模擬 | `backend/app/features/users/`、`backend/app/seed/users.py` | `web/js/features/session/`、`web/css/features/session.css` | 角色判斷 `role_service.py` |
| 探索（推薦、評論、商家） | `backend/app/features/discover/` | `web/js/features/discover/`、`web/css/features/discover.css` | |
| 附近群聊 | `backend/app/features/chat/` | `web/js/features/chat/`、`web/css/features/chat.css` | WebSocket `ws.py` |
| 足跡 | `backend/app/features/footprints/` | `web/js/features/footprints/`、`web/css/features/footprints.css` | 匯入格式 `parsers.py`、範例檔 `samples/` |
| 時空膠囊 | `backend/app/features/capsules/` | `web/js/features/capsules/`、`web/css/features/capsules.css` | |
| **共用區（core）** | `backend/app/core/`、`main.py`、`seed/__init__.py`、`db/migrations/` | `web/index.html`、`web/js/main.js`、`web/js/core/`、`web/js/i18n/core.js`、`web/css/{tokens,base,shell}.css` | 修改需在 PR 說明標註，並通知所有人 |
| 文件 | `docs/`、`README.md`、`CONTRIBUTING.md` | | 跨模組約定改動要先改文件 |

功能之間**不要互相 import**：後端只依賴 `core/`（以及 `users` 匯出的 `role_service`、`service.friend_ids()`）；前端只透過 `init(ctx)` 拿到的 `ctx` 使用 core，功能間溝通用 `events`（標準事件見 ARCHITECTURE §5）與 `store`。

## 2. 流程：API-first

1. **先改合約**：新增／改動端點或回傳欄位 → 先改 `docs/API.md`（必要時 `docs/ARCHITECTURE.md`），在 PR 或 issue 中讓前後端 owner 確認。
2. 後端實作 + 測試（`backend/tests/test_<feature>.py`）。
3. 前端實作（只能依賴 API.md 寫的欄位）。
4. 跑完測試與 JS 檢查再開 PR。

### 分支命名

`feature/<area>-<desc>`，例如 `feature/discover-photo-upload`、`feature/chat-typing-indicator`。修 bug 用 `fix/<area>-<desc>`，文件用 `docs/<desc>`。

### PR checklist

- [ ] `python -m pytest backend/tests -q` 全過
- [ ] `python scripts/check_js.py` 全過（ES2018）
- [ ] API 形狀有變 → `docs/API.md` 已更新
- [ ] 動到共用區（core / index.html / main.js / migrations）→ PR 說明已標註
- [ ] 新增 UI 文字都有 `zh-TW` 與 `en` 兩種翻譯
- [ ] 使用者產生的文字只用 `textContent` / `dom.h()` 插入
- [ ] seed 仍是 idempotent；新的固定 seed ID 已寫進 ARCHITECTURE §6
- [ ] 在瀏覽器實際走過一次相關流程（`STRATUM_RESET_DB=1 python run.py`）

## 3. 新增一個功能（end-to-end）

以 `photos` 為例：

**後端**
1. 建 `backend/app/features/photos/`：`__init__.py`、`router.py`（`router = APIRouter(prefix="/photos", tags=["photos"])`）、`service.py`（所有 SQL 放這裡）、需要時 `schemas.py`（pydantic models）與 `seed.py`（`def seed(conn)`，表格有資料就跳過）。
2. 在 `backend/app/main.py` 的 `FEATURE_ROUTERS` 加上 router；有 seed 的話加進 `backend/app/seed/__init__.py` 的 `SEEDS`（注意順序）。
3. 需要新資料表 → 新增 migration（見下節）。
4. 寫 `backend/tests/test_photos.py`，使用 `conftest.py` 的 `client`、`auth`、`db` fixture。測試共用同一個 session DB，改了資料要自己清掉。

**前端**
1. 建 `web/js/features/photos/index.js`（`export function init(ctx) {...}`）與 `i18n.js`（`registerMessages({'zh-TW': {...}, en: {...}})`，key 以 `photos.` 開頭）。
2. 在 `web/js/main.js` 的 `FEATURES` 加入；樣式寫在 `web/css/features/photos.css`（class 前綴 `.photos-`），並在 `web/index.html` 加 `<link>`。
3. 地圖圖層用 `ctx.map.layer('photos')`，在 `mode:changed` 時自行 add/remove；按鈕用 `ctx.ui.addFab({..., modes: ['discover']})`；面板用 `ctx.ui.openPanel()`。
4. 資料變動後 `ctx.events.emit('data:changed', {kind: 'photos'})`。

## 4. 新增 migration

- **不要修改已合併的 migration**（包含 `001_init.sql`）。
- 新增 `backend/app/db/migrations/00N_<desc>.sql`（流水號遞增），用 `CREATE TABLE IF NOT EXISTS` / `ALTER TABLE ... ADD COLUMN`。
- `core/db.migrate()` 依檔名順序執行，並記錄在 `schema_migrations` 表，每個檔只跑一次。
- 本機測試：`STRATUM_RESET_DB=1` 重建；同時確認在「舊 DB 上直接啟動」也能升級。
- 更新 `docs/ARCHITECTURE.md`（如果影響其他功能）。

## 5. 程式風格

**共通**
- 小函式、短註解（寫「為什麼」，不寫「做什麼」）。
- ID 用 `core.ids.new_id("xxx")`；時間一律 UTC ISO8601 結尾 `Z`（`now_iso()`）；距離單位公尺。
- 錯誤回 `{"detail": "..."}`，狀態碼依 API.md 開頭的規則。

**後端（Python）**
- `router.py` 只處理 HTTP／驗證／權限，SQL 與商業邏輯放 `service.py`；純函式（parser、角色判斷）要能單獨測試。
- 不用 ORM；用參數化查詢（`?`），不要字串拼 SQL 值。
- 取得目前使用者用 `core.security.get_current_user`；角色判斷用 `users.role_service`，不要自己重算。

**前端（JS）**
- **ES2018**：不能用 optional chaining `?.`、nullish `??`、class fields。`scripts/check_js.py` 會擋。
- 原生 ES Modules、不用框架、不用打包；Leaflet 是全域 `L`。
- **使用者內容不可用未跳脫的 `innerHTML`**，一律 `textContent` 或 `dom.h()`。
- 所有 UI 文字走 `t('<feature>.<key>')`，預設 zh-TW，必須同時提供 en。複數可用 `<key>_one`。
- 共用 state key 見 ARCHITECTURE §5；功能自己的 key 加前綴（`discover.category`）。
- CSS 用 `tokens.css` 的變數，class 加功能前綴。

## 6. 測試

```powershell
.\.venv\Scripts\python -m pytest backend/tests -q                 # 全部
.\.venv\Scripts\python -m pytest backend/tests/test_capsules.py -q  # 單一功能
.\.venv\Scripts\python scripts\check_js.py                         # 前端語法
```

- 測試使用 `conftest.py` 建立的暫存 DB，自動關閉群聊自動回覆；**絕不碰** `backend/stratum.db`。
- 跟時間有關的邏輯（例如膠囊 `open_at`）用 monkeypatch 時鐘，不要依賴今天的日期。
- 新功能至少要測：正常路徑、權限（401/403/404）、回傳欄位名稱符合 API.md。
