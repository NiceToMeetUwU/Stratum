# Stratum Architecture

> This document is the **single source of truth** for collaborators. Before you change any cross-module contract (tables, API shapes, frontend core interfaces, seed IDs), update this file and `docs/API.md` first, then the code. Code comments refer to its sections by number (§1 to §6), so keep the numbering stable.

## 1. Product concept

Stratum opens straight onto a map. The map has two modes, and you can switch between them at any time:

| Mode | Purpose | Data source |
|---|---|---|
| 🧭 **Discover** (shared: every signed-in account sees the same places and nearby chat) | Places recommended by local merchants and members, the day's hidden gems (the best-reviewed places, see "Hidden gems & stamps"), reviews, nearby group chat | Partner merchants (they provide local recommendations, we provide exposure) |
| 👣 **Footprints** (private) | Your own and your friends' travel trails, time capsules (plus strangers' public capsules nearby under **All**, the default; **Friends** or **Me** narrow the map) | Google Maps Timeline exports imported by users, capsules created by users |

### Account types and roles

- **Account type `account_type`**: `member` (regular user) or `merchant`. A member with a real (username) account becomes a merchant through shop sign-up (`POST /merchant/join` with a code the team hands out, `STRATUM_SHOP_CODES`); demo (seed) accounts cannot, because everyone shares them on the public demo.
- **"I'm a shop owner" `is_shop_owner`** (UserMe): a member opts in with a box when creating the account or with a switch in the account panel (`PATCH /me`). It only decides what the client offers: shop sign-up appears in the account panel for shop owners only, and the server's join rules do not change. Merchants always count as shop owners. Demo accounts see the switch like anyone, but shop sign-up still refuses them (403).
- **Contextual role `role`** (only changes for members; computed from a location):
  - `local`: near home, or at a place the user visits often.
  - `traveler`: anywhere else.
  - `merchant`: merchant accounts always have this role.
- Roles **only** affect the badge shown on reviews and chat messages (and the filters, stats and checks built on it: whether a local spot is verified, see "Local spots", and which places become stamps and hidden gems).
- The role is **snapshotted** when the row is written (`reviews.author_role`, `chat_messages.author_role`); it does not change later, for example if the user moves house.
- Which location the role is computed for:
  - **Role badge / `GET /me/context`**: the user's current position.
  - **Chat messages**: the position the message was sent from.
  - **Reviews**: the **reviewed place's** location, not the reviewer's current position: `role_service.role_for(conn, user, place.lat, place.lng)`. A Kyoto local can review Kyoto spots from anywhere; a Tokyo resident reviewing a Kyoto spot is a traveler there, even if they post from home. `GET /places/{id}` returns this as `viewer_role`, and the Discover review form previews `viewer_role`, never `store.context.role`.

### Reviews

One review per person and place (unique index on `reviews(place_id, user_id)`). Once you have one (including the recommendation you wrote when adding a local spot), the place shows "Edit your review" instead of "Write a review"; editing changes its rating and text, marks it edited, and re-records your role for the place as it is now.

### Local spots

Places come from partner merchants **or from members**. Any member, local or traveler, can add a *local spot* (`POST /places`); merchant accounts use their console instead. It is stored with `merchant_id = NULL` and `added_by_user_id`, is a hidden gem only on days the daily ranking picks it (see "Hidden gems & stamps"; its adder always sees it), and its first review (role relative to the spot, as for any review) is the adder's recommendation and the spot's only text (`description` stays empty; older and seeded spots keep theirs). Other users review it like any place.

- **50 m rule**: you can only add a spot (or move your own) within `ADD_SPOT_RADIUS_M` (50 m, `discover/service.py`) of where you are: the request carries the current position (`here_lat`/`here_lng`), and the add-spot form keeps its pin inside a 50 m circle around the user. Reviews of existing places have no distance limit.
- **Verified or not**: a user-added spot is *unverified* until at least one of its reviews has `author_role = 'local'`; a merchant's place is always verified. This is computed on every read (`verified` in the API, an `EXISTS` on reviews), never stored, so a local's spot is verified at once, a traveler's spot is promoted as soon as a local of that area reviews it, and demoted again if that review's role changes. Discover shows a verified spot as a regular pin (without the name of the user who added it); an unverified one is shown to everyone but drawn smaller and greyed out ("Traveler tip · waiting for a local"), is not counted in "{n} local picks nearby", and is never a stamp or a hidden gem.

### Events

An *event* is a temporary local recommendation (category `event`): a member adds it like a local spot (same 50 m rule; a traveler's event is unverified until a local reviews it), or a shop like its other places, and picks how long it stays on the map (a slider, 1 day by default, at most a week). It is stored as a place with `expires_at`; once that has passed, every query leaves it out (`discover/service.py` `LIVE_SQL`) and its page is 404, so it disappears without a clean-up job (the row stays). On the map its pin is dotted and muted; on its last day (the final 24 hours) it is in full colour with a soft glow (no glow before that). Its detail panel opens with a big countdown to `expires_at` ("Ends in 2d 04:12:33", ticking every second; "Last day!" and the same glow in the final 24 hours, "Ended" at zero). The client also drops the pin when it ends while the map stays open (an open panel stays and shows "Ended"). Events have no joining or RSVP. An event stays an event, and other places never become one; a shop's own category is never `event`.

### Role rules (`backend/app/features/users/role_service.py`)

1. `account_type == 'merchant'` → `merchant`, reason=`merchant`
2. Distance from home ≤ `HOME_RADIUS_M` (20 000 m, about the size of Tokyo) → `local`, reason=`home`
3. The user's own `footprint_points` within `FREQUENT_RADIUS_M` (1500 m) of the location fall on ≥ `FREQUENT_MIN_DAYS` (4) distinct local dates → `local`, reason=`frequent`
4. Otherwise → `traveler`, reason=`away`

The constants live in `backend/app/core/config.py`. "Local date" means UTC + round(lng / 15) hours, with halves rounded up (`floor(lng / 15 + 0.5)`, the same as JavaScript's `Math.round`); footprints uses the same rule everywhere.

### Unlock on site (free map, gated details)

The map is always free to pan and zoom, so travelers can plan and merchants get exposure. The sense of adventure comes from **details that only appear when you are there**, measured from the position the client sends (`lat`/`lng`):

| Content | From afar | Revealed within | Revealed |
|---|---|---|---|
| Regular places | Everything | — | — |
| **Hidden gems** (`hidden_gem = true`: today's stamps, see "Hidden gems & stamps") | Category, area, rating summary, and an approximate circle (`approx_radius_m`) | `HIDDEN_GEM_REVEAL_RADIUS_M` (500 m) of the place, or anywhere inside its approximate circle; then **permanently** for that account | Name, description, tags, photo, merchant, exact spot, reviews |
| **Friends' footprints** | Trip title and a coarse hint (`hint`, rounded to `HINT_GRID_DEG`, ~11 km) | `FRIEND_TRAIL_REVEAL_RADIUS_M` (5 km) of each point | The trail points near you |
| **Friends' capsules**, strangers' public capsules | Title, place label, an approximate circle | Anywhere inside the approximate circle, or `unlock_radius_m` of the capsule | Exact spot and (once `open_at` has passed) the content; then **permanently** for that account |
| Your own footprints and capsules, a merchant's own places, the local spots you added | Everything | — | — |

Rules:
- **Gating is server-side.** Locked details are never sent to the client; hiding them in the UI is not enough.
- An approximate circle comes from `core.unlocks.approx_centre(item)`, i.e. `core.geo.approximate_point(id, lat, lng, APPROX_RADIUS_M, config.location_secret())`: a centre 25–75 % of the radius away from the real spot, stable per id and keyed by a server secret (`STRATUM_LOCATION_SECRET`), so repeated requests cannot be averaged or reversed. Radius filters, sorting and `distance_m` for locked items use that centre, never the real spot.
- **Permanent unlocks (hidden gems and capsules):** the first time a signed-in viewer's position reveals a hidden gem, the discover read endpoints store a `place_unlocks (user_id, place_id, unlocked_at)` row (`core.unlocks.record_unlocks`; collecting a gem as a stamp stores one too, see "Hidden gems & stamps" below), and `is_revealed` treats that gem as revealed for the account from anywhere. Likewise the first time a capsule is shown unlocked to a viewer (on site and past `open_at`), the capsule endpoints store a `capsule_unlocks (user_id, capsule_id, unlocked_at)` row, and `capsules.service.evaluate_lock` treats it as open for that account from anywhere (the author included). Other accounts are not affected. Friends' footprints still depend on the current position.
- Positions are reported by the client and trusted (prototype). Spoofing protection is out of scope (see ROADMAP).
- Walking into an approximate circle always reveals the item, and for capsules also opens it (if `open_at` has passed), so the viewer never has to look for a second, smaller circle. Both are checked by `capsules.service.is_on_site` (used by `visible_spot` and `evaluate_lock`); the circle test itself is `core.unlocks.in_approx_circle`, shared with hidden gems. For hidden gems the radii do not cover it (a point of the circle can be up to 700 m from the spot), so `discover.service.is_revealed` also reveals a gem to a viewer inside its circle. This tells the viewer nothing new: the circle is already public. The web client reloads `/places` as soon as the position enters a locked gem's circle.

### Hidden gems & stamps: daily ranking rule (`features/stamps`)

A collecting game on top of Discover. Five **stamp areas**, each a circle defined in code (`STAMP_AREAS` in `backend/app/features/stamps/areas.py`): Ookayama & Jiyugaoka, Central Tokyo (Shibuya, Shinjuku and Shimokitazawa), Funabashi (with Nishi-Funabashi), Kyoto (Demachiyanagi, Nishijin, Fushimi) and Onomichi. The circles do not overlap and stay more than 300 m apart.

**One ranking a day decides both.** Once per day, at **00:00 Japan time** (JST, UTC+9; every area is in Japan and Japan has no daylight saving time), the server ranks every area's places and stores the result (the *daily picks*). That day's picks are the areas' **stamps** and the app's **hidden gems**: `places.hidden_gem` is 1 for exactly them and 0 for every other place, including every place outside the five areas. Nobody sets the flag by hand: merchants no longer can (docs/API.md "discover"), and the seed's own values are only a starting state. The rule is for the team (it is not shown to users), so this section is the place to audit it:

1. **Candidates** (`_CANDIDATES_SQL` in `stamps/service.py`): every place whose real spot lies inside the area's circle (bbox prefilter, then haversine) **and that has at least one review** (local or traveler: a gem is earned through reviews), except events (`expires_at` set: temporary) and unverified local spots (no review by a local yet, see "Local spots"). A verified local spot can be picked. An unreviewed place is never picked, not even as the only place of its category.
2. **Score** (`stamps/scoring.py` `place_score`): a Bayesian average of the place's reviews in which a review written as a `local` counts 2 times and one written as a `traveler` 1 time, pulled towards a prior of 3.5 stars worth 2 votes:
   `score = (2 × 3.5 + 2 × Σ local ratings + 1 × Σ traveler ratings) / (2 + 2 × n_local + 1 × n_traveler)`.
   One 5-star review gives 4.25 (local) or 4.0 (traveler), so it does not beat a place many people love. Scores are rounded to 9 decimals, so equal scores compare equal.
3. **Order**: higher score first; ties go to the smaller place id (byte order).
4. **Pick** (`pick_stamps`), **6 per area** (`STAMPS_PER_AREA`), **at most 2 per category** (`MAX_PER_CATEGORY`): first walk the order and take the best place of each category not taken yet (so the best categories come first) until there are 6; then walk the order again and fill the free slots with the best remaining places whose category has only one pick so far. A category never gets a third pick, so an area with few reviewed places or few categories gets fewer than 6 (Onomichi's six seeded places in four categories give 5).
5. **When**: `stamps.service.ensure_today()` ranks the current JST day unless it was ranked already. It runs at server start-up and from an in-process timer just after each 00:00 JST (`stamps/daily.py`, started by `main.py`'s lifespan; `STRATUM_DAILY_PICKS_TIMER=0` turns the timer off), before every stamps and Discover request (`stamps.router.ensure_daily_picks`: a server that slept over midnight, like the free Render instance, is right on its first request), and as the last seed step (`stamps/seed.py`), so `python -m backend.app.seed --reset` leaves a consistent database. A day is ranked **once**: the picks do not change during the day, whatever reviews arrive; they count from the next midnight. Open clients follow without a reload of the page: Discover reloads its pins and area bubbles (and an open place, without "you found a hidden gem" toasts for yesterday's locked gems) and the stamps feature re-checks 5 s after each 00:00 JST (`MIDNIGHT_GRACE_MS`), or when the page comes back into view on a new JST day (a sleeping device runs no timers). A signed-out page does nothing. A database with no places yet records nothing, so seeding it later still gets its picks.
6. **Concurrency**: the run row (`daily_pick_runs`) is inserted first with `ON CONFLICT DO NOTHING`, in the same transaction as the picks and the `hidden_gem` update. A second server or request waits for the first one's commit and then does nothing.
7. **Where it is stored** (migration `20261219200000_daily_picks.sql`): `daily_pick_runs (day, computed_at)`, one row per ranked day, and `daily_picks (day, area_id, place_id, place_name, category, rank, score, local_count, traveler_count, computed_at)`, where `day` is the JST date `'YYYY-MM-DD'` and `rank` the pick order (1 = picked first). It is an audit record: `place_name` and `category` are copied when the day is ranked and `place_id` has no foreign key, so old days stay readable after a place is renamed or deleted (a deleted place just leaves the day's stamps). Old days are kept. To see a day's picks with their scores (no join needed):

   ```sql
   select area_id, rank, place_id, place_name, category, round(score::numeric, 3) as score,
          local_count, traveler_count, computed_at
     from daily_picks
    where day = '2026-12-20'            -- the date in Japan
    order by area_id, rank;
   ```

What it means in the app:

- **Hidden gems** are locked until you get close (see "Unlock on site"), so the map shows today's stamps as "?" circles with their category. Since the gems are the stamps, a stamp is no longer a complete secret: what stays hidden until you are within 500 m is which place it is. The stamps API still never names an uncollected stamp; it only says how many stamps an area has.
- A place can be a gem one day and a regular place the next. Unlocks stay (`place_unlocks`), so a gem you revealed stays revealed if it is picked again. A shop always sees its own places, and a member always sees the local spots they added.
- You **collect** a stamp by being within `COLLECT_RADIUS_M` (150 m) of its place's real spot (`POST /stamps/check` with the current position); the collection is stored per account and place (`stamp_collections`). Every stamp is a hidden gem and 150 m is inside the 500 m reveal radius, so collecting it also stores its `place_unlocks` row.
- A collection counts only during the place's **current stint** in the set: the unbroken run of ranked days up to today (a day nobody ranked does not break it; `stamps.service.stints`). The replacement for a stamp that dropped out starts uncollected, so a full area can fall to 5 of 6; a place that returns after a break must be collected again (the old `stamp_collections` row is kept and its `collected_at` moves on re-collection). Badges follow: `complete` is today's state, not a trophy.
- Progress counts the collected places that are in the area's picks of the day; collect every stamp of an area and you have its **badge**. When a new day's ranking changes the set, a collected place can drop out of it (its row is kept, and it counts again if the place comes back).

## 2. Tech stack (deliberately zero-build)

- **Backend**: Python 3.10+, FastAPI, PostgreSQL on Supabase via `psycopg` 3 (connection pool), no ORM. Schema as code in `supabase/migrations/` (Supabase CLI). Only the backend talks to the database; the browser never gets database credentials or Supabase keys.
- **Frontend**: native ES modules (`<script type="module">`), no Node or bundler; Leaflet 1.9 (CDN). The basemap is **Esri Light Gray Canvas** (base + reference-label tile sets, no API key): a deliberately quiet map with English/romanized labels and no POI icons, so the app's own pins stand out. Labels sit in their own Leaflet pane above route lines and below markers (`web/js/core/map.js`). Fine for prototype use; get an ArcGIS key or move to a keyed provider (MapTiler, Mapbox, ...) or self-hosted tiles before production (see `docs/ROADMAP.md`). On touch devices the +/- zoom buttons are hidden (pinch to zoom).
- **Tests**: pytest + FastAPI TestClient. Dev scripts `scripts/check_js.py` and `scripts/check_i18n.py` use `esprima` (in `requirements-dev.txt`).
- **UI language**: English (`en`) is the default; Traditional Chinese (`zh-TW`) and Japanese (`ja`) are maintained as complete secondary languages (§5).
- Native app later: the backend is API-first, and the frontend is already mobile-first with a PWA manifest. We can wrap the web app with Capacitor, or rewrite the UI in React Native / Flutter against the same `/api/v1`. See `docs/ROADMAP.md`.

## 3. Directory layout (split by feature, so work divides cleanly)

```
stratum/
├─ README.md  CONTRIBUTING.md  CLAUDE.md   # start here; CLAUDE.md guides AI coding sessions
├─ run.py                          # dev server: python run.py → http://127.0.0.1:8000
├─ requirements.txt  requirements-dev.txt
├─ .env.example                    # every setting the app reads (copy to .env)
├─ render.yaml                     # the public demo on Render (docs/DEPLOY.md)
├─ .github/workflows/ci.yml        # checks + tests on every PR; deploy hook on main
├─ docs/                           # ARCHITECTURE (this file), API, ROADMAP, DEMO (demo script),
│                                  #   DEPLOY (Render), design/ (feature designs)
├─ supabase/                       # Supabase CLI: migrations/ (the schema), config.jsonc (the local stack)
├─ scripts/                        # check_js.py, check_i18n.py (run in CI); gen_sample_*.py write the sample years
├─ samples/google-timeline/        # timeline files; the seed and the tests load some of them by name
├─ backend/
│  ├─ app/
│  │  ├─ main.py                   # create_app(): routers, body-size middleware, static files, schema check on startup
│  │  ├─ core/                     # shared by all features: config (constants), db, ids, geo, areas, access, unlocks,
│  │  │                            #   security (sessions), schemas, middleware, storage, seeding
│  │  ├─ seed/                     # python -m backend.app.seed: run_seed() runs each feature's seed in order (§6);
│  │  │                            #   users.py (people and merchants), kanto/ (the second cast)
│  │  └─ features/<feature>/       # users, discover, chat, footprints, capsules, stamps: router.py → service.py, plus
│  │                               #   schemas.py, seed.py and feature modules, e.g. users/role_service.py (role
│  │                               #   rules), users/passwords.py + usernames.py (accounts), chat/ws.py, chat/rooms.py (+ data/areas_jp.json), chat/popups.py + popups_router.py (pop-up chats) and demo_autoreply.py (prototype only), footprints/parsers.py
│  │                               #   (import formats) and routes.py (seed routes), capsules/photos.py and gif.py (GIF sanitizer),
│  │                               #   stamps/areas.py (the stamp areas), scoring.py (stamp picks) and daily.py (the daily ranking)
│  └─ tests/                       # conftest.py (fixtures and helpers), test_<area>.py; test_access.py classifies every route
└─ web/                            # served by FastAPI as static files (/)
   ├─ index.html  manifest.webmanifest  icons/
   ├─ css/                         # tokens.css, base.css, shell.css + features/<feature>.css + polish.css (last)
   ├─ js/
   │  ├─ main.js                   # boot sequence, initializes each feature in order
   │  ├─ core/                     # api, store, events, map, i18n, geo, dom, ui: the ctx interfaces (§5)
   │  ├─ i18n/core.js              # strings for core / the app shell ("core." keys, shared)
   │  └─ features/<feature>/       # session, discover, chat, footprints, capsules, stamps, onboarding: index.js (init(ctx)), i18n.js and
   │                               #   the feature's modules; each index.js starts with a list of its files
   ├─ assets/places/               # one SVG illustration per seeded place (style guide in its README)
   └─ dev/                         # /dev/trips.html, the trip finder's developer page: not linked from the app; served only to developer accounts (§4)
```

> Besides the required `index.js` (exports `init(ctx)`) and `i18n.js`, each feature owner splits their files as they see fit. Features use core only through `ctx` and never import another feature directly. The one exception: a feature's `i18n.js` (and session, which switches languages) may `import { registerMessages, getLang, setLang } from '../../core/i18n.js'` directly (the same functions are on `ctx.i18n`).

**Ownership**: each feature folder (backend and frontend) usually has one owner. CONTRIBUTING §1 lists the owners and the shared files; call out changes to shared files in the PR description. New tables go in a new migration (CONTRIBUTING §5); **never edit** a migration that has been merged.

## 4. Backend conventions

- Every API path is prefixed with `/api/v1`, JSON in and out. Errors use FastAPI's default `{"detail": "..."}`; `detail` strings are English.
- Each feature's `router.py` exports `router = APIRouter(prefix="/xxx", tags=["xxx"])`, and `main.py` mounts them all with `app.include_router(router, prefix="/api/v1")`. **Exceptions**: the `users` router (`/health`, `/auth/…`, `/me…`, `/users/search`, `/presets`, `/areas/…`) and the `discover` router (`/places…`, `/merchants/…`, `/merchant/…`) have no prefix and sit directly under `/api/v1`; `docs/API.md` is authoritative for their paths. New features should use a prefix.
- **Transactions: routers own them, services never commit.**
  - Service functions (`service.py`) never call `conn.commit()`. Every service docstring says so.
  - Routers wrap every write in `with core.db.transaction(conn): ...` (commit on success, rollback on error). One request = one transaction. Side effects that must see committed data (for example the chat WebSocket broadcast) run after the `with` block.
  - Any other caller of a write function (scripts, tests, the demo auto-reply) must also use `transaction(conn)`, or the write is lost when the connection closes.
  - Seed functions never commit either; `run_seed()` commits once after all seeds ran (rollback on failure).
- Layers: `router.py` (HTTP, validation, permissions) → `service.py` (business logic + SQL). Pure functions (parsers, role rules) must be testable on their own.
- DB: `core.db.get_conn()` returns a `core.db.Connection` borrowed from a psycopg pool (`DATABASE_URL`); `close()` rolls back anything uncommitted and returns it. The FastAPI dependency `core.db.conn_dep` does this once per request. Rows act as dicts (`row["col"]`) and also allow `row[0]`; `numeric` results (e.g. `ROUND(AVG(x), 2)`) come back as `float`.
- SQL is PostgreSQL, written with sqlite3-style placeholders: `?` (positional) or `:name` (named). `core.db.translate_sql` turns them into psycopg's `%s` / `%(name)s` (skipping string literals, comments and `::` casts) and escapes literal `%`. Things that do not exist in Postgres: `rowid` (order by `seq` / `id` instead), `INSERT OR IGNORE` (use `ON CONFLICT DO NOTHING`), `SUM(bool)` (use `COUNT(*) FILTER (WHERE ...)`).
- Schema: `supabase/migrations/<timestamp>_<desc>.sql`. Text columns use `COLLATE "C"` (byte order, as in SQLite), coordinates are `double precision`, and tables that need an insertion-order tie-breaker have a `seq` identity column. Every table has row level security enabled **with no policies**, so Supabase's Data API exposes nothing; the backend connects as the database owner. `public.schema_migrations` only holds seed-content markers (Supabase tracks migrations in `supabase_migrations`).
- IDs: `core.ids.new_id("plc")` → `plc_` + 12 hex chars. Times are always UTC ISO 8601 strings ending in `Z` (`core.ids.now_iso()`).
- Booleans are stored as 0/1 and returned as true/false; JSON array columns (such as `tags`) are stored as JSON TEXT.
- **Geo prefilters**: for "within radius" queries, prefilter in SQL with `core.geo.bbox_sql(lat, lng, radius_m, lat_col, lng_col)` → `(sql_fragment, params)`, then re-check each candidate with `haversine_m`. `bbox_sql` handles the antimeridian (splits the longitude test into `lng >= a OR lng <= b`) and drops the longitude test when the circle touches a pole. The underlying `bbox_around()` is conservative (it always contains the full circle) and may return longitudes outside [-180, 180], so do not use its raw output as a SQL filter.
- **Request body limit**: FastAPI parses a JSON body before dependencies such as `get_current_user` run, so `core.middleware.BodySizeLimitMiddleware` (installed in `main.py`) bounds what an anonymous client can make the server hold. Every request gets `config.MAX_REQUEST_BODY_BYTES` (64 KiB); larger gets 413 `{"detail": "Request body is too large (limit 64 KB)."}`. `main.BODY_LIMITS` raises it per `(method, path)`: `POST /capsules` to `CAPSULE_REQUEST_BODY_BYTES` (9 MiB, a base64 photo) and `POST /footprints/import` to `IMPORT_REQUEST_BODY_BYTES` (100 MiB). A raised limit applies only when `has_live_session` finds a live session for the Bearer token or cookie (one DB lookup, before the body is read); otherwise a body above the default gets 401 `Not authenticated`. The middleware checks `Content-Length` up front and also counts chunked / streamed bodies (raising `BodyTooLarge` / `BodyNeedsSession`, `HTTPException` subclasses), so oversized uploads are cut off before they are parsed. A new route that needs a bigger body must be added to `BODY_LIMITS`.
- **Live updates** (`core/live.py`): after a write commits, a router calls `live.publish(topic, event)` (subscribers of e.g. `place:<id>`) or `live.publish_near(lat, lng, event)` (connections positioned within 20 km). Events are invalidation signals only (`{"kind": ..., ids}`); clients refetch through REST, so visibility rules never move into the socket. Publishing from a sync router is safe (it hops onto the event loop) and a no-op when nobody is connected. In memory: one server process only.
- Locations are sent by the client during the prototype: the device's real GPS for normal accounts, the location simulator for developer accounts (§4 "Developer accounts"). Hiding the simulator does not stop a client from sending any position; production needs server-side verification / anti-spoofing, see ROADMAP.
- Environment variables: `.env.example` lists every one, with its default. They come from the shell or a `.env` file (gitignored), which `run.py` and the seed command load. Secrets (the database URL, the Supabase service key, shop codes) stay on the server; the browser only ever gets signed links.

### Authentication

- **Real accounts** are a **username and a password**, kept in our own `users` table: no email anywhere, no Supabase Auth. `/auth/signup` creates the profile (member, display name defaults to the username) and signs in at once; `/auth/login` checks the password. Usernames (`users/usernames.py`): 1-30 characters, letters and digits of any script, `_ . -`, stored normalized (NFKC, casefolded, trimmed) under a unique index, so they are unique case-insensitively. **Passwords have no rules** (product decision): any string up to 128 characters, the empty one included; the cap only bounds the hashing work.
- Passwords are stored only as **scrypt hashes in `users.password_hash`** (`users/passwords.py`, standard library: random 16-byte salt, n=2^14, r=8, p=1, written as `scrypt$n$r$p$salt_b64$hash_b64`, checked with `hmac.compare_digest`). The plain password is never stored or logged. A login for an unknown username or a demo account runs one scrypt as well, so timing says little (signup's 409 reveals taken names anyway). There is no rate limit yet (ROADMAP).
- **Real vs demo account**: `users.password_hash IS NOT NULL` is a real account, `IS NULL` a seeded demo account. Seed users have a username (their demo name, the id without `u_` / `u_m_`: `an`, `kamo`, so nobody can sign up under it) but no password, so `/auth/login` never signs them in. Every "demo account?" check uses this (`core/security.py`, `users/service.py`, `POST /merchant/join`, the chat demo auto-reply). `users.auth_user_id` (the old Supabase Auth link) is no longer used; the username migration gives any row that has one the unusable hash `!`, so an old email account stays real (locked) instead of becoming a demo account.
- Sign-up also takes the "I'm a shop owner" box (`is_shop_owner`, §1).
- After the password check, the backend issues **its own** opaque session token, exactly like demo login. It travels **only in an HttpOnly cookie** (`stratum_session`, SameSite=Lax, Secure on https), so page scripts (and an XSS bug) cannot read it; the `sessions` table stores only `sha256(token)`. Scripts and tests may send `Authorization: Bearer <token>` instead. Cookie-authenticated writes must carry `X-Requested-With: stratum` (another site cannot add that header without a CORS preflight). The chat WebSocket reads the cookie and refuses handshakes from a foreign `Origin`. Logout deletes the session row and clears the cookie.
- **Everyone signs in.** Apart from `/health` and the sign-in endpoints, every route needs a session, and the server decides what each account may see. The web client shows only a sign-in wall until someone is signed in (`session/wall.js`), and signing out reloads into it.
- **Demo login** (`/auth/demo-login`, `/auth/demo-accounts`) only works for seed users (never for real accounts) and only while `STRATUM_DEMO_LOGIN=1` (**demo mode**). In demo mode the sign-in screen has a small **Admin sign-in** button in its bottom-right corner; it opens a picker of the demo accounts (`GET /auth/demo-accounts`, avatar + name) and signs in to the one picked (`session/signin.js`, `wall.js`). The sign-in form itself never lists or takes demo accounts: it only calls `/auth/login` / `/auth/signup`. Accounts never switch inside the app: switching means signing out and in again. The default is off (**production**): both endpoints answer 404, seed users' existing sessions no longer sign anyone in (`user_from_token`), and chat auto-replies stay off. Seed users remain as content (places, reviews, capsules) that nobody can sign in as. Local development, the tests and demos opt in with `STRATUM_DEMO_LOGIN=1`, and so does the public demo (`render.yaml`).
- Sessions expire after `config.SESSION_TTL_DAYS` (30) days (`core.security.session_cutoff_iso()`). An expired token gets 401 on HTTP, and `user_from_token()` returns `None` for WebSockets (close code 4401). Expired rows are deleted whenever a session is created.
- `core.security.get_current_user` returns the user dict (DB row), or 401 when not signed in; `get_optional_user` returns `None` instead (no route uses it on its own any more).
- Planned: OAuth providers.

### Developer accounts

- `users.is_developer` (boolean, default false; `GET /me` returns it) marks a **developer account**. Developers keep the development tools; every other account, including every new sign-up and the other seed users, is a **normal user** and sees none of them.
- The developer accounts are the seed users `u_an`, `u_mika`, `u_sora`, `u_megan` and `u_sam` (`DEVELOPER_IDS` in `seed/users.py`, also backfilled by the migration that added the column). To make another account a developer, set the flag in the database (a migration for seed accounts); there is no API for it.
- Development tools: the **location simulator** (`session/simulator.js`: presets, tap to move, nudge, live GPS) with `GET /presets`; the **`/dev/*` pages** (the trip finder `/dev/trips.html`); the browser-console handle `window.__stratum` (`main.js`).
- **Server side**: `core.security.get_developer_user` (401 signed out, 403 `"Developer tools are only available to developer accounts"` for normal users) guards developer-only routes (`/presets`). `/dev/*` is served by `main.DeveloperStaticFiles`, which answers 404 unless the request carries a developer's live session (cookie or Bearer; `core.middleware.has_developer_session`).
- **Web client**: `session` reads `me.is_developer` once, at boot. Developers get the simulator dock; normal users get no dock, and their position follows the device's real GPS from the start (`session/device.js`, see §5 "Feature behaviour notes"). A later sign-in to an account with the other flag reloads the page. Other features never check the flag; user-facing text outside the dock never mentions the simulator.
- Demo login is unchanged: in demo mode anyone may pick a developer seed account in **Admin sign-in**, so on the public demo this is a separation of the UI, not a protection.


### Access (`core/access.py`, checked by `backend/tests/test_access.py`)

- **Who sees what** (the product rules, §1): your own things always; a friend's `friends` / `public` items; a stranger's `public` capsules only nearby, and only while the Footprints bar is set to **All** (the default); footprints never beyond friends. "Friend" means a row in `friendships` (both directions, created only by accepting a friend request); build SQL with `access.friend_ids_sql()` instead of writing the subquery again.
- **Not visible → 404, visible but not yours → 403.** Private things never confirm that they exist. Use `access.require_found(obj, detail)` and `access.require_owner(owner_id, user, detail)`.
- **Every route is classified** in `test_access.py`: public (only health and sign-in), optional sign-in (none today), or signed-in only. Adding a route without classifying it fails the tests, and every signed-in-only route must answer 401 when signed out.

## 5. Frontend conventions

- No framework. Each feature exports `export function init(ctx)`, called by `main.js`. `ctx = { api, store, events, map, ui, t, i18n, geo, dom, live }` (the core modules; `i18n = {t, registerMessages, getLang, setLang, LANGS, DEFAULT_LANG}`).

### Boot order

`main.js` registers the core strings, restores persisted state, creates the map and UI shell, then `await session.init(ctx)` (reuse the session cookie or wait on the sign-in wall → the first `session:changed`), and only then calls each feature's `init(ctx)` in order. So inside `init()` a feature **reads `store.get().me` directly** to load user-specific data; `session:changed` is only for later account switches. After every feature has initialized, `main.js` sets the initial mode and emits one `position:changed {source:'init'}`.

### Core interfaces (the only things features may depend on)

- `api.get(path, params?)`, `api.post(path, body?)`, `api.patch(path, body)`, `api.del(path)`: add the `/api/v1` prefix and the `X-Requested-With: stratum` header; the browser sends the session cookie itself (scripts never see the token). Non-2xx responses throw `ApiError {status, detail}` (network failures use status 0; FastAPI 422 detail arrays are flattened to one string). `api.wsUrl(path)` builds a ws URL (the cookie authenticates it).
- `store`: `store.get()` returns the whole state, `store.set(partial)`, `store.subscribe(fn(state, changedKeys))` returns an unsubscribe function.
  - Persistence: keys in `store.persistKeys` (a Set) are mirrored to localStorage. A feature that wants to persist its own key does, in `init()`: `store.persistKeys.add('discover.category'); store.restore(['discover.category']);`. Store per-account preferences keyed by `me.id` (for example `footprints.hiddenUserIds = {[meId]: [...]}`).
  - Shared state keys: `me` (UserMe|null; signed in ⇔ non-null; `me.is_developer` marks a developer account, §4), `friends` (UserPublic[]), `position` (`{lat,lng}`), `context` (the `/me/context` response), `mode` (`'discover'|'footprints'`), `lang` (`'en'|'zh-TW'|'ja'`, default `'en'`; `'ja'` when the browser's first language is Japanese and no language was picked yet), `pickingLocation` (bool), `peopleScope` (`'all'|'friends'|'me'`, default `'all'`, persisted on the device by core: set by the Footprints bar; footprints draws my and friends' trails, only friends' or only mine; capsules sends `include_public=true` only for `'all'` and narrows the list by `relation`). The old `showStrangerCapsules` key is gone (core removes its saved value).
  - A feature's own state keys use its prefix, for example `discover.category`, `footprints.hiddenUserIds`.
- `events`: `events.on(name, fn)` returns an off function; `events.emit(name, payload)`. Standard events:
  - `session:changed` `{me}`: after sign-in / an account switch, and after shop sign-up turns the signed-in account into a merchant (Discover reloads `/me`, sets `me` and `context: null` in one `store.set`, then emits). The first one fires before any feature initializes (see "Boot order"). A switch is atomic: once the server has set the new cookie, the account's `me` (from `GET /me`, so it always matches the cookie), `friends` and `context: null` are set in a single `store.set` before the event is emitted, and a switch overtaken by a newer one emits nothing.
  - `position:changed` `{lat, lng, source}`: the position changed (simulator, real GPS, tap on the map). With live location on, `source` is `gps` for every fix that moved at least 10 m; any other source ends live mode.
  - `context:changed` `{context}`: after the role / area was recomputed. `session/role.js` drops `/me/context` responses for a previous account or position, so `store.context` always matches the current account and position.
  - `mode:changed` `{mode, prev}`
  - `map:pick` `{lat, lng}`: a map tap while in `pickingLocation` mode (used to create capsules and merchant places).
  - `onboarding:moment` `{id}`: the user just met something a one-time tip explains: `chat` (the area chat opened), `stamps` (the stamp button is showing). Emit it freely, every time: the onboarding feature decides whether a tip shows (once per account, docs/design/onboarding.md).
  - `data:changed` `{kind}`: for example `{kind:'capsules'}`, so related layers refetch. `{kind:'footprints'}` and `{kind:'profile'}` (a new home area) also make session refetch `/me/context` (the role may change). `{kind:'friends'}` (a friend added or removed) makes capsules and footprints reload what friends share.
- `map`: `map.leaflet` (the `L.Map`), `map.registerMode({id, label, icon, accent, onEnter(), onExit()})`, `map.setMode(id)`, `map.layer(name)` (get or create a named `L.layerGroup`; features add/remove their layers on mode change), `map.flyTo(lat, lng, zoom?)`, `map.startPick(promptText)` → Promise<{lat,lng}|null>.
- `ui`: `ui.toast(msg, {type})`, `ui.openPanel({id, title, content, onClose, wide, back})` (bottom sheet on phones, right-hand panel on desktop; only one open at a time), `ui.openFrom({label, fn}, open)` (the panel that `open()` opens shows "← label" under its header, running `fn`, e.g. reopening the panel you came from; the account panel passes one to every entry, and a Discover view with its own back link hides it), `ui.closePanel(id?)`, `ui.openModal({title, content, onClose})`, `ui.closeModal()`, `ui.confirm(msg)` → Promise<bool>, `ui.addFab({id, icon, label, onClick, modes:['discover']})` (shown per mode automatically), `ui.addAccountItem({id, group, icon, label, onClick, visible?, order?})` (an entry in the account panel, e.g. "My footprints" or "For shop owners": features add their own pages there without importing the session feature; `visible(state)` defaults to signed in, entries with the same `group` share a heading, lower `order` comes first, and a click closes the account panel before `onClick`), `ui.roleBadge(role)` → HTMLElement, `ui.roleIcon(role)` → emoji, `ui.avatar(user, size)` → HTMLElement, `ui.timeAgo(iso)` → string, `ui.stars(rating)` → HTMLElement.
- `t(key, vars?)`: i18n lookup. Each feature calls `registerMessages({ en: {...}, 'zh-TW': {...}, ja: {...} })` in its `i18n.js`. Keys use the feature prefix, for example `discover.review.write`. English (`en`) is the default language; `zh-TW` and `ja` must have **the same keys** (`scripts/check_i18n.py` enforces this). Lookup order: current language → `en` → the key itself. Plurals: when `vars.n === 1` and `<key>_one` exists, it is used (`_one` keys are optional).
- `dom.h(tag, attrs, ...children)` builds elements (attrs support `class`, `style`, `on:click`, ...); `dom.clear(el)` removes all children; `dom.qs(selector, root?)` / `dom.qsa(selector, root?)` query. **Always insert user content with textContent or h(), never with unescaped innerHTML.**
- `geo.distanceM(a, b)`, `geo.formatDistance(m)`.
- `live` (core/live.js, docs/API.md "Live updates"): `live.subscribe(topic, fn)` and `live.onNearby(fn)` return an off function. `fn(event)` gets an invalidation signal (`{kind, ...ids}`, never content): refetch through the REST API. Both also get `{kind:'resync'}` after the socket recovers from a drop. Subscribe while a view is open (e.g. `'place:' + id` while the detail panel shows it) and call off when it closes. One socket for the app, open while signed in; it sends a coarse position (~100 m) so the server can address "nearby" events.
- Also available (backward-compatible extras): `map.getMode/hasMode/listModes/cancelPick`; `ui.toastError(err)`, `ui.currentPanel()`, `ui.formatDate(iso)`, `ui.starInput(n)`; `openPanel` returns `{el, body, close, setTitle}`, `openModal` accepts `actions: Node[]`; `ui.addFab` returns `{el, setBadge, setActive, remove}`; `events.once`; `geo.offsetM`; `i18n.getLang/setLang` (switching language reloads the page).
- A map click consumed by `map.startPick` carries `e.handledByPick = true`; other Leaflet click listeners should ignore such events.

### Async UI state

Every fetch that can be superseded is guarded by a sequence number. Bump it **immediately** when an input changes (account switch, position change, mode change, panel close), not only when a debounced request starts, and drop any response whose sequence number is stale. Features still bump their own sequence numbers on `session:changed`.

### Feature behaviour notes

- **Session (position)**: `store.position` starts at the saved position (the default preset on a first visit). For a **normal user** `session/device.js` then follows the device's real GPS (`watchPosition`, from boot, `source: 'gps'`): the first fix flies there, later fixes that moved at least 10 m move the dot. A timeout or a lost signal keeps watching; a denied permission stops it with one toast, and the position stays where it was until the page is reloaded with location allowed. A **developer** gets the simulator dock instead (presets, tap to move, nudge, and live GPS on demand), never the automatic GPS.
- **Discover**: `/places` reloads on a move of more than 1 km (200 m while a locked hidden gem's centre is within 1.5 km, and at once when the position enters a locked gem's circle), a session switch, the hidden-gem toggle or `data:changed {kind:'places'}`; `context:changed` never refetches it. It loads every category: the category chip only filters on the client, and the chips are sorted by how many loaded places each category has (most first, ties and empty ones in the fixed order, "All" first and "Hidden gems" last), re-sorted only when places load. The review form shows the server's `viewer_role` (§1). Pins only load within 20 km of the position; every area farther away shows as one bubble with its place count (`GET /places/areas`, refetched only on a filter change or `data:changed {kind:'places'}`; bubbles that overlap on screen merge). A bubble is hidden within 20 km of the last successful pins load, and a click only moves the camera: it never sets the position, so it cannot unlock a gem.
- **Chat**: the chat shows the user's *room* (the ward or municipality they are in, docs/API.md "chat"). Every move schedules a `GET /chat/rooms/current` lookup (debounced, passing the current room) guarded by its own sequence number; signed-in users also get `room` frames from the WebSocket. Entering another room clears the cached messages, the unread badge and the online count whether or not the panel is open, then reloads immediately if the panel is open, otherwise on next open. Live WebSocket messages for another room are ignored. After the WebSocket reconnects (not after the first connect or an account switch), the list is fetched again, because messages posted while it was down are never pushed: with the panel open the list refreshes; with it closed, the missed messages count as unread. The 💬 button glows by the age of the room's newest message, panel open or closed: at most 10 minutes old intense, 3 hours medium, 24 hours faint, otherwise (or signed out) no glow. That time comes from `GET /chat/rooms/{id}/messages?limit=1` on entering a room, an account switch and a socket reconnect (its own sequence number), then from every fetched, pushed or posted message of the room; the tier is re-evaluated every 30 s.
- **Pop-up chats** (chat feature, docs/API.md "Pop-up chats"): signed-in users in discover mode see bubbles within 5 km (`chat.popups` layer), refetched on moves (debounced), on the WebSocket `popups_changed` hint and every 60 s, each guarded by a sequence number. A bubble disappears by itself when its `expires_at` passes. A connection is in at most one pop-up; the socket re-joins it after a reconnect. A `popup_ended` frame (or the local countdown) closes its panel.
- **Footprints**: `GET /footprints` is always called with the visible map area (padded) as `bbox`, and refetched when the view leaves the loaded area or the zoom changes by 2 or more levels. The "Trips ▾" list and the actions that need the full extent ("Zoom to all", 📍, "Show on map") share one fetch without a bbox and with `max_points=10`, kept until the trips change, the account switches or the mode exits. With **👣 Trails** off nothing is fetched (only capsules show). Dates use the place-local rule (§1); import date ranges use the import's `utc_offset_hours`. **Import**: the dialog refuses files over 60 MB, reads the file in a Web Worker on the device, finds its trips (`docs/design/trip-import.md`) and uploads each picked trip with the API's points mode; "Import a date range instead" uploads the raw file text.
- **Capsules**: the open-time picker offers presets (Anytime on site, In 1 hour, Tomorrow morning 9:00, In 1 week, In 1 month, In 1 year, On a date & time…) plus a `datetime-local` input (min = now), and sends `open_at` as ISO UTC. When the earliest loaded `not_yet` capsule reaches its `open_at`, the list refreshes on its own (timer clamped to 2^31-1 ms, re-armed after each load, cleared on mode exit and session change) and a "Time's up!" toast appears if it unlocked. A picked photo is downscaled to at most 1600 px (JPEG) before upload, which also drops its EXIF metadata (GPS position). A GIF is sent as is so it stays animated (at most 5 MB; the server strips its metadata blocks). A picked video becomes its middle frame as a JPEG, or with "Make it a GIF" (opt-in) a looping GIF of its first 6 s (360 px, 10 fps; one retry at 240 px, 6 fps if over 5 MB) made on the device by `capsules/gif.js` (median-cut palette, LZW) and `video.js` (seeks a `<video>` frame by frame, yields between frames); only canvas pixels are sent, so the video's metadata (GPS in an iPhone .mov) never leaves the device. On a touch device (`pointer: coarse`) a "Record a GIF" button opens the camera in video mode (`<input accept="video/*" capture>`) and turns the clip into a GIF the same way, with "Make it a GIF" already ticked.
- **Onboarding** (`docs/design/onboarding.md`): initialized last, so its tip slot comes after every bar in `#mode-toolbar`. After sign-in it shows a three-card welcome sheet (`ui.openPanel`) once per account, then one-time tips on `onboarding:moment` and on entering Footprints. What was seen is stored only on the device (`onboarding.seen`, keyed by `me.id`, or `"demo"` for every demo account per `GET /auth/demo-accounts`). "Help" in the account panel replays the sheet and resets the tips. While a card or tip is up, a spotlight rings the real UI it talks about and dims the rest a little. It finds its targets by shell ids, core's `data-fab` ids and `data-onboarding-target` attributes that features put on their own elements (today `footprintsScope` on the Footprints scope buttons): keep those attributes when restyling.
- **Stamps**: the stamp button is a FAB (`ui.addFab`) kept at the bottom of the FAB column (bottom right, CSS `order`) in both modes, and only while the position is inside a stamp area (`area` from `POST /stamps/check`): a stamp icon, a progress bar and "3/6", or a gold badge once the area is complete. It opens the area's card (one slot per stamp, usually six; "?" for missing stamps). The client calls `POST /stamps/check` after the position settles (400 ms) when it moved 20 m or more, the account switched or `data:changed {kind:'places'|'reviews'}` fired; one check runs at a time, and a move during a check queues one more. Since the check is a write, its collected stamps are always announced (only a session switch drops a response); its `area` is dropped when the position moved meanwhile, and the check runs again. Newly collected stamps get a short stamp animation (none with `prefers-reduced-motion`) and a toast, and emit `data:changed {kind:'stamps'}`. "My stamps" in the account panel lists every area with its progress and badge (`GET /stamps`).

### CSS

- Design tokens live in `tokens.css` (CSS variables). Feature styles go in `css/features/<feature>.css`, with classes prefixed by the feature name (`.discover-…`, `.fp-…`, `.capsule-…`, `.chat-…`).
- Each mode has its own accent: Discover `--accent-discover` (teal), Footprints `--accent-footprints` (vermilion). `body[data-mode]` switches them, and in Footprints mode the base tiles get a light, warm filter.
- `polish.css` is loaded last (shared, core owner): line icons drawn as CSS masks in place of the emoji in the map controls, pins and badges (each rule names its element and only applies where CSS masks work, otherwise the emoji stays), plus the colour values above, white panels and muted category colours. Its values override `tokens.css` and the feature files for now; they move there after the pitch.

## 6. Seed data (fixed IDs, shared across features)

Demo story: **An** lives in Shimokitazawa, Tokyo. Her friend **Jay** visited Kyoto three years ago (Nov 2023), imported his Google timeline and left a capsule near Fushimi Inari. Her friend **Mika** lives in Demachiyanagi, Kyoto. All seed content is English. "Today" in the demo is December 2026.

Shared timeline (seed reviews, trails, capsules and comments must agree with it):

| When | Who | What |
|---|---|---|
| 2023-11-18..20 | Jay | Solo trip to Kyoto (`imp_jay_kyoto2023`); leaves `cap_jay_fushimi` and `cap_jay_demachi` |
| 2024-12-14..15 | Jay | Tokyo layover near An: Shimokitazawa, Shinjuku, Yoyogi-Uehara (`imp_jay_tokyo2024`); leaves `cap_jay_uehara` |
| 2025-04-05..06 | Mika | Visits An for cherry blossoms (`imp_mika_tokyo2025`); leaves `cap_mika_shimokita` |
| 2025-10-25..27 | An | Visits Mika in Kyoto: Demachiyanagi and Nishijin only. **They ran out of time for Fushimi**, so the live demo is An's first visit there (`imp_an_kyoto2025`) |
| 2025-10..11 | Elena | A month in Kyoto: public capsules in Nishijin and at Yotsutsuji (Mika finds both) |
| 2026-01 | Noor | Kyoto: public capsules at Demachiyanagi and Fushimi (Leo comments on both) |
| 2026-01-18 | An | Leaves the public `cap_an_station` by Shimokitazawa station |
| 2026-02..03 | Noor | Three weeks in Ikenoue; comments on An's and Sora's public capsules |
| 2026-03-14 | An | Writes `cap_an_future` to herself (opens 2027-03-14) |
| 2026-08-22..23 | Jay | Short Tokyo layover, not imported (explains his later Tokyo comments) |

Mika lives in Kyoto and An in Tokyo, so either can have content at home on any date. Leo is an Osaka local with day trips anywhere. Sora lives in Daita, next to An, but they have never met.

| id | Display name | Type | Home | Color | Notes |
|---|---|---|---|---|---|
| `u_an` | An | member | Tokyo · Shimokitazawa 35.6618, 139.6675 | #2563eb | Main character; friends: jay, mika |
| `u_jay` | Jay | member | Taipei 25.0330, 121.5654 | #ea580c | Kyoto footprints, 2023-11-18 to 20 |
| `u_mika` | Mika | member | Kyoto · Demachiyanagi 35.0300, 135.7720 | #db2777 | Kyoto local |
| `u_leo` | Leo | member | Osaka 34.6937, 135.5023 | #16a34a | Not a friend; the stranger in the chat |
| `u_sora` | Sora | member | Tokyo · Shimokitazawa 35.6627, 139.6601 | #0891b2 | Not a friend; Shimokitazawa local (also answers in the nearby chat), public capsules near An's home |
| `u_noor` | Noor | member | Kuala Lumpur 3.1390, 101.6869 | #9333ea | Not a friend; slow traveler, public capsules in Kyoto and Tokyo |
| `u_elena` | Elena | member | Barcelona 41.3874, 2.1686 | #ca8a04 | Not a friend; photographer, public capsules in Kyoto |
| `u_m_kamo` | Kamo Pour-Over Coffee (owner) | merchant | Kyoto · Demachiyanagi | #0f766e | merchant id `m_kamo` ("Kamo Pour-Over Coffee") |
| `u_m_nishijin` | Nishijin Machiya Tea House (owner) | merchant | Kyoto · Nishijin | #7c3aed | merchant id `m_nishijin` ("Nishijin Machiya Tea House") |
| `u_m_onomichi` | Onomichi Slope Books (owner) | merchant | Onomichi | #b45309 | merchant id `m_onomichi` ("Onomichi Slope Books") |
| `u_m_shimokita` | Shimokita Vintage & Vinyl (owner) | merchant | Tokyo · Shimokitazawa | #be123c | merchant id `m_shimokita` ("Shimokita Vintage & Vinyl") |
| `u_m_fushimi` | Inari Lane Sake Kitchen (owner) | merchant | Kyoto · Fushimi Inari | #9a3412 | merchant id `m_fushimi` ("Inari Lane Sake Kitchen") |

Friendships (both directions): an–jay, an–mika, jay–mika. All merchants are fictional.

Developer accounts (`users.is_developer`, §4 "Developer accounts"): `u_an`, `u_mika`, `u_sora`, `u_megan`, `u_sam`. Every other seed user is a normal user.

Location-simulator presets (`PRESETS` in `core/areas.py`):

| id | label | lat, lng |
|---|---|---|
| `home_shimokita` | 🏠 Shimokitazawa (An's home) | 35.6618, 139.6675 |
| `kyoto_demachi` | Kyoto · Demachiyanagi | 35.0300, 135.7720 |
| `kyoto_fushimi` | Kyoto · Fushimi Inari | 34.9671, 135.7727 |
| `kyoto_nishijin` | Kyoto · Nishijin | 35.0335, 135.7475 |
| `onomichi` | Onomichi · Senkoji slope | 34.4090, 133.2050 |
| `tokyo_ookayama` | Tokyo · Ookayama | 35.6074, 139.6857 |
| `tokyo_jiyugaoka` | Tokyo · Jiyugaoka | 35.6077, 139.6684 |
| `funabashi` | Funabashi · station | 35.7013, 139.9854 |

Seed order (`SEEDS` in `backend/app/seed/__init__.py`): `users` → `footprints` → `discover` → `capsules` → `chat` → `kanto` (the second cast, below) → `stamps`. Footprints must run before discover, because seeded review roles use the "frequent place" rule, which reads `footprint_points`. `stamps` runs last: it ranks today's daily picks from the seeded places and reviews (§1 "Hidden gems & stamps"), so the seed's own `hidden_gem` values are only a starting state, and the hidden gems after a reset are the ones the rule picks. Every seed must be idempotent (skip if its table already has rows) and must not commit (`run_seed` commits once). Because seeds skip non-empty tables, a database seeded by an older version keeps its old demo content: `run_seed` records `SEED_CONTENT_VERSION` (a `seed:…` row in `schema_migrations`) when it seeds a fresh database and logs a warning when an existing database lacks it. Seeding is a separate command, `python -m backend.app.seed` (`--reset` wipes first; non-local databases also need `--allow-remote-reset`); the server never seeds, it only reads `seed_status()` on start-up and warns when the database is empty or outdated. Bump the constant when demo content changes, and run the seed with `--reset` to pick it up.

Other fixed seed IDs (used by tests and the demo; seeds use readable fixed IDs, anything created at runtime uses `new_id()`). One exception: seeded chat messages get random `new_id("msg")` IDs and timestamps relative to when the seed ran, so they change on every reset; tests must look them up by body or author, never by ID.

| Type | ID | Notes |
|---|---|---|
| Footprint imports | `imp_jay_kyoto2023` | Jay, "Kyoto in autumn, 2023", Nov 18 to 20, 2023 (friends); parsed from `samples/google-timeline/jay_kyoto_2023_semantic.json` |
| | `imp_an_tokyo2026` | An, "Everyday Tokyo", 2026, 24 days (7 of them in Kichijoji) |
| | `imp_an_onomichi25` | An, "Onomichi's hillside lanes, summer 2025" (from `samples/google-timeline/sample_route.gpx`) |
| | `imp_mika_kyoto` | Mika, "Everyday walks in Kyoto" |
| | `imp_jay_tokyo2024` | Jay, "Tokyo layover, winter 2024", Dec 14 to 15, 2024 (friends) |
| | `imp_mika_tokyo2025` | Mika, "Cherry blossoms in Tokyo with An, 2025", Apr 5 to 6, 2025 (friends) |
| | `imp_an_kyoto2025` | An, "Kyoto with Mika, autumn 2025", Oct 25 to 27, 2025: Demachiyanagi and Nishijin, no Fushimi. 3 days near each, so An stays a **traveler** in Kyoto (the frequent rule needs 4); don't add An points there |
| | `imp_leo_kobe_priv` | Leo, "A quiet Kobe stroll (just for me)", private (nobody else can see it; used to test visibility) |
| Capsules | `cap_jay_fushimi` | Jay at Fushimi Inari, "For whoever comes to Fushimi next" (friends; the star of the demo) |
| | `cap_jay_demachi`, `cap_mika_delta` | Demachiyanagi ("Turtle stones on the Kamo: don't fall in") / Kamo River delta ("Cherry blossom season on the delta") |
| | `cap_an_future` | An near home, "To me, one year from now", `open_at` 2027-03-14T11:00Z (demonstrates `not_yet`) |
| | `cap_an_onomichi` | An in Onomichi, "Cats on the slopes" |
| | `cap_mika_shimokita` | Mika, "Thank you for the weekend, An", ~80 m from `home_shimokita`, radius 150 → unlocked at the start of the demo |
| | `cap_jay_uehara` | Jay, "Ramen at midnight", Yoyogi-Uehara ~1.35 km from home → an approximate circle from home that opens when you walk into it |
| | `cap_mika_nishijin` | Mika, "Listen for the looms", unlocked at `kyoto_nishijin` |
| | `cap_leo_demachi` | Leo (not An's friend), "The green door with no sign" → An cannot see it |
| Public capsules | `cap_an_station` | An's own, "New to Shimokita? Start here", ~90 m from home; comments from Noor and Sora |
| | `cap_sora_daita`, `cap_noor_ikenoue` | Strangers near An's home (~680 m / ~530 m): under **All**, approximate circles that open when you walk into them |
| | `cap_sora_hanegi` | Sora, "Plum blossoms come first", Hanegi Park ~1.1 km from home → approximate circle |
| | `cap_noor_fushimi`, `cap_elena_yotsutsuji` | At `kyoto_fushimi`: Noor's "Count the keys" opens there; Elena's lookout capsule is ~1 km up the mountain (approximate until you climb) |
| | `cap_noor_demachi`, `cap_elena_nishijin` | At `kyoto_demachi` (opens there) / ~440 m from `kyoto_nishijin` |
| | `cap_sora_crew` | Sora's **friends-only** capsule near An's home → An never sees it, switch or not |
| Places / reviews | `plc_…`, `rev_…` | Readable fixed IDs, e.g. `plc_kamo_turtles` ("Turtle stepping stones on the Kamo River delta"), `rev_kamo_turtles_1`. 50 places: Fushimi Inari 10, Demachiyanagi 11, Nishijin 10, Shimokitazawa 13, Onomichi 6. After a reset the daily ranking picks 29 hidden gems (Kyoto 6, Central Tokyo 6, Ookayama & Jiyugaoka 6, Funabashi 6, Onomichi 5); Fushimi's four sit 170 to 680 m from `kyoto_fushimi`, so a walk reveals them one by one |
| Place illustrations | `/assets/places/<place_id>.svg` | Every place of this first cast has `photo_url` pointing to its SVG illustration in `web/assets/places/` (style guide in that folder's README). Locked hidden gems still get `photo_url: null` from the API |

Note: An is a local everywhere within 20 km of Shimokitazawa (reason=`home`), which covers most of Tokyo. `imp_an_tokyo2026` gives her 7 days in Kichijoji, enough for the `frequent` rule on its own, but home wins there. Do not assume in tests that she is a traveler anywhere in Tokyo.

### Second cast: Ookayama, Jiyugaoka, Funabashi (`backend/app/seed/kanto/`)

A second, self-contained cast whose content comes from the area research in `docs/research/areas/` (real public spots, paraphrased local knowledge; the three shops are fictional and no real business gets a review). Nobody in it is An's friend: the casts meet only as strangers, through public capsules (`cap_tomas_benzaiten` and `cap_yui_nekojarashi` are ~6 km from `home_shimokita`, so An sees them with the switch on) and the nearby chat. Log in as one of them to demo their side.

Unlike the first cast's seeds, `kanto` is **additive**: it inserts its own fixed-ID rows unless `u_tomas` already exists, so a database seeded with the first cast picks it up from `python -m backend.app.seed` without `--reset`. The later `places_funabashi` pack (ten more Funabashi public spots) runs every time and skips rows that already exist, so a database seeded before it existed picks it up the same way. Its rows are never rewritten either: when its text changes, a `SEED_CONTENT_VERSION` bump and `--reset` bring it up to date, like the first cast. Chat times are relative to when it runs.

| id | Display name | Type | Home | Color | Notes |
|---|---|---|---|---|---|
| `u_tomas` | Tomás | member | Tokyo · Ookayama 35.6105, 139.6878 | #0d9488 | Exchange student at Science Tokyo; trips: Fushimi Inari (2025-11-22..23), clam digging in Funabashi with Megan (2026-05-03) |
| `u_haru` | Haru | member | Tokyo · Senzoku-ike 35.6035, 139.6935 | #65a30d | Retiree, walks the pond every morning; trip: Kanazawa (2025-11-29..12-01) |
| `u_yui` | Yui | member | Tokyo · Jiyugaoka (Okusawa) 35.6046, 139.6700 | #e11d48 | Parent of two; trip: Kamakura (2026-06-14) |
| `u_kenji` | Kenji | member | Tokyo · Jiyugaoka 35.6098, 139.6702 | #a16207 | Family rice shop in the Hikari-gai arcade; trip: Kyoto's shopping streets (2026-02-24..25) |
| `u_daichi` | Daichi | member | Funabashi · Nishi-Funabashi 35.7100, 139.9560 | #4f46e5 | Tozai Line commuter; trip: Hakone (2026-07-18..19) |
| `u_aoi` | Aoi | member | Funabashi 35.6935, 139.9845 | #0284c7 | Nori-farming family at the port; trip: Sapporo Snow Festival (2026-02-05..07) |
| `u_megan` | Megan | member | Funabashi 35.6995, 139.9880 | #c2410c | English teacher; trips: Onomichi and the Shimanami Kaido (2025-10-11..12), Ookayama (2026-05-09), Megami Matsuri in Jiyugaoka (2026-10-11) |
| `u_sam` | Sam | member | Tokyo · Ochanomizu 35.6996, 139.7650 | #475569 | Weekend walker: a **traveler** in all three areas (one day in each) |
| `u_m_ookayama` | Hillside Sourdough (owner) | merchant | Tokyo · Ookayama | #92400e | merchant id `m_ookayama` |
| `u_m_jiyugaoka` | Sunset Lane Chestnut Atelier (owner) | merchant | Tokyo · Jiyugaoka | #78350f | merchant id `m_jiyugaoka` |
| `u_m_funabashi` | Ebigawa Chowder Stand (owner) | merchant | Funabashi | #0e7490 | merchant id `m_funabashi` |

Friendships (both directions): tomas–haru, yui–kenji, daichi–aoi, daichi–megan, aoi–megan, tomas–megan, tomas–kenji, sam–kenji, sam–daichi. Pending request: haru → yui.

Role rules the data keeps: every trip lasts at most 3 days, and Sam visits each area on one day, so nobody becomes a `frequent` local away from home. With the 20 km home radius Sam (central Tokyo) is a local in Ookayama and Jiyugaoka and a traveler in Funabashi. Every capsule sits on its author's trail on the day it was written, and comments come from people who were there.

| Type | ID | Notes |
|---|---|---|
| Footprint imports | `imp_tomas_ookayama`, `imp_haru_senzoku`, `imp_yui_okusawa`, `imp_kenji_jiyugaoka`, `imp_daichi_funabashi`, `imp_aoi_funabashi`, `imp_megan_funabashi` | Everyday walks at home (5 to 12 days each) |
| | `imp_tomas_kyoto25`, `imp_tomas_clams26`, `imp_haru_kanazawa25`, `imp_yui_kamakura26`, `imp_kenji_sakura26`, `imp_kenji_kyoto26`, `imp_daichi_hakone26`, `imp_aoi_sapporo26`, `imp_megan_tokyo26`, `imp_megan_onomichi25`, `imp_sam_walks` | Trips and visits (all `friends`) |
| Places | `plc_ooka_*`, `plc_jiyu_*`, `plc_funa_*` | 34 places: merchant-recommended (with tags) and local-added (`added_by_user_id`; no tags). Which are hidden gems is up to the daily ranking (a verified local spot can be one: Senzoku-ike and the Hikari-gai arcade are, after a reset). New places have **no illustration** (`photo_url` NULL). Ten of the Funabashi ones are in `places_funabashi.py`: `plc_funa_honcho`, `plc_funa_toshogu`, `plc_funa_fudoin`, `plc_funa_keiba`, `plc_funa_yatsurose` (recommended by `m_funabashi`) and `plc_funa_benten`, `plc_funa_tobinodai`, `plc_funa_yatsuhigata`, `plc_funa_higashiyama`, `plc_funa_nakayama` (added by locals) |
| Reviews | `rev_<place>_<n>`, `rev_<place>_<user>` | The second form is a trip review on a first-cast place (Fushimi, Demachiyanagi, Nishijin, Onomichi); each of those places keeps 2 to 5 reviews |
| Capsules | `cap_tomas_benzaiten`, `cap_yui_nekojarashi`, `cap_aoi_tomyodai`, `cap_megan_gyoda` | Public, at local favourites in the three home areas (Shimizukubo Benzaiten is a hidden gem after a reset) |
| | `cap_haru_ducklings`, `cap_kenji_future` | Friends-only at Senzoku-ike; private with `open_at` 2027-10-12 (`not_yet`) |
| | `cap_haru_kanazawa`, `cap_yui_kamakura`, `cap_megan_ferry`, `cap_daichi_hakone`, `cap_aoi_sapporo` | Left on trips (first three public, last two friends-only) |
