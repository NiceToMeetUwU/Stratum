"""Password hashing for username accounts (docs/ARCHITECTURE.md §4 "Authentication").

Standard library only: scrypt with a random 16-byte salt, stored self-describing as
"scrypt$n$r$p$salt_b64$hash_b64" so the parameters can change later without breaking
old hashes. Any password is allowed, the empty one included (product decision); the
length cap in the request schema only bounds the hashing work.

    hash_password(password)          -> str
    verify_password(password, stored) -> bool   (False for a malformed or missing hash)
    burn_time(password)               -> None   (same work as a check, for unknown usernames)
"""
import base64
import hashlib
import hmac
import secrets
from typing import Optional

SCHEME = "scrypt"
N, R, P = 2 ** 14, 8, 1   # about 16 MB and some tens of ms per hash
SALT_BYTES = 16
KEY_BYTES = 32
_MAXMEM = 64 * 1024 * 1024


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _derive(password: str, salt: bytes, n: int, r: int, p: int, length: int) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p,
                          maxmem=_MAXMEM, dklen=length)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(SALT_BYTES)
    key = _derive(password, salt, N, R, P, KEY_BYTES)
    return f"{SCHEME}${N}${R}${P}${_b64(salt)}${_b64(key)}"


def verify_password(password: str, stored: Optional[str]) -> bool:
    """Constant-time check of `password` against a hash from hash_password()."""
    if not stored:
        return False
    try:
        scheme, n, r, p, salt_b64, key_b64 = stored.split("$")
        if scheme != SCHEME:
            return False
        salt = base64.b64decode(salt_b64, validate=True)
        expected = base64.b64decode(key_b64, validate=True)
        key = _derive(password, salt, int(n), int(r), int(p), len(expected))
    except (ValueError, TypeError):  # malformed hash, or parameters scrypt refuses
        return False
    return hmac.compare_digest(key, expected)


_DUMMY_HASH: Optional[str] = None


def burn_time(password: str) -> None:
    """Do the work of one verify_password, so a login for an unknown username (or a demo
    account, which has no password) takes about as long as a wrong password."""
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        _DUMMY_HASH = hash_password("")
    verify_password(password, _DUMMY_HASH)
