"""A picture to letter over, read from a file the document names.

`setting: {image: art/p01.png}` puts a picture drawn elsewhere behind the cast. The
solver never sees artwork, so what this module takes from the file is a fact about it,
not its content: **how many pixels across and how many down**, read from the header. The
compiler never decodes the pixels; only the print emitter carries them, unchanged, into a
PDF (`scenet.emit.pdf_images`).

A PNG's header also fixes how long its image data is once inflated, so a file cut short is
told from a whole one without decoding anything: the data is inflated a piece at a time,
counted, its rows' filter bytes looked at, and dropped (`png_data_fault`). Print carries
that data unread into a PDF, so it asks the same question, and what was found is
remembered for both. Only what is missing or cannot be undone is a fault: neither the zlib
check value (Adler-32) nor a chunk's CRC is compared, since a picture with every byte there
is drawn whatever they say.

A JPEG's header fixes no length, so only its end marker is looked for (`jpeg_data_fault`),
which a file cut short no longer has. Nothing of the picture is decoded: data lost or
damaged in a file that still ends with the marker is not caught.

Two formats, PNG and JPEG, because they are what SVG 2 requires every viewer to draw.
They are told apart by their first bytes, never by the file's name. Both headers take a
few lines to read, so no imaging library is involved: one would have to pass the licence
gate, and ship in the playground's Pyodide, to answer two questions.

One more fact is read, and refused rather than used: an **EXIF orientation** saying the
picture is to be shown turned. Renderers disagree on obeying it -- Chromium turns an SVG
`<image>` by it, gdk-pixbuf does not unless asked -- so a picture carrying one would be
upright in one viewer and on its side in the next. EXIF that cannot be read is ignored,
as every renderer ignores it.

Every failure -- the path, the file, the header, the orientation -- is rule
`image-file`, located where the image is named.
"""

import hashlib
import re
import struct
import threading
import zlib
from collections import OrderedDict
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Final, Literal

from scenet import limits
from scenet.errors import PanelSyntaxError
from scenet.limits import LIMIT_RULE, LIMITS, past
from scenet.paths import Folder, read_relative
from scenet.safe_yaml import echo_quoted

__all__ = ["IMAGE_RULE", "JPEG", "PNG", "MediaType", "SuppliedImage", "load_image", "measure"]

#: The rule every image fault is reported under.
IMAGE_RULE = "image-file"

#: The two media types, as a `data:` URI names them.
MediaType = Literal["image/png", "image/jpeg"]
PNG: Final = "image/png"
JPEG: Final = "image/jpeg"

_PNG_SIGNATURE = bytes.fromhex("89504e470d0a1a0a")
_JPEG_START = bytes.fromhex("ffd8")

#: JPEG's start-of-frame markers: C0 to CF, less the three in that range that are not --
#: a Huffman table (C4), a reserved extension (C8) and arithmetic-coding conditions (CC).
_FRAMES = frozenset(range(0xC0, 0xD0)) - {0xC4, 0xC8, 0xCC}

#: Markers that stand alone, with no length after them: TEM, and the restart markers.
_STANDALONE = frozenset({0x01, *range(0xD0, 0xD8)})

#: A marker that may end a picture or begin a segment: not a byte of 255 written in the data
#: (`FF 00`), not a restart marker, and the last of a run of fill bytes.
_NEXT_MARKER = re.compile(rb"\xff[^\x00\xd0-\xd7\xff]")
_END_OF_IMAGE: Final = 0xD9
#: Of the markers that pattern matches, those with no length after them: TEM and SOI.
_NO_LENGTH = frozenset({0x01, 0xD8})

#: EXIF's Orientation tag, and the one value that means "as stored".
_ORIENTATION = 0x0112
_UPRIGHT = 1

#: PNG's colour types by their number, the channels each has, and the bit depths it
#: defines for them; no other pair is a PNG.
GREY, RGB, PALETTE, GREY_ALPHA, RGBA = 0, 2, 3, 4, 6
CHANNELS = {GREY: 1, RGB: 3, PALETTE: 1, GREY_ALPHA: 2, RGBA: 4}
DEPTHS = {
    GREY: frozenset({1, 2, 4, 8, 16}),
    RGB: frozenset({8, 16}),
    PALETTE: frozenset({1, 2, 4, 8}),
    GREY_ALPHA: frozenset({8, 16}),
    RGBA: frozenset({8, 16}),
}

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

#: The most a PNG's image data is inflated, here or by print: a page of A4 at 600 dpi, RGBA
#: at 8 bits a channel, is 133 MiB. The data of a larger picture is checked this far; print
#: refuses one it would have to hold whole (`scenet.emit.pdf_images`).
INFLATED_BYTES = 160 * 2**20

#: How many pictures' verdicts are remembered, the longest unused forgotten first. A verdict
#: is a digest and at most a sentence, never the picture.
REMEMBERED_PICTURES = 64

#: How much compressed data is handed to zlib at a time, and how much it may hand back.
#: Zlib copies what it has not read of the first on every call, so it is kept short.
_FEED = 2**14
_PIECE = 2**16

#: The filter bytes PNG defines.
_FILTERS = bytes(range(5))

_checked: OrderedDict[tuple[str, int], str | None] = OrderedDict()
_checked_lock = threading.Lock()


class _UnmeasurableError(ValueError):
    """Why a file is not a picture whose size can be read, finishing "image file 'x' …"."""


@dataclass(frozen=True, slots=True)
class SuppliedImage:
    """A picture a document names, read.

    Attributes:
        href: The path exactly as the document wrote it. A linked SVG points at it by this,
            so it reaches the output as written and nothing else about the file's
            location does.
        media_type: `image/png` or `image/jpeg`, from the file's own first bytes.
        sha256: The digest of its bytes, which is what it is known by -- as a font is.
        width: Pixels across.
        height: Pixels down.
        data: The bytes, for a renderer asked to embed them.
    """

    href: str
    media_type: MediaType
    sha256: str
    width: int
    height: int
    data: bytes = field(repr=False)


def load_image(declared: str, base: Folder | None, *, loc: tuple[str | int, ...]) -> SuppliedImage:
    """Read the picture a document names, and how big it is.

    Args:
        declared: The path as the document wrote it.
        base: The document's folder, the files sent with it, or `None` for text with
            neither.
        loc: Where in the document it was named, for the finding.

    Returns:
        The picture, with its size.

    Raises:
        PanelSyntaxError: Rule `image-file`, naming the path as written.

    Example:
        >>> from scenet.images import load_image
        >>> photo = bytes.fromhex("ffd8 ffc0000b080bb80fa001011100 ffd9")
        >>> image = load_image("art/photo.jpg", {"art/photo.jpg": photo}, loc=())
        >>> image.media_type, image.width, image.height
        ('image/jpeg', 4000, 3000)
    """
    data = read_relative(
        declared, base, what="image", rule=IMAGE_RULE, loc=loc, limit=limits.IMAGE_BYTES
    )
    try:
        media_type, width, height = measure(data)
    except _UnmeasurableError as exc:
        raise PanelSyntaxError(
            f"image file {echo_quoted(declared)} {exc}", rule=IMAGE_RULE, loc=loc
        ) from exc
    if width * height > LIMITS.image_pixels:
        raise PanelSyntaxError(
            f"image file {echo_quoted(declared)} is {width} by {height}: "
            f"{past('image_pixels', width * height, LIMITS.image_pixels)}",
            rule=LIMIT_RULE,
            loc=loc,
        )
    sha256 = hashlib.sha256(data).hexdigest()
    if media_type == PNG:
        fault = png_data_fault(data, sha256, ceiling=INFLATED_BYTES)
    else:
        fault = jpeg_data_fault(data, sha256)
    if fault is not None:
        raise PanelSyntaxError(
            f"image file {echo_quoted(declared)} {fault}", rule=IMAGE_RULE, loc=loc
        )
    return SuppliedImage(
        href=declared,
        media_type=media_type,
        sha256=sha256,
        width=width,
        height=height,
        data=data,
    )


def measure(data: bytes) -> tuple[MediaType, int, int]:
    """A picture's media type and size in pixels, from its header.

    Args:
        data: The file's bytes.

    Returns:
        `(media_type, width, height)`.

    Raises:
        ValueError: The bytes are not a PNG or JPEG whose size its header gives, or the
            picture is turned by its EXIF orientation. The message finishes a sentence
            that begins with the file's name.

    Example:
        >>> from scenet.images import measure
        >>> measure(bytes.fromhex("ffd8 ffc0000b080bb80fa001011100 ffd9"))
        ('image/jpeg', 4000, 3000)
    """
    if data.startswith(_PNG_SIGNATURE):
        return (PNG, *_png(data))
    if data.startswith(_JPEG_START):
        return (JPEG, *_jpeg(data))
    raise _UnmeasurableError(
        "is not a PNG or JPEG file, the two raster formats every SVG renderer must draw"
    )


def _png(data: bytes) -> tuple[int, int]:
    """Width and height from the IHDR chunk, which the PNG specification puts first."""
    if len(data) < 24 or data[12:16] != b"IHDR":
        raise _UnmeasurableError("is a PNG whose header ends before it gives the picture's size")
    exif = _png_chunks(data)
    width, height = struct.unpack(">II", data[16:24])
    _sized(width, height)
    _upright(exif)
    return width, height


def _png_chunks(data: bytes) -> bytes | None:
    """The eXIf chunk, which comes before the image data if there is one; the chunks walked once.

    The walk runs to the IEND, as print's does, and refuses a second IHDR on the way: print
    draws the picture at the size of the last it meets, so the size checked here is the size
    drawn only if there is no other.
    """
    exif = None
    in_front = True
    offset = 8
    while offset + 8 <= len(data):
        length, kind = struct.unpack(">I4s", data[offset : offset + 8])
        if kind == b"IHDR" and offset != 8:
            raise _UnmeasurableError(
                "is a PNG with an IHDR chunk that is not its first chunk, where PNG has one, first"
            )
        if kind == b"IEND":
            break
        if kind == b"IDAT":
            in_front = False
        elif kind == b"eXIf" and in_front and exif is None:
            exif = data[offset + 8 : offset + 8 + length]
        offset += 12 + length
    return exif


def jpeg_data_fault(data: bytes, sha256: str) -> str | None:
    """What shows that a JPEG's data is not all there: no end marker after it.

    The segments are stepped over by their lengths, so the same two bytes inside one, as an
    EXIF thumbnail has them, are not the end. Nothing is decoded, and what comes after the
    end is not looked at. The answer is remembered as `png_data_fault`'s is, so a picture
    many panels are drawn over, and then printed, is looked through once.

    Args:
        data: The file's bytes, from its start marker.
        sha256: The digest of those bytes.

    Returns:
        What is wrong, to follow the file's name, or `None`.

    Example:
        >>> from hashlib import sha256
        >>> from scenet.images import jpeg_data_fault
        >>> whole, cut = bytes.fromhex("ffd8 ffd9"), bytes.fromhex("ffd8 ffda0002 12ff0034")
        >>> jpeg_data_fault(whole, sha256(whole).hexdigest()) is None
        True
        >>> jpeg_data_fault(cut, sha256(cut).hexdigest())[:35]
        'is a JPEG with no end marker after '
    """
    return _remembered((sha256, 0), lambda: _look_for_the_end(data))


def _look_for_the_end(data: bytes) -> str | None:
    """Step over a JPEG's segments to its end marker."""
    offset = 2
    while marker := _NEXT_MARKER.search(data, offset):
        code = marker[0][1]
        if code == _END_OF_IMAGE:
            return None
        offset = marker.end()
        if code not in _NO_LENGTH:
            offset += int.from_bytes(data[offset : offset + 2])
    return (
        "is a JPEG with no end marker after its data, as a file cut short has none "
        "(the marker is all that is looked for: the picture is not decoded); "
        "save it again, or copy it again if it was cut"
    )


def png_data_fault(data: bytes, sha256: str, *, ceiling: int) -> str | None:
    """What is wrong with a PNG's image data, or `None` when it is all there.

    The answer is remembered by the file's digest, for `REMEMBERED_PICTURES` pictures, so a
    picture many panels are drawn over, and then printed, is inflated once.

    Args:
        data: The file, a PNG whose IHDR is its first chunk and its only one.
        sha256: The digest of those bytes.
        ceiling: The most to inflate; data past it is not looked at.

    Returns:
        The end of a sentence that begins with the file's name, or `None`. Data longer than
        the picture needs is no fault: a reader stops at the last row.

    Example:
        >>> from scenet.images import png_data_fault
        >>> header = bytes.fromhex("0000000d 49484452 00000002 00000002 08000000 00 00000000")
        >>> png_data_fault(bytes.fromhex("89504e470d0a1a0a") + header, "any", ceiling=100)
        'is a PNG with no image data in it'
    """
    return _remembered((sha256, ceiling), lambda: _read_image_data(data, ceiling))


def _remembered(key: tuple[str, int], find: Callable[[], str | None]) -> str | None:
    """What `find` says of a picture, asked once for a digest and a ceiling."""
    with _checked_lock:
        if key in _checked:
            _checked.move_to_end(key)
            return _checked[key]
    fault = find()
    with _checked_lock:
        _checked[key] = fault
        while len(_checked) > REMEMBERED_PICTURES:
            _checked.popitem(last=False)
    return fault


def png_passes(
    width: int, height: int, depth: int, kind: int, *, interlaced: bool
) -> list[tuple[int, int]]:
    """The rows of a PNG's image data, and how many bytes each holds, one entry a pass.

    One for the whole picture or, interlaced, one for each of Adam7's passes that is not
    empty; a row is its filter byte and then this many bytes of samples.
    """
    channels = CHANNELS[kind]
    if not interlaced:
        return [(height, (width * channels * depth + 7) // 8)]
    passes = []
    for x0, y0, dx, dy in ADAM7:
        # Nought for a pass that starts past the picture's edge: `x0` is less than `dx`.
        across = (width - x0 + dx - 1) // dx
        down = (height - y0 + dy - 1) // dy
        if across and down:
            passes.append((down, (across * channels * depth + 7) // 8))
    return passes


def data_undefined_pair(kind: int, depth: int) -> str:
    """A colour type and bit depth PNG does not define, as the end of a sentence."""
    return f"is a PNG of colour type {kind} at {depth} bits, which PNG does not define"


def data_mismatch(said: str, width: int, height: int) -> str:
    """Image data of the wrong length, as the end of a sentence; `said` is which way."""
    return f"is a PNG whose image data {said} the {width} by {height} pixels its header gives"


def data_unreadable(exc: zlib.error) -> str:
    """Image data zlib cannot read, as the end of a sentence."""
    return f"is a PNG whose image data cannot be read: {exc}"


def data_filtered_by(unknown: int) -> str:
    """A row filtered by something PNG does not define, as the end of a sentence."""
    return (
        f"is a PNG whose image data has a row filtered by {unknown}, "
        "where PNG defines filters 0 to 4"
    )


def check_zlib_header(header: bytes | bytearray) -> None:
    """Refuse a zlib stream that does not start as PNG's must.

    The two bytes are read here so that the deflate data after them can be inflated on its
    own, which leaves the check value at the end unread. Zlib compares it in the same call
    that gives the last byte, and would refuse a picture that nothing is missing from.

    Args:
        header: The first bytes of the stream; fewer than two say nothing yet.

    Raises:
        zlib.error: Not deflate, a window past 32 KiB, a preset dictionary, or check bits
            that do not agree.
    """
    if len(header) < 2:
        return
    method, flags = header[0], header[1]
    if method & 0x0F != 8 or method >> 4 > 7 or (method << 8 | flags) % 31 or flags & 0x20:
        raise zlib.error("its zlib header is not one PNG allows")


def _header_fault(data: bytes) -> str | None:
    """What is wrong with a PNG before any of its image data is inflated."""
    if len(data) < 29 or struct.unpack(">I", data[8:12])[0] < 13:
        return "is a PNG whose header ends before it gives the picture's size"
    if next(_image_data(data), None) is None:
        return "is a PNG with no image data in it"
    depth, kind = data[24], data[25]
    return None if depth in DEPTHS.get(kind, ()) else data_undefined_pair(kind, depth)


def _read_image_data(data: bytes, ceiling: int) -> str | None:
    """Inflate a PNG's image data a piece at a time, count it, and drop it."""
    fault = _header_fault(data)
    if fault is not None:
        return fault
    width, height, depth, kind, _, _, interlace = struct.unpack(">IIBBBBB", data[16:29])
    if not width or not height:
        return None
    #: Each pass as where it starts in the inflated data, its rows, and a row's length.
    passes: list[tuple[int, int, int]] = []
    size = 0
    for rows, stride in png_passes(width, height, depth, kind, interlaced=interlace == 1):
        passes.append((size, rows, 1 + stride))
        size += rows * (1 + stride)
    wanted = min(size, ceiling)
    count = unknown = 0
    first_bad: int | None = None
    try:
        for piece in _inflated_pieces(_image_data(data), wanted):
            for number, (start, rows, row) in enumerate(passes):
                # The first row of this pass that starts in this piece, and where it ends.
                at = start + max(0, -(-(count - start) // row)) * row
                end = min(start + rows * row, count + len(piece))
                if at >= end or first_bad not in (None, number):
                    continue
                strange = piece[at - count : end - count : row].translate(None, _FILTERS)
                if strange:
                    largest = max(strange)
                    first_bad, unknown = number, max(unknown, largest)
            count += len(piece)
    except zlib.error as exc:
        return data_unreadable(exc)
    if count < wanted:
        return data_mismatch("falls short of", width, height)
    return data_filtered_by(unknown) if unknown else None


def png_inflated(data: bytes, stop: int) -> bytes:
    """A PNG's image data, inflated as far as `stop` bytes and no further.

    `png_data_fault` counts these same pieces: the chunks are fed to zlib in the same
    portions, and nothing past the one that gave the last byte asked for is looked at. So what
    it reads without a fault, this can hold.

    Args:
        data: The file, a PNG.
        stop: The most bytes to give; nought gives none.

    Returns:
        The inflated bytes, fewer than `stop` when the data holds fewer.

    Raises:
        zlib.error: The data cannot be read as far as that.

    Example:
        >>> import zlib
        >>> from scenet.images import png_inflated
        >>> stream = zlib.compress(b"abcdef")
        >>> chunk = len(stream).to_bytes(4) + b"IDAT" + stream + bytes(4)
        >>> png_inflated(bytes.fromhex("89504e470d0a1a0a") + chunk, 3)
        b'abc'
    """
    return b"".join(_inflated_pieces(_image_data(data), stop))


def _image_data(data: bytes) -> Iterator[memoryview]:
    """The bytes of each IDAT chunk before the IEND that has any, without copying them."""
    view = memoryview(data)
    offset = 8
    while offset + 8 <= len(data):
        length, kind = struct.unpack_from(">I4s", data, offset)
        if kind == b"IEND":
            return
        if kind == b"IDAT":
            body = view[offset + 8 : offset + 8 + length]
            if body:
                yield body
        offset += 12 + length


def _inflated_pieces(bodies: Iterator[memoryview], stop: int) -> Iterator[bytes]:
    """A zlib stream spread over `bodies`, inflated to `stop` bytes at most, in pieces."""
    inflater = zlib.decompressobj(-zlib.MAX_WBITS)
    header = bytearray()
    left = stop
    for feed in _feeds(bodies):
        pending: bytes | bytearray | memoryview = feed
        if len(header) < 2:
            taken = 2 - len(header)
            header += pending[:taken]
            pending = pending[taken:]
            check_zlib_header(header)
        while left:
            wanted = min(_PIECE, left)
            piece = inflater.decompress(pending, wanted)
            left -= len(piece)
            yield piece
            if inflater.eof:
                return
            pending = inflater.unconsumed_tail
            # A piece as long as was asked for may have more behind it, with no input.
            if not pending and len(piece) < wanted:
                break
        if not left:
            return


def _feeds(bodies: Iterator[memoryview]) -> Iterator[bytes | bytearray | memoryview]:
    """The same bytes, `_FEED` at most at a time, with short chunks run together.

    Each call to zlib costs about a microsecond whatever it is handed, and a file of
    128 MiB can hold ten million chunks of one byte.
    """
    held = bytearray()
    for body in bodies:
        if len(body) < _FEED:
            held += body
            if len(held) >= _FEED:
                yield held[:_FEED]
                del held[:_FEED]
            continue
        if held:
            yield held
            held = bytearray()
        for start in range(0, len(body), _FEED):
            yield body[start : start + _FEED]
    if held:
        yield held


def _jpeg(data: bytes) -> tuple[int, int]:
    """Width and height from the first start-of-frame segment.

    Segments are walked from the start: each marker but a few standalone ones carries
    its own length, and an APP1 segment before the frame may hold EXIF.
    """
    ended = "is a JPEG whose header ends before it gives the picture's size"
    offset = len(_JPEG_START)
    tiff: bytes | None = None
    while True:
        if offset >= len(data) or data[offset] != 0xFF:
            raise _UnmeasurableError(ended)
        # Any number of 0xFF fill bytes may come before a marker.
        while offset < len(data) and data[offset] == 0xFF:
            offset += 1
        if offset >= len(data):
            raise _UnmeasurableError(ended)
        marker = data[offset]
        offset += 1
        if marker in _STANDALONE:
            continue
        if offset + 2 > len(data):
            raise _UnmeasurableError(ended)
        (length,) = struct.unpack(">H", data[offset : offset + 2])
        body = data[offset + 2 : offset + length]
        if length < 2 or len(body) < length - 2:
            raise _UnmeasurableError(ended)
        if marker in _FRAMES:
            if len(body) < 5:
                raise _UnmeasurableError(ended)
            height, width = struct.unpack(">HH", body[1:5])
            _sized(width, height)
            _upright(tiff)
            return width, height
        if marker == 0xE1 and tiff is None and body.startswith(b"Exif" + bytes(2)):
            tiff = body[6:]
        if marker in (0xD9, 0xDA):
            # The end of the image, or the start of its data, with no frame before it.
            raise _UnmeasurableError(ended)
        offset += length


def _sized(width: int, height: int) -> None:
    """Refuse a picture with nothing across or down -- as JPEG says "given later"."""
    if width == 0 or height == 0:
        raise _UnmeasurableError(
            "has no width or height in its header -- a JPEG may give its height only after "
            "the image data, which this compiler does not read; save it again"
        )


def _upright(tiff: bytes | None) -> None:
    """Refuse a picture whose EXIF says to show it turned or mirrored."""
    orientation = _orientation(tiff) if tiff is not None else None
    if orientation is not None and orientation != _UPRIGHT:
        raise _UnmeasurableError(
            f"is turned by its EXIF orientation ({orientation}), which some SVG renderers "
            "obey and others ignore; save it with the pixels turned instead"
        )


def _orientation(tiff: bytes) -> int | None:
    """The Orientation tag of EXIF's first directory, or None when it cannot be read."""
    if len(tiff) < 8 or tiff[:2] not in (b"II", b"MM"):
        return None
    order = "<" if tiff[:2] == b"II" else ">"
    magic, directory = struct.unpack(order + "HI", tiff[2:8])
    if magic != 42 or directory + 2 > len(tiff):
        return None
    (count,) = struct.unpack(order + "H", tiff[directory : directory + 2])
    for index in range(count):
        entry = directory + 2 + 12 * index
        if entry + 12 > len(tiff):
            return None
        tag, kind, number = struct.unpack(order + "HHI", tiff[entry : entry + 8])
        if tag == _ORIENTATION:
            # A SHORT, one of them: anything else is not an Orientation anyone can read.
            if kind != 3 or number != 1:
                return None
            (value,) = struct.unpack(order + "H", tiff[entry + 8 : entry + 10])
            return value
    return None
