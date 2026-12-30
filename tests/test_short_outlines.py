"""A face with fewer outlines than glyphs is refused, not lettered with a letter missing (#458).

A font says how many glyphs it has (`maxp`) apart from where their outlines are (`loca`, or
the list in `CFF2`). When the second stops short, fontTools draws the glyphs past its end as
nothing: the letter took its room in the balloon and was not there, and nothing said so.
"""

import copy
import io
import pickle
import struct
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fontTools.cffLib import CharStrings
from fontTools.fontBuilder import FontBuilder
from fontTools.misc.psCharStrings import T2CharString
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables.DefaultTable import DefaultTable

import scenet
from scenet.diagnostics import diagnose_source
from scenet.errors import MalformedAssetError, PanelSyntaxError, RenderError
from scenet.solve.text import (
    DISPLAY_FONT_PATH,
    FORMER_FACES,
    SHIPPED_FACES,
    DamagedOutlinesError,
    FontMetrics,
)
from tests.borrowed_faces import OTHER_REGULAR
from tests.test_glyph_bounds import EXTENDED_BESIDE_CLASSIC, READS_EXTENDED

#: One name and no folder: the system writes a path its own way, and Windows with `\\`.
WHERE = Path("a.ttf")
DOCUMENT = (
    "lettering: {font: fonts/a.ttf}\n"
    "cast: {alice: {reference: alice}}\n"
    "script: [{say: {by: alice, text: ab}}]\n"
)
#: What is said after the name of the font.
ADVICE = "; use an undamaged copy of it"


def _built(outlines: str, order: list[str], *, drawn: int | None = None) -> TTFont:
    """A face of `a`, `b` and a space, in that order after `.notdef`; the space is empty."""
    builder = FontBuilder(1000, isTTF=outlines == "glyf")
    builder.setupGlyphOrder(order)
    named = {"a": "a", "b": "b", "space": " "}
    builder.setupCharacterMap({ord(named[name]): name for name in order if name in named})
    empty = {".notdef", "space"}
    if outlines == "glyf":
        pen = TTGlyphPen(None)
        pen.moveTo((0, 0))
        pen.lineTo((100, 300))
        pen.lineTo((200, 0))
        pen.closePath()
        shape = pen.glyph()
        blank = TTGlyphPen(None).glyph()
        builder.setupGlyf({name: blank if name in empty else shape for name in order})
    builder.setupHorizontalMetrics(dict.fromkeys(order, (500, 0)))
    builder.setupHorizontalHeader(ascent=800, descent=-200)
    builder.setupNameTable({"familyName": "Short", "styleName": "Regular"})
    program = [0, 0, "rmoveto", 100, 300, "rlineto", 100, -300, "rlineto"]
    programs = {name: [] if name in empty else program for name in order}
    if outlines == "CFF2":
        builder.setupCFF2({name: T2CharString(program=list(p)) for name, p in programs.items()})
    elif outlines == "CFF ":
        strings = {name: T2CharString(program=[*p, "endchar"]) for name, p in programs.items()}
        builder.setupCFF("Short", {}, strings, {})
    builder.setupPost()
    return builder.font


ORDER = [".notdef", "space", "a", "b"]


def _bytes(font: TTFont) -> bytes:
    out = io.BytesIO()
    font.save(out)
    return out.getvalue()


def _with(tag: str, change: Callable[[bytes], bytes], outlines: str = "glyf") -> bytes:
    """The sound face with the bytes of one table changed, and no other."""
    return _changed(_bytes(_built(outlines, ORDER)), tag, change)


def _changed(face: bytes, tag: str, change: Callable[[bytes], bytes]) -> bytes:
    font = TTFont(io.BytesIO(face), lazy=True)
    kept: Any = TTFont(sfntVersion=font.sfntVersion)
    kept.recalcBBoxes = False
    for each in font.keys():  # noqa: SIM118 -- a font is no mapping
        if each != "GlyphOrder":
            table: Any = DefaultTable(each)
            data = font.getTableData(each)
            table.data = change(data) if each == tag else data
            kept[each] = table
    return _bytes(kept)


def _short_charstrings(tag: str) -> bytes:
    """The sound face with the outlines of one that has no `b`."""
    fewer = _built(tag, ORDER[:-1])
    table: Any = fewer[tag]
    return _with(tag, lambda _: table.compile(fewer), tag)


def _offsets(*offsets: int) -> Callable[[bytes], bytes]:
    """A short `loca`: each offset is half of where an outline starts."""
    return lambda _: struct.pack(f">{len(offsets)}H", *offsets)


def _long(data: bytes) -> bytes:
    """The `head` of a face whose `loca` holds whole offsets, in four bytes each."""
    return data[:50] + struct.pack(">h", 1) + data[52:]


DAMAGED = {
    "short": (
        lambda: _with("loca", lambda data: data[:-2]),
        "its `loca` table places only 3 of its 4 glyphs",
    ),
    "none": (
        lambda: _with("loca", lambda _: b""),
        "its `loca` table places only 0 of its 4 glyphs",
    ),
    "read as long": (
        lambda: _with("head", _long),
        "its `loca` table places only 1 of its 4 glyphs",
    ),
    "backwards": (
        lambda: _with("loca", _offsets(0, 0, 9, 4, 9)),
        "its `loca` table runs backwards at glyph 2",
    ),
    "past the end": (
        lambda: _with("loca", _offsets(0, 0, 0, 4, 9999)),
        "its `loca` table points past the end of its `glyf` table",
    ),
    "CFF2": (
        lambda: _short_charstrings("CFF2"),
        "its `CFF2` table draws only 3 of its 4 glyphs",
    ),
}


def test_the_outlines_of_cff2_are_counted_and_not_their_names(monkeypatch: pytest.MonkeyPatch):
    """Under fontTools 4.62, which Scenet admits, the names are those of every glyph."""
    face = _short_charstrings("CFF2")

    def every_glyph(_: CharStrings) -> list[str]:
        return ORDER

    monkeypatch.setattr(CharStrings, "keys", every_glyph)
    with pytest.raises(DamagedOutlinesError, match="draws only 3 of its 4 glyphs"):
        FontMetrics(WHERE, data=face)


@pytest.mark.parametrize(("face", "said"), DAMAGED.values(), ids=DAMAGED)
class TestAFaceWithFewerOutlinesThanGlyphs:
    def test_is_refused_as_it_is_opened(self, face: Callable[[], bytes], said: str):
        with pytest.raises(DamagedOutlinesError) as refused:
            FontMetrics(WHERE, data=face())
        assert str(refused.value) == f"a.ttf: this font is damaged: {said}{ADVICE}"
        assert (refused.value.rule, refused.value.source) == ("font-file", WHERE)

    def test_is_the_finding_at_the_key_that_names_it(self, face: Callable[[], bytes], said: str):
        files = {"fonts/a.ttf": face()}
        (finding,) = diagnose_source(DOCUMENT, base=files)
        assert (finding.rule, finding.path) == ("font-file", ("lettering", "font"))
        assert finding.message == f"font file 'fonts/a.ttf' is damaged: {said}{ADVICE}"
        with pytest.raises(PanelSyntaxError) as refused:
            scenet.compile_panel(DOCUMENT, base=files)
        assert finding.message in str(refused.value)

    def test_is_refused_from_python_too(self, face: Callable[[], bytes], said: str):
        with pytest.raises(MalformedAssetError) as refused:
            scenet.Font.from_bytes(face())
        assert str(refused.value).endswith(f"this font is damaged: {said}{ADVICE}")


@pytest.mark.skipif(not READS_EXTENDED, reason="this fontTools draws the classic table")
def test_the_extended_index_is_held_to_the_same():
    """Beside a classic table that is sound, and is not the one drawn from."""
    face = _changed(EXTENDED_BESIDE_CLASSIC, "LOCA", lambda data: data[:-2])
    with pytest.raises(DamagedOutlinesError, match=r"its `LOCA` table places only \d of its \d "):
        FontMetrics(WHERE, data=face)


def test_a_core_whose_resources_hold_one_is_told_why():
    sound = _bytes(_built("glyf", ORDER))
    built = scenet.compile_panel(DOCUMENT, base={"fonts/a.ttf": sound})
    data = DAMAGED["short"][0]()
    digest = FontMetrics.digest(data)
    fonts = {
        face: named.model_copy(update={"sha256": digest})
        for face, named in built.core.fonts.items()
    }
    with pytest.raises(RenderError) as refused:
        scenet.render(built.core.model_copy(update={"fonts": fonts}), resources={digest: data})
    assert "under that digest in `resources=` is damaged: its `loca` table" in str(refused.value)


@pytest.mark.parametrize("outlines", ["glyf", "CFF ", "CFF2"])
def test_a_sound_face_draws_a_space_as_nothing_and_its_letters(outlines: str):
    """Empty by the font's own word, which is not the same as missing."""
    face = FontMetrics(WHERE, data=_bytes(_built(outlines, ORDER)))
    assert face.has(" ")
    assert face.outline(" ") == face.glyph_pdf_path(" ") == ""
    assert face.outline("a") == face.outline("b") != ""


def test_places_for_more_glyphs_than_there_are_lose_no_letter():
    """Some tools leave them: every glyph the face has is still drawn."""
    face = FontMetrics(WHERE, data=_with("loca", lambda data: data + data[-2:]))
    assert face.outline("b")


def test_a_cff_face_with_fewer_charstrings_was_refused_already():
    """Its glyphs are named by the same table, so its character map names one that is not."""
    with pytest.raises(MalformedAssetError, match=r"font that can be measured$"):
        FontMetrics(WHERE, data=_short_charstrings("CFF "))


def test_the_refusal_survives_being_copied():
    error = DamagedOutlinesError("its `loca` table runs backwards at glyph 2", source=WHERE)
    for other in (copy.copy(error), pickle.loads(pickle.dumps(error))):  # noqa: S301 -- its own object
        assert (str(other), other.why, other.source) == (str(error), error.why, error.source)


@pytest.mark.parametrize(
    "path",
    [*SHIPPED_FACES.values(), *FORMER_FACES.values(), DISPLAY_FONT_PATH, OTHER_REGULAR],
    ids=lambda path: path.name,
)
def test_a_face_scenet_ships_or_borrows_has_them_all(path: Path):
    face = FontMetrics(path)
    glyphs = TTFont(path).getGlyphSet()
    assert all(name in glyphs for name in face._cmap.values())
