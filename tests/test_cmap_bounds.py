"""A face's character maps are bounded before fontTools expands them.

A `cmap` subtable declares ranges of code points, and fontTools names every code point of
every range when the subtable is first read. A file of a few hundred bytes that sends all of
Unicode to one glyph (format 13) held 75 MiB once read, and the last 32 faces read are kept.
So what the maps declare is counted from their bytes first, and a face past the bound is
refused as any other oversized face is.
"""

import io
import struct
from collections.abc import Callable
from pathlib import Path
from typing import SupportsIndex, overload

import pytest
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables import _c_m_a_p
from fontTools.ttLib.tables.DefaultTable import DefaultTable

from scenet.diagnostics import diagnose_source
from scenet.errors import MalformedAssetError
from scenet.ir import Face
from scenet.solve import text
from scenet.solve.text import (
    MAX_CMAP_WORK,
    SHIPPED_FACES,
    FontMetrics,
    TooLargeError,
    _CmapWork,
    _count_cmap,
)

UNICODE = 0x10FFFF

# ---------------------------------------------------------------- subtables, byte by byte


def _groups(form: int, *groups: tuple[int, int]) -> bytes:
    """Format 12 or 13: ranges of code points, each with its first glyph."""
    body = b"".join(struct.pack(">III", first, last, 1) for first, last in groups)
    return struct.pack(">HHIII", form, 0, 16 + len(body), 0, len(groups)) + body


def _segments(*segments: tuple[int, int]) -> bytes:
    """Format 4: ranges of the first plane, then the one that ends every table."""
    every = [*segments, (0xFFFF, 0xFFFF)]
    count = len(every)
    words = [last for _, last in every] + [0] + [first for first, _ in every]
    words += [1] * count + [0] * count
    body = struct.pack(f">4H{len(words)}H", 2 * count, 0, 0, 0, *words)
    return struct.pack(">HHH", 4, 6 + len(body), 0) + body


def _subheaders(entries: int, *, first: int = 0, glyphs: int = 1) -> bytes:
    """Format 2: every first byte reads the second subheader, of `entries` codes."""
    body = struct.pack(">256H", *([8] * 256))
    body += struct.pack(">HHhH", 0, first, 0, 0) + struct.pack(">HHhH", 0, entries, 0, 2)
    body += struct.pack(f">{glyphs}H", *([1] * glyphs))
    return struct.pack(">HHH", 2, 6 + len(body), 0) + body


def _trimmed(count: int) -> bytes:
    """Format 6: one run of codes."""
    body = struct.pack(f">HH{count}H", 0x41, count, *([1] * count))
    return struct.pack(">HHH", 6, 6 + len(body), 0) + body


def _bytes_map() -> bytes:
    """Format 0: a glyph for each of the 256 bytes."""
    return struct.pack(">HHH", 0, 262, 0) + bytes([1]) * 256


def _sequences(
    records: int, *, ranges: int = 0, mappings: int = 0, form: int = 14, each: int = 256
) -> bytes:
    """Format 14 or 15: selectors that share one table of ranges, or one of mappings."""
    at = 10 + 11 * records
    default = struct.pack(">I", ranges) + (b"\x00\x4e\x00" + bytes([each - 1])) * ranges
    other = struct.pack(">I", mappings)
    other += (b"\x00\x4e\x00" + (b"\x00\x01" if form == 14 else b"\x00\x00\x01")) * mappings
    record = struct.pack(">II", at if ranges else 0, at + len(default) if mappings else 0)
    body = (b"\x0e\x01\x00" + record) * records + default + other
    return struct.pack(">HII", form, 10 + len(body), records) + body


def _unread(length: int, *, form: int = 8) -> bytes:
    """A format fontTools expands nothing of, though it keeps a copy of its bytes."""
    return struct.pack(">HHII", form, 0, length, 0)


def _cmap(*listed: tuple[int, int, bytes]) -> bytes:
    """A `cmap` table listing each subtable, one after another."""
    offset = 4 + 8 * len(listed)
    records, bodies = b"", b""
    for platform, encoding, body in listed:
        records += struct.pack(">HHI", platform, encoding, offset + len(bodies))
        bodies += body
    return struct.pack(">HH", 0, len(listed)) + records + bodies


def _listed_again(times: int, body: bytes) -> bytes:
    """A `cmap` table listing one subtable `times` over."""
    records = struct.pack(">HHI", 3, 10, 4 + 8 * times) * times
    return struct.pack(">HH", 0, times) + records + body


def _overlapping(times: int, length: int) -> bytes:
    """A `cmap` table of subtables that each claim `length` bytes of the same ones."""
    start = 4 + 8 * times
    records = b"".join(struct.pack(">HHI", 3, 10, start + 12 * at) for at in range(times))
    return struct.pack(">HH", 0, times) + records + _unread(length) * times + bytes(length)


# ---------------------------------------------------------------- faces


def _face(table: bytes, tag: str = "cmap") -> bytes:
    """A font of two glyphs, with no glyph names, holding `table` as it is."""
    builder = FontBuilder(1000, isTTF=True)
    builder.setupGlyphOrder([".notdef", "a"])
    builder.setupCharacterMap({ord("a"): "a"})
    builder.setupGlyf({name: TTGlyphPen(None).glyph() for name in (".notdef", "a")})
    builder.setupHorizontalMetrics({".notdef": (500, 0), "a": (500, 0)})
    builder.setupHorizontalHeader(ascent=800, descent=-200)
    builder.setupPost(keepGlyphNames=False)
    saved = io.BytesIO()
    builder.save(saved)
    font = TTFont(saved)
    held = DefaultTable(tag)
    held.data = table
    font[tag] = held
    out = io.BytesIO()
    font.save(out)
    return out.getvalue()


ALL = _groups(13, (0, UNICODE))

#: Each a face that declares far more than its bytes: by a format fontTools expands, by a
#: subtable nothing letters, by one listed over and over.
HOSTILE: dict[str, Callable[[], bytes]] = {
    "one glyph for all of Unicode": lambda: _face(_cmap((3, 10, ALL))),
    "a glyph for each code point": lambda: _face(_cmap((3, 10, _groups(12, (0, UNICODE))))),
    "a group past Unicode": lambda: _face(_cmap((3, 10, _groups(12, (0, 0xFFFFFFFF))))),
    "segments over one another": lambda: _face(_cmap((3, 1, _segments(*[(0, 0xFFFE)] * 8000)))),
    "a subheader for every byte": lambda: _face(_cmap((3, 1, _subheaders(0xFFFF)))),
    "selectors sharing ranges": lambda: _face(_cmap((0, 5, _sequences(100, ranges=1000)))),
    "selectors sharing mappings": lambda: _face(_cmap((0, 5, _sequences(1000, mappings=1000)))),
    "format 15": lambda: _face(_cmap((0, 5, _sequences(1000, mappings=1000, form=15)))),
    "a map nothing letters": lambda: _face(_cmap((3, 1, _segments((97, 97))), (1, 0, ALL))),
    "a DMAP table": lambda: _face(_cmap((3, 10, ALL)), tag="DMAP"),
    "one subtable listed often": lambda: _face(_listed_again(3000, _bytes_map())),
    "bytes nothing expands": lambda: _face(_overlapping(100, 200_000)),
}


class _Expanded(BaseException):
    """fontTools was asked to read the maps. Not an `Exception`: the face refuses whatever a
    read raises, and must not take this for a damaged table."""


@pytest.mark.parametrize("name", HOSTILE)
def test_a_face_past_the_bound_is_refused_before_its_maps_are_read(
    name: str, monkeypatch: pytest.MonkeyPatch
):
    data = HOSTILE[name]()

    def read(*_args: object) -> None:
        raise _Expanded

    monkeypatch.setattr(_c_m_a_p.table__c_m_a_p, "decompile", read)
    with pytest.raises(TooLargeError) as refused:
        FontMetrics(Path("fonts/a.ttf"), data=data)
    assert refused.value.what == f"its character maps list more than {MAX_CMAP_WORK:,} entries"
    assert refused.value.source == Path("fonts/a.ttf")


def test_the_finding_is_at_the_key_that_names_it(tmp_path: Path):
    (tmp_path / "fonts").mkdir()
    (tmp_path / "fonts" / "a.ttf").write_bytes(HOSTILE["one glyph for all of Unicode"]())
    source = (
        "cast: {a: {reference: alice}}\n"
        "lettering: {font: {regular: fonts/a.ttf}}\n"
        "script: [{say: {by: a, text: a}}]\n"
    )
    [finding] = diagnose_source(source, base=tmp_path)
    assert (finding.rule, finding.path) == ("font-file", ("lettering", "font", "regular"))
    assert "its character maps list more than" in finding.message


# ---------------------------------------------------------------- what is counted


def _counted(table: bytes) -> int:
    work = _CmapWork()
    _count_cmap(table, work)
    return work.total


def _listed(body: bytes) -> int:
    """What listing a subtable counts, before what it declares."""
    return 256 + len(body) // 16


#: Each table, and what it counts beyond the subtables listed.
TERMS: dict[str, tuple[bytes, int]] = {
    "format 0": (_bytes_map(), 262),
    "format 2": (_subheaders(10), 10 + 256 * 10),
    "format 2, both subheaders used or not": (_subheaders(10, first=3, glyphs=10), 13 + 2560),
    "format 2, ending with its last subheader": (_subheaders(10, glyphs=0), 10 + 2560),
    "format 4": (_segments((65, 90), (97, 122)), 3 + 26 + 26),
    "format 4, a range backwards": (_segments((90, 65)), 2),
    "format 6": (_trimmed(20), 50),
    "format 12": (_groups(12, (65, 90), (97, 97)), 2 + 26 + 1),
    "format 13, a range backwards": (_groups(13, (90, 65)), 1),
    "format 14, ranges": (_sequences(2, ranges=3, each=4), 2 + 2 * 3 * 4),
    "format 14, mappings": (_sequences(2, mappings=3), 2 + 2 * 3),
    "format 14, neither": (_sequences(5), 5),
    "format 14, ending with its last selector": (
        struct.pack(">HII3sII", 14, 21, 1, b"\x0e\x01\x00", 0, 0),
        1,
    ),
    "format 15, mappings": (_sequences(2, mappings=3, form=15), 2 + 2 * 3),
}


@pytest.mark.parametrize("name", TERMS)
def test_each_term_is_counted(name: str):
    body, declared = TERMS[name]
    assert _counted(_cmap((3, 1, body))) == _listed(body) + declared


def test_a_subtable_listed_twice_is_expanded_once():
    body = _groups(12, (65, 90))
    assert _counted(_listed_again(2, body)) == 2 * _listed(body) + 1 + 26


@pytest.mark.parametrize("form", [8, 10])
def test_a_format_nothing_expands_counts_its_bytes(form: int):
    body = _unread(12, form=form)
    assert _counted(_cmap((3, 1, body))) == _listed(body) + 12


@pytest.mark.parametrize("name", TERMS)
def test_a_subtable_is_counted_by_its_own_length(name: str):
    """What follows it in the table is not copied with it, nor read as more of it."""
    body, declared = TERMS[name]
    assert _counted(_cmap((3, 1, body)) + bytes(4_096)) == _listed(body) + declared


def test_a_format_past_those_there_are_is_counted_by_its_bytes():
    """Its low byte is a format's: fontTools takes the whole number."""
    body = struct.pack(">HHHHIII", 0x010C, 16, 0, 0, 0, 0, 0)[:16]
    assert _counted(_cmap((3, 1, body))) == _listed(body) + len(body)


def test_only_the_groups_the_header_says_are_counted():
    body = struct.pack(">HHIII", 12, 0, 40, 0, 1) + struct.pack(">III", 65, 90, 1) * 2
    assert _counted(_cmap((3, 1, body))) == _listed(body) + 1 + 26


def test_only_the_selectors_the_header_says_are_counted():
    selector = struct.pack(">3sII", b"\x0e\x01\x00", 32, 0)
    ranges = struct.pack(">I4s", 1, b"\x00\x4e\x00\x09")
    body = struct.pack(">HII", 14, 40, 1) + selector * 2 + ranges
    assert _counted(_cmap((0, 5, body))) == _listed(body) + 1 + 10


def test_a_table_of_ranges_cut_short_does_not_end_the_count():
    """The next selector is counted as it would be: fontTools refuses the table later."""
    mappings = struct.pack(">I", 2) + bytes(10)
    ranges = struct.pack(">I", 5)
    first = struct.pack(">3sII", b"\x0e\x01\x00", 32 + len(mappings), 0)
    second = struct.pack(">3sII", b"\x0e\x01\x01", 0, 32)
    body = struct.pack(">HII", 14, 46 + len(ranges), 2) + first + second + mappings + ranges
    assert _counted(_cmap((0, 5, body))) == _listed(body) + 2 + 2


def test_an_offset_from_the_end_is_counted_as_fonttools_read_it_once():
    """The lowest fontTools this package allows reads a subtable's offset as signed."""
    body, after = _groups(12, (65, 90)), bytes(4)
    table = struct.pack(">HHHHi", 0, 1, 3, 10, -len(body) - len(after)) + body + after
    assert _counted(table) == _listed(body) + 1 + 26


def test_a_subtable_of_no_length_is_skipped_as_fonttools_skips_it():
    body = _groups(12, (65, 90))
    table = _cmap((3, 1, struct.pack(">HHH", 4, 0, 0)), (3, 10, body))
    assert _counted(table) == _listed(body) + 1 + 26


@pytest.mark.parametrize("form", [14, 15])
def test_only_the_mappings_the_header_says_are_counted(form: int):
    selector = struct.pack(">3sII", b"\x0e\x01\x00", 0, 21)
    body = struct.pack(">HII", form, 57, 1) + selector + struct.pack(">I", 1) + bytes(32)
    assert _counted(_cmap((0, 5, body))) == _listed(body) + 1 + 1


#: Tables cut short of what they say they hold, each with the whole of what it counts: what
#: the bytes hold, and no more. fontTools refuses them, or reads no further.
_SEGMENTS = struct.pack(">HHH4H", 4, 30, 0, 8, 0, 0, 0)
_SELECTOR = b"\x0e\x01\x00"
CUT: dict[str, tuple[bytes, int]] = {
    "no bytes": (b"", 0),
    "a directory that is not there": (struct.pack(">HH", 0, 0xFFFF), 0),
    "a record half there": (struct.pack(">HHHHH", 0, 1, 3, 1, 0), 0),
    "a last record that ends the table": (struct.pack(">HHHHI", 0, 1, 3, 1, 0), 256 + 1),
    "a subtable that is not there": (struct.pack(">HHHHI", 0, 1, 3, 1, 0x7FFFFFFF), 0),
    "a subtable past the end": (
        struct.pack(">HHHHI", 0, 1, 3, 1, 0x0100000C) + _trimmed(1),
        0,
    ),
    "groups that are not there": (
        _cmap((3, 10, struct.pack(">HHIII", 12, 0, 16, 0, 0xFFFFFFFF))),
        257,
    ),
    "segments that are not there": (
        _cmap((3, 1, struct.pack(">HHHH", 4, 8, 0, 0xFFFF))),
        256,
    ),
    "segments with three starts of four": (
        _cmap((3, 1, _SEGMENTS + struct.pack(">8H", 70, 90, 100, 0xFFFF, 0, 65, 81, 95))),
        256 + 1 + 3 + 6 + 10,
    ),
    "segments with no starts": (
        _cmap((3, 1, _SEGMENTS[:2] + struct.pack(">H", 24) + _SEGMENTS[4:] + bytes(10))),
        256 + 1,
    ),
    "subheaders that are not there": (
        _cmap((3, 1, struct.pack(">HHHH", 2, 8, 0, 0xFFFF))),
        256,
    ),
    "a subheader half there": (
        _cmap((3, 1, _subheaders(10, first=3, glyphs=0)[:-4])),
        256 + (6 + 512 + 12) // 16 + 3,
    ),
    "selectors that are not there": (
        _cmap((0, 5, struct.pack(">HII", 14, 10, 0xFFFFFFFF))),
        256,
    ),
    "ranges that are not there": (
        _cmap((0, 5, struct.pack(">HII3sIII", 14, 25, 1, _SELECTOR, 21, 0, 0xFFFFFFFF))),
        256 + 1 + 1,
    ),
    "mappings of three bytes' glyphs cut short": (
        _cmap(
            (0, 5, struct.pack(">HII3sII", 15, 57, 1, _SELECTOR, 0, 21) + b"\0\0\0\x09" + bytes(32))
        ),
        256 + 57 // 16 + 1 + 5,
    ),
    "a list offset before the selectors": (
        _cmap(
            (
                0,
                5,
                struct.pack(">HII3sII", 14, 90, 1, _SELECTOR, 0, 1)
                + bytes(60)
                + b"\0\0\0\x09"
                + bytes(5),
            )
        ),
        256 + 90 // 16 + 1 + 1,
    ),
}


@pytest.mark.parametrize("name", CUT)
def test_a_table_cut_short_counts_what_it_holds(name: str):
    table, counted = CUT[name]
    assert _counted(table) == counted


@pytest.mark.parametrize("name", ["one glyph for all of Unicode", "a DMAP table"])
def test_at_the_bound_and_one_past_it(name: str, monkeypatch: pytest.MonkeyPatch):
    data = _face(
        _cmap((3, 10, _groups(13, (97, 1_000)))), tag=name[2:6] if "DMAP" in name else "cmap"
    )
    font = TTFont(io.BytesIO(data))
    work = _CmapWork()
    for tag in ("cmap", "DMAP"):
        if tag in font:
            _count_cmap(font.getTableData(tag), work)
    monkeypatch.setattr(text, "MAX_CMAP_WORK", work.total)
    assert FontMetrics(data=data).has("a")
    monkeypatch.setattr(text, "MAX_CMAP_WORK", work.total - 1)
    with pytest.raises(MalformedAssetError):
        FontMetrics(data=data)


# ---------------------------------------------------------------- what counting costs


class _Copied(bytes):
    """A table that adds up the bytes sliced out of it, and out of each slice."""

    def __new__(cls, data: bytes, total: list[int]) -> "_Copied":
        table = super().__new__(cls, data)
        table.total = total
        return table

    total: list[int]

    @overload
    def __getitem__(self, at: SupportsIndex) -> int: ...

    @overload
    def __getitem__(self, at: slice) -> "_Copied": ...

    def __getitem__(self, at: "SupportsIndex | slice") -> "int | _Copied":
        if not isinstance(at, slice):
            return super().__getitem__(at)
        piece = super().__getitem__(at)
        self.total[0] += len(piece)
        return _Copied(piece, self.total)


@pytest.mark.parametrize("shared", ["ranges", "mappings"])
@pytest.mark.parametrize("form", [14, 15])
def test_counting_does_not_copy_a_subtable_for_each_selector(form: int, shared: str):
    """A thousand selectors share one empty list, and each adds 1 to the count: copying what
    follows the list for each took seconds to open a face of 8,000 bytes as WOFF."""
    at = 10 + 11 * 1_000
    offsets = (at, 0) if shared == "ranges" else (0, at)
    record = struct.pack(">3sII", _SELECTOR, *offsets)
    rest = record * 1_000 + bytes(65_536)
    table = _cmap((0, 5, struct.pack(">HII", form, 10 + len(rest), 1_000) + rest))
    copied = [0]
    _count_cmap(_Copied(table, copied), _CmapWork())
    assert copied[0] < 4 * len(table)


# ---------------------------------------------------------------- what is never refused


@pytest.mark.parametrize("face", list(Face))
def test_a_shipped_face_is_far_within_the_bound(face: Face):
    data = SHIPPED_FACES[face].read_bytes()
    assert _counted(TTFont(io.BytesIO(data)).getTableData("cmap")) < MAX_CMAP_WORK // 10


def test_a_face_wider_than_any_found_is_read():
    """The widest real face found counts some 176,000."""
    first, further = (0x20, 0xD7FF), (0x20000, 0x2EFFF)
    table = _cmap((3, 1, _segments(first)), (3, 10, _groups(13, first, further)))
    assert _counted(table) > 100_000
    assert FontMetrics(data=_face(table)).has(chr(further[1]))
