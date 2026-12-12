# Stratum API 合約（v1）

- Base：`/api/v1`。啟動後可看自動產生的 OpenAPI：`http://127.0.0.1:8000/docs`。
- 需登入的端點標 🔒：`Authorization: Bearer <token>`，未登入回 401。
- 時間：UTC ISO8601，結尾 `Z`。距離單位公尺，整數（`round`）。
- 錯誤：`{"detail": "<message>"}`；400 參數錯誤、401 未登入、403 無權限／被鎖、404 不存在、422 驗證失敗（FastAPI 預設）。

## 共用物件

```jsonc
// UserPublic
{ "id": "u_jay", "display_name": "阿哲 Jay", "avatar": "🧢", "color": "#ea580c", "account_type": "member" }

// UserMe = UserPublic +
{ "home_label": "東京・下北沢", "home_lat": 35.6618, "home_lng": 139.6675, "bio": "..." }

// Context（角色判斷結果）
{ "role": "local" | "traveler" | "merchant",
  "reason": "home" | "frequent" | "away" | "merchant",
  "area_label": "京都・出町柳",
  "distance_from_home_m": 371234,       // merchant 或無 home 時為 null
  "home_label": "東京・下北沢" }
```

---

## users（`features/users`）

| Method | Path | 說明 |
|---|---|---|
| GET | `/health` | `{"status":"ok","version":"0.2.0"}` |
| GET | `/auth/demo-accounts` | `{"accounts": UserPublic[]}`（示範用帳號切換清單，member 在前） |
| POST | `/auth/demo-login` | body `{"user_id":"u_an"}` → `{"token": "...", "user": UserMe}`；不存在 404 |
| GET 🔒 | `/me` | `UserMe` |
| GET 🔒 | `/me/context?lat=&lng=` | `Context` |
| GET 🔒 | `/me/friends` | `{"friends": UserPublic[]}` |
| GET | `/presets` | `{"presets":[{"id","label","lat","lng"}]}` |
| GET | `/areas/label?lat=&lng=` | `{"area_label": "..."}` |

## discover（`features/discover`）— 在地推薦

```jsonc
// Place
{ "id": "plc_…", "name": "鴨川三角洲的跳烏龜石", "category": "nature",
  // category ∈ food | cafe | nature | culture | shop | nightlife | stay | other
  "description": "在地人的私房說明…", "lat": 35.03, "lng": 135.772,
  "area_label": "京都・出町柳", "hidden_gem": true, "tags": ["清晨","免費"],
  "photo_url": null,
  "merchant": { "id": "m_kamo", "name": "鴨川手沖咖啡", "category": "cafe" },
  "distance_m": 120,                        // 有傳 lat/lng 才有，否則 null
  "review_summary": { "count": 5, "avg_rating": 4.6,
                      "local_count": 2, "local_avg": 4.5,
                      "traveler_count": 3, "traveler_avg": 4.67 },
  "created_at": "…Z" }

// Merchant
{ "id": "m_kamo", "owner_user_id": "u_m_kamo", "name": "鴨川手沖咖啡", "category": "cafe",
  "description": "…", "lat": 35.0295, "lng": 135.7712, "address": "…", "area_label": "京都・出町柳",
  "place_count": 3 }

// Review
{ "id": "rev_…", "place_id": "plc_…", "user": UserPublic, "rating": 5, "body": "…",
  "author_role": "local" | "traveler", "created_at": "…Z" }
```

| Method | Path | 說明 |
|---|---|---|
| GET | `/places?lat=&lng=&radius_m=8000&category=&hidden_gem=` | `{"places": Place[]}`。有 lat/lng 時只回 radius 內並依距離排序；沒有則全部。`category` 可省略。 |
| GET | `/places/{id}?lat=&lng=` | `{"place": Place, "merchant": Merchant}` |
| GET | `/places/{id}/reviews?role=all\|local\|traveler` | `{"reviews": Review[]}`（新到舊） |
| POST 🔒 | `/places/{id}/reviews` | body `{"rating":1-5,"body":"…(1-1000字)","lat","lng"}`；伺服器以 role_service 依 lat/lng 判定 `author_role`（快照）。商家帳號 403。→ `{"review": Review}` 201 |
| GET | `/merchants/{id}` | `{"merchant": Merchant, "places": Place[]}` |
| GET 🔒 | `/merchant/me` | 商家後台：`{"merchant": Merchant, "places": Place[]}`；非商家 403 |
| POST 🔒 | `/merchant/places` | body `{"name","category","description","lat","lng","hidden_gem":bool,"tags":[]}` → `{"place": Place}` 201；非商家 403 |
| PATCH 🔒 | `/merchant/places/{id}` | 部分更新同上欄位；非擁有者 403 → `{"place": Place}` |
| DELETE 🔒 | `/merchant/places/{id}` | `{"ok": true}`（同時刪除該地點的評論） |

實作細節（discover）：
- `GET /places`：lat/lng 只給一個 → 400；未知 `category` → 422（空字串 = 不篩選）；`0 < radius_m ≤ 50000`；`hidden_gem=false` 只回非私房；沒有 lat/lng 時依 `created_at` 新→舊。
- `review_summary` 的平均值四捨五入到小數 2 位；該組沒有評論時為 `null`。
- `POST /places/{id}/reviews` 檢查順序：401（未登入）→ 403（商家）→ 404（地點不存在）。
- `author_role`：先依 body 的 lat/lng 用 role_service 判定；若結果是 `local` 但 lat/lng 距離該地點超過 10 km（`discover.service.LOCAL_REVIEW_MAX_M`），改記為 `traveler`（不是「這個地方」的在地人，避免在家幫遠方地點灌在地評分）。
- `GET /merchant/me`：商家帳號但沒有 merchants 資料列 → 404。
- `PATCH /merchant/places/{id}`：欄位明確給 `null` → 422；空 body → 200 不變；改 lat/lng 時會重算 `area_label`。

## chat（`features/chat`）— 附近群聊

「附近」= 以使用者目前位置為中心、`radius_m`（預設 3000）內發送的訊息。

```jsonc
// ChatMessage
{ "id": "msg_…", "user": UserPublic, "body": "…", "author_role": "local"|"traveler"|"merchant",
  "area_label": "京都・出町柳", "lat": 35.03, "lng": 135.77,
  "distance_m": 230,            // 相對於「查詢者／接收者」的位置
  "created_at": "…Z" }
```

| Method | Path | 說明 |
|---|---|---|
| GET | `/chat/nearby?lat=&lng=&radius_m=3000&limit=50` | `{"area_label","radius_m","online_count","messages": ChatMessage[]}`（舊→新，最多 limit 筆，取最新的 limit 筆） |
| POST 🔒 | `/chat/messages` | body `{"body":"1-500字","lat","lng"}`；伺服器判定 `author_role` 快照。→ `{"message": ChatMessage}` 201，並透過 WS 廣播給範圍內的連線 |
| WS | `/chat/ws?token=…` | 見下 |

WebSocket 協定：
- client → server：`{"type":"position","lat":..,"lng":..,"radius_m":3000}`（連線後立即送，位置變更時再送）、`{"type":"ping"}`
- server → client：`{"type":"message","message": ChatMessage}`（只送給訊息位置落在該連線 radius 內者；distance_m 相對接收者）、`{"type":"presence","online_count": n}`（該連線範圍內的線上人數，位置更新或有人進出時送）、`{"type":"pong"}`
- token 無效：close code 4401（伺服器先 accept 再 close，瀏覽器才看得到 code 而不是 1006）。

實作細節（chat）：
- `GET /chat/nearby`：lat/lng 必填；`50 ≤ radius_m ≤ 50000`、`1 ≤ limit ≤ 200`，超出 422。
- `POST /chat/messages`：body 會 trim，全空白 → 422；商家可發言（`author_role="merchant"`）。
- WS：格式錯誤／未知的 client frame 直接忽略；`position.radius_m` 可省略（預設 3000，夾在 50..50000）。
- `online_count`＝已透過 WS 送過位置、且在 radius 內的不重複使用者數。
- ConnectionManager 在記憶體中，只支援單一 process（擴充見 ROADMAP）。
- `STRATUM_DEMO_AUTOREPLY=1`（預設開，測試關）：member 發問（含 `?`／`？`）約 2.5 秒後，由 3 km 內的 seed 在地人或商家自動回覆。prototype 專用（`demo_autoreply.py`）。

## footprints（`features/footprints`）— 足跡

```jsonc
// FootprintImport（匯入批次 = 一段旅程）
{ "id": "imp_…", "user": UserPublic, "title": "2023 京都秋天", "source": "google_semantic",
  // source ∈ google_semantic | google_records | google_device | google_ios | gpx | seed | manual
  "started_at": "…Z", "ended_at": "…Z", "point_count": 312, "visit_count": 14,
  "visibility": "friends" | "private", "created_at": "…Z" }

// Trail（地圖上的一條足跡）
FootprintImport + { "points": [ { "lat": 34.96, "lng": 135.77, "t": "…Z",
                                  "kind": "visit" | "path", "place_name": "伏見稻荷大社" | null } ] }
```

| Method | Path | 說明 |
|---|---|---|
| GET 🔒 | `/footprints?user_ids=u_an,u_jay&bbox=minLat,minLng,maxLat,maxLng&max_points=1500` | `{"trails": Trail[]}`。`user_ids` 預設 = 自己 + 所有好友；只能看自己的全部 + 好友 `visibility=friends` 的匯入；非好友的 id 直接忽略。bbox 過濾點，無點的 trail 不回。每條 trail 以 `max_points` 均勻抽樣（保留所有 visit 點）。 |
| GET 🔒 | `/footprints/imports` | 我的匯入：`{"imports": FootprintImport[]}` |
| POST 🔒 | `/footprints/import` | body `{"data": <Google 匯出的 JSON 或 GPX 字串>, "filename": "x.json", "title"?: "…", "visibility": "friends", "date_from"?: "2023-11-18", "date_to"?: "2023-11-20"}` → 201 `{"import": FootprintImport, "stats": {"detected_format","points","visits","paths","skipped"}}`；無法辨識格式 400 |
| PATCH 🔒 | `/footprints/imports/{id}` | `{"title"?,"visibility"?}` → `{"import": FootprintImport}`；非本人 403 |
| DELETE 🔒 | `/footprints/imports/{id}` | `{"ok": true}` |
| GET 🔒 | `/footprints/nearby-memories?lat=&lng=&radius_m=1500` | 好友（不含自己）曾在附近留下的 visit：`{"memories":[{"user":UserPublic,"import_id","import_title","place_name","lat","lng","recorded_at","distance_m"}]}`（每位好友每個 place_name 只回最近一筆，依距離排序，最多 20） |

支援的匯入格式（`parsers.py`，自動偵測）：
1. `google_semantic`：Takeout「Semantic Location History」月檔 `{"timelineObjects":[{placeVisit|activitySegment}]}`（E7 座標）
2. `google_records`：Takeout `Records.json` `{"locations":[{latitudeE7, longitudeE7, timestamp|timestampMs}]}`
3. `google_device`：Android 手機端匯出 `Timeline.json` `{"semanticSegments":[…], "rawSignals":[…]}`（`"35.0116°, 135.7681°"` 字串座標）
4. `google_ios`：iOS 匯出，頂層陣列 `[{startTime,endTime,visit:{topCandidate:{placeLocation:"geo:35.0,135.7"}}} | {activity:{start:"geo:…",end:"geo:…"}} | {timelinePath:[{point:"geo:…",durationMinutesOffsetFromStartTime}]}]`
5. `gpx`：GPX XML 字串（`<trkpt lat lon><time>`、`<wpt>` 視為 visit）

實作細節（footprints）：
- `POST /footprints/import`：`filename` 可省略、僅供參考（格式一律由內容偵測）；`title` 空白時用日期產生預設標題；解析後 0 個可用點或超過 200,000 點 → 400。
- `date_from`／`date_to`（可省略、含當天，`YYYY-MM-DD`）：只匯入這段日期內的點（以各點經度推算的當地日期判斷），用來從多年的完整時間軸裡挑出一趟旅程，而不是把整份歷史（含住家）分享出去。200,000 點上限在篩選**之後**才檢查；範圍內沒有點 → 400；`date_from > date_to` 或格式錯誤 → 422。範圍外的點不算進 `skipped`。
- 前端用法：`GET /footprints` 一律帶目前視野（外擴）的 `bbox`，地圖移出已載入範圍或縮放差 ≥ 2 級時重抓，所以 `max_points` 的抽樣預算只花在畫面附近；「全部旅程」／「在地圖上顯示」這類需要整條範圍的動作才不帶 bbox 抓一次（`max_points=10`）算邊界。
- `PATCH /footprints/imports/{id}`：空 body → 200 不變；空白 title → 422。
- `GET /footprints`：`10 ≤ max_points ≤ 20000`，否則 422；bbox 格式錯誤或超出範圍 → 400。
- `GET /footprints/nearby-memories`：`0 < radius_m ≤ 50000`，否則 422；沒有 place_name 的 visit 以約 10 m 取整的座標分組。
- 時間含毫秒，例如 `2023-11-19T05:25:00.000Z`。
- 匯入／刪除足跡可能改變「常去地點」角色判斷，前端收到 `data:changed {kind:'footprints'}` 時會重抓 `/me/context`。

## capsules（`features/capsules`）— 時空膠囊

解鎖規則：使用者目前位置與膠囊距離 ≤ `unlock_radius_m`，且（若有 `open_at`）現在時間 ≥ `open_at`。**作者本人也一樣要回到現場才看得到內容**（這是膠囊的意義）。可見範圍：自己的全部 + 好友 `visibility=friends` 的。

```jsonc
// CapsuleSummary
{ "id": "cap_…", "user": UserPublic, "title": "給下次來伏見的你", "place_label": "千本鳥居旁的小路",
  "lat": 34.967, "lng": 135.7727, "unlock_radius_m": 150, "visibility": "friends",
  "open_at": null, "created_at": "2023-11-19T…Z",
  "distance_m": 80, "is_unlocked": true, "lock_reason": null | "too_far" | "not_yet",
  "is_mine": false, "comment_count": 2, "reaction_counts": {"❤️": 2, "🥹": 1},
  "body": "…" | null }        // 未解鎖時為 null

// CapsuleDetail = CapsuleSummary + { "comments": Comment[] | [], "my_reactions": ["❤️"] }
// Comment
{ "id": "cmt_…", "user": UserPublic, "body": "…", "created_at": "…Z" }
```

| Method | Path | 說明 |
|---|---|---|
| GET 🔒 | `/capsules?lat=&lng=` | `{"capsules": CapsuleSummary[]}`（依距離排序） |
| GET 🔒 | `/capsules/{id}?lat=&lng=` | `{"capsule": CapsuleDetail}`；未解鎖時 body=null、comments=[]；看不到（非好友/私密）404 |
| POST 🔒 | `/capsules` | body `{"title":"1-80","body":"1-2000","lat","lng","place_label"?,"unlock_radius_m":50-1000(預設150),"visibility":"friends"\|"private","open_at"?:ISO}` → 201 `{"capsule": CapsuleDetail}`（以建立時的位置計算解鎖狀態） |
| DELETE 🔒 | `/capsules/{id}` | 只有作者；`{"ok": true}` |
| POST 🔒 | `/capsules/{id}/comments` | body `{"body":"1-500","lat","lng"}`；需已解鎖，否則 403 → 201 `{"comment": Comment}` |
| POST 🔒 | `/capsules/{id}/reactions` | body `{"emoji":"❤️","lat","lng"}`（emoji ∈ ❤️ 🥹 😂 🙌 🌸）切換開關；需已解鎖 → `{"reaction_counts":{…},"my_reactions":[…]}` |

實作細節（capsules）：
- `GET /capsules`、`GET /capsules/{id}`：lat/lng 必填（缺少或超出範圍 422）。
- 看不到的膠囊一律 404（不洩漏存在）；看得到但不是作者時 `DELETE` → 403。
- 同時「太遠」且「未到 open_at」時 `lock_reason="too_far"`。
- 未解鎖時仍回 `comment_count`、`reaction_counts`、`my_reactions`；只隱藏 `body` 與 `comments`。
- 建立時 `open_at` 可為過去時間；只有日期（`2099-01-01`）也接受，存成 UTC ISO（毫秒 + Z）。`place_label` 可省略（≤80），預設為 `area_label_for(lat,lng)`。商家帳號也可建立膠囊。
- 膠囊與留言沒有 `author_role`（角色差異只出現在評論與群聊）。
