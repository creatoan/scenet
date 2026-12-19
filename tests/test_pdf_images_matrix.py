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


#: The palette variants, by the length of their `PLTE` chunk.
PALETTE_SIZES = (0, 1, 2, 3, 4, 300, 768, 771, 3000)


@pytest.mark.parametrize("interlaced", [False, True])
@pytest.mark.parametrize("depth", [1, 2, 4, 8])
@pytest.mark.parametrize("size", PALETTE_SIZES)
def test_a_palette_is_carried_whole_or_refused_by_what_its_length_says(
    size: int, depth: int, interlaced: bool
):
    """Each `PLTE` length of the matrix, compared with what print wrote (#624).

    A palette of whole colours is the colour table the picture said; none, or a part of a
    colour, is refused naming the chunk, and never written as `[/Indexed /DeviceRGB -1 <>]`.
    """
    data = _png(3, 2, depth, 3, interlaced=interlaced, extra=[_palette(size)])
    if size % 3 or size == 0 or size > 768:
        expected = {
            0: "no palette",
            771: "holds 257 colours, where PNG allows 256 at most",
            3000: "holds 1000 colours, where PNG allows 256 at most",
        }.get(size, f"PLTE chunk is {size} bytes, where each of its colours is 3 bytes")
        with pytest.raises(RenderError, match=expected):
            embed(data, "image/png", "p.png")
        return
    picture = embed(data, "image/png", "p.png")
    assert ("/Indexed" in picture.dictionary) is not interlaced
    if not interlaced:
        assert f"[/Indexed /DeviceRGB {size // 3 - 1} <" in picture.dictionary


KEY_CASES = [
    (kind, depth, interlaced)
    for kind in (0, 2)
    for depth in sorted(PNG_DEPTHS[kind])
    for interlaced in (False, True)
]


@pytest.mark.parametrize(("kind", "depth", "interlaced"), KEY_CASES)
def test_a_colour_key_is_written_exactly_as_the_picture_is(kind: int, depth: int, interlaced: bool):
    """The mask is the key's low bits, times what print widened the samples by (#624)."""
    channels = CHANNELS[kind]
    widened = interlaced and depth < 8
    scale = 255 // ((1 << depth) - 1) if widened else 1
    written = 8 if widened else depth
    for value in (0, 1, (1 << depth) - 1, 0xFFFF):
        key = chunk(b"tRNS", struct.pack(f">{channels}H", *[value] * channels))
        data = _png(3, 2, depth, kind, interlaced=interlaced, extra=[key])
        dictionary = embed(data, "image/png", "p.png").dictionary
        assert f"/BitsPerComponent {written} " in dictionary + " "
        expected = (value & ((1 << depth) - 1)) * scale
        mask = " ".join([f"{expected} {expected}"] * channels)
        assert f"/Mask [{mask}]" in dictionary, (value, dictionary)


@pytest.mark.parametrize("depth", [1, 2, 4])
def test_a_pixel_equal_to_an_interlaced_greys_key_is_written_as_the_masked_value(depth: int):
    """Data that holds the key, not zeros: the sample and the mask say the same number."""
    top = (1 << depth) - 1
    # One pixel of the key's value, the rest not: every pass sees its own pixels.
    shape = _Png(3, 2, depth, 0, True, b"", None, b"")
    raw = bytearray(_data_size(shape))
    raw[1] = top << (8 - depth)  # the first pass: one pixel, one filter byte
    key = chunk(b"tRNS", struct.pack(">H", top))
    header = struct.pack(">IIBBBBB", 3, 2, depth, 0, 0, 0, 1)
    data = (
        PNG_SIGNATURE
        + chunk(b"IHDR", header)
        + key
        + chunk(b"IDAT", zlib.compress(bytes(raw)))
        + chunk(b"IEND", b"")
    )
    picture = embed(data, "image/png", "p.png")
    assert picture.data[0] == 255
    assert picture.dictionary.endswith("/Mask [255 255]")
