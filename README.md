# Stratum

A travel app that opens straight onto a map (a web prototype for now, a native app later). The map has two modes, switched with one tap on the toggle at the top:

| Mode | Visibility | What you see |
|---|---|---|
| 🧭 **Discover** | Public | Recommendations from partner local merchants and members, the day's hidden gems, reviews (locals vs. travelers), **nearby group chat** |
| 👣 **Footprints** | Private (you + friends) | Google Maps Timeline trails imported by you and your friends, **time capsules** (open them only on the spot; comment and react; leave one public and turn on strangers' public capsules nearby if you like) |

The UI is in English by default (Japanese when the browser's first language is Japanese); Traditional Chinese (zh-TW) and Japanese (ja) are available from the account menu.

## Accounts and roles

- **Account types**: members and merchants. Merchants provide local recommendations; we give them exposure.
- **Contextual role** (members only, computed from a location):
  - 🏠 **Local**: within 20 km of home (about the size of Tokyo), or at a place you visit often (your own footprints within 1.5 km on 4 or more different days).
  - 🧳 **Traveler**: anywhere else.
  - 🏪 Merchant accounts are always merchants.
- The role badge in the top bar follows your current position. A **chat message** records your role where you sent it; a **review** records your role *relative to the reviewed place* (are you a local there?), wherever you are when you post it.
- Roles **only** show up as badges on reviews and chat messages (and the filters and stats built on them). They are snapshotted when written and never change afterwards.

## Quick start

The public demo is hosted on Render and deploys from `main`: see [docs/DEPLOY.md](docs/DEPLOY.md).

You need Python 3.10+. The app needs no Node or bundler; only the optional local Supabase stack runs through `npx` (Node.js) and Docker. The commands are for Windows PowerShell; on macOS / Linux use `python3 -m venv .venv` and `.venv/bin/python` instead of `.\.venv\Scripts\python`.

1. **Install**:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python -m pip install -r requirements-dev.txt
   ```
2. **Database**: copy `.env.example` to `.env` (gitignored; it lists every setting) and set `DATABASE_URL` to either
   - the **local stack**: run `npx supabase start`, then `npx supabase db reset` to apply `supabase/migrations/` (its URL is also the default when `DATABASE_URL` is unset), or
   - the **shared hosted project**: its session-pooler connection string (ask the team). It is also the public demo's database, so what you write there shows up on the demo.
3. **Demo data**: `.\.venv\Scripts\python -m backend.app.seed` fills empty tables and keeps existing rows (the shared project is usually seeded already). `--reset` wipes and reseeds; a non-local database also needs `--allow-remote-reset`, and then everyone's data is wiped. Details: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) §6.
4. **Sign-in mode**: everyone signs in. For the demo accounts locally (the **Admin sign-in** button in the sign-in screen's bottom-right corner lists them), add `STRATUM_DEMO_LOGIN=1` to `.env` (demo mode); without it the app runs as in production and only real accounts (a username and a password, created on the sign-in screen) can sign in.
5. **Run**: `.\.venv\Scripts\python run.py`, then open <http://127.0.0.1:8000> (API docs: <http://127.0.0.1:8000/docs>). The server never creates tables or seeds: on start-up it checks the schema and logs a warning when the demo data is missing or outdated.

The basemap uses Esri's Light Gray Canvas tiles (a quiet, English-labelled map), which are fine for prototype use. Switch to a keyed tile provider before any production or heavy use (see `docs/ROADMAP.md`).

### Tests and checks

```powershell
.\.venv\Scripts\python -m pytest backend/tests -q                    # backend tests
.\.venv\Scripts\python -m pytest backend/tests/test_capsules.py -q   # one feature
.\.venv\Scripts\python scripts/check_js.py                           # frontend JS syntax check (must stay ES2018)
.\.venv\Scripts\python scripts/check_i18n.py                         # en / zh-TW / ja keys match, every t('key') exists
```

The tests need a local Postgres (the local stack, or `STRATUM_TEST_DATABASE_URL`): they build scratch databases from `supabase/migrations/` and never touch `DATABASE_URL`. CI runs all three on every pull request.

## Demo tour

[docs/DEMO.md](docs/DEMO.md) walks through the seeded story in 5 to 8 minutes: you start as An at home in Shimokitazawa, find your friends' trails and time capsules, walk to a friend's capsule, and visit Fushimi Inari as a traveler. It runs in demo mode (`STRATUM_DEMO_LOGIN=1`, step 4 above): you pick a demo account on the sign-in screen, and the avatar in the top-right corner switches accounts and the language; the 📍 location simulator in the bottom-left moves you (in the prototype the client reports its own position).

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
