"""Paths, environment flags and product constants.

Environment variables are read lazily (via functions) so tests can set them
before the app is created without import-order surprises.
"""
import os
from pathlib import Path

APP_VERSION = "0.2.0"

# ---- paths ---------------------------------------------------------------
# this file: <root>/backend/app/core/config.py
BASE_DIR = Path(__file__).resolve().parents[3]
BACKEND_DIR = BASE_DIR / "backend"
APP_DIR = BACKEND_DIR / "app"
MIGRATIONS_DIR = APP_DIR / "db" / "migrations"
WEB_DIR = BASE_DIR / "web"
DEFAULT_DB_PATH = BACKEND_DIR / "stratum.db"

# ---- role rules (docs/ARCHITECTURE.md §1) ----------------------------------
HOME_RADIUS_M = 5000        # within this distance of home -> local (reason=home)
FREQUENT_RADIUS_M = 1500    # own footprint points within this radius ...
FREQUENT_MIN_DAYS = 4       # ... on at least this many distinct days -> local (reason=frequent)

# ---- auth / limits ------------------------------------------------------------
SESSION_TTL_DAYS = 30                  # demo tokens expire; expired rows are pruned at login
MAX_REQUEST_BODY_BYTES = 100 * 1024 * 1024  # rejects larger uploads with 413 (footprint import)


def _flag(name: str, default: str = "0") -> bool:
    return os.environ.get(name, default).strip().lower() in ("1", "true", "yes", "on")


def db_path() -> Path:
    """SQLite file path: STRATUM_DB_PATH or backend/stratum.db."""
    value = os.environ.get("STRATUM_DB_PATH")
    return Path(value) if value else DEFAULT_DB_PATH


def reset_db() -> bool:
    """STRATUM_RESET_DB=1 -> delete the DB on startup, then migrate + seed again."""
    return _flag("STRATUM_RESET_DB", "0")


def demo_autoreply() -> bool:
    """STRATUM_DEMO_AUTOREPLY (default on): seeded users reply in chat for demos."""
    return _flag("STRATUM_DEMO_AUTOREPLY", "1")
