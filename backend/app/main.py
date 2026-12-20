"""FastAPI entrypoint: `uvicorn backend.app.main:app` (or `python run.py`)."""
import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles

from .core import config
from .core.db import close_pool, get_conn, open_checked
from .core.live import router as live_router
from .core.middleware import BodySizeLimitMiddleware, has_developer_session, has_live_session
from .features.capsules.router import router as capsules_router
from .features.chat import popups_router as chat_popups
from .features.chat.router import router as chat_router
from .features.discover.router import router as discover_router
from .features.footprints.router import router as footprints_router
from .features.stamps import daily as daily_picks
from .features.stamps.router import ensure_daily_picks, router as stamps_router
from .features.users.router import router as users_router
from .seed import RESET_HINT, seed_status

API_PREFIX = "/api/v1"
# Routes that take more than config.MAX_REQUEST_BODY_BYTES; granted only with a live session.
# A "*" path segment matches any one segment (core.middleware.BodySizeLimitMiddleware).
BODY_LIMITS = {
    ("POST", f"{API_PREFIX}/capsules"): config.CAPSULE_REQUEST_BODY_BYTES,
    ("POST", f"{API_PREFIX}/places"): config.PLACE_REQUEST_BODY_BYTES,
    ("POST", f"{API_PREFIX}/footprints/import"): config.IMPORT_REQUEST_BODY_BYTES,
    ("POST", f"{API_PREFIX}/chat/popups/*/messages"): config.CHAT_MESSAGE_REQUEST_BODY_BYTES,  # a photo
}
FEATURE_ROUTERS = (users_router, discover_router, chat_router, footprints_router, capsules_router,
                   stamps_router)

log = logging.getLogger("stratum")


class NoCacheStaticFiles(StaticFiles):
    """Zero-build frontend: tell browsers to revalidate every file so teammates never
    run stale ES modules after an edit. (Production would use hashed filenames + a CDN.)"""

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


class DeveloperStaticFiles(NoCacheStaticFiles):
    """/dev/* (developer pages such as /dev/trips.html): served only to a developer
    account's session (ARCHITECTURE §4 "Developer accounts"). Everyone else, signed in
    or not, gets 404, so the pages are not even known to exist."""

    async def get_response(self, path, scope):
        if not await has_developer_session(scope):
            raise HTTPException(status_code=404, detail="Not Found")
        return await super().get_response(path, scope)


def init_database() -> None:
    """Check that the database is reachable and has the schema (core.db.DatabaseNotReady
    otherwise). Read-only: the schema comes from supabase/migrations/ (Supabase CLI) and
    the demo data from `python -m backend.app.seed`; the server never writes either (it
    only ranks the daily picks afterwards, see features/stamps/daily.py)."""
    open_checked(config.database_url()).close()
    conn = get_conn()  # also opens the pool now instead of on the first request
    try:
        status = seed_status(conn)
    finally:
        conn.close()
    if status == "empty":
        log.warning("The database has no demo data yet. Run `python -m backend.app.seed`.")
    elif status == "outdated":
        log.warning("The database holds demo data from an older Stratum version. " + RESET_HINT)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_database()
    timer = daily_picks.start()  # today's stamps / hidden gems, then a timer for each 00:00 JST
    await chat_popups.start_timers()  # end pop-up chats that ran out while down; re-arm the others
    try:
        yield
    finally:
        daily_picks.stop(timer)
        close_pool()


def create_app() -> FastAPI:
    app = FastAPI(title="Stratum API", version=config.APP_VERSION, lifespan=lifespan)
    app.add_middleware(
        BodySizeLimitMiddleware,
        max_bytes=config.MAX_REQUEST_BODY_BYTES,
        route_limits=BODY_LIMITS,
        allow_large=has_live_session,
    )
    for router in FEATURE_ROUTERS:
        # Discover shows the day's hidden gems: it checks the daily picks first, as stamps does.
        deps = [Depends(ensure_daily_picks)] if router is discover_router else None
        app.include_router(router, prefix=API_PREFIX, dependencies=deps)
    app.include_router(live_router, prefix=API_PREFIX)  # WS /api/v1/live (core.live)
    # Static frontend last, so /api/v1/* routes take precedence over "/".
    if config.WEB_DIR.is_dir():
        # /dev before "/": developer pages need a developer session.
        app.mount("/dev", DeveloperStaticFiles(directory=str(config.WEB_DIR / "dev"), check_dir=False),
                  name="dev")
        app.mount("/", NoCacheStaticFiles(directory=str(config.WEB_DIR), html=True), name="web")
    else:
        log.warning("web/ directory not found at %s; serving API only", config.WEB_DIR)
    return app


app = create_app()
