"""The fuzzing oracle refuses wrong output, and accepts what Scenet says and draws today.

`tests/fuzzing.py` once failed on an exception or a blown budget alone, so a region past the
end of a document (#632), an echo of 2 MB (#629), two findings with one fingerprint (#616,
#619, #620, #626) and a mask that masked nothing (#637) all passed it. Each rule added for
those is held here to both sides: what it refuses, and what it must let through.
"""

import itertools
import struct
import tracemalloc
from pathlib import Path

import pytest

from scenet.diagnostics import Diagnostic
from scenet.emit import pdf_images
from scenet.errors import RenderError
from scenet.frontends.positions import Position, Region
from scenet.safe_yaml import echo
from tests.fuzzing import MESSAGE, OracleError, check, finding_faults
from tests.images import PNG_CHANNELS, PNG_DEPTHS, chunk, drawn_bytes, sampled_png
from tests.print_pixels import disagreement, unreferenced


def _place(line: int, column: int, end_line: int, end_column: int) -> Region:
    return Region(Position(line, column), Position(end_line, end_column))


def _found(message: str = "wrong", **given) -> Diagnostic:
    return Diagnostic(rule="syntax", message=message, **given)


def _faults(found: Diagnostic, text: str, *, syntax: str = "yaml") -> list[str]:
    return finding_faults([found], {None: text}, syntax=syntax)


class TestARegionLiesInsideItsDocument:
    @pytest.mark.parametrize(
        ("text", "region"),
        [
            ("a: 1\n", _place(1, 1, 1, 5)),
            # Just past the last character of a line, and to just past the final line end.
            ("a: 1", _place(1, 5, 1, 6)),
            ("a: 1\n", _place(1, 1, 2, 1)),
            # An empty document still has a first place to point at.
            ("", _place(1, 1, 1, 2)),
            # YAML ends a line at a line separator.
            ("a: 1\u2028b: [", _place(2, 4, 2, 5)),
        ],
    )
    def test_a_place_the_document_has(self, text: str, region: Region):
        assert _faults(_found(region=region), text) == []

    @pytest.mark.parametrize(
        ("text", "region"),
        [
            ("a: 1\n", _place(3, 1, 3, 2)),
            # A final line end starts no line: a region may end after it, not start there.
            ("a: 1\n", _place(2, 1, 2, 2)),
            ("a: 1", _place(1, 1, 2, 1)),
            ("a: 1", _place(1, 6, 1, 7)),
            ("a: 1", _place(1, 1, 1, 9)),
            ("a: 1", _place(1, 3, 1, 2)),
            ("a: 1", _place(0, 1, 1, 1)),
            ("a: 1", _place(1, 0, 1, 1)),
            # JSON ends a line at a CR or an LF alone: a raw separator is a character (#632).
            ('{"a": "x\u2028y"', _place(2, 2, 2, 3)),
            # And a lone CR ends one, so a file of CRs is not one long line (#632).
            ('{\r"a": }\r', _place(1, 8, 1, 9)),
        ],
    )
    def test_a_place_it_has_not(self, text: str, region: Region):
        assert _faults(_found(region=region), text) != []

    def test_a_script_counts_its_lines_as_it_is_read(self):
        text = "PANEL 1\rA\rHi.\r"
        assert _faults(_found(region=_place(3, 1, 3, 4)), text, syntax="script") == []
        assert _faults(_found(region=_place(5, 1, 5, 2)), text, syntax="script") != []

    def test_a_finding_in_another_file_is_placed_in_that_file(self):
        texts = {None: "a: 1\nb: 2\nc: 3\n", Path("p.puppet.yaml"): "x: 1\n"}
        inside = _found(source=Path("p.puppet.yaml"), region=_place(1, 1, 1, 2))
        outside = _found(source=Path("p.puppet.yaml"), region=_place(3, 1, 3, 2))
        assert finding_faults([inside], texts) == []
        assert finding_faults([outside], texts) != []

    def test_a_finding_in_a_file_nobody_wrote_is_refused(self):
        found = _found(source=Path("ghost.yaml"), region=_place(1, 1, 1, 2))
        assert finding_faults([found], {None: "a: 1\n"}) != []


class TestAMessageIsBounded:
    def test_a_message_that_repeats_one_cut_echo_is_let_through(self):
        assert _faults(_found(f"unknown key '{echo('k' * 5000)}'"), "a: 1") == []

    def test_one_that_repeats_the_document_uncut_is_refused(self):
        assert _faults(_found(f"unknown key '{'k' * 5000}'"), "a: 1") != []

    def test_the_cap_is_counted_in_echoes(self):
        assert 16 * len(echo("k" * 5000).removesuffix("...")) == MESSAGE


class TestNoTwoFindingsShareAFingerprint:
    def test_two_places_are_two_findings(self):
        found = [_found(path=("a", 0)), _found(path=("a", 1))]
        assert finding_faults(found, {None: ""}) == []

    def test_one_rule_at_one_path_twice_is_refused(self):
        found = [_found("one", path=("a", 0)), _found("two", path=("a", 0))]
        assert finding_faults(found, {None: ""}) != []


# -- pictures ----------------------------------------------------------------------------


def _extras(depth: int, kind: int) -> list[bytes]:
    """The `PLTE` and `tRNS` chunks a picture of this shape may carry, each a different way."""
    top = 2 ** min(depth, 8)
    if kind == 3:
        palette = chunk(b"PLTE", drawn_bytes(f"palette {depth}", 3 * top))
        return [palette, *(palette + chunk(b"tRNS", drawn_bytes("alpha", n)) for n in (1, top))]
    if kind in (4, 6):
        return [b""]
    # A key some sample of the picture is: nought, the largest, and one with stray high bits.
    keys = [0, 2**depth - 1, 1, 0x0101]
    channels = PNG_CHANNELS[kind]
    return [b"", *(chunk(b"tRNS", struct.pack(">H", key) * channels) for key in keys)]


def _shapes() -> list[tuple[int, int, bytes]]:
    return [
        (kind, depth, extra)
        for kind, depths in PNG_DEPTHS.items()
        for depth in depths
        for extra in _extras(depth, kind)
    ]


@pytest.mark.parametrize("interlaced", [False, True])
def test_every_shape_of_png_is_what_pillow_decodes(interlaced: bool):
    for (kind, depth, extra), (width, height) in itertools.product(
        _shapes(), ((1, 1), (3, 5), (11, 9))
    ):
        data = sampled_png(width, height, depth, kind, interlaced=interlaced, extra=extra)
        embedded = pdf_images.embed(data, "image/png", "a.png")
        assert unreferenced(data) is None, (kind, depth, extra)
        assert disagreement(data, embedded) is None, (kind, depth, width, height, extra)


def test_filtered_rows_are_unfiltered_as_pillow_unfilters_them():
    for kind, depth in ((0, 4), (2, 16), (6, 8)):
        stride = (9 * depth * PNG_CHANNELS[kind] + 7) // 8
        data = b"".join(
            bytes([row % 5]) + drawn_bytes(f"{kind} {row}", stride) for row in range(10)
        )
        picture = sampled_png(9, 10, depth, kind, data=data)
        assert disagreement(picture, pdf_images.embed(picture, "image/png", "a.png")) is None


def test_a_pixel_that_differs_is_told():
    data = sampled_png(3, 2, 8, 2)
    other = sampled_png(3, 2, 8, 2, data=bytes(20))
    embedded = pdf_images.embed(other, "image/png", "a.png")
    assert "colour" in str(disagreement(data, embedded))


def test_a_mask_that_masks_nothing_is_told():
    """#637: the key left at the file's depth, the samples widened to eight bits."""
    data = sampled_png(
        2, 1, 1, 0, interlaced=True, extra=chunk(b"tRNS", b"\0\1"), data=b"\0\x80\0\0"
    )
    embedded = pdf_images.embed(data, "image/png", "a.png")
    wrong = pdf_images.Embedded(
        embedded.dictionary.replace("/Mask [255 255]", "/Mask [1 1]"), embedded.data
    )
    assert "/Mask [255 255]" in embedded.dictionary
    assert disagreement(data, embedded) is None
    assert "mask" in str(disagreement(data, wrong))


def test_the_check_holds_no_array_wider_than_a_sample():
    """A fuzz worker checks under a cap on its memory, and `int64` copies ran past it."""
    rows = 2**20
    data = sampled_png(1, rows, 8, 6, data=bytes(5 * rows))
    embedded = pdf_images.embed(data, "image/png", "a.png")
    tracemalloc.start()
    try:
        tracemalloc.reset_peak()
        before, _ = tracemalloc.get_traced_memory()
        assert disagreement(data, embedded) is None
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    # 29 MiB as it is; with `int64` samples, 64.
    assert peak - before < 45 * 2**20


@pytest.mark.parametrize(
    "dictionary",
    [
        "/ColorSpace [/Indexed /DeviceRGB -1 <>]",
        "/ColorSpace [/Indexed /DeviceRGB 256 <000000>]",
        "/ColorSpace [/Indexed /DeviceRGB 1 <000000>]",
    ],
)
def test_a_colour_table_pdf_cannot_hold_is_told_whatever_pillow_reads(dictionary: str):
    """#637: a `PLTE` cut short or too long wrote a table that is not one."""
    data = sampled_png(1, 1, 8, 3, extra=chunk(b"PLTE", bytes(2)))
    assert unreferenced(data) is not None
    wrong = pdf_images.Embedded(
        f"/Type /XObject /Subtype /Image /Width 1 /Height 1 {dictionary} /BitsPerComponent 8",
        b"\0",
    )
    assert disagreement(data, wrong) is not None


@pytest.mark.parametrize(
    ("reason", "data"),
    [
        ("chunk", sampled_png(1, 1, 8, 2, extra=chunk(b"tRNS", bytes(2)))),
        ("chunk", sampled_png(1, 1, 8, 6, extra=chunk(b"tRNS", bytes(6)))),
        ("chunk", sampled_png(1, 1, 1, 3, extra=chunk(b"PLTE", bytes(9)))),
        ("chunk", sampled_png(1, 1, 8, 3, extra=chunk(b"PLTE", bytes(3)) * 2)),
        ("index", sampled_png(1, 1, 8, 3, extra=chunk(b"PLTE", bytes(3)), data=b"\0\1")),
        ("Pillow", sampled_png(3, 3, 8, 2, data=b"\0")),
        ("PNG", b"\x89PNG"),
    ],
)
def test_a_picture_with_no_reference_says_why(reason: str, data: bytes):
    assert reason in str(unreferenced(data))


def test_a_wrong_crc_is_still_compared():
    """Print reads no CRC, and a mutated picture has one that is wrong."""
    data = sampled_png(1, 1, 8, 2)
    # The header's CRC: after the signature, its length, its name and its 13 bytes.
    broken = data[:29] + bytes(4) + data[33:]
    assert broken != data
    assert unreferenced(broken) is None


# -- the oracle as the engines call it ---------------------------------------------------


def test_the_oracle_refuses_a_mask_that_masks_nothing(monkeypatch: pytest.MonkeyPatch):
    data = sampled_png(
        2, 1, 1, 0, interlaced=True, extra=chunk(b"tRNS", b"\0\1"), data=b"\0\x80\0\0"
    )
    check("picture", data)
    key = pdf_images._key

    def unscaled(png: pdf_images._Png, name: str, scale: int = 1) -> str:
        return key(png, name)

    monkeypatch.setattr(pdf_images, "_key", unscaled)
    with pytest.raises(OracleError, match="mask"):
        check("picture", data)


def test_the_oracle_checks_what_an_error_says_too(monkeypatch: pytest.MonkeyPatch):
    def refused(data: bytes, media_type: str, name: str) -> pdf_images.Embedded:
        raise RenderError("x" * 5000)

    monkeypatch.setattr("scenet.emit.pdf.embed", refused)
    with pytest.raises(OracleError, match="characters"):
        check("picture", sampled_png(3, 2, 8, 2))
