"""capsules feature: photo validation and storage paths (no HTTP, no SQL).

A capsule may carry one photo (docs/API.md "capsules"). The client sends it as
base64 (optionally a data: URL); the type is detected from the bytes, never
trusted from the client. A GIF is kept as uploaded (so it stays animated) but
rebuilt without its metadata extensions (gif.sanitize). Photos live in the private CAPSULE_PHOTO_BUCKET of
Supabase Storage at "<capsule_id>/<photo_id>.<ext>".
"""
import base64
import binascii
from typing import NamedTuple

from ...core.config import CAPSULE_PHOTO_MAX_BYTES
from ...core.ids import new_id
from . import gif

TOO_LARGE = f"The photo is too large: at most {CAPSULE_PHOTO_MAX_BYTES // (1024 * 1024)} MB"
NOT_AN_IMAGE = "The photo must be a JPEG, PNG, WebP or GIF image"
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
    if data[:6] in gif.HEADERS:
        return "image/gif", "gif"
    return None


def decode(value: str) -> Photo:
    """Decode and check a client photo. Raises ValueError with an English message."""
    text = value.strip()
    if text.startswith("data:"):
        _, sep, text = text.partition(",")
        if not sep:
            raise ValueError(BAD_ENCODING)
    # Reject before decoding when the base64 alone is clearly over the limit.
    if len(text) > (CAPSULE_PHOTO_MAX_BYTES * 4) // 3 + 8:
        raise ValueError(TOO_LARGE)
    try:
        data = base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError):
        raise ValueError(BAD_ENCODING) from None
    if len(data) > CAPSULE_PHOTO_MAX_BYTES:
        raise ValueError(TOO_LARGE)
    kind = _sniff(data)
    if kind is None:
        raise ValueError(NOT_AN_IMAGE)
    if kind[1] == "gif":
        try:
            data = gif.sanitize(data)  # drops comments, XMP and other extensions
        except gif.GifError:
            raise ValueError(NOT_AN_IMAGE) from None
    return Photo(data, kind[0], kind[1])


def object_path(capsule_id: str, ext: str) -> str:
    return f"{capsule_id}/{new_id('pho')}.{ext}"
