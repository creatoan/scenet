"""A font that opens and is damaged further in: what fuzzing found, held part by part (#378).

`tests/fuzz_regressions/font/` keeps the fonts themselves, which the oracle replays. This file
says what each part of Scenet makes of them: the probe at load names the part it could not
read, a later read is refused the same way, and print refuses a face it cannot embed in one
line that names it.
"""

import io
import struct
from pathlib import Path
from typing import Any

import pytest
from fontTools.ttLib import TTFont

import scenet.emit.pdf_fonts
from scenet.diagnostics import diagnose_source
from scenet.emit.pdf_fonts import pdf_font
from scenet.errors import MalformedAssetError, RenderError
from scenet.ir import Face
from scenet.solve.text import (
    _PROBED,
    DEFAULT_FONT_PATH,
    EXTENSION_LOOKUP,
    FORMER_FACES,
    FontMetrics,
    _ClassPairs,
)
from tests.borrowed_faces import OTHER_REGULAR

REGRESSIONS = Path(__file__).resolve().parent / "fuzz_regressions" / "font"
#: Opens, and fails when its kerning is first read.
KERNING = (REGRESSIONS / "kerned-or-drawn-after-opening-font-3.ttf").read_bytes()


def _with_a_broken_outline(character: str) -> bytes:
    """Another face, one outline of which says it has more contours than its bytes hold.

    Every outline is where the face says: only reading that one finds it.
    """
    data = bytearray(OTHER_REGULAR.read_bytes())
    font = TTFont(io.BytesIO(bytes(data)))
    index: Any = font["loca"]
    cmap = font.getBestCmap()
    assert cmap is not None
    reader: Any = font.reader
    start = reader.tables["glyf"].offset + index[font.getGlyphID(cmap[ord(character)])]
    data[start : start + 2] = struct.pack(">h", 0x7FFF)
    return bytes(data)


#: Opens, and fails when an outline is first drawn.
OUTLINES = _with_a_broken_outline("H")


def _opened(data: bytes) -> FontMetrics:
    return FontMetrics(Path("fonts/a.ttf"), data=data)


@pytest.mark.parametrize(
    ("data", "part"), [(KERNING, "kerning"), (OUTLINES, "outlines")], ids=["kerning", "outlines"]
)
def test_the_probe_names_the_part_it_could_not_read(data: bytes, part: str):
    with pytest.raises(MalformedAssetError) as raised:
        _opened(data).probe()
    assert raised.value.source == Path("fonts/a.ttf")
    assert str(raised.value).endswith(
        f"not a TrueType or OpenType font that can be drawn: its {part} cannot be read"
    )


def test_a_sound_face_passes_the_probe():
    FontMetrics(OTHER_REGULAR).probe()


@pytest.mark.parametrize("data", [KERNING, OUTLINES], ids=["kerning", "outlines"])
def test_a_document_naming_one_has_the_font_file_finding_at_it(data: bytes):
    (finding,) = diagnose_source(
        "lettering: {font: fonts/a.ttf}\ncast: {alice: {reference: alice}}\n"
        "script: [{say: {by: alice, text: Hello.}}]\n",
        base={"fonts/a.ttf": data},
    )
    assert (finding.rule, finding.path) == ("font-file", ("lettering", "font"))


def _broken_character(metrics: FontMetrics) -> str:
    for character in _PROBED:
        try:
            metrics.glyph_outlines(character)
        except MalformedAssetError:
            return character
    pytest.fail("no character of the probe is drawn broken")


@pytest.mark.parametrize("read", ["glyph_outlines", "glyph_pdf_path"])
def test_a_later_read_of_a_broken_outline_is_refused_alike(read: str):
    """Each on a face opened afresh: fontTools reads a table once, failing or not."""
    character = _broken_character(_opened(OUTLINES))
    with pytest.raises(MalformedAssetError, match=r"its outlines cannot be read$"):
        getattr(_opened(OUTLINES), read)(character)


@pytest.mark.parametrize(
    "reads",
    [("outline", "outline"), ("glyph_pdf_path", "glyph_pdf_path"), ("outline", "glyph_pdf_path")],
)
def test_a_glyph_that_could_not_be_drawn_is_refused_each_time_it_is_asked_for(
    reads: tuple[str, str],
):
    """fontTools fails on a damaged glyph once, then hands back a drawing of what it read.

    A face remembers the glyph it could not draw, so a second compile in the same process,
    or the print emitter after the SVG one, is refused as the first was, never handed that.
    """
    character = _broken_character(_opened(OUTLINES))
    metrics = _opened(OUTLINES)
    for read in reads:
        with pytest.raises(MalformedAssetError, match=r"its outlines cannot be read$"):
            getattr(metrics, read)(character)


def test_a_later_read_of_broken_kerning_is_refused_alike():
    metrics = _opened(KERNING)
    with pytest.raises(MalformedAssetError, match=r"its kerning cannot be read$"):
        metrics.measure("AV", 20)


def _with_a_class_past_its_rows(glyph: str) -> bytes:
    """Source Sans, with one glyph put in a first class its class pairs have no row for.

    The ones it shares a class with (`e`, `egrave`) are kerned as before.
    """
    font = TTFont(FORMER_FACES[Face.REGULAR])
    table: Any = font["GPOS"].table  # fontTools builds its tables at run time
    for lookup in table.LookupList.Lookup:
        for subtable in lookup.SubTable:
            body = subtable.ExtSubTable if lookup.LookupType == EXTENSION_LOOKUP else subtable
            if body.Format == 2 and glyph in body.Coverage.glyphs:
                body.ClassDef1.classDefs[glyph] = len(body.Class1Record)
    out = io.BytesIO()
    font.save(out)
    return out.getvalue()


class TestKerningClassRows:
    """Class rows are read when a pair first needs them; the probe still reads them all."""

    def test_a_class_with_no_row_is_refused_at_the_probe(self):
        """`é` is not among what the probe letters: reading every row is what finds it."""
        assert "\u00e9" not in _PROBED
        damaged = FontMetrics(Path("fonts/a.ttf"), data=_with_a_class_past_its_rows("eacute"))
        with pytest.raises(MalformedAssetError, match=r"its kerning cannot be read$"):
            damaged.probe()

    def test_a_class_with_no_row_is_refused_when_measured(self):
        """Never fontTools' or Python's own exception, half way through a compile."""
        damaged = FontMetrics(Path("fonts/a.ttf"), data=_with_a_class_past_its_rows("eacute"))
        whole = FontMetrics(FORMER_FACES[Face.REGULAR])
        assert damaged.measure("Hello", 20) == whole.measure("Hello", 20)
        with pytest.raises(MalformedAssetError, match=r"its kerning cannot be read$"):
            damaged.measure("Caf\u00e9 V", 20)

    def test_a_row_fonttools_cannot_read_is_refused_at_the_probe(self):
        """Even one no probed pair reaches, which measuring the probe's letters never reads."""
        metrics = FontMetrics(DEFAULT_FONT_PATH)
        _break_a_row_no_probed_pair_reads(metrics)
        metrics.glyph_outlines(_PROBED)
        with pytest.raises(MalformedAssetError, match=r"its kerning cannot be read$"):
            metrics.probe()


class _Unreadable:
    """A class row whose cells fontTools fails to read, as it does on a damaged table."""

    @property
    def Class2Record(self) -> list[object]:  # noqa: N802 -- fontTools' name
        raise ValueError("unpack requires a buffer of 4 bytes")


def _break_a_row_no_probed_pair_reads(metrics: FontMetrics) -> None:
    probed = {
        metrics._cmap[ord(character)] for character in _PROBED if ord(character) in metrics._cmap
    }
    for lookup in metrics._lookups():
        for pairs in lookup:
            if not isinstance(pairs, _ClassPairs):
                continue
            reached = {pairs.first.get(name, 0) for name in probed & pairs.coverage}
            unread = [index for index in range(len(pairs.records)) if index not in reached]
            if unread:
                rows: list[object] = list(pairs.records)
                rows[unread[0]] = _Unreadable()
                pairs.records = rows
                return
    pytest.fail("every class row of the face is reached by a probed pair")


def test_print_refuses_a_face_it_cannot_embed_in_one_line(monkeypatch: pytest.MonkeyPatch):
    def damaged(*_args: object) -> None:
        raise ValueError("fontTools failed somewhere")

    monkeypatch.setattr(scenet.emit.pdf_fonts, "_embedded", damaged)
    metrics = FontMetrics(Path("fonts/a.ttf"), data=OTHER_REGULAR.read_bytes())
    with pytest.raises(RenderError) as raised:
        pdf_font(metrics, "Hi")
    assert str(raised.value) == (
        "fonts/a.ttf cannot be embedded in print: it is a damaged font; build without "
        "--live-text to letter it in outlines"
    )


def _with_fs_type(bits: int) -> FontMetrics:
    font = TTFont(io.BytesIO(OTHER_REGULAR.read_bytes()))
    table: Any = font["OS/2"]  # fontTools builds its tables at run time
    table.fsType = bits
    out = io.BytesIO()
    font.save(out)
    return FontMetrics(Path("a.ttf"), data=out.getvalue())


def test_a_face_embedded_whole_keeps_its_own_name():
    """A face that may not be subset goes in whole, under its own name; a subset is tagged."""
    whole = pdf_font(_with_fs_type(0x0100), "Hi")
    subset = pdf_font(_with_fs_type(0), "Hi")
    assert "+" not in whole.name
    assert subset.name.endswith("+" + whole.name)
