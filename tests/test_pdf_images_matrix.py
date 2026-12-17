"""Every shape of PNG chunk the print embedder may meet, tried at once (#615).

The weekly fuzz run found one PNG whose `tRNS` chunk was the wrong size, and the search for
its siblings found another. A sample finds what it happens to hit; this matrix is every
combination of colour type, bit depth, interlacing and `PLTE`/`tRNS` chunks of each size and
order, so a picture that is merely wrong can fail only as the product's own
:exc:`RenderError`, whichever of them it is.
"""

import contextlib
import itertools
import struct
import zlib

import pytest

from scenet.emit.pdf_images import DEPTHS as PNG_DEPTHS
from scenet.emit.pdf_images import _data_size, _Png, embed
from scenet.errors import RenderError
from tests.images import PNG_SIGNATURE, chunk, jpeg, segment

CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
DEPTHS = (1, 2, 4, 8, 16)
SIZES = ((1, 1), (3, 2), (9, 9))


def _palette(size: int) -> bytes:
    return chunk(b"PLTE", bytes(index % 256 for index in range(size)))


def _key(size: int) -> bytes:
    return chunk(b"tRNS", bytes(size))


#: Each combination of the two chunks a picture may carry, in each order and as a pair.
VARIANTS: dict[str, list[bytes]] = {
    "none": [],
    **{f"key-{size}": [_key(size)] for size in (0, 1, 2, 3, 6, 7, 300)},
    **{f"palette-{size}": [_palette(size)] for size in (0, 1, 2, 3, 4, 300, 768)},
    "key-twice": [_key(2), _key(6)],
    "palette-twice": [_palette(3), _palette(6)],
    "key-before-palette": [_key(3), _palette(6)],
    "palette-before-key": [_palette(6), _key(3)],
    "long-key-before-palette": [_key(300), _palette(3)],
    "long-key-after-palette": [_palette(3), _key(300)],
}


def _png(width: int, height: int, depth: int, kind: int, *, interlaced: bool, extra: list[bytes]):
    """A PNG of that header and those chunks, its data a whole picture of zero bytes."""
    header = struct.pack(">IIBBBBB", width, height, depth, kind, 0, 0, int(interlaced))
    # Zeros to the size the emitter expects, interlaced or not: the data's size is checked
    # before anything else, and its content is not.
    shape = _Png(width, height, depth, kind, interlaced, b"", None, b"")
    data = zlib.compress(bytes(_data_size(shape)))
    return (
        PNG_SIGNATURE
        + chunk(b"IHDR", header)
        + b"".join(extra)
        + chunk(b"IDAT", data)
        + chunk(b"IEND", b"")
    )


#: Which variants a picture of each colour type is meant to embed with: the shapes PNG allows.
ALLOWED = {
    "none": set(CHANNELS) - {3},
    "key-2": {0},
    "key-6": {2},
    "palette-3": {3},
    "palette-768": {3},
    "palette-before-key": {3},
}


@pytest.mark.parametrize("variant", ALLOWED)
def test_the_matrix_reaches_the_code_it_claims_to_exercise(variant: str):
    """Every picture PNG allows embeds, interlaced or not: none stops at the size check."""
    refused = []
    for kind, depth, interlaced, (width, height) in itertools.product(
        ALLOWED[variant], DEPTHS, (False, True), SIZES
    ):
        if depth not in PNG_DEPTHS[kind]:
            continue
        data = _png(width, height, depth, kind, interlaced=interlaced, extra=VARIANTS[variant])
        try:
            embed(data, "image/png", "p.png")
        except RenderError as exc:
            refused.append((kind, depth, interlaced, str(exc)))
    assert refused == []


@pytest.mark.parametrize("variant", VARIANTS)
def test_a_png_of_any_shape_embeds_or_is_refused_by_the_product(variant: str):
    """Never a `struct.error`, an `IndexError` or anything else that is not `RenderError`."""
    for kind, depth, interlaced, (width, height) in itertools.product(
        CHANNELS, DEPTHS, (False, True), SIZES
    ):
        data = _png(width, height, depth, kind, interlaced=interlaced, extra=VARIANTS[variant])
        try:
            embedded = embed(data, "image/png", "p.png")
        except RenderError:
            continue
        assert isinstance(embedded.dictionary, str)


def _small_pngs() -> list[bytes]:
    """A plain RGB picture and a palette one with transparency, interlaced and not."""
    return [
        _png(3, 2, 8, 2, interlaced=False, extra=[]),
        _png(3, 2, 8, 2, interlaced=True, extra=[_key(6)]),
        _png(3, 2, 8, 3, interlaced=False, extra=[_palette(6), _key(1)]),
        _png(3, 2, 8, 6, interlaced=True, extra=[]),
    ]


def _small_jpegs() -> list[bytes]:
    return [
        jpeg(3, 2),
        jpeg(3, 2, before=segment(0xDB, bytes(65))),
        bytes([0xFF, 0xD8, 0xFF, 0xC0, 0, 17, 8, 0, 2, 0, 3, 3]) + bytes(9) + bytes([0xFF, 0xD9]),
    ]


def _png_length_fields(data: bytes) -> list[int]:
    """Where each chunk's length field starts."""
    offsets, offset = [], len(PNG_SIGNATURE)
    while offset + 8 <= len(data):
        offsets.append(offset)
        (length,) = struct.unpack(">I", data[offset : offset + 4])
        offset += 12 + length
    return offsets


def _jpeg_length_fields(data: bytes) -> list[int]:
    """Where each segment's length field starts, up to the frame."""
    offsets, offset = [], 2
    while offset + 4 <= len(data) and data[offset] == 0xFF and data[offset + 1] not in (0xD9,):
        offsets.append(offset + 2)
        (length,) = struct.unpack(">H", data[offset + 2 : offset + 4])
        offset += 2 + length
    return offsets


def _refused_or_embedded(data: bytes, media_type: str) -> None:
    with contextlib.suppress(RenderError):
        embed(data, media_type, "p")


@pytest.mark.parametrize("index", range(4))
def test_a_png_cut_at_any_byte_embeds_or_is_refused_by_the_product(index: int):
    whole = _small_pngs()[index]
    for cut in range(len(whole)):
        _refused_or_embedded(whole[:cut], "image/png")


@pytest.mark.parametrize("index", range(4))
def test_a_png_with_any_chunk_length_changed_embeds_or_is_refused_by_the_product(index: int):
    whole = _small_pngs()[index]
    for start in _png_length_fields(whole):
        (length,) = struct.unpack(">I", whole[start : start + 4])
        for wrong in (0, 1, 5, 12, 13, max(length - 1, 0), length + 1, 2**32 - 1):
            _refused_or_embedded(
                whole[:start] + struct.pack(">I", wrong) + whole[start + 4 :], "image/png"
            )


@pytest.mark.parametrize("index", range(3))
def test_a_jpeg_cut_at_any_byte_embeds_or_is_refused_by_the_product(index: int):
    whole = _small_jpegs()[index]
    for cut in range(len(whole)):
        _refused_or_embedded(whole[:cut], "image/jpeg")


@pytest.mark.parametrize("index", range(3))
def test_a_jpeg_with_any_segment_length_changed_embeds_or_is_refused_by_the_product(index: int):
    whole = _small_jpegs()[index]
    for start in _jpeg_length_fields(whole):
        (length,) = struct.unpack(">H", whole[start : start + 2])
        for wrong in (0, 1, 2, 3, 5, 6, max(length - 1, 0), length + 1, 0xFFFF):
            _refused_or_embedded(
                whole[:start] + struct.pack(">H", wrong) + whole[start + 2 :], "image/jpeg"
            )
