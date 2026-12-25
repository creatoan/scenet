"""A picture whose data is not all there is refused, by `check`, `build` and print alike.

The size a PNG's header gives fixes how many bytes its image data inflates to. A file with
fewer used to pass: the compiler read only the header, and print carried the compressed
data through unread, into a PDF no reader could decode. The data is now inflated a piece at
a time, counted and dropped, once for each picture: the loader and print share the one
check and remember what it said.

Two values in a PNG only cross-check it: the zlib check value (Adler-32) at the end of the
image data and the CRC of each chunk. A picture whose every byte is there and one of them
wrong is drawn by Chromium, Quartz, Ghostscript and pypdf, so neither refuses it.

A JPEG's header fixes no length, and nothing here decodes one: what is looked for is the end
marker, which a file cut short no longer has. Chromium leaves the last rows of a baseline
JPEG without it unpainted, and Pillow refuses most files without it.

Nothing here is timed. What the work costs is held by counting inflaters and by the memory
traced while one runs.
"""

import contextlib
import hashlib
import math
import re
import struct
import tracemalloc
import zlib
from pathlib import Path

import pytest

from scenet import images
from scenet.cli import main
from scenet.emit import pdf_images
from scenet.emit.pdf_images import embed
from scenet.errors import PanelSyntaxError, RenderError
from scenet.images import IMAGE_RULE, load_image
from tests.images import PNG_SIGNATURE, chunk, png, segment, zeros

#: A 20 by 20 picture of 8-bit RGB: twenty rows, each a filter byte and 60 bytes of samples.
ROW, SIZE = 61, 20 * 61

SHORT = "is a PNG whose image data falls short of the 20 by 20 pixels its header gives"


@pytest.fixture(autouse=True)
def _nothing_remembered() -> None:
    images._checked.clear()


def _picture(
    *idat: bytes,
    width: int = 20,
    height: int = 20,
    depth: int = 8,
    colour: int = 2,
    interlaced: bool = False,
) -> bytes:
    """A PNG with the header asked for and the given IDAT chunks, whatever they hold."""
    header = struct.pack(">IIBBBBB", width, height, depth, colour, 0, 0, int(interlaced))
    return (
        PNG_SIGNATURE
        + chunk(b"IHDR", header)
        + (chunk(b"PLTE", bytes(6)) if colour == 3 else b"")
        + b"".join(chunk(b"IDAT", part) for part in idat)
        + chunk(b"IEND", b"")
    )


def _wrong_adler(rows: bytes) -> bytes:
    """A zlib stream with every byte of `rows`, whose check value (Adler-32) is wrong."""
    stream = zlib.compress(rows)
    return stream[:-1] + bytes([stream[-1] ^ 1])


def _broken_after(rows: bytes) -> bytes:
    """A zlib stream that gives `rows` and then a block of a type deflate does not have."""
    packer = zlib.compressobj()
    return packer.compress(rows) + packer.flush(zlib.Z_FULL_FLUSH) + b"\x07"


def _refused(data: bytes) -> str:
    """Why the loader refuses a picture, after the file's name; print says the same."""
    with pytest.raises(PanelSyntaxError) as loaded:
        load_image("p.png", {"p.png": data}, loc=("setting", "image"))
    assert (loaded.value.rule, loaded.value.loc) == (IMAGE_RULE, ("setting", "image"))
    said = loaded.value.detail.removeprefix("image file 'p.png' ")
    with pytest.raises(RenderError) as printed:
        embed(data, "image/png", "p.png")
    assert str(printed.value) == f"p.png {said}"
    return said


def _accepted(data: bytes) -> None:
    load_image("p.png", {"p.png": data}, loc=("setting", "image"))
    embed(data, "image/png", "p.png")


class TestImageDataCutShort:
    def test_one_row_of_twenty_is_refused(self):
        assert _refused(_picture(zlib.compress(bytes(ROW)))) == SHORT

    def test_one_byte_short_is_refused_and_the_whole_is_not(self):
        assert _refused(_picture(zlib.compress(bytes(SIZE - 1)))) == SHORT
        _accepted(_picture(zlib.compress(bytes(SIZE))))

    def test_a_stream_that_stops_part_way_is_refused(self):
        rows = bytes((index * 7919) % 251 if index % ROW else 0 for index in range(SIZE))
        stream = zlib.compress(rows)
        assert _refused(_picture(stream[: len(stream) // 2])) == SHORT

    def test_a_stream_that_breaks_before_its_last_row_is_refused(self):
        said = _refused(_picture(_broken_after(bytes(SIZE - ROW))))
        assert said.startswith("is a PNG whose image data cannot be read: ")

    @pytest.mark.parametrize(
        "header",
        [b"\x78\x9d", b"\x77\x09", b"\x88\x1c", b"\x78\x20"],
        ids=["check-bits", "method", "window", "preset-dictionary"],
    )
    def test_a_stream_that_does_not_start_as_zlib_s_does_is_refused(self, header: bytes):
        stream = header + zlib.compress(bytes(SIZE))[2:]
        said = "is a PNG whose image data cannot be read: its zlib header is not one PNG allows"
        assert _refused(_picture(stream)) == said
        assert _refused(_picture(header[:1], header[1:] + stream[2:])) == said

    @pytest.mark.parametrize("window", range(8))
    def test_every_window_zlib_defines_is_read(self, window: int):
        method = window << 4 | 8
        header = bytes([method, -(method << 8) % 31])
        _accepted(_picture(header + zlib.compress(bytes(SIZE))[2:]))

    def test_a_header_and_nothing_after_it_is_short(self):
        for stream in (b"x", b"x\x9c"):
            assert _refused(_picture(stream)) == SHORT


class TestEveryByteThereAndACheckValueWrong:
    """A cross-check that fails is no fault: nothing of the picture is missing."""

    @pytest.mark.parametrize(
        "stream",
        [
            _wrong_adler(bytes(SIZE)),
            zlib.compress(bytes(SIZE))[:-4],
            zlib.compress(bytes(SIZE))[:-1],
        ],
        ids=["wrong", "missing", "part-missing"],
    )
    def test_the_zlib_check_value(self, stream: bytes):
        _accepted(_picture(stream))

    def test_the_zlib_check_value_in_chunks_of_its_own(self):
        stream = _wrong_adler(bytes(SIZE))
        _accepted(_picture(stream[:-4], stream[-4:]))
        _accepted(_picture(stream[:-2], stream[-2:]))
        _accepted(_picture(*(stream[at : at + 1] for at in range(len(stream)))))

    def test_a_chunk_crc(self):
        data = _picture(zlib.compress(bytes(SIZE)))
        at = data.index(b"IEND") - 8
        _accepted(data[:at] + bytes(4) + data[at + 4 :])

    def test_data_passed_through_is_carried_as_the_file_has_it(self):
        stream = _wrong_adler(bytes(SIZE))
        assert embed(_picture(stream), "image/png", "p.png").data == stream

    @pytest.mark.parametrize(
        ("colour", "interlaced"),
        [(6, False), (6, True), (2, True), (3, True)],
        ids=["split", "interlaced-rgba", "interlaced-rgb", "interlaced-palette"],
    )
    def test_a_picture_print_decodes_is_drawn_the_same(self, colour: int, interlaced: bool):
        shape = pdf_images._Png(20, 20, 8, colour, interlaced, b"", None, b"")
        rows = bytes(pdf_images._data_size(shape))

        def picture(stream: bytes) -> bytes:
            return _picture(stream[:-2], stream[-2:], colour=colour, interlaced=interlaced)

        good = embed(picture(zlib.compress(rows)), "image/png", "p.png")
        assert embed(picture(_wrong_adler(rows)), "image/png", "p.png") == good
        load_image("p.png", {"p.png": picture(_wrong_adler(rows))}, loc=())
        assert _refused(picture(zlib.compress(rows[:-1]))) == SHORT

    @pytest.mark.parametrize("idat", [(), (b"",), (b"", b"")], ids=["none", "empty", "two"])
    def test_no_image_data_at_all(self, idat: tuple[bytes, ...]):
        assert _refused(_picture(*idat)) == "is a PNG with no image data in it"

    def test_a_header_too_short_to_give_the_depth(self):
        data = PNG_SIGNATURE + chunk(b"IHDR", struct.pack(">IIB", 20, 20, 8)) + chunk(b"IEND", b"")
        assert _refused(data) == "is a PNG whose header ends before it gives the picture's size"

    def test_data_split_over_many_chunks_is_one_stream(self):
        stream = zlib.compress(bytes(SIZE))
        _accepted(_picture(*(stream[at : at + 1] for at in range(len(stream)))))
        short = zlib.compress(bytes(SIZE - 1))
        assert _refused(_picture(short[:3], b"", short[3:])) == SHORT

    def test_what_comes_after_the_end_is_not_data(self):
        stream = zlib.compress(bytes(SIZE))
        late = _picture(zlib.compress(bytes(ROW)))
        assert _refused(late + chunk(b"IDAT", stream)) == SHORT

    def test_data_longer_than_the_size_is_still_taken(self):
        """A reader stops at the last row, and print passed it through before."""
        _accepted(_picture(zlib.compress(bytes(SIZE + 1))))
        _accepted(_picture(zlib.compress(bytes(SIZE * 3))))
        _accepted(_picture(zlib.compress(bytes(SIZE)) + b"trailing"))

    @pytest.mark.parametrize(("colour", "depth"), [(0, 1), (0, 16), (3, 4), (4, 8), (6, 16)])
    @pytest.mark.parametrize("interlaced", [False, True], ids=["plain", "adam7"])
    def test_every_layout_is_counted_to_the_byte(self, colour: int, depth: int, interlaced: bool):
        shape = pdf_images._Png(13, 11, depth, colour, interlaced, b"", None, b"")
        size = pdf_images._data_size(shape)

        def picture(length: int) -> bytes:
            data = zlib.compress(bytes(length))
            return _picture(
                data, width=13, height=11, depth=depth, colour=colour, interlaced=interlaced
            )

        load_image("p.png", {"p.png": picture(size)}, loc=())
        with pytest.raises(PanelSyntaxError, match="falls short of the 13 by 11 pixels"):
            load_image("p.png", {"p.png": picture(size - 1)}, loc=())


#: Pairs of colour type and bit depth PNG does not define.
UNDEFINED = [(0, 3), (2, 4), (3, 16), (4, 4), (6, 4), (5, 8), (7, 8), (2, 0)]


class TestAColourTypeAndDepthPngDoesNotDefine:
    """No reader tried draws one; print refused it, and `check` and `build` took it."""

    @pytest.mark.parametrize(("colour", "depth"), UNDEFINED)
    def test_it_is_refused_in_print_s_words(self, colour: int, depth: int):
        data = _picture(zlib.compress(bytes(SIZE)), colour=colour, depth=depth)
        assert _refused(data) == (
            f"is a PNG of colour type {colour} at {depth} bits, which PNG does not define"
        )

    def test_having_no_image_data_is_said_first_by_both(self):
        assert _refused(_picture(colour=5)) == "is a PNG with no image data in it"

    @pytest.mark.parametrize("command", [["check"], ["build"], ["build", "--pdf"]])
    def test_each_command(
        self,
        command: list[str],
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ):
        monkeypatch.chdir(tmp_path)
        (tmp_path / "p.png").write_bytes(_picture(zlib.compress(bytes(SIZE)), colour=5))
        (tmp_path / "p.panel.yaml").write_text(PANEL, encoding="utf-8")
        assert main([*command, "p.panel.yaml"]) == 1
        out, err = capsys.readouterr()
        assert "p.panel.yaml:2:" in out + err
        assert "image file 'p.png' is a PNG of colour type 5 at 8 bits" in out + err
        assert sorted(path.name for path in tmp_path.iterdir()) == ["p.panel.yaml", "p.png"]


class TestRowFilters:
    @pytest.mark.parametrize("filtered", [0, 1, 2, 3, 4])
    def test_the_five_png_defines(self, filtered: int):
        _accepted(_picture(zlib.compress(bytes([filtered, *bytes(ROW - 1)]) * 20)))

    @pytest.mark.parametrize("row", [0, 1, 19])
    def test_any_other_is_refused_on_any_row(self, row: int):
        rows = bytearray(SIZE)
        rows[row * ROW] = 7
        assert _refused(_picture(zlib.compress(bytes(rows)))) == (
            "is a PNG whose image data has a row filtered by 7, where PNG defines filters 0 to 4"
        )

    def test_a_sample_of_that_value_is_not_a_filter(self):
        _accepted(_picture(zlib.compress((bytes(1) + bytes([255]) * 60) * 20)))

    def test_rows_are_found_across_the_pieces_inflated(self):
        """A row every 3,001 bytes, far into data inflated a piece at a time."""
        width, height = 1000, 700
        rows = bytearray(height * 3001)
        rows[699 * 3001] = 5
        data = _picture(zlib.compress(bytes(rows)), width=width, height=height)
        assert "a row filtered by 5," in _refused(data)

    def test_the_largest_unknown_of_the_first_pass_that_has_one_is_named(self):
        """As print names it where it inflates the whole picture to decode it."""
        shape = pdf_images._Png(16, 16, 8, 0, True, b"", None, b"")
        rows = bytearray(pdf_images._data_size(shape))
        layouts = pdf_images._layouts(shape)
        first, second = layouts[0], layouts[1]
        start = first[0] * (1 + first[1])
        rows[0], rows[1 + first[1]], rows[start] = 6, 9, 200
        assert second[0] >= 1
        data = _picture(zlib.compress(bytes(rows)), width=16, height=16, colour=0, interlaced=True)
        assert "a row filtered by 9," in _refused(data)

    def test_data_cut_short_is_said_before_a_wrong_filter(self):
        assert _refused(_picture(zlib.compress(bytes([7]) + bytes(ROW)))) == SHORT


class TestPastTheCeiling:
    """Only so much is inflated, however many pixels the header gives."""

    def test_the_ceiling_is_the_one_print_has(self):
        assert images.INFLATED_BYTES == pdf_images.INFLATED_BYTES == 160 * 2**20

    def test_a_picture_is_checked_up_to_the_ceiling(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setattr(images, "INFLATED_BYTES", 3 * ROW)
        monkeypatch.setattr(pdf_images, "INFLATED_BYTES", 3 * ROW)
        _accepted(_picture(zlib.compress(bytes(3 * ROW))))
        assert _refused(_picture(zlib.compress(bytes(3 * ROW - 1)))) == SHORT

    def test_nothing_past_the_ceiling_is_inflated(self, monkeypatch: pytest.MonkeyPatch):
        """A break at the far end is met only by inflating that far."""
        data = _picture(_broken_after(bytes(SIZE - ROW)))
        with pytest.raises(PanelSyntaxError, match="cannot be read"):
            load_image("p.png", {"p.png": data}, loc=())
        monkeypatch.setattr(images, "INFLATED_BYTES", ROW)
        load_image("p.png", {"p.png": data}, loc=())

    def test_the_inflated_picture_is_never_held(self):
        """64 MiB of image data from 64 KiB of file, and the check holds pieces of it."""
        width, height = 4096, 5461
        data = _picture(zeros(height * (1 + 3 * width)), width=width, height=height)
        tracemalloc.start()
        try:
            load_image("p.png", {"p.png": data}, loc=())
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        assert peak < 2 * 2**20


class _Counted:
    """`zlib.decompressobj`, counting how often a picture is opened to be inflated."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch):
        self.opened = 0
        real = zlib.decompressobj

        def decompressobj(window: int) -> object:
            self.opened += 1
            return real(window)

        monkeypatch.setattr(images.zlib, "decompressobj", decompressobj)


class TestOnceForEachPicture:
    def test_loaded_again_and_printed_it_is_inflated_once(self, monkeypatch: pytest.MonkeyPatch):
        counted = _Counted(monkeypatch)
        data = png(30, 20)
        for name in ("p.png", "p.png", "q.png"):
            load_image(name, {name: data}, loc=())
        embed(data, "image/png", "p.png")
        assert counted.opened == 1

    def test_a_refusal_is_remembered_too(self, monkeypatch: pytest.MonkeyPatch):
        counted = _Counted(monkeypatch)
        data = _picture(zlib.compress(bytes(ROW)))
        assert _refused(data) == _refused(data) == SHORT
        assert counted.opened == 1

    def test_only_so_many_are_remembered_and_the_longest_unused_is_forgotten(
        self, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr(images, "REMEMBERED_PICTURES", 2)
        counted = _Counted(monkeypatch)
        first, second, third = png(1, 1), png(2, 2), png(3, 3)

        def load(data: bytes) -> int:
            load_image("p.png", {"p.png": data}, loc=())
            return counted.opened

        assert [load(first), load(second), load(first)] == [1, 2, 2]
        # The third pushes out the second, which was used longer ago than the first.
        assert [load(third), load(first), load(second)] == [3, 3, 4]
        assert len(images._checked) == 2

    def test_the_number_remembered(self):
        assert images.REMEMBERED_PICTURES == 64

    def test_a_ceiling_is_part_of_what_is_remembered(self, monkeypatch: pytest.MonkeyPatch):
        data = _picture(zlib.compress(bytes(ROW)))
        monkeypatch.setattr(images, "INFLATED_BYTES", ROW)
        load_image("p.png", {"p.png": data}, loc=())
        monkeypatch.setattr(images, "INFLATED_BYTES", SIZE)
        with pytest.raises(PanelSyntaxError):
            load_image("p.png", {"p.png": data}, loc=())


#: How much compressed data zlib is handed at a time.
FEED = 2**14


def _calls(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """The length of what each call to an inflater was handed."""
    handed: list[int] = []
    real = zlib.decompressobj

    class Watched:
        def __init__(self, window: int) -> None:
            self.inner = real(window)

        def decompress(self, data: bytes, limit: int) -> bytes:
            handed.append(len(data))
            return self.inner.decompress(data, limit)

        @property
        def eof(self) -> bool:
            return self.inner.eof

        @property
        def unconsumed_tail(self) -> bytes:
            return self.inner.unconsumed_tail

    monkeypatch.setattr(images.zlib, "decompressobj", Watched)
    return handed


def _noise(width: int, height: int) -> bytes:
    """Unfiltered rows of samples that do not compress, so a stream is as long as its picture."""
    samples = hashlib.shake_128(b"noise").digest(3 * width * height)
    row = 3 * width
    return b"".join(bytes(1) + samples[at : at + row] for at in range(0, row * height, row))


class TestSmallChunksAreRunTogether:
    """A file may hold its data a byte a chunk; zlib is not called a byte at a time."""

    @pytest.mark.parametrize("cut", [1, 100, FEED - 1, FEED, FEED + 1, 2**30])
    def test_the_calls_do_not_grow_with_the_number_of_chunks(
        self, monkeypatch: pytest.MonkeyPatch, cut: int
    ):
        stream = zlib.compress(_noise(200, 200))
        parts = [stream[at : at + cut] for at in range(0, len(stream), cut)]
        handed = _calls(monkeypatch)
        load_image("p.png", {"p.png": _picture(*parts, width=200, height=200)}, loc=())
        assert max(handed) <= FEED
        # All but the two bytes of the header, which are read before zlib is asked.
        assert sum(handed) == len(stream) - 2
        # A chunk longer than a feed is cut where it stands, so it may leave a short end.
        short_ends = len(parts) if FEED < cut < len(stream) else 0
        assert len(handed) <= math.ceil(len(stream) / FEED) + short_ends

    def test_chunks_of_many_sizes_are_still_one_stream(self, monkeypatch: pytest.MonkeyPatch):
        rows = _noise(200, 200)
        sizes = [1, FEED, 2, FEED - 1, FEED - 1, 3 * FEED, 5, 7]

        def parts(stream: bytes) -> list[bytes]:
            cut, at = [], 0
            for size in sizes:
                cut.append(stream[at : at + size])
                at += size
            return [*cut, stream[at:]]

        _accepted(_picture(*parts(zlib.compress(rows)), width=200, height=200))
        images._checked.clear()
        short = _picture(*parts(zlib.compress(rows[:-1])), width=200, height=200)
        assert "falls short of the 200 by 200" in _refused(short)


PANEL = "cast: {A: {reference: alice}}\nsetting: {image: p.png}\nscript: []\n"


def _square(stream: bytes) -> bytes:
    return _picture(stream, width=32, height=32)


_ROWS = bytes((index * 7) % 251 if index % 97 else 0 for index in range(32 * 97))
_GOOD = _square(zlib.compress(_ROWS))


class TestTheFourFiles:
    """One 32 by 32 picture: whole, each of its two cross-checks wrong, and cut in half."""

    @pytest.mark.parametrize("command", [["check"], ["build"], ["build", "--pdf"]])
    @pytest.mark.parametrize(
        ("data", "status"),
        [
            (_GOOD, 0),
            (_square(_wrong_adler(_ROWS)), 0),
            (_GOOD[: _GOOD.index(b"IEND") - 8] + bytes(4) + _GOOD[_GOOD.index(b"IEND") - 4 :], 0),
            (_square(zlib.compress(_ROWS)[: len(zlib.compress(_ROWS)) // 2]), 1),
        ],
        ids=["good", "wrong-adler", "wrong-crc", "cut"],
    )
    def test_each_command(
        self,
        command: list[str],
        data: bytes,
        status: int,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ):
        monkeypatch.chdir(tmp_path)
        (tmp_path / "p.png").write_bytes(data)
        (tmp_path / "p.panel.yaml").write_text(PANEL, encoding="utf-8")
        assert main([*command, "p.panel.yaml"]) == status
        assert (tmp_path / "p.pdf").exists() == ("--pdf" in command and status == 0)


class TestCheckAndBuildAgree:
    @pytest.mark.parametrize("command", [["check"], ["build"], ["build", "--pdf"]])
    def test_the_finding_is_at_the_line_that_names_the_picture(
        self,
        command: list[str],
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ):
        monkeypatch.chdir(tmp_path)
        (tmp_path / "p.png").write_bytes(_picture(zlib.compress(bytes(ROW))))
        (tmp_path / "p.panel.yaml").write_text(PANEL, encoding="utf-8")
        assert main([*command, "p.panel.yaml"]) != 0
        out, err = capsys.readouterr()
        assert "p.panel.yaml:2:" in out + err
        assert f"image file 'p.png' {SHORT}" in out + err
        assert sorted(path.name for path in tmp_path.iterdir()) == ["p.panel.yaml", "p.png"]


def _frame(marker: int = 0xC0) -> bytes:
    """A frame header: 3 by 2 pixels of one 8-bit component."""
    return segment(marker, struct.pack(">BHHB", 8, 2, 3, 1) + bytes([1, 0x11, 0]))


SOI, EOI = b"\xff\xd8", b"\xff\xd9"
SCAN_HEADER = segment(0xDA, bytes([1, 1, 0, 0, 63, 0]))
#: Entropy-coded data: a byte of 255 written as two, and a restart marker.
SCAN = b"\x12\xff\x00\x34\xff\xd0\x56\xff\x00"
UNENDED = SOI + _frame() + SCAN_HEADER + SCAN
#: Two scans with a table between them that holds the two bytes of an end marker.
PROGRESSIVE = (
    SOI + _frame(0xC2) + SCAN_HEADER + SCAN + segment(0xC4, EOI) + SCAN_HEADER + SCAN + EOI
)

NO_END = (
    "is a JPEG with no end marker after its data, as a file cut short has none "
    "(the marker is all that is looked for: the picture is not decoded); "
    "save it again, or copy it again if it was cut"
)


def _jpeg_refused(data: bytes) -> str:
    """Why the loader refuses a JPEG, after the file's name; print says the same."""
    with pytest.raises(PanelSyntaxError) as loaded:
        load_image("p.jpg", {"p.jpg": data}, loc=("setting", "image"))
    assert (loaded.value.rule, loaded.value.loc) == (IMAGE_RULE, ("setting", "image"))
    said = loaded.value.detail.removeprefix("image file 'p.jpg' ")
    with pytest.raises(RenderError) as printed:
        embed(data, "image/jpeg", "p.jpg")
    assert str(printed.value) == f"p.jpg {said}"
    return said


def _jpeg_accepted(data: bytes) -> None:
    load_image("p.jpg", {"p.jpg": data}, loc=("setting", "image"))
    assert embed(data, "image/jpeg", "p.jpg").data == data


def _searches(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Where each search for a JPEG's next marker started."""
    started: list[int] = []
    real = images._NEXT_MARKER

    class Watched:
        def search(self, data: bytes, offset: int) -> re.Match[bytes] | None:
            started.append(offset)
            return real.search(data, offset)

    monkeypatch.setattr(images, "_NEXT_MARKER", Watched())
    return started


class TestJpegCutShort:
    def test_the_whole_is_taken_and_without_its_end_marker_it_is_not(self):
        _jpeg_accepted(UNENDED + EOI)
        assert _jpeg_refused(UNENDED) == NO_END

    @pytest.mark.parametrize("whole", [UNENDED + EOI, PROGRESSIVE], ids=["one", "two-scans"])
    def test_cut_at_any_byte_after_its_frame_it_is_refused(self, whole: bytes):
        _jpeg_accepted(whole)
        for cut in range(len(SOI + _frame()), len(whole)):
            assert _jpeg_refused(whole[:cut]) == NO_END, cut

    def test_the_two_bytes_inside_a_segment_are_not_the_end(self):
        """An EXIF thumbnail ends with them, ahead of the picture's own data.

        The segment is over 255 bytes long, so both bytes of its length are needed to step
        over it.
        """
        thumbnail = segment(0xE1, b"Exif" + bytes(2) + bytes(300) + SOI + EOI)
        data = SOI + thumbnail + _frame() + SCAN_HEADER + SCAN
        _jpeg_accepted(data + EOI)
        assert _jpeg_refused(data) == NO_END

    @pytest.mark.parametrize(
        "between",
        [b"\xff", b"\xff\xff", b"\xff\x01", b"\xff\xd7", SOI, bytes(3)],
        ids=["fill", "fills", "tem", "restart", "soi", "not-a-marker"],
    )
    def test_what_readers_step_over_before_the_end_is_stepped_over(self, between: bytes):
        _jpeg_accepted(UNENDED + between + EOI)

    @pytest.mark.parametrize(
        "after",
        [bytes(1), b"trailing", SOI + SCAN, EOI],
        ids=["padding", "bytes", "a-second-picture-cut", "another-end"],
    )
    def test_what_comes_after_the_end_is_not_looked_at(self, after: bytes):
        _jpeg_accepted(UNENDED + EOI + after)

    def test_data_lost_from_a_file_that_still_ends_is_not_caught(self):
        """The limit of looking for the marker, as the documentation says."""
        _jpeg_accepted(SOI + _frame() + SCAN_HEADER + SCAN[:1] + EOI)

    @pytest.mark.parametrize("data", [UNENDED + EOI, UNENDED], ids=["whole", "cut"])
    def test_loaded_again_and_printed_it_is_walked_once(
        self, data: bytes, monkeypatch: pytest.MonkeyPatch
    ):
        """Eight panels may be drawn over one picture."""
        searches = _searches(monkeypatch)

        def load(name: str) -> None:
            with contextlib.suppress(PanelSyntaxError):
                load_image(name, {name: data}, loc=())

        load("p.jpg")
        once = len(searches)
        load("p.jpg")
        load("q.jpg")
        with contextlib.suppress(RenderError):
            embed(data, "image/jpeg", "p.jpg")
        assert once > 0
        assert len(searches) == once

    @pytest.mark.parametrize("command", [["check"], ["build"], ["build", "--pdf"]])
    @pytest.mark.parametrize(
        ("data", "status"), [(UNENDED + EOI, 0), (UNENDED, 1)], ids=["whole", "cut"]
    )
    def test_each_command(
        self,
        command: list[str],
        data: bytes,
        status: int,
        *,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ):
        monkeypatch.chdir(tmp_path)
        (tmp_path / "p.jpg").write_bytes(data)
        (tmp_path / "p.panel.yaml").write_text(PANEL.replace("p.png", "p.jpg"), encoding="utf-8")
        assert main([*command, "p.panel.yaml"]) == status
        said = "".join(capsys.readouterr())
        assert (f"image file 'p.jpg' {NO_END}" in said) == (status == 1)
        assert ("p.panel.yaml:2:" in said) == (status == 1)
        assert (tmp_path / "p.pdf").exists() == ("--pdf" in command and status == 0)
