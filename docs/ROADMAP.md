# Roadmap：從 prototype 到正式網頁＋App

目前狀態：零建置的網頁 prototype（FastAPI + SQLite + 原生 ES Modules），API 已版本化為 `/api/v1`。以下依大致優先順序排列；每一項開工前先在 `docs/API.md` / `docs/ARCHITECTURE.md` 寫好約定。

## 1. 網頁 → App

1. **PWA**：已有 `manifest.webmanifest`；補 service worker（離線殼、地圖圖磚快取）、安裝提示、theme-color 跟著模式變色。
2. **App 外殼**（二選一，兩者都共用同一套 `/api/v1`）：
   - **Capacitor** 包現有 web：最快上架，可用原生定位、推播、檔案選取。
   - **React Native / Flutter** 重寫 UI：體驗最好，後端與 API 合約不變。
3. API 契約測試：把 API.md 的欄位做成 OpenAPI／JSON schema 檢查，前後端與 App 共用。

## 2. 帳號與驗證

- 取代 demo-login：OAuth（Google / Apple / LINE）或手機號碼 OTP；token 改為可撤銷、有效期限的 session / JWT。
- 好友邀請與好友管理 UI（目前好友關係只來自 seed）。
- 「家」的設定與修改流程（目前來自 seed）。

## 3. 位置可信度與防偽

- 現在位置由客戶端傳入（位置模擬器）。正式版需：伺服器端合理性檢查（速度、跳躍距離）、行動裝置原生定位、可疑行為標記。
- 在地人判斷要能抗刷：例如「常去地點」需要長期且連續的定位資料，不能只靠匯入檔。
- 膠囊解鎖、評論角色快照都要以伺服器信任的位置為準。
- 評論的 `author_role` 目前依「評論者送出的 lat/lng」判定（API.md），跟地點本身無關：人在東京也能以 local 身分評論京都的地點。需決定：改成「對這個地點而言是否在地」（以地點座標判定），或拒絕／標記離地點太遠的評論（需改 API 合約）。

## 4. 足跡隱私

- 足跡與膠囊內容加密儲存（至少 at-rest；評估端對端）。
- 保留期限與一鍵刪除／匯出（個資法、GDPR）。
- 細緻分享：指定好友、時間範圍、模糊化「家」附近的點、延遲公開。
- 匯入檔大小限制在 request 層就擋（目前只在解析後限制點數）。
- 真實的 Google 匯出常是多年完整紀錄：匯入時要能選日期範圍／旅程（只分享那趟旅行，而不是整個生活圈與住家），超過 `MAX_POINTS` 的檔案可只取選定範圍。前端 `GET /footprints` 目前不帶 bbox、每條 trail 抽樣 1500 點（visit 全保留，visit 太多時路徑點會被擠掉）；應改成依視窗 bbox 載入、`moveend` 重抓、在 bbox 內分段抽樣。
- 群聊位置隱私：`GET /chat/nearby` 目前不需登入，且每則訊息回傳精確 lat/lng + 作者 id，可被用來追蹤某人的位置。正式版應要求登入，並只回 `distance_m`／`area_label`（或約 500 m 粒度的座標）——需改 API 合約（ChatMessage）。

## 5. 自動足跡與推播

- 背景定位（App）自動記錄足跡，取代手動匯入；注意電量與權限說明。
- 推播：接近好友的膠囊、膠囊到了 `open_at`、有人在你的膠囊留言、附近群聊有人回覆。

## 6. 商家

- 商家申請、身分／店面驗證、審核流程。
- 曝光方案與計費（訂閱或成效計價），後台成效報表（曝光、點擊、評論）。
- 推薦內容支援照片上傳（物件儲存 + CDN）、營業時間。

## 7. 內容治理

- 檢舉（評論、群聊、膠囊留言）、封鎖使用者、管理後台。
- 自動過濾（垃圾訊息、個資外洩）、頻率限制。

## 8. 多語系

- UI 已有 zh-TW / en 架構；加入日文、韓文。
- 使用者內容（評論、群聊）提供自動翻譯，保留原文。

## 9. 基礎設施與擴充

- **資料庫**：SQLite → **PostgreSQL + PostGIS**（地理索引、半徑查詢、足跡線段）；migration 工具化（例如 Alembic，或沿用 SQL 檔流水號）。
- **群聊擴充**：目前 WebSocket ConnectionManager 在單一 process 記憶體中；多 worker／多機需要 **Redis pub/sub**（或同等）做訊息 fan-out 與線上人數（presence）。
- 刪除 prototype 專用程式：`chat/demo_autoreply.py`、位置模擬器。
- 觀測性：結構化 log、錯誤追蹤、指標；CI（pytest、check_js、lint）。
- 地圖圖磚改用有 SLA 的供應商或自架。
