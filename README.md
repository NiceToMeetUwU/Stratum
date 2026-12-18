# Stratum

A travel app that opens straight onto a map (a web prototype for now, a native app later). The map has two modes, switched with one tap on the toggle at the top:

| Mode | Visibility | What you see |
|---|---|---|
| 🧭 **Discover** | Public | Recommendations and hidden gems from partner local merchants, reviews (locals vs. travelers), **nearby group chat** |
| 👣 **Footprints** | Private (you + friends) | Google Maps Timeline trails imported by you and your friends, nearby memories, **time capsules** (open them only on the spot; comment and react; leave one public and turn on strangers' public capsules nearby if you like) |

The UI is in English by default (Japanese when the browser's first language is Japanese); Traditional Chinese (zh-TW) and Japanese (ja) are available from the account menu.

## Accounts and roles

- **Account types**: members and merchants. Merchants provide local recommendations; we give them exposure.
- **Contextual role** (members only, computed from a location):
  - 🏠 **Local**: within 5 km of home, or at a place you visit often (your own footprints within 1.5 km on 4 or more different days).
  - 🧳 **Traveler**: anywhere else.
  - 🏪 Merchant accounts are always merchants.
- The role badge in the top bar follows your current position. A **chat message** records your role where you sent it; a **review** records your role *relative to the reviewed place* (are you a local there?), wherever you are when you post it.
- Roles **only** show up as badges on reviews and chat messages (and the filters and stats built on them). They are snapshotted when written and never change afterwards.

## Quick start

The public demo is hosted on Render and deploys from `main`: see [docs/DEPLOY.md](docs/DEPLOY.md).

You need Python 3.10+. No Node or bundler is required.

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

Open <http://127.0.0.1:8000> (API docs: <http://127.0.0.1:8000/docs>).

- The database is **Supabase Postgres**. Copy `.env.example` to `.env` (gitignored) and set `DATABASE_URL`: either the local stack (`npx supabase start`, needs Docker; then `npx supabase db reset` applies `supabase/migrations/`) or the shared project's session-pooler connection string. Without `DATABASE_URL` the server uses the local stack's default URL.
- Demo data is loaded by a separate command, not by the server: `python -m backend.app.seed` fills empty tables and keeps existing rows. On start-up the server only checks that the schema exists and logs a warning if the database has no demo data yet. It never creates tables: schema changes are migrations in `supabase/migrations/` (see CONTRIBUTING §5).
- To return to a clean demo state, run `python -m backend.app.seed --reset` (deletes every app row, then seeds; refused for a non-local database unless `--allow-remote-reset` is also given). Chat seed times are relative to when the seed ran, so reset once before a demo. A database created by an older version keeps its old demo content; the server and the seed command log a warning when that is the case, and one reset fixes it.
- Other environment variables: `STRATUM_DB_POOL_SIZE` (default 10), `STRATUM_DEMO_AUTOREPLY=0` (turn off the chat's demo auto-replies), `STRATUM_LOCATION_SECRET` (key for the approximate circles of locked spots; random per process when unset).
- The basemap uses Esri's Light Gray Canvas tiles (a quiet, English-labelled map), which are fine for prototype use. Switch to a keyed tile provider before any production or heavy use (see `docs/ROADMAP.md`).

### Tests and checks

```powershell
.\.venv\Scripts\python -m pytest backend/tests -q   # backend tests (scratch Postgres databases; never touch DATABASE_URL)
.\.venv\Scripts\python scripts\check_js.py          # frontend JS syntax check (must stay ES2018)
.\.venv\Scripts\python scripts\check_i18n.py        # en / zh-TW / ja keys match, every t('key') exists
```

## Demo tour

[docs/DEMO.md](docs/DEMO.md) walks through the seeded story in 5 to 8 minutes: you start as An at home in Shimokitazawa, find your friends' trails and time capsules, walk to a friend's capsule, and visit Fushimi Inari as a traveler. The avatar in the top-right corner switches demo accounts and the language; the 📍 location simulator in the bottom-left moves you (in the prototype the client reports its own position).

## How the code is organized

- `backend/app/`: FastAPI + Postgres (Supabase). Schema: `supabase/migrations/`. `core/` is the shared foundation; each `features/<feature>/` has `router.py` (HTTP, owns transactions) → `service.py` (business logic + SQL) + `seed.py`.
- `web/`: zero-build native ES modules + Leaflet. `js/core/` holds the shared interfaces; each `js/features/<feature>/` exports `init(ctx)`.
- Feature folders: `users`/`session` (accounts, roles, location simulator), `discover`, `chat`, `footprints`, `capsules`, named the same on the backend and the frontend so work divides cleanly.

More detail:

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md): architecture, layout, backend and frontend conventions, fixed seed IDs (**the single source of truth for cross-module contracts**)
- [`docs/API.md`](docs/API.md): the API contract
- [`docs/ROADMAP.md`](docs/ROADMAP.md): the road from prototype to production web + app
- [`docs/DEMO.md`](docs/DEMO.md): a step-by-step demo script for the seeded story
- [`CONTRIBUTING.md`](CONTRIBUTING.md): ownership, workflow, language and code style
- The first prototype (`legacy/v0/`) is no longer in the tree; `git log --diff-filter=D -- legacy/v0` finds the commit that removed it.
