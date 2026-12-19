# CLAUDE.md

Guidance for Claude (and other AI coding agents) working in this repository. Several people collaborate here, mostly through their own Claude sessions, and **no session remembers another's conversation**. Everything shared lives in this repo, so follow the docs rather than your own guesses.

## Read first

1. `docs/ARCHITECTURE.md`: the single source of truth. It covers the product rules (local / traveler / merchant roles, §1), the directory layout (§3), backend conventions (§4), frontend core interfaces and async rules (§5), and fixed seed IDs (§6).
2. `docs/API.md`: the API contract. The frontend relies only on fields documented there.
3. `CONTRIBUTING.md`: ownership, workflow, PR checklist, code style.

If code and docs disagree, **stop and say so** (to the user, or in the PR). Do not quietly pick one. Fix the docs in the same PR when the code is right.

## Setup and commands

Windows (PowerShell). On macOS/Linux use `.venv/bin/python` instead of `.\.venv\Scripts\python`.

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
.\.venv\Scripts\python -m backend.app.seed              # add the curated places + admin account (separate from the server)
.\.venv\Scripts\python -m backend.app.seed --reset      # wipe + reseed; --keep-user NAME keeps an account (a non-local DB also needs --allow-remote-reset: ask first)
.\.venv\Scripts\python run.py                         # http://127.0.0.1:8000
```

The database is Supabase Postgres. The app uses whatever `DATABASE_URL` in `.env` points at (copy `.env.example`, which lists every setting; never commit or print it): the local stack (`npx supabase start` with Docker, then `npx supabase db reset` applies `supabase/migrations/`) or the shared hosted project, which is also the public demo's database. Tests never use `DATABASE_URL`: they need a local Postgres (the local stack, or `STRATUM_TEST_DATABASE_URL`), and CI runs them on every pull request.

Run all three before every commit; they must pass:

```powershell
.\.venv\Scripts\python -m pytest backend/tests -q
.\.venv\Scripts\python scripts/check_js.py
.\.venv\Scripts\python scripts/check_i18n.py
```

Never claim that tests or checks pass unless you ran them in this session and saw the output. For UI changes, also open the app in a browser and walk through the affected flow, or say plainly that you didn't.

## Scope: stay in your lane

- Work is split by feature folder (see CONTRIBUTING.md §1): `backend/app/features/<feature>/` plus `web/js/features/<feature>/` and `web/css/features/<feature>.css`. Change only what the task needs.
- **Shared files** (the **Shared** rows of CONTRIBUTING.md §1) need an explicit callout in the PR description: `backend/app/core/`, `backend/app/main.py`, `backend/app/seed/__init__.py` and `cli.py`, `supabase/`, `web/index.html`, `web/manifest.webmanifest`, `web/icons/`, `web/js/main.js`, `web/js/core/`, `web/js/i18n/core.js`, `web/css/{tokens,base,shell,polish}.css`, and the project files `render.yaml`, `.github/workflows/`, `requirements*.txt`, `.env.example` and `CLAUDE.md`.
- Features never import each other. The frontend talks across features only through `ctx.events` and `ctx.store`.
- Do not reformat, rename, or "tidy up" code unrelated to your task. Unrelated diffs cause merge conflicts for everyone else.
- Never edit an already-merged migration (add one with `npx supabase migration new <desc>` instead).
- Never change the shared Supabase project's schema or data directly (dashboard, SQL editor, MCP `execute_sql` / `apply_migration`) unless the user explicitly asks; schema changes go through `supabase/migrations/`.
- Never change existing seed IDs (`u_admin`, the curated `plc_*` / `rev_*`, ARCHITECTURE §6). Tests depend on them. Don't add invented demo people or content to the seed: it holds only real recommendations; tests make their own data (`backend/tests/conftest.py` factories).
- An API change starts in `docs/API.md` (API-first, CONTRIBUTING.md §3).

## Hard rules (the checks enforce some of these, not all)

- **English everywhere**: code, comments, errors, tests, seed content, docs, commits, PRs. The only exceptions are the `zh-TW` and `ja` blocks in i18n dictionaries.
- **UI text goes through i18n**: `t('<feature>.<key>')` with `en`, `zh-TW` and `ja` entries.
- **Frontend is zero-build ES2018**: no `?.`, `??`, class fields, frameworks or bundlers. Leaflet is the global `L`.
- **No unescaped `innerHTML` for user content.** Use `dom.h()` or `textContent`, including in Leaflet popups.
- **Backend layering**: SQL lives in `service.py`, which never calls `conn.commit()`; the router wraps writes in `with transaction(conn):`. Seeds never commit and must stay idempotent.
- **Roles**: compute them with `users.role_service`, never by hand. A review's role is relative to the place's location, not to the reviewer's current position.
- **Geo queries**: prefilter with `core.geo.bbox_sql(...)`, then re-check with `haversine_m`.
- **Async UI**: guard every fetch that can be superseded with a sequence number, bumped as soon as its inputs change (ARCHITECTURE §5 "Async UI state").
- **Times** are UTC ISO 8601 ending in `Z`; distances are in metres; IDs come from `core.ids.new_id()`.

## Git workflow

- Start from an up-to-date main: `git checkout main && git pull`.
- Branch per task: `feature/<area>-<desc>`, `fix/<area>-<desc>` or `docs/<desc>`. Never commit directly to `main`.
- Keep each PR to one topic. Write commit messages in the imperative, in English ("Add typing indicator to nearby chat").
- Commit or push only when the user asks. Never `git push --force` to a shared branch, and never rewrite history someone else has pulled.
- On a merge conflict in a file you don't own, stop and ask the user. Don't resolve it by discarding the other side.
- Don't commit `backend/stratum.db`, `.venv/`, `.env*` or `.claude/settings.local.json` (all are gitignored).
- Open PRs against `main` and fill in the checklist from CONTRIBUTING.md §3.

## When you are unsure

Ask the user instead of guessing on product rules (roles, privacy, who can see what), on anything that changes an API shape or shared file, and on anything destructive (deleting data, migrations, history rewrites).
