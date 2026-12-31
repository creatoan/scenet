"""Supplied pictures in the print PDF (#80): carried over, pixels unchanged.

The fixtures are built here from their bytes, as `tests/images.py` builds the compiler's,
so a test never trusts an imaging library's writer. Each PNG kind PDF can read in place goes
in as the file's own image data; every other is decoded and compared, pixel by pixel, with
what was encoded.
"""

import hashlib
import io
import re
import struct
import tracemalloc
import zlib
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from pypdf import PdfReader
from pypdf.generic import DecodedStreamObject, DictionaryObject, EncodedStreamObject

import scenet
from scenet.emit import pdf_images
from scenet.emit.pdf import print_notes, printed_panels, render_pdf
from scenet.emit.pdf_images import Embedded, _data_size, _Png, embed
from scenet.emit.pdf_images import _paeth as paeth_predictor
from scenet.errors import PanelSyntaxError, RenderError
from scenet.images import load_image
from tests.cores import book_of
from tests.images import PNG_SIGNATURE, chunk, jpeg

GALLERY = Path(__file__).parent.parent / "examples" / "gallery"
REGRESSIONS = Path(__file__).parent / "fuzz_regressions" / "picture"

#: Adam7: where each pass starts in an 8 x 8 block, and its step.
ADAM7 = (
    (0, 0, 8, 8),
    (4, 0, 8, 8),
    (0, 4, 4, 8),
    (2, 0, 4, 4),
    (0, 2, 2, 4),
    (1, 0, 2, 2),
    (0, 1, 1, 2),
)


def _paeth(left: int, up: int, corner: int) -> int:
    estimate = left + up - corner
    to_left, to_up, to_corner = abs(estimate - left), abs(estimate - up), abs(estimate - corner)
    if to_left <= to_up and to_left <= to_corner:
        return left
    return up if to_up <= to_corner else corner


def _filtered(rows: list[bytes], distance: int) -> bytes:
    """Rows filtered with each of PNG's five filters in turn, as an encoder would."""
    out = bytearray()
    previous = bytes(len(rows[0]))
    for number, row in enumerate(rows):
        kind = number % 5
        line = bytearray()
        for index, value in enumerate(row):
            left = row[index - distance] if index >= distance else 0
            up = previous[index]
            corner = previous[index - distance] if index >= distance else 0
            predicted = (0, left, up, (left + up) // 2, _paeth(left, up, corner))[kind]
            line.append((value - predicted) & 0xFF)
        out += bytes([kind]) + line
        previous = row
    return bytes(out)


def _pack(values: list[int], depth: int) -> bytes:
    if depth == 8:
        return bytes(values)
    if depth == 16:
        return b"".join(value.to_bytes(2, "big") for value in values)
    per_byte = 8 // depth
    packed = bytearray()
    for start in range(0, len(values), per_byte):
        byte = 0
        for slot, value in enumerate(values[start : start + per_byte]):
            byte |= value << (8 - depth * (slot + 1))
        packed.append(byte)
    return bytes(packed)


def _png(
    pixels: Sequence[Sequence[tuple[int, ...]]],
    *,
    kind: int,
    depth: int = 8,
    interlaced: bool = False,
    extra: bytes = b"",
) -> bytes:
    """A PNG of `pixels` (rows of per-pixel sample tuples), filtered, maybe interlaced."""
    height, width = len(pixels), len(pixels[0])
    channels = len(pixels[0][0])
    distance = max(1, channels * depth // 8)

    def encoded(rows: Sequence[Sequence[tuple[int, ...]]]) -> bytes:
        packed = [_pack([value for pixel in row for value in pixel], depth) for row in rows]
        return _filtered(packed, distance)

    if interlaced:
        data = b""
        for x0, y0, dx, dy in ADAM7:
            sub = [row[x0::dx] for row in pixels[y0::dy]]
            if sub and sub[0]:
                data += encoded(sub)
    else:
        data = encoded(pixels)
    header = struct.pack(">IIBBBBB", width, height, depth, kind, 0, 0, int(interlaced))
    image = zlib.compress(data)
    # Two IDAT chunks, as encoders split them: PDF needs them joined.
    middle = len(image) // 2
    return (
        PNG_SIGNATURE
        + chunk(b"IHDR", header)
        + extra
        + chunk(b"IDAT", image[:middle])
        + chunk(b"IDAT", image[middle:])
        + chunk(b"IEND", b"")
    )


RGB_PIXELS = [
    [((x * 40) % 256, (y * 70) % 256, (x * y * 13) % 256) for x in range(6)] for y in range(5)
]


def _idat(data: bytes) -> bytes:
    offset, out = 8, b""
    while offset < len(data):
        length, kind = struct.unpack(">I4s", data[offset : offset + 8])
        if kind == b"IDAT":
            out += data[offset + 8 : offset + 8 + length]
        offset += 12 + length
    return out


def _pdf_of(picture: Embedded) -> bytes:
    """A PDF of one page, holding `picture` and its soft mask as the writer would."""

    def stream(entries: str, data: bytes) -> bytes:
        return (
            f"<< {entries} /Length {len(data)} >>".encode() + b"\nstream\n" + data + b"\nendstream"
        )

    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 1 1] >>",
        stream(picture.dictionary + (" /SMask 5 0 R" if picture.mask else ""), picture.data),
    ]
    if picture.mask:
        objects.append(stream(*picture.mask))
    out = b"%PDF-1.7\n"
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    table = b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
    return (
        out
        + f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
        + table
        + f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n".encode()
        + f"startxref\n{len(out)}\n%%EOF\n".encode()
    )


def _read_back(picture: Embedded) -> tuple[bytes, bytes | None]:
    """The colour samples and the alpha a PDF reader gets from a picture, its filters undone."""
    reader = PdfReader(io.BytesIO(_pdf_of(picture)))

    def data(number: int) -> bytes:
        stream = reader.get_object(number)
        assert isinstance(stream, (EncodedStreamObject, DecodedStreamObject))
        return stream.get_data()

    return data(4), data(5) if picture.mask else None


class TestPassedThrough:
    def test_an_rgb_png_goes_in_as_its_own_image_data(self):
        data = _png(RGB_PIXELS, kind=2)
        picture = embed(data, "image/png", "art/p.png")
        assert picture.data == _idat(data)
        assert "/Predictor 15 /Colors 3 /BitsPerComponent 8 /Columns 6" in picture.dictionary
        assert "/ColorSpace /DeviceRGB" in picture.dictionary
        assert picture.mask is None

    def test_a_palette_png_keeps_its_palette(self):
        palette = bytes([255, 0, 0, 0, 255, 0, 0, 0, 255])
        data = _png(
            [[(x % 3,) for x in range(8)] for _ in range(3)],
            kind=3,
            depth=2,
            extra=chunk(b"PLTE", palette),
        )
        picture = embed(data, "image/png", "p.png")
        assert f"[/Indexed /DeviceRGB 2 <{palette.hex()}>]" in picture.dictionary
        assert "/Colors 1 /BitsPerComponent 2" in picture.dictionary

    def test_a_transparent_grey_is_a_colour_key(self):
        data = _png(
            [[(x * 30,) for x in range(5)]], kind=0, extra=chunk(b"tRNS", struct.pack(">H", 60))
        )
        assert "/Mask [60 60]" in embed(data, "image/png", "p.png").dictionary

    def test_sixteen_bits_stay_sixteen(self):
        data = _png([[(x * 4000, 1, 2) for x in range(4)]], kind=2, depth=16)
        assert "/BitsPerComponent 16" in embed(data, "image/png", "p.png").dictionary


class TestDecoded:
    def test_alpha_becomes_a_soft_mask(self):
        pixels = [[(x * 20, y * 30, 7, (x + y) * 25) for x in range(5)] for y in range(4)]
        picture = embed(_png(pixels, kind=6), "image/png", "p.png")
        colour, alpha = _read_back(picture)
        assert colour == bytes(v for row in pixels for p in row for v in p[:3])
        assert alpha == bytes(p[3] for row in pixels for p in row)

    def test_alpha_is_split_off_the_filtered_rows_not_decoded(self):
        pixels = [[(x * 20, y * 30, 7, (x + y) * 25) for x in range(5)] for y in range(4)]
        picture = embed(_png(pixels, kind=6), "image/png", "p.png")
        assert picture.dictionary == (
            "/Type /XObject /Subtype /Image /Width 5 /Height 4 /ColorSpace /DeviceRGB "
            "/BitsPerComponent 8 /Filter /FlateDecode /DecodeParms << /Predictor 15 "
            "/Colors 3 /BitsPerComponent 8 /Columns 5 >>"
        )
        assert picture.mask is not None
        assert picture.mask[0] == (
            "/Type /XObject /Subtype /Image /Width 5 /Height 4 /ColorSpace /DeviceGray "
            "/BitsPerComponent 8 /Filter /FlateDecode /DecodeParms << /Predictor 15 "
            "/Colors 1 /BitsPerComponent 8 /Columns 5 >>"
        )

    def test_grey_and_alpha_at_sixteen_bits(self):
        pixels = [[(x * 9000, 65535 - x * 9000) for x in range(4)] for _ in range(3)]
        picture = embed(_png(pixels, kind=4, depth=16), "image/png", "p.png")
        colour, alpha = _read_back(picture)
        assert colour == b"".join(p[0].to_bytes(2, "big") for row in pixels for p in row)
        assert alpha == b"".join(p[1].to_bytes(2, "big") for row in pixels for p in row)
        assert picture.mask is not None
        assert "/BitsPerComponent 16" in picture.mask[0]

    def test_an_interlaced_picture_is_put_back_together(self):
        pixels = [
            [((x * 31 + y) % 256, (y * 17) % 256, x % 256) for x in range(11)] for y in range(9)
        ]
        picture = embed(_png(pixels, kind=2, interlaced=True), "image/png", "p.png")
        assert picture.data == bytes(v for row in pixels for p in row for v in p)

    def test_an_interlaced_one_bit_grey_is_widened_to_eight(self):
        pixels = [[((x + y) % 2,) for x in range(10)] for y in range(10)]
        picture = embed(_png(pixels, kind=0, depth=1, interlaced=True), "image/png", "p.png")
        assert picture.data == bytes(255 * p[0] for row in pixels for p in row)
        assert "/BitsPerComponent 8" in picture.dictionary

    def test_a_palette_with_transparency_is_rgb_beside_its_alpha(self):
        palette = bytes([10, 20, 30, 40, 50, 60])
        data = _png(
            [[(x % 2,) for x in range(4)]],
            kind=3,
            extra=chunk(b"PLTE", palette) + chunk(b"tRNS", bytes([0])),
        )
        picture = embed(data, "image/png", "p.png")
        assert picture.data == bytes([10, 20, 30, 40, 50, 60] * 2)
        assert picture.mask is not None
        assert picture.mask[1] == bytes([0, 255, 0, 255])


def _jpeg(
    *, marker: int = 0xC0, precision: int = 8, components: int = 3, adobe: bool = False
) -> bytes:
    frame = struct.pack(">BHHB", precision, 2, 3, components) + bytes(3 * components)
    segments = b""
    if adobe:
        body = b"Adobe" + bytes(7)
        segments += bytes([0xFF, 0xEE]) + struct.pack(">H", len(body) + 2) + body
    segments += bytes([0xFF, marker]) + struct.pack(">H", len(frame) + 2) + frame
    return bytes([0xFF, 0xD8]) + segments + bytes([0xFF, 0xDA, 0, 2]) + bytes([0xFF, 0xD9])


class TestJpeg:
    @pytest.mark.parametrize(
        ("components", "space"), [(1, "DeviceGray"), (3, "DeviceRGB"), (4, "DeviceCMYK")]
    )
    def test_it_goes_in_whole(self, components: int, space: str):
        data = _jpeg(components=components)
        picture = embed(data, "image/jpeg", "p.jpg")
        assert picture.data == data
        assert f"/ColorSpace /{space}" in picture.dictionary
        assert "/DCTDecode" in picture.dictionary
        assert "/Decode" not in picture.dictionary

    def test_an_adobe_cmyk_jpeg_is_inverted_back(self):
        picture = embed(_jpeg(components=4, adobe=True), "image/jpeg", "p.jpg")
        assert "/Decode [1 0 1 0 1 0 1 0]" in picture.dictionary

    def test_a_progressive_one_is_read(self):
        assert "/DCTDecode" in embed(_jpeg(marker=0xC2), "image/jpeg", "p.jpg").dictionary

    @pytest.mark.parametrize(("marker", "precision"), [(0xC3, 8), (0xC9, 8), (0xC0, 12)])
    def test_one_no_pdf_reader_decodes_is_refused(self, marker: int, precision: int):
        with pytest.raises(ValueError, match=r"p\.jpg"):
            embed(_jpeg(marker=marker, precision=precision), "image/jpeg", "p.jpg")


def test_a_png_with_no_image_data_is_refused():
    header = struct.pack(">IIBBBBB", 2, 2, 8, 2, 0, 0, 0)
    data = PNG_SIGNATURE + chunk(b"IHDR", header) + chunk(b"IEND", b"")
    with pytest.raises(ValueError, match="no image data"):
        embed(data, "image/png", "p.png")


@pytest.mark.parametrize(
    "name", ["34-supplied-art.scene.yaml", "35-figures.scene.yaml", "52-a-jpeg.panel.yaml"]
)
def test_a_gallery_picture_prints(name: str):
    book = scenet.compile(GALLERY / name)
    cores = {key: result.core for key, result in book.panels.items()}
    data = render_pdf(book_of(book.pages, cores), resources=book.resources)
    reader = PdfReader(io.BytesIO(data))
    resources = reader.pages[0]["/Resources"]
    assert isinstance(resources, DictionaryObject)
    assert "/XObject" in resources
    assert data == render_pdf(book_of(book.pages, cores), resources=book.resources)


@pytest.mark.parametrize(
    ("picture", "data"),
    [
        ("art/street.png", (GALLERY / "art" / "street.png").read_bytes()),
        # A lossless JPEG: the SVG draws it, and no PDF reader decodes it.
        ("art/lossless.jpg", jpeg(400, 300, frame=0xC3)),
    ],
    ids=["printable", "unprintable"],
)
def test_a_picture_on_no_page_is_not_carried(tmp_path: Path, picture: str, data: bytes):
    """Only the panels a page places are printed, so only their pictures are carried.

    The playground hands `render_pdf` every panel, and `scenet build --pdf` only the
    printed ones: both must write the same PDF, and neither may refuse a picture it does
    not print.
    """
    folder = tmp_path / "comic"
    (folder / "art").mkdir(parents=True)
    (folder / picture).write_bytes(data)
    source = folder / "page.scene.yaml"
    source.write_text(
        "cast: {a: {reference: alice}}\n"
        "pages: [{tiers: [{panels: [shown]}]}]\n"
        "panels:\n"
        "  shown: {}\n"
        f"  spare: {{setting: {{image: {picture}}}}}\n",
        encoding="utf-8",
    )
    book = scenet.compile(source)
    cores = {key: result.core for key, result in book.panels.items()}
    printed = printed_panels(book.pages, cores)
    assert list(printed) == ["shown"]
    every = render_pdf(book_of(book.pages, cores), resources=book.resources)
    assert every == render_pdf(book_of(book.pages, printed), resources=book.resources)
    assert b"/XObject" not in every


def test_a_picture_not_handed_over_is_refused():
    book = scenet.compile(GALLERY / "52-a-jpeg.panel.yaml")
    cores = {key: result.core for key, result in book.panels.items()}
    with pytest.raises(ValueError, match="not in `resources=`"):
        render_pdf(book_of(book.pages, cores), resources={})


def test_a_picture_printing_below_300_dpi_is_said():
    book = scenet.compile(GALLERY / "70-a-page-for-print.scene.yaml")
    cores = {key: result.core for key, result in book.panels.items()}
    notes = print_notes(cores)
    assert any("dpi" in note and "300" in note for note in notes)


def _noise(
    width: int, height: int, channels: int, *, seed: str, depth: int = 8
) -> list[list[tuple[int, ...]]]:
    """Pixels of deterministic noise, so every filter meets ties and carries."""
    limit = (1 << depth) - 1
    stream = hashlib.sha256(seed.encode()).digest()
    while len(stream) < width * height * channels * 2:
        stream += hashlib.sha256(stream).digest()
    values = [
        int.from_bytes(stream[i : i + 2], "big") % (limit + 1) for i in range(0, len(stream), 2)
    ]
    return [
        [
            tuple(values[(y * width + x) * channels + c] for c in range(channels))
            for x in range(width)
        ]
        for y in range(height)
    ]


def _flat(pixels: Sequence[Sequence[tuple[int, ...]]], take: slice, depth: int = 8) -> bytes:
    values = [value for row in pixels for pixel in row for value in pixel[take]]
    if depth == 16:
        return b"".join(value.to_bytes(2, "big") for value in values)
    return bytes(values)


class TestWhatMutationTestingFound:
    """Decoding and parsing the mutation run (#80) showed nothing checked."""

    @pytest.mark.parametrize("interlaced", [False, True])
    def test_noise_through_every_filter_comes_back_as_it_went_in(self, interlaced: bool):
        pixels = _noise(23, 19, 4, seed=f"rgba-{interlaced}")
        picture = embed(_png(pixels, kind=6, interlaced=interlaced), "image/png", "p.png")
        assert _read_back(picture) == (_flat(pixels, slice(0, 3)), _flat(pixels, slice(3, 4)))

    def test_sixteen_bit_rgba_is_decoded_whole(self):
        pixels = _noise(9, 7, 4, seed="rgba16", depth=16)
        picture = embed(_png(pixels, kind=6, depth=16), "image/png", "p.png")
        assert _read_back(picture) == (
            _flat(pixels, slice(0, 3), 16),
            _flat(pixels, slice(3, 4), 16),
        )

    def test_an_interlaced_sixteen_bit_grey_is_put_back_together(self):
        pixels = _noise(10, 9, 1, seed="grey16", depth=16)
        picture = embed(_png(pixels, kind=0, depth=16, interlaced=True), "image/png", "p.png")
        assert picture.data == _flat(pixels, slice(0, 1), 16)
        assert picture.dictionary == (
            "/Type /XObject /Subtype /Image /Width 10 /Height 9 "
            "/ColorSpace /DeviceGray /BitsPerComponent 16"
        )

    @pytest.mark.parametrize(("width", "height"), [(1, 1), (2, 3), (3, 2), (5, 1), (1, 6)])
    def test_a_tiny_interlaced_picture_has_empty_passes(self, width: int, height: int):
        pixels = _noise(width, height, 3, seed=f"tiny-{width}-{height}")
        picture = embed(_png(pixels, kind=2, interlaced=True), "image/png", "p.png")
        assert picture.data == _flat(pixels, slice(0, 3))

    @pytest.mark.parametrize("depth", [2, 4])
    def test_an_interlaced_grey_below_eight_bits_is_widened(self, depth: int):
        pixels = _noise(9, 9, 1, seed=f"grey-{depth}", depth=depth)
        picture = embed(_png(pixels, kind=0, depth=depth, interlaced=True), "image/png", "p.png")
        scale = 255 // ((1 << depth) - 1)
        assert picture.data == bytes(p[0] * scale for row in pixels for p in row)

    def test_a_palette_with_transparency_takes_each_entry_whole(self):
        palette = bytes(range(12))
        data = _png(
            [[(index,) for index in (0, 1, 2, 3)]],
            kind=3,
            extra=chunk(b"PLTE", palette) + chunk(b"tRNS", bytes([10, 20])),
        )
        picture = embed(data, "image/png", "p.png")
        assert picture.data == palette
        assert picture.dictionary == (
            "/Type /XObject /Subtype /Image /Width 4 /Height 1 "
            "/ColorSpace /DeviceRGB /BitsPerComponent 8"
        )
        assert picture.mask == (
            "/Type /XObject /Subtype /Image /Width 4 /Height 1 "
            "/ColorSpace /DeviceGray /BitsPerComponent 8",
            bytes([10, 20, 255, 255]),
        )

    def test_a_transparent_rgb_colour_is_a_three_part_key(self):
        key = struct.pack(">HHH", 1, 2, 3)
        data = _png([[(1, 2, 3), (4, 5, 6)]], kind=2, extra=chunk(b"tRNS", key))
        assert "/Mask [1 1 2 2 3 3] " in embed(data, "image/png", "p.png").dictionary

    def test_a_grey_png_is_device_grey(self):
        data = _png([[(10,), (20,)]], kind=0)
        assert embed(data, "image/png", "p.png").dictionary.startswith(
            "/Type /XObject /Subtype /Image /Width 2 /Height 1 /ColorSpace /DeviceGray "
        )

    def test_ancillary_chunks_and_anything_after_iend_are_ignored(self):
        plain = _png(RGB_PIXELS, kind=2)
        gamma = chunk(b"gAMA", struct.pack(">I", 45455))
        with_gamma = _png(RGB_PIXELS, kind=2, extra=gamma)
        trailing = plain + chunk(b"IDAT", b"not image data")
        assert embed(with_gamma, "image/png", "p.png").data == _idat(plain)
        assert embed(trailing, "image/png", "p.png").data == _idat(plain)

    def test_a_png_cut_off_before_iend_still_embeds(self):
        plain = _png(RGB_PIXELS, kind=2)
        cut = plain[: -len(chunk(b"IEND", b""))]
        assert embed(cut, "image/png", "p.png").data == _idat(plain)

    def test_a_png_with_no_header_or_palette_says_which_file(self):
        no_header = PNG_SIGNATURE + chunk(b"IDAT", zlib.compress(b"\x00\x00")) + chunk(b"IEND", b"")
        with pytest.raises(ValueError, match=r"art/q\.png is a PNG with no image data"):
            embed(no_header, "image/png", "art/q.png")
        no_palette = _png([[(0,)]], kind=3)
        with pytest.raises(ValueError, match=r"art/q\.png is a palette PNG with no palette"):
            embed(no_palette, "image/png", "art/q.png")

    def test_a_png_whose_data_cannot_be_read_says_which_file(self):
        header = struct.pack(">IIBBBBB", 2, 2, 8, 6, 0, 0, 0)
        broken = (
            PNG_SIGNATURE
            + chunk(b"IHDR", header)
            + chunk(b"IDAT", b"not zlib")
            + chunk(b"IEND", b"")
        )
        with pytest.raises(
            ValueError, match=r"art/q\.png is a PNG whose image data cannot be read"
        ):
            embed(broken, "image/png", "art/q.png")


class TestJpegHeaders:
    def test_fill_bytes_before_a_marker_are_skipped(self):
        data = _jpeg()
        filled = data[:2] + bytes([0xFF]) + data[2:]
        assert "/Width 3 /Height 2 " in embed(filled, "image/jpeg", "p.jpg").dictionary

    def test_a_long_segment_is_read_as_unsigned(self):
        icc = bytes([0xFF, 0xE2]) + struct.pack(">H", 40002) + bytes(40000)
        data = _jpeg()
        assert "/Width 3 " in embed(data[:2] + icc + data[2:], "image/jpeg", "p.jpg").dictionary

    def test_a_wide_picture_is_read_as_unsigned(self):
        frame = struct.pack(">BHHB", 8, 40000, 50000, 3) + bytes(9)
        data = bytes([0xFF, 0xD8, 0xFF, 0xC0]) + struct.pack(">H", len(frame) + 2) + frame
        dictionary = embed(data + bytes([0xFF, 0xD9]), "image/jpeg", "p.jpg").dictionary
        assert "/Width 50000 /Height 40000 " in dictionary

    def test_an_app14_that_is_not_adobe_inverts_nothing(self):
        body = b"Other" + bytes(7)
        other = bytes([0xFF, 0xEE]) + struct.pack(">H", len(body) + 2) + body
        data = _jpeg(components=4)
        assert "/Decode" not in embed(data[:2] + other + data[2:], "image/jpeg", "p.jpg").dictionary

    def test_an_adobe_jpeg_is_written_exactly(self):
        assert embed(_jpeg(components=4, adobe=True), "image/jpeg", "p.jpg").dictionary == (
            "/Type /XObject /Subtype /Image /Width 3 /Height 2 /ColorSpace /DeviceCMYK "
            "/BitsPerComponent 8 /Filter /DCTDecode /Decode [1 0 1 0 1 0 1 0]"
        )

    def test_a_jpeg_with_no_frame_is_refused(self):
        app = bytes([0xFF, 0xE0]) + struct.pack(">H", 4) + bytes(2)
        with pytest.raises(ValueError, match=r"p\.jpg is a JPEG whose data ends before its frame"):
            embed(bytes([0xFF, 0xD8]) + app, "image/jpeg", "p.jpg")


class TestWhatTheJpegMutantsAskedFor:
    """Tests for survivors of the weekly mutation run that were not equivalent (#627)."""

    @staticmethod
    def _frame(body: bytes) -> bytes:
        return bytes([0xFF, 0xC0]) + struct.pack(">H", len(body) + 2) + body

    def test_a_byte_that_is_not_a_marker_ends_the_search_for_the_frame(self):
        """Not a marker where one must be: the data ends before a frame, and print says so."""
        data = _jpeg()
        app = bytes([0xFF, 0xE0]) + struct.pack(">H", 4) + bytes(2)
        garbled = data[:2] + app + bytes(4) + data[2:]
        with pytest.raises(
            ValueError, match=r"^p\.jpg is a JPEG whose data ends before its frame$"
        ):
            embed(garbled, "image/jpeg", "p.jpg")

    @pytest.mark.parametrize("marker", [0x01, 0xD0, 0xD3, 0xD7])
    def test_a_marker_with_no_length_is_stepped_over_by_exactly_its_two_bytes(self, marker: int):
        data = _jpeg()
        with_marker = data[:2] + bytes([0xFF, marker]) + data[2:]
        picture = embed(with_marker, "image/jpeg", "p.jpg")
        assert "/Width 3 /Height 2 " in picture.dictionary

    def test_a_frame_header_of_six_bytes_is_read_and_has_no_colour_components(self):
        body = struct.pack(">BHHB", 8, 2, 3, 0)
        assert len(body) == 6
        data = bytes([0xFF, 0xD8]) + self._frame(body) + bytes([0xFF, 0xD9])
        with pytest.raises(ValueError, match=r"^p\.jpg is a JPEG with 0 colour components$"):
            embed(data, "image/jpeg", "p.jpg")

    @pytest.mark.parametrize("length", [0, 5])
    def test_a_frame_header_shorter_than_six_bytes_is_cut_short(self, length: int):
        body = struct.pack(">BHHB", 8, 2, 3, 0)[:length]
        data = bytes([0xFF, 0xD8]) + self._frame(body) + bytes([0xFF, 0xD9])
        with pytest.raises(ValueError, match=r"^p\.jpg is a JPEG whose frame header is cut short$"):
            embed(data, "image/jpeg", "p.jpg")


class TestPaeth:
    """PNG's Paeth predictor, at each of the ties its specification breaks in order."""

    def test_left_wins_a_tie_with_the_corner(self):
        assert paeth_predictor(10, 25, 20) == 10

    def test_up_wins_a_tie_with_the_corner(self):
        assert paeth_predictor(25, 10, 20) == 10

    def test_the_nearest_of_the_three_wins(self):
        assert paeth_predictor(30, 40, 50) == 30
        assert paeth_predictor(10, 12, 30) == 10
        assert paeth_predictor(20, 22, 21) == 21


class TestWhatFuzzingFound:
    """Pictures the weekly fuzz run, and the search for their siblings, put to print (#615).

    Each is a refusal in the product's own words, never an error from `struct` or an index.
    """

    @pytest.mark.parametrize(
        ("kind", "pixels", "key"),
        [
            (2, [[(1, 2, 3)]], bytes(5)),
            (2, [[(1, 2, 3)]], bytes(59)),
            (0, [[(1,)]], bytes(1)),
            (2, [[(1, 2, 3)]], b"\x00\x01\x00\x02"),
            (2, [[(1, 2, 3)]], b""),
            (0, [[(1,)]], struct.pack(">HH", 1, 1)),
        ],
    )
    def test_a_transparent_colour_of_the_wrong_size_is_refused(
        self, kind: int, pixels: list[list[tuple[int, ...]]], key: bytes
    ):
        """An odd size crashed `struct`; an even one was taken silently. PNG fixes it at 2 or 6."""
        data = _png(pixels, kind=kind, extra=chunk(b"tRNS", key))
        with pytest.raises(ValueError, match=r"p\.png.*tRNS"):
            embed(data, "image/png", "p.png")

    @pytest.mark.parametrize("length", [0, 5, 12])
    def test_a_header_shorter_than_thirteen_bytes_is_refused(self, length: int):
        body = struct.pack(">II", 1, 1)[:length] if length < 8 else bytes(length)
        data = PNG_SIGNATURE + chunk(b"IHDR", body) + chunk(b"IDAT", b"x") + bytes(8)
        with pytest.raises(ValueError, match=r"p\.png.*header"):
            embed(data, "image/png", "p.png")

    @pytest.mark.parametrize("body", [b"", bytes([8, 0, 1]), bytes([8, 0, 1, 0, 1])])
    def test_a_jpeg_frame_cut_short_is_refused(self, body: bytes):
        data = bytes([0xFF, 0xD8, 0xFF, 0xC0]) + struct.pack(">H", len(body) + 2) + body
        with pytest.raises(ValueError, match=r"p\.jpg.*frame header is cut short"):
            embed(data + bytes([0xFF, 0xD9]), "image/jpeg", "p.jpg")

    def test_a_jpeg_frame_short_of_its_components_is_refused(self):
        body = struct.pack(">BHHB", 8, 2, 3, 3) + bytes(4)
        data = bytes([0xFF, 0xD8, 0xFF, 0xC0]) + struct.pack(">H", len(body) + 2) + body
        with pytest.raises(ValueError, match=r"p\.jpg.*frame header is cut short"):
            embed(data + bytes([0xFF, 0xD9]), "image/jpeg", "p.jpg")

    @pytest.mark.parametrize(
        ("interlaced", "key"), [(True, None), (False, bytes([7])), (True, bytes([7]))]
    )
    def test_a_pixel_past_the_palette_takes_the_last_entry_however_it_is_stored(
        self, interlaced: bool, key: bytes | None
    ):
        """Readers clamp the index of a picture passed through; so does print when it decodes."""
        palette = bytes([10, 20, 30, 40, 50, 60])
        extra = chunk(b"PLTE", palette) + (b"" if key is None else chunk(b"tRNS", key))
        data = _png([[(0,), (9,)]], kind=3, interlaced=interlaced, extra=extra)
        assert embed(data, "image/png", "p.png").data == bytes([10, 20, 30, 40, 50, 60])

    @pytest.mark.parametrize("interlaced", [False, True])
    def test_a_header_of_more_pixels_than_print_can_read_is_refused(self, interlaced: bool):
        header = struct.pack(">IIBBBBB", 2**31 - 1, 2**31 - 1, 16, 6, 0, 0, int(interlaced))
        data = PNG_SIGNATURE + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(b"x"))
        with pytest.raises(ValueError, match=r"p\.png.*more than print can read"):
            embed(data, "image/png", "p.png")


class TestWhatReviewingTheMatrixFound:
    """Two pictures printed wrongly and said nothing (#624): a wrong mask, a short palette."""

    @pytest.mark.parametrize(("depth", "key"), [(1, 1), (2, 3), (2, 1), (4, 15), (4, 5)])
    def test_an_interlaced_grey_below_eight_bits_is_masked_at_the_eight_it_is_widened_to(
        self, depth: int, key: int
    ):
        pixels = _noise(9, 9, 1, seed=f"key-{depth}-{key}", depth=depth)
        pixels[0][0] = (key,)
        data = _png(
            pixels,
            kind=0,
            depth=depth,
            interlaced=True,
            extra=chunk(b"tRNS", struct.pack(">H", key)),
        )
        picture = embed(data, "image/png", "p.png")
        widened = key * (255 // ((1 << depth) - 1))
        assert picture.data[0] == widened
        assert picture.dictionary.endswith(f"/BitsPerComponent 8 /Mask [{widened} {widened}]")

    def test_a_grey_that_is_not_widened_keeps_its_key_as_written(self):
        """Passed through below eight bits, and decoded at sixteen, the samples are the file's."""
        passed = _png([[(1,), (2,)]], kind=0, depth=2, extra=chunk(b"tRNS", struct.pack(">H", 2)))
        assert embed(passed, "image/png", "p.png").dictionary.endswith(
            "/BitsPerComponent 2 /Mask [2 2] /Filter /FlateDecode /DecodeParms << /Predictor 15 "
            "/Colors 1 /BitsPerComponent 2 /Columns 2 >>"
        )
        wide = _png(
            [[(40000,), (2,)]],
            kind=0,
            depth=16,
            interlaced=True,
            extra=chunk(b"tRNS", struct.pack(">H", 40000)),
        )
        assert embed(wide, "image/png", "p.png").dictionary.endswith(
            "/BitsPerComponent 16 /Mask [40000 40000]"
        )

    @pytest.mark.parametrize(("interlaced", "mask"), [(False, "[1 1]"), (True, "[85 85]")])
    def test_a_key_past_the_depth_keeps_only_the_bits_the_depth_has(
        self, interlaced: bool, mask: str
    ):
        """PNG keeps a key in the low bits of two bytes: a mask outside the depth is no PDF."""
        data = _png(
            [[(1,), (0,)]],
            kind=0,
            depth=2,
            interlaced=interlaced,
            extra=chunk(b"tRNS", struct.pack(">H", 0xFF01)),
        )
        assert f"/Mask {mask}" in embed(data, "image/png", "p.png").dictionary

    @pytest.mark.parametrize("length", [1, 2, 4, 5, 767])
    @pytest.mark.parametrize("interlaced", [False, True])
    def test_a_palette_that_is_not_whole_colours_is_refused(self, length: int, interlaced: bool):
        data = _png([[(0,)]], kind=3, interlaced=interlaced, extra=chunk(b"PLTE", bytes(length)))
        with pytest.raises(ValueError, match=rf"art/q\.png.*PLTE.*{length} bytes.*3"):
            embed(data, "image/png", "art/q.png")

    @pytest.mark.parametrize(("length", "colours"), [(771, 257), (3000, 1000)])
    @pytest.mark.parametrize("interlaced", [False, True])
    def test_a_palette_of_more_than_256_colours_is_refused(
        self, length: int, colours: int, interlaced: bool
    ):
        """PNG allows 256, and PDF's `/Indexed` takes 255 as its top index: more is no table."""
        data = _png([[(0,)]], kind=3, interlaced=interlaced, extra=chunk(b"PLTE", bytes(length)))
        with pytest.raises(ValueError, match=rf"art/q\.png.*PLTE.*{colours} colours.*256 at most"):
            embed(data, "image/png", "art/q.png")

    @pytest.mark.parametrize("length", [3, 6, 768])
    def test_a_palette_of_whole_colours_is_carried(self, length: int):
        data = _png([[(0,)]], kind=3, extra=chunk(b"PLTE", bytes(length)))
        assert (
            f"[/Indexed /DeviceRGB {length // 3 - 1} <"
            in embed(data, "image/png", "p.png").dictionary
        )

    def test_a_palette_on_a_picture_that_is_not_indexed_is_not_read(self):
        """PNG lets an RGB picture suggest one: whatever its length, print never looks at it."""
        data = _png(RGB_PIXELS, kind=2, extra=chunk(b"PLTE", bytes(2)))
        assert embed(data, "image/png", "p.png").data == _idat(_png(RGB_PIXELS, kind=2))


class TestWhatTheKeptInputsOnceDid:
    """The files kept for #624 pass the oracle on any version: only these say what they once did.

    The oracle asks for no error and a bound on time and memory. Each of these printed a
    wrong picture with no error, so the ordinary suite reads them and compares the output.
    """

    def test_a_palette_of_two_bytes_is_refused(self):
        data = (REGRESSIONS / "a-palette-of-two-bytes-1.png").read_bytes()
        with pytest.raises(ValueError, match=r"p\.png.*PLTE chunk is 2 bytes"):
            embed(data, "image/png", "p.png")

    def test_a_palette_of_more_than_256_colours_is_refused(self):
        data = (REGRESSIONS / "a-palette-of-257-colours-1.png").read_bytes()
        with pytest.raises(ValueError, match=r"p\.png.*holds 257 colours.*256 at most"):
            embed(data, "image/png", "p.png")

    def test_an_interlaced_grey_key_is_masked_where_a_pixel_has_it(self):
        data = (REGRESSIONS / "an-interlaced-grey-key-left-unmasked-1.png").read_bytes()
        picture = embed(data, "image/png", "p.png")
        assert picture.data[0] == 255
        assert picture.dictionary.endswith("/BitsPerComponent 8 /Mask [255 255]")


def _decoded_model(
    pixels: Sequence[Sequence[tuple[int, ...]]], kind: int, depth: int
) -> tuple[bytes, bytes | None]:
    """What a picture's samples must come out as: its colour bytes, and its alpha if it has one."""
    wide = 8 if depth < 8 else depth
    scale = 255 // ((1 << depth) - 1) if depth < 8 else 1
    flat = [[value * scale for value in pixel] for row in pixels for pixel in row]

    def pack(values: list[int]) -> bytes:
        return b"".join(value.to_bytes(wide // 8, "big") for value in values)

    if kind in {4, 6}:
        return (
            pack([v for pixel in flat for v in pixel[:-1]]),
            pack([pixel[-1] for pixel in flat]),
        )
    return pack([v for pixel in flat for v in pixel]), None


class TestEveryKindDecodesToItsPixels:
    """Each colour type, depth and layout that print decodes, compared with what was encoded.

    The decoder is a byte-level one (#627): the same bytes as the pixel-by-pixel decoder it
    replaced, for every row filter, for widths that leave padding bits in a row, and for
    pictures too small to have every Adam7 pass.
    """

    CASES = [
        (kind, depth, interlaced)
        for kind, depths in ((0, (1, 2, 4, 8, 16)), (2, (8, 16)), (4, (8, 16)), (6, (8, 16)))
        for depth in depths
        for interlaced in (False, True)
        if interlaced or kind in {4, 6}
    ]

    @pytest.mark.parametrize(("width", "height"), [(1, 1), (3, 2), (9, 5), (17, 12)])
    @pytest.mark.parametrize(("kind", "depth", "interlaced"), CASES)
    def test_it_comes_back_as_it_went_in(
        self, kind: int, depth: int, interlaced: bool, width: int, height: int
    ):
        pixels = _noise(
            width, height, {0: 1, 2: 3, 4: 2, 6: 4}[kind], seed=f"{kind}-{depth}", depth=depth
        )
        picture = embed(
            _png(pixels, kind=kind, depth=depth, interlaced=interlaced), "image/png", "p.png"
        )
        assert _read_back(picture) == _decoded_model(pixels, kind, depth)
        wide = 8 if depth < 8 else depth
        assert f"/BitsPerComponent {wide}" in picture.dictionary
        if picture.mask:
            assert f"/BitsPerComponent {wide}" in picture.mask[0]

    @pytest.mark.parametrize(("width", "height"), [(1, 1), (3, 2), (9, 5), (17, 12)])
    @pytest.mark.parametrize("depth", [1, 2, 4, 8])
    @pytest.mark.parametrize("interlaced", [False, True])
    def test_a_palette_with_transparency_is_looked_up_entry_by_entry(
        self, depth: int, interlaced: bool, width: int, height: int
    ):
        palette = bytes((index * 37 + shade * 11) % 256 for index in range(5) for shade in range(3))
        transparency = bytes([0, 128, 7])
        pixels = _noise(width, height, 1, seed=f"palette-{depth}", depth=depth)
        extra = chunk(b"PLTE", palette) + chunk(b"tRNS", transparency)
        picture = embed(
            _png(pixels, kind=3, depth=depth, interlaced=interlaced, extra=extra),
            "image/png",
            "p.png",
        )
        indices = [pixel[0] for row in pixels for pixel in row]
        assert picture.data == b"".join(
            palette[min(index, 4) * 3 : min(index, 4) * 3 + 3] for index in indices
        )
        assert picture.mask is not None
        assert picture.mask[1] == bytes(
            transparency[index] if index < len(transparency) else 255 for index in indices
        )

    @pytest.mark.parametrize("kind", range(5))
    def test_each_filter_alone_undoes_itself_on_a_wide_picture(self, kind: int):
        """Every row of the picture is one filter, at four channels of sixteen bits."""
        pixels = _noise(33, 7, 4, seed="wide", depth=16)
        distance = 8
        packed = [_pack([v for pixel in row for v in pixel], 16) for row in pixels]
        out, previous = bytearray(), bytes(len(packed[0]))
        for row in packed:
            line = bytearray()
            for index, value in enumerate(row):
                left = row[index - distance] if index >= distance else 0
                up = previous[index]
                corner = previous[index - distance] if index >= distance else 0
                predicted = (0, left, up, (left + up) // 2, _paeth(left, up, corner))[kind]
                line.append((value - predicted) & 0xFF)
            out += bytes([kind]) + line
            previous = row
        header = struct.pack(">IIBBBBB", 33, 7, 16, 6, 0, 0, 0)
        data = (
            PNG_SIGNATURE
            + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(bytes(out)))
            + chunk(b"IEND", b"")
        )
        picture = embed(data, "image/png", "p.png")
        assert _read_back(picture) == _decoded_model(pixels, 6, 16)


MIB = 2**20
GUARANTEES = Path(__file__).parent.parent / "docs" / "reference" / "api" / "guarantees.md"


def _sized(
    width: int,
    height: int,
    *,
    depth: int = 8,
    kind: int,
    interlaced: bool = False,
    extra: bytes = b"",
    header_only: bool = False,
) -> bytes:
    """A PNG of that header whose data is zeros: as small as a picture of its size can be.

    `header_only` writes a few bytes of data instead, for a picture so large that its zeros
    would fill gigabytes: it is only ever given to a test that must refuse it from its header.
    """
    header = struct.pack(">IIBBBBB", width, height, depth, kind, 0, 0, int(interlaced))
    size = _data_size(_Png(width, height, depth, kind, interlaced, b"", None, b""))
    return (
        PNG_SIGNATURE
        + chunk(b"IHDR", header)
        + extra
        + chunk(b"IDAT", zlib.compress(b"x" if header_only else bytes(size)))
        + chunk(b"IEND", b"")
    )


def _never_inflated(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_: object) -> None:
        raise AssertionError("a picture past a ceiling was inflated")

    monkeypatch.setattr(pdf_images.zlib, "decompressobj", refuse)


PALETTE_AND_KEY = chunk(b"PLTE", bytes(range(6))) + chunk(b"tRNS", bytes([0]))


class TestWhatPrintMayInflate:
    """Print inflates a PNG only to a size its header says, and only up to a ceiling (#627).

    Past it the picture is refused from its header, before zlib is asked for a byte: a few
    kilobytes of zeros can inflate to gigabytes, and print decodes some pictures in Python.
    """

    def test_the_two_ceilings_are_what_the_reference_says(self):
        assert pdf_images.INFLATED_BYTES == 160 * MIB
        assert pdf_images.DECODED_BYTES == 16 * MIB
        text = GUARANTEES.read_text(encoding="utf-8")
        assert f"past {pdf_images.INFLATED_BYTES // MIB} MiB" in text
        assert f"past {pdf_images.DECODED_BYTES // MIB} MiB" in text

    @pytest.mark.parametrize(
        ("picture", "said"),
        [
            (
                _sized(20000, 20000, kind=6, header_only=True),
                "inflates to 1526 MiB, past the 160 MiB print inflates; save it at fewer pixels",
            ),
            (
                _sized(20000, 20000, kind=6, interlaced=True, header_only=True),
                "inflates to 1526 MiB, past the 160 MiB print inflates; save it at fewer pixels",
            ),
            (
                _sized(20000, 20000, kind=3, extra=PALETTE_AND_KEY, header_only=True),
                "inflates to 382 MiB, past the 160 MiB print inflates; save it at fewer pixels",
            ),
            (
                _sized(3000, 3000, kind=6, interlaced=True, header_only=True),
                "would decode to 35 MiB, past the 16 MiB print decodes; "
                "save it without interlacing",
            ),
            (
                _sized(5000, 5000, kind=3, extra=PALETTE_AND_KEY, header_only=True),
                "would decode to 96 MiB, past the 16 MiB print decodes; "
                "save it with an alpha channel instead of a palette",
            ),
            (
                _sized(
                    3000, 3000, kind=3, interlaced=True, extra=PALETTE_AND_KEY, header_only=True
                ),
                "would decode to 35 MiB, past the 16 MiB print decodes; "
                "save it without interlacing, with an alpha channel instead of a palette",
            ),
            (
                _sized(10000, 10000, kind=3, depth=1, extra=PALETTE_AND_KEY, header_only=True),
                "would decode to 382 MiB, past the 16 MiB print decodes; save it at fewer pixels",
            ),
            (
                _sized(
                    10000,
                    10000,
                    kind=3,
                    depth=1,
                    interlaced=True,
                    extra=PALETTE_AND_KEY,
                    header_only=True,
                ),
                "would decode to 382 MiB, past the 16 MiB print decodes; save it at fewer pixels",
            ),
        ],
        ids=[
            "split",
            "split-interlaced",
            "palette",
            "interlaced",
            "palette-with-transparency",
            "interlaced-palette-with-transparency",
            "palette-with-transparency-whose-rgba-is-too-big",
            "interlaced-palette-whose-rgba-is-too-big",
        ],
    )
    def test_a_header_past_a_ceiling_is_refused_before_anything_is_inflated(
        self, monkeypatch: pytest.MonkeyPatch, picture: bytes, said: str
    ):
        _never_inflated(monkeypatch)
        with pytest.raises(RenderError) as caught:
            embed(picture, "image/png", "art/q.png")
        width = struct.unpack(">I", picture[16:20])[0]
        assert str(caught.value) == (
            f"art/q.png is a PNG whose {width} by {width} pixels are more than print can read: "
            f"its image data {said}"
        )

    @pytest.mark.parametrize(
        ("depth", "kind", "interlaced", "extra", "bytes_a_pixel"),
        [
            (1, 3, False, PALETTE_AND_KEY, 4),
            (1, 3, True, chunk(b"PLTE", bytes(6)), 3),
            (8, 6, True, b"", 4),
            (16, 6, True, b"", 8),
            (8, 4, True, b"", 2),
            (1, 0, True, b"", 1),
            (4, 0, True, b"", 1),
        ],
        ids=["palette-key", "palette-plain", "rgba8", "rgba16", "grey-alpha8", "grey1", "grey4"],
    )
    def test_the_decoding_ceiling_counts_what_is_decoded_not_what_is_inflated(
        self,
        monkeypatch: pytest.MonkeyPatch,
        depth: int,
        kind: int,
        interlaced: bool,
        extra: bytes,
        *,
        bytes_a_pixel: int,
    ):
        """A pixel of one bit inflates to an eighth of a byte, and decodes to a byte or four."""
        monkeypatch.setattr(pdf_images, "ROW_BYTES", 0)
        picture = _sized(9, 7, depth=depth, kind=kind, interlaced=interlaced, extra=extra)
        monkeypatch.setattr(pdf_images, "DECODED_BYTES", 9 * 7 * bytes_a_pixel)
        embed(picture, "image/png", "p.png")
        monkeypatch.setattr(pdf_images, "DECODED_BYTES", 9 * 7 * bytes_a_pixel - 1)
        _never_inflated(monkeypatch)
        with pytest.raises(
            RenderError, match=r"would decode to 1 MiB, past the 0 MiB print decodes"
        ):
            embed(picture, "image/png", "p.png")

    def test_a_one_bit_palette_of_sixteen_mebibytes_is_refused_for_what_it_decodes_to(
        self, monkeypatch: pytest.MonkeyPatch
    ):
        """16 MiB of rows at one bit a pixel is 128 million pixels: some 640 MiB once expanded."""
        _never_inflated(monkeypatch)
        width = 8 * 1024
        height = 16 * MIB // (1 + width // 8)
        picture = _sized(1, 1, kind=3, depth=1, extra=PALETTE_AND_KEY)
        header = struct.pack(">IIBBBBB", width, height, 1, 3, 0, 0, 0)
        picture = picture.replace(picture[16:29], header)
        with pytest.raises(RenderError) as caught:
            embed(picture, "image/png", "p.png")
        said = re.search(r"would decode to (\d+) MiB, past the 16 MiB", str(caught.value))
        assert said is not None
        assert int(said.group(1)) > 500

    def test_a_header_of_more_pixels_than_a_machine_counts_is_refused_the_same_way(
        self, monkeypatch: pytest.MonkeyPatch
    ):
        _never_inflated(monkeypatch)
        header = struct.pack(">IIBBBBB", 2**32 - 1, 2**32 - 1, 16, 6, 0, 0, 0)
        data = PNG_SIGNATURE + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(b"x"))
        with pytest.raises(ValueError, match=r"more than print can read: its image data inflates"):
            embed(data, "image/png", "p.png")

    def test_the_size_in_mebibytes_is_rounded_up(self, monkeypatch: pytest.MonkeyPatch):
        """One pixel wide and 2^20 rows tall: 5 MiB to the byte. One more row makes it 6."""
        _never_inflated(monkeypatch)
        monkeypatch.setattr(pdf_images, "INFLATED_BYTES", MIB)
        for height, mebibytes in ((MIB, 5), (MIB + 1, 6)):
            with pytest.raises(ValueError, match=rf"inflates to {mebibytes} MiB, past the 1 MiB"):
                embed(_sized(1, height, kind=6, header_only=True), "image/png", "p.png")

    @pytest.mark.parametrize(
        ("name", "picture"),
        [
            ("INFLATED_BYTES", _sized(5, 4, kind=6)),
            ("INFLATED_BYTES", _sized(5, 4, depth=16, kind=4)),
            ("INFLATED_BYTES", _sized(5, 4, kind=2, interlaced=True)),
            ("INFLATED_BYTES", _sized(5, 4, kind=3, extra=PALETTE_AND_KEY)),
        ],
        ids=["rgba", "grey-alpha-16", "interlaced-rgb", "palette"],
    )
    def test_a_picture_of_exactly_the_ceiling_embeds_and_one_byte_more_is_refused(
        self, monkeypatch: pytest.MonkeyPatch, name: str, picture: bytes
    ):
        header = struct.unpack(">IIBBBBB", picture[16:29])
        size = _data_size(
            _Png(header[0], header[1], header[2], header[3], header[6] == 1, b"", None, b"")
        )
        monkeypatch.setattr(pdf_images, name, size)
        embed(picture, "image/png", "p.png")
        monkeypatch.setattr(pdf_images, name, size - 1)
        with pytest.raises(ValueError, match="more than print can read"):
            embed(picture, "image/png", "p.png")

    def test_the_decoding_ceiling_binds_only_a_picture_print_decodes(
        self, monkeypatch: pytest.MonkeyPatch
    ):
        """A picture print splits is no matter of it; one print decodes answers to both."""
        monkeypatch.setattr(pdf_images, "ROW_BYTES", 0)
        monkeypatch.setattr(pdf_images, "DECODED_BYTES", 1)
        embed(_sized(5, 4, kind=6), "image/png", "p.png")
        monkeypatch.setattr(pdf_images, "DECODED_BYTES", 16 * MIB)
        monkeypatch.setattr(pdf_images, "INFLATED_BYTES", 1)
        with pytest.raises(ValueError, match=r"inflates to 1 MiB, past the 0 MiB print inflates"):
            embed(_sized(5, 4, kind=2, interlaced=True), "image/png", "p.png")

    def test_no_ceiling_refuses_a_picture_print_passes_through(
        self, monkeypatch: pytest.MonkeyPatch
    ):
        """Its data is counted as far as the ceiling, and carried as the file has it."""
        monkeypatch.setattr(pdf_images, "INFLATED_BYTES", 1)
        monkeypatch.setattr(pdf_images, "DECODED_BYTES", 1)
        data = _sized(5, 4, kind=2)
        picture = embed(data, "image/png", "p.png")
        assert "/Predictor 15" in picture.dictionary
        assert picture.data == _idat(data)

    def test_the_kept_input_is_refused_as_a_picture_to_decode(self):
        """3000 by 3000, interlaced, RGBA: 35 KB that print once spent minutes decoding."""
        kept = REGRESSIONS / "an-interlaced-picture-print-would-decode-for-minutes-1.png"
        with pytest.raises(ValueError, match=r"35 MiB, past the 16 MiB print decodes"):
            embed(kept.read_bytes(), "image/png", "p.png")


class TestSplittingNotDecoding:
    """A picture with alpha is carried as the file's own filtered rows, cut in two (#627)."""

    @pytest.mark.parametrize(
        ("kind", "depth"),
        [(4, 8), (4, 16), (6, 8), (6, 16)],
        ids=["ga8", "ga16", "rgba8", "rgba16"],
    )
    def test_it_never_leaves_the_bytes_for_the_python_loop(
        self, monkeypatch: pytest.MonkeyPatch, kind: int, depth: int
    ):
        def refuse(*_: object) -> None:
            raise AssertionError("the filtered rows were undone in Python")

        monkeypatch.setattr(pdf_images, "_unfiltered", refuse)
        pixels = _noise(13, 7, {4: 2, 6: 4}[kind], seed=f"split-{kind}-{depth}", depth=depth)
        picture = embed(_png(pixels, kind=kind, depth=depth), "image/png", "p.png")
        assert _read_back(picture) == _decoded_model(pixels, kind, depth)

    def test_an_interlaced_picture_is_unfiltered_once_a_pass(self, monkeypatch: pytest.MonkeyPatch):
        calls: list[int] = []
        real = pdf_images._unfiltered

        def counted(raw: bytes, width: int, height: int, channels: int, depth: int) -> bytes:
            calls.append(width * height)
            return real(raw, width, height, channels, depth)

        monkeypatch.setattr(pdf_images, "_unfiltered", counted)
        pixels = _noise(9, 9, 4, seed="passes")
        embed(_png(pixels, kind=6, interlaced=True), "image/png", "p.png")
        # 9 by 9 under Adam7: seven passes, none left out and none run twice.
        assert sorted(calls) == [2, 3, 4, 6, 10, 20, 36]

    @pytest.mark.parametrize(("kind", "paeth_calls"), [(0, 0), (1, 0), (2, 0), (3, 0), (4, 24)])
    def test_only_a_paeth_row_calls_the_predictor_once_a_byte(
        self, monkeypatch: pytest.MonkeyPatch, kind: int, paeth_calls: int
    ):
        """Four rows of six bytes, every row of one filter, of a palette picture print decodes."""
        calls: list[tuple[int, int, int]] = []
        real = pdf_images._paeth

        def counted(left: int, up: int, corner: int) -> int:
            calls.append((left, up, corner))
            return real(left, up, corner)

        monkeypatch.setattr(pdf_images, "_paeth", counted)
        raw = b"".join(bytes([kind]) + bytes(range(r, r + 6)) for r in range(4))
        header = struct.pack(">IIBBBBB", 6, 4, 8, 3, 0, 0, 0)
        data = (
            PNG_SIGNATURE
            + chunk(b"IHDR", header)
            + PALETTE_AND_KEY
            + chunk(b"IDAT", zlib.compress(raw))
            + chunk(b"IEND", b"")
        )
        embed(data, "image/png", "p.png")
        assert len(calls) == paeth_calls

    def test_the_split_of_a_picture_cut_off_is_refused_like_the_decoded_one(self):
        data = _sized(5, 4, kind=6)
        short = data.replace(zlib.compress(bytes(4 * (1 + 20))), zlib.compress(bytes(10)))
        with pytest.raises(ValueError, match=r"falls short of the 5 by 4 pixels"):
            embed(short, "image/png", "p.png")


class TestStoredBlocks:
    """The zlib stream of a split picture is written by hand: never re-deflated (#627)."""

    @pytest.mark.parametrize(
        "length", [0, 1, 255, 65534, 65535, 65536, 65535 * 2, 65535 * 2 + 1, 200_000]
    )
    def test_it_inflates_to_what_it_was_given(self, length: int):
        data = bytes(index * 7 % 256 for index in range(length))
        stream = pdf_images._stored(data)
        assert zlib.decompress(stream) == data
        assert stream[:2] == b"x\x01"
        blocks = max(1, -(-length // 65535))
        assert len(stream) == 2 + blocks * 5 + length + 4

    def test_a_block_holds_at_most_65535_bytes_and_only_the_last_is_final(self):
        stream = pdf_images._stored(bytes(65536))
        assert stream[2:7] == b"\x00\xff\xff\x00\x00"
        second = 7 + 65535
        assert stream[second : second + 5] == b"\x01\x01\x00\xfe\xff"

    def test_it_is_the_same_bytes_on_every_run(self):
        data = bytes(range(256)) * 300
        assert pdf_images._stored(data) == pdf_images._stored(data)
        assert pdf_images._stored(data)[-4:] == zlib.adler32(data).to_bytes(4, "big")


class TestFilterBytes:
    """PNG defines five filters; a row that says another is no picture print can read (#627)."""

    @staticmethod
    def _with_filters(kind: int, depth: int, interlaced: bool, extra: bytes, bad: dict[int, int]):
        """A 5 by 4 picture of zeros, each row's filter byte set as `bad` says, in data order."""
        shape = _Png(5, 4, depth, kind, interlaced, b"", None, b"")
        raw = bytearray(_data_size(shape))
        starts, offset = [], 0
        for rows, stride in pdf_images._layouts(shape):
            starts += [offset + row * (1 + stride) for row in range(rows)]
            offset += rows * (1 + stride)
        for row, value in bad.items():
            raw[starts[row]] = value
        header = struct.pack(">IIBBBBB", 5, 4, depth, kind, 0, 0, int(interlaced))
        return (
            PNG_SIGNATURE
            + chunk(b"IHDR", header)
            + extra
            + chunk(b"IDAT", zlib.compress(bytes(raw)))
            + chunk(b"IEND", b"")
        )

    @pytest.mark.parametrize("value", [5, 6, 128, 255])
    @pytest.mark.parametrize("row", [0, 3])
    @pytest.mark.parametrize(
        ("kind", "interlaced", "extra"),
        [(6, False, b""), (4, False, b""), (2, True, b""), (3, False, PALETTE_AND_KEY)],
        ids=["split-rgba", "split-grey-alpha", "interlaced", "palette-key"],
    )
    def test_a_filter_past_paeth_is_refused_naming_the_picture(
        self, kind: int, interlaced: bool, extra: bytes, row: int, value: int
    ):
        # Rows 0 and 3 of the data: for an interlaced picture, its first pass and a later one.
        data = self._with_filters(kind, 8, interlaced, extra, {row: value})
        with pytest.raises(
            ValueError,
            match=rf"art/q\.png is a PNG whose image data has a row filtered by {value}, "
            r"where PNG defines filters 0 to 4",
        ):
            embed(data, "image/png", "art/q.png")

    @pytest.mark.parametrize("value", range(5))
    def test_each_of_the_five_filters_is_read(self, value: int):
        data = self._with_filters(6, 8, False, b"", {0: value, 3: value})
        assert embed(data, "image/png", "q.png").mask is not None


class TestOneHeader:
    """PNG has one IHDR, and it is first: the size measured is then the size embedded (#627).

    The loader reads the size from the first IHDR, and print kept the last one it met, so a
    picture could be checked at one size and drawn at another.
    """

    @staticmethod
    def _header(width: int, height: int) -> bytes:
        return chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))

    def _picture(self, *parts: bytes) -> bytes:
        return (
            PNG_SIGNATURE
            + b"".join(parts)
            + chunk(b"IDAT", zlib.compress(b""))
            + chunk(b"IEND", b"")
        )

    def test_a_second_header_is_refused(self):
        data = self._picture(self._header(1, 1), self._header(1, 0))
        with pytest.raises(
            RenderError, match=r"^p\.png is a PNG with an IHDR chunk that is not its first"
        ):
            embed(data, "image/png", "p.png")

    def test_a_header_that_comes_after_another_chunk_is_refused(self):
        data = self._picture(chunk(b"tEXt", b"a\0b"), self._header(1, 1))
        with pytest.raises(
            RenderError, match=r"IHDR chunk that is not its first chunk, where PNG has one, first"
        ):
            embed(data, "image/png", "p.png")

    def test_a_header_after_the_image_data_is_refused(self):
        data = (
            PNG_SIGNATURE
            + self._header(1, 1)
            + chunk(b"IDAT", zlib.compress(bytes(5)))
            + self._header(1, 0)
            + chunk(b"IEND", b"")
        )
        with pytest.raises(RenderError, match="IHDR chunk that is not its first"):
            embed(data, "image/png", "p.png")

    def test_the_kept_input_the_oracle_found_is_refused(self):
        """1 by 1, then 1 by 0: print once kept the last, took the max of no rows, and failed."""
        data = (REGRESSIONS / "a-second-header-with-no-rows-1.png").read_bytes()
        with pytest.raises(RenderError, match="IHDR chunk that is not its first"):
            embed(data, "image/png", "p.png")


class TestAPictureWithNoRows:
    """A picture with nothing down it, or across it, is carried as it is: no error from a max()."""

    @pytest.mark.parametrize("size", [(1, 0), (0, 1), (0, 0)])
    @pytest.mark.parametrize(
        ("kind", "depth", "interlaced", "extra"),
        [
            (6, 8, False, b""),
            (4, 16, False, b""),
            (6, 8, True, b""),
            (3, 8, False, PALETTE_AND_KEY),
            (3, 1, True, PALETTE_AND_KEY),
            (0, 4, True, chunk(b"tRNS", bytes(2))),
        ],
        ids=[
            "rgba",
            "ga16",
            "rgba-interlaced",
            "palette-key",
            "palette-key-interlaced",
            "grey-key",
        ],
    )
    def test_it_is_embedded_at_its_size(
        self, size: tuple[int, int], kind: int, depth: int, interlaced: bool, extra: bytes
    ):
        width, height = size
        picture = embed(
            _sized(width, height, kind=kind, depth=depth, interlaced=interlaced, extra=extra),
            "image/png",
            "p.png",
        )
        assert f"/Width {width} /Height {height}" in picture.dictionary


class TestTallPictures:
    """A split costs steps by the shorter side, not by the rows (#627).

    A file a few kilobytes long can say one pixel wide and thirty million high; a Python step
    for each row of it would be the cost this change removes.
    """

    @pytest.mark.parametrize(("width", "height"), [(1, 9), (2, 40), (3, 17), (5, 80), (40, 2)])
    @pytest.mark.parametrize(("kind", "depth"), [(4, 8), (4, 16), (6, 8), (6, 16)])
    def test_they_come_back_as_they_went_in(self, width: int, height: int, kind: int, depth: int):
        pixels = _noise(width, height, {4: 2, 6: 4}[kind], seed=f"tall-{kind}-{depth}", depth=depth)
        picture = embed(_png(pixels, kind=kind, depth=depth), "image/png", "p.png")
        assert _read_back(picture) == _decoded_model(pixels, kind, depth)

    @pytest.mark.parametrize(
        ("width", "height", "kind", "depth"),
        [
            (1, 50, 6, 8),
            (1, 5000, 6, 8),
            (1, 5000, 4, 16),
            (2, 5000, 6, 16),
            (5000, 1, 6, 8),
            (3, 3, 6, 8),
            (7, 400, 4, 8),
        ],
    )
    def test_the_steps_are_the_shorter_side_times_the_bytes_of_a_pixel(
        self, monkeypatch: pytest.MonkeyPatch, width: int, height: int, kind: int, depth: int
    ):
        steps: list[slice] = []
        real = pdf_images._lane_slices

        def counted(*args: int):
            for into, source in real(*args):
                steps.append(into)
                yield into, source

        monkeypatch.setattr(pdf_images, "_lane_slices", counted)
        embed(_sized(width, height, kind=kind, depth=depth), "image/png", "p.png")
        unit = {4: 2, 6: 4}[kind] * depth // 8
        assert len(steps) == min(width, height) * unit


class TestWhatTheTallKeptInputDoes:
    def test_a_picture_one_pixel_wide_and_four_million_high_is_carried_as_it_is(self):
        data = (REGRESSIONS / "a-picture-one-pixel-wide-and-four-million-high-1.png").read_bytes()
        picture = embed(data, "image/png", "p.png")
        assert "/Width 1 /Height 4194304" in picture.dictionary
        assert picture.mask is not None
        assert len(picture.data) > 4194304 * 3

    def test_a_picture_passed_through_is_held_to_png_s_filters_too(self):
        """No reader undoes a ninth filter, whoever does the inflating."""
        header = struct.pack(">IIBBBBB", 2, 1, 8, 2, 0, 0, 0)
        data = (
            PNG_SIGNATURE
            + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(bytes([9]) + bytes(6)))
            + chunk(b"IEND", b"")
        )
        with pytest.raises(RenderError, match="a row filtered by 9, where PNG defines"):
            embed(data, "image/png", "p.png")


class TestAKeyOfTheWrongSize:
    """A transparent colour of the wrong length is refused, saying which picture, at any depth."""

    @pytest.mark.parametrize("depth", [1, 2, 4])
    @pytest.mark.parametrize("size", [1, 3, 6])
    def test_a_grey_picture_print_widens_says_which_picture(self, depth: int, size: int):
        data = _sized(3, 2, kind=0, depth=depth, interlaced=True, extra=chunk(b"tRNS", bytes(size)))
        with pytest.raises(
            RenderError,
            match=(
                rf"^art/g\.png is a PNG whose tRNS chunk is {size} bytes, "
                r"where a colour type 0 picture has 2$"
            ),
        ):
            embed(data, "image/png", "art/g.png")


class TestWhatARowCosts:
    """A row print decodes is a Python step, so the decoded ceiling weighs it (#627).

    An interlaced grey picture one pixel wide and 16 million rows high decodes to exactly
    16 MiB, and took some eight seconds: a row is Python steps, worth several bytes of the worst
    filter. Each is counted as `ROW_BYTES` against the ceiling, by counting, not timing.
    """

    @staticmethod
    def _rows(picture: bytes) -> int:
        return sum(rows for rows, _ in pdf_images._layouts(pdf_images._chunks(picture, "p.png")))

    def test_the_weight_is_what_the_reference_says(self):
        assert pdf_images.ROW_BYTES == 6
        text = GUARANTEES.read_text(encoding="utf-8")
        assert "each row counted as six bytes" in text

    @pytest.mark.parametrize(
        ("interlaced", "kind", "extra", "bytes_a_pixel"),
        [(True, 0, b"", 1), (False, 3, PALETTE_AND_KEY, 4), (True, 3, PALETTE_AND_KEY, 4)],
        ids=["grey-interlaced", "palette-key", "palette-key-interlaced"],
    )
    def test_a_picture_is_accepted_up_to_its_bytes_and_its_rows_and_no_further(
        self,
        monkeypatch: pytest.MonkeyPatch,
        interlaced: bool,
        kind: int,
        extra: bytes,
        bytes_a_pixel: int,
    ):
        picture = _sized(1, 1000, kind=kind, interlaced=interlaced, extra=extra)
        rows = self._rows(picture)
        assert rows >= 1000
        cost = 1000 * bytes_a_pixel + pdf_images.ROW_BYTES * rows
        monkeypatch.setattr(pdf_images, "DECODED_BYTES", cost)
        embed(picture, "image/png", "p.png")
        monkeypatch.setattr(pdf_images, "DECODED_BYTES", cost - 1)
        _never_inflated(monkeypatch)
        with pytest.raises(
            RenderError,
            match=(
                rf"^p\.png is a PNG whose 1 by 1000 pixels are more than print can read: its image "
                rf"data would take {rows} rows to decode, each counted as 6 bytes of the 0 MiB "
                r"print decodes; save it "
            ),
        ):
            embed(picture, "image/png", "p.png")

    def test_a_grey_picture_of_sixteen_million_rows_is_refused_before_it_is_inflated(
        self, monkeypatch: pytest.MonkeyPatch
    ):
        _never_inflated(monkeypatch)
        picture = _sized(1, 16 * MIB, kind=0, interlaced=True, header_only=True)
        assert pdf_images._decoded_size(pdf_images._chunks(picture, "p.png")) == 16 * MIB
        with pytest.raises(RenderError, match=r"would take \d+ rows to decode, each counted as 6"):
            embed(picture, "image/png", "p.png")

    def test_what_the_ceiling_weighs_is_the_rows_the_decoder_steps_through(
        self, monkeypatch: pytest.MonkeyPatch
    ):
        heights: list[int] = []
        real = pdf_images._unfiltered

        def counted(raw: bytes, width: int, height: int, channels: int, depth: int) -> bytes:
            heights.append(height)
            return real(raw, width, height, channels, depth)

        monkeypatch.setattr(pdf_images, "_unfiltered", counted)
        picture = _sized(1, 1000, kind=0, interlaced=True)
        embed(picture, "image/png", "p.png")
        assert sum(heights) == self._rows(picture)

    def test_the_decoded_size_alone_still_says_what_it_decodes_to(self):
        """A picture of few rows is refused for its bytes, in the words it always was."""
        with pytest.raises(RenderError, match=r"would decode to 35 MiB, past the 16 MiB"):
            embed(
                _sized(3000, 3000, kind=6, interlaced=True, header_only=True),
                "image/png",
                "p.png",
            )


class TestASecondHeaderAfterTheEnd:
    def test_it_is_not_read_by_print_any_more_than_by_the_loader(self):
        pixels = _noise(3, 2, 4, seed="after-the-end")
        data = _png(pixels, kind=6)
        later = chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 0, 8, 6, 0, 0, 0))
        assert embed(data + later, "image/png", "p.png") == embed(data, "image/png", "p.png")


#: What print decodes, each as the arguments of `_png`: the pictures it does not carry as
#: their own data.
_DECODED_SHAPES: dict[str, dict[str, Any]] = {
    "rgba": {"kind": 6},
    "rgba-16": {"kind": 6, "depth": 16},
    "grey-alpha": {"kind": 4},
    "interlaced-rgb": {"kind": 2, "interlaced": True},
    "interlaced-grey-1": {"kind": 0, "depth": 1, "interlaced": True},
    "palette-trns": {"kind": 3, "extra": chunk(b"PLTE", bytes(6)) + chunk(b"tRNS", b"\x80")},
}


def _lengthened(data: bytes, more: bytes) -> bytes:
    """A PNG with `more` inflated after its image data, in one IDAT."""
    start = data.index(b"IDAT") - 4
    end = data.index(b"IEND") - 4
    image = zlib.compress(zlib.decompress(_idat(data)) + more)
    return data[:start] + chunk(b"IDAT", image) + data[end:]


class TestDataPastWhatThePictureNeeds:
    """A reader stops at the last row, so print does too: it took #507's refusal back."""

    @pytest.mark.parametrize("shape", list(_DECODED_SHAPES))
    def test_it_prints_as_the_picture_without_it(self, shape: str):
        given = _DECODED_SHAPES[shape]
        sample = 1 if given["kind"] == 3 or given.get("depth") == 1 else 200
        channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[given["kind"]]
        pixels = [[(sample * ((x + y) % 2),) * channels for x in range(9)] for y in range(10)]
        exact = _png(pixels, **given)
        # Five bytes of a filter type PNG does not define: past the last row, nothing is read.
        longer = _lengthened(exact, b"\x09" * 5)
        assert longer != exact
        assert embed(longer, "image/png", "p.png") == embed(exact, "image/png", "p.png")

    @pytest.mark.parametrize(("width", "height", "kind"), [(0, 0, 6), (1, 0, 6), (1, 0, 4)])
    def test_a_picture_of_no_pixels_is_inflated_no_further(
        self, width: int, height: int, kind: int
    ):
        """Its header gives nought bytes, and nought is what zlib reads as no limit at all.

        No document can name one: the loader refuses a picture with no width or height.
        """
        header = struct.pack(">IIBBBBB", width, height, 8, kind, 0, 0, 0)
        bomb = (
            PNG_SIGNATURE
            + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(bytes(32 * 2**20), 9))
            + chunk(b"IEND", b"")
        )
        tracemalloc.start()
        try:
            embed(bomb, "image/png", "p.png")
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        assert peak < 2**22


def _stored_then_garbage(width: int, first: int) -> bytes:
    """One RGBA row in a stored block that is not the last, and bytes that are no block.

    zlib asked for the row and handed all of it at once reads on into the next block header
    and fails; fed 16 KiB at a time, it is never handed what follows a row that ends a portion.
    The image data is one IDAT, or `first` bytes of it and then the rest.
    """
    row = bytes(1 + 4 * width)
    stream = b"\x78\x01" + struct.pack("<BHH", 0, len(row), len(row) ^ 0xFFFF) + row
    stream += b"\x07" * 64
    bodies = [stream[:first], stream[first:]] if first else [stream]
    return (
        PNG_SIGNATURE
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, 1, 8, 6, 0, 0, 0))
        + b"".join(chunk(b"IDAT", body) for body in bodies)
        + chunk(b"IEND", b"")
    )


class TestPrintReadsAsCheckDoes:
    """Both inflate the same chunks in the same portions, so they stop at the same byte."""

    #: A width whose stored row ends exactly where a 16 KiB portion does, and the bytes of
    #: the image data in a first IDAT of its own, which moves where the portions start.
    @pytest.mark.parametrize(("width", "first"), [(4094, 0), (4119, 100)], ids=["one", "two"])
    def test_what_follows_a_row_that_ends_a_portion_is_read_by_neither(
        self, width: int, first: int
    ):
        longer = _stored_then_garbage(width, first)
        exact = _png([[(0, 0, 0, 0)] * width], kind=6)
        load_image("p.png", {"p.png": longer}, loc=())
        assert embed(longer, "image/png", "p.png").mask == embed(exact, "image/png", "p.png").mask

    def test_what_follows_within_a_portion_is_refused_by_both(self):
        longer = _stored_then_garbage(4000, 0)
        with pytest.raises(PanelSyntaxError, match="cannot be read"):
            load_image("p.png", {"p.png": longer}, loc=())
        with pytest.raises(RenderError, match="cannot be read"):
            embed(longer, "image/png", "p.png")
