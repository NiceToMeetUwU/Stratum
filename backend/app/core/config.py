"""Paths, environment flags and product constants.

Environment variables are read lazily (via functions) so tests can set them
before the app is created without import-order surprises.
"""
import os
import unicodedata
from pathlib import Path
from typing import FrozenSet

APP_VERSION = "0.2.0"

# ---- paths ---------------------------------------------------------------
# this file: <root>/backend/app/core/config.py
BASE_DIR = Path(__file__).resolve().parents[3]
MIGRATIONS_DIR = BASE_DIR / "supabase" / "migrations"   # Postgres schema (Supabase CLI)
WEB_DIR = BASE_DIR / "web"

# Local Supabase stack (`supabase start`) default; override with DATABASE_URL in .env.
DEFAULT_DATABASE_URL = "postgresql://postgres:postgres@127.0.0.1:54322/postgres"

# ---- role rules (docs/ARCHITECTURE.md §1) ----------------------------------
HOME_RADIUS_M = 20_000      # within this distance of home -> local (reason=home); about the size of Tokyo
FREQUENT_RADIUS_M = 1500    # own footprint points within this radius ...
FREQUENT_MIN_DAYS = 4       # ... on at least this many distinct days -> local (reason=frequent)

# ---- unlock on site (docs/ARCHITECTURE.md §1 "Unlock on site") -----------------
# The map is free to browse, but some content only shows its details near the viewer.
HIDDEN_GEM_REVEAL_RADIUS_M = 500      # hidden gems: name, exact spot, reviews
FRIEND_TRAIL_REVEAL_RADIUS_M = 5000   # friends' footprint points around you
STRANGER_CAPSULE_RADIUS_M = 10000    # strangers' public capsules are listed within this distance (opt-in)
APPROX_RADIUS_M = 400                 # locked items show a circle of this radius containing the real spot
MAX_QUERY_RADIUS_M = 50_000           # upper bound of every radius_m a client can ask for (HTTP and WebSocket)
HINT_GRID_DEG = 0.1                   # withheld friend trails get a hint rounded to ~11 km

# ---- capsule photos (Supabase Storage) ----------------------------------------
CAPSULE_PHOTO_BUCKET = "capsule-photos"   # private bucket, created by a migration
CAPSULE_PHOTO_MAX_BYTES = 5 * 1024 * 1024  # decoded size limit per photo
PHOTO_URL_TTL_S = 3600                    # signed photo links expire after an hour
PLACE_PHOTO_BUCKET = "place-photos"       # public bucket (local spot photos), created by a migration
PLACE_PHOTO_MAX_BYTES = 5 * 1024 * 1024   # decoded size limit per spot photo
CHAT_PHOTO_BUCKET = "chat-photos"         # private bucket for pop-up chat photos, created by a migration
CHAT_PHOTO_MAX_BYTES = 3 * 1024 * 1024    # decoded size limit per chat photo (a JPEG)

# ---- auth / limits ------------------------------------------------------------
SESSION_TTL_DAYS = 30                  # sessions expire; expired rows are pruned at login
# Request bodies: FastAPI parses a JSON body before auth runs, so these bound what an
# anonymous client can make the server hold in memory (core.middleware).
MAX_REQUEST_BODY_BYTES = 64 * 1024             # every request not listed below; larger gets 413
CAPSULE_REQUEST_BODY_BYTES = 9 * 1024 * 1024   # POST /capsules: an 8 MiB base64 photo + text fields
PLACE_REQUEST_BODY_BYTES = 9 * 1024 * 1024     # POST /places: a local spot with its photo
CHAT_MESSAGE_REQUEST_BODY_BYTES = 5 * 1024 * 1024  # POST /chat/popups/{id}/messages: a 4 MiB base64 photo + text
IMPORT_REQUEST_BODY_BYTES = 100 * 1024 * 1024  # POST /footprints/import, only with a live session


def _flag(name: str, default: str = "0") -> bool:
    return os.environ.get(name, default).strip().lower() in ("1", "true", "yes", "on")


def database_url() -> str:
    """Postgres connection string: DATABASE_URL, else the local Supabase stack.

    Secret when it points at a hosted project: keep it in .env (gitignored) or the
    host's secret store, never in web/ or git.
    """
    return os.environ.get("DATABASE_URL", "").strip() or DEFAULT_DATABASE_URL


def supabase_url() -> str:
    """SUPABASE_URL (https://<project-ref>.supabase.co), no trailing slash; "" if unset."""
    return os.environ.get("SUPABASE_URL", "").strip().rstrip("/")


def supabase_service_key() -> str:
    """SUPABASE_SERVICE_ROLE_KEY: full access to the project. Secret: .env / host secret
    store only, never in web/ or git, never sent to the browser. "" if unset."""
    return os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()


def db_pool_size() -> int:
    """STRATUM_DB_POOL_SIZE: max pooled connections per server process (default 10)."""
    try:
        return max(2, int(os.environ.get("STRATUM_DB_POOL_SIZE", "10")))
    except ValueError:
        return 10


_LOCATION_SECRET = None


def location_secret() -> bytes:
    """Key for approximate locations (core.geo.approximate_point).

    STRATUM_LOCATION_SECRET in production. Without it, a random per-process key is
    used: still unguessable, but approximate circles move after a restart.
    """
    global _LOCATION_SECRET
    value = os.environ.get("STRATUM_LOCATION_SECRET")
    if value:
        return value.encode("utf-8")
    if _LOCATION_SECRET is None:
        _LOCATION_SECRET = os.urandom(32)
    return _LOCATION_SECRET


def demo_login_enabled() -> bool:
    """STRATUM_DEMO_LOGIN (default off = production): when on, /auth/demo-login and
    /auth/demo-accounts sign anyone in as a seed user, and seed users' sessions are
    accepted. Development, tests and demos opt in with 1 (ARCHITECTURE §4)."""
    return _flag("STRATUM_DEMO_LOGIN", "0")


def daily_picks_timer() -> bool:
    """STRATUM_DAILY_PICKS_TIMER (default on): an in-process timer ranks the day's stamps and
    hidden gems at each 00:00 Japan time (features/stamps/daily.py). Start-up and the first
    request of a day check them anyway; the tests turn the timer off."""
    return _flag("STRATUM_DAILY_PICKS_TIMER", "1")


def normalize_shop_code(value: str) -> str:
    """Shop codes match however they are typed: full-width characters from a Japanese or Chinese
    keyboard (NFKC), stray spaces and lower case."""
    return unicodedata.normalize("NFKC", value or "").strip().upper()


def shop_codes() -> FrozenSet[str]:
    """STRATUM_SHOP_CODES: comma-separated codes, printed on cards for shop owners, that let a
    signed-in account become a shop (POST /merchant/join). Empty (the default) closes shop
    sign-up. Set it on the server only (.env or the Render dashboard); never commit real codes."""
    raw = os.environ.get("STRATUM_SHOP_CODES", "")
    return frozenset(code for code in (normalize_shop_code(c) for c in raw.split(",")) if code)
