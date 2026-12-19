"""stamps feature: when the daily picks are ranked (docs/ARCHITECTURE.md §1 "Hidden gems &
stamps: daily ranking rule").

main.py's lifespan calls start(): it ranks the day at start-up and (unless
STRATUM_DAILY_PICKS_TIMER=0) starts a timer that ranks again just after each 00:00 Japan
time. The database work runs in a worker thread with its own connection and transaction.
Missing a tick is harmless: router.ensure_daily_picks checks the day on every stamps and
discover request, and service.ensure_today never ranks a day twice. No SQL here.
"""
import asyncio
import logging
from datetime import datetime, timezone
from typing import Optional

from ...core import config
from ...core.db import get_conn, transaction
from . import service

log = logging.getLogger("stratum.stamps")

_AFTER_MIDNIGHT_S = 1.0  # wake just after 00:00, so the new day has begun


def refresh_now() -> bool:
    """service.ensure_today in a transaction of its own (blocking). True if it ranked the day."""
    conn = get_conn()
    try:
        with transaction(conn):
            return service.ensure_today(conn)
    finally:
        conn.close()


async def _every_midnight() -> None:
    while True:
        await asyncio.sleep(service.seconds_until_next_day(datetime.now(timezone.utc)) + _AFTER_MIDNIGHT_S)
        try:
            if await asyncio.to_thread(refresh_now):
                log.info("Ranked the daily picks for %s", service.current_day())
        except Exception:  # keep the timer alive; the next request or midnight tries again
            log.exception("Ranking the daily picks failed")


def start() -> Optional["asyncio.Task[None]"]:
    """Rank today if needed, then start the midnight timer (None when it is turned off).
    Call from the running event loop (the lifespan); stop() the task on shutdown."""
    try:
        refresh_now()
    except Exception:  # the first stamps or discover request tries again
        log.exception("Ranking the daily picks at start-up failed")
    if not config.daily_picks_timer():
        return None
    return asyncio.get_running_loop().create_task(_every_midnight())


def stop(task: Optional["asyncio.Task[None]"]) -> None:
    if task is not None:
        task.cancel()
