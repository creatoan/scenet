"""Kerning tables may expand to only so much: a small font cannot name hours of pairs.

A GPOS table reaches its parts by offsets, so one subtable can be named thirty thousand
times; a class table of 65,535 by 65,535 cells that move nothing takes no bytes; and a
range of six bytes names 65,536 glyphs. Each such way is built here, byte by byte, as a
font of a few kilobytes. Nothing is timed: what fontTools is asked to make is counted, and
a count that runs away stops the test, which without the bound it would do before its
first minute.
"""

import importlib
import io
import struct
from collections.abc import Callable
from typing import Any

import pytest
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables import otBase, otTables
from fontTools.ttLib.tables.DefaultTable import DefaultTable
from fontTools.ttLib.tables.otData import otData

from scenet import Font
from scenet.diagnostics import diagnose_source
from scenet.errors import MalformedAssetError
from scenet.ir import Face
from scenet.solve import text
from scenet.solve.text import (
    MAX_KERNING_WORK,
    SHIPPED_FACES,
    FontMetrics,
    TooLargeError,
    _gpos_kerning,
    _KerningWork,
)

# fontTools' converters import its tables back, so `otTables` is imported first, above.
converters = importlib.import_module("fontTools.ttLib.tables.otConverters")
assert otTables.__name__

#: What a lookup or a subtable counts.
EACH = 256


def _u16(*values: int) -> bytes:
    return struct.pack(f">{len(values)}H", *values)


def _u24(*values: int) -> bytes:
    return b"".join(value.to_bytes(3, "big") for value in values)


def _offsets(head: bytes, children: list[bytes]) -> bytes:
    """`head`, one 16-bit offset to each child, then each distinct child written once."""
    start = len(head) + 2 * len(children)
    at: dict[bytes, int] = {}
    body = b""
    for child in children:
        if child not in at:
            at[child] = start + len(body)
            body += child
    return head + _u16(*(at[child] for child in children)) + body


def _coverage(*glyphs: int) -> bytes:
    return _u16(1, len(glyphs), *glyphs)


def _ranges(count: int) -> bytes:
    """A coverage of `count` ranges, each of every glyph there can be."""
    return _u16(2, count) + _u16(0, 65535, 0) * count


def _class_ranges(count: int, held: int = 1) -> bytes:
    return _u16(2, count) + _u16(0, 65535, held) * count


def _pair_set(pairs: int, value: bytes = b"") -> bytes:
    value = value or _u16(0xFFF6)  # -10
    return _u16(pairs) + b"".join(_u16(2) + value for _ in range(pairs))


def _pair1(coverage: bytes, sets: list[bytes], formats: int = 4, second: int = 0) -> bytes:
    """Pairs listed one by one: the coverage follows the pair sets."""
    body = _offsets(_u16(1, 0, formats, second, len(sets)), sets)
    return body[:2] + _u16(len(body)) + body[4:] + coverage


def _pair2(
    coverage: bytes,
    cells: tuple[int, int],
    *,
    formats: int = 0,
    second: int = 0,
    records: bytes = b"",
    classes: bytes = _u16(2, 0),
    after: bytes = b"",
) -> bytes:
    """Pairs by class: header, the class records, the coverage, the class definition."""
    cover = 16 + len(records)
    first = cover + len(coverage)
    head = _u16(2, cover, formats, second, first, first, *cells)
    return head + records + coverage + classes + after


def _extension(subtable: bytes) -> bytes:
    return _u16(1, 2) + struct.pack(">L", 8) + subtable


def _lookup(subtables: list[bytes], kind: int = 2) -> bytes:
    return _offsets(_u16(kind, 0, len(subtables)), subtables)


def _gpos(
    lookups: list[bytes],
    *,
    listed: list[int] | None = None,
    features: list[int] | None = None,
    records: int = 1,
) -> bytes:
    """A GPOS table: `latn` turns on the features, every one the same `kern` feature.

    `listed` is what the feature lists of its lookups, `features` which records the script
    names, and `records` how many records there are, all of one table.
    """
    listed = list(range(len(lookups))) if listed is None else listed
    features = [0] if features is None else features
    language = _u16(0, 0xFFFF, len(features), *features)
    scripts = _u16(1) + b"latn" + _u16(8) + _u16(4, 0) + language
    feature = _u16(0, len(listed), *listed)
    feature_list = _u16(records) + (b"kern" + _u16(2 + 6 * records)) * records + feature
    lookup_list = _offsets(_u16(len(lookups)), lookups)
    head = _u16(1, 0, 10, 10 + len(scripts), 10 + len(scripts) + len(feature_list))
    return head + scripts + feature_list + lookup_list


#: The names of the glyphs: `.notdef`, the letter A and the letter V.
HONEST = [".notdef", "A", "V"]

#: fontTools turns the id at each end of a range into the glyph's name and the name back. An
#: id the font has no glyph of is named `glyph60000`, say, and a glyph really called that is
#: the one the name leads back to: here the range from 60,000 to 60,001 runs from 1 to 60,001.
STRETCHED = [".notdef", "glyph60000", "V"]


def _font(
    table: bytes, tag: str = "GPOS", order: list[str] = HONEST, *, cff: bool = False
) -> bytes:
    """A font of the letters A and V whose `tag` table is these bytes."""
    builder = FontBuilder(1000, isTTF=not cff)
    builder.setupGlyphOrder(order)
    builder.setupCharacterMap({ord("A"): order[1], ord("V"): order[2]})
    if cff:
        charstrings = {name: T2CharStringPen(500, None).getCharString() for name in order}
        builder.setupCFF("Heavy", {}, charstrings, {})
    else:
        builder.setupGlyf({name: TTGlyphPen(None).glyph() for name in order})
    builder.setupHorizontalMetrics(dict.fromkeys(order, (500, 0)))
    builder.setupHorizontalHeader(ascent=800, descent=-200)
    builder.setupNameTable({"familyName": "Heavy", "styleName": "Regular"})
    builder.setupOS2()
    builder.setupPost()
    raw = DefaultTable(tag)
    raw.data = table
    builder.font[tag] = raw
    out = io.BytesIO()
    builder.save(out)
    return out.getvalue()


def _one(subtable: bytes, order: list[str] = HONEST, *, cff: bool = False) -> bytes:
    return _font(_gpos([_lookup([subtable])]), order=order, cff=cff)


def _device(start: int, end: int) -> bytes:
    """A hinting device table: two bits a size, from `start` to `end`."""
    return _u16(start, end, 1) + bytes(2 * ((end - start) // 8 + 1))


def _hinted_pairs(pairs: int) -> bytes:
    """A pair set each of whose records names one device table of every size."""
    at = 2 + 6 * pairs
    return _u16(pairs) + _u16(2, 0xFFF6, at) * pairs + _device(0, 65535)


def _hinted_cells(cells: int) -> bytes:
    """Class cells, each naming one device table of every size."""
    cover, empty = _coverage(1), _u16(2, 0)
    at = 16 + 4 * cells + len(cover) + len(empty)
    return _pair2(
        cover,
        (1, cells),
        formats=0x44,
        records=_u16(0xFFF6, at) * cells,
        after=_device(0, 65535),
    )


def _few_cells() -> bytes:
    """Three rows of three class cells, each of eight fields naming one device of every size.

    So few that fontTools reads them, devices and all, as soon as it is asked for anything.
    """
    cover, empty = _coverage(1), _u16(2, 0)
    at = 16 + 9 * 16 + len(cover) + len(empty)
    return _pair2(
        cover,
        (3, 3),
        formats=0xF0,
        second=0xF0,
        records=_u16(*[at] * 72),
        after=_device(0, 65535),
    )


def _few_far_cells() -> bytes:
    """The same cells in format 4, which nothing letters."""
    cover, empty = _coverage(1), _u16(2, 0)
    at = 22 + 9 * 16 + len(cover) + len(empty)
    head = _u16(4) + struct.pack(">L", 22 + 9 * 16) + _u16(0xF0, 0xF0)
    head += struct.pack(">LL", at - len(empty), at - len(empty)) + _u16(3, 3)
    return head + _u16(*[at] * 72) + cover + empty + _device(0, 65535)


def _apple_kern(tables: int, length: int = 0) -> bytes:
    """Apple's `kern`: as many subtables as it says, each of a length it says."""
    head = struct.pack(">LL", 0x00010000, tables)
    return head + struct.pack(">LBBH", length, 0, 9, 0)


def _format0(pairs: int) -> bytes:
    """A format 0 `kern` subtable's body: the pair A V said over and over."""
    return _u16(pairs, 0, 0, 0) + _u16(1, 2, 0xFFF6) * pairs


def _subtable(pairs: int) -> bytes:
    """OpenType's subtable of format 0, horizontal."""
    body = _format0(pairs)
    return _u16(0, 6 + len(body), 0x0001) + body


def _apple_subtable(pairs: int, high: int = 0) -> bytes:
    """Apple's subtable of format 0: `high` is the upper half of its four-byte length, which
    OpenType's header reads as a version of its own."""
    body = _format0(pairs)
    return struct.pack(">HHBBH", high, 8 + len(body), 0, 0, 0) + body


def _unknown(payload: bytes = b"") -> bytes:
    """A subtable of a format nobody reads: nine."""
    return _u16(0, 6 + len(payload), 0x0900) + payload


def _kern(*subtables: bytes) -> bytes:
    return _u16(0, len(subtables)) + b"".join(subtables)


def _long_kern(minor: int, *subtables: bytes) -> bytes:
    """A header of two four-byte numbers: Apple's version 1.0, when `minor` is 0."""
    return _u16(1, minor) + struct.pack(">L", len(subtables)) + b"".join(subtables)


HOSTILE: dict[str, Callable[[], bytes]] = {
    "one subtable named many times": lambda: _font(
        _gpos([_lookup([_pair1(_coverage(1), [_pair_set(200)])] * 30_000)])
    ),
    "one pair set named many times": lambda: _one(
        _pair1(_coverage(*[1] * 3_000), [_pair_set(3_000)] * 3_000)
    ),
    "class cells of no size": lambda: _one(_pair2(_coverage(1), (65535, 65535))),
    "class rows of no cells": lambda: _font(
        _gpos([_lookup([_pair2(_coverage(1), (65535, 0))] * 100)])
    ),
    "full coverage ranges": lambda: _one(_pair2(_ranges(5_000), (1, 1))),
    "full class ranges": lambda: _one(_pair2(_coverage(1), (1, 1), classes=_class_ranges(5_000))),
    "coverage of 24-bit ranges": lambda: _one(
        _pair2(_u16(4) + _u24(1) + _u24(0, 0xFFFFFF, 0), (1, 1))
    ),
    "classes of 24-bit ranges": lambda: _one(
        _pair2(_coverage(1), (1, 1), classes=_u16(4) + _u24(1, 0, 0xFFFFFF) + _u16(1))
    ),
    "a feature named many times": lambda: _font(
        _gpos([_lookup([])], listed=[0] * 14_000, features=[0] * 14_000)
    ),
    "many features of one table": lambda: _font(
        _gpos([_lookup([])], listed=[0] * 14_000, features=list(range(2_000)), records=2_000)
    ),
    "many lookups of many subtables": lambda: _font(
        _gpos([_lookup([_pair1(_coverage(1), [_pair_set(0)])] * 5_000)] * 5_000)
    ),
    "lookups of another type": lambda: _font(
        _gpos([_lookup([_u16(1, 6, 0) + _coverage(1)] * 5_000, kind=1)] * 5_000)
    ),
    "subtables behind an extension": lambda: _font(
        _gpos([_lookup([_extension(_pair2(_coverage(1), (65535, 65535)))], kind=9)])
    ),
    "a hinted pair's device, many times": lambda: _one(
        _pair1(_coverage(1), [_hinted_pairs(2_000)], formats=0x44)
    ),
    "a hinted cell's device, many times": lambda: _one(_hinted_cells(2_000)),
    "a few cells naming large devices": lambda: _one(_few_cells()),
    "coverage ranges a glyph's name stretches": lambda: _one(
        _pair2(_u16(2, 200) + _u16(60_000, 60_001, 0) * 200, (1, 1)), STRETCHED
    ),
    "a 24-bit range a glyph's name stretches": lambda: _one(
        _pair2(_u16(4) + _u24(1) + _u24(16_000_000, 16_000_001, 0), (1, 1)),
        [".notdef", "glyph16000000", "V"],
    ),
    "class ranges a glyph's name stretches": lambda: _one(
        _pair2(_coverage(1), (2, 2), classes=_u16(2, 20) + _u16(60_000, 60_001, 1) * 20),
        STRETCHED,
    ),
    "a legacy table of endless subtables": lambda: _font(_apple_kern(0xFFFFFFFF), "kern"),
    "a legacy table copied many times over": lambda: _font(
        _apple_kern(0xFFFFFFFF, 1) + bytes(1_000_000), "kern"
    ),
}


class _RanAway(BaseException):
    """fontTools was asked for far more than the bound allows. Not an `Exception`: the face
    refuses whatever an expansion raises, and must not take this for a damaged table."""


@pytest.fixture
def made(monkeypatch: pytest.MonkeyPatch) -> dict[str, int]:
    """Every way fontTools makes much from little in a GPOS table, counted."""
    counts = {"glyph names": 0, "value records": 0, "device sizes": 0}

    def watch(owner: Any, name: str, key: str, size: Callable[..., int]) -> None:
        real = getattr(owner, name)

        def counted(*args: Any) -> Any:
            counts[key] += size(*args)
            if counts[key] > MAX_KERNING_WORK:
                raise _RanAway(key)
            return real(*args)

        monkeypatch.setattr(owner, name, counted)

    def names(*args: Any) -> int:
        return len(args[1])

    def one(*_args: Any) -> int:
        return 1

    def sizes(*args: Any) -> int:
        table: dict[str, int] = args[3]
        return table["EndSize"] - table["StartSize"] + 1

    watch(TTFont, "getGlyphNameMany", "glyph names", names)
    watch(otBase.ValueRecordFactory, "readValueRecord", "value records", one)
    watch(converters.DeltaValue, "read", "device sizes", sizes)
    return counts


@pytest.mark.parametrize("name", HOSTILE)
def test_a_heavy_table_is_refused(name: str, made: dict[str, int]):
    with pytest.raises(MalformedAssetError) as refused:
        Font.from_bytes(HOSTILE[name]())
    assert refused.value.rule == "font-file"
    assert str(refused.value) == (
        "this font is too large to letter with: its kerning tables expand to more than "
        f"{MAX_KERNING_WORK:,} entries"
    )


def test_the_finding_is_at_the_key_that_names_it(tmp_path: Any):
    (tmp_path / "fonts").mkdir()
    (tmp_path / "fonts" / "a.ttf").write_bytes(HOSTILE["class cells of no size"]())
    source = (
        "cast: {a: {reference: alice}}\n"
        "lettering: {font: {regular: fonts/a.ttf}}\n"
        "script: [{say: {by: a, text: AV}}]\n"
    )
    [finding] = diagnose_source(source, base=tmp_path)
    assert (finding.rule, finding.path) == ("font-file", ("lettering", "font", "regular"))
    assert "its kerning tables expand to more than" in finding.message


def test_it_is_refused_each_time_it_is_asked(tmp_path: Any):
    (tmp_path / "a.ttf").write_bytes(HOSTILE["full coverage ranges"]())
    metrics = FontMetrics(tmp_path / "a.ttf")
    for _ in range(3):
        with pytest.raises(TooLargeError) as refused:
            metrics.kerning("A", "V")
        assert str(refused.value) == (
            f"{tmp_path / 'a.ttf'}: this font is too large to letter with: its kerning "
            f"tables expand to more than {MAX_KERNING_WORK:,} entries"
        )


def _counted(data: bytes) -> int:
    work = _KerningWork()
    font = TTFont(io.BytesIO(data), lazy=True)
    if not _gpos_kerning(font, work):
        text._legacy_kerning(font, work)
    return work.total


def _sized(*ends: tuple[int, int, int]) -> list[bytes]:
    """A device table for each `(start, end, format)`, with room for its sizes."""
    return [_u16(*end) + bytes(16) for end in ends]


def _records(at: int, rows: list[list[int | bytes]]) -> tuple[list[bytes], bytes]:
    """Each row's fields, a device in one written as its offset, and the devices after them.

    `at` is where the devices start, from where the offsets are counted.
    """
    devices = b""
    written: list[bytes] = []
    for row in rows:
        fields = b""
        for field in row:
            if isinstance(field, bytes):
                fields += _u16(at + len(devices))
                devices += field
            else:
                fields += _u16(field)
        written.append(fields)
    return written, devices


def _pairs_of(rows: list[list[int | bytes]]) -> bytes:
    """A pair set of these records, each a second glyph and the fields of both values."""
    length = 2 + sum(2 * len(row) for row in rows)
    written, devices = _records(length, rows)
    return _u16(len(rows)) + b"".join(written) + devices


def _every_device() -> bytes:
    """All eight fields of the first value, and two device fields of the second."""
    one, two, four, eight, sixteen, more = _sized(
        (9, 9, 1), (9, 10, 1), (9, 12, 1), (9, 16, 1), (9, 24, 1), (9, 40, 1)
    )
    return _pairs_of([[2, 7, 7, 7, 7, one, two, four, eight, sixteen, more]])


def _two_pairs() -> bytes:
    """Two records of XAdvance and its device, then the second value's device alone."""
    two, four, eight = _sized((9, 10, 1), (9, 12, 1), (9, 16, 1))
    return _pairs_of([[2, 7, two, four], [2, 7, 0, eight]])


def _hinted(cells: int) -> bytes:
    """A class row of `cells` cells: XAdvance and its device, then the second value's."""
    cover, empty = _coverage(1), _u16(2, 0)
    one, two, four, none = _sized((9, 9, 1), (9, 10, 1), (9, 12, 1), (12, 9, 1))
    rows: list[list[int | bytes]] = [[7, one, two], [7, four, none]]
    at = 16 + 2 * 3 * cells + len(cover) + len(empty)
    written, devices = _records(at, rows[:cells])
    return _pair2(
        cover, (1, cells), formats=0x44, second=0x40, records=b"".join(written), after=devices
    )


def _formats() -> bytes:
    """Five pairs, each naming a device of another format, and the last an empty one."""
    named = _sized((9, 11, 1), (9, 11, 2), (9, 11, 3), (9, 11, 0x8000), (11, 8, 1))
    return _pair1(_coverage(1), [_pairs_of([[2, 7, each] for each in named])], formats=0x44)


#: What one class-pair subtable of one glyph and no classes counts beside its coverage.
_BASE = 1 + 2 * EACH + 2

#: A font of each shape a table can take, and what it counts: each lookup the feature lists
#: once, then what each holds.
SOUND: dict[str, tuple[Callable[[], bytes], int]] = {
    "listed pairs": (
        # the list, lookup and subtable, one pair set, its two pairs, one glyph covered
        lambda: _one(_pair1(_coverage(1), [_pair_set(2)])),
        1 + 2 * EACH + 1 + 2 + 1,
    ),
    "class pairs": (
        # two rows of three cells and the rows themselves; a glyph covered; in each of the
        # two class definitions, here one table, a range and the three glyphs it names
        lambda: _one(
            _pair2(
                _coverage(1),
                (2, 3),
                formats=4,
                records=_u16(*[0xFFF6] * 6),
                classes=_u16(2, 1, 0, 2, 1),
            )
        ),
        1 + 2 * EACH + 2 * 4 + 1 + 2 * (1 + 3),
    ),
    "class zero ranges": (
        # fontTools names no glyph for a range of class 0: only the range counts
        lambda: _one(_pair2(_coverage(1), (1, 1), classes=_class_ranges(1, held=0))),
        1 + 2 * EACH + 2 + 1 + 2 * 1,
    ),
    "classes listed one by one": (
        lambda: _one(_pair2(_coverage(1), (2, 2), classes=_u16(1, 1, 2, 1, 1))),
        1 + 2 * EACH + 2 * 3 + 1 + 2 * 2,
    ),
    "hinted pairs": (
        # one record, and its device of sizes 12 to 17
        lambda: _one(
            _pair1(
                _coverage(1),
                [_u16(1) + _u16(2, 0xFFF6, 8) + _device(12, 17)],
                formats=0x44,
            )
        ),
        1 + 2 * EACH + 1 + 1 + 1 + 1 + 6,
    ),
    "coverage listed by 24 bits": (
        lambda: _one(_pair2(_u16(3) + _u24(2, 1, 2), (1, 1))),
        _BASE + 2,
    ),
    "coverage ranges": (
        # three ranges: two glyphs, none where the last comes before the first, and three
        lambda: _one(_pair2(_u16(2, 3, 1, 2, 0, 2, 0, 0, 3, 5, 0), (1, 1), classes=_u16(1, 5, 0))),
        _BASE + 3 + (2 + 0 + 3),
    ),
    "coverage ranges of 24 bits": (
        lambda: _one(
            _pair2(_u16(4) + _u24(2, 1, 2, 0, 3, 7, 2), (1, 1), classes=_u16(1, 5, 0) + bytes(4))
        ),
        _BASE + 2 + (2 + 5),
    ),
    "classes listed by 24 bits": (
        lambda: _one(
            _pair2(_coverage(1), (2, 2), classes=_u16(3) + _u24(1, 3, 1, 1, 1)),
        ),
        1 + 2 * EACH + 2 * 3 + 1 + 2 * 3,
    ),
    "class ranges": (
        # a range of class 0 and then two that name glyphs
        lambda: _one(
            _pair2(
                _coverage(1),
                (2, 2),
                classes=_u16(2, 3, 1, 4, 0, 5, 6, 1, 7, 9, 1),
                after=_u16(1, 5, 1),
            )
        ),
        1 + 2 * EACH + 2 * 3 + 1 + 2 * (3 + 2 + 3),
    ),
    "class ranges of 24 bits": (
        lambda: _one(
            _pair2(
                _coverage(1),
                (2, 2),
                classes=_u16(4) + _u24(2) + _u24(1, 4) + _u16(0) + _u24(5, 6) + _u16(1),
                after=_u24(1, 5) + _u16(1),
            )
        ),
        1 + 2 * EACH + 2 * 3 + 1 + 2 * (2 + 2),
    ),
    "class pairs with no class definitions": (
        lambda: _one(_u16(2, 16, 0, 0, 0, 0, 1, 1) + _coverage(1)),
        1 + 2 * EACH + 2 + 1,
    ),
    "every device of both values": (
        # one pair: four fields that are no device, then four devices, then two of the four
        # fields of the second value; each device of its own number of sizes
        lambda: _one(_pair1(_coverage(1), [_every_device()], formats=0xFF, second=0x50)),
        1 + 2 * EACH + 1 + 1 + 1 + 6 + (1 + 2 + 4 + 8 + 16 + 32),
    ),
    "devices of two pairs": (
        # two records, the second with no device in its first value
        lambda: _one(_pair1(_coverage(1), [_two_pairs()], formats=0x44, second=0x40)),
        1 + 2 * EACH + 1 + 2 + 1 + (1 + 2) + (1 + 4) + (1 + 8),
    ),
    "devices of class cells": (
        # two cells, each two values, one device each of 1, 2, 4 and no sizes
        lambda: _one(_hinted(2)),
        1 + 2 * EACH + 1 * 3 + 1 + (1 + 1) + (1 + 2) + (1 + 4) + 1,
    ),
    "device formats": (
        # formats 1, 2 and 3 name sizes; 0x8000, a variable font's, names none, and neither
        # does a device whose last size comes before its first
        lambda: _one(_formats()),
        1 + 2 * EACH + 1 + 5 + 1 + (1 + 3) + (1 + 3) + (1 + 3) + 1 + 1,
    ),
    "a format nothing letters": (
        # formats 3 and 4 are not read: the lookup and its subtable count, and no more
        lambda: _one(
            _u16(3) + struct.pack(">L", 19) + _u16(4, 0) + _u24(2, 0, 0) + _coverage(1, 2, 3)
        ),
        1 + 2 * EACH,
    ),
    "a format OpenType has not": (
        lambda: _one(_u16(5, 10, 4, 0, 0) + _coverage(1)),
        1 + 2 * EACH,
    ),
    "a second lookup of two subtables": (
        lambda: _font(_gpos([_lookup([]), _lookup([_u16(1, 6, 0) + _coverage(1)] * 2, kind=1)])),
        2 + EACH + 3 * EACH,
    ),
    "a legacy table": (
        # a subtable and its two pairs; a table this short adds nothing for being copied
        lambda: _font(_kern(_subtable(2)), "kern"),
        EACH + 2,
    ),
    "a legacy table of several subtables": (
        # each found by the length the one before says; the last is its header alone
        lambda: _font(_kern(_subtable(1), _unknown(b"123456"), _subtable(3), _unknown()), "kern"),
        4 * EACH + 1 + 3,
    ),
    "an Apple table": (
        lambda: _font(
            _long_kern(
                0,
                _apple_subtable(2),
                struct.pack(">LBBH", 14, 0, 9, 0) + b"123456",
                _apple_subtable(3),
            ),
            "kern",
        ),
        3 * EACH + 2 + 3,
    ),
    "a long header that is not Apple's version": (
        # fontTools finds each subtable's end as OpenType writes it, and reads its pairs as
        # Apple does
        lambda: _font(
            _long_kern(1, _apple_subtable(2, high=7), _unknown(b"123456"), _apple_subtable(3)),
            "kern",
        ),
        3 * EACH + 2 + 3,
    ),
    "a legacy table long enough to be counted for its copies": (
        lambda: _font(_kern(_subtable(2)).ljust(512, b"\0"), "kern"),
        EACH + 2 + 2,
    ),
}


@pytest.mark.parametrize("name", SOUND)
def test_each_term_is_counted(name: str):
    data, count = SOUND[name]
    assert _counted(data()) == count


@pytest.mark.parametrize("name", SOUND)
def test_at_the_bound_and_one_past_it(name: str, monkeypatch: pytest.MonkeyPatch):
    data, count = SOUND[name][0](), SOUND[name][1]
    monkeypatch.setattr(text, "MAX_KERNING_WORK", count)
    # `probe` and not `Font.from_bytes`, which answers bytes read before from its cache.
    FontMetrics(data=data).probe()
    monkeypatch.setattr(text, "MAX_KERNING_WORK", count - 1)
    with pytest.raises(TooLargeError):
        FontMetrics(data=data).probe()


@pytest.mark.parametrize("face", list(Face))
def test_a_shipped_face_is_far_within_the_bound(face: Face):
    data = SHIPPED_FACES[face].read_bytes()
    assert _counted(data) < MAX_KERNING_WORK // 10


#: What fontTools makes of a font none of whose kerning it reads: the two glyphs that the
#: character map names.
_LETTERS_ONLY = {"glyph names": 2, "value records": 0, "device sizes": 0}


@pytest.mark.parametrize(
    "subtable",
    [
        _u16(3) + struct.pack(">L", 19) + _u16(4, 0) + _u24(2, 0, 0) + _coverage(1, 2, 3),
        _few_far_cells(),
    ],
    ids=["format 3", "format 4"],
)
def test_the_formats_nothing_letters_are_not_read(subtable: bytes, made: dict[str, int]):
    FontMetrics(data=_one(subtable)).probe()
    assert made == _LETTERS_ONLY


def test_small_cells_are_refused_before_one_is_read(made: dict[str, int]):
    with pytest.raises(TooLargeError):
        FontMetrics(data=_one(_few_cells())).probe()
    assert made == _LETTERS_ONLY


#: A font for each way a glyph's name can lead elsewhere than to its glyph, and one where
#: every name is true. Two glyphs cannot share a name: fontTools renames the second as it
#: reads a `post` or a CFF font's names.
NAMINGS: dict[str, Callable[[bytes], bytes]] = {
    "true names": _font,
    "a first glyph called for a far id": lambda table: _font(table, order=STRETCHED),
    "a last glyph called for a far id": lambda table: _font(
        table, order=[".notdef", "A", "glyph00900"]
    ),
    "a CFF glyph called for a far id": lambda table: _font(table, order=STRETCHED, cff=True),
}

#: The ends of the ranges: among the glyphs, far past them, and in the wrong order.
ENDS = [(0, 1), (1, 1), (1, 2), (0, 60_000), (60_000, 60_001), (60_001, 60_000), (1, 900), (4, 7)]


def _coverage_of(form: int, first: int, last: int) -> bytes:
    if form == 2:
        return _u16(2, 1, first, last, 0)
    return _u16(4) + _u24(1) + _u24(first, last, 0)


def _classes_of(form: int, first: int, last: int) -> bytes:
    if form == 1:
        return _u16(1, first, 3, 1, 1, 1)
    if form == 2:
        return _u16(2, 1, first, last, 1)
    return _u16(4) + _u24(1) + _u24(first, last) + _u16(1)


#: Each kind of table that names glyphs by their ids, as the subtable that holds one.
TABLES: dict[str, Callable[[int, int], bytes]] = {
    "coverage ranges": lambda first, last: _pair2(_coverage_of(2, first, last), (1, 1)),
    "coverage ranges of 24 bits": lambda first, last: _pair2(_coverage_of(4, first, last), (1, 1)),
    "classes listed": lambda first, last: _pair2(
        _coverage(1), (1, 1), classes=_classes_of(1, first, last)
    ),
    "class ranges": lambda first, last: _pair2(
        _coverage(1), (1, 1), classes=_classes_of(2, first, last)
    ),
    "class ranges of 24 bits": lambda first, last: _pair2(
        _coverage(1), (1, 1), classes=_classes_of(4, first, last)
    ),
}


#: Whether this fontTools has the tables written in 24 bits. The oldest one allowed has not,
#: and names nothing for one.
_READS_24_BITS = any(name == "CoverageFormat4" for name, *_ in otData)


@pytest.mark.parametrize("table", TABLES)
@pytest.mark.parametrize("naming", NAMINGS)
def test_what_is_counted_is_what_fonttools_names(naming: str, table: str, made: dict[str, int]):
    classes = table.startswith("class")
    counted: list[int] = []
    named: list[int] = []
    for first, last in ENDS:
        font = TTFont(
            io.BytesIO(NAMINGS[naming](_gpos([_lookup([TABLES[table](first, last)])]))), lazy=True
        )
        gpos: Any = font["GPOS"].table
        subtable = gpos.LookupList.Lookup[0].SubTable[0]
        held = subtable.ClassDef1 if classes else subtable.Coverage
        work = _KerningWork()
        text._count_glyphs(held, font, work, classes=classes)
        before = made["glyph names"]
        _ = held.classDefs if classes else held.glyphs
        named.append(made["glyph names"] - before)
        # A table of ranges counts its one range too.
        counted.append(work.total - (table != "classes listed"))
    if _READS_24_BITS or not table.endswith("24 bits"):
        assert counted == named
    else:
        # Counted all the same, which errs on the safe side: never under what is made.
        assert named == [0] * len(ENDS)
