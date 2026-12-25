"""A glyph may expand to only so much: a small font cannot name hours of drawing.

A composite glyph names other glyphs, a CFF charstring calls subroutines, and a colour glyph
paints other colour glyphs, so forty levels that each name the next one twice are a million
million parts in two kilobytes. Each way fontTools has of expanding a glyph is built here as
such a font. Nothing here is timed: what fontTools is asked to do is counted, and a count that
runs away stops the test, which without the bound it would do before its first hour.
"""

import io
import itertools
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fontTools import subset
from fontTools.cffLib import SubrsIndex
from fontTools.colorLib.builder import buildCOLR, buildCPAL
from fontTools.encodings.StandardEncoding import StandardEncoding
from fontTools.fontBuilder import FontBuilder
from fontTools.misc import psCharStrings
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont, newTable, ttGlyphSet
from fontTools.ttLib.tables import _g_l_y_f, otTables

from scenet import Font
from scenet.diagnostics import diagnose_source
from scenet.emit.pdf_fonts import pdf_font
from scenet.errors import MalformedAssetError, RenderError
from scenet.ir import Face
from scenet.solve.text import (
    _PROBED,
    MAX_GLYPH_NESTING,
    MAX_GLYPH_WORK,
    FontMetrics,
    Typeface,
)
from tests.borrowed_faces import OTHER_REGULAR

#: Levels of two parts each: a million million parts from the top, and a two-kilobyte file.
LEVELS = 40

#: A letter the probe draws when a face is read, and one it leaves for later.
PROBED, LATER = "H", "\u00e9"

#: fontTools builds most of its table classes at run time, so none can be checked.
tables: Any = otTables

#: Every unit of the test faces' em, and the box their one triangle stands in.
EM, BOX = 1000, 400


class _RanAway(BaseException):
    """fontTools was asked for far more than the bound allows. Not an `Exception`: the face
    refuses whatever an expansion raises, and must not take this for a damaged glyph."""


class _Counter:
    def __init__(self, patch: pytest.MonkeyPatch) -> None:
        self._patch = patch
        self.calls: dict[str, int] = {}

    def watch(self, owner: Any, name: str, most: int) -> None:
        real = getattr(owner, name)
        key = f"{owner.__name__}.{name}"
        self.calls[key] = 0

        def counted(*args: Any, **kwargs: Any) -> Any:
            self.calls[key] += 1
            if self.calls[key] > most:
                raise _RanAway(key)
            return real(*args, **kwargs)

        self._patch.setattr(owner, name, counted)


@pytest.fixture
def work(monkeypatch: pytest.MonkeyPatch) -> _Counter:
    """Every way fontTools expands a glyph, counted."""
    counter = _Counter(monkeypatch)
    counter.watch(_g_l_y_f.Glyph, "draw", 1_000)
    counter.watch(_g_l_y_f.table__g_l_y_f, "__getitem__", 1_000)
    counter.watch(psCharStrings.SimpleT2Decompiler, "execute", 2 * MAX_GLYPH_WORK)
    counter.watch(ttGlyphSet._TTGlyphVARC, "_draw", 1_000)
    counter.watch(otTables.Paint, "iterPaintSubTables", 1_000)
    counter.watch(subset.Subsetter, "subset", 1_000)
    return counter


def _builder(order: list[str], cmap: dict[int, str], *, truetype: bool) -> FontBuilder:
    builder = FontBuilder(EM, isTTF=truetype)
    # Or saving the font would draw every glyph to find its box: the very thing under test.
    builder.font.recalcBBoxes = False
    builder.setupGlyphOrder(order)
    builder.setupCharacterMap(cmap)
    return builder


def _saved(builder: FontBuilder) -> bytes:
    order = builder.font.getGlyphOrder()
    builder.setupHorizontalMetrics(dict.fromkeys(order, (500, 0)))
    builder.setupHorizontalHeader(ascent=800, descent=-200)
    builder.setupNameTable({"familyName": "Deep", "styleName": "Regular"})
    builder.setupOS2(sTypoAscender=800, usWinAscent=800, usWinDescent=200)
    builder.setupPost()
    out = io.BytesIO()
    builder.save(out)
    return out.getvalue()


def _boxed(glyph: Any) -> Any:
    glyph.xMin = glyph.yMin = 0
    glyph.xMax = glyph.yMax = BOX
    return glyph


def _outline(points: int) -> Any:
    """A simple glyph of so many points."""
    pen = TTGlyphPen(None)
    pen.moveTo((0, 0))
    for index in range(1, points):
        pen.lineTo((index % BOX, 1 + index % 7))
    pen.closePath()
    return _boxed(pen.glyph())


def _composites(
    at: str = PROBED,
    *,
    levels: int = LEVELS,
    parts: int = 2,
    points: int = 3,
    notdef: bool = False,
) -> bytes:
    """TrueType composites: each level names the one below `parts` times over."""
    names = [f"c{index}" for index in range(levels)]
    order = [".notdef", "leaf", *names]
    builder = _builder(order, {ord(at): "leaf" if notdef else names[-1]}, truetype=True)
    glyphs: dict[str, Any] = {".notdef": TTGlyphPen(None).glyph(), "leaf": _outline(points)}
    below = "leaf"
    for name in names:
        pen = TTGlyphPen(glyphs)
        for _ in range(parts):
            pen.addComponent(below, (1, 0, 0, 1, 0, 0))
        glyphs[name] = _boxed(pen.glyph())
        below = name
    if notdef:
        glyphs[".notdef"] = glyphs[below]
    builder.setupGlyf(glyphs, calcGlyphBounds=False)
    return _saved(builder)


def _subroutines(
    at: str = PROBED,
    *,
    outlines: str = "CFF",
    levels: int = LEVELS,
    calls: int = 2,
    notdef: bool = False,
    itself: bool = False,
) -> bytes:
    """CFF or CFF2 charstrings: each subroutine calls the one below `calls` times over."""
    builder = _builder([".notdef", "g"], {ord(at): "g"}, truetype=False)
    bias = 107
    one = outlines == "CFF"
    end, back = (["endchar"], ["return"]) if one else ([], [])
    top = [0, 0, "rmoveto", levels - bias, "callgsubr", *end]
    empty = psCharStrings.T2CharString(program=list(end))
    strings = {".notdef": empty, "g": psCharStrings.T2CharString(program=top)}
    if notdef:
        strings = {".notdef": strings["g"], "g": empty}
    if one:
        builder.setupCFF("Deep", {}, strings, {})
    else:
        builder.setupCFF2(strings)
    face: Any = builder.font["CFF " if one else "CFF2"]
    table = face.cff
    for level in range(levels + 1):
        program = [token for _ in range(calls) for token in (level - 1 - bias, "callgsubr")]
        if itself:
            program = [-bias, "callgsubr"]
        ran = program if level or itself else []
        subroutine = psCharStrings.T2CharString(program=ran + back)
        subroutine.private = (
            table.topDictIndex[0].FDArray[0].Private if not one else table[0].Private
        )
        subroutine.globalSubrs = table.GlobalSubrs
        table.GlobalSubrs.append(subroutine)
    return _saved(builder)


def _accents(at: str = PROBED) -> bytes:
    """CFF `seac`: each glyph is the one before it, as its base and again as its accent."""
    names = [name for name in StandardEncoding if name != ".notdef"][: LEVELS + 1]
    builder = _builder([".notdef", *names], {ord(at): names[-1]}, truetype=False)
    strings = {
        name: psCharStrings.T2CharString(program=["endchar"]) for name in (".notdef", *names)
    }
    for below, name in itertools.pairwise(names):
        code = StandardEncoding.index(below)
        strings[name] = psCharStrings.T2CharString(program=[0, 0, code, code, "endchar"])
    builder.setupCFF("Deep", {}, strings, {})
    return _saved(builder)


def _variable(builder: FontBuilder, composites: dict[str, list[Any]], condition: Any) -> bytes:
    """A `VARC` table: each glyph of `composites` drawn from its components."""
    table: Any = tables.VARC()
    table.Version = 0x00010000
    table.Coverage = tables.Coverage()
    table.Coverage.glyphs = list(composites)
    table.MultiVarStore = table.AxisIndicesList = table.ConditionList = None
    if condition is not None:
        table.ConditionList = tables.ConditionList()
        table.ConditionList.ConditionTable = [condition]
        table.ConditionList.ConditionCount = 1
    table.VarCompositeGlyphs = tables.VarCompositeGlyphs()
    records = []
    for components in composites.values():
        record: Any = tables.VarCompositeGlyph()
        record.components = components
        records.append(record)
    table.VarCompositeGlyphs.VarCompositeGlyph = records
    builder.font["VARC"] = newTable("VARC")
    builder.font["VARC"].table = table
    return _saved(builder)


def _component(name: str, condition: int | None = None) -> Any:
    part: Any = tables.VarComponent()
    part.glyphName = name
    part.conditionIndex = condition
    return part


def _variable_composites(at: str = PROBED) -> bytes:
    names = [f"c{index}" for index in range(LEVELS)]
    order = [".notdef", "leaf", *names]
    builder = _builder(order, {ord(at): names[-1]}, truetype=True)
    builder.setupGlyf({name: TTGlyphPen(None).glyph() for name in order})
    below = ["leaf", *names]
    composites = {
        name: [_component(part), _component(part)] for name, part in zip(names, below, strict=False)
    }
    return _variable(builder, composites, None)


def _variable_conditions(at: str = PROBED) -> bytes:
    """One variable composite whose condition is an AND of one AND, twice, level on level.

    Fifteen levels, not forty: fontTools walks the whole tree to write it. That is already
    past the bound, at sixty-five thousand conditions to evaluate.
    """
    order = [".notdef", "leaf", "c"]
    builder = _builder(order, {ord(at): "c"}, truetype=True)
    builder.setupGlyf({name: TTGlyphPen(None).glyph() for name in order})
    condition: Any = tables.ConditionTable()
    condition.Format, condition.DefaultValue, condition.VarIdx = 2, 1, 0xFFFFFFFF
    for _ in range(15):
        both: Any = tables.ConditionTable()
        both.Format, both.ConditionCount = 3, 2
        both.ConditionTable = [condition, condition]
        condition = both
    return _variable(builder, {"c": [_component("leaf", 0)]}, condition)


def _cff2(at: str = PROBED) -> bytes:
    return _subroutines(at, outlines="CFF2")


BOMBS: dict[str, Callable[[str], bytes]] = {
    "glyf": _composites,
    "cff": _subroutines,
    "cff2": _cff2,
    "seac": _accents,
    "varc": _variable_composites,
    "varc-conditions": _variable_conditions,
}


@pytest.fixture(params=BOMBS.values(), ids=list(BOMBS))
def bomb(request: pytest.FixtureRequest) -> Callable[[str], bytes]:
    return request.param


class TestAProbedLetter:
    """What the probe draws is refused as the face is read: a finding about the file."""

    def test_it_is_no_font(self, bomb: Callable[[str], bytes], work: _Counter):
        assert PROBED in _PROBED
        with pytest.raises(MalformedAssetError) as raised:
            Font.from_bytes(bomb(PROBED))
        assert raised.value.rule == "font-file"

    def test_the_finding_is_at_the_key_that_names_it(
        self, bomb: Callable[[str], bytes], work: _Counter
    ):
        (finding,) = diagnose_source(
            "lettering: {font: {regular: fonts/a.ttf, italic: fonts/b.ttf}}\n"
            "cast: {alice: {reference: alice}}\n"
            "script: [{say: {by: alice, text: Hello.}}]\n",
            base={"fonts/a.ttf": OTHER_REGULAR.read_bytes(), "fonts/b.ttf": bomb(PROBED)},
        )
        assert (finding.rule, finding.path) == ("font-file", ("lettering", "font", "italic"))


class TestALaterLetter:
    """What the probe leaves is refused when it is asked for, drawn or printed."""

    @pytest.mark.parametrize("read", ["outline", "glyph_pdf_path"])
    def test_drawing_it_is_refused_each_time(
        self, bomb: Callable[[str], bytes], read: str, work: _Counter
    ):
        assert LATER not in _PROBED
        metrics = FontMetrics(Path("fonts/a.ttf"), data=bomb(LATER))
        metrics.probe()
        for _ in range(2):
            with pytest.raises(MalformedAssetError, match=r"its outlines cannot be read$"):
                getattr(metrics, read)(LATER)

    def test_print_refuses_it_before_the_subsetter_walks_it(
        self, bomb: Callable[[str], bytes], work: _Counter
    ):
        metrics = FontMetrics(Path("fonts/a.ttf"), data=bomb(LATER))
        with pytest.raises(RenderError, match=r"cannot be embedded in print"):
            pdf_font(metrics, LATER)
        assert work.calls["Subsetter.subset"] == 0
        with pytest.raises(MalformedAssetError, match=r"its outlines cannot be read$"):
            metrics.refuse_unbounded(LATER)


@pytest.mark.parametrize(
    "bomb",
    [_composites, _subroutines],
    ids=["glyf", "cff"],
)
def test_print_refuses_a_notdef_that_expands_without_end(
    bomb: Callable[..., bytes], work: _Counter
):
    """Every subset keeps `.notdef`, whatever is lettered."""
    metrics = FontMetrics(Path("fonts/a.ttf"), data=bomb(LATER, notdef=True))
    with pytest.raises(RenderError, match=r"cannot be embedded in print"):
        pdf_font(metrics, LATER)
    assert work.calls["Subsetter.subset"] == 0


def _colours(at: str) -> bytes:
    """A colour face whose glyph paints the colour glyph below it twice, level on level."""
    names = [f"c{index}" for index in range(LEVELS)]
    order = [".notdef", "leaf", *names]
    builder = _builder(order, {ord(at): names[-1]}, truetype=True)
    builder.setupGlyf({name: TTGlyphPen(None).glyph() for name in order})
    solid = {"Format": otTables.PaintFormat.PaintSolid, "PaletteIndex": 0, "Alpha": 1.0}
    paints: dict[str, Any] = {
        "leaf": {"Format": otTables.PaintFormat.PaintGlyph, "Glyph": "leaf", "Paint": solid}
    }
    below = "leaf"
    for name in names:
        again = {"Format": otTables.PaintFormat.PaintColrGlyph, "Glyph": below}
        paints[name] = {
            "Format": otTables.PaintFormat.PaintComposite,
            "CompositeMode": "src_over",
            "SourcePaint": dict(again),
            "BackdropPaint": dict(again),
        }
        below = name
    builder.font["COLR"] = buildCOLR(paints, version=1, glyphMap=builder.font.getReverseGlyphMap())
    builder.font["CPAL"] = buildCPAL([[(0, 0, 0, 1)]])
    return _saved(builder)


def test_print_never_walks_a_faces_colour_layers(work: _Counter):
    """A letter is printed as its outline, as the SVG draws it, so the layers are let go."""
    font = pdf_font(FontMetrics(Path("fonts/a.ttf"), data=_colours(PROBED)), PROBED)
    assert work.calls["Paint.iterPaintSubTables"] == 0
    assert not {"COLR", "CPAL"} & set(TTFont(io.BytesIO(font.program)).keys())


def test_the_outlines_counted_are_the_ones_drawn(work: _Counter):
    """A face with `CFF ` and `CFF2` both is drawn from `CFF2`: a sound `CFF ` hides nothing."""
    sound: Any = TTFont(io.BytesIO(_subroutines(levels=1, calls=1)))
    both: Any = TTFont(io.BytesIO(_cff2()))
    both.recalcBBoxes = False
    both["CFF "] = sound["CFF "]
    out = io.BytesIO()
    both.save(out)
    with pytest.raises(MalformedAssetError, match=r"its outlines cannot be read$"):
        FontMetrics(data=out.getvalue()).outline(PROBED)


def _numbers(tokens: int) -> list[int | str]:
    """A program of so many numbers and operators that calls nothing."""
    triples, pairs = divmod(tokens - 4, 3)
    while pairs % 2:
        triples, pairs = triples - 1, pairs + 3
    program = [0, 0, "rmoveto", *[1, 0, "rlineto"] * triples, *[1, "hlineto"] * (pairs // 2)]
    program.append("endchar")
    assert len(program) == tokens
    return program


def _strings(programs: dict[str, list[Any]], at: str, b: str | None = None) -> FontBuilder:
    """A CFF face of these charstrings, `.notdef` added: the probed letter at one, `B` at `b`."""
    order = [".notdef", *programs]
    cmap = {ord(PROBED): at} if b is None else {ord(PROBED): at, ord("B"): b}
    builder = _builder(order, cmap, truetype=False)
    every = {".notdef": ["endchar"], **programs}
    strings = {
        name: psCharStrings.T2CharString(program=list(program)) for name, program in every.items()
    }
    builder.setupCFF("Test", {}, strings, {})
    return builder


def _charstring(tokens: int) -> bytes:
    return _saved(_strings({"g": _numbers(tokens)}, "g"))


def _code(name: str) -> int:
    return StandardEncoding.index(name)


def _accented(tokens: int) -> bytes:
    """A `seac` glyph, its width first, on a base of so many numbers and operators."""
    accent = [500, 0, 0, _code("B"), _code("C"), "endchar"]
    programs = {"A": accent, "B": _numbers(tokens), "C": ["endchar"]}
    return _saved(_strings(programs, "A"))


def _accent_chain(levels: int) -> bytes:
    """`seac` glyphs, each the one below and a space: as deep as it is long."""
    names = [name for name in StandardEncoding if name not in {".notdef", "space"}][: levels + 1]
    programs: dict[str, list[Any]] = {"space": ["endchar"], names[0]: _numbers(10)}
    for below, name in itertools.pairwise(names):
        programs[name] = [0, 0, _code(below), _code("space"), "endchar"]
    return _saved(_strings(programs, names[-1]))


def _leaf(points: int) -> bytes:
    """One simple glyph of so many points, and nothing that names it."""
    builder = _builder([".notdef", "leaf"], {ord(PROBED): "leaf"}, truetype=True)
    glyphs = {".notdef": TTGlyphPen(None).glyph(), "leaf": _outline(points)}
    builder.setupGlyf(glyphs, calcGlyphBounds=False)
    return _saved(builder)


def _and_empty(points: int) -> bytes:
    """A composite of a simple glyph and of an empty one."""
    order = [".notdef", "leaf", "empty", "c"]
    builder = _builder(order, {ord(PROBED): "c"}, truetype=True)
    glyphs: dict[str, Any] = {
        ".notdef": TTGlyphPen(None).glyph(),
        "leaf": _outline(points),
        "empty": TTGlyphPen(None).glyph(),
    }
    pen = TTGlyphPen(glyphs)
    pen.addComponent("leaf", (1, 0, 0, 1, 0, 0))
    pen.addComponent("empty", (1, 0, 0, 1, 0, 0))
    glyphs["c"] = _boxed(pen.glyph())
    builder.setupGlyf(glyphs, calcGlyphBounds=False)
    return _saved(builder)


def _true() -> Any:
    condition: Any = tables.ConditionTable()
    condition.Format, condition.DefaultValue, condition.VarIdx = 2, 1, 0xFFFFFFFF
    return condition


def _holding(form: int, *inner: Any) -> Any:
    """A condition of conditions: all of them (3), any of them (4), or not the one (5)."""
    condition: Any = tables.ConditionTable()
    condition.Format = form
    if form == 5:
        condition.ConditionTable = inner[0]
    else:
        condition.ConditionTable, condition.ConditionCount = list(inner), len(inner)
    return condition


def _negated(times: int) -> Any:
    condition = _true()
    for _ in range(times):
        condition = _holding(5, condition)
    return condition


def _composed(
    composites: dict[str, list[Any]], at: str, *, points: int = 3, condition: Any = None
) -> bytes:
    """A variable-composite face: `leaf` and each composite's own outline of so many points."""
    order = [".notdef", "leaf", *composites]
    builder = _builder(order, {ord(PROBED): at}, truetype=True)
    glyphs = {name: _outline(points) for name in order}
    builder.setupGlyf(glyphs, calcGlyphBounds=False)
    return _variable(builder, composites, condition)


def _conditional(points: int, condition: Any) -> bytes:
    """Two components of one leaf, the second under a condition."""
    components = [_component("leaf"), _component("leaf", 0)]
    return _composed({"c": components}, "c", points=points, condition=condition)


def _variable_chain(levels: int) -> bytes:
    names = [f"c{index}" for index in range(levels)]
    composites = {name: [_component(below)] for below, name in itertools.pairwise(["leaf", *names])}
    return _composed(composites, names[-1])


#: Six condition tables: not all of a true one and either of two.
def _six() -> Any:
    return _holding(5, _holding(3, _true(), _holding(4, _true(), _true())))


class TestASoundFace:
    """Each way of building a glyph draws, when it is within the bounds."""

    def test_variable_composites(self):
        data = _conditional(3, _holding(4, _true(), _holding(3, _true(), _negated(2))))
        assert FontMetrics(data=data).outline(PROBED).count("Z") == 2

    def test_a_seac_accent(self):
        assert FontMetrics(data=_accented(10)).outline(PROBED).count("Z") == 1

    def test_local_subroutines(self):
        builder = _strings({"g": [0, 0, "rmoveto", -107, "callsubr", "endchar"]}, "g")
        face: Any = builder.font["CFF "]
        private = face.cff[0].Private
        private.Subrs = SubrsIndex()
        program = [100, 0, "rlineto", 0, 100, "rlineto", "return"]
        subroutine = psCharStrings.T2CharString(program=program)
        subroutine.private, subroutine.globalSubrs = private, face.cff.GlobalSubrs
        private.Subrs.append(subroutine)
        assert FontMetrics(data=_saved(builder)).outline(PROBED) == "M0 0H100V100Z"

    def test_a_variable_cff2(self):
        """`blend` reads how many regions there are from the glyph's private dictionary."""
        builder = _builder([".notdef", "g"], {ord(PROBED): "g"}, truetype=False)
        builder.setupNameTable({"familyName": "Test", "styleName": "Regular"})
        builder.setupFvar([("wght", 100, 400, 900, "Weight")], [])
        program = [0, 5, 1, "blend", 0, "rmoveto", 100, 0, "rlineto", 0, 100, "rlineto"]
        strings = {
            ".notdef": psCharStrings.T2CharString(program=[]),
            "g": psCharStrings.T2CharString(program=program),
        }
        builder.setupCFF2(strings, regions=[{"wght": (0, 1, 1)}])
        assert "100" in FontMetrics(data=_saved(builder)).outline(PROBED)

    def test_the_extended_glyph_table(self):
        """`GLYF`, with `LOCA`, `MAXP` and `HMTX`, is drawn before `glyf` when a face has it."""
        font: Any = TTFont(io.BytesIO(_composites(levels=1)))
        font.getReverseGlyphMap()
        for name in font.getGlyphOrder():
            assert font["glyf"][name] is not None
        for old, new in (("glyf", "GLYF"), ("maxp", "MAXP")):
            table: Any = newTable(new)
            table.__dict__.update(
                {key: value for key, value in font[old].__dict__.items() if key != "tableTag"}
            )
            font[new] = table
        metrics: Any = newTable("HMTX")
        metrics.metrics = dict(font["hmtx"].metrics)
        font["HMTX"], font["LOCA"] = metrics, newTable("LOCA")
        del font["glyf"], font["loca"]
        font.recalcBBoxes = False
        out = io.BytesIO()
        font.save(out)
        assert FontMetrics(data=out.getvalue()).outline(PROBED).count("Z") == 2


@pytest.mark.parametrize(
    ("within", "past"),
    [
        # One part, and the points it brings.
        (
            lambda: _composites(levels=1, parts=1, points=MAX_GLYPH_WORK - 1),
            lambda: _composites(levels=1, parts=1, points=MAX_GLYPH_WORK),
        ),
        # A charstring run once, and each of its numbers and operators.
        (lambda: _charstring(MAX_GLYPH_WORK - 1), lambda: _charstring(MAX_GLYPH_WORK)),
        (
            lambda: _composites(levels=MAX_GLYPH_NESTING, parts=1),
            lambda: _composites(levels=MAX_GLYPH_NESTING + 1, parts=1),
        ),
        # The leaf subroutine is one level more than the levels that call it.
        (
            lambda: _subroutines(levels=MAX_GLYPH_NESTING - 1, calls=1),
            lambda: _subroutines(levels=MAX_GLYPH_NESTING, calls=1),
        ),
        # A simple glyph's points, a part's and an empty part's.
        (lambda: _leaf(MAX_GLYPH_WORK), lambda: _leaf(MAX_GLYPH_WORK + 1)),
        (lambda: _and_empty(MAX_GLYPH_WORK - 2), lambda: _and_empty(MAX_GLYPH_WORK - 1)),
        # A `seac` glyph is its own charstring and both of those it names.
        (lambda: _accented(MAX_GLYPH_WORK - 12), lambda: _accented(MAX_GLYPH_WORK - 11)),
        (lambda: _accent_chain(MAX_GLYPH_NESTING), lambda: _accent_chain(MAX_GLYPH_NESTING + 1)),
        # Two components and six condition tables, then seven.
        (
            lambda: _conditional(MAX_GLYPH_WORK // 2 - 4, _six()),
            lambda: _conditional(MAX_GLYPH_WORK // 2 - 4, _holding(5, _six())),
        ),
        # A component that names its own glyph is that glyph's plain outline.
        (
            lambda: _composed({"c": [_component("c")]}, "c", points=MAX_GLYPH_WORK - 1),
            lambda: _composed({"c": [_component("c")]}, "c", points=MAX_GLYPH_WORK),
        ),
        (
            lambda: _variable_chain(MAX_GLYPH_NESTING),
            lambda: _variable_chain(MAX_GLYPH_NESTING + 1),
        ),
        (
            lambda: _conditional(3, _negated(MAX_GLYPH_NESTING)),
            lambda: _conditional(3, _negated(MAX_GLYPH_NESTING + 1)),
        ),
    ],
    ids=[
        "points-and-parts",
        "charstring",
        "composites-deep",
        "subroutines-deep",
        "simple-points",
        "empty-part",
        "seac",
        "seac-deep",
        "conditions",
        "own-outline",
        "variable-deep",
        "conditions-deep",
    ],
)
def test_a_glyph_is_refused_one_past_the_bound_and_not_at_it(
    within: Callable[[], bytes], past: Callable[[], bytes]
):
    assert FontMetrics(data=within()).outline(PROBED)
    with pytest.raises(MalformedAssetError, match=r"its outlines cannot be read$"):
        FontMetrics(data=past()).outline(PROBED)


def _part_of_itself() -> bytes:
    order = [".notdef", "leaf", "c"]
    builder = _builder(order, {ord(PROBED): "c"}, truetype=True)
    glyphs: dict[str, Any] = {".notdef": TTGlyphPen(None).glyph(), "leaf": _outline(3)}
    pen = TTGlyphPen(glyphs)
    pen.addComponent("leaf", (1, 0, 0, 1, 0, 0))
    glyphs["c"] = _boxed(pen.glyph())
    glyphs["c"].components[0].glyphName = "c"
    builder.setupGlyf(glyphs, calcGlyphBounds=False)
    return _saved(builder)


@pytest.mark.parametrize(
    "data",
    [
        _part_of_itself,
        lambda: _composed({"a": [_component("b")], "b": [_component("a")]}, "a"),
        lambda: _saved(_strings({"A": [0, 0, _code("A"), _code("A"), "endchar"]}, "A")),
        lambda: _subroutines(levels=0, calls=1, itself=True),
    ],
    ids=["composite", "variable", "seac", "subroutine"],
)
def test_a_glyph_that_is_a_part_of_itself_is_refused_by_the_bound(data: Callable[[], bytes]):
    """By the bound, at the same depth wherever it is asked from: never by Python's own."""
    face = data()
    with pytest.raises(MalformedAssetError, match=r"its outlines cannot be read$") as raised:
        FontMetrics(data=face).outline(PROBED)
    assert isinstance(raised.value.__cause__, MalformedAssetError)
    assert str(raised.value.__cause__).endswith(f"nests more than {MAX_GLYPH_NESTING} deep")


def _composite_ladder() -> bytes:
    """`B` is 64 parts above the leaf, and the probed letter one more, through the same ones."""
    names = [f"c{index}" for index in range(MAX_GLYPH_NESTING)]
    order = [".notdef", "leaf", *names, "low", "high"]
    builder = _builder(order, {ord(PROBED): "low", ord("B"): "high"}, truetype=True)
    glyphs: dict[str, Any] = {".notdef": TTGlyphPen(None).glyph(), "leaf": _outline(3)}
    for name, below in zip([*names, "low", "high"], ["leaf", *names, names[-2]], strict=False):
        pen = TTGlyphPen(glyphs)
        pen.addComponent(below, (1, 0, 0, 1, 0, 0))
        glyphs[name] = _boxed(pen.glyph())
    builder.setupGlyf(glyphs, calcGlyphBounds=False)
    return _saved(builder)


def _accent_ladder() -> bytes:
    """The same, in `seac` accents."""
    every = [name for name in StandardEncoding if name not in {".notdef", "space"}]
    names = every[: MAX_GLYPH_NESTING + 1]
    programs: dict[str, list[Any]] = {"space": ["endchar"], names[0]: _numbers(10)}
    for below, name in itertools.pairwise(names):
        programs[name] = [0, 0, _code(below), _code("space"), "endchar"]
    programs["low"] = [0, 0, _code(names[-1]), _code("space"), "endchar"]
    return _saved(_strings(programs, "low", b=names[-1]))


def _variable_ladder() -> bytes:
    """The same, in variable composites."""
    names = [f"c{index}" for index in range(MAX_GLYPH_NESTING)]
    order = [".notdef", "leaf", *names, "low", "high"]
    builder = _builder(order, {ord(PROBED): "low", ord("B"): "high"}, truetype=True)
    builder.setupGlyf({name: _outline(3) for name in order}, calcGlyphBounds=False)
    composites = {
        name: [_component(below)]
        for name, below in zip([*names, "low", "high"], ["leaf", *names, names[-2]], strict=False)
    }
    return _variable(builder, composites, None)


@pytest.mark.parametrize(
    "ladder",
    [_composite_ladder, _accent_ladder, _variable_ladder],
    ids=["composites", "seac", "variable"],
)
def test_a_part_met_again_is_counted_again_at_its_own_depth(ladder: Callable[[], bytes]):
    """What a part expands to is counted once and remembered; how deep it sits is not."""
    metrics = FontMetrics(data=ladder())
    # `B` reaches the bottom in 64 steps and the other in 65, through parts `B` has counted.
    assert metrics.outline("B")
    with pytest.raises(MalformedAssetError, match=r"its outlines cannot be read$"):
        metrics.outline(PROBED)


@pytest.mark.parametrize("face", list(Face), ids=[face.value for face in Face])
def test_every_glyph_of_a_shipped_face_is_within_the_bounds(face: Face):
    metrics = Typeface().face(face)
    metrics.refuse_unbounded("".join(map(chr, metrics._cmap)))
