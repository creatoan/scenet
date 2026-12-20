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
- a PNG with alpha that is not interlaced is cut in two without being decoded: each row's
  filtered bytes go to a colour stream and an alpha stream, which PDF reads with the same
  predictors, the alpha as a soft mask beside the colour;
- anything else -- interlaced, or a palette with transparency -- is decoded and its samples
  stored uncompressed, alpha as a soft mask beside them.

Neither is re-deflated: zlib implementations differ from one platform to the next, and so
would the bytes. The streams of a picture that is cut in two are stored deflate blocks,
written here. A picture print has to inflate is refused from its header, before it is
inflated, past `INFLATED_BYTES`; and past `DECODED_BYTES` when it is one that
Python decodes a row at a time, counted as it will be decoded. A row filtered by anything
PNG does not define is refused.

`gAMA`, `iCCP` and `sRGB` chunks, and a JPEG's own profile, are not carried over: an RGB
picture is read as sRGB, as a browser reads an untagged one. A grey picture stays
`DeviceGray`, printing on black alone, and a CMYK JPEG `DeviceCMYK`.
"""

import struct
import zlib
from collections.abc import Iterator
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

#: The most a PNG's image data may inflate to, whatever print does with it: a page of A4 at
#: 600 dpi, RGBA at 8 bits a channel, is 133 MiB.
INFLATED_BYTES = 160 * 2**20
#: The most one that print decodes in Python -- interlaced, or a palette with transparency --
#: may come to once decoded, colour and alpha, with each row of it counted as `ROW_BYTES`: a
#: palette picture of one bit a pixel with transparency decodes to four bytes a pixel, so it
#: reaches this with data a thirty-second as large. Measured at the ceiling, a picture takes
#: from 0.7 to 2.0 s: a wide one of Paeth rows 1.0 s, and the slowest shape there is, one pixel
#: wide with RGBA at 16 bits and Paeth rows, 1.2 million rows, 2.0 s.
DECODED_BYTES = 16 * 2**20
#: What a row of a picture print decodes weighs against `DECODED_BYTES`, in bytes. A row is
#: Python steps whatever its width -- about 0.4 us for one pixel of grey, 1.6 us for one of
#: RGBA at 16 bits, whose filters loop over each of its eight lanes -- against 0.06 us for a
#: byte of Paeth in a wide row. Six bytes keeps the slowest narrow picture to about 2 s; at four
#: it was 2.3 s. Counted, never timed, in the tests.
ROW_BYTES = 6
#: The most a stored deflate block holds.
STORED_BLOCK = 0xFFFF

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
            if offset != len(SIGNATURE):
                raise RenderError(
                    f"{name} is a PNG with an IHDR chunk that is not its first chunk, "
                    "where PNG has one, first"
                )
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
    if not png.interlaced and png.kind in {GREY_ALPHA, RGBA}:
        return _split(png, name)
    raw = _inflated(png, name, splitting=False)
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


def _inflated(png: _Png, name: str, *, splitting: bool) -> bytes:
    """The image data inflated, to exactly the size its header gives, or refused.

    Never inflated further than that, and one byte: a few kilobytes of zeros can inflate to
    gigabytes, and its header says how many bytes a picture of its size holds. A header that
    says more than print inflates, or decodes, is refused before zlib is asked for anything.
    """
    size = _data_size(png)
    if size > INFLATED_BYTES:
        raise _too_big(png, name, "inflates to", size, INFLATED_BYTES)
    if not splitting:
        decoded = _decoded_size(png)
        if decoded > DECODED_BYTES:
            raise _too_big(png, name, "would decode to", decoded, DECODED_BYTES)
        rows = sum(rows for rows, _ in _layouts(png))
        if decoded + ROW_BYTES * rows > DECODED_BYTES:
            raise _too_many_rows(png, name, rows)
    inflater = zlib.decompressobj()
    try:
        raw = inflater.decompress(png.data, size + 1)
    except zlib.error as exc:
        raise RenderError(f"{name} is a PNG whose image data cannot be read: {exc}") from exc
    if len(raw) > size:
        raise _mismatch(png, name, "inflates past")
    if len(raw) < size:
        raise _mismatch(png, name, "falls short of")
    offset = 0
    for rows, stride in _layouts(png):
        # Each row's filter byte, from the first row of the pass to the last.
        end = offset + rows * (1 + stride)
        unknown = max(raw[offset : end : 1 + stride], default=0)
        if unknown > 4:
            raise RenderError(
                f"{name} is a PNG whose image data has a row filtered by {unknown}, "
                "where PNG defines filters 0 to 4"
            )
        offset = end
    return raw


def _too_big(png: _Png, name: str, said: str, size: int, ceiling: int) -> RenderError:
    verb = "inflates" if said == "inflates to" else "decodes"
    advice = "at fewer pixels" if said == "inflates to" else _advice(png)
    return RenderError(
        f"{name} is a PNG whose {png.width} by {png.height} pixels are more than print can "
        f"read: its image data {said} {-(-size // 2**20)} MiB, past the "
        f"{ceiling // 2**20} MiB print {verb}; save it {advice}"
    )


def _too_many_rows(png: _Png, name: str, rows: int) -> RenderError:
    return RenderError(
        f"{name} is a PNG whose {png.width} by {png.height} pixels are more than print can "
        f"read: its image data would take {rows} rows to decode, each counted as {ROW_BYTES} "
        f"bytes of the {DECODED_BYTES // 2**20} MiB print decodes; save it {_advice(png)}"
    )


def _advice(png: _Png) -> str:
    """How to save a picture print decodes so that it is not: another way to carry it.

    Not interlaced, it is carried as it is (or, with alpha, split); a palette with
    transparency is split as RGBA. Where that picture would itself be past what print
    inflates, only fewer pixels will do.
    """
    if _saved_size(png) > INFLATED_BYTES:
        return "at fewer pixels"
    ways = []
    if png.interlaced:
        ways.append("without interlacing")
    if png.kind == PALETTE and png.transparency is not None:
        ways.append("with an alpha channel instead of a palette")
    return ", ".join(ways) or "at fewer pixels"


def _saved_size(png: _Png) -> int:
    """What the picture's image data would inflate to, saved with alpha and not interlaced."""
    if png.kind == PALETTE and png.transparency is not None:
        return png.height * (1 + 4 * png.width)
    if png.kind in {GREY_ALPHA, RGBA}:
        return png.height * (1 + png.width * CHANNELS[png.kind] * png.depth // 8)
    return 0


def _mismatch(png: _Png, name: str, said: str) -> RenderError:
    return RenderError(
        f"{name} is a PNG whose image data {said} the {png.width} by {png.height} pixels its "
        "header gives"
    )


def _layouts(png: _Png) -> list[tuple[int, int]]:
    """The rows of a PNG's image data, and how many bytes each holds, one entry a pass.

    One for the whole picture or, interlaced, one for each of Adam7's passes that is not
    empty; a row is its filter byte and then this many bytes of samples.
    """
    channels = CHANNELS[png.kind]
    if not png.interlaced:
        return [(png.height, (png.width * channels * png.depth + 7) // 8)]
    layouts = []
    for x0, y0, dx, dy in ADAM7:
        # Nought for a pass that starts past the picture's edge: `x0` is less than `dx`.
        across = (png.width - x0 + dx - 1) // dx
        down = (png.height - y0 + dy - 1) // dy
        if across and down:
            layouts.append((down, (across * channels * png.depth + 7) // 8))
    return layouts


def _data_size(png: _Png) -> int:
    """How many bytes a PNG's image data inflates to."""
    return sum(rows * (1 + stride) for rows, stride in _layouts(png))


def _decoded_size(png: _Png) -> int:
    """How many bytes print holds for a PNG once decoded: its colour and its alpha.

    A palette becomes RGB, with a plane of alpha beside it when there is a `tRNS`; any other
    picture keeps its channels, a byte each below 16 bits and two at 16.
    """
    if png.kind == PALETTE:
        wide = 3 + (png.transparency is not None)
    else:
        wide = CHANNELS[png.kind] * (2 if png.depth == 16 else 1)
    return png.width * png.height * wide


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


def _mask(png: _Png, depth: int, alpha: bytes, filtered: str = "") -> tuple[str, bytes]:
    return (
        f"/Type /XObject /Subtype /Image /Width {png.width} /Height {png.height} "
        f"/ColorSpace /DeviceGray /BitsPerComponent {depth}{filtered}",
        alpha,
    )


def _split(png: _Png, name: str) -> Embedded:
    """A picture with alpha, not interlaced, as two streams of the file's own filtered rows.

    PNG filters each byte against the same channel of the pixel before and of the row above,
    so a row with some of its channels taken out is a filtered row of the picture without
    them: its filter byte stays, and PDF's predictors undo it. Nothing is unfiltered here.
    """
    raw = _inflated(png, name, splitting=True)
    width, height, depth = png.width, png.height, png.depth
    sample = depth // 8
    unit = CHANNELS[png.kind] * sample
    colour = unit - sample
    stride = width * unit
    colour_row, alpha_row = 1 + width * colour, 1 + width * sample
    colours = bytearray(height * colour_row)
    alphas = bytearray(height * alpha_row)
    colours[0::colour_row] = raw[0 :: 1 + stride]
    alphas[0::alpha_row] = raw[0 :: 1 + stride]
    for into, source in _lane_slices(width, height, unit, 0, colour):
        colours[into] = raw[source]
    for into, source in _lane_slices(width, height, unit, colour, sample):
        alphas[into] = raw[source]
    del raw
    entries = (
        f"/Type /XObject /Subtype /Image /Width {width} /Height {height} "
        f"/ColorSpace {_space(png)} /BitsPerComponent {depth}"
        f"{_predicted(width, colour // sample, depth)}"
    )
    picture = _stored(colours)
    del colours
    return Embedded(
        entries, picture, _mask(png, depth, _stored(alphas), _predicted(width, 1, depth))
    )


def _lane_slices(
    width: int, height: int, unit: int, first: int, count: int
) -> Iterator[tuple[slice, slice]]:
    """Where each of `count` bytes of a pixel, from byte `first` of its `unit`, goes and comes from.

    The picture's rows are `1 + width * unit` bytes with their filter byte, and the stream
    they are cut into has `1 + width * count`. One byte of every pixel of a row is a slice with
    a step; across the rows, one byte of a pixel of a column is one too. The shorter way is
    taken, so a picture one pixel wide and thirty million high is four slices, not
    a hundred and twenty million.
    """
    row_in, row_out = 1 + width * unit, 1 + width * count
    if height <= width:
        for row in range(height):
            for lane in range(count):
                into = row * row_out + 1 + lane
                source = row * row_in + 1 + first + lane
                yield (
                    slice(into, row * row_out + row_out, count),
                    slice(source, row * row_in + row_in, unit),
                )
    else:
        for column in range(width):
            for lane in range(count):
                yield (
                    slice(1 + column * count + lane, None, row_out),
                    slice(1 + column * unit + first + lane, None, row_in),
                )


def _predicted(width: int, colours: int, depth: int) -> str:
    return (
        " /Filter /FlateDecode /DecodeParms << /Predictor 15 "
        f"/Colors {colours} /BitsPerComponent {depth} /Columns {width} >>"
    )


def _stored(data: bytes | bytearray) -> bytes:
    """A zlib stream of `data` in stored blocks: the bytes themselves, framed.

    Written here, not by zlib, so that the same picture is the same bytes on every platform.
    """
    view = memoryview(data)
    parts: list[bytes | memoryview] = [b"\x78\x01"]
    for start in range(0, max(len(data), 1), STORED_BLOCK):
        block = view[start : start + STORED_BLOCK]
        final = start + STORED_BLOCK >= len(data)
        parts.append(struct.pack("<BHH", final, len(block), len(block) ^ 0xFFFF))
        parts.append(block)
    parts.append(struct.pack(">I", zlib.adler32(data)))
    return b"".join(parts)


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
