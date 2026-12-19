"""Usernames (docs/API.md "users", ARCHITECTURE §4 "Authentication"). Pure functions.

A username is 1-30 characters after normalization: letters and digits of any script
(Japanese is fine), "_", "." and "-"; no spaces, no "@". It is stored normalized
(NFKC, casefolded, trimmed), so "Aki", "AKI" and full-width "ＡＫＩ" are one name.
"""
import re
import unicodedata
from typing import Optional

MAX_LENGTH = 30
INVALID_MESSAGE = ("Usernames are 1-30 characters: letters, numbers, \"_\", \".\" or \"-\" "
                   "(no spaces or @)")


def normalize_username(text: str) -> Optional[str]:
    """The stored form of `text`, or None when it is not a valid username. Checked after
    NFKC, so a full-width "＠" or space counts as one."""
    name = unicodedata.normalize("NFKC", unicodedata.normalize("NFKC", text or "").strip().casefold())
    if not 1 <= len(name) <= MAX_LENGTH:
        return None
    if not all(ch.isalnum() or ch in "_.-" for ch in name):
        return None
    return name


_SEED_PREFIX = re.compile(r"^u_(m_)?")


def demo_username(user_id: str) -> str:
    """A seed user's username: its id without "u_" / "u_m_" (u_an -> "an", u_m_kamo -> "kamo"),
    the name the demo sign-in form takes. The users migration backfills the same rule."""
    return _SEED_PREFIX.sub("", user_id).lower()
