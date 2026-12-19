"""capsules feature: GIF sanitizer (pure Python, no HTTP, no SQL).

Animated GIFs are stored as uploaded (re-encoding would freeze or bloat them),
but a GIF can carry metadata in extension blocks: comments (0xFE), plain text
(0x01) and application extensions such as XMP ("XMP DataXMP"). sanitize() walks
the block structure and rebuilds the file from an allow-list:

- header, logical screen descriptor and global color table;
- Graphic Control Extensions (0xF9: frame delay, disposal, transparency);
- the looping application extension (NETSCAPE2.0 / ANIMEXTS1.0), re-emitted as
  its bare 3-byte loop-count sub-block;
- image descriptors, local color tables and the LZW image data sub-blocks;
- the trailer. Anything after the trailer is dropped.

Every other block is dropped. A file that does not follow the GIF89a block
structure raises ValueError. The LZW data itself is copied, not decoded.
"""
from typing import List, Optional

HEADERS = (b"GIF87a", b"GIF89a")
LOOP_APPS = (b"NETSCAPE2.0", b"ANIMEXTS1.0")

EXTENSION = 0x21
IMAGE = 0x2C
TRAILER = 0x3B
GRAPHIC_CONTROL = 0xF9
APPLICATION = 0xFF


class GifError(ValueError):
    """The bytes are not a well-formed GIF."""


class _Reader:
    def __init__(self, data: bytes):
        self.data = data
        self.pos = 0

    def take(self, n: int) -> bytes:
        end = self.pos + n
        if end > len(self.data):
            raise GifError("truncated GIF")
        chunk = self.data[self.pos:end]
        self.pos = end
        return chunk

    def byte(self) -> int:
        return self.take(1)[0]

    def sub_blocks(self) -> List[bytes]:
        """Read data sub-blocks up to and including the 0x00 terminator."""
        blocks = []
        while True:
            size = self.byte()
            if size == 0:
                return blocks
            blocks.append(self.take(size))


def _color_table_size(packed: int) -> int:
    """Bytes of the color table announced by a packed field (0 if there is none)."""
    if not packed & 0x80:
        return 0
    return 3 * (2 << (packed & 0x07))


def _join_sub_blocks(blocks: List[bytes]) -> bytes:
    return b"".join(bytes([len(b)]) + b for b in blocks) + b"\x00"


def sanitize(data: bytes) -> bytes:
    """Return `data` rebuilt with only the allowed blocks. Raises GifError (a ValueError)."""
    r = _Reader(data)
    header = r.take(6)
    if header not in HEADERS:
        raise GifError("not a GIF")
    screen = r.take(7)
    width = screen[0] | screen[1] << 8
    height = screen[2] | screen[3] << 8
    if width == 0 or height == 0:
        raise GifError("GIF has no size")
    out: List[bytes] = [header, screen, r.take(_color_table_size(screen[4]))]

    images = 0
    looped = False
    while True:
        introducer = r.byte()
        if introducer == TRAILER:
            break
        if introducer == IMAGE:
            descriptor = r.take(9)
            if (descriptor[4] | descriptor[5] << 8) == 0 or (descriptor[6] | descriptor[7] << 8) == 0:
                raise GifError("GIF frame has no size")
            table = r.take(_color_table_size(descriptor[8]))
            min_code_size = r.byte()
            if not 1 <= min_code_size <= 11:
                raise GifError("bad LZW code size")
            pixels = r.sub_blocks()
            out += [bytes([IMAGE]), descriptor, table, bytes([min_code_size]), _join_sub_blocks(pixels)]
            images += 1
        elif introducer == EXTENSION:
            block = _extension(r, looped)
            looped = looped or block[1:2] == bytes([APPLICATION])
            out.append(block)
        else:
            raise GifError("unknown GIF block")
    if images == 0:
        raise GifError("GIF has no image")
    out.append(bytes([TRAILER]))
    return b"".join(out)


def _extension(r: _Reader, looped: bool) -> bytes:
    """Read one extension block (after 0x21); return its sanitized bytes, or b"" to drop it."""
    label = r.byte()
    blocks = r.sub_blocks()
    if label == GRAPHIC_CONTROL:
        if len(blocks) != 1 or len(blocks[0]) != 4:
            raise GifError("bad graphic control extension")
        return bytes([EXTENSION, GRAPHIC_CONTROL]) + _join_sub_blocks(blocks)
    if label == APPLICATION and blocks and blocks[0] in LOOP_APPS and not looped:
        loop = _loop_sub_block(blocks[1:])
        if loop is not None:
            return bytes([EXTENSION, APPLICATION]) + _join_sub_blocks([blocks[0], loop])
    return b""  # comment, plain text, XMP and any other application extension


def _loop_sub_block(blocks: List[bytes]) -> Optional[bytes]:
    """The 3-byte loop sub-block (0x01, loop count LE) of a looping extension, or None."""
    for block in blocks:
        if len(block) == 3 and block[0] == 0x01:
            return block
    return None

