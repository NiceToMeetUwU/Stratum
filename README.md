# Stratum

一打開就是一張地圖的旅行 App（目前是網頁 prototype，之後做成 App）。地圖有兩種模式，在上方切換鈕一鍵切換：

| 模式 | 公開性 | 內容 |
|---|---|---|
| 🧭 **探索 Discover** | 公開 | 合作在地商家提供的推薦與私房景點、評論（在地人 vs 旅人）、**附近群聊** |
| 👣 **足跡 Footprints** | 私密（自己＋好友） | 自己與好友匯入的 Google 時間軸足跡、附近的回憶、**時空膠囊**（回到現場才能打開、留言、按反應） |

## 帳號與角色

- **帳號類型**：一般使用者（member）與商家（merchant）。商家提供在地推薦，我們提供曝光。
- **情境角色**（只有 member 會變，依目前位置即時判斷）：
  - 🏠 **在地人**：在家 5 km 內，或在「很常去的地方」（自己的足跡在 1.5 km 內出現過 ≥ 4 個不同日期）。
  - 🧳 **旅人**：其他地方。
  - 🏪 商家帳號固定是商家。
- 角色差異**只**出現在評論與群聊的徽章（以及據此的篩選／統計）。角色在寫入當下快照，之後不會變。

## 快速開始

需要 Python 3.10+。不需要 Node 或任何打包工具。

```powershell
# Windows PowerShell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
.\.venv\Scripts\python run.py
```

```bash
# macOS / Linux
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python run.py
```

打開 <http://127.0.0.1:8000>（API 文件：<http://127.0.0.1:8000/docs>）。

- 第一次啟動會自動建立 `backend/stratum.db` 並寫入示範資料（seed）。
- 想回到乾淨的示範狀態：設定 `STRATUM_RESET_DB=1` 再啟動（PowerShell：`$env:STRATUM_RESET_DB='1'; .\.venv\Scripts\python run.py`，bash：`STRATUM_RESET_DB=1 python run.py`）。群聊 seed 的時間是相對於啟動時間，示範前建議重設一次。
- 其他環境變數：`STRATUM_DB_PATH`（換 DB 檔）、`STRATUM_DEMO_AUTOREPLY=0`（關掉群聊的示範自動回覆）。

### 測試與檢查

```powershell
.\.venv\Scripts\python -m pytest backend/tests -q   # 後端測試（使用暫存 DB，不會動到 stratum.db）
.\.venv\Scripts\python scripts\check_js.py          # 前端 JS 語法檢查（必須維持 ES2018）
```

## 5 分鐘 Demo 導覽

右上角頭像 = 帳號面板（切換示範帳號、切換 中/EN）；左下角的 📍 位置模擬器可以跳到預設地點、用方向鍵微移，或開啟「點地圖移動」（prototype 的位置由客戶端提供）。

1. **小安在家 = 在地人**：預設登入「小安 An」，位置在 🏠 下北沢。右上角徽章顯示 🏠 在地人（點它可看判斷理由）。
2. **跳到京都・伏見稻荷 = 旅人**：在位置模擬器選「京都・伏見稻荷」，地圖飛過去，徽章變成 🧳 旅人並跳出提示。
3. **切到 👣 足跡模式**：底圖變成懷舊色調，看得到好友阿哲 **2023 年**走過的京都路線；上方出現「👣 附近的回憶」卡片（阿哲三年前來過這裡）。上方的頭像列可開關每個人的足跡。
4. **打開阿哲的時空膠囊**：伏見稻荷旁的 💌 膠囊已解鎖（人在 150 m 內），點開看內容、留言、按個 🙌。換到其他地方再看，它就會鎖起來。
5. **回到下北沢看自己的膠囊**：切回「下北沢」，自己留的「給一年後的自己」顯示為 ⏳ 未到開啟時間（2027）。
6. **回到 🧭 探索**：跳到「京都・出町柳」，點地圖上的地點 → 看「在地人 vs 旅人」的評分比較、切換評論分頁；以旅人身份留一則評論。
7. **附近聊天**：按 💬 附近聊天，用「在地人＋店家」篩選（自己的訊息一律顯示）；問一句「附近有安靜的咖啡店嗎？」，幾秒後附近的在地人或合作店家（示範自動回覆）會回答。
8. **商家**：帳號面板切到「鴨川手沖咖啡（店主）」，按 🏪 商家後台 → 新增推薦地點（可在地圖上點選位置），回地圖就看得到。
9. **匯入足跡**：切回小安 → 👣 足跡 → ⬆ 匯入足跡，選 `samples/google-timeline/` 裡的任一檔案（格式自動偵測，說明見該資料夾的 README）。手機匯出的時間軸常包含好幾年，可以填「只匯入這段日期」只分享一趟旅程。🗂 我的足跡可改名、改可見範圍或刪除。

## 程式碼怎麼組織

- `backend/app/`：FastAPI + SQLite。`core/` 是共用基礎，`features/<功能>/` 各自有 `router.py`（HTTP）→ `service.py`（商業邏輯＋SQL）＋`seed.py`。
- `web/`：零建置的原生 ES Modules + Leaflet。`js/core/` 是共用介面，`js/features/<功能>/` 各自匯出 `init(ctx)`。
- 功能資料夾：`users`/`session`（帳號、角色、位置模擬）、`discover`、`chat`、`footprints`、`capsules`，前後端名稱一致，方便分工。

細節請看：

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — 架構、目錄、前後端慣例、seed 固定 ID（**跨模組約定的單一事實來源**）
- [`docs/API.md`](docs/API.md) — API 合約
- [`docs/ROADMAP.md`](docs/ROADMAP.md) — 從 prototype 到正式網頁＋App 的路線
- [`CONTRIBUTING.md`](CONTRIBUTING.md) — 分工、流程與程式風格
- `legacy/v0/` — 舊版 prototype，僅供參考
