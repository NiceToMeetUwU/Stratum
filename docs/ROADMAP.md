# Roadmap: from prototype to production web + app

Current state: a zero-build web prototype (FastAPI + Supabase Postgres + native ES modules) with a versioned `/api/v1`; `docs/ARCHITECTURE.md` describes what it does today. The items below are roughly in priority order. Before starting any of them, write the contract into `docs/API.md` / `docs/ARCHITECTURE.md`.

## 1. Web → app

1. **PWA**: `manifest.webmanifest` exists; add a service worker (offline shell, map tile cache), an install prompt, and a theme-color that follows the mode.
2. **App shell** (pick one; both use the same `/api/v1`):
   - **Capacitor** wrapping the current web app: the fastest way into the stores, with native location, push notifications and file picking.
   - **React Native / Flutter** UI rewrite: the best experience; the backend and API contract stay the same.
3. API contract tests: turn the fields in API.md into OpenAPI / JSON Schema checks shared by backend, web and app.

## 2. Accounts and authentication

- Accounts are a username + password (scrypt hashes in our own `users` table, no email, no password rules by product decision), with 30-day sessions that logout ends. Next: rate limiting of login / signup attempts (there is none yet, and empty passwords are allowed), OAuth providers (Google / Apple / LINE) or phone-number OTP, "sign out everywhere", changing the username or password, and account deletion.

## 3. Location trust and anti-spoofing

- Today the client sends its position (location simulator). Production needs server-side plausibility checks (speed, jump distance), native device location, and flagging of suspicious behaviour.
- The "local" rule must resist gaming: for example, the "frequent place" rule should require long-term, continuous location data, not just an imported file. This matters more now that review roles use the frequent rule at the place's location: importing a fake timeline could make someone a "local" reviewer anywhere.
- Capsule unlocking, chat role snapshots and every "unlock on site" reveal (hidden gems, friends' trails, capsule spots) must be based on positions the server trusts. Today anyone can send a fake `lat`/`lng` and reveal them.

## 4. Footprint privacy

- Encrypt footprints and capsule contents (at rest at least; evaluate end-to-end).
- Retention limits and one-click delete / export (privacy law, GDPR).
- Finer-grained sharing: specific friends, time ranges, blurring points near "home", delayed publishing.
- Chat location privacy: reading a chat room (and the deprecated `GET /chat/nearby`) does not require sign-in. Message positions are snapped to a ~150 m grid, but every message still carries the author id, which could be used to follow someone around. Production should require sign-in (and perhaps return only `distance_m` / `area_label`). This changes the API contract (ChatMessage).

## 5. Automatic footprints and push notifications

- Record footprints automatically with background location (app), replacing manual imports; be careful about battery use and permission prompts.
- Push notifications: approaching a friend's capsule, a capsule reaching its `open_at`, someone commenting on your capsule, a reply in the nearby chat.

## 6. Merchants

- Merchant applications beyond shop codes (`STRATUM_SHOP_CODES`): identity / storefront verification, a review process.
- Exposure plans and billing (subscription or performance-based), dashboard reports (impressions, clicks, reviews).
- Photo uploads for recommendations (object storage + CDN), opening hours.

## 7. Content moderation

- Reporting (reviews, chat, capsule comments), blocking users, an admin console.
- Automatic filtering (spam, personal data leaks) and rate limits.

## 8. Localization

- The UI ships in English (default), Traditional Chinese and Japanese; add Korean.
- Automatic translation of user content (reviews, chat), keeping the original.
- Replace the prototype's offline area list (`core/areas.py`) with a real reverse-geocoding service that returns localized area names.

## 9. Infrastructure and scaling

- **Database**: now Supabase Postgres with Supabase CLI migrations. Next: **PostGIS** (spatial indexes, radius queries, trail segments), native `timestamptz` / `boolean` / `jsonb` columns. Consider storing each import's `utc_offset_hours` instead of computing it per request.
- **Chat scaling**: the WebSocket ConnectionManager lives in a single process's memory; multiple workers or machines need **Redis pub/sub** (or equivalent) for message fan-out and presence.
- **Chat rooms** (one per ward or municipality, `chat/rooms.py`), left for later:
  - Remove the deprecated `GET /chat/nearby` (and the circle presence in `chat/ws.py`) once no client calls it.
  - Area data covers only the demo prefectures (Tokyo, Kanagawa, Chiba, Kyoto, Osaka, Hiroshima, Ishikawa); elsewhere, Hokkaido included, rooms are ~5 km geohash cells. To add prefectures, download their N03 zips and rerun `scripts/build_chat_areas.py` (all of Japan is roughly 7 MB of JSON: consider loading it lazily per prefecture).
  - Split busy rooms into smaller cells, and a UI to browse other rooms (the API already allows reading any room).
  - Licence: N03 is CC BY 4.0 and the panel shows the credit. Still unverified: whether derived data must also show a Survey Act approval number.
  - The N03 data is as of 2026-01-01: rebuild after municipal mergers or new designated cities.
- **Pop-up chats** (`chat/popups.py`), left for later: keeping history after a chat ends (today everything is deleted), notifications when one opens nearby, reporting and blocking before launch (bubbles show who is near a spot now), and timers that survive a restart (today a lazy delete covers it).
- Remove prototype-only code: `chat/demo_autoreply.py`, the location simulator.
- Observability: structured logs, error tracking, metrics. CI already runs pytest and the JS / i18n checks; add a linter.
- **Map tiles**: the prototype uses Esri's Light Gray Canvas tiles without an API key, which is only acceptable for prototype use. Before launch, get an ArcGIS key or switch to a keyed provider with an SLA (MapTiler, Mapbox, Stadia, ...) or self-hosted vector tiles with a matching quiet style.
