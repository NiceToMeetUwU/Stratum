"""discover feature: a local spot's photo (docs/API.md POST /places). No HTTP, no SQL.

One still image per spot: the client sends base64 (optionally a data: URL); the type is
read from the bytes, never trusted from the client. JPEG, PNG and WebP only (no GIF: a
spot photo is a photo). Stored in the public PLACE_PHOTO_BUCKET of Supabase Storage at
"<place_id>/<photo_id>.<ext>"; the place's photo_url is the object's public link.
"""
import base64
import binascii
from typing import NamedTuple, Optional

from ...core import storage
from ...core.config import PLACE_PHOTO_BUCKET, PLACE_PHOTO_MAX_BYTES
from ...core.ids import new_id

TOO_LARGE = f"The photo is too large: at most {PLACE_PHOTO_MAX_BYTES // (1024 * 1024)} MB"
NOT_AN_IMAGE = "The photo must be a JPEG, PNG or WebP image"
BAD_ENCODING = "The photo data is not valid base64"


class Photo(NamedTuple):
    data: bytes
    content_type: str
    ext: str


def _sniff(data: bytes):
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg", "jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png", "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp", "webp"
    return None


def decode(value: str) -> Photo:
    """Decode and check a client photo. Raises ValueError with an English message."""
    text = value.strip()
    if text.startswith("data:"):
        _, sep, text = text.partition(",")
        if not sep:
            raise ValueError(BAD_ENCODING)
    if len(text) > (PLACE_PHOTO_MAX_BYTES * 4) // 3 + 8:  # clearly over before decoding
        raise ValueError(TOO_LARGE)
    try:
        data = base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError):
        raise ValueError(BAD_ENCODING) from None
    if len(data) > PLACE_PHOTO_MAX_BYTES:
        raise ValueError(TOO_LARGE)
    kind = _sniff(data)
    if kind is None:
        raise ValueError(NOT_AN_IMAGE)
    return Photo(data, kind[0], kind[1])


def object_path(place_id: str, ext: str) -> str:
    return f"{place_id}/{new_id('pho')}.{ext}"


def stored_path(photo_url: Optional[str]) -> Optional[str]:
    """The bucket path of a photo_url this feature uploaded; None for any other URL
    (a curated photo under /assets, a merchant's link)."""
    prefix = storage.public_url(PLACE_PHOTO_BUCKET, "")
    if photo_url and storage.configured() and photo_url.startswith(prefix):
        return photo_url[len(prefix):]
    return None
