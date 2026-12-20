"""Seed command: `python -m backend.app.seed [--reset [--keep-user NAME ...]] [--allow-remote-reset]`.

Seeding is a separate step from starting the server (the server never writes seed
data). It reads DATABASE_URL from the shell or the repo-root .env, like run.py.

  (no flags)            add the curated rows that are missing; existing rows are kept
  --reset               delete every app row first, then seed (local databases only)
  --keep-user NAME      with --reset: keep this account (by username) and what is its own
                        (repeatable; core.db.reset_database)
  --admin NAME          make this existing account an admin: developer, curator and a friend
                        of every account, and let the admins rate the curated places
                        (repeatable; seed.curated.make_admins, team_reviews)
  --allow-remote-reset  allow --reset on a non-local (e.g. hosted Supabase) database
"""
import argparse
import logging
import sys
from typing import List, Optional
from urllib.parse import urlparse

from ..core import config
from ..core.db import DatabaseNotReady, is_local_url, open_checked, reset_database, transaction
from . import run_seed, seed_status
from ..features.users.usernames import normalize_username
from .curated import make_admins, team_reviews

log = logging.getLogger("stratum.seed")


def _parse(argv: Optional[List[str]]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m backend.app.seed", description=__doc__.split("\n")[0])
    parser.add_argument("--reset", action="store_true",
                        help="delete every app row before seeding (local databases only)")
    parser.add_argument("--keep-user", action="append", default=[], metavar="NAME",
                        help="with --reset: keep this account (by username); repeatable")
    parser.add_argument("--admin", action="append", default=[], metavar="NAME",
                        help="make this existing account (by username) an admin; repeatable")
    parser.add_argument("--allow-remote-reset", action="store_true",
                        help="allow --reset on a non-local database")
    args = parser.parse_args(argv)
    if args.keep_user and not args.reset:
        parser.error("--keep-user only works with --reset")
    for option in ("keep_user", "admin"):  # stored form: "Baila" -> "baila"
        names = [normalize_username(name) for name in getattr(args, option)]
        if None in names:
            parser.error(f"--{option.replace('_', '-')}: not a valid username")
        setattr(args, option, names)
    return args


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
        conn = open_checked(url)
    except DatabaseNotReady as exc:
        log.error("%s", exc)
        return 1
    try:
        if args.reset:
            if args.keep_user:
                log.warning("--reset: deleting every row in the app tables except the accounts %s (host %r)",
                            ", ".join(args.keep_user), host)
            else:
                log.warning("--reset: deleting every row in the app tables (host %r)", host)
            kept = reset_database(conn, args.keep_user)
            missing = sorted(set(args.keep_user) - set(kept))
            if missing:
                log.warning("--keep-user: no account named %s", ", ".join(missing))
        before = seed_status(conn)
        current = run_seed(conn)
        if args.admin:
            with transaction(conn):
                made = make_admins(conn, args.admin)
                rated = team_reviews(conn)  # the new admins rate the places nobody on the team has
            log.info("--admin: %s now admin (developer, curator, friend of every account); %d team ratings added",
                     ", ".join(made) or "no account", rated)
            missing = sorted(set(args.admin) - set(made))
            if missing:
                log.warning("--admin: no account named %s", ", ".join(missing))
    finally:
        conn.close()
    if before == "empty":
        log.info("Seeded the curated data into %r.", host)
    else:
        log.info("Database at %r already had data; the missing curated rows were added.", host)
    return 0 if current else 3


def run() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    sys.exit(main())
