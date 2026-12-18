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

## 5-minute demo tour

The avatar in the top-right corner opens the account panel (switch demo accounts, switch English / Chinese). The 📍 location simulator in the bottom-left jumps to presets, nudges you with the arrow keys, or turns on "Tap map to move" (in the prototype the client provides the position).

1. **An at home = local**: you start signed in as "An" at 🏠 Shimokitazawa. The badge in the top-right says 🏠 Local (click it to see why).
2. **Jump to Kyoto · Fushimi Inari = traveler**: pick "Kyoto · Fushimi Inari" in the simulator. The map flies there, the badge turns into 🧳 Traveler and a toast tells you.
3. **Switch to 👣 Footprints**: the basemap takes on a nostalgic tint and you see the Kyoto route your friend Jay walked in **2023** ("Kyoto in autumn, 2023"). A "👣 Memories nearby" card appears (Jay was here three years ago). The avatar row at the top toggles each person's footprints.
4. **Open Jay's time capsule**: the 💌 capsule beside Fushimi Inari ("For whoever comes to Fushimi next") is unlocked because you are within 150 m. Open it, read it, leave a comment, add a 🙌. Move somewhere else and it locks again.
5. **Back to Shimokitazawa for your own capsule**: jump back to "Shimokitazawa". Your capsule "To me, one year from now" shows as ⏳ Not open yet (it opens on March 14, 2027). New capsules can use presets like "In 1 hour" or a custom date and time; if you stay on the spot, the capsule unlocks by itself when the time comes.
6. **Back to 🧭 Discover**: jump to "Kyoto · Demachiyanagi" and tap a place on the map to compare local vs. traveler ratings and switch the review tabs. Write a review: the form tells you which role it will be recorded with. An's home is in Tokyo, so she reviews Kyoto places as a traveler. Switch to Mika (who lives here) and she reviews them as a local, even from Tokyo.
7. **Nearby chat**: tap 💬 Nearby chat and filter by "Locals & shops" (your own messages always show). Ask "Is there a quiet café nearby?" and a few seconds later a nearby local or partner shop answers (demo auto-reply). Jump more than 10 km away and the chat starts fresh for the new area.
8. **Merchants**: in the account panel, switch to "Kamo Pour-Over Coffee (owner)", open 🏪 Merchant console → "+ Add a recommendation" (you can pick the location on the map), then see it on the map.
9. **Import footprints**: switch back to An → 👣 Footprints → ⬆ Import footprints, and pick any file in `samples/google-timeline/` (the format is detected automatically; see that folder's README). Phone timeline exports often cover years, so you can fill in "Only import these dates" to share just one trip. 🗂 My footprints lets you rename, change visibility or delete imports.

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
