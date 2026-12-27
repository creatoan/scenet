"""The picture print writes, read as a PDF reader reads it, against what Pillow decodes (#637).

The image XObject `scenet.emit.pdf_images.embed` gives is interpreted here on PDF's terms --
its predictor, its bits per component, its colour table, its colour-key `/Mask` and its soft
mask -- and compared, pixel by pixel and mask included, with Pillow's reading of the file.
Every picture's dictionary must be one PDF can hold, whatever the file is. Its pixels are
compared when there is a reference for them, which :func:`unreferenced` decides:

- a chunk the PNG specification does not allow where it is, or as long as it is: the file
  says no one thing, and Pillow and print may each choose;
- a palette index past the end of the palette, which the specification calls an error:
  Pillow draws it black, and PDF draws the table's last colour;
- a file Pillow cannot read;
- a picture too large for a check on every input.

Pillow and the specification also disagree on pictures the specification does allow:

- **A 2 or 4-bit grey `tRNS` key.** Pillow widens the samples to 8 bits and compares the key
  as written, so it masks nothing, or the wrong grey. The rule of the specification is
  applied to Pillow's samples instead, widened alike.
- **A 16-bit grey `tRNS` key.** Pillow's conversion loses it. It too is applied to Pillow's
  samples, which keep all 16 bits.
- **16 bits a channel, in colour or with alpha.** Pillow reads the high byte of each sample,
  so only the high bytes are compared.
- **A 16-bit RGB `tRNS` key.** It is compared with samples Pillow does not keep, so such a
  picture's mask is not compared at all; its colour is.

A predictor is undone by Pillow too: each byte of a pixel is filtered against the same byte
of its neighbours alone, so one byte of every pixel is a grey PNG of 8 bits.

No array of a whole picture is wider than `uint16`, which holds every sample and `FULL`: a
fuzz worker checks under a cap on its memory.
"""

import io
import re
import struct
import warnings
import zlib
from collections.abc import Iterator
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray
from PIL import Image

from scenet.emit.pdf_images import Embedded

SIGNATURE = bytes.fromhex("89504e470d0a1a0a")
GREY, RGB, PALETTE, GREY_ALPHA, RGBA = 0, 2, 3, 4, 6
CHANNELS = {GREY: 1, RGB: 3, PALETTE: 1, GREY_ALPHA: 2, RGBA: 4}
DEPTHS = {
    GREY: (1, 2, 4, 8, 16),
    RGB: (8, 16),
    PALETTE: (1, 2, 4, 8),
    GREY_ALPHA: (8, 16),
    RGBA: (8, 16),
}
#: The most samples' bytes a picture may hold and still be compared: eight megapixels of
#: RGB, past any picture a mutated input is likely to be, and quick to compare.
COMPARED_BYTES = 24 * 2**20
#: Full scale of the arrays compared, which every depth divides: 1, 3, 15, 255 and 65535.
FULL = 65535

Samples = NDArray[np.uint16]


def _chunks(data: bytes) -> Iterator[tuple[bytes, bytes]]:
    offset = len(SIGNATURE)
    while offset + 8 <= len(data):
        length, kind = struct.unpack(">I4s", data[offset : offset + 8])
        yield kind, data[offset + 8 : offset + 8 + length]
        if kind == b"IEND" or offset + 12 + length > len(data):
            return
        offset += 12 + length


@dataclass(frozen=True)
class _Picture:
    """A PNG the specification allows: its header and the chunks that say its pixels."""

    width: int
    height: int
    depth: int
    kind: int
    palette: bytes
    transparency: bytes | None
    #: The file again with those chunks alone, their CRCs right: what Pillow is given.
    clean: bytes


@dataclass(frozen=True)
class _Parts:
    """A PNG's chunks in an order the specification allows, image data joined."""

    header: tuple[int, ...]
    kept: dict[bytes, bytes]
    image: bytes


def _parts(data: bytes) -> _Parts | str:
    """The chunks, or why their order or their count gives the file no one meaning."""
    header: tuple[int, ...] | None = None
    seen: list[bytes] = []
    kept: dict[bytes, bytes] = {}
    image = bytearray()
    for index, (kind, body) in enumerate(_chunks(data)):
        if (kind == b"IHDR") != (index == 0):
            return "a chunk out of place: IHDR is the first, and only the first"
        if kind == b"IHDR":
            if len(body) != 13:
                return "a chunk of the wrong length: IHDR has 13 bytes"
            header = struct.unpack(">IIBBBBB", body)
        elif kind in (b"PLTE", b"tRNS"):
            if kind in kept or b"IDAT" in seen or (kind == b"PLTE" and b"tRNS" in kept):
                return "a chunk out of place: PLTE, then tRNS, once each, before IDAT"
            kept[kind] = body
        elif kind == b"IDAT":
            if b"IDAT" in seen and seen[-1] != b"IDAT":
                return "a chunk out of place: IDAT chunks follow one another"
            image += body
        seen.append(kind)
    if header is None or not image or b"IEND" not in seen:
        return "a chunk missing: IHDR, IDAT and IEND"
    return _Parts(header, kept, bytes(image))


def _misshapen(header: tuple[int, ...], palette: bytes, transparency: bytes | None) -> str | None:
    """Why a header, a palette or a key is not one the specification defines, or `None`."""
    width, height, depth, kind, compression, method, interlace = header
    if depth not in DEPTHS.get(kind, ()) or compression or method or interlace > 1:
        return "a chunk the specification does not define: IHDR"
    if not width or not height:
        return "a chunk the specification does not define: a picture of no pixels"
    colours, rest = divmod(len(palette), 3)
    if rest or (kind == PALETTE and not 0 < colours <= 2**depth):
        return "a chunk of the wrong length: PLTE is 3 bytes for each colour the depth names"
    if transparency is None or (
        (kind == PALETTE and len(transparency) <= colours)
        or (kind in (GREY, RGB) and len(transparency) == 2 * CHANNELS[kind])
    ):
        return None
    return "a chunk of the wrong length: a tRNS the colour type cannot have"


def _allowed(data: bytes) -> _Picture | str:
    """The picture, or why the specification gives its pixels no one meaning."""
    if not data.startswith(SIGNATURE):
        return "not a PNG"
    parts = _parts(data)
    if isinstance(parts, str):
        return parts
    header, kept = parts.header, parts.kept
    palette, transparency = kept.get(b"PLTE", b""), kept.get(b"tRNS")
    if wrong := _misshapen(header, palette, transparency):
        return wrong
    rebuilt = _png(
        (b"IHDR", struct.pack(">IIBBBBB", *header)),
        *((name, kept[name]) for name in (b"PLTE", b"tRNS") if name in kept),
        (b"IDAT", parts.image),
        (b"IEND", b""),
    )
    width, height, depth, kind = header[:4]
    return _Picture(width, height, depth, kind, palette, transparency, rebuilt)


def _png(*chunks: tuple[bytes, bytes]) -> bytes:
    """A PNG of those chunks, their CRCs right."""
    built = bytearray(SIGNATURE)
    for name, body in chunks:
        built += struct.pack(">I", len(body)) + name + body
        built += struct.pack(">I", zlib.crc32(name + body))
    return bytes(built)


def _opened(data: bytes) -> Image.Image:
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        image = Image.open(io.BytesIO(data), formats=["PNG"])
        image.load()
    return image


def _reference(data: bytes) -> tuple[Samples, Samples | None] | str:
    """The colour and the alpha Pillow reads, on a scale of `FULL`; or why there is none.

    The alpha is `None` when Pillow cannot say it: a 16-bit RGB picture with a key.
    """
    picture = _allowed(data)
    if isinstance(picture, str):
        return picture
    size = picture.width * picture.height * CHANNELS[picture.kind] * max(picture.depth // 8, 1)
    if size > COMPARED_BYTES:
        return "too large to compare on every input"
    try:
        return _decoded(picture, _opened(picture.clean))
    except (Exception, Image.DecompressionBombWarning) as exc:
        return f"a file Pillow cannot read: {type(exc).__name__}"


def _wide(image: Image.Image, mode: str) -> Samples:
    """Pillow's 8-bit samples in `mode`, on a scale of `FULL`."""
    wide = np.asarray(image.convert(mode)).astype(np.uint16)
    wide *= 257
    return wide


def _decoded(picture: _Picture, image: Image.Image) -> tuple[Samples, Samples | None] | str:
    """What Pillow read, as colour and alpha; or why it is no reference."""
    if picture.kind == GREY:
        return _grey(picture, image)
    if picture.kind == RGB:
        colour = _wide(image, "RGB")
        if picture.transparency is None:
            return colour, np.full(colour.shape[:2], FULL, np.uint16)
        return colour, None if picture.depth == 16 else _wide(image, "RGBA")[..., 3]
    if picture.kind == PALETTE and np.asarray(image).max() >= len(picture.palette) // 3:
        return "a palette index past the palette"
    samples = _wide(image, "RGBA")
    colours = samples[..., :1] if picture.kind == GREY_ALPHA else samples[..., :3]
    return colours, samples[..., 3]


def _grey(picture: _Picture, image: Image.Image) -> tuple[Samples, Samples]:
    """A grey picture's samples from Pillow, and its key applied as the specification says."""
    top = 2**picture.depth - 1
    raw = np.asarray(image).astype(np.uint16)
    if picture.depth == 16:
        sample = raw
    elif picture.depth == 1:
        sample = (raw != 0).astype(np.uint16)
    else:
        sample = raw // (255 // top)
    colour = sample * (FULL // top)
    alpha = np.full(sample.shape, FULL, np.uint16)
    if picture.transparency is not None:
        (key,) = struct.unpack(">H", picture.transparency)
        alpha[sample == key & top] = 0
    return colour[..., None], alpha


def unreferenced(data: bytes) -> str | None:
    """Why a picture's pixels are not compared, or `None` when they are."""
    found = _reference(data)
    return found if isinstance(found, str) else None


# -- what print wrote, read as PDF reads it ----------------------------------------------


class _UnreadableError(Exception):
    """An image PDF cannot hold, or cannot read back."""


def _number(dictionary: str, name: str) -> int:
    said = re.search(rf"/{name} (\d+)", dictionary)
    if said is None:
        raise _UnreadableError(f"the image has no /{name}")
    return int(said[1])


def _unfiltered(raw: bytes, rows: int, stride: int, unit: int) -> NDArray[np.uint8]:
    """Rows of PNG-predicted bytes, each pixel `unit` bytes, with the prediction undone."""
    if stride % unit:
        raise _UnreadableError("the predictor's rows are not of whole pixels")
    lines = np.frombuffer(raw, np.uint8).reshape(rows, 1 + stride)
    kinds, body = lines[:, :1], lines[:, 1:].reshape(rows, stride // unit, unit)
    out = np.empty_like(body)
    header = struct.pack(">IIBBBBB", stride // unit, rows, 8, GREY, 0, 0, 0)
    for lane in range(unit):
        rows_of_one = np.hstack((kinds, body[:, :, lane])).tobytes()
        png = _png((b"IHDR", header), (b"IDAT", zlib.compress(rows_of_one, 1)), (b"IEND", b""))
        try:
            out[:, :, lane] = np.asarray(_opened(png))
        except (OSError, ValueError, SyntaxError) as exc:
            raise _UnreadableError(f"the image's rows cannot be unfiltered: {exc}") from exc
    return out.reshape(rows, stride)


def _samples(dictionary: str, data: bytes, components: int) -> Samples:
    """An image's samples, `(height, width, components)`, as its stream holds them."""
    width, height = _number(dictionary, "Width"), _number(dictionary, "Height")
    bits = _number(dictionary, "BitsPerComponent")
    if bits not in (1, 2, 4, 8, 16):
        raise _UnreadableError(f"{bits} bits a component is nothing PDF reads")
    stride = (width * components * bits + 7) // 8
    if "/FlateDecode" in dictionary:
        said = re.search(
            r"/DecodeParms << /Predictor 15 /Colors (\d+) "
            r"/BitsPerComponent (\d+) /Columns (\d+) >>",
            dictionary,
        )
        if said is None or tuple(map(int, said.groups())) != (components, bits, width):
            raise _UnreadableError("the predictor is not of the image's own rows")
        size = height * (1 + stride)
        raw = zlib.decompressobj().decompress(data, size)
        if len(raw) < size:
            raise _UnreadableError(
                f"the stream holds {len(raw)} bytes of the {size} its size takes"
            )
        rows = _unfiltered(raw, height, stride, max(1, components * bits // 8))
    elif "/Filter" in dictionary:
        raise _UnreadableError("a filter the check does not read")
    else:
        if len(data) != height * stride:
            raise _UnreadableError(
                f"the stream holds {len(data)} bytes where its size takes {height * stride}"
            )
        rows = np.frombuffer(data, np.uint8).reshape(height, stride)
    if bits == 16:
        values = rows.view(">u2").astype(np.uint16)
    elif bits == 8:
        values = rows.astype(np.uint16)
    else:
        each = np.unpackbits(rows, axis=1).reshape(height, -1, bits)
        # A sample of at most 4 bits, so the sum fits the `uint8` it is made in.
        values = (each @ (1 << np.arange(bits - 1, -1, -1)).astype(np.uint8)).astype(np.uint16)
    return values[:, : width * components].reshape(height, width, components)


def _space(dictionary: str) -> tuple[int, Samples | None]:
    """How many samples a pixel has, and the colour table they index, if they index one."""
    indexed = re.search(r"/ColorSpace \[/Indexed /DeviceRGB (-?\d+) <([0-9a-f]*)>\]", dictionary)
    if indexed is not None:
        last, table = int(indexed[1]), bytes.fromhex(indexed[2])
        if not 0 <= last <= 255 or len(table) != 3 * (last + 1):
            raise _UnreadableError(
                f"a colour table of {len(table)} bytes to index {last} is none PDF holds"
            )
        return 1, np.frombuffer(table, np.uint8).reshape(-1, 3).astype(np.uint16)
    for name, components in (("Gray", 1), ("RGB", 3)):
        if f"/ColorSpace /Device{name}" in dictionary:
            return components, None
    raise _UnreadableError("a colour space the check does not read")


def _rendered(embedded: Embedded) -> tuple[Samples, Samples]:
    """The colour and the alpha a PDF reader draws, on a scale of `FULL`."""
    dictionary = embedded.dictionary
    components, table = _space(dictionary)
    samples = _samples(dictionary, embedded.data, components)
    top = 2 ** _number(dictionary, "BitsPerComponent") - 1
    alpha = np.full(samples.shape[:2], FULL, np.uint16)
    key = re.search(r"/Mask \[([-\d ]*)\]", dictionary)
    if key is not None:
        bounds = [int(value) for value in key[1].split()]
        low, high = np.array(bounds[0::2]), np.array(bounds[1::2])
        if len(bounds) != 2 * components or not ((low >= 0) & (low <= high) & (high <= top)).all():
            raise _UnreadableError(f"/Mask [{key[1]}] is no range of samples from 0 to {top}")
        alpha[((samples >= low) & (samples <= high)).all(axis=2)] = 0
    if table is None:
        colour = samples * (FULL // top)
    else:
        colour = (table * 257)[np.minimum(samples[..., 0], len(table) - 1)]
    if embedded.mask is not None:
        entries, data = embedded.mask
        soft = _samples(entries, data, 1)
        if soft.shape[:2] != alpha.shape:
            raise _UnreadableError("the soft mask is not the picture's size")
        most = 2 ** _number(entries, "BitsPerComponent") - 1
        alpha = soft[..., 0] * (FULL // most)
    return colour, alpha


def disagreement(data: bytes, embedded: Embedded) -> str | None:
    """What print's image of the PNG `data` gets wrong, or `None`.

    A file with no reference is held to less: print's dictionary is one PDF can hold. What
    its streams hold is then whatever the file held, which print does not always read.
    """
    try:
        components, _ = _space(embedded.dictionary)
        reference = _reference(data)
        if isinstance(reference, str):
            _declared(embedded, components)
            return None
        colour, alpha = _rendered(embedded)
    except _UnreadableError as exc:
        return str(exc)
    expected, mask = reference
    if colour.shape != expected.shape:
        return f"the colour is {colour.shape}, where the picture's is {expected.shape}"
    sixteen = data[24] == 16 and data[25] != GREY
    if sixteen:
        colour, alpha, expected = _high(colour), _high(alpha), _high(expected)
        mask = None if mask is None else _high(mask)
    if (wrong := _first(colour, expected)) is not None:
        return f"the colour of the pixel at {wrong[:2]} is not the one Pillow reads"
    if mask is not None and (wrong := _first(alpha, mask)) is not None:
        return f"the mask of the pixel at {wrong} is not the one Pillow reads"
    return None


def _high(samples: Samples) -> Samples:
    """Each sample's high byte, which is all Pillow keeps of 16 bits in colour."""
    return samples >> np.uint16(8)


def _first(one: Samples, other: Samples) -> tuple[int, ...] | None:
    """The first place two arrays of one shape differ, or `None`."""
    differ = one != other
    if not differ.any():
        return None
    return tuple(int(at) for at in np.unravel_index(differ.argmax(), differ.shape))


def _declared(embedded: Embedded, components: int) -> None:
    """What a dictionary says of its samples, held to what PDF allows, without reading them."""
    bits = _number(embedded.dictionary, "BitsPerComponent")
    _number(embedded.dictionary, "Width")
    _number(embedded.dictionary, "Height")
    if bits not in (1, 2, 4, 8, 16):
        raise _UnreadableError(f"{bits} bits a component is nothing PDF reads")
    key = re.search(r"/Mask \[([-\d ]*)\]", embedded.dictionary)
    if key is None:
        return
    bounds = [int(value) for value in key[1].split()]
    if len(bounds) != 2 * components or not all(0 <= value < 2**bits for value in bounds):
        raise _UnreadableError(f"/Mask [{key[1]}] is no range of samples from 0 to {2**bits - 1}")
