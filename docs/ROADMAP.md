# Roadmap: from prototype to production web + app

Current state: a zero-build web prototype (FastAPI + Supabase Postgres + native ES modules) with a versioned `/api/v1`. The items below are roughly in priority order. Before starting any of them, write the contract into `docs/API.md` / `docs/ARCHITECTURE.md`.

## Done in the prototype

- **Place-relative review roles**: a review's `author_role` is the reviewer's role relative to the reviewed place (home radius or the "frequent place" rule), not where they stand when posting. `GET /places/{id}` returns `viewer_role` so the review form can preview it. (This replaced the earlier "local only within 10 km of the place" distance check.)
- **Footprint import by date range**: `date_from` / `date_to` import a single trip out of a multi-year timeline; the 200,000-point cap applies after filtering.
- **Viewport-based trail loading**: the web client loads `GET /footprints` for the visible map area (`bbox`), refetches on `moveend` when the view leaves the loaded area or the zoom changes a lot, so the per-trail `max_points` budget is spent on screen.
- **Unlock on site**: the map is free to browse, but hidden gems, friends' trails and friends' capsule spots only reveal their details near the viewer, enforced server-side with keyed approximate circles (ARCHITECTURE §1). Follow mode keeps the camera on the user until they drag the map.
- **Request-level upload limit**: bodies over 100 MB get 413 before parsing (both `Content-Length` and chunked uploads).
- **Session expiry**: demo tokens expire after 30 days; expired rows are pruned at login.
- **Antimeridian- and pole-safe radius queries** (`core.geo.bbox_sql`).
- **Consistent transactions**: every service leaves commits to the router (`with transaction(conn):`).
- **English-first UI** with a complete Traditional Chinese (zh-TW) translation and an i18n key checker (`scripts/check_i18n.py`).

## 1. Web → app

1. **PWA**: `manifest.webmanifest` exists; add a service worker (offline shell, map tile cache), an install prompt, and a theme-color that follows the mode.
2. **App shell** (pick one; both use the same `/api/v1`):
   - **Capacitor** wrapping the current web app: the fastest way into the stores, with native location, push notifications and file picking.
   - **React Native / Flutter** UI rewrite: the best experience; the backend and API contract stay the same.
3. API contract tests: turn the fields in API.md into OpenAPI / JSON Schema checks shared by backend, web and app.

## 2. Accounts and authentication

- Replace demo-login with OAuth (Google / Apple / LINE) or phone-number OTP. Sessions already expire (30 days); they still need to be revocable (logout, "sign out everywhere") or move to short-lived tokens with refresh.
- Friend invitations and a friend management UI (friendships currently come only from the seed).
- A flow to set and change "home" (currently from the seed).

## 3. Location trust and anti-spoofing

- Today the client sends its position (location simulator). Production needs server-side plausibility checks (speed, jump distance), native device location, and flagging of suspicious behaviour.
- The "local" rule must resist gaming: for example, the "frequent place" rule should require long-term, continuous location data, not just an imported file. This matters more now that review roles use the frequent rule at the place's location: importing a fake timeline could make someone a "local" reviewer anywhere.
- Capsule unlocking, chat role snapshots and every "unlock on site" reveal (hidden gems, friends' trails, capsule spots) must be based on positions the server trusts. Today anyone can send a fake `lat`/`lng` and reveal them.
- Set `STRATUM_LOCATION_SECRET` in every deployed environment so approximate circles stay stable across restarts and cannot be reversed.

## 4. Footprint privacy

- Encrypt footprints and capsule contents (at rest at least; evaluate end-to-end).
- Retention limits and one-click delete / export (privacy law, GDPR).
- Finer-grained sharing: specific friends, time ranges, blurring points near "home", delayed publishing.
- Nearby-chat location privacy: `GET /chat/nearby` does not require sign-in, and every message returns an exact lat/lng plus the author id, which could be used to track someone. Production should require sign-in and return only `distance_m` / `area_label` (or coordinates rounded to about 500 m). This changes the API contract (ChatMessage).

## 5. Automatic footprints and push notifications

- Record footprints automatically with background location (app), replacing manual imports; be careful about battery use and permission prompts.
- Push notifications: approaching a friend's capsule, a capsule reaching its `open_at`, someone commenting on your capsule, a reply in the nearby chat.

## 6. Merchants

- Merchant applications, identity / storefront verification, review process.
- Exposure plans and billing (subscription or performance-based), dashboard reports (impressions, clicks, reviews).
- Photo uploads for recommendations (object storage + CDN), opening hours.

## 7. Content moderation

- Reporting (reviews, chat, capsule comments), blocking users, an admin console.
- Automatic filtering (spam, personal data leaks) and rate limits.

## 8. Localization

- The UI ships in English (default) and Traditional Chinese; add Japanese and Korean.
- Automatic translation of user content (reviews, chat), keeping the original.
- Replace the prototype's offline area list (`core/areas.py`) with a real reverse-geocoding service that returns localized area names.

## 9. Infrastructure and scaling

- **Database**: now Supabase Postgres with Supabase CLI migrations. Next: **PostGIS** (spatial indexes, radius queries, trail segments), native `timestamptz` / `boolean` / `jsonb` columns, and Supabase Auth instead of demo login. Consider storing each import's `utc_offset_hours` instead of computing it per request.
- **Chat scaling**: the WebSocket ConnectionManager lives in a single process's memory; multiple workers or machines need **Redis pub/sub** (or equivalent) for message fan-out and presence.
- Remove prototype-only code: `chat/demo_autoreply.py`, the location simulator.
- Observability: structured logs, error tracking, metrics; CI (pytest, `check_js.py`, `check_i18n.py`, lint).
- **Map tiles**: the prototype uses Esri's Light Gray Canvas tiles without an API key, which is only acceptable for prototype use. Before launch, get an ArcGIS key or switch to a keyed provider with an SLA (MapTiler, Mapbox, Stadia, ...) or self-hosted vector tiles with a matching quiet style.
