"""Seed command: `python -m backend.app.seed [--reset] [--allow-remote-reset]`.

Seeding is a separate step from starting the server (the server never writes demo
data). It reads DATABASE_URL from the shell or the repo-root .env, like run.py.

  (no flags)            fill empty tables with demo data; existing rows are kept
  --reset               delete every app row first, then seed (local databases only)
  --allow-remote-reset  allow --reset on a non-local (e.g. hosted Supabase) database
"""
import argparse
import logging
import sys
from typing import List, Optional
from urllib.parse import urlparse

from ..core import config
from ..core.db import connect, is_local_url, missing_tables, reset_database
from . import run_seed, seed_status

log = logging.getLogger("stratum.seed")


def _parse(argv: Optional[List[str]]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m backend.app.seed", description=__doc__.split("\n")[0])
    parser.add_argument("--reset", action="store_true",
                        help="delete every app row before seeding (local databases only)")
    parser.add_argument("--allow-remote-reset", action="store_true",
                        help="allow --reset on a non-local database")
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None, url: Optional[str] = None) -> int:
    """Run the seed; returns a process exit code.

    `url` is for tests: when given, .env is not read and DATABASE_URL is ignored.
    """
    args = _parse(argv)
    if url is None:
        from dotenv import load_dotenv  # shell variables win over .env
        load_dotenv(config.BASE_DIR / ".env", override=False)
        url = config.database_url()
    host = urlparse(url).hostname or "?"

    if args.reset and not is_local_url(url) and not args.allow_remote_reset:
        log.error("--reset refuses to wipe a non-local database (host %r). "
                  "Add --allow-remote-reset if you really mean it.", host)
        return 2
    try:
        conn = connect(url)
    except Exception as exc:
        log.error("Cannot connect to the database at host %r: %s. Set DATABASE_URL in .env "
                  "(see .env.example), or start the local stack with `npx supabase start`.",
                  host, exc.__class__.__name__)
        return 1
    try:
        missing = missing_tables(conn)
        if missing:
            log.error("Database schema is missing tables (%s). Apply supabase/migrations/ first.",
                      ", ".join(missing))
            return 1
        if args.reset:
            log.warning("--reset: deleting every row in the app tables (host %r)", host)
            reset_database(conn)
        before = seed_status(conn)
        current = run_seed(conn)
    finally:
        conn.close()
    if before == "empty":
        log.info("Seeded demo data into %r.", host)
    else:
        log.info("Database at %r already had data; only empty tables were filled.", host)
    return 0 if current else 3


def run() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    sys.exit(main())
