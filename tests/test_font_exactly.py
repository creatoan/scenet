"""What a font file is read as, and refused for, to the word and the number (#458).

Each face is made in the test, for what the shipped ones are not: an outline short enough to
write out, a letter that comes before its own base in Unicode, no `.notdef`, a table Scenet
leaves alone.
"""

import io
from pathlib import Path
from typing import Any

import pytest
from fontTools.fontBuilder import FontBuilder
from fontTools.misc.psCharStrings import T2CharString
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import getTableClass
from fontTools.ttLib.tables.DefaultTable import DefaultTable

from scenet.errors import MalformedAssetError
from scenet.solve import text
from scenet.solve.text import (
    MAX_GLYPH_WORK,
    ExtendedOutlinesError,
    FontMetrics,
    TooLargeError,
    VariableCompositesError,
    _number,
)

#: One name and no folder: the system writes a path its own way, and Windows with `\\`.
WHERE = Path("a.ttf")


def _triangle(extra: int = 0) -> Any:
    """A side straight up, a curve down and the base, or more points than are wanted."""
    pen = TTGlyphPen(None)
    pen.moveTo((10, 0))
    pen.lineTo((100, 300))
    for index in range(extra):
        pen.lineTo((100, 300 + index % 2))
    pen.qCurveTo((200, 300), (200, 0))
    pen.closePath()
    return pen.glyph()


def _face(
    letters: str,
    *,
    first: str = ".notdef",
    too_large: str = "",
    outlines: str = "glyf",
    cmap: bool = True,
    raw: dict[str, bytes] | None = None,
) -> FontMetrics:
    """A face of these letters, each the same triangle, but for what is asked for."""
    names = {letter: f"g{index}" for index, letter in enumerate(letters)}
    order = [first, *names.values()]
    builder = FontBuilder(1000, isTTF=outlines == "glyf")
    # Or saving it would draw every glyph, through the very tables added below.
    builder.font.recalcBBoxes = False
    builder.setupGlyphOrder(order)
    if cmap:
        builder.setupCharacterMap({ord(letter): name for letter, name in names.items()})
    if outlines == "glyf":
        builder.setupGlyf(
            {name: _triangle(MAX_GLYPH_WORK if name == too_large else 0) for name in order}
        )
    builder.setupHorizontalMetrics(dict.fromkeys(order, (500, 10)))
    builder.setupHorizontalHeader(ascent=800, descent=-200)
    names_of_it = {"familyName": "Small", "styleName": "Regular"}
    builder.setupNameTable(names_of_it)
    if outlines != "glyf":
        drawn = [0, 0, "rmoveto", 100, "hlineto"]
        if outlines == "CFF2":
            builder.setupCFF2({name: T2CharString(program=list(drawn)) for name in order})
        elif outlines == "CFF ":
            ended = [*drawn, "endchar"]
            strings = {name: T2CharString(program=list(ended)) for name in order}
            builder.setupCFF("Small", {}, strings, {})
    builder.setupPost()
    for tag, data in (raw or {}).items():
        table: Any = DefaultTable(tag)
        table.data = data
        builder.font[tag] = table
    out = io.BytesIO()
    builder.save(out)
    return FontMetrics(WHERE, data=out.getvalue())


class TestAFileThatIsNoFont:
    def test_is_refused_by_name_and_in_words(self):
        with pytest.raises(MalformedAssetError) as refused:
            FontMetrics(WHERE, data=b"not a font")
        assert str(refused.value) == ("a.ttf: not a TrueType or OpenType font that can be measured")
        assert (refused.value.source, refused.value.rule) == (WHERE, "font-file")

    def test_or_one_with_no_character_map(self):
        with pytest.raises(MalformedAssetError) as refused:
            _face("a", cmap=False)
        assert str(refused.value) == "a.ttf: font has no usable Unicode character map"
        assert (refused.value.source, refused.value.rule) == (WHERE, "font-file")

    def test_or_one_whose_outlines_are_composed_by_a_table_not_read(self):
        with pytest.raises(VariableCompositesError) as refused:
            _face("a", raw={"VARC": b"\0" * 24})
        assert refused.value.source == WHERE


class TestAnExtendedGlyphTable:
    """Under a fontTools that does not read it, before 4.68, which the range admits."""

    @pytest.fixture(autouse=True)
    def an_older_fonttools(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def table_class(tag: str) -> type:
            return DefaultTable if tag == "GLYF" else getTableClass(tag)

        monkeypatch.setattr(text, "getTableClass", table_class)

    def test_alone_is_refused_by_name(self):
        with pytest.raises(ExtendedOutlinesError) as refused:
            _face("a", outlines="none", raw={"GLYF": b"\0"})
        assert refused.value.source == WHERE

    @pytest.mark.parametrize("outlines", ["glyf", "CFF ", "CFF2"])
    def test_beside_outlines_that_are_read_is_left_aside(self, outlines: str):
        assert _face("a", outlines=outlines, raw={"GLYF": b"\0"}).has("a")


def test_a_face_whose_first_glyph_has_another_name_gives_a_missing_letter_no_room():
    face = _face("a", first="zero")
    assert face.measure("a", 10.0) == 5.0
    assert face.measure("b", 10.0) == 0.0


class TestALetterAndItsMarks:
    def test_is_the_one_that_takes_the_most_of_them(self):
        """And not the last in Unicode: iota with both comes before iota with the first alone."""
        written = "\u03b9\u0308\u0301"
        assert _face("\u03b9\u03ca\u0390").letters(written) == ("\u0390", "", "")

    def test_takes_one_drawn_across_it(self):
        assert _face("=\u2260").letters("=\u0338") == ("\u2260", "")


class TestAGlyphTooLarge:
    def test_is_refused_in_the_same_words_each_time(self):
        face = _face("ab", too_large="g0")
        said: list[str] = []
        for _ in range(2):
            with pytest.raises(TooLargeError) as refused:
                face.outline("a")
            said.append(str(refused.value))
        why = "one contour of a glyph of it has more than 3,000 points"
        assert said == [f"a.ttf: this font is too large to letter with: {why}"] * 2
        assert face.outline("b")

    def test_is_said_to_be_the_one_of_no_letter_when_it_is_the_missing_glyph(self):
        face = _face("a", too_large=".notdef")
        assert face.unbounded("a") is None
        found = face.unbounded("a", notdef=True)
        assert found is not None
        assert found[0] == ""


class TestALetterInPrint:
    def test_is_the_same_outline_in_pdf_operators(self):
        """The quadratic curve written as the cubic that draws it: two thirds of the way."""
        assert _face("a").glyph_pdf_path("a") == ("10 0 m 100 300 l 166.67 300 200 200 200 0 c h")

    @pytest.mark.parametrize(
        ("value", "written"),
        [
            (0.0, "0"),
            (-0.001, "0"),
            (0.5, "0.5"),
            (-0.25, "-0.25"),
            (12.0, "12"),
            (300.0, "300"),
            (166.6667, "166.67"),
        ],
    )
    def test_has_its_numbers_to_a_hundredth_and_no_longer(self, value: float, written: str):
        assert _number(value) == written
