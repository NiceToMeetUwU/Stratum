# Google 地圖時間軸範例檔

這個資料夾裡的檔案可以直接拿來測試「👣 足跡 → ⬆ 匯入足跡」。所有座標、時間都是示範用的假資料（路線大致沿著真實街道），店名與旅館為虛構。

後端解析器在 `backend/app/features/footprints/parsers.py`，會**自動偵測格式**，不需要選檔案類型。

## 檔案說明

| 檔案 | 格式（`detected_format`） | 內容 |
|---|---|---|
| `jay_kyoto_2023_semantic.json` | `google_semantic` | **主要示範資料**：阿哲 2023/11/18–11/20 的京都三天兩夜。京都車站 → 東本願寺 → 鴨川 → 京都塔；花見小路 → 八坂神社 → 二年坂 → 清水寺 → 東福寺 → 伏見稻荷（千本鳥居、四ツ辻、一ノ峰山頂步道）→ 鴨川河岸 → 先斗町；下鴨神社 → 鴨川三角洲 → 錦市場 → 天龍寺 → 嵐山竹林 → 渡月橋。共 26 個停留點（`placeVisit`）與步行／公車／電車路段（`activitySegment`，含 `waypointPath`，稻荷山步道與竹林另含帶時間的 `simplifiedRawPath`）。seed 會用它建立 `u_jay` 的「2023 京都秋天」。 |
| `sample_records.json` | `google_records` | 舊版 Takeout 的 `Records.json`：2019 年櫻花季從銀閣寺沿哲學之道走到南禪寺的原始 GPS 點。前半段用舊式 `timestampMs`（毫秒字串），後半段用 ISO `timestamp`。 |
| `sample_device_timeline.json` | `google_device` | Android 手機端匯出的 `Timeline.json`：2024/10/12 西陣 → 北野天滿宮 → 船岡溫泉 → 今宮神社。座標是 `"35.0306000°, 135.7506000°"` 這種字串，時間帶 `+09:00` 時區。包含 `semanticSegments`（visit / activity / timelinePath）與 `rawSignals`。 |
| `sample_ios_timeline.json` | `google_ios` | iOS 匯出：頂層是陣列，座標為 `geo:35.011000,135.794300`。2024/4/3 南禪寺 → 蹴上傾斜鐵道 → 平安神宮，含 `timelinePath`（`durationMinutesOffsetFromStartTime`）與會被略過的 `timelineMemory`。 |
| `sample_route.gpx` | `gpx` | 尾道坂道散步（2025/8/12）：尾道駅 → 商店街 → 千光寺公園 → 千光寺 → 貓之細道 → 坂道上的二手書店。`<trkpt>` 為路徑、`<wpt>` 視為停留點。seed 也用它建立 `u_an` 的尾道旅程。 |

> 手機端匯出（Android / iOS）的停留點只有座標和 Google 的 placeId，**沒有地點名稱**；地圖上會顯示為「停留點」。Takeout 的 Semantic Location History 與 GPX 的 `<wpt><name>` 才有名稱。

## 怎麼從 Google 地圖匯出自己的時間軸

Google 在 2024 年把時間軸改成「只存在手機上」，所以新的資料要從手機匯出；2024 年以前用 Takeout 下載過的舊檔也能用。

### Android

1. 打開手機的 **設定 › 位置 › 位置資訊服務 › 時間軸**
2. 點 **匯出時間軸資料**，選擇儲存位置
3. 會得到 `Timeline.json`（格式 `google_device`）

### iOS

1. 打開 **Google 地圖 App**，點右上角大頭貼 › **你的時間軸**
2. 點右上角 **⋯ › 設定和隱私權 › 個人內容**（或「位置資訊與隱私權設定」）
3. 點 **匯出時間軸資料**，存到「檔案」或用 AirDrop 傳到電腦
4. 會得到一個 JSON 陣列檔（格式 `google_ios`）

### 舊版 Google Takeout（2024 年以前下載的備份）

1. 到 <https://takeout.google.com>，只勾選「定位記錄（時間軸）」
2. 解壓縮後：
   - `Semantic Location History/2023/2023_NOVEMBER.json` 這類月檔 → `google_semantic`（有地點名稱，最推薦）
   - `Records.json` → `google_records`（原始 GPS 點，檔案可能很大）

### GPX

任何運動／登山 App（Strava、Garmin、YAMAP 等）匯出的 `.gpx` 都可以。

## 限制

- 單次匯入最多 **200,000** 個點；`Records.json` 太大時請先裁切時間範圍。
- 缺座標、缺時間、座標超出範圍的點會被略過，並計入回傳的 `stats.skipped`。
- 連續重複的點會被合併。
