"""FastAPI entrypoint: `uvicorn backend.app.main:app` (or `python run.py`)."""
import logging
from contextlib import asynccontextmanager
from urllib.parse import urlparse

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles


from .core import config
from .core.db import close_pool, connect, get_conn, is_local_url, missing_tables, reset_database
from .core.middleware import BodySizeLimitMiddleware
from .features.capsules.router import router as capsules_router
from .features.chat.router import router as chat_router
from .features.discover.router import router as discover_router
from .features.footprints.router import router as footprints_router
from .features.users.router import router as users_router
from .seed import run_seed

API_PREFIX = "/api/v1"
FEATURE_ROUTERS = (users_router, discover_router, chat_router, footprints_router, capsules_router)

log = logging.getLogger("stratum")


class NoCacheStaticFiles(StaticFiles):
    """Zero-build frontend: tell browsers to revalidate every file so teammates never
    run stale ES modules after an edit. (Production would use hashed filenames + a CDN.)"""

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


class DatabaseNotReady(RuntimeError):
    pass


def init_database() -> None:
    """Check the schema, reset (if STRATUM_RESET_DB=1) and seed the database.

    The schema itself comes from supabase/migrations/ (Supabase CLI), not from here.
    """
    url = config.database_url()
    try:
        connect(url).close()  # fail fast with a clear message instead of a pool timeout
    except Exception as exc:
        host = urlparse(url).hostname or "?"
        raise DatabaseNotReady(
            f"Cannot connect to the database at host {host!r}: {exc.__class__.__name__}. "
            "Set DATABASE_URL in .env (see .env.example), or start the local stack "
            "with `npx supabase start`."
        ) from None
    conn = get_conn()
    try:
        missing = missing_tables(conn)
        if missing:
            raise DatabaseNotReady(
                "Database schema is missing tables (%s). Apply supabase/migrations/ first: "
                "`supabase db reset` (local) or `supabase db push` (linked project)."
                % ", ".join(missing)
            )
        if config.reset_db():
            url = config.database_url()
            if not is_local_url(url) and not config.allow_remote_reset():
                raise DatabaseNotReady(
                    "STRATUM_RESET_DB=1 refuses to wipe a non-local database. "
                    "Set STRATUM_ALLOW_REMOTE_RESET=1 as well if you really mean it."
                )
            log.warning("STRATUM_RESET_DB=1: deleting every row in the app tables")
            reset_database(conn)
        run_seed(conn)
    finally:
        conn.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_database()
    try:
        yield
    finally:
        close_pool()


def create_app() -> FastAPI:
    app = FastAPI(title="Stratum API", version=config.APP_VERSION, lifespan=lifespan)
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=config.MAX_REQUEST_BODY_BYTES)
    for router in FEATURE_ROUTERS:
        app.include_router(router, prefix=API_PREFIX)
    # Static frontend last, so /api/v1/* routes take precedence over "/".
    if config.WEB_DIR.is_dir():
        app.mount("/", NoCacheStaticFiles(directory=str(config.WEB_DIR), html=True), name="web")
    else:
        log.warning("web/ directory not found at %s; serving API only", config.WEB_DIR)
    return app


app = create_app()
