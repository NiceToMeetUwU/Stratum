"""chat feature: photos in pop-up chats (no HTTP, no SQL). docs/API.md "Pop-up chats".

A pop-up chat message may carry one photo. The client shrinks it on a canvas and sends
a JPEG as base64 (optionally a data: URL). Only JPEG is accepted, detected from the
bytes, and it is rebuilt without its metadata segments (APP1..APP15 and comments, so
EXIF/GPS and XMP never get stored) even when the client already dropped them. Photos
live in the private CHAT_PHOTO_BUCKET of Supabase Storage at
"<popup_id>/<message_id>.jpg" and are deleted when the pop-up ends.
"""
import base64
import binascii
from typing import List

from ...core.config import CHAT_PHOTO_MAX_BYTES

TOO_LARGE = f"The photo is too large: at most {CHAT_PHOTO_MAX_BYTES // (1024 * 1024)} MB"
NOT_A_JPEG = "The photo must be a JPEG image"
BAD_ENCODING = "The photo data is not valid base64"
CONTENT_TYPE = "image/jpeg"

_SOI = b"\xff\xd8"
_SOS = 0xDA
_EOI = 0xD9
# Markers without a length field (besides SOI/EOI): TEM and the restart markers RST0..RST7.
_STANDALONE = {0x01} | set(range(0xD0, 0xD8))


def _strip_jpeg(data: bytes) -> bytes:
    """Rebuild a JPEG without APP1..APP15 (EXIF, XMP, ICC, ...) and COM segments.
    APP0 (JFIF) and every coding segment are kept; the entropy-coded data after SOS is
    copied as is. Raises ValueError if the segment structure is broken."""
    if data[:2] != _SOI:
        raise ValueError(NOT_A_JPEG)
    out: List[bytes] = [_SOI]
    pos = 2
    while True:
        if pos + 2 > len(data) or data[pos] != 0xFF:
            raise ValueError(NOT_A_JPEG)
        marker = data[pos + 1]
        if marker == 0xFF:  # fill byte
            pos += 1
            continue
        if marker == _EOI:
            out.append(data[pos:pos + 2])
            return b"".join(out)
        if marker in _STANDALONE:
            out.append(data[pos:pos + 2])
            pos += 2
            continue
        if pos + 4 > len(data):
            raise ValueError(NOT_A_JPEG)
        length = int.from_bytes(data[pos + 2:pos + 4], "big")
        end = pos + 2 + length
        if length < 2 or end > len(data):
            raise ValueError(NOT_A_JPEG)
        if marker == _SOS:
            out.append(data[pos:])  # scan data (and any later scans) up to EOI
            return b"".join(out)
        if not (0xE1 <= marker <= 0xEF or marker == 0xFE):
            out.append(data[pos:end])
        pos = end


def decode(value: str) -> bytes:
    """Decode, check and clean a client photo; returns JPEG bytes without metadata.
    Raises ValueError with an English message."""
    text = value.strip()
    if text.startswith("data:"):
        _, sep, text = text.partition(",")
        if not sep:
            raise ValueError(BAD_ENCODING)
    if len(text) > (CHAT_PHOTO_MAX_BYTES * 4) // 3 + 8:
        raise ValueError(TOO_LARGE)
    try:
        data = base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError):
        raise ValueError(BAD_ENCODING) from None
    if len(data) > CHAT_PHOTO_MAX_BYTES:
        raise ValueError(TOO_LARGE)
    if data[:3] != b"\xff\xd8\xff":
        raise ValueError(NOT_A_JPEG)
    return _strip_jpeg(data)


def object_path(popup_id: str, message_id: str) -> str:
    return f"{popup_id}/{message_id}.jpg"
