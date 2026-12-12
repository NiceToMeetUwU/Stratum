"""ID and timestamp helpers.

IDs: f"{prefix}_{12 hex}" (e.g. plc_1a2b3c4d5e6f).
Timestamps: UTC ISO8601 strings ending in 'Z', millisecond precision
(e.g. 2026-01-02T03:04:05.678Z). Seed data may omit milliseconds.
"""
import uuid
from datetime import datetime, timezone
from typing import Optional


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def to_iso(dt: datetime) -> str:
    """Format a datetime as UTC ISO8601 with 'Z'. Naive datetimes are assumed UTC."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    dt = dt.astimezone(timezone.utc)
    return dt.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def now_iso() -> str:
    return to_iso(datetime.now(timezone.utc))


def parse_iso(value: Optional[str]) -> Optional[datetime]:
    """Parse an ISO8601 string ('Z' or offset; naive = UTC) into an aware UTC datetime.

    Returns None for empty input; raises ValueError for malformed strings and
    for datetimes whose UTC conversion falls outside year 1..9999.
    """
    if not value:
        return None
    text = value.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    try:
        return dt.astimezone(timezone.utc)
    except OverflowError:
        raise ValueError(f"datetime out of range: {value!r}") from None
