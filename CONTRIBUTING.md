# Contributing

Read [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) (architecture and cross-module contracts) and [`docs/API.md`](docs/API.md) (the API contract) first.

## 1. Ownership

Work is split by feature, with the same names on the backend and the frontend. Usually one person (or one small group) owns a feature:

| Area | Backend | Frontend | Notes |
|---|---|---|---|
| Accounts / roles / location simulator | `backend/app/features/users/`, `backend/app/seed/users.py` | `web/js/features/session/`, `web/css/features/session.css` | Role rules in `role_service.py` |
| Discover (recommendations, reviews, merchants) | `backend/app/features/discover/` | `web/js/features/discover/`, `web/css/features/discover.css`, `web/assets/places/` | Place illustrations (style guide in that folder's README) |
| Nearby chat | `backend/app/features/chat/` | `web/js/features/chat/`, `web/css/features/chat.css` | WebSocket in `ws.py` |
| Footprints | `backend/app/features/footprints/`, `samples/google-timeline/`, `scripts/gen_sample_*.py` | `web/js/features/footprints/`, `web/css/features/footprints.css`, `web/dev/` | Import formats in `parsers.py`. The seed and the tests load sample files by name: keep them. `web/dev/trips.html` is the trip finder's developer page |
| Time capsules | `backend/app/features/capsules/` | `web/js/features/capsules/`, `web/css/features/capsules.css` | |
| Stamps (stamp areas, collection, badges) | `backend/app/features/stamps/` | `web/js/features/stamps/`, `web/css/features/stamps.css` | Areas in `areas.py`, stamp picks in `scoring.py` |
| Onboarding (welcome sheet, one-time tips) | none (client only) | `web/js/features/onboarding/`, `web/css/features/onboarding.css` | Design in `docs/design/onboarding.md` |
| **Shared (core)** | `backend/app/core/`, `backend/app/main.py`, `backend/app/seed/__init__.py` and `cli.py`, `supabase/` (migrations and config) | `web/index.html`, `web/manifest.webmanifest`, `web/icons/`, `web/js/main.js`, `web/js/core/`, `web/js/i18n/core.js`, `web/css/{tokens,base,shell,polish}.css` | Call out changes in the PR description and tell everyone |
| **Shared (project and deploy)** | `render.yaml`, `.github/workflows/`, `requirements*.txt`, `.env.example`, `CLAUDE.md` | | The same callout. Deploy settings change the public demo |
| Docs and tooling | `docs/`, `README.md`, `CONTRIBUTING.md`, `scripts/check_*.py`, `.claude/launch.json` | | Update the docs first when a cross-module contract changes |

Features **never import each other**. The backend depends only on `core/` (plus `role_service` exported by `users`); the frontend uses core only through the `ctx` passed to `init(ctx)`, and features talk to each other through `events` (standard events in ARCHITECTURE §5) and `store`.

## 2. Language

**English is the project language.** Use it for code, identifiers, comments and docstrings, log messages, API error `detail` strings, tests, seed / demo content, docs, commit messages, branch names, issues and PRs.

- **UI strings always go through i18n** (`t('<feature>.<key>')`), never hard-coded in JS or HTML. Every key needs an `en` string (the default language) **and** `zh-TW` and `ja` strings (the maintained secondary languages) with the same keys. The i18n dictionaries are the only place where non-English text belongs.
- Japanese place names in seed data and samples are written in romanized English (for example "Fushimi Inari Taisha", "Kamo River delta", "Senkoji").
- Use the canonical English names from `backend/app/core/areas.py` (area labels such as "Kyoto · Demachiyanagi") and `backend/app/seed/users.py` (users and merchants) instead of inventing variants.
- If code must match non-English user input (for example CJK keywords in the chat demo auto-reply), write those strings as `\u` escapes with an English comment saying what they mean.

## 3. Workflow: API-first

1. **Change the contract first**: a new or changed endpoint or response field → update `docs/API.md` (and `docs/ARCHITECTURE.md` if needed) first, and get the backend and frontend owners to agree in the PR or issue.
2. Backend implementation + tests (`backend/tests/test_<feature>.py`).
3. Frontend implementation (rely only on fields documented in API.md).
4. Run the tests and the JS / i18n checks before opening the PR.

### Branch names

`feature/<area>-<desc>`, for example `feature/discover-photo-upload` or `feature/chat-typing-indicator`. Use `fix/<area>-<desc>` for bug fixes and `docs/<desc>` for docs.

### PR checklist

- [ ] `python -m pytest backend/tests -q` passes
- [ ] `python scripts/check_js.py` passes (ES2018)
- [ ] `python scripts/check_i18n.py` passes (`en`, `zh-TW` and `ja` have the same keys; every `t('key')` exists)
- [ ] API shape changed → `docs/API.md` updated
- [ ] Shared files touched (the **Shared** rows in §1) → called out in the PR description
- [ ] Every new UI string has `en`, `zh-TW` and `ja` translations
- [ ] Code, comments, error messages, tests, seed content, commit messages and the PR description are in English
- [ ] User-generated text is inserted only with `textContent` / `dom.h()`
- [ ] Writes are wrapped in `with transaction(conn):` in the router; services and seeds never commit
- [ ] Seeds are still idempotent; any new fixed seed ID is listed in ARCHITECTURE §6
- [ ] You walked through the affected flow in a browser (`python run.py`, README "Quick start"), or the PR says that you didn't

## 4. Adding a feature (end to end)

Using `photos` as an example:

**Backend**
1. Create `backend/app/features/photos/`: `__init__.py`, `router.py` (`router = APIRouter(prefix="/photos", tags=["photos"])`), `service.py` (all SQL goes here; never `conn.commit()`), and if needed `schemas.py` (pydantic models) and `seed.py` (`def seed(conn)`, skip if the table already has rows, no commit).
2. Add the router to `FEATURE_ROUTERS` in `backend/app/main.py`; if there is a seed, add it to `SEEDS` in `backend/app/seed/__init__.py` (mind the order).
3. In the router, wrap every write in `with core.db.transaction(conn):`.
4. Need a new table → add a migration (see the next section).
5. Write `backend/tests/test_photos.py` with the fixtures and helpers listed at the top of `conftest.py` (`client`, `auth`, `db`, ...). Tests share one session DB, so clean up any data you change. Classify every new route in `test_access.py` (public, optional sign-in or signed-in only); an unclassified route fails the tests.

**Frontend**
1. Create `web/js/features/photos/index.js` (`export function init(ctx) {...}`) and `i18n.js` (`registerMessages({ en: {...}, 'zh-TW': {...}, ja: {...} })`, keys starting with `photos.`).
2. Add it to `FEATURES` in `web/js/main.js`; put styles in `web/css/features/photos.css` (class prefix `.photos-`) and add a `<link>` in `web/index.html`.
3. Use `ctx.map.layer('photos')` for map layers and add/remove them on `mode:changed`; `ctx.ui.addFab({..., modes: ['discover']})` for map buttons; `ctx.ui.addAccountItem({...})` for a page people open from the account panel; `ctx.ui.openPanel()` for panels.
4. Guard every fetch that can be superseded with a sequence number, bumped as soon as its inputs change (ARCHITECTURE §5, "Async UI state").
5. After changing data, `ctx.events.emit('data:changed', {kind: 'photos'})`.

## 5. Adding a migration

- **Never edit a merged or applied migration.**
- Create one with `npx supabase migration new <desc>` and write PostgreSQL in `supabase/migrations/<timestamp>_<desc>.sql`. New tables: `text collate "C"` for text, `double precision` for coordinates, and `alter table ... enable row level security;` (no policies; only the backend reads the data).
- Local testing: `npx supabase db reset` (re-applies every migration to the local stack), then start the server; the tests build their scratch databases from the same files.
- The shared Supabase project is changed **only** by applying these files (`npx supabase db push` from a linked checkout), never by hand-editing tables in the dashboard. Applying to it is a deliberate step: say so in the PR.
- Update `docs/ARCHITECTURE.md` if other features are affected.

## 6. Code style

**General**
- Small functions, short comments (say *why*, not *what*).
- IDs come from `core.ids.new_id("xxx")`; times are always UTC ISO 8601 ending in `Z` (`now_iso()`); distances are in metres.
- Errors are returned as `{"detail": "..."}` with an English message, using the status codes listed at the top of API.md.

**Backend (Python)**
- `router.py` handles only HTTP, validation, permissions and the transaction (`with transaction(conn):`); SQL and business logic live in `service.py`, which never commits. Pure functions (parsers, role rules) must be testable on their own.
- No ORM; use parameterized queries (`?`), never build SQL values by string concatenation.
- For "within radius" queries, prefilter with `core.geo.bbox_sql(...)` and re-check with `haversine_m`.
- Get the current user with `core.security.get_current_user`; compute roles with `users.role_service`, never by hand.

**Frontend (JS)**
- **ES2018**: no optional chaining `?.`, no nullish coalescing `??`, no class fields. `scripts/check_js.py` catches them.
- Native ES modules, no framework, no bundler; Leaflet is the global `L`.
- **Never use unescaped `innerHTML` for user content**; always use `textContent` or `dom.h()`.
- All UI text goes through `t('<feature>.<key>')`. English (`en`) is the default and is required; `zh-TW` and `ja` must have the same keys. Plurals can use an optional `<key>_one`. Run `scripts/check_i18n.py`.
- Shared state keys are listed in ARCHITECTURE §5; a feature's own keys get its prefix (`discover.category`).
- CSS uses the variables from `tokens.css`, and classes get the feature prefix.

## 7. Tests

The commands are in README "Tests and checks"; CI runs them on every pull request.

- Tests need a Postgres server (the local stack from `npx supabase start`, or `STRATUM_TEST_DATABASE_URL`). `conftest.py` builds scratch databases from `supabase/migrations/`, drops them afterwards, turns off the chat auto-reply, and **never touches** `DATABASE_URL`.
- Use the fixtures and helpers listed in `conftest.py`'s docstring instead of writing local copies.
- For time-dependent logic (for example capsule `open_at`), monkeypatch the clock instead of depending on today's date.
- A new feature needs at least: the happy path, permissions (401/403/404), and response field names that match API.md. New routes are classified in `test_access.py`.
