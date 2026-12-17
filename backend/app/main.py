"""FastAPI entrypoint: `uvicorn backend.app.main:app` (or `python run.py`)."""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles


from .core import config
from .core.db import delete_database, get_conn, migrate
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


def init_database() -> None:
    """Reset (if STRATUM_RESET_DB=1), migrate and seed the database."""
    if config.reset_db():
        log.warning("STRATUM_RESET_DB=1: deleting %s", config.db_path())
        delete_database()
    conn = get_conn()
    try:
        migrate(conn)
        run_seed(conn)
    finally:
        conn.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_database()
    yield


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
