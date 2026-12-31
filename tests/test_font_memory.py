"""A small font cannot take the machine's memory: what it says it holds is counted first.

A table may say it holds far more than its bytes do, name one part of it many times over, or
be packed a thousand times smaller than it is. fontTools takes each at its word: a font of
456 bytes asked it for 31 GiB. Each is counted from the bytes, and refused as too large
before fontTools is asked, so no test here builds what it refuses: fontTools is stopped as
soon as it is asked for more than a bound allows.
"""

import io
import struct
import zlib
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fontTools import cffLib
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont, woff2
from fontTools.ttLib.tables._g_l_y_f import Glyph, GlyphComponent
from fontTools.ttLib.tables.DefaultTable import DefaultTable

from scenet import limits
from scenet.diagnostics import diagnose_source
from scenet.errors import MalformedAssetError
from scenet.solve import text
from scenet.solve.text import (
    MAX_CFF_WORK,
    MAX_GLYPHS,
    MAX_NAME_BYTES,
    MAX_SPARE_PLACES,
    FontMetrics,
    TooLargeError,
)
from tests.test_glyph_bounds import EXTENDED_ALONE, EXTENDED_BESIDE_CLASSIC, READS_EXTENDED
from tests.test_short_outlines import ORDER, _built, _bytes, _changed, _with

WHERE = Path("a.ttf")


class _RanAway(BaseException):
    """fontTools was asked for more than a bound allows. No `Exception`: a face refuses
    whatever its reading raises, and must not take this for a damaged file."""


@pytest.fixture(autouse=True)
def stopped(monkeypatch: pytest.MonkeyPatch) -> None:
    """fontTools, stopped where it would take a count or a packed table at its word."""
    count, unpack = cffLib.readCard32, zlib.decompress

    def counted(file: io.BytesIO) -> int:
        held = count(file)
        if held > MAX_CFF_WORK:
            raise _RanAway
        return held

    def unpacked(data: bytes) -> bytes:
        whole = zlib.decompressobj()
        whole.decompress(data, limits.FONT_BYTES)
        if whole.unconsumed_tail:
            raise _RanAway
        return unpack(data)

    monkeypatch.setattr(cffLib, "readCard32", counted)
    monkeypatch.setattr(zlib, "decompress", unpacked)


def _refused(face: bytes) -> str:
    """What is said of a face that is too large."""
    with pytest.raises(TooLargeError) as raised:
        FontMetrics(WHERE, data=face)
    assert raised.value.source == WHERE
    assert raised.value.rule == "font-file"
    return raised.value.what


# --- places ---------------------------------------------------------------------------------


def _spare_places(count: int, *, size: int = 2) -> Callable[[bytes], bytes]:
    return lambda data: data + data[-size:] * count


def test_a_loca_with_a_few_places_to_spare_is_read():
    assert FontMetrics(WHERE, data=_with("loca", _spare_places(MAX_SPARE_PLACES))).has("b")


def test_a_loca_with_places_for_glyphs_that_are_not_there_is_refused():
    assert _refused(_with("loca", _spare_places(MAX_SPARE_PLACES + 1))) == (
        "its `loca` table has more than 1,024 places to spare"
    )


@pytest.mark.skipif(not READS_EXTENDED, reason="fontTools reads the extended tables from 4.68")
def test_the_extended_table_is_held_to_as_many():
    face = _changed(EXTENDED_BESIDE_CLASSIC, "LOCA", lambda _: bytes(4 * 5_000))
    assert _refused(face) == "its `LOCA` table has more than 1,024 places to spare"


def _extended_glyphs(count: int) -> bytes:
    def said(data: bytes) -> bytes:
        return data[:4] + count.to_bytes(3, "big") + data[7:]

    return _changed(EXTENDED_BESIDE_CLASSIC, "MAXP", said)


def test_an_extended_face_says_it_has_no_more_glyphs_than_the_bound():
    """Three bytes say sixteen million, and each would be given a name."""
    assert _refused(_extended_glyphs(MAX_GLYPHS + 1)) == "it has more than 200,000 glyphs"


def test_one_that_says_as_many_as_the_bound_is_not_refused_for_it(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(text, "MAX_GLYPHS", 3)
    with pytest.raises(TooLargeError, match="more than 3 glyphs"):
        FontMetrics(WHERE, data=_extended_glyphs(4))
    try:
        FontMetrics(WHERE, data=_extended_glyphs(3))
    except TooLargeError as exc:  # pragma: no cover -- the test has failed
        pytest.fail(str(exc))
    except ValueError:
        pass  # Its other tables are of another number of glyphs.


# --- variations and composites --------------------------------------------------------------


def _variable(*, axes: int = 2, instances: int = 0, shared: int = 0) -> bytes:
    """A face that varies along these axes, at places its instances and glyphs share."""
    font = TTFont(io.BytesIO(_bytes(_built("glyf", ORDER))))
    axis = b"wght" + struct.pack(">3i2H", 0, 0, 0, 0, 256)
    named = struct.pack(">2H", 256, 0) + bytes(4 * axes)
    head = struct.pack(">8H", 1, 0, 16, 2, axes, 20, instances, len(named))
    places = 20 + 2 * (len(ORDER) + 1)
    varied = struct.pack(">4HI2HI", 1, 0, axes, shared, places, len(ORDER), 0, places)
    for tag, data in (
        ("fvar", head + axis * axes + named * instances),
        ("gvar", varied + bytes(2 * (len(ORDER) + 1)) + bytes(2 * axes * shared)),
    ):
        table: Any = DefaultTable(tag)
        table.data = data
        font[tag] = table
    return _bytes(font)


def test_the_places_a_variable_face_names_are_counted_together(monkeypatch: pytest.MonkeyPatch):
    face = _variable(axes=2, instances=3, shared=4)
    monkeypatch.setattr(text, "MAX_PLACES", 2 * (3 + 4))
    assert FontMetrics(WHERE, data=face).outline("b") != ""
    monkeypatch.setattr(text, "MAX_PLACES", 2 * (3 + 4) - 1)
    assert _refused(face) == "it names more than 13 places along its axes"


def test_places_glyphs_share_are_refused_before_they_are_read():
    assert _refused(_variable(axes=500, shared=1_001)) == (
        "it names more than 500,000 places along its axes"
    )


def test_the_places_of_an_extended_face_are_counted_too():
    table: Any = DefaultTable("GVAR")
    table.data = struct.pack(">4H", 1, 0, 500, 1_001)
    font = _built("glyf", ORDER)
    font["GVAR"] = table
    assert _refused(_bytes(font)) == "it names more than 500,000 places along its axes"


def _composite(parts: int) -> bytes:
    """A face whose `b` is made of `a` this many times over, six bytes for each part."""
    font = _built("glyf", ORDER)
    more, words = 0x20, 0x02
    part = struct.pack(">HHbb", more | words, ORDER.index("a"), 1, 1)
    last = struct.pack(">HHbb", words, ORDER.index("a"), 1, 1)
    glyphs: Any = font["glyf"]
    whole = struct.pack(">h4h", -1, 0, 0, 200, 300) + part * (parts - 1) + last
    glyphs.glyphs["b"] = Glyph(whole)
    font.recalcBBoxes = False
    return _bytes(font)


def _placed_in_four_bytes(face: bytes) -> bytes:
    """The same face, where its outlines are written in four bytes each and not in two."""
    font = TTFont(io.BytesIO(face), lazy=True)
    halves = struct.unpack(f">{len(ORDER) + 1}H", font.getTableData("loca"))
    whole = struct.pack(f">{len(ORDER) + 1}I", *(2 * half for half in halves))
    wide = _changed(face, "head", lambda data: data[:50] + b"\0\1" + data[52:])
    return _changed(wide, "loca", lambda _: whole)


@pytest.mark.parametrize("wide", [False, True], ids=["two bytes", "four bytes"])
def test_a_composite_glyph_is_read_up_to_its_bound(wide: bool, monkeypatch: pytest.MonkeyPatch):
    face = _composite(2)
    face = _placed_in_four_bytes(face) if wide else face
    size = 10 + 2 * 6
    monkeypatch.setattr(text, "MAX_COMPOSITE_BYTES", size)
    assert FontMetrics(WHERE, data=face).outline("b").count("Z") == 2
    monkeypatch.setattr(text, "MAX_COMPOSITE_BYTES", size - 2)
    assert _refused(face) == f"a composite glyph of it is longer than {size - 2} bytes"


def test_a_glyph_of_contours_is_held_to_no_such_bound(monkeypatch: pytest.MonkeyPatch):
    """However many it says it has: a composite says less than none."""
    font = _built("glyf", ORDER)
    pen = TTGlyphPen(None)
    for _ in range(300):
        pen.moveTo((0, 0))
        pen.lineTo((100, 300))
        pen.lineTo((200, 0))
        pen.closePath()
    glyphs: Any = font["glyf"]
    glyphs["b"] = pen.glyph()
    monkeypatch.setattr(text, "MAX_COMPOSITE_BYTES", 2)
    assert FontMetrics(WHERE, data=_bytes(font)).outline("b").count("Z") == 300


@pytest.mark.skipif(not READS_EXTENDED, reason="fontTools reads the extended tables from 4.68")
def test_a_composite_of_the_extended_table_is_held_to_it(monkeypatch: pytest.MonkeyPatch):
    assert FontMetrics(WHERE, data=EXTENDED_ALONE)
    monkeypatch.setattr(text, "MAX_COMPOSITE_BYTES", 2)
    assert _refused(EXTENDED_ALONE) == "a composite glyph of it is longer than 2 bytes"


def test_places_of_outlines_that_are_not_there_are_left_alone():
    """A face that draws from `CFF ` may keep the table of the other."""
    font = _built("CFF ", ORDER)
    table: Any = DefaultTable("loca")
    table.data = bytes(10)
    font["loca"] = table
    assert FontMetrics(WHERE, data=_bytes(font)).outline("b") != ""


def test_a_composite_of_many_parts_is_refused_before_one_is_read(
    monkeypatch: pytest.MonkeyPatch,
):
    def read(*_: object) -> None:
        raise _RanAway

    monkeypatch.setattr(GlyphComponent, "decompile", read)
    assert _refused(_composite(text.MAX_COMPOSITE_BYTES // 6)).startswith("a composite glyph")


# --- names ----------------------------------------------------------------------------------


def _names(count: int, length: int) -> Callable[[bytes], bytes]:
    """A `name` table whose records all name the same bytes."""

    def table(_: bytes) -> bytes:
        records = struct.pack(">6H", 3, 1, 0x409, 1, length, 0) * count
        return struct.pack(">3H", 0, count, 6 + 12 * count) + records + b"\0A" * (length // 2)

    return table


def test_names_that_share_their_bytes_are_counted_each():
    """65,535 records may each name the same 64 KiB, and each is a copy."""
    length = 65_534
    fits = MAX_NAME_BYTES // length
    assert FontMetrics(WHERE, data=_with("name", _names(fits, length))).has("b")
    assert _refused(_with("name", _names(fits + 1, length))) == (
        "its `name` table spells out more than 4,194,304 bytes"
    )


def test_names_are_read_up_to_the_bound(monkeypatch: pytest.MonkeyPatch):
    face = _with("name", _names(3, 100))
    monkeypatch.setattr(text, "MAX_NAME_BYTES", 300)
    assert FontMetrics(WHERE, data=face).has("b")
    monkeypatch.setattr(text, "MAX_NAME_BYTES", 299)
    assert _refused(face) == "its `name` table spells out more than 299 bytes"


def test_names_are_counted_with_all_that_follows_them(monkeypatch: pytest.MonkeyPatch):
    """What is left of the table is copied to read the next record, whatever it names."""
    table = _names(3, 0)(b"") + bytes(1_000)
    face = _with("name", lambda _: table)
    monkeypatch.setattr(text, "MAX_NAME_COPIED", 3 * len(table))
    assert FontMetrics(WHERE, data=face).has("b")
    monkeypatch.setattr(text, "MAX_NAME_COPIED", 3 * len(table) - 1)
    assert _refused(face) == (
        f"reading the records of its `name` table copies more than {3 * len(table) - 1:,} bytes"
    )


def test_a_face_without_names_is_read():
    font = _built("glyf", ORDER)
    del font["name"]
    assert FontMetrics(WHERE, data=_bytes(font)).has("b")


# --- CFF and CFF2 ---------------------------------------------------------------------------

_OPERATORS = {
    "charset": b"\x0f",
    "ROS": b"\x0c\x1e",
    "CharStrings": b"\x11",
    "Private": b"\x12",
    "Subrs": b"\x13",
    "VarStore": b"\x18",
    "FDArray": b"\x0c\x24",
    "FDSelect": b"\x0c\x25",
}


def _dict(**entries: int | tuple[int, ...]) -> bytes:
    """A CFF dictionary, each number in five bytes so its length never moves."""
    written = b""
    for name, value in entries.items():
        numbers = value if isinstance(value, tuple) else (value,)
        written += b"".join(b"\x1d" + struct.pack(">i", number) for number in numbers)
        written += _OPERATORS[name]
    return written


def _index(items: list[bytes], *, count: int | None = None, wide: str = "I") -> bytes:
    """An INDEX, which may say it holds another number of items than it does.

    Its count is `wide`: four bytes in CFF2, and two, an `H`, in CFF.
    """
    said = struct.pack(f">{wide}", len(items) if count is None else count)
    if not items:
        return said
    ends = [1]
    for item in items:
        ends.append(ends[-1] + len(item))
    return said + b"\x04" + b"".join(struct.pack(">I", end) for end in ends) + b"".join(items)


type _Part = Callable[[int], bytes]

#: A right angle for every glyph, but for `.notdef`: 0 0 rmoveto 100 0 rlineto 0 100 rlineto.
_ANGLE = b"\x8b\x8b\x15\xef\x8b\x05\x8b\xef\x05"


def _glyphs(_: int) -> bytes:
    return _index([_ANGLE] * len(ORDER))


def _cff2(*, subroutines: bytes = _index([]), **parts: _Part) -> bytes:
    """A face whose `CFF2` holds these parts, each made for the place it is laid at."""
    held = {"CharStrings": _glyphs, **parts}
    size = len(_dict(**dict.fromkeys(held, 0)))
    at = 5 + size + len(subroutines)
    places: dict[str, int | tuple[int, ...]] = {}
    body = b""
    for name, part in held.items():
        places[name] = at + len(body)
        body += part(at + len(body))
    table = struct.pack(">3BH", 2, 0, 5, size) + _dict(**places) + subroutines + body
    return _with("CFF2", lambda _: table, "CFF2")


def _cff(
    name: bytes = b"S",
    strings: int = 0,
    subroutines: int = 0,
    *,
    numbered: bool = True,
    **parts: _Part,
) -> bytes:
    """A face whose `CFF ` holds these parts, each made for the place it is laid at."""
    start = _ROS if numbered else _SHARED
    held = {"CharStrings": _ended_glyphs, **parts}
    size = len(_index([_dict(**start, **dict.fromkeys(held, 0))], wide="H"))
    head = b"\x01\x00\x04\x04" + _index([name], wide="H")
    tail = _index([b"xy"] * strings, wide="H") + _index([b""] * subroutines, wide="H")
    places: dict[str, int | tuple[int, ...]] = {}
    body = b""
    for key, part in held.items():
        at = len(head) + size + len(tail) + len(body)
        places[key] = at
        body += part(at)
    table = head + _index([_dict(**start, **places)], wide="H") + tail + body
    return _with("CFF ", lambda _: table, "CFF ")


def _ended_glyphs(_: int) -> bytes:
    """The same outlines in a `CFF `, whose charstrings say where they end."""
    return _index([_ANGLE + b"\x0e"] * len(ORDER), wide="H")


#: What says a `CFF ` has more than one font dictionary: whose glyphs these are.
_ROS = {"ROS": (0, 0, 0)}

#: And what says its glyphs have the first of the names every such face shares.
_SHARED = {"charset": 0}


def _all_named(_: int) -> bytes:
    """A charset that gives every glyph but the first the next number, none a string's."""
    return b"\x02" + struct.pack(">HH", 1_000, len(ORDER) - 2)


def _of_the_first(_: int) -> bytes:
    """An `FDSelect` that gives every glyph the first font dictionary, in one range."""
    return b"\x03" + struct.pack(">HHBH", 1, 0, 0, len(ORDER))


def _dictionaries(
    count: int,
    *,
    subroutines: int | None = None,
    said: int | None = None,
    padding: int = 0,
    wide: str = "I",
) -> _Part:
    """Font dictionaries that all share one private one, and its subroutines."""

    def part(at: int) -> bytes:
        private = b"\x8b\x0a" * (padding // 2)  # one of its widths, said again and again
        if subroutines is not None:
            private += _dict(Subrs=padding + 6)
        shared = at + len(_index([_dict(Private=(0, 0))] * count, wide=wide))
        listed = _index([_dict(Private=(len(private), shared))] * count, count=said, wide=wide)
        return listed + private + _index([b""] * (subroutines or 0), wide=wide)

    return part


def _store(*, data: int = 1, regions: int = 1, axes: int = 1, named: int = 1, items: int = 0):
    """A variation store whose every subtable is the same one."""

    def part(_: int) -> bytes:
        head = struct.pack(">HIH", 1, 8 + 4 * data, data)
        listed = struct.pack(">HH", axes, regions) + b"\0" * (6 * axes * regions)
        shared = struct.pack(">I", len(head) + 4 * data + len(listed)) * data
        table = struct.pack(">3H", items, 0, named) + b"\0" * (2 * named + items * named)
        return struct.pack(">H", 65_535) + head + shared + listed + table

    return part


def _blended(numbers: int, regions: int) -> bytes:
    """A face whose private dictionary blends one number, after others it leaves alone."""
    blend = b"\x8b" * (numbers + 1 + regions) + b"\x8c\x17\x06"  # one of them, as BlueValues

    def dictionaries(at: int) -> bytes:
        shared = at + len(_index([_dict(Private=(0, 0))]))
        return _index([_dict(Private=(len(blend), shared))]) + blend

    def store(at: int) -> bytes:
        """Two subtables, the first of so many regions and the last of none."""
        table = bytearray(_store(data=2, regions=1, named=regions)(at))
        table[14:18] = struct.pack(">I", len(table) - 2)
        return bytes(table) + bytes(6)

    return _cff2(VarStore=store, FDArray=dictionaries, FDSelect=_of_the_first)


@pytest.mark.skipif(not READS_EXTENDED, reason="fontTools reads such a blend from 4.68")
def test_a_blend_is_counted_against_every_region():
    """Each number before it becomes a row as long as the regions are many."""
    assert FontMetrics(WHERE, data=_blended(10, 10)).outline("b") != ""


def test_a_blend_over_many_regions_is_refused():
    assert _refused(_blended(1_000, 1_000)) == PAST


def test_a_dictionary_is_counted_by_its_own_places():
    """The last place of the list runs back to its start, as if the list were empty."""
    size = MAX_CFF_WORK

    def dictionaries(_: int) -> bytes:
        places = struct.pack(">3I", 1, 1 + size, 1)
        return struct.pack(">IB", 2, 4) + places + b"\x8b" * size

    assert _refused(_cff2(FDArray=dictionaries, FDSelect=_of_the_first)) == PAST


def _whole_cff2() -> bytes:
    return _cff2(
        subroutines=_index([b""] * 3),
        VarStore=_store(data=2, regions=3, axes=2, named=2, items=4),
        FDArray=_dictionaries(2, subroutines=5, padding=8),
        FDSelect=_of_the_first,
    )


def _whole_cff(strings: int = 3) -> bytes:
    return _cff(
        name=b"Small",
        strings=strings,
        subroutines=7,
        charset=_all_named,
        FDArray=_dictionaries(2, subroutines=5, padding=8, wide="H"),
        FDSelect=_of_the_first,
    )


#: What both hold: a charstring, and a place in one range, for each glyph; and two font
#: dictionaries of 11 bytes, each with the 14 bytes and 5 subroutines of the private one.
_BOTH = len(ORDER) + (1 + len(ORDER)) + 2 * (256 + 11 + 14 + 5)

#: And what each holds besides: its dictionary's bytes, and its subroutines. The store has 3
#: regions of 2 axes, and names a subtable of 4 items in 2 regions twice; the private bytes count
#: once more for each region a subtable names.
WHOLE = {
    "CFF2": (
        _whole_cff2,
        _BOTH + 26 + 3 + 8 * 3 * (2 + 1) + 2 * (1 + 2 + 4 * (2 + 1)) + 2 * 14 * 2,
    ),
    "CFF": (_whole_cff, _BOTH + 43 + 7),
    "CFF, no strings": (lambda: _whole_cff(strings=0), _BOTH + 43 + 7),
}


@pytest.mark.parametrize("which", WHOLE)
def test_all_that_a_table_holds_is_counted(which: str, monkeypatch: pytest.MonkeyPatch):
    made, counted = WHOLE[which]
    face, tag = made(), which.partition(",")[0]
    monkeypatch.setattr(text, "MAX_CFF_WORK", counted)
    assert FontMetrics(WHERE, data=face).outline("b") != ""
    monkeypatch.setattr(text, "MAX_CFF_WORK", counted - 1)
    assert _refused(face) == f"its `{tag}` table holds more than {counted - 1:,} entries"


PAST = "its `CFF2` table holds more than 1,000,000 entries"
#: More than the bound, spread so that no part is past it alone.
_HALF = MAX_CFF_WORK // 2

CFF2: dict[str, Callable[[], bytes]] = {
    "global subroutines": lambda: _cff2(subroutines=_index([b""], count=2**32 - 1)),
    "charstrings": lambda: _cff2(CharStrings=lambda _: _index([b""], count=2**32 - 1)),
    "font dictionaries": lambda: _cff2(FDArray=_dictionaries(1, said=2**32 - 1)),
    "font dictionaries that are there": lambda: _cff2(FDArray=_dictionaries(4_000)),
    "subroutines each dictionary shares": lambda: _cff2(
        FDArray=_dictionaries(400, subroutines=2_500)
    ),
    "private dictionaries each shares": lambda: _cff2(FDArray=_dictionaries(400, padding=2_500)),
    "subtables that are one": lambda: _cff2(VarStore=_store(data=400, named=2_500)),
    "items that are one": lambda: _cff2(VarStore=_store(data=400, items=2_500)),
    "regions of one axis": lambda: _cff2(VarStore=_store(regions=65_535, axes=1)),
    "axes of a region": lambda: _cff2(VarStore=_store(regions=500, axes=250)),
    "ranges of glyphs that run back": lambda: _cff2(
        FDArray=_dictionaries(1),
        FDSelect=lambda _: (
            b"\x04"
            + struct.pack(">I", 40)
            + struct.pack(">IHIH", 0, 0, 60_000, 0) * 20
            + struct.pack(">I", 4)
        ),
    ),
    "one range of glyphs": lambda: _cff2(
        FDArray=_dictionaries(1), FDSelect=lambda _: b"\x04" + struct.pack(">IIHI", 1, 0, 0, 2**31)
    ),
}


@pytest.mark.parametrize("face", CFF2.values(), ids=list(CFF2))
def test_a_cff2_table_is_counted_before_fonttools_reads_it(face: Callable[[], bytes]):
    assert _refused(face()) == PAST


@pytest.mark.parametrize("shared", [{"subroutines": 2_500}, {"padding": 2_500}])
def test_a_cff_table_is_counted_as_well(shared: dict[str, int]):
    """Two bytes count its lists, and its dictionaries may still share what they hold."""
    face = _cff(charset=_all_named, FDArray=_dictionaries(400, wide="H", **shared))
    assert _refused(face) == PAST.replace("CFF2", "CFF")


def test_a_choice_of_dictionary_for_each_glyph_expands_to_nothing():
    """Its first format is one byte for each glyph: it is no larger than it says."""
    select: _Part = lambda _: b"\x00" + b"\x01" * len(ORDER)  # noqa: E731
    assert FontMetrics(WHERE, data=_cff2(FDArray=_dictionaries(2), FDSelect=select)).has("b")


def _said_again(_: int) -> bytes:
    """A charset that gives every glyph but the first the same number."""
    return b"\x00" + struct.pack(">H", 5) * (len(ORDER) - 1)


def _in_ranges(_: int) -> bytes:
    """The same in the shorter form, a range of one glyph each time."""
    return b"\x01" + struct.pack(">HB", 5, 0) * (len(ORDER) - 1)


@pytest.mark.parametrize("charset", [_said_again, _in_ranges])
def test_names_said_again_are_counted_against_every_glyph(
    charset: _Part, monkeypatch: pytest.MonkeyPatch
):
    """Each is made unique by going through all the names: it grows with their square."""
    fonts = _dictionaries(1, wide="H")
    face = _cff(charset=charset, FDArray=fonts, FDSelect=_of_the_first)
    again = len(ORDER) - 2
    monkeypatch.setattr(text, "MAX_NAME_WORK", again * len(ORDER))
    assert FontMetrics(WHERE, data=face).outline("b") != ""
    monkeypatch.setattr(text, "MAX_NAME_WORK", again * len(ORDER) - 1)
    assert _refused(face) == (
        f"telling the repeated names of its {len(ORDER):,} glyphs apart takes more than "
        f"{again * len(ORDER) - 1:,} steps"
    )


def test_names_said_again_are_counted_by_their_length(monkeypatch: pytest.MonkeyPatch):
    """Each is spelled out again to be made unique."""
    order = [".notdef", "a", "first", "other", "third"]
    same = _changed(
        _bytes(_built("CFF ", order)),
        "CFF ",
        lambda data: data.replace(b"other", b"first").replace(b"third", b"first"),
    )
    monkeypatch.setattr(text, "MAX_NAME_BYTES", 100)
    assert FontMetrics(WHERE, data=same).has("a")

    def unread(_: bytes) -> None:
        """The `name` table, held to the same bound, is no part of this."""

    monkeypatch.setattr(text, "_refuse_long_names", unread)
    monkeypatch.setattr(text, "MAX_NAME_BYTES", 2 * len("first"))
    assert FontMetrics(WHERE, data=same).has("a")
    monkeypatch.setattr(text, "MAX_NAME_BYTES", 2 * len("first") - 1)
    assert _refused(same) == "the repeated names of its glyphs spell out more than 9 bytes"


def test_names_every_such_face_shares_are_not_counted(monkeypatch: pytest.MonkeyPatch):
    """The table says which by a number, where another says where its own names are."""
    monkeypatch.setattr(text, "MAX_NAME_WORK", -1)  # what any count at all is past
    assert FontMetrics(WHERE, data=_cff(numbered=False)).has("b")


def test_names_that_are_strings_are_told_apart_by_what_they_say(
    monkeypatch: pytest.MonkeyPatch,
):
    """Two numbers may name two strings that are the same."""
    monkeypatch.setattr(text, "MAX_NAME_WORK", 0)
    whole = _bytes(_built("CFF ", [".notdef", "a", "first", "other"]))
    assert FontMetrics(WHERE, data=whole).has("a")
    same = _changed(whole, "CFF ", lambda data: data.replace(b"other", b"first"))
    assert _refused(same).startswith("telling the repeated names")


def test_the_parts_of_a_table_are_counted_together():
    subroutines = _index([b""] * 100)
    assert (
        _refused(
            _cff2(
                subroutines=subroutines,
                FDArray=_dictionaries(100, subroutines=_HALF // 100),
                VarStore=_store(data=100, named=_HALF // 100),
            )
        )
        == PAST
    )


def test_it_is_the_finding_at_the_key_that_names_it():
    sent = {"a.ttf": CFF2["global subroutines"]()}
    document = (
        "lettering: {font: a.ttf}\n"
        "cast: {alice: {reference: alice}}\n"
        "script: [{say: {by: alice, text: ab}}]\n"
    )
    (found,) = diagnose_source(document, base=sent)
    assert (found.rule, found.path) == ("font-file", ("lettering", "font"))
    assert f"is too large to letter with: {PAST}" in found.message


# --- web fonts ------------------------------------------------------------------------------


def _packed() -> bytearray:
    font = TTFont(io.BytesIO(_bytes(_built("glyf", ORDER))))
    unread: Any = DefaultTable("zzzz")
    unread.data = bytes(100)
    font["zzzz"] = unread
    font.flavor = "woff"
    out = io.BytesIO()
    font.save(out)
    return bytearray(out.getvalue())


def _with_table(tag: bytes, whole: bytes) -> bytes:
    """A web font, one of its tables other bytes, packed."""
    web, packed = _packed(), zlib.compress(whole, 9)
    for at in range(44, 44 + 20 * int.from_bytes(web[12:14], "big"), 20):
        if bytes(web[at : at + 4]) == tag:
            web[at + 4 : at + 16] = struct.pack(">3I", len(web), len(packed), len(whole))
    web += packed
    web[8:12] = struct.pack(">I", len(web))
    return bytes(web)


def _with_metadata(whole: bytes) -> bytes:
    web, packed = _packed(), zlib.compress(whole, 9)
    web[24:36] = struct.pack(">3I", len(web), len(packed), len(whole))
    web += packed
    web[8:12] = struct.pack(">I", len(web))
    return bytes(web)


UNPACKED = "it unpacks to more than 1,048,576 bytes"


@pytest.fixture
def smaller(monkeypatch: pytest.MonkeyPatch) -> int:
    """A font file of one MiB at most, so that none of 64 has to be made."""
    monkeypatch.setattr(limits, "FONT_BYTES", 2**20)
    return 2**20


def _with_post(whole: bytes) -> bytes:
    return _with_table(b"post", whole)


@pytest.mark.parametrize("made", [_with_post, _with_metadata])
class TestAWebFont:
    """A `WOFF` packs each table, and its metadata, and says how large each is."""

    def test_is_read_as_the_font_it_wraps(self, made: Callable[[bytes], bytes], smaller: int):
        assert FontMetrics(WHERE, data=made(_POST + bytes(smaller // 2))).has("b")

    def test_unpacks_to_no_more_than_a_font_file_may_hold(
        self, made: Callable[[bytes], bytes], smaller: int
    ):
        assert _refused(made(_POST + bytes(smaller))) == UNPACKED

    def test_is_unpacked_no_further_than_that(
        self, made: Callable[[bytes], bytes], smaller: int, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr(text, "_UNPACKED_AT_ONCE", smaller // 4)
        pieces: list[int] = []
        unpack = text._inflated

        def noted(packed: bytes):
            for piece in unpack(packed):
                pieces.append(piece)
                yield piece

        monkeypatch.setattr(text, "_inflated", noted)
        _refused(made(_POST + bytes(8 * smaller)))
        assert max(pieces) <= smaller // 4
        assert smaller < sum(pieces) <= smaller + smaller // 4


#: A `post` table that names no glyph.
_POST = struct.pack(">I", 0x30000) + bytes(28)


def test_the_tables_of_a_web_font_are_added_up(smaller: int):
    """Two tables of six tenths, each of them under the bound."""
    web = bytearray(_with_table(b"post", _POST + bytes(smaller * 6 // 10)))
    again = _with_metadata(bytes(smaller * 6 // 10))
    at = struct.unpack_from(">3I", again, 24)
    packed = again[at[0] : at[0] + at[1]]
    web[24:36] = struct.pack(">3I", len(web), at[1], at[2])
    web += packed
    web[8:12] = struct.pack(">I", len(web))
    assert _refused(bytes(web)) == UNPACKED


def _sharing(web: bytes, over: int) -> bytes:
    """A web font whose table no one reads starts where the first does, and takes as many
    bytes as make them all together `over` more than the file."""
    changed = bytearray(web)
    tables = range(44, 44 + 20 * int.from_bytes(web[12:14], "big"), 20)
    held = sum(struct.unpack_from(">I", web, at + 8)[0] for at in tables)
    last = web.index(b"zzzz")
    (its,) = struct.unpack_from(">I", web, last + 8)
    changed[last + 4 : last + 12] = struct.pack(">2I", 0, len(web) - (held - its) + over)
    return bytes(changed)


def test_tables_that_share_their_packed_bytes_are_refused():
    """Any number of them may name the same ones, which need not unpack to anything."""
    web = bytes(_packed())
    assert FontMetrics(WHERE, data=_sharing(web, 0)).has("b")
    assert _refused(_sharing(web, 1)) == "its packed tables are larger together than the file is"


def test_a_web_font_is_read_up_to_the_bound(monkeypatch: pytest.MonkeyPatch):
    """Its tables, whether packed or too small to be, and its metadata."""
    web = _with_metadata(bytes(500))
    tables = range(44, 44 + 20 * int.from_bytes(web[12:14], "big"), 20)
    sizes = [struct.unpack_from(">2I", web, at + 8) for at in tables]
    assert {packed == whole for packed, whole in sizes} == {True, False}
    whole = 500 + sum(size for _, size in sizes)
    monkeypatch.setattr(limits, "FONT_BYTES", whole)
    assert FontMetrics(WHERE, data=web).has("b")
    monkeypatch.setattr(limits, "FONT_BYTES", whole - 1)
    assert _refused(web) == f"it unpacks to more than {whole - 1:,} bytes"


def test_a_table_that_does_not_unpack_is_left_for_who_reads_it():
    """No one reads this one, and the font was read before it was looked at."""
    web = bytearray(_with_table(b"zzzz", bytes(200)))
    (start,) = struct.unpack_from(">I", web, web.index(b"zzzz") + 4)
    web[start : start + 2] = b"\xff\xff"
    assert FontMetrics(WHERE, data=bytes(web)).has("b")


class _Brotli:
    """Brotli, as fontTools and this ask it, over zlib: the suite does not install it."""

    error = zlib.error

    def __init__(self) -> None:
        self.most = 0

    def Decompressor(self) -> SimpleNamespace:  # noqa: N802 -- its name there
        whole = zlib.decompressobj()

        def process(data: bytes) -> bytes:
            piece = whole.decompress(data)
            self.most = max(self.most, len(piece))
            return piece

        return SimpleNamespace(process=process)

    @staticmethod
    def decompress(_: bytes) -> bytes:
        raise _RanAway


@pytest.fixture
def brotli(monkeypatch: pytest.MonkeyPatch) -> _Brotli:
    stub = _Brotli()
    monkeypatch.setattr(woff2, "haveBrotli", True)
    monkeypatch.setattr(woff2, "brotli", stub, raising=False)
    return stub


def _woff2(tables: bytes = b"", metadata: bytes = b"") -> bytes:
    """As much of a `WOFF2` as is read before it is unpacked: one table, `post`."""
    entry = b"\x07" + b"\x20"  # `post`, and that it holds 32 bytes: a lie
    start = 48 + len(entry)
    head = struct.pack(">4s4sIHHII", b"wOF2", b"\0\1\0\0", 0, 1, 0, 0, len(tables))
    head += struct.pack(">HH5I", 1, 0, start + len(tables), len(metadata), 0, 0, 0)
    return head + entry + tables + metadata


@pytest.mark.parametrize("held", ["tables", "metadata"])
def test_a_woff2_unpacks_to_no_more_either(held: str, smaller: int, brotli: _Brotli):
    assert _refused(_woff2(**{held: zlib.compress(bytes(smaller + 1), 9)})) == UNPACKED
    assert brotli.most < smaller // 16, "it is unpacked a little at a time"
    with pytest.raises(_RanAway):  # Up to the bound, fontTools is asked.
        FontMetrics(WHERE, data=_woff2(**{held: zlib.compress(bytes(smaller), 9)}))


@pytest.mark.usefixtures("brotli")
def test_a_woff2_that_does_not_unpack_is_left_for_fonttools():
    with pytest.raises(_RanAway):
        FontMetrics(WHERE, data=_woff2(tables=b"\xff" * 40))


#: What the web font below holds: two triangles, and a composite glyph of three parts, each its
#: flags, its glyph and two offsets of a byte.
CONTOURS, PARTS = 2, 3 * 6


@pytest.fixture
def web(brotli: _Brotli, monkeypatch: pytest.MonkeyPatch) -> bytes:
    """A whole `WOFF2`, its outlines packed as that format packs them."""

    def compress(data: bytes, mode: object = None) -> bytes:
        return zlib.compress(data, 9)

    monkeypatch.setattr(brotli, "compress", compress, raising=False)
    monkeypatch.setattr(brotli, "decompress", zlib.decompress)
    monkeypatch.setattr(brotli, "MODE_FONT", 0, raising=False)
    font = _built("glyf", ORDER)
    letters: Any = font.getGlyphSet()
    pen = TTGlyphPen(letters)
    pen.addComponent("a", (1, 0, 0, 1, 5, 5))
    pen.addComponent("b", (1, 0, 0, 1, 9, 9))
    pen.addComponent("a", (1, 0, 0, 1, 7, 7))
    glyphs: Any = font["glyf"]
    glyphs["space"] = pen.glyph()
    for name in ("a", "b"):
        glyphs[name].program.fromBytecode(HINTS)
    font.flavor = "woff2"
    return _bytes(font)


#: And how many points; how many bytes the moves between them are, six for each triangle with
#: the length of its hints; and the box of the composite, after four bytes that say which
#: glyphs have one.
POINTS, MOVES, BOXES = 6, 2 * 6, 4 + 8

#: What is copied to go through them, for each glyph; each triangle has three bytes of hints.
HINTS = b"\x01\x02\x03"
COPIED = len(ORDER) * (POINTS + 3 * MOVES + BOXES + 2 * len(HINTS))

WOFF2 = {
    "MAX_WOFF2_CONTOURS": (CONTOURS, "contours"),
    "MAX_WOFF2_POINTS": (POINTS, "points"),
    "MAX_WOFF2_PART_BYTES": (PARTS, "bytes of composite parts"),
    "MAX_WOFF2_COPIED": (COPIED, "bytes to copy"),
}


def test_a_woff2_is_rebuilt_up_to_every_bound(web: bytes, monkeypatch: pytest.MonkeyPatch):
    for bound, (held, _) in WOFF2.items():
        monkeypatch.setattr(text, bound, held)
    face = FontMetrics(WHERE, data=web)
    assert face.outline("b") != ""
    assert face.outline(" ").count("Z") == 3


def _unmarked(web: bytes, tag: str) -> bytes:
    """The same web font, one of its two packed tables said to be as it was."""
    file = io.BytesIO(web)
    reader = woff2.WOFF2Reader(file)
    file.seek(woff2.woff2DirectorySize)
    entries = b""
    for name, entry in reader.tables.items():
        start = file.tell()
        woff2.WOFF2DirectoryEntry().fromFile(file)
        said = web[start : file.tell()]
        if name == tag:
            size = woff2.packBase128(entry.length)
            said = bytes([said[0] | 0xC0]) + size
        entries += said
    changed = bytearray(web[: woff2.woff2DirectorySize] + entries + web[file.tell() :])
    changed[8:12] = struct.pack(">I", len(changed))
    return bytes(changed)


@pytest.mark.parametrize("marked", ["both", "loca"])
@pytest.mark.parametrize("bound", WOFF2)
def test_a_woff2_past_one_is_refused_before_it_is_rebuilt(
    bound: str, marked: str, web: bytes, monkeypatch: pytest.MonkeyPatch
):
    """The table of places alone has the outlines rebuilt, whatever is said of them."""

    def rebuilt(*_: object) -> None:
        raise _RanAway

    held, what = WOFF2[bound]
    monkeypatch.setattr(woff2.WOFF2GlyfTable, "reconstruct", rebuilt)
    monkeypatch.setattr(text, bound, held - 1)
    assert _refused(web if marked == "both" else _unmarked(web, "glyf")) == (
        f"its outlines are packed as WOFF2 with more than {held - 1:,} {what}, too many to "
        "rebuild; use the same face as a TTF or an OTF file"
    )


def test_a_woff2_whose_outlines_are_left_as_they_were_is_not_counted(
    web: bytes, monkeypatch: pytest.MonkeyPatch
):
    """The format allows it, and nothing is then rebuilt."""
    font = TTFont(io.BytesIO(web))
    flavor: Any = font.flavorData
    flavor.transformedTables = set()
    for bound in WOFF2:
        monkeypatch.setattr(text, bound, -1)
    assert FontMetrics(WHERE, data=_bytes(font)).outline("b") != ""


def test_a_woff2_of_postscript_outlines_has_none_to_rebuild(
    web: bytes, monkeypatch: pytest.MonkeyPatch
):
    assert web, "Brotli is stood in for"
    font = _built("CFF ", ORDER)
    font.flavor = "woff2"
    monkeypatch.setattr(text, "MAX_WOFF2_CONTOURS", -1)
    assert FontMetrics(WHERE, data=_bytes(font)).outline("b") != ""


def test_a_woff2_without_brotli_is_no_font(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(woff2, "haveBrotli", False)
    with pytest.raises(MalformedAssetError, match="not a TrueType or OpenType font"):
        FontMetrics(WHERE, data=_woff2(tables=b"any"))
