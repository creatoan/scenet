"""What a face's tables are counted as, where only one shape of table shows it (#458).

`tests/test_kerning_bounds.py` and `tests/test_glyph_bounds.py` hold the bounds; these are the
tables where a count, or how far a table is read, could be wrong and every other face agree.
"""

import io
import struct
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fontTools.fontBuilder import FontBuilder
from fontTools.misc.psCharStrings import T2CharString
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables.DefaultTable import DefaultTable

from scenet.solve.text import (
    MAX_GLYPH_NESTING,
    MAX_GLYPH_WORK,
    ExtendedOutlinesError,
    FontMetrics,
    TooLargeError,
    VariableCompositesError,
    _count_legacy,
    _Expansion,
    _KerningWork,
    _made_of,
    _Measured,
    load_metrics,
)
from tests.test_glyph_bounds import EXTENDED_BESIDE_CLASSIC
from tests.test_kerning_bounds import (
    EACH,
    _apple_subtable,
    _counted,
    _coverage,
    _font,
    _kern,
    _long_kern,
    _one,
    _pair1,
    _pairs_of,
    _sized,
    _subtable,
    _u16,
    _unknown,
)

WHERE = Path("a.ttf")


@pytest.mark.parametrize("error", [VariableCompositesError, ExtendedOutlinesError])
def test_a_refusal_carries_the_font_and_its_rule(
    error: type[VariableCompositesError | ExtendedOutlinesError],
):
    refused = error(source=WHERE)
    assert (refused.rule, refused.source) == ("font-file", WHERE)
    assert str(refused) == f"a.ttf: this font {error.why}"


def test_a_letter_unicode_made_later_is_not_composed():
    """Balinese came with Unicode 5.0: lettered as it is written, whatever Python runs."""
    assert _made_of("\N{BALINESE LETTER AKARA}", "\N{BALINESE VOWEL SIGN TEDUNG}") is None
    assert _made_of("e", "\N{COMBINING ACUTE ACCENT}") == "\N{LATIN SMALL LETTER E WITH ACUTE}"


def test_the_first_of_the_marks_is_taken_as_any_other():
    """The grave accent, with nothing after it in Unicode anywhere in the text."""
    letters = load_metrics().letters("a\N{COMBINING GRAVE ACCENT}")
    assert letters == ("\N{LATIN SMALL LETTER A WITH GRAVE}", "")


class TestKerning:
    def test_a_format_nothing_letters_is_not_read_even_to_find_it_cut_short(self):
        FontMetrics(data=_one(_u16(3))).probe()

    def test_the_device_of_the_last_of_records_that_hold_nothing_else(self):
        one, two = _sized((9, 9, 1), (9, 12, 1))
        pairs = _pairs_of([[2, one], [2, two]])
        counted = _counted(_one(_pair1(_coverage(1), [pairs], formats=0x40)))
        assert counted == 1 + 2 * EACH + 1 + 2 + 1 + (1 + 1) + (1 + 4)

    def test_a_subtable_nobody_reads_does_not_hide_the_next(self):
        kerned = FontMetrics(data=_font(_kern(_unknown(), _subtable(1)), "kern"))
        alone = FontMetrics(data=_font(_kern(_unknown()), "kern"))
        assert kerned.kerning("A", "V") == -0.01
        assert alone.kerning("A", "V") == 0


#: A legacy `kern` table, and what it counts: each subtable, and the pairs of a format 0 one.
LEGACY: dict[str, tuple[Callable[[], bytes], int]] = {
    "Apple's, with bytes after its last subtable": (
        lambda: _long_kern(0, _apple_subtable(2)) + bytes(40),
        EACH + 2,
    ),
    "a long header whose second number is 256": (
        # Not Apple's 1.0: each subtable ends where OpenType's header says
        lambda: _long_kern(0x0100, _apple_subtable(2, high=7), _apple_subtable(3)),
        2 * EACH + 2 + 3,
    ),
    "Apple's, with a subtable longer than two bytes can say": (
        lambda: _long_kern(
            0,
            struct.pack(">LBBH", 65_536 + 8, 0, 9, 0) + bytes(65_536),
            _apple_subtable(3),
        ),
        2 * (EACH + (8 + 65_536 + 8 + 8 + 8 + 18) // 256) + 3,
    ),
    "fewer subtables than it says": (
        # fontTools refuses it, as no more than a damaged font
        lambda: _u16(0, 65_535) + _subtable(1),
        EACH + 1,
    ),
}


@pytest.mark.parametrize("name", LEGACY)
def test_a_legacy_table_counts(name: str):
    table, count = LEGACY[name]
    work = _KerningWork()
    _count_legacy(table(), work)
    assert work.total == count


def _glyphs(shapes: dict[str, Any]) -> TTFont:
    builder = FontBuilder(1000, isTTF=True)
    builder.setupGlyphOrder(list(shapes))
    builder.setupGlyf(shapes)
    return builder.font


def test_parts_may_nest_to_the_bound_and_end_in_a_blank_glyph():
    """The blank one is as deep as it is met, and adds no depth of its own."""

    def nested(levels: int) -> TTFont:
        shapes: dict[str, Any] = {f"g{levels}": TTGlyphPen(None).glyph()}
        for level in reversed(range(levels)):
            pen = TTGlyphPen(dict.fromkeys(shapes))
            pen.addComponent(f"g{level + 1}", (1, 0, 0, 1, 0, 0))
            shapes[f"g{level}"] = pen.glyph()
        return _glyphs(shapes)

    assert _Expansion(nested(MAX_GLYPH_NESTING)).check("g0") == MAX_GLYPH_NESTING
    with pytest.raises(TooLargeError):
        _Expansion(nested(MAX_GLYPH_NESTING + 1)).check("g0")


def test_an_extended_table_fonttools_left_as_bytes_is_not_what_is_counted():
    """As a fontTools below 4.68 leaves it: it draws the classic table, so that is counted."""
    font = TTFont(io.BytesIO(EXTENDED_BESIDE_CLASSIC))
    classic = font["glyf"]
    name = next(name for name in font.getGlyphOrder() if classic[name].numberOfContours > 0)
    raw = DefaultTable("GLYF")
    raw.data = font.getTableData("GLYF")
    font["GLYF"] = raw
    assert _Expansion(font).check(name) >= len(classic[name].coordinates)


def _strings(*programs: list[int | str]) -> list[T2CharString]:
    """A charstring and the subroutines it calls, each as bytes nobody has read yet."""
    # What a charstring reads of its font: its subroutines, and two widths.
    private: Any = SimpleNamespace(nominalWidthX=0, defaultWidthX=0, Subrs=[])
    strings: list[T2CharString] = []
    for program in programs:
        written = T2CharString(program=list(program), private=private, globalSubrs=[])
        written.compile()
        strings.append(T2CharString(bytecode=written.bytecode, private=private, globalSubrs=[]))
    private.Subrs = strings[1:]
    return strings


def _padded(string: T2CharString, stems: int) -> None:
    """The same charstring after so many empty hints, of a byte each."""
    held = string.bytecode
    assert held is not None
    string.bytecode = b"\x01" * stems + held


def _call(index: int) -> list[int | str]:
    return [index - 107, "callsubr"]


class TestACharstring:
    """Counted by its length before it is read: at least a token for every eight bytes."""

    def test_too_long_for_the_bound_is_refused_unread(self):
        (long,) = _strings(["endchar"])
        _padded(long, 8 * (MAX_GLYPH_WORK + 1))
        with pytest.raises(TooLargeError):
            _Measured(long).execute(long)
        assert long.needsDecompilation()

    @pytest.mark.parametrize("depth", [2, 3])
    def test_is_added_to_those_that_call_it_before_it_is_read(self, depth: int):
        """No one of them is past the bound, nor all but the last: that one is not read."""
        calls = [[*_call(level), "return"] for level in range(depth - 1)]
        strings = _strings(*calls, ["return"])
        for string in strings:
            _padded(string, 8 * (MAX_GLYPH_WORK // depth + 1))
        with pytest.raises(TooLargeError):
            _Measured(strings[0]).execute(strings[0])
        assert strings[-1].needsDecompilation()

    def test_that_has_returned_is_no_longer_running(self):
        """Three calls of one subroutine, together within the bound."""
        third = MAX_GLYPH_WORK // 3 - 100
        main, called = _strings([*_call(0), *_call(0), *_call(0), "endchar"], ["return"])
        _padded(called, third)
        run = _Measured(main)
        run.execute(main)
        assert run.work == 1 + 7 + 3 * (1 + third + 1)
