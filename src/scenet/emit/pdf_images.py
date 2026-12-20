"""A supplied picture as a PDF image, pixels unchanged.

The compiler only ever reads a picture's size (`scenet.images`); print has to carry the
picture itself. The rule is to change nothing: no colour conversion -- an RGB picture
stays RGB, which the printer's RIP converts, and the PDF writer tags it as sRGB --
and, wherever PDF can read the file's own data, the file's own bytes:

- a JPEG Acrobat and every RIP decode (baseline, extended or progressive, 8-bit) goes in
  whole, as `DCTDecode`;
- a PNG that is not interlaced and has no alpha goes in as its image data, `FlateDecode`
  with the PNG predictors PDF shares with it -- a palette as `/Indexed`, a transparent
  colour as a colour-key `/Mask`;
- anything else -- interlaced, alpha, a palette with transparency -- is decoded and its
  samples stored uncompressed, alpha as a soft mask beside them. Never re-deflated: zlib
  implementations differ from one platform to the next, and so would the bytes.

`gAMA`, `iCCP` and `sRGB` chunks, and a JPEG's own profile, are not carried over: an RGB
picture is read as sRGB, as a browser reads an untagged one. A grey picture stays
`DeviceGray`, printing on black alone, and a CMYK JPEG `DeviceCMYK`.
"""

import struct
import zlib
from dataclasses import dataclass
from itertools import accumulate

from scenet.errors import RenderError

#: The PNG signature, and the colour types by their number.
SIGNATURE = bytes.fromhex("89504e470d0a1a0a")
GREY, RGB, PALETTE, GREY_ALPHA, RGBA = 0, 2, 3, 4, 6
CHANNELS = {GREY: 1, RGB: 3, PALETTE: 1, GREY_ALPHA: 2, RGBA: 4}
#: The bit depths PNG defines for each colour type; no other pair is a PNG.
DEPTHS = {
    GREY: frozenset({1, 2, 4, 8, 16}),
    RGB: frozenset({8, 16}),
    PALETTE: frozenset({1, 2, 4, 8}),
    GREY_ALPHA: frozenset({8, 16}),
    RGBA: frozenset({8, 16}),
}

#: JPEG start-of-frame markers PDF readers decode: baseline, extended and progressive.
READABLE_FRAMES = {0xC0, 0xC1, 0xC2}
#: Every start-of-frame marker, readable or not.
FRAMES = frozenset(range(0xC0, 0xD0)) - {0xC4, 0xC8, 0xCC}
STANDALONE = frozenset({0x01, *range(0xD0, 0xD8)})
SPACES = {1: "/DeviceGray", 3: "/DeviceRGB", 4: "/DeviceCMYK"}

#: Adam7's passes: where each starts in an 8 x 8 block, and its step, as (x, y, dx, dy).
ADAM7 = (
    (0, 0, 8, 8),
    (4, 0, 8, 8),
    (0, 4, 4, 8),
    (2, 0, 4, 4),
    (0, 2, 2, 4),
    (1, 0, 2, 2),
    (0, 1, 1, 2),
)


@dataclass(frozen=True, slots=True)
class Embedded:
    """A picture ready to be written as an image XObject.

    Attributes:
        dictionary: The stream dictionary's entries, without `/Length`.
        data: The stream's bytes.
        mask: The soft mask -- alpha -- as entries and bytes, if the picture has one.
    """

    dictionary: str
    data: bytes
    mask: tuple[str, bytes] | None = None


def embed(data: bytes, media_type: str, name: str) -> Embedded:
    """A supplied picture's bytes as a PDF image.

    Args:
        data: The file.
        media_type: `image/png` or `image/jpeg`, as Panel Core records it.
        name: The path the document wrote, for an error message.

    Raises:
        RenderError: A JPEG no PDF reader decodes, or a file whose data is cut short.
    """
    if media_type == "image/jpeg":
        return _jpeg(data, name)
    return _png(data, name)


def _jpeg(data: bytes, name: str) -> Embedded:
    offset = 2
    adobe = False
    while offset + 4 <= len(data):
        if data[offset] != 0xFF:
            break
        marker = data[offset + 1]
        if marker in STANDALONE or marker == 0xFF:
            offset += 1 if marker == 0xFF else 2
            continue
        (length,) = struct.unpack(">H", data[offset + 2 : offset + 4])
        body = data[offset + 4 : offset + 2 + length]
        if marker == 0xEE and body.startswith(b"Adobe"):
            adobe = True
        if marker in FRAMES:
            if marker not in READABLE_FRAMES or (body and body[0] != 8):
                raise RenderError(
                    f"{name} is a JPEG print cannot carry: only baseline, extended and "
                    "progressive 8-bit JPEGs are read by every PDF reader"
                )
            if len(body) < 6 or len(body) < 6 + 3 * body[5]:
                raise RenderError(f"{name} is a JPEG whose frame header is cut short")
            height, width = struct.unpack(">HH", body[1:5])
            components = body[5]
            space = SPACES.get(components)
            if space is None:
                raise RenderError(f"{name} is a JPEG with {components} colour components")
            decode = " /Decode [1 0 1 0 1 0 1 0]" if components == 4 and adobe else ""
            return Embedded(
                f"/Type /XObject /Subtype /Image /Width {width} /Height {height} "
                f"/ColorSpace {space} /BitsPerComponent 8 /Filter /DCTDecode{decode}",
                data,
            )
        offset += 2 + length
    raise RenderError(f"{name} is a JPEG whose data ends before its frame")


@dataclass(frozen=True, slots=True)
class _Png:
    width: int
    height: int
    depth: int
    kind: int
    interlaced: bool
    palette: bytes
    transparency: bytes | None
    data: bytes


def _chunks(data: bytes, name: str) -> _Png:
    if not data.startswith(SIGNATURE):
        raise RenderError(f"{name} is not a PNG")
    offset = len(SIGNATURE)
    header: tuple[int, ...] | None = None
    palette = b""
    transparency: bytes | None = None
    image = bytearray()
    while offset + 8 <= len(data):
        length, kind = struct.unpack(">I4s", data[offset : offset + 8])
        body = data[offset + 8 : offset + 8 + length]
        if kind == b"IHDR":
            if len(body) < 13:
                raise RenderError(
                    f"{name} is a PNG whose header ends before it gives the picture's size"
                )
            header = struct.unpack(">IIBBBBB", body[:13])
        elif kind == b"PLTE":
            palette = body
        elif kind == b"tRNS":
            transparency = body
        elif kind == b"IDAT":
            image += body
        elif kind == b"IEND":
            break
        offset += 12 + length
    if header is None or not image:
        raise RenderError(f"{name} is a PNG with no image data in it")
    width, height, depth, colour, _, _, interlace = header
    if depth not in DEPTHS.get(colour, ()):
        raise RenderError(
            f"{name} is a PNG of colour type {colour} at {depth} bits, which PNG does not define"
        )
    return _Png(width, height, depth, colour, interlace == 1, palette, transparency, bytes(image))


def _png(data: bytes, name: str) -> Embedded:
    png = _chunks(data, name)
    if png.kind == PALETTE:
        if not png.palette:
            raise RenderError(f"{name} is a palette PNG with no palette")
        if len(png.palette) % 3:
            raise RenderError(
                f"{name} is a palette PNG whose PLTE chunk is {len(png.palette)} bytes, "
                "where each of its colours is 3 bytes"
            )
        if len(png.palette) > 3 * 256:
            raise RenderError(
                f"{name} is a palette PNG whose PLTE chunk holds {len(png.palette) // 3} "
                "colours, where PNG allows 256 at most"
            )
    alpha = png.kind in {GREY_ALPHA, RGBA} or (png.kind == PALETTE and png.transparency)
    if not png.interlaced and not alpha:
        return Embedded(_passed(png, name), png.data)
    return _decoded(png, name)


def _space(png: _Png) -> str:
    if png.kind == PALETTE:
        entries = len(png.palette) // 3
        return f"[/Indexed /DeviceRGB {entries - 1} <{png.palette.hex()}>]"
    return "/DeviceGray" if png.kind in {GREY, GREY_ALPHA} else "/DeviceRGB"


def _key(png: _Png, name: str, scale: int = 1) -> str:
    """A transparent colour, as the colour-key mask PDF shares with PNG's `tRNS`.

    PNG keeps a key in the low bits of two bytes, whatever the depth, and PDF reads a mask in
    the samples it is given: the bits the depth has, times `scale` where print widened them.
    """
    if png.transparency is None or png.kind == PALETTE:
        return ""
    if len(png.transparency) != 2 * CHANNELS[png.kind]:
        raise RenderError(
            f"{name} is a PNG whose tRNS chunk is {len(png.transparency)} bytes, where a "
            f"colour type {png.kind} picture has {2 * CHANNELS[png.kind]}"
        )
    values = struct.unpack(f">{len(png.transparency) // 2}H", png.transparency)
    keys = [(value & ((1 << png.depth) - 1)) * scale for value in values]
    return f" /Mask [{' '.join(f'{key} {key}' for key in keys)}]"


def _passed(png: _Png, name: str) -> str:
    colours = CHANNELS[png.kind]
    return (
        f"/Type /XObject /Subtype /Image /Width {png.width} /Height {png.height} "
        f"/ColorSpace {_space(png)} /BitsPerComponent {png.depth}{_key(png, name)} "
        f"/Filter /FlateDecode /DecodeParms << /Predictor 15 /Colors {colours} "
        f"/BitsPerComponent {png.depth} /Columns {png.width} >>"
    )


def _decoded(png: _Png, name: str) -> Embedded:
    """Decode a PNG, then store its samples uncompressed, alpha apart.

    Whole rows at a time, as bytes: a picture of millions of samples is a few dozen slices
    and table lookups, not millions of trips through the interpreter.
    """
    raw = _inflated(png, name)
    channels = CHANNELS[png.kind]
    if png.interlaced:
        grid = _deinterlaced(raw, png, channels)
    else:
        stride = _stride(png.width, channels, png.depth)
        grid = _unpacked(
            _unfiltered(raw, png.width, png.height, channels, png.depth),
            png.height,
            stride,
            png.width * channels,
            png.depth,
        )
    if png.kind == PALETTE:
        return _expanded(png, grid)
    depth = png.depth if png.depth in {8, 16} else 8
    scale = 255 // ((1 << png.depth) - 1) if png.depth < 8 else 1
    if scale > 1:
        widen = bytes(value * scale for value in range(1 << png.depth))
        grid = grid.translate(widen.ljust(256, b"\0"))
    colour = channels - 1 if png.kind in {GREY_ALPHA, RGBA} else channels
    entries = (
        f"/Type /XObject /Subtype /Image /Width {png.width} /Height {png.height} "
        f"/ColorSpace {_space(png)} /BitsPerComponent {depth}"
    )
    if colour == channels:
        return Embedded(entries + _key(png, name, scale), grid)
    width = depth // 8
    colour_bytes = bytearray(len(grid) // channels * colour)
    for lane in range(colour * width):
        colour_bytes[lane :: colour * width] = grid[lane :: channels * width]
    alpha_bytes = bytearray(len(grid) // channels)
    for lane in range(width):
        alpha_bytes[lane::width] = grid[colour * width + lane :: channels * width]
    return Embedded(entries, bytes(colour_bytes), _mask(png, depth, bytes(alpha_bytes)))


def _inflated(png: _Png, name: str) -> bytes:
    """The image data inflated, to exactly the size its header gives, or refused.

    Never inflated further than that, and one byte: a few kilobytes of zeros can inflate to
    gigabytes, and its header says how many bytes a picture of its size holds.
    """
    size = _data_size(png)
    inflater = zlib.decompressobj()
    try:
        raw = inflater.decompress(png.data, size + 1)
    except OverflowError as exc:
        raise RenderError(
            f"{name} is a PNG whose {png.width} by {png.height} pixels are more than print can read"
        ) from exc
    except zlib.error as exc:
        raise RenderError(f"{name} is a PNG whose image data cannot be read: {exc}") from exc
    if len(raw) > size:
        raise _mismatch(png, name, "inflates past")
    if len(raw) < size:
        raise _mismatch(png, name, "falls short of")
    return raw


def _mismatch(png: _Png, name: str, said: str) -> RenderError:
    return RenderError(
        f"{name} is a PNG whose image data {said} the {png.width} by {png.height} pixels its "
        "header gives"
    )


def _data_size(png: _Png) -> int:
    """How many bytes a PNG's image data inflates to.

    Each row is its filter byte and its samples, for the whole picture or, interlaced, for
    each of Adam7's passes.
    """
    channels = CHANNELS[png.kind]
    if not png.interlaced:
        return png.height * (1 + (png.width * channels * png.depth + 7) // 8)
    size = 0
    for x0, y0, dx, dy in ADAM7:
        # Nought for a pass that starts past the picture's edge: `x0` is less than `dx`.
        across = (png.width - x0 + dx - 1) // dx
        down = (png.height - y0 + dy - 1) // dy
        if across and down:
            size += down * (1 + (across * channels * png.depth + 7) // 8)
    return size


def _expanded(png: _Png, indices: bytes) -> Embedded:
    """A palette picture with transparency, as RGB beside its alpha."""
    known = len(png.palette) // 3
    colour = bytearray(len(indices) * 3)
    for lane in range(3):
        table = bytes(png.palette[min(index, known - 1) * 3 + lane] for index in range(256))
        colour[lane::3] = indices.translate(table)
    entries = (
        f"/Type /XObject /Subtype /Image /Width {png.width} /Height {png.height} "
        "/ColorSpace /DeviceRGB /BitsPerComponent 8"
    )
    if png.transparency is None:
        return Embedded(entries, bytes(colour))
    transparency = png.transparency
    alpha = bytes(transparency[index] if index < len(transparency) else 255 for index in range(256))
    return Embedded(entries, bytes(colour), _mask(png, 8, indices.translate(alpha)))


def _mask(png: _Png, depth: int, alpha: bytes) -> tuple[str, bytes]:
    return (
        f"/Type /XObject /Subtype /Image /Width {png.width} /Height {png.height} "
        f"/ColorSpace /DeviceGray /BitsPerComponent {depth}",
        alpha,
    )


def _stride(width: int, channels: int, depth: int) -> int:
    """How many bytes a row of samples takes, rounded up to a whole byte."""
    return (width * channels * depth + 7) // 8


def _unpacked(data: bytes, rows: int, stride: int, count: int, depth: int) -> bytes:
    """Rows of packed samples as one byte for each below 8 bits, the padding dropped.

    Eight and sixteen bits are whole bytes already, and come back as they are.
    """
    if depth >= 8:
        return data
    per_byte = 8 // depth
    mask = (1 << depth) - 1
    wide = bytearray(len(data) * per_byte)
    for slot in range(per_byte):
        shift = 8 - depth * (slot + 1)
        wide[slot::per_byte] = data.translate(bytes((byte >> shift) & mask for byte in range(256)))
    if count == stride * per_byte:
        return bytes(wide)
    padded = stride * per_byte
    return b"".join(wide[row * padded : row * padded + count] for row in range(rows))


_KEEP_A_BYTE = (255).__and__


def _unfiltered(raw: bytes, width: int, height: int, channels: int, depth: int) -> bytes:
    """Undo PNG's per-row filters: every row's bytes, as they were before filtering, joined."""
    stride = _stride(width, channels, depth)
    distance = max(1, channels * depth // 8)
    # Filter 2 adds two rows byte by byte, as one big integer: a mask of each byte's top bit,
    # and one of the seven below it, keep each sum from carrying into the next byte.
    top = int.from_bytes(b"\x80" * stride, "big")
    rest = int.from_bytes(b"\x7f" * stride, "big")
    out = bytearray(height * stride)
    previous = bytes(stride)
    offset = 0
    for row in range(height):
        kind = raw[offset]
        line = bytearray(raw[offset + 1 : offset + 1 + stride])
        offset += 1 + stride
        if kind == 1:
            for lane in range(min(distance, stride)):
                line[lane::distance] = bytes(map(_KEEP_A_BYTE, accumulate(line[lane::distance])))
        elif kind == 2:
            this, above = int.from_bytes(line, "big"), int.from_bytes(previous, "big")
            added = ((this & rest) + (above & rest)) ^ ((this ^ above) & top)
            line = bytearray(added.to_bytes(stride, "big"))
        elif kind == 3:
            for lane in range(min(distance, stride)):
                left = 0
                for index in range(lane, stride, distance):
                    left = (line[index] + ((left + previous[index]) >> 1)) & 0xFF
                    line[index] = left
        elif kind == 4:
            for lane in range(min(distance, stride)):
                left = corner = 0
                for index in range(lane, stride, distance):
                    up = previous[index]
                    left = (line[index] + _paeth(left, up, corner)) & 0xFF
                    line[index] = left
                    corner = up
        previous = bytes(line)
        out[row * stride : (row + 1) * stride] = previous
    return bytes(out)


def _paeth(left: int, up: int, corner: int) -> int:
    estimate = left + up - corner
    to_left, to_up, to_corner = abs(estimate - left), abs(estimate - up), abs(estimate - corner)
    if to_left <= to_up and to_left <= to_corner:
        return left
    return up if to_up <= to_corner else corner


def _deinterlaced(raw: bytes, png: _Png, channels: int) -> bytes:
    """Undo Adam7: the seven passes, each unfiltered, put back where their pixels belong.

    Returned as the picture's rows, a byte for each sample below 16 bits and two for each at
    16, as a plain PNG's are once unpacked.
    """
    width, height, depth = png.width, png.height, png.depth
    unit = channels * max(depth // 8, 1)
    grid = bytearray(width * height * unit)
    offset = 0
    for x0, y0, dx, dy in ADAM7:
        across = (width - x0 + dx - 1) // dx if width > x0 else 0
        down = (height - y0 + dy - 1) // dy if height > y0 else 0
        if not across or not down:
            continue
        stride = _stride(across, channels, depth)
        size = down * (1 + stride)
        rows = _unpacked(
            _unfiltered(raw[offset : offset + size], across, down, channels, depth),
            down,
            stride,
            across * channels,
            depth,
        )
        offset += size
        row_bytes = across * unit
        for row in range(down):
            start = (y0 + row * dy) * width * unit
            line = rows[row * row_bytes : (row + 1) * row_bytes]
            for lane in range(unit):
                grid[start + x0 * unit + lane : start + width * unit : dx * unit] = line[lane::unit]
    return bytes(grid)
