"""capsules feature: the GIF sanitizer (pure, no database).

The GIFs are handcrafted byte strings, built block by block below.
"""
import pytest

from backend.app.features.capsules import gif

HEADER = b"GIF89a"
SCREEN_1x1 = b"\x01\x00\x01\x00\x80\x00\x00"  # 1x1, global color table of 2 colors
SCREEN_2x1 = b"\x02\x00\x01\x00\x80\x00\x00"  # 2x1, global color table of 2 colors
PALETTE = b"\xff\xff\xff\x00\x00\x00"  # white, black
# 1x1 frame: descriptor at 0,0; LZW minimum code size 2; codes clear, 0, end.
FRAME_1x1 = b"\x2c\x00\x00\x00\x00\x01\x00\x01\x00\x00" + b"\x02\x02\x44\x01\x00"
TRAILER = b"\x3b"

MINIMAL = HEADER + SCREEN_1x1 + PALETTE + FRAME_1x1 + TRAILER


def gce(delay_cs: int) -> bytes:
    return b"\x21\xf9\x04\x04" + delay_cs.to_bytes(2, "little") + b"\x00\x00"


def frame_2x1(local_table: bytes = b"") -> bytes:
    packed = b"\x80" if local_table else b"\x00"  # local table of 2 colors
    # LZW (minimum code size 2): clear(4), 1, 0, end(5) packed LSB-first at 3 bits.
    return b"\x2c\x00\x00\x00\x00\x02\x00\x01\x00" + packed + local_table + b"\x02\x02\x0c\x0a\x00"


LOOP = b"\x21\xff\x0bNETSCAPE2.0\x03\x01\x00\x00\x00"  # loop forever
COMMENT = b"\x21\xfe\x0cshot at home\x00"
XMP_MAGIC_TRAILER = bytes([1]) + bytes(range(255, -1, -1)) + b"\x00"
XMP_PACKET = (b'<?xpacket begin="" id="W5M0MpCehiHzreSzNTczkc9d"?><x:xmpmeta xmlns:x="adobe:ns:meta/">'
              b"<exif:GPSLatitude>35,36.12N</exif:GPSLatitude></x:xmpmeta><?xpacket end=\"w\"?>")
XMP = b"\x21\xff\x0bXMP DataXMP" + XMP_PACKET + XMP_MAGIC_TRAILER
PLAIN_TEXT = b"\x21\x01\x0c" + b"\x00" * 12 + b"\x05hello\x00"

ANIMATED_DIRTY = (HEADER + SCREEN_2x1 + PALETTE + LOOP + COMMENT + XMP
                  + gce(10) + frame_2x1() + PLAIN_TEXT
                  + gce(20) + frame_2x1(PALETTE) + COMMENT + TRAILER + b"trailing secrets")
ANIMATED_CLEAN = (HEADER + SCREEN_2x1 + PALETTE + LOOP
                  + gce(10) + frame_2x1()
                  + gce(20) + frame_2x1(PALETTE) + TRAILER)


def test_minimal_single_frame_is_unchanged():
    assert gif.sanitize(MINIMAL) == MINIMAL


def test_gif87a_is_accepted():
    old = b"GIF87a" + MINIMAL[6:]
    assert gif.sanitize(old) == old


def test_animation_keeps_frames_loop_and_delays_but_drops_metadata():
    clean = gif.sanitize(ANIMATED_DIRTY)
    assert clean == ANIMATED_CLEAN
    for secret in (b"shot at home", b"XMP", b"GPSLatitude", b"hello", b"trailing secrets"):
        assert secret not in clean


def test_sanitize_is_idempotent():
    once = gif.sanitize(ANIMATED_DIRTY)
    assert gif.sanitize(once) == once


def test_loop_extension_is_reduced_to_its_loop_count():
    # Extra sub-blocks after the loop count could carry anything: only the loop count is kept.
    padded_loop = b"\x21\xff\x0bNETSCAPE2.0\x03\x01\x05\x00\x06secret\x00"
    dirty = HEADER + SCREEN_1x1 + PALETTE + padded_loop + FRAME_1x1 + TRAILER
    clean = gif.sanitize(dirty)
    assert clean == HEADER + SCREEN_1x1 + PALETTE + b"\x21\xff\x0bNETSCAPE2.0\x03\x01\x05\x00\x00" + FRAME_1x1 + TRAILER


def test_looping_extension_without_a_loop_count_is_dropped():
    odd = b"\x21\xff\x0bANIMEXTS1.0\x05abcde\x00"
    assert gif.sanitize(HEADER + SCREEN_1x1 + PALETTE + odd + FRAME_1x1 + TRAILER) == MINIMAL


def test_only_the_first_loop_extension_is_kept():
    dirty = HEADER + SCREEN_1x1 + PALETTE + LOOP + LOOP + FRAME_1x1 + TRAILER
    assert gif.sanitize(dirty) == HEADER + SCREEN_1x1 + PALETTE + LOOP + FRAME_1x1 + TRAILER


@pytest.mark.parametrize("data", [
    pytest.param(ANIMATED_DIRTY[:len(HEADER + SCREEN_2x1 + PALETTE + LOOP) + 20], id="truncated in an extension"),
    pytest.param(MINIMAL[:-3], id="truncated in image data"),
    pytest.param(MINIMAL[:-1], id="no trailer"),
    pytest.param(b"GIF89a", id="header only"),
    pytest.param(b"GIF90a" + MINIMAL[6:], id="unknown version"),
    pytest.param(HEADER + b"\x00\x00\x01\x00\x80\x00\x00" + PALETTE + FRAME_1x1 + TRAILER, id="zero width"),
    pytest.param(HEADER + SCREEN_1x1 + PALETTE + TRAILER, id="no image"),
    pytest.param(HEADER + SCREEN_1x1 + PALETTE + b"\x00" + FRAME_1x1 + TRAILER, id="unknown block"),
    pytest.param(HEADER + SCREEN_1x1 + PALETTE + b"\x21\xf9\x03\x00\x00\x00\x00" + FRAME_1x1 + TRAILER,
                 id="bad graphic control size"),
    pytest.param(HEADER + SCREEN_1x1 + PALETTE + FRAME_1x1[:10] + b"\x0c" + FRAME_1x1[11:] + TRAILER,
                 id="bad LZW code size"),
])
def test_malformed_gifs_are_rejected(data):
    with pytest.raises(gif.GifError):
        gif.sanitize(data)


def test_gif_error_is_a_value_error():
    assert issubclass(gif.GifError, ValueError)
