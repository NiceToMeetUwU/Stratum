# Stratum API contract (v1)

- Base: `/api/v1`. While the server runs, the generated OpenAPI docs are at `http://127.0.0.1:8000/docs`.
- **Everyone signs in.** Every endpoint except `/health` and the `/auth/*` sign-in endpoints requires a session; they are marked 🔒. A session is the **`stratum_session` cookie** (HttpOnly, SameSite=Lax, Secure on https; set by the login endpoints below) or, for scripts and tests, `Authorization: Bearer <token>`. Without a valid session they return 401. Sessions expire after 30 days (`SESSION_TTL_DAYS`); an expired one also gets 401.
- **Cross-site protection**: a POST / PUT / PATCH / DELETE authenticated by the cookie must send the header `X-Requested-With: stratum`, otherwise 403 `"Missing X-Requested-With header"`. The web client always sends it. Bearer requests do not need it.
- Sessions come from `/auth/login`, `/auth/signup` (real accounts: a username and a password, checked by our backend against a scrypt hash, ARCHITECTURE §4 "Authentication") or, in demo mode, `/auth/demo-login`. Either way it is our own opaque session token, **only ever sent in the `Set-Cookie` header** (never in a response body); the server stores only its sha256.
- Times: UTC ISO 8601 ending in `Z`. Distances are in metres, integers (`round`).
- Errors: `{"detail": "<message>"}` with an English message. 400 bad parameters, 401 not signed in, 403 forbidden / locked, 404 not found, 409 conflict (already exists or already done), 413 request body too large, 422 validation failed, 502 Supabase Storage failed or could not be reached, 503 a feature that is not configured on this server (photos). On 422, `detail` is usually FastAPI's default list of `{loc, msg, type}`, but four semantic checks return a plain English string instead: `POST /auth/signup` with an invalid username, `POST /capsules` with an `open_at` that is not in the future, `GET /places` with an unknown `category`, and `PATCH /merchant/places/{id}` with a field explicitly set to `null`. Clients should accept both forms.
- **Developer tools**: developer-only routes (`UserMe.is_developer`, ARCHITECTURE §4 "Developer accounts") answer 403 `"Developer tools are only available to developer accounts"` to everyone else signed in (401 when signed out); no API route needs it today. Outside the API, the developer pages under `/dev/` (for example `/dev/trips.html`) answer 404 unless the request carries a developer's session.
- Request body limit: a request body larger than 64 KB (`MAX_REQUEST_BODY_BYTES`) gets 413 `{"detail": "Request body is too large (limit 64 KB)."}`, whether it is sent with `Content-Length` or chunked. Two routes take more, and only with a live session (Bearer or cookie): `POST /capsules` up to 9 MB (a photo) and `POST /footprints/import` up to 100 MB. Without one, a body above 64 KB to those routes gets 401 `{"detail": "Not authenticated"}` before it is read; above the route's own limit it gets 413 with that limit.

## Shared objects

```jsonc
// UserPublic
{ "id": "u_jay", "display_name": "Jay", "avatar": "🧢", "color": "#ea580c", "account_type": "member" }

// UserMe = UserPublic +
{ "home_label": "Tokyo · Shimokitazawa", "home_lat": 35.6618, "home_lng": 139.6675, "bio": "...",
  "is_shop_owner": false,    // opted in to shop sign-up (signup checkbox or PATCH /me); always true for merchants
  "is_developer": false,     // true only for developer accounts (ARCHITECTURE §4 "Developer accounts"):
                             // they get the development tools (/dev/*) and start where they left off
                             // instead of on their real location (the simulator itself is for everyone)
  "is_curator": false }      // true only for curator accounts (ARCHITECTURE §1 "Curators"): a local everywhere

// Context (result of the role rules, docs/ARCHITECTURE.md §1)
{ "role": "local" | "traveler" | "merchant",
  "reason": "home" | "frequent" | "away" | "merchant" | "curator",
  "area_label": "Kyoto · Demachiyanagi",
  "distance_from_home_m": 371234,       // null for merchants or users without a home
  "home_label": "Tokyo · Shimokitazawa" }
```

---

## Live updates (`core/live.py`)

`WS /api/v1/live`: one socket per signed-in client (session cookie, same origin; close code 4401 = not signed in). It only says *that* something changed; the client refetches through the endpoints below, so every visibility rule stays on the REST side.

Client → server:
- `{"type":"subscribe","topics":["place:plc_x","capsule:cap_y"]}`: replaces the subscribed set (at most 20; a topic is `<kind>:<id>`, invalid ones are ignored).
- `{"type":"position","lat","lng"}`: where the client is (the web app sends it rounded to 3 decimals, about 100 m). Only used to address nearby events; kept in memory for the connection.
- `{"type":"ping"}` → `{"type":"pong"}`.

Server → client: `{"type":"event","topic": "<topic>" | null, "event": {"kind": ..., ...}}`. `topic` is null for nearby events (sent to connections positioned within 20 km of the change).

| Event | Sent to | When |
|---|---|---|
| `{"kind":"reviews_changed","place_id"}` | `place:<place_id>` | a review was added or edited |
| `{"kind":"place_changed","place_id"}` | `place:<place_id>` | the place was edited (also: unverified → verified) |
| `{"kind":"place_deleted","place_id"}` | `place:<place_id>` | the place was deleted |
| `{"kind":"places_changed"}` | nearby | a place or event was added, edited or deleted there |
| `{"kind":"comments_changed","capsule_id"}` | `capsule:<capsule_id>` | a comment was added or a reaction toggled |

No replay: after a reconnect the web client treats everything as stale (`{kind:'resync'}` to its handlers).

## users (`features/users`)

```jsonc
// UserSearchResult = UserPublic + { "friendship": "friend" | "outgoing" | "incoming" | "none" }
// FriendRequest = { "user": UserPublic, "created_at": "…Z" }
```

Friends see each other's `friends` capsules and footprint trails, so friendship needs both sides: a request, then an accept. The one exception: every account is a friend of the admins (sign-up adds those friendships, ARCHITECTURE §1 "Admins").

| Method | Path | Description |
|---|---|---|
| GET | `/health` | `{"status":"ok","version":"0.2.0"}` |
| GET | `/auth/config` | `{"demo_login": true, "accounts": true}`: which sign-in options this server offers. `accounts` is always true (username accounts need no outside service); the field stays for older clients. |
| POST | `/auth/signup` | body `{"username","password","display_name"?,"is_shop_owner"?}` → 201 `{"user": UserMe}` + session cookie (signed in at once, no email, no confirmation). `username`: 1-30 characters after trimming and NFKC, letters and digits of any script, `_`, `.`, `-` (no spaces, no `@`); compared case-insensitively (stored casefolded), so `Aki` and `aki` are one name. `password`: any string of 0-128 characters, the empty one included (product decision), taken exactly as sent (never trimmed). `display_name`: 1-40 (optional, default the username as typed; editable with `PATCH /me`). The app's sign-up form asks only for the username, so new accounts start with the username as their display name. `is_shop_owner`: boolean (optional, default false; the "I'm a shop owner" box): the client then offers shop sign-up (`POST /merchant/join`); changeable later with `PATCH /me`. Username taken (also by a demo account, whose username is its demo name: `admin`) → 409 `"This username is taken"`; invalid username → 422 with a plain string `detail`; password over 128 / display name over 40 / missing field → 422. A new account is a member with no home, and a friend of every admin (curator accounts, ARCHITECTURE §1 "Admins") from the start. |
| POST | `/auth/login` | body `{"username","password"}` → `{"user": UserMe}` + session cookie. Unknown username, wrong password, or a demo account (it has no password: demo accounts sign in only through `/auth/demo-login`) → 401 `"Wrong username or password"` (one message for all three). The username is matched like at signup (case-insensitive). |
| POST | `/auth/logout` | Ends this session if there is one (the token stops working) and clears the cookie → `{"ok": true}`; also without a valid session, so signing out always works |
| GET | `/auth/demo-accounts` | `{"accounts": UserPublic[]}`: the seeded demo users only (never real accounts), members first. **404 when demo login is off** (`STRATUM_DEMO_LOGIN=0`, see ARCHITECTURE §4 "Authentication"). |
| POST | `/auth/demo-login` | body `{"user_id":"u_admin"}` → `{"user": UserMe}` + session cookie; unknown user, or a real (username) account → 404; demo login off → 404. Also deletes expired sessions. |
| GET 🔒 | `/me` | `UserMe` |
| GET 🔒 | `/me/context?lat=&lng=` | `Context` |
| GET 🔒 | `/me/friends` | `{"friends": UserPublic[]}` |
| PATCH 🔒 | `/me` | Edit your profile; every field optional: `{"display_name":"1-40","avatar":"1-8 chars (an emoji)","color":"#rrggbb","bio":"0-200","home":{"lat","lng","label"?:"1-80"} \| null,"is_shop_owner":true\|false}`. `home` sets where you are a *local* (role rule, ARCHITECTURE §1); `label` defaults to the area label of the spot; `null` clears it. `is_shop_owner` is the "I'm a shop owner" switch (a client preference: it only decides whether shop sign-up is offered; `POST /merchant/join` still checks its own rules); a merchant setting it to `false` → 409 `"This account is a shop"`; `null` → 422. → `UserMe` |
| GET 🔒 | `/users/search?q=` | `q` 2-40 chars, case-insensitive match on display names; you are never in the results; at most 20 → `{"users": UserSearchResult[]}` |
| GET 🔒 | `/me/friend-requests` | `{"incoming": FriendRequest[], "outgoing": FriendRequest[]}` (newest first) |
| POST 🔒 | `/me/friend-requests` | body `{"user_id"}` sends a friend request → 201 `{"status":"requested"}`. If that person already asked you, you become friends at once → 200 `{"status":"friends"}`. Yourself → 422; unknown user → 404; already friends → 409; already requested → 200 `{"status":"requested"}` (idempotent). |
| POST 🔒 | `/me/friend-requests/{user_id}/accept` | Accept their request: you become friends (both directions) → `{"status":"friends"}`; no such incoming request → 404 |
| DELETE 🔒 | `/me/friend-requests/{user_id}` | Decline their request, or cancel yours → `{"ok": true}`; none → 404 |
| DELETE 🔒 | `/me/friends/{user_id}` | Remove a friend (both directions) → `{"ok": true}`; not friends → 404 |
| GET 🔒 | `/presets` | `{"presets":[{"id","label","lat","lng"}]}`: the location simulator's teleport spots (Ookayama, Jiyugaoka, Funabashi). Every signed-in account. |
| GET 🔒 | `/areas/label?lat=&lng=` | `{"area_label": "..."}` |

## discover (`features/discover`): local recommendations

```jsonc
// Place
{ "id": "plc_…", "name": "Turtle stepping stones on the Kamo River delta", "category": "nature",
  // category ∈ food | cafe | nature | culture | shop | nightlife | stay | other | event
  // (event: a temporary place, see expires_at; a shop's own category is never event)
  "description": "A local's insider notes…", "lat": 35.03, "lng": 135.772,
  "area_label": "Kyoto · Demachiyanagi", "hidden_gem": true, "tags": ["early morning", "free"],
                                            // hidden_gem: one of today's stamps (the daily ranking,
                                            // see "stamps"); it changes at 00:00 Japan time
  "photo_url": null,
  "merchant": { "id": "m_kamo", "name": "Kamo Pour-Over Coffee", "category": "cafe" },
                                            // null for a local spot (added by a user, not a shop)
  "added_by": null,                         // local spot: the UserPublic who added it; null for shop places
  "verified": true,                         // false = an unverified local spot (a traveler tip): no review by a local yet
  "distance_m": 120,                        // only when lat/lng were sent, otherwise null
  "locked": false,                          // true = a hidden gem the viewer is not near enough to see yet
  "approx_radius_m": null,                  // when locked: lat/lng is the centre of a circle of this radius containing the place
  "review_summary": { "count": 5, "avg_rating": 4.6,
                      "local_count": 2, "local_avg": 4.5,
                      "traveler_count": 3, "traveler_avg": 4.67 },
  "expires_at": null,                       // events only ("…Z"): after it the place is gone everywhere (404); null = never ends
  "created_at": "…Z" }

// A locked Place (hidden gem, viewer farther than HIDDEN_GEM_REVEAL_RADIUS_M = 500 m, or no lat/lng sent):
// same keys, but name = null, description = null, tags = [], photo_url = null, merchant = null, added_by = null,
// lat/lng = approximate centre, approx_radius_m = 400, distance_m measured to that centre.
// id, category, area_label, hidden_gem, verified, review_summary, expires_at and created_at are kept.

// Merchant
{ "id": "m_kamo", "owner_user_id": "u_m_kamo", "name": "Kamo Pour-Over Coffee", "category": "cafe",
  "description": "…", "lat": 35.0295, "lng": 135.7712, "address": "…", "area_label": "Kyoto · Demachiyanagi",
  "place_count": 3 }

// Review
{ "id": "rev_…", "place_id": "plc_…", "user": UserPublic, "rating": 5, "body": "…",
  "author_role": "local" | "traveler" | "merchant",   // same type as the DB column; merchants cannot
  "created_at": "…Z",                                 // review, so stored reviews are local or traveler
  "edited_at": null }                                 // "…Z" once the author edited it (PATCH)
```

| Method | Path | Description |
|---|---|---|
| GET 🔒 | `/places?lat=&lng=&radius_m=20000&category=&hidden_gem=` | `{"places": Place[]}`. With lat/lng, only places within the radius, nearest first; without them, all places. `category` is optional. Hidden gems farther than 500 m from lat/lng (or with no lat/lng) come back locked. |
| GET 🔒 | `/places/areas?category=&hidden_gem=` | `{"areas": [{"label": "Kyoto · Gion" \| null, "lat": 35.0041, "lng": 135.7779, "count": 12}]}`: how many places each area has, most first, for the map's area markers far from the user. One entry per known area label (`core/areas.py`); places outside every known area are grouped in 0.1° cells with `label: null`. `lat`/`lng` is the mean of the places' **public** positions: a hidden gem counts at the centre of its approximate circle, never its real spot. `category` / `hidden_gem` filter like `/places`. The same for every viewer; nothing is unlocked. |
| GET 🔒 | `/places/{id}?lat=&lng=` | `{"place": Place, "merchant": Merchant \| null, "viewer_role": "local" \| "traveler" \| "merchant", "my_review": Review \| null}`. `viewer_role` is the role a review by the signed-in viewer would be recorded with (see below). `my_review` is the viewer's own review of this place (at most one per person; for a local spot the adder's recommendation), null when there is none or the place is locked: clients then offer "Edit your review" instead of a new one. lat/lng set `place.distance_m` and decide whether a hidden gem is revealed; a locked place has `merchant: null`. |
| GET 🔒 | `/places/{id}/reviews?role=all\|local\|traveler&lat=&lng=` | `{"reviews": Review[]}` (newest first). A locked hidden gem → 403. |
| POST 🔒 | `/places/{id}/reviews` | body `{"rating": 1-5, "body"?: "…(0-1000 chars; optional, a rating alone is a review)", "lat"?, "lng"?}`. The server snapshots `author_role` relative to the place (see below). Merchant accounts 403. **One review per person and place**: if you already reviewed it → 409 `"You already reviewed this place: edit your review instead"` with the header `X-Existing-Review: <id>`. → 201 `{"review": Review}` |
| PATCH 🔒 | `/places/{id}/reviews/{review_id}` | Edit **your own** review: any of `{"rating": 1-5, "body": "0-1000"}` → `{"review": Review}` with `edited_at` set and `author_role` recomputed (the role you have for this place now, as for a new review); `created_at` and the review's place in the list stay. Explicit `null` → 422; an empty body changes nothing. Someone else's review → 403; unknown review, or one of another place, or an event that has ended → 404. |
| POST 🔒 | `/places` | **Add a local spot**: body `{"name":"1-80","category","lat","lng","here_lat","here_lng","rating":1-5,"review":"1-1000","duration_days"?:1-7,"photo"?:{"data":"<base64 or data: URL>"}}` → 201 `{"place": Place, "review": Review}`. Any signed-in member may add one, local or traveler (merchant accounts 403 `"Merchant accounts add places in the merchant console"`). `here_lat`/`here_lng` (required, range-checked like `lat`/`lng`) is **where you are now**: the spot must be within `ADD_SPOT_RADIUS_M` (50 m) of it, otherwise 403 `"Too far away: you can only add a spot within 50 m of where you are"`. The place has `merchant = null`, `added_by` = you, is not a hidden gem (once verified, the daily ranking may pick it on a later day; you always see your own spot revealed), and gets your review as its first recommendation (its `author_role` follows the usual place-relative rule: `local` or `traveler`); that review is the spot's text (`description` is `""`; a `description` sent by an older client is ignored). Added by a local it is `verified` at once; added by a traveler it starts unverified (see "Unverified spots" below). A place with the same name (case-insensitive) within 50 m already exists → 409 `{"detail": "This place is already on the map: recommend it there instead", …}` with the header `X-Existing-Place: <id>`. **Photo** (optional, one still image): a JPEG, PNG or WebP of at most 5 MB (the type is read from the bytes; a GIF or anything else → 422 `"The photo must be a JPEG, PNG or WebP image"`, too big → 422 `"The photo is too large: at most 5 MB"`). It is stored in the public Supabase Storage bucket `place-photos` and the place's `photo_url` is its public link (hidden, like every photo, while the place is a locked hidden gem). Storage not configured → 503 `"Photo uploads are not available on this server right now"`; the upload fails → 502 `"The photo could not be saved. Please try again"` and nothing is added. The web client sends a JPEG it shrank on the device (which also drops the location metadata). Check order: 401 → 422 (body) → 403 (merchant) → 403 (too far) → 409 → 422 (photo) → 503. |
| PATCH 🔒 | `/places/{id}` | Edit **your own local spot** (the one you added): any of `{"name","category","description","lat","lng","duration_days"}` → `{"place": Place}`. Moving it (`lat`/`lng`) needs `here_lat`/`here_lng` too (your current position; 422 without them), and the new spot must be within 50 m of it (403 `"Too far away: you can only add a spot within 50 m of where you are"`); `here_*` sent without a move is ignored. Explicit `null` → 422. A shop's place, or someone else's spot → 403; unknown → 404. |
| DELETE 🔒 | `/places/{id}` | Delete your own local spot and its reviews → `{"ok": true}`. Same 403 / 404 rules as PATCH. Also deletes the spot's photo from storage. |
| GET 🔒 | `/merchants/{id}?lat=&lng=` | `{"merchant": Merchant, "places": Place[]}`; hidden gems are gated the same way as in `/places` |
| POST 🔒 | `/merchant/join` | Shop sign-up: body `{"code","name","category","description"?,"lat","lng"}` → 201 `{"merchant": Merchant}`; the signed-in account becomes a `merchant` (see below) |
| GET 🔒 | `/merchant/me` | Merchant console: `{"merchant": Merchant, "places": Place[]}`; non-merchants 403 |
| POST 🔒 | `/merchant/places` | body `{"name","category","description","lat","lng","tags":[],"duration_days"?:1-7}` → 201 `{"place": Place}` (never a hidden gem at first, see below); non-merchants 403 |
| PATCH 🔒 | `/merchant/places/{id}` | Partial update of the same fields; not the owner 403 → `{"place": Place}` |
| DELETE 🔒 | `/merchant/places/{id}` | `{"ok": true}` (also deletes the place's reviews) |

Implementation details (discover):
- **Unlock on site** (ARCHITECTURE §1): a hidden gem is revealed when lat/lng were sent and the place is within `HIDDEN_GEM_REVEAL_RADIUS_M` (500 m) or the position is inside the gem's approximate circle (`approx_radius_m` around the locked `lat`/`lng`), or the signed-in account has revealed it that way before (**permanent unlock**: the first time a signed-in viewer's position reveals a gem on `GET /places`, `GET /places/{id}`, `GET /places/{id}/reviews` or `GET /merchants/{id}`, the server remembers it for that account, and it stays revealed for them from anywhere), or when the authenticated viewer owns the place's merchant or added the place (a local spot the daily ranking picked). Otherwise it is locked (shape above). For locked places, the `radius_m` filter, the nearest-first order and `distance_m` all use the approximate centre, so they never reveal the real spot. `GET /places/{id}/reviews` on a locked hidden gem → 403 `"This hidden gem is still locked: get within 500 m to reveal it"`. Posting a review is not gated (the role rule already ties it to the place). `/merchant/me` and the merchant endpoints are not gated (the owner always sees their own places).
- `GET /places`: only one of lat/lng → 400; unknown `category` → 422 (empty string = no filter); `0 < radius_m ≤ 50000`; `hidden_gem=false` returns only non-hidden-gem places; without lat/lng, sorted by `created_at`, newest first.
- `GET /places/areas`: same `category` / `hidden_gem` rules; ties in `count` are ordered by label, unnamed cells last. Every point comes from positions `GET /places` already shows a viewer far away, so it reveals nothing more.
- `review_summary` averages are rounded to 2 decimals; a group with no reviews has `null`.
- `POST /places/{id}/reviews` check order: 401 (not signed in) → 403 (merchant) → 404 (unknown place).
- **`author_role` is relative to the reviewed place, not to where the reviewer stands**: `role_service.role_for(user, place.lat, place.lng)`. That is `local` if the place is within `HOME_RADIUS_M` (20 km) of the reviewer's home or in an area they visit often (the "frequent" rule, ARCHITECTURE §1), otherwise `traveler`. So a Kyoto local can review Kyoto places from anywhere, and a Tokyo resident reviewing a Kyoto place from home is a traveler. The body's `lat`/`lng` are optional and **ignored**; they are still accepted (and range-checked when present, 422 if out of range) for backward compatibility. For members, `viewer_role` from `GET /places/{id}` equals the `author_role` a review posted at that moment would get (`local` or `traveler`). `viewer_role = "merchant"` means the viewer cannot review at all (`POST /places/{id}/reviews` returns 403), so stored reviews are only ever `local` or `traveler`.
- `POST /merchant/join` (shop sign-up with a code from the Stratum team): `code` 1-64 chars, `name` 1-80, `category` one of the place categories except `event`, `description` 0-500 (default `""`), `lat`/`lng` the shop's spot. Check order: 401 (not signed in) → 422 (body) → 409 `"This account is already a shop"` → 403 `"Demo accounts cannot become shops: create your own account first"` (seed accounts, the ones without a password: they are shared on the public demo) → 403 `"Shop sign-up is not open on this server"` (`STRATUM_SHOP_CODES` empty) → 403 `"This shop code is not valid"`. Codes match after NFKC, trimming and upper-casing, so full-width or lower-case input works. On success `account_type` becomes `merchant` (so the account can no longer post reviews), a `merchants` row is created with `place_count` 0, and the existing merchant endpoints work at once. Clients then reload `/me`.
- `GET /merchant/me`: a merchant account without a `merchants` row → 404.
- **Events** (`category: "event"`, ARCHITECTURE §1): a temporary place, from a member (`POST /places`, verified like any local spot) or a shop (`POST /merchant/places`). `duration_days` (1-7, default 1) sets `expires_at` = now + that many days; it is 422 for any other category. Editing an event with `duration_days` restarts its time from now (1-7 days again). An event cannot change to another category, nor a place into an event (422 `"An event stays an event, and a place cannot become one: add a new place instead"`). Once `expires_at` has passed, the event is left out of `/places`, `/places/areas` and `/merchants/{id}`, and `/places/{id}` (with its reviews) is 404. `category=event` filters `/places` and `/places/areas` like any category. Events have no joining or RSVP.
- `PATCH /merchant/places/{id}`: a field explicitly set to `null` → 422; an empty body → 200, unchanged; changing lat/lng recomputes `area_label`.
- **Merchants do not choose hidden gems**: the daily ranking alone decides which places are hidden gems (they are the day's stamps, see "stamps" and ARCHITECTURE §1 "Hidden gems & stamps"). A `hidden_gem` field in `POST` / `PATCH /merchant/places` (sent by an older client) is **ignored**, whatever its value (no 422), and the flag is never changed by it. `tags` stay in the API and the data; the web console no longer edits them.
- **Unverified spots** (ARCHITECTURE §1 "Local spots"): `verified` is computed on every read, never stored: a shop's place is always `true`; a local spot (`merchant = null`) is `true` once at least one of its reviews has `author_role = "local"`, otherwise `false`. So a local's spot is verified at once (its first review is local), a traveler's spot turns verified as soon as a local of that area reviews it, and turns back if that review's role is recomputed to `traveler` when its author edits it. Unverified spots are listed, shown and reviewed like any place (every viewer sees them); they are never stamps or hidden gems (see "stamps").
- **50 m rule** (`ADD_SPOT_RADIUS_M` in `discover/service.py`): a new local spot, or a moved one, must lie within 50 m (haversine) of the position the client reports as `here_lat`/`here_lng`. Positions are reported by the client and trusted (prototype), as everywhere else. Reviews of existing places have no distance limit, and the merchant endpoints are not affected.

## chat (`features/chat`): area chat rooms

A **room** is the ward or municipality a position lies in (Tokyo's special wards and the wards of designated cities are separate rooms: "Tokyo · Shinagawa", "Kyoto · Sakyo", "Kamakura"). Where no area is known (the sea, places outside the area data, abroad), the room is a geohash-5 cell (about 4.9 × 4.9 km). Everyone in a room sees the same thread. Every signed-in user may read any room; you can only post into the room you are in.

```jsonc
// ChatRoom
{ "id": "room_jp_13109",        // room_jp_<municipality code> | room_g5_<geohash-5>; stable
  "kind": "area" | "cell",
  "names": { "en": "Tokyo · Shinagawa", "ja": "東京 · 品川区", "zh-TW": "東京 · 品川區" } }
                                // cell rooms: a nearby known area label, or the cell centre ("35.530, 139.944"), in every language

// ChatMessage
{ "id": "msg_…", "user": UserPublic, "body": "…", "author_role": "local"|"traveler"|"merchant",
  "room_id": "room_jp_13109",
  "area_label": "Kyoto · Demachiyanagi", "lat": 35.03, "lng": 135.77,
                                // approximate: snapped to a ~150 m grid (at most ~106 m from where
                                // the author was), because every signed-in user can read chat
  "distance_m": 230,            // relative to the position of the requester / recipient, to that approximate point
  "created_at": "…Z" }
```

| Method | Path | Description |
|---|---|---|
| GET 🔒 | `/chat/rooms/current?lat=&lng=&current_room_id=` | `{"room": ChatRoom}`: the room for the position. With `current_room_id` (the room the client is in), that room is kept while the position is inside it or less than 300 m outside it, so walking along a border does not flip rooms. |
| GET 🔒 | `/chat/rooms/{room_id}/messages?lat=&lng=&limit=50` | `{"room": ChatRoom, "online_count", "messages": ChatMessage[]}` (oldest to newest; the latest `limit` messages). `lat`/`lng` are the reader's position (for `distance_m`). Unknown room → 404. |
| POST 🔒 | `/chat/messages` | body `{"body":"1-500 chars","lat","lng","room_id"?}`; the server picks the room for the position, keeping `room_id` (the client's current room) by the same 300 m rule, and snapshots `author_role` for the sender's position. → 201 `{"message": ChatMessage}`. The message is committed **before** it is broadcast over the WebSocket to the room, so a client that refetches the room after a WS `message` frame always finds it. |
| WS | `/chat/ws` | Authenticated by the session cookie (browsers send it on the handshake); a handshake whose `Origin` is not this site is refused. See below |
| GET 🔒 | `/chat/nearby?lat=&lng=&radius_m=3000&limit=50` | **Deprecated** (before rooms; removed once no client uses it): `{"area_label","radius_m","online_count","messages": ChatMessage[]}`, the messages within `radius_m` of the point. |

WebSocket protocol:
- client → server: `{"type":"position","lat":..,"lng":..,"room_id"?:..}` (send right after connecting and again whenever the position or the client's room changes), `{"type":"ping"}`
- server → client: `{"type":"room","room": ChatRoom}` (the connection's room, after its first position and whenever it changes; the server keeps `room_id` or its current room by the 300 m rule), `{"type":"message","message": ChatMessage}` (only to connections in the message's room; `distance_m` is relative to the recipient), `{"type":"presence","online_count": n}` (online users in that connection's room; sent on position updates and when people join or leave), `{"type":"pong"}`
- No session, an invalid or expired one, or a foreign `Origin`: close code 4401 (the server accepts first and then closes, so browsers see the code instead of 1006).

Implementation details (chat):
- Areas: `chat/data/areas_jp.json`, built by `scripts/build_chat_areas.py` from MLIT N03 boundaries (2026 edition, simplified to ~40 m; CC BY 4.0, the web client shows the credit) and Wikidata names. Today it holds the prefectures of the demo areas (Tokyo, Kanagawa, Chiba, Kyoto, Osaka, Hiroshima, Ishikawa); elsewhere rooms are cells. A point in a gap between two simplified borders belongs to the nearest area within 150 m. Lookups run in memory (`chat.rooms`).
- `GET /chat/rooms/{room_id}/messages`: `1 ≤ limit ≤ 200`, lat/lng required, otherwise 422. Messages stored before rooms (no `room_id`) belong to the room of their published position.
- `online_count` (rooms) = distinct users with a WS connection in the room.
- `GET /chat/nearby`: lat/lng are required; `50 ≤ radius_m ≤ 50000`, `1 ≤ limit ≤ 200`, otherwise 422. The radius is compared with each message's approximate (published) position, so `distance_m ≤ radius_m` always holds. Its `online_count` counts users whose WS position, snapped to a 1 km grid (`chat.ws.PRESENCE_GRID_M`, at most ~707 m off), is within the radius: any signed-in user can query it, and small circles must not locate anyone.
- `POST /chat/messages`: the body is trimmed, all whitespace → 422; merchants can post (`author_role="merchant"`); `room_id` longer than 40 chars → 422, an unknown one is ignored. Only the snapped position is stored (`chat.service.coarse_position`); `author_role` and the room are computed from the exact one, `area_label` from the snapped one (outside the known areas it is the snapped point's coordinates, never the exact ones; older rows that stored exact coordinates are relabelled on the way out). The author's own `distance_m` is therefore 0 to ~106 m, not exactly 0.
- WS: malformed or unknown client frames are ignored; `position.radius_m` is optional (default 3000, clamped to 50..50000) and only matters for the deprecated `/chat/nearby` count; a `room_id` that is not a string is ignored.
- The ConnectionManager lives in memory and supports a single process only (see ROADMAP for scaling).

### Pop-up chats (`features/chat`)

A **pop-up chat** is a small, time-limited chat a signed-in user opens where they stand (docs/design/pop-up-chats.md). It shows as a bubble on the map; other signed-in users can join it. It ends after 15, 30 or 60 minutes, 2 hours or 12 hours, or when its creator closes it, and is then **deleted with all its messages and their photos**. Everything here needs sign-in.

```jsonc
// ChatPopup
{ "id": "pop_…", "topic": "Ramen run, anyone?", "creator": UserPublic,
  "creator_role": "local"|"traveler"|"merchant",  // snapshot at the creator's position
  "is_event": false,                       // opened by a merchant account: shown as an event
  "lat": 35.03, "lng": 135.77,             // the creator's position snapped to the ~150 m chat grid
  "distance_m": 420,                       // from the requester's lat/lng
  "can_post": true,                        // requester within 1000 m (POPUP_POST_RADIUS_M) of lat/lng
  "member_count": 3,                       // distinct users joined over the WebSocket right now
  "created_at": "…Z", "expires_at": "…Z" }

// ChatPopupMessage (no position)
{ "id": "pmsg_…", "popup_id": "pop_…", "user": UserPublic, "body": "…",  // "" for a photo without text
  "photo_url": "https://…" | null,         // signed link to the message's photo, valid until ~10 min after the pop-up ends
  "author_role": "local"|"traveler"|"merchant", "created_at": "…Z" }
```

| Method | Path | Description |
|---|---|---|
| GET 🔒 | `/chat/popups?lat=&lng=&radius_m=5000` | Active pop-ups whose point is within `radius_m` (50..20000) of lat/lng, newest first. `{"popups": ChatPopup[]}` |
| POST 🔒 | `/chat/popups` | Body `{"topic":"1-40 chars","duration_min":15\|30\|60\|120\|720,"lat","lng"}` (minutes; 120 = 2 h, 720 = 12 h) → 201 `{"popup": ChatPopup}`. You already have an active one → 409 `"You already have an active pop-up chat"` with the header `X-Existing-Popup: <id>`. |
| GET 🔒 | `/chat/popups/{popup_id}?lat=&lng=` | `{"popup": ChatPopup, "messages": ChatPopupMessage[]}` (the newest 200, oldest to newest). Ended or unknown → 404. |
| POST 🔒 | `/chat/popups/{popup_id}/messages` | Body `{"body":"0-500 chars","photo"?:{"data":"<base64 JPEG or data: URL>"},"lat","lng"}`: text, a photo, or both → 201 `{"message": ChatPopupMessage}`, committed before it is sent to the members over the WebSocket. No text and no photo → 422 (`"Write something or add a photo"`). The photo must be a JPEG of at most 3 MB (the app shrinks it on the device); anything else → 422; the server removes its metadata segments (EXIF/GPS, XMP, ICC, comments) before storing it. Photos not configured on the server → 503; Storage failed → 502 (nothing is posted). Bodies up to 5 MiB are accepted here with a live session. More than 1000 m from the pop-up's point → 403 `"Get within 1 km of this chat to post"`. Ended or unknown → 404. |
| DELETE 🔒 | `/chat/popups/{popup_id}` | Creator only (anyone else gets 404). Ends it now and deletes its messages and photos → `{"ok": true}`. |

WebSocket (`/chat/ws`) additions:
- client → server: `{"type":"popup_join","popup_id":..}` (a connection is in at most one pop-up; joining another leaves the first), `{"type":"popup_leave"}`.
- server → client:
  - `{"type":"popup_joined","popup_id","member_count"}`: answer to `popup_join`; an ended or unknown pop-up gets `popup_ended` with `reason: "expired"` instead.
  - `{"type":"popup_members","popup_id","member_count"}`: to its members when someone joins or leaves.
  - `{"type":"popup_message","message": ChatPopupMessage}`: to its members.
  - `{"type":"popup_ended","popup_id","reason":"expired"|"closed"}`: to its members, who are then no longer in it.
  - `{"type":"popups_changed"}`: a hint to refetch `GET /chat/popups`, sent to connections whose last position is within 20 km of a pop-up that opened or ended.

Implementation details (pop-up chats):
- The topic and body are trimmed; a blank topic → 422. `duration_min` must be 15, 30, 60, 120 or 720.
- Only the snapped position is stored. Messages store no position: the request's lat/lng is used for the 1 km check and the `author_role` snapshot only.
- Ending: rows with `expires_at` ≤ now are deleted at the start of every pop-up request, and a timer started when the pop-up is created deletes it at `expires_at` and sends `popup_ended`. Timers live in memory; at start-up the server ends the pop-ups that ran out while it was down and re-arms the timers of the others (a 12-hour pop-up outlives most deploys).
- Photos live in the private Supabase Storage bucket `chat-photos` at `<popup_id>/<message_id>.jpg`. Every way a pop-up ends (timer, lazy delete, creator closing it) deletes its photos after the commit; a failed delete only leaves an orphan object behind. Links are signed in one Storage request per message list.
- The 1 km check uses the client's position, which is as trustworthy as any client position today (ROADMAP §3).

## footprints (`features/footprints`)

```jsonc
// FootprintImport (one import = one trip)
{ "id": "imp_…", "user": UserPublic, "title": "Kyoto in autumn, 2023", "source": "google_semantic",
  // source ∈ google_semantic | google_records | google_device | google_ios | gpx | seed | manual
  "started_at": "…Z", "ended_at": "…Z", "point_count": 312, "visit_count": 14,
  "visibility": "friends" | "private", "created_at": "…Z",
  "utc_offset_hours": 9 }   // approximate UTC offset of the trip, see below

// Trail (one trail on the map)
FootprintImport + { "points": [ { "lat": 34.96, "lng": 135.77, "t": "…Z",
                                  "kind": "visit" | "path", "place_name": "Fushimi Inari Taisha" | null } ],
                    "hidden_point_count": 0,   // friends' points (whole trail, bbox ignored) withheld because > 5 km from you; 0 for your own
                    "hint": null }             // when hidden_point_count > 0: {"lat","lng","area_label"}, the mean of the
                                               // withheld points rounded to 0.1° (~11 km); never the exact spot
```

| Method | Path | Description |
|---|---|---|
| GET 🔒 | `/footprints?user_ids=u_an,u_jay&bbox=minLat,minLng,maxLat,maxLng&max_points=1500&lat=&lng=` | `{"trails": Trail[]}`. `user_ids` defaults to me + all friends; you see all of your own imports plus friends' `visibility=friends` imports; ids of non-friends are ignored. `bbox` filters points (a box with `minLng > maxLng` crosses the antimeridian). **Friends' points are only returned within 5 km of lat/lng** (none without lat/lng); the rest are withheld and summarized by `hidden_point_count` and `hint`, which always cover the **whole** trail and ignore `bbox` (so shrinking the box cannot locate withheld points). A trail is omitted when it has no returned points in the bbox and its `hint` (if any) is outside the bbox. Each trail is evenly downsampled to `max_points` (all visit points are kept). |
| GET 🔒 | `/footprints/imports` | My imports: `{"imports": FootprintImport[]}` |
| POST 🔒 | `/footprints/import` | Two modes, exactly one of `data` / `points` (both or neither → 422). **File**: `{"data": "<raw file text>", "filename": "x.json", "title"?: "…", "visibility": "friends", "date_from"?: "2023-11-18", "date_to"?: "2023-11-20"}`. **Points** (one trip picked on the device): `{"points": [{"lat","lng","t","kind","place_name"?}], "source": "google_device", "title"?: "…", "visibility": "friends"}`. Both → 201 `{"import": FootprintImport, "stats": {"detected_format","points","visits","paths","skipped"}}`; unrecognized format or no usable points 400; body over 100 MB 413 |
| PATCH 🔒 | `/footprints/imports/{id}` | `{"title"?,"visibility"?}` → `{"import": FootprintImport}`; a friend's import 403; someone else's import you cannot see (private, or a stranger's) 404, like a missing one |
| DELETE 🔒 | `/footprints/imports/{id}` | `{"ok": true}`; same 403 / 404 rules as PATCH |

Supported import formats (`parsers.py`, detected automatically from the content):
1. `google_semantic`: Takeout "Semantic Location History" monthly files `{"timelineObjects":[{placeVisit|activitySegment}]}` (E7 coordinates)
2. `google_records`: Takeout `Records.json` `{"locations":[{latitudeE7, longitudeE7, timestamp|timestampMs}]}`
3. `google_device`: Android on-device export `Timeline.json` `{"semanticSegments":[…], "rawSignals":[…]}` (coordinates as strings like `"35.0116°, 135.7681°"`)
4. `google_ios`: iOS export, a top-level array `[{startTime,endTime,visit:{topCandidate:{placeLocation:"geo:35.0,135.7"}}} | {activity:{start:"geo:…",end:"geo:…"}} | {timelinePath:[{point:"geo:…",durationMinutesOffsetFromStartTime}]}]`
5. `gpx`: GPX XML text (`<trkpt lat lon><time>` points form the path, `<wpt>` points are visits). Detected by a `<gpx>` root anywhere in the text.

Implementation details (footprints):
- `POST /footprints/import` payload: the preferred `data` is the **raw file text** (JSON or GPX) as one string. Already-parsed JSON (an object or a top-level array) is still accepted. Request bodies over 100 MB get 413 (see the request body limit above). Coordinate and time strings longer than 64 characters are skipped as unusable.
- **Points mode** (`points`): the points of one trip that the client picked out of a whole Timeline on the device (docs/design/trip-import.md), one request per trip, so home and everyday places are never uploaded.
  - Each point is `{"lat", "lng", "t", "kind": "visit" | "path", "place_name"?}`: `lat` -90..90, `lng` -180..180, not both 0; `t` an ISO 8601 time with an offset or `Z` (stored as UTC); `place_name` at most 200 characters, kept for visits only (whitespace collapsed, blank → null). Any invalid point → 422 for the whole request (nothing is skipped silently).
  - `source` is required: the format the file was in (`google_semantic` | `google_records` | `google_device` | `google_ios` | `gpx`); it becomes the import's `source` and `stats.detected_format`. `date_from` / `date_to` are not allowed with `points` (422).
  - At least 1 point (otherwise 422). The server rounds coordinates to 6 decimals, sorts by time (a visit before a path point at the same time), removes duplicates like the file mode, then applies the 200,000-point cap (400, same message as the file mode). `stats.skipped` is 0.
- `filename` is optional and informational only (the format is always detected from the content). A blank `title` gets an English date-based default in the trip's local dates (using `utc_offset_hours`): `Footprints · Nov 19, 2023`, `Footprints · Nov 18–20, 2023`, `Footprints · Nov 28 – Dec 2, 2023`, `Footprints · Dec 30, 2023 – Jan 2, 2024`.
- 400 `detail` messages (English): `Unrecognized file format. …`, `The file has no usable location records …`, `There are no usable location records in the selected date range. …`, `The file is too large: at most 200,000 points can be imported (this file has N). …`, `GPX files must not contain DOCTYPE or ENTITY declarations.`, `The GPX file is malformed and could not be read (…).`
- GPX: `DOCTYPE` / `ENTITY` declarations are rejected anywhere in the document (case-insensitive).
- Android (`google_device`) segments and iOS (`google_ios`) entries: `visit`, `activity` and `timelinePath` are each imported when present, even together in one entry. Exact duplicate points (same time, coordinates, kind and name) and consecutive duplicates are removed. Unnamed HOME / WORK visits are named `Home` / `Work`.
- `date_from` / `date_to` (optional, inclusive, `YYYY-MM-DD`): import only points in this date range (judged by each point's own place-local date), so you can pick one trip out of a multi-year timeline instead of sharing your whole history (including home). The 200,000-point cap is checked **after** filtering; no points in the range → 400; `date_from > date_to` or a bad format → 422. Points outside the range do not count as `skipped`.
- **Place-local dates**: UTC + round(lng / 15) hours, halves rounded up (`floor(lng / 15 + 0.5)`, like JavaScript's `Math.round`). `utc_offset_hours` applies this rule to the mean longitude of all the import's points (the mean is taken on 0..360 when points span more than 180°); clients format `started_at` / `ended_at` with it to show the trip's local dates. It is returned by `GET /footprints`, `GET /footprints/imports`, `POST /footprints/import` and `PATCH /footprints/imports/{id}`.
- `PATCH /footprints/imports/{id}`: empty body → 200, unchanged; blank title → 422.
- `GET /footprints`: `10 ≤ max_points ≤ 20000`, otherwise 422; a malformed or out-of-range bbox → 400; only one of lat/lng → 400, out of range → 422.
- **Unlock on site** (ARCHITECTURE §1): a friend's point is returned only if it is within `FRIEND_TRAIL_REVEAL_RADIUS_M` (5000 m) of lat/lng. Your own trails are never gated (`hidden_point_count = 0`, `hint = null`). A friend's trip far away therefore comes back as `points: []` with a `hint`, which the client shows as "Jay was around here" without drawing the route. `max_points` downsampling applies to returned points only. The web client sends the current position with every `GET /footprints` and refetches when the position moves more than 1 km.
- Times include milliseconds, for example `2023-11-19T05:25:00.000Z`.
- Importing or deleting footprints can change the "frequent place" role rule, so `GET /me/context` may answer differently afterwards.

## capsules (`features/capsules`): time capsules

Unlock rule: a capsule opens **on site** when the user's current position is within `unlock_radius_m` of the capsule's real spot (the 150 m hint circle someone else's capsule is shown with does **not** count, see "Unlock on site" below), and (if `open_at` is set) the current time is ≥ `open_at`. **Once opened on site it stays open for that account from anywhere** (permanent unlock, like hidden gems). That includes the author: creating or opening your own capsule on the spot keeps it open for you. Visibility (`visibility`): `private` (only the author), `friends` (the author's friends), `public` (anyone). You always see your own capsules and your friends' `friends` and `public` capsules. Strangers' `public` capsules are only listed when you ask for them (`include_public=true`: the web client sends it while the Footprints bar is on **All**, the default) and only within `STRANGER_CAPSULE_RADIUS_M` (10 km) of you. Anyone who can see a capsule can comment and react once it is unlocked for them, so a public capsule works like a guestbook: strangers see the author's name and avatar and every comment.

```jsonc
// CapsuleSummary
{ "id": "cap_…", "user": UserPublic, "title": "For whoever comes to Fushimi next",
  "place_label": "Fushimi Inari · side path by the Senbon Torii",
  "lat": 34.967, "lng": 135.7727, "unlock_radius_m": 150, "visibility": "friends",   // private | friends | public
  "relation": "friend",       // the viewer's relation to the author: "mine" | "friend" | "stranger"
  "approx_radius_m": null,    // 150 when the spot is still hidden: lat/lng is then the centre of a hint circle containing it
  "open_at": null, "created_at": "2023-11-19T…Z",
  "distance_m": 80, "is_unlocked": true, "lock_reason": null | "too_far" | "not_yet",
  "is_mine": false, "comment_count": 2, "reaction_counts": {"❤️": 2, "🥹": 1},
  "body": "…" | null,         // null while locked
  "has_photo": false }        // a photo is attached (shown even while locked; the photo itself is not)

// CapsuleDetail = CapsuleSummary + { "comments": Comment[] | [], "my_reactions": ["❤️"],
//   "photo_url": "https://<project>.supabase.co/storage/v1/object/sign/capsule-photos/…?token=…" | null }
//   photo_url: a signed link valid for 1 hour, only while unlocked (same rule as body); null otherwise
// Comment
{ "id": "cmt_…", "user": UserPublic, "body": "…", "created_at": "…Z" }
```

| Method | Path | Description |
|---|---|---|
| GET 🔒 | `/capsules?lat=&lng=&include_public=false` | `{"capsules": CapsuleSummary[]}` (nearest first). `include_public=true` adds strangers' `public` capsules within 10 km of lat/lng, measured like `distance_m` (to the approximate centre while the spot is hidden). |
| GET 🔒 | `/capsules/{id}?lat=&lng=` | `{"capsule": CapsuleDetail}`; while locked body=null and comments=[]; not visible to you 404. A stranger's `public` capsule is visible here at any distance (no `include_public` needed), with the usual approximate circle until you are on site. |
| POST 🔒 | `/capsules` | body `{"title":"1-80","body":"1-2000","lat","lng","place_label"?,"unlock_radius_m":50-1000 (default 150),"visibility":"friends"\|"private"\|"public","open_at"?: ISO,"photo"?: {"data": "<base64 JPEG/PNG/WebP/GIF, or a data: URL>"}}` → 201 `{"capsule": CapsuleDetail}` (lock state computed for the creation position). `open_at` in the past or now → 422. Photo: at most 5 MB decoded, JPEG/PNG/WebP/GIF only (detected from the bytes) → 422 otherwise, also for a malformed GIF; photo storage not configured on the server → 503; upload to storage failed → 502 (no capsule is created in any of these cases). |
| DELETE 🔒 | `/capsules/{id}` | Author only; `{"ok": true}`. Also deletes the capsule's photo from storage. |
| POST 🔒 | `/capsules/{id}/comments` | body `{"body":"1-500","lat","lng"}`; must be unlocked, otherwise 403 → 201 `{"comment": Comment}` |
| POST 🔒 | `/capsules/{id}/reactions` | body `{"emoji":"❤️","lat","lng"}` (emoji ∈ ❤️ 🥹 😂 🙌 🌸) toggles the reaction; must be unlocked → `{"reaction_counts":{…},"my_reactions":[…]}` |

Implementation details (capsules):
- `GET /capsules`, `GET /capsules/{id}`: lat/lng are required (missing or out of range → 422).
- A capsule you cannot see is always 404 (its existence is not revealed): `"Capsule not found"`. Visible = yours, or a friend's `friends` / `public` capsule, or anyone's `public` capsule.
- Comments and reactions (`POST /capsules/{id}/comments`, `/reactions`) are open to everyone who can see the capsule, strangers included for `public` ones, once it is unlocked for them (same 403s as before). Visible but not yours, `DELETE` → 403 `"Only the author can delete this capsule"`.
- Locked actions → 403: too far `"This capsule is still locked: go back to the spot (within {radius} m) to open it"` (the hint circle does not count; an account that opened the capsule before never gets these); before `open_at` `"This capsule hasn't reached its opening time yet. Come back once it opens"`.
- When a capsule is both too far and not yet open, `lock_reason="too_far"`.
- **Unlock on site** (ARCHITECTURE §1): someone else's capsule is shown with a hint circle (`lat`/`lng` its centre, `approx_radius_m = 150` (`capsules.service.HINT_RADIUS_M`), `distance_m` measured to that centre) until the viewer is on site (within `unlock_radius_m` of the real spot) or has opened it before; then the exact spot is returned (`approx_radius_m = null`) and, once `open_at` has passed, the capsule opens. The circle is only a hint: standing inside it reveals and opens nothing, so the viewer looks around inside it. Your own capsules always have the exact spot. Applies to `GET /capsules` and `GET /capsules/{id}`.
- **Permanent unlock**: the first time `GET /capsules`, `GET /capsules/{id}` or `POST /capsules` shows a capsule unlocked for the signed-in viewer, the server stores a `capsule_unlocks` row; from then on `is_unlocked = true` and `lock_reason = null` for that account at any position, and comments / reactions work from anywhere. `distance_m` still reports the current distance.
- While locked, `comment_count`, `reaction_counts`, `my_reactions` and `has_photo` are still returned; only `body`, `comments` and `photo_url` are hidden.
- Photos live in a private Supabase Storage bucket (`capsule-photos`); the backend uploads them with the project's service key and hands out short-lived signed links.
- A GIF is stored as uploaded, so an animation keeps moving (`image/gif`, `.gif`), except that the server rebuilds it without metadata blocks: it keeps only the image data, frame timing (graphic control) and the NETSCAPE2.0 / ANIMEXTS1.0 loop count, and drops comments, plain-text and every other application extension (e.g. XMP) and anything after the trailer. JPEG, PNG and WebP are stored as sent; the web client only sends JPEGs it re-encoded on a canvas, which carry no EXIF.
- Videos are never uploaded. The web client turns a picked video into a JPEG still or, opt-in, an animated GIF on the device and sends that as `photo`; there is no video API.
- **`open_at`**: optional; omit it, or send `null` or `""`, for no time lock (the capsule opens as soon as someone is on site). When given it must be **strictly in the future at creation time**, otherwise 422 with `"open_at must be in the future. Leave it empty if the capsule should open as soon as someone is on site"`. Any ISO 8601 date or datetime is accepted and stored as UTC ISO (milliseconds + `Z`); a date-only value (`2099-01-01`) means UTC midnight, so today's date is rejected. The web client sends a full ISO UTC datetime (`Date.toISOString()`, e.g. `2027-03-14T11:00:00.000Z`) chosen from presets or a `datetime-local` input, and refreshes the list by itself when the earliest loaded `not_yet` capsule reaches its `open_at`. Seed rows bypass the future-only rule.
- `place_label` is optional (≤ 80); it defaults to `area_label_for(lat, lng)`. Merchant accounts can create capsules too.
- Capsules and comments have no `author_role` (roles only appear on reviews and chat).

## stamps (`features/stamps`): stamp collection

Three **stamp areas** (circles defined in code, `STAMP_AREAS` in `backend/app/features/stamps/areas.py`): Ookayama & Jiyugaoka, Central Tokyo, Funabashi. Each area has up to **6 stamps**: the best reviewed places in it by a score that weighs locals' reviews twice as much as travelers', at most 2 per category (see below). They are ranked **once a day, at 00:00 Japan time**, and the same picks are the day's **hidden gems** (`hidden_gem: true` in Discover). Which place a stamp is stays hidden until you are close: Discover shows a gem as a locked "?" circle until you are within 500 m, and this API never names a stamp you have not collected. Walk within **150 m** (`COLLECT_RADIUS_M`) of a stamp's place and it is yours. Collect every stamp of an area and you have its **badge** (`complete`).

```jsonc
// StampArea
{ "id": "funabashi",                // ookayama_jiyugaoka | central_tokyo | funabashi
  "name": "Funabashi",              // English; clients may show a translated name by id
  "lat": 35.6965, "lng": 139.9731, "radius_m": 4000,  // the area's circle
  "total": 6,                       // how many stamps the area has today (6; fewer with few places or categories)
  "collected_count": 2,             // = stamps.length
  "complete": false,                // total > 0 and every stamp collected (the badge)
  "completed_at": null,             // when complete: collected_at of the last stamp; otherwise null
  "stamps": [CollectedStamp] }      // only the stamps you collected, oldest first

// CollectedStamp
{ "place_id": "plc_kamo_turtles", "name": "Turtle stepping stones on the Kamo River delta",
  "category": "nature", "collected_at": "…Z" }
```

| Method | Path | Description |
|---|---|---|
| GET 🔒 | `/stamps` | `{"areas": StampArea[]}`: every area in a fixed order, with your progress |
| POST 🔒 | `/stamps/check` | body `{"lat","lng"}` (your current position): collects every stamp whose place is within 150 m → `{"collected": CollectedStamp[], "area": StampArea \| null}`. `collected` holds only the stamps this request collected (usually `[]`); `area` is the area whose circle, widened by 150 m, contains the position (with your progress after this request), or `null` outside every area. lat/lng out of range → 422. |

Implementation details (stamps):
- **Secret until collected**: no response of this API ever names, locates or counts by category an uncollected stamp. An area only says how many stamps it has (`total`) and lists the ones you collected. (Discover's locked hidden gems are the same places, with only their category and an approximate circle.)
- **Score** (`stamps.scoring.place_score`): a Bayesian average of the place's reviews where a `local` review counts twice and a `traveler` review once, plus a prior of 2 votes at 3.5 stars: `(2 × 3.5 + 2 × Σ local + Σ traveler) / (2 + 2 × n_local + n_traveler)`. So one 5-star review does not beat a place many people love. Ties go to the smaller place id.
- **Pick** (`stamps.scoring.pick_stamps`): walk the places by score; first take the best place of each category not taken yet until there are 6, then fill the free slots with the best remaining places whose category has only one pick so far. A category never has more than 2 stamps, so an area with few reviewed places or few categories has fewer than 6. Every place whose spot lies inside the area's circle and that has **at least one review** (local or traveler; an unreviewed place is never a stamp or a hidden gem) is a candidate, except events (temporary places, `expires_at` set) and unverified local spots (`verified: false`, no local review yet; they become candidates once a local reviews them).
- **Ranked once a day, stored**: at 00:00 Japan time (and at the first request of a day, if the server was asleep) the picks are computed and stored per day (`daily_picks`, kept for auditing; ARCHITECTURE §1 "Hidden gems & stamps" has the full rule and a query to read them). During the day the set does not change: new reviews or places count from the next ranking. Your collections are stored too (`stamp_collections`, one row per account and place); a collected place that is not in the day's set does not count for `total` / `collected_count`. A place that leaves the set and later comes back is a new stamp: only a collection made during its current unbroken run in the set counts, and `POST /stamps/check` collects it again (the row's `collected_at` moves; it is listed in `collected` once more). So a full area can drop to 5 of 6 when a stamp is replaced, until the new one is collected.
- **Hidden gems**: every stamp is a hidden gem, and 150 m is inside the 500 m reveal radius, so collecting a stamp also reveals it for good (a `place_unlocks` row, as when Discover reveals it). A collected stamp therefore always has its name.
- Positions are reported by the client and trusted (prototype), as everywhere else.
