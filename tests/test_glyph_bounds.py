"""A glyph may expand to only so much: a small font cannot name hours of drawing.

A composite glyph names other glyphs, a CFF charstring calls subroutines, and a colour glyph
paints other colour glyphs, so forty levels that each name the next one twice are a million
million parts in two kilobytes. Each way fontTools has of expanding a glyph is built here as
such a font, but variable composites: a face that has a `VARC` table is refused whole, its
table unread. Nothing here is timed: what fontTools is asked to do is counted, and a count that
runs away stops the test, which without the bound it would do before its first hour.
"""

import base64
import copy
import io
import itertools
import pickle
import struct
import zlib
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
from fontTools.ttLib import TTFont, getTableClass, newTable, ttGlyphSet
from fontTools.ttLib.tables import _g_l_y_f, otTables
from fontTools.ttLib.tables.DefaultTable import DefaultTable
from fontTools.ttLib.tables.TupleVariation import TupleVariation

import scenet
from scenet import Font, compile_panel, diagnostics, pipeline, render
from scenet.cli import main
from scenet.diagnostics import diagnose, diagnose_source
from scenet.emit.pdf import render_pdf
from scenet.emit.pdf_fonts import pdf_font
from scenet.errors import MalformedAssetError, PanelSyntaxError, RenderError
from scenet.ir import Face
from scenet.solve import text
from scenet.solve.text import (
    _PROBED,
    MAX_CONTOUR_POINTS,
    MAX_GLYPH_NESTING,
    MAX_GLYPH_WORK,
    ExtendedOutlinesError,
    FontMetrics,
    TooLargeError,
    Typeface,
    VariableCompositesError,
)
from tests.borrowed_faces import OTHER_REGULAR

#: Levels of two parts each: a million million parts from the top, and a two-kilobyte file.
LEVELS = 40

#: A letter the probe draws when a face is read, and one it leaves for later.
PROBED, LATER = "H", "\u00e9"


def _unpacked(packed: str) -> bytes:
    return zlib.decompress(base64.b85decode(packed))


#: fontTools reads the extended outline tables from 4.68. An older one, which the range
#: admits and Pyodide ships, keeps them as bytes and draws the classic `glyf`.
READS_EXTENDED = getTableClass("GLYF") is not DefaultTable

# Two small faces, kept as bytes because no fontTools below 4.68 can build them. Each is a
# face of `_composites(levels=1)` with `glyf`, `maxp` and `hmtx` compiled again as `GLYF`,
# `MAXP` and `HMTX`, beside an empty `LOCA` that fontTools fills.
#: The extended tables alone, drawing two triangles.
EXTENDED_ALONE = _unpacked(
    "c-n<hO)o=16g~6i)kl0Sh{Uc<1PkILT0#>V#S3jJNR$mP?W3XPr8Keh6D%wwHWn5ZBG!HZ;wM;2_yM(k&djTZM$$"
    "8xJNMjs=iZq+0|B5FXONg(Ol&SpFNJNu$kRG#CD+q|H)=30Ra7E17efoW$#2M;lCkuPA*Ax(QG`-!!(;RP@oPX><"
    "U5&y?V=4=<PYTIImgZpz1*);f8~tiXpkXqihh&4H&-}06=hXV+^YNq`_zRAgM5HIcxV@#l(oE1{!YH(9vz<?l%6k"
    "GKT19Vbr;TT__k-eBl-m?KUKDmt;pl=wF0R!YjBSYdXv9=0)HX2MOL|iT1ZhA=Lo<=ef-HjLvXQR$)HXY#8XW??S"
    "5aXwbe<wD1}~46+vlgZh4+By~k=L6OoE8^a({JQzIF(n9Z~_@ojzGKs!3)j^nO6d!@WxL>vx>i&e@!l#qvw;(uMJ"
    "=?M$*gP3{8-Ze7*`#_wtPuw{=F(K%MKCN%<(-93ys{8&-4fXE?>O2DQ4OgB|i~"
)
#: The extended tables, drawing two triangles, beside classic ones that draw one.
EXTENDED_BESIDE_CLASSIC = _unpacked(
    "c-n<h%Ps^#6g}0|Uh!IxN$f@<L_$2mj35y)=y+rViPwV4XfvUQ4kj5pA7Ei&XX6WefcOBce1JU*i48kRJ5@a<V<O"
    "y6-MZ)ATld_$T@U~oa0-d7>AAJ3k(ogSShw_cIrGb_6;HHay-?N7B`3yFiwN;MarON8>VhStj(<|MCYO5pCp!{Xf"
    "XEPUrLxLLJuZnKi3if&$<9dU;0E*Sh}$!++U|b1UZ(xZ70b{eTZ3Wdw-L8xvd4L$nIP^opLdW_<Zt46TjQ+C`><g"
    "#?hr@!Rn|>9v%8EB5U=<LN5^})`wQYT;$G;xa<#mz<u@BgKOm*P7oOK+H>G<)q^@j)XJj-ODv1gF6k$BFh%J<h6z"
    "}336|nKY{HQ)g;pV`RQBx?2yRv-x!#NeXbtlc#!tA!rptcQmf*{nvO$n2pt3l$NeX>ShJT8PKV6sDRWij7ItY8as"
    "BT-<kA|k6@Lr*nphPK5Q)|7Bvf6-0nJavc!Tz)<lsnf{8gTmo&Q!ASxiTL1b&s95Cs`uZ1+f9b)TF>Wu7491e&;R"
    "w)fG@H0TY&"
)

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


def _outline(points: int, contours: int | None = None) -> Any:
    """A simple glyph of so many points, in contours short enough unless their number is said."""
    contours = contours or -(-points // MAX_CONTOUR_POINTS)
    pen = TTGlyphPen(None)
    each, over = divmod(points, contours)
    for contour in range(contours):
        pen.moveTo((0, 0))
        for index in range(1, each + (contour < over)):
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


def _accents_twice(at: str = PROBED) -> bytes:
    """`seac` asked for twice by one charstring: fontTools draws what every `endchar` names."""
    every = [name for name in StandardEncoding if name not in {".notdef", "space"}]
    names = every[: LEVELS + 1]
    space = StandardEncoding.index("space")
    programs: dict[str, list[Any]] = {"space": ["endchar"], names[0]: ["endchar"]}
    for below, name in itertools.pairwise(names):
        code = StandardEncoding.index(below)
        programs[name] = [0, 0, code, code, "endchar", 0, 0, space, space, "endchar"]
    builder = _builder([".notdef", *programs], {ord(at): names[-1]}, truetype=False)
    strings = {
        name: psCharStrings.T2CharString(program=program)
        for name, program in {".notdef": ["endchar"], **programs}.items()
    }
    builder.setupCFF("Deep", {}, strings, {})
    return _saved(builder)


def _variable(
    builder: FontBuilder,
    composites: dict[str, list[Any]],
    axes: list[list[int]] | None = None,
) -> bytes:
    """A `VARC` table: each glyph of `composites` drawn from its components."""
    table: Any = tables.VARC()
    table.Version = 0x00010000
    table.Coverage = tables.Coverage()
    table.Coverage.glyphs = list(composites)
    table.MultiVarStore = table.AxisIndicesList = table.ConditionList = None
    if axes is not None:
        table.AxisIndicesList = tables.AxisIndicesList()
        table.AxisIndicesList.Item = axes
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


def _component(name: str) -> Any:
    part: Any = tables.VarComponent()
    part.glyphName = name
    return part


def _cff2(at: str = PROBED) -> bytes:
    return _subroutines(at, outlines="CFF2")


def _moved(name: str, values: int = 1) -> Any:
    """A component that sets the face's one axis, so many times over."""
    part = _component(name)
    part.axisIndicesIndex, part.axisValues = 0, (0.5,) * values
    return part


def _with_an_axis(builder: FontBuilder) -> None:
    builder.setupNameTable({"familyName": "Deep", "styleName": "Regular"})
    builder.setupFvar([("wght", 100, 400, 900, "Weight")], [])


def _blended(program: list[Any], at: str, *, subroutines: list[list[Any]], regions: bool) -> bytes:
    """A variable composite of a `CFF2` glyph it draws away from the default, where
    fontTools' interpreter reads `blend` another way than at it."""
    builder = _builder([".notdef", "g", "c"], {ord(at): "c"}, truetype=False)
    _with_an_axis(builder)
    strings = {
        ".notdef": psCharStrings.T2CharString(program=[]),
        "g": psCharStrings.T2CharString(program=program),
        "c": psCharStrings.T2CharString(program=[]),
    }
    builder.setupCFF2(strings, regions=[{"wght": (0, 1, 1)}])
    face: Any = builder.font["CFF2"].cff
    if not regions:
        data = face.topDictIndex[0].VarStore.otVarStore.VarData[0]
        data.VarRegionIndex, data.VarRegionCount, data.NumShorts = [], 0, 0
    for each in subroutines:
        subroutine = psCharStrings.T2CharString(program=each)
        subroutine.private = face.topDictIndex[0].FDArray[0].Private
        subroutine.globalSubrs = face.GlobalSubrs
        face.GlobalSubrs.append(subroutine)
    return _variable(builder, {"c": [_moved("g")]}, [[0]])


def _blend_of_minus_one(at: str = PROBED) -> bytes:
    """`blend` of minus one number: at the default the first of the stack stays, away from
    it every one does, so two readings call two subroutines. Only the second expands."""
    bias = 107
    subroutines = [
        [level - 1 - bias, "callgsubr"] * 2 if level else [] for level in range(LEVELS + 1)
    ]
    program = [0, 0, "rmoveto", -bias, LEVELS - bias, -1, "blend", "callgsubr"]
    return _blended(program, at, subroutines=subroutines, regions=True)


def _blends_of_no_region(at: str = PROBED) -> bytes:
    """`blend`s that keep their 8,000 numbers: each is walked again by each of 4,000."""
    program = [0, 0, "rmoveto", *[0] * 8_000, *[8_000, "blend"] * 4_000, "rlineto"]
    return _blended(program, at, subroutines=[], regions=False)


def _many_axis_values(at: str = PROBED) -> bytes:
    """A component that sets an axis 100,000 times over, met two thousand times."""
    names = [f"c{index}" for index in range(11)]
    order = [".notdef", "leaf", "x", *names]
    builder = _builder(order, {ord(at): names[-1]}, truetype=True)
    _with_an_axis(builder)
    builder.setupGlyf({name: _outline(3) for name in order}, calcGlyphBounds=False)
    composites = {"x": [_moved("leaf", 100_000)]}
    for below, name in itertools.pairwise(["x", *names]):
        composites[name] = [_component(below), _component(below)]
    return _variable(builder, composites, [[0] * 100_000])


def _many_deltas(at: str = PROBED) -> bytes:
    """A glyph of 4,000 `gvar` tuples, applied again by each of 2,000 components."""
    order = [".notdef", "leaf", "c"]
    builder = _builder(order, {ord(at): "c"}, truetype=True)
    _with_an_axis(builder)
    builder.setupGlyf({name: _outline(3) for name in order}, calcGlyphBounds=False)
    builder.setupHorizontalMetrics(dict.fromkeys(order, (500, 0)))
    moves = [(1, 0), *[(0, 0)] * 6]
    builder.setupGvar(
        {"leaf": [TupleVariation({"wght": (0, 1.0, 1.0)}, moves) for _ in range(4_000)]}
    )
    return _variable(builder, {"c": [_moved("leaf") for _ in range(2_000)]}, [[0]])


BOMBS: dict[str, Callable[[str], bytes]] = {
    "glyf": _composites,
    "cff": _subroutines,
    "cff2": _cff2,
    "seac": _accents,
    "seac-twice": _accents_twice,
}


def _referring(
    cmap: dict[int, str] | None = None, *, own: bool = False, table: bool = True
) -> bytes:
    """`c` drawn from `leaf` through `VARC`, its own outline empty, as such faces are mostly
    built; `own` draws an outline of its own beside the part, and `table` can leave the
    `VARC` table out of the same face."""
    order = [".notdef", "leaf", "c"]
    builder = _builder(order, cmap or {ord(PROBED): "c"}, truetype=True)
    glyphs: dict[str, Any] = {name: TTGlyphPen(None).glyph() for name in order}
    glyphs["leaf"] = _outline(3)
    if own:
        glyphs["c"] = _outline(3)
    builder.setupGlyf(glyphs, calcGlyphBounds=False)
    if not table:
        return _saved(builder)
    parts = [_component("c")] if own else []
    return _variable(builder, {"c": [*parts, _component("leaf")]})


#: Faces with a `VARC` table: sound ones, and four whose drawing did not end though each
#: glyph counted as small, being drawn with data a count of the parts never reads.
VARIABLE_COMPOSITES: dict[str, Callable[[], bytes]] = {
    "empty-fallbacks": _referring,
    "own-outline-and-part": lambda: _referring(own=True),
    "outside-the-probe": lambda: _referring({ord(PROBED): "leaf", ord(LATER): "c"}),
    "blend-of-minus-one": _blend_of_minus_one,
    "blends-of-no-region": _blends_of_no_region,
    "axis-values": _many_axis_values,
    "gvar-tuples": _many_deltas,
}

VARC_WORDS = (
    "draws letters from variable composites (its `VARC` table), which Scenet does not draw: "
    "use a version of the font without them"
)


@pytest.mark.parametrize("face", VARIABLE_COMPOSITES.values(), ids=list(VARIABLE_COMPOSITES))
def test_a_face_with_variable_composites_is_refused_and_its_table_never_read(
    face: Callable[[], bytes], work: _Counter
):
    data = face()
    work.watch(getTableClass("VARC"), "decompile", 0)
    with pytest.raises(MalformedAssetError) as raised:
        Font.from_bytes(data)
    assert (raised.value.rule, raised.value.detail) == ("font-file", f"this font {VARC_WORDS}")


def test_the_finding_for_variable_composites_is_at_the_key_that_names_them():
    (finding,) = diagnose_source(
        "lettering: {font: {regular: fonts/a.ttf, italic: fonts/b.ttf}}\n"
        "cast: {alice: {reference: alice}}\n"
        "script: [{say: {by: alice, text: Hello.}}]\n",
        base={"fonts/a.ttf": OTHER_REGULAR.read_bytes(), "fonts/b.ttf": _referring()},
    )
    assert (finding.rule, finding.path) == ("font-file", ("lettering", "font", "italic"))
    assert finding.message == f"font file 'fonts/b.ttf' {VARC_WORDS}"


NEEDS_NEWER = (
    "has its letters only in the extended `GLYF` table, which needs fontTools 4.68 or later: "
    "update fontTools, or use a version of the font with a `glyf` table"
)


def _no_class(_tag: str) -> type[DefaultTable]:
    return DefaultTable


@pytest.fixture
def before_extended_tables(monkeypatch: pytest.MonkeyPatch) -> None:
    """A fontTools below 4.68, which has no class for `GLYF`: CI runs no suite on one."""
    monkeypatch.setattr(text, "getTableClass", _no_class)


@pytest.mark.usefixtures("before_extended_tables")
def test_a_face_with_only_the_extended_table_says_which_fonttools_it_needs():
    with pytest.raises(MalformedAssetError) as raised:
        Font.from_bytes(EXTENDED_ALONE)
    assert (raised.value.rule, raised.value.detail) == ("font-file", f"this font {NEEDS_NEWER}")

    (finding,) = diagnose_source(
        "lettering: {font: {regular: fonts/a.ttf}}\n"
        "cast: {alice: {reference: alice}}\n"
        "script: [{say: {by: alice, text: Hello.}}]\n",
        base={"fonts/a.ttf": EXTENDED_ALONE},
    )
    assert (finding.rule, finding.path) == ("font-file", ("lettering", "font", "regular"))
    assert finding.message == f"font file 'fonts/a.ttf' {NEEDS_NEWER}"


@pytest.mark.usefixtures("before_extended_tables")
def test_a_face_that_also_has_the_classic_table_is_not_refused():
    assert Font.from_bytes(EXTENDED_BESIDE_CLASSIC)


def test_the_same_face_without_the_table_draws_its_own_outline():
    data = _referring(own=True, table=False)
    assert Font.from_bytes(data)
    assert FontMetrics(data=data).outline(PROBED).count("Z") == 1


def test_bytes_too_large_to_letter_with_are_said_to_be(work: _Counter):
    with pytest.raises(MalformedAssetError) as raised:
        Font.from_bytes(_composites())
    assert raised.value.rule == "font-file"
    assert raised.value.detail.startswith("this font is too large to letter with: a glyph of it")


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
            with pytest.raises(MalformedAssetError, match=r"is too large to letter with") as raised:
                getattr(metrics, read)(LATER)
            assert raised.value.rule == "font-file"

    def test_print_refuses_it_before_the_subsetter_walks_it(
        self, bomb: Callable[[str], bytes], work: _Counter
    ):
        metrics = FontMetrics(Path("fonts/a.ttf"), data=bomb(LATER))
        with pytest.raises(RenderError) as refused:
            pdf_font(metrics, LATER)
        said = str(refused.value)
        assert said.startswith("fonts/a.ttf cannot be embedded in print: this font is too large ")
        assert "--live-text" not in said
        assert work.calls["Subsetter.subset"] == 0
        with pytest.raises(MalformedAssetError, match=r"is too large to letter with") as raised:
            metrics.refuse_unbounded(LATER)
        assert raised.value.rule == "font-file"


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


def _beside(table: str) -> bytes:
    """A sound letter, and beside it a bomb that only `table` leads to."""
    sound = [0, 0, "rmoveto", 100, "hlineto", 100, "vlineto", "endchar"]
    builder = _builder([".notdef", "ok", "g"], {ord(PROBED): "ok"}, truetype=False)
    bias = 107
    programs = {".notdef": ["endchar"], "ok": sound}
    programs["g"] = [0, 0, "rmoveto", LEVELS - bias, "callgsubr", "endchar"]
    strings = {
        name: psCharStrings.T2CharString(program=program) for name, program in programs.items()
    }
    builder.setupCFF("Deep", {}, strings, {})
    face: Any = builder.font["CFF "]
    for level in range(LEVELS + 1):
        below = [level - 1 - bias, "callgsubr"] * 2 if level else []
        subroutine = psCharStrings.T2CharString(program=[*below, "return"])
        subroutine.private, subroutine.globalSubrs = face.cff[0].Private, face.cff.GlobalSubrs
        face.cff.GlobalSubrs.append(subroutine)
    if table == "MATH":
        record: Any = tables.MathGlyphVariantRecord()
        record.VariantGlyph, record.AdvanceMeasurement = "g", 1
        grown: Any = tables.MathGlyphConstruction()
        grown.GlyphAssembly, grown.MathGlyphVariantRecord, grown.VariantCount = None, [record], 1
        variants: Any = tables.MathVariants()
        variants.MinConnectorOverlap, variants.HorizGlyphCount, variants.VertGlyphCount = 0, 0, 1
        variants.HorizGlyphCoverage, variants.HorizGlyphConstruction = None, []
        variants.VertGlyphCoverage, variants.VertGlyphConstruction = tables.Coverage(), [grown]
        variants.VertGlyphCoverage.glyphs = ["ok"]
        math: Any = newTable("MATH")
        math.table = tables.MATH()
        math.table.Version, math.table.MathVariants = 0x00010000, variants
        math.table.MathConstants = math.table.MathGlyphInfo = None
        builder.font["MATH"] = math
    else:
        # One baseline for every glyph, taken from the points of the "standard glyph": `g`.
        baselines: Any = DefaultTable("bsln")
        baselines.data = struct.pack(">LHHH32H", 0x00010000, 2, 0, 2, *[0] * 32)
        builder.font["bsln"] = baselines
    return _saved(builder)


@pytest.mark.parametrize("table", ["MATH", "bsln"])
def test_print_adds_no_glyph_of_its_own(table: str, work: _Counter):
    """The subsetter adds the glyphs some tables name, which nothing counted."""
    font = pdf_font(FontMetrics(Path("fonts/a.ttf"), data=_beside(table)), PROBED)
    assert table not in TTFont(io.BytesIO(font.program))


def test_print_keeps_the_tables_it_reads_and_no_other():
    builder = _builder([".notdef", "g"], {ord(PROBED): "g"}, truetype=True)
    builder.setupGlyf({".notdef": TTGlyphPen(None).glyph(), "g": _outline(3)})
    builder.setupVerticalMetrics({".notdef": (500, 0), "g": (500, 0)})
    builder.setupVerticalHeader(ascent=500, descent=-500)
    for tag, data in {
        "kern": struct.pack(">HHHHHHHHHHHh", 0, 1, 0, 20, 1, 1, 6, 0, 0, 1, 1, -10),
        "gasp": struct.pack(">HHHH", 1, 1, 0xFFFF, 0x000F),
        # Drawings the subsetter needs `lxml` to read, and no PDF reader takes from a font.
        "SVG ": struct.pack(">HLLH", 0, 10, 0, 0),
        "zzzz": b"unknown",
    }.items():
        raw: Any = DefaultTable(tag)
        raw.data = data
        builder.font[tag] = raw
    font = pdf_font(FontMetrics(Path("fonts/a.ttf"), data=_saved(builder)), PROBED)
    assert set(TTFont(io.BytesIO(font.program)).keys()) == {
        "GlyphOrder", "head", "hhea", "maxp", "hmtx", "OS/2", "name", "cmap", "post",
        "glyf", "loca", "vhea", "vmtx", "gasp", "kern",
    }  # fmt: skip


def test_the_outlines_counted_are_the_ones_drawn(work: _Counter):
    """A face with `CFF ` and `CFF2` both is drawn from `CFF2`: a sound `CFF ` hides nothing."""
    sound: Any = TTFont(io.BytesIO(_subroutines(levels=1, calls=1)))
    both: Any = TTFont(io.BytesIO(_cff2()))
    both.recalcBBoxes = False
    both["CFF "] = sound["CFF "]
    out = io.BytesIO()
    both.save(out)
    with pytest.raises(MalformedAssetError, match=r"is too large to letter with"):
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


def _leaf(points: int, contours: int | None = None) -> bytes:
    """One simple glyph of so many points, and nothing that names it."""
    builder = _builder([".notdef", "leaf"], {ord(PROBED): "leaf"}, truetype=True)
    glyphs = {".notdef": TTGlyphPen(None).glyph(), "leaf": _outline(points, contours)}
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


class TestASoundFace:
    """Each way of building a glyph draws, when it is within the bounds."""

    def test_a_seac_accent(self):
        assert FontMetrics(data=_accented(10)).outline(PROBED).count("Z") == 1

    def test_a_divided_number(self):
        """`div` is the one arithmetic operator fontTools draws with."""
        program = [0, 0, "rmoveto", 301, 2, "div", 0, "rlineto", 0, 100, "rlineto", "endchar"]
        data = _saved(_strings({"g": program}, "g"))
        assert FontMetrics(data=data).outline(PROBED) == "M0 0H150.5V100Z"

    def test_hint_masks_of_one_length(self):
        metrics = FontMetrics(data=_masked(2, 8))
        assert metrics.outline(PROBED) == metrics.outline(LATER) == ""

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
        """`GLYF`, with `LOCA`, `MAXP` and `HMTX`, is drawn where fontTools reads it."""
        if not READS_EXTENDED:
            with pytest.raises(ExtendedOutlinesError):
                FontMetrics(data=EXTENDED_ALONE)
            return
        assert FontMetrics(data=EXTENDED_ALONE).outline(PROBED).count("Z") == 2

    def test_a_face_with_both_glyph_tables_is_drawn_from_the_one_fonttools_reads(self):
        """Never refused for the table fontTools leaves aside: what is measured is what
        is drawn, the extended glyph where it is read and the classic one where not."""
        face = FontMetrics(data=EXTENDED_BESIDE_CLASSIC)
        face.probe()
        assert face.outline(PROBED).count("Z") == (2 if READS_EXTENDED else 1)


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
        (lambda: _leaf(MAX_CONTOUR_POINTS, 1), lambda: _leaf(MAX_CONTOUR_POINTS + 1, 1)),
        (lambda: _and_empty(MAX_GLYPH_WORK - 2), lambda: _and_empty(MAX_GLYPH_WORK - 1)),
        # A `seac` glyph is its own charstring and both of those it names.
        (lambda: _accented(MAX_GLYPH_WORK - 12), lambda: _accented(MAX_GLYPH_WORK - 11)),
        (lambda: _accent_chain(MAX_GLYPH_NESTING), lambda: _accent_chain(MAX_GLYPH_NESTING + 1)),
    ],
    ids=[
        "points-and-parts",
        "charstring",
        "composites-deep",
        "subroutines-deep",
        "simple-points",
        "contour",
        "empty-part",
        "seac",
        "seac-deep",
    ],
)
def test_a_glyph_is_refused_one_past_the_bound_and_not_at_it(
    within: Callable[[], bytes], past: Callable[[], bytes]
):
    assert FontMetrics(data=within()).outline(PROBED)
    with pytest.raises(MalformedAssetError, match=r"is too large to letter with"):
        FontMetrics(data=past()).outline(PROBED)


def _masked(first: int, second: int) -> bytes:
    """Two glyphs of so many stem hints that call one subroutine holding a hint mask."""
    builder = _builder([".notdef", "a", "b"], {ord(PROBED): "a", ord(LATER): "b"}, truetype=False)
    calls = ["hstemhm", -107, "callgsubr", "endchar"]
    programs = {".notdef": ["endchar"], "a": [0, 1] * first + calls, "b": [0, 1] * second + calls}
    strings = {
        name: psCharStrings.T2CharString(program=program) for name, program in programs.items()
    }
    builder.setupCFF("Test", {}, strings, {})
    face: Any = builder.font["CFF "]
    # `hintmask`, one byte of mask, `return`: a glyph of nine hints or more takes that for mask.
    masked = psCharStrings.T2CharString(bytecode=b"\x13\x80\x0b")
    masked.private, masked.globalSubrs = face.cff[0].Private, face.cff.GlobalSubrs
    face.cff.GlobalSubrs.append(masked)
    return _saved(builder)


def test_one_subroutine_is_read_one_way():
    """A hint mask's length is the caller's, and what follows it is read by that length.

    fontTools keeps the first reading and fails on a caller that disagrees. Print reads the
    face again in an order of its own, and can walk nothing uncounted only because of that.
    """
    metrics = FontMetrics(data=_masked(2, 10))
    assert metrics.outline(PROBED) == ""
    with pytest.raises(MalformedAssetError, match=r"its outlines cannot be read$") as raised:
        metrics.outline(LATER)
    assert raised.value.rule == "font-file"


def test_a_long_subroutine_is_refused_before_it_is_read(work: _Counter):
    """A million bytes of numbers, then a call of itself: read again at every level."""
    builder = _strings({"g": [-107, "callgsubr", "endchar"]}, "g")
    face: Any = builder.font["CFF "]
    numbers = b"\x8b" * 1_000_000 + bytes([139 - 107, 29])
    long = psCharStrings.T2CharString(bytecode=numbers)
    long.private, long.globalSubrs = face.cff[0].Private, face.cff.GlobalSubrs
    face.cff.GlobalSubrs.append(long)
    data = _saved(builder)
    work.watch(psCharStrings.T2CharString, "getToken", 100)
    with pytest.raises(MalformedAssetError):
        Font.from_bytes(data)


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
        lambda: _saved(_strings({"A": [0, 0, _code("A"), _code("A"), "endchar"]}, "A")),
        lambda: _subroutines(levels=0, calls=1, itself=True),
    ],
    ids=["composite", "seac", "subroutine"],
)
def test_a_glyph_that_is_a_part_of_itself_is_refused_by_the_bound(data: Callable[[], bytes]):
    """By the bound, at the same depth wherever it is asked from: never by Python's own."""
    face = data()
    with pytest.raises(MalformedAssetError, match=r"is too large to letter with") as raised:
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


@pytest.mark.parametrize(
    "ladder",
    [_composite_ladder, _accent_ladder],
    ids=["composites", "seac"],
)
def test_a_part_met_again_is_counted_again_at_its_own_depth(ladder: Callable[[], bytes]):
    """What a part expands to is counted once and remembered; how deep it sits is not."""
    metrics = FontMetrics(data=ladder())
    # `B` reaches the bottom in 64 steps and the other in 65, through parts `B` has counted.
    assert metrics.outline("B")
    with pytest.raises(MalformedAssetError, match=r"is too large to letter with"):
        metrics.outline(PROBED)


def _sharing(characters: str, *, points: int, contours: int) -> bytes:
    """Each character its own glyph, each one part of one leaf of so many points."""
    names = [f"p{index}" for index in range(len(characters))]
    cmap = {ord(character): name for character, name in zip(characters, names, strict=True)}
    builder = _builder([".notdef", "leaf", *names], cmap, truetype=True)
    empty = TTGlyphPen(None).glyph()
    glyphs: dict[str, Any] = {".notdef": empty, "leaf": _outline(points, contours)}
    for name in names:
        part = TTGlyphPen(glyphs)
        part.addComponent("leaf", (1, 0, 0, 1, 0, 0))
        glyphs[name] = _boxed(part.glyph())
    builder.setupGlyf(glyphs, calcGlyphBounds=False)
    return _saved(builder)


#: Letters the probe leaves: what a document asks of a face after it is read.
UNPROBED = "".join(chr(code) for code in range(0x4E00, 0x4E80))

#: Points of a glyph near its own bound: in eight contours it counts nine times as many.
HEAVY = 16_000


class TestTheFaceAsAWhole:
    """The bound on a glyph leaves a face of many heavy ones: its letters are added up."""

    def test_the_probed_letters_are_added_up_before_one_is_drawn(self, work: _Counter):
        data = _sharing(_PROBED, points=HEAVY, contours=8)
        work.watch(_g_l_y_f.Glyph, "draw", 0)
        with pytest.raises(MalformedAssetError, match=r"its letters add up to more than"):
            FontMetrics(data=data).probe()

    def test_so_are_the_letters_print_embeds(self, work: _Counter):
        metrics = FontMetrics(data=_sharing(UNPROBED, points=HEAVY, contours=8))
        with pytest.raises(RenderError, match=r"cannot be embedded in print"):
            pdf_font(metrics, UNPROBED)
        assert work.calls["Subsetter.subset"] == 0

    def test_short_contours_are_counted_as_little_more_than_their_points(self):
        """Time grows with the square of one contour's points, not of a glyph's."""
        metrics = FontMetrics(data=_sharing(UNPROBED, points=HEAVY, contours=100))
        assert pdf_font(metrics, UNPROBED).program

    def test_at_the_budget_and_one_past_it(self, monkeypatch: pytest.MonkeyPatch):
        """Two letters of two glyphs: each its part, its points and their square over 256."""
        data = _sharing("ab", points=300, contours=1)
        each = 1 + 300 + 300**2 // 256
        monkeypatch.setattr(text, "MAX_FACE_WORK", 2 * each)
        FontMetrics(data=data).refuse_unbounded("abab")
        monkeypatch.setattr(text, "MAX_FACE_WORK", 2 * each - 1)
        with pytest.raises(MalformedAssetError, match=r"its letters add up to more than"):
            FontMetrics(data=data).refuse_unbounded("ab")

    def test_one_calls_count_is_not_the_nexts(self, monkeypatch: pytest.MonkeyPatch):
        """No refusal depends on what was asked of the face before."""
        metrics = FontMetrics(data=_sharing("ab", points=300, contours=1))
        monkeypatch.setattr(text, "MAX_FACE_WORK", 1 + 300 + 300**2 // 256)
        for character in "abab":
            metrics.refuse_unbounded(character)
            assert metrics.outline(character)


@pytest.mark.parametrize(
    ("data", "said"),
    [
        (_composites, "a glyph of it expands to more than 16,384"),
        (lambda: _leaf(MAX_CONTOUR_POINTS + 1, 1), "one contour of a glyph of it has more than"),
        (lambda: _sharing(_PROBED, points=HEAVY, contours=8), "its letters add up to more than"),
    ],
    ids=["glyph", "contour", "face"],
)
def test_the_finding_says_that_it_is_too_large(data: Callable[[], bytes], said: str):
    (finding,) = diagnose_source(
        "lettering: {font: fonts/a.ttf}\n"
        "cast: {alice: {reference: alice}}\n"
        "script: [{say: {by: alice, text: Hello.}}]\n",
        base={"fonts/a.ttf": data()},
    )
    assert finding.rule == "font-file"
    assert finding.message.startswith("font file 'fonts/a.ttf' is too large to letter with: ")
    assert said in finding.message


def test_a_face_that_cannot_be_read_is_not_called_too_large():
    (finding,) = diagnose_source(
        "lettering: {font: fonts/a.ttf}\n"
        "cast: {alice: {reference: alice}}\n"
        "script: [{say: {by: alice, text: Hello.}}]\n",
        base={"fonts/a.ttf": b"not a font"},
    )
    assert finding.message == (
        "font file 'fonts/a.ttf' is not a font that can be measured: a TrueType or OpenType "
        "file with a Unicode character map is needed"
    )


@pytest.mark.parametrize("face", list(Face), ids=[face.value for face in Face])
def test_every_glyph_of_a_shipped_face_is_within_the_bounds(face: Face):
    metrics = Typeface().face(face)
    metrics.refuse_unbounded("".join(map(chr, metrics._cmap)))


def _broken(at: str = LATER) -> bytes:
    """A CFF face whose letter at `at` calls a subroutine that is not there."""
    cmap = {**dict.fromkeys(map(ord, "Hi."), "sound"), ord(at): "g"}
    builder = _builder([".notdef", "sound", "g"], cmap, truetype=False)
    programs = {
        ".notdef": ["endchar"],
        "sound": ["endchar"],
        "g": [0, 0, "rmoveto", 900, "callsubr", "endchar"],
    }
    strings = {
        name: psCharStrings.T2CharString(program=program) for name, program in programs.items()
    }
    builder.setupCFF("Broken", {}, strings, {})
    return _saved(builder)


def _document(script: str, font: str = "{regular: fonts/a.ttf}") -> str:
    return (
        f"lettering: {{font: {font}}}\ncast: {{alice: {{reference: alice}}}}\nscript: [{script}]\n"
    )


def _say(words: str) -> str:
    return f"{{say: {{by: alice, text: '{words}'}}}}"


#: A letter past a bound or past reading, in a glyph the probe leaves, and what is said of it.
LATE: dict[str, tuple[Callable[[str], bytes], str]] = {
    "glyf": (_composites, "is too large to letter with: a glyph of it expands to more than "),
    "cff": (_subroutines, "is too large to letter with: a glyph of it expands to more than "),
    "damaged": (_broken, "cannot be drawn: its outlines cannot be read"),
}


class TestALaterLetterIsFoundAsTheDocumentIsRead:
    """A letter the probe leaves is drawn as the document is read, not first at render."""

    @pytest.mark.parametrize(("face", "said"), LATE.values(), ids=list(LATE))
    def test_check_and_compile_name_the_key(
        self, face: Callable[[str], bytes], said: str, work: _Counter
    ):
        source = _document(_say(LATER))
        files = {"fonts/a.ttf": face(LATER)}
        (finding,) = diagnose_source(source, base=files)
        assert (finding.rule, finding.path) == ("font-file", ("lettering", "font", "regular"))
        assert finding.message.startswith(f"font file 'fonts/a.ttf' {said}")
        assert f"U+{ord(LATER):04X}" in finding.message
        with pytest.raises(PanelSyntaxError) as raised:
            compile_panel(source, base=files)
        assert (raised.value.rule, raised.value.detail) == ("font-file", finding.message)

    def test_a_space_no_renderer_draws_is_not_drawn_here(self, work: _Counter):
        """A no-break space is where a line may break: an ordinary space is drawn for it."""
        space = "\u00a0"
        assert space not in _PROBED
        font = TTFont(io.BytesIO(_composites(space)), recalcBBoxes=False)
        table: Any = font["cmap"]
        for each in table.tables:
            each.cmap.update({ord("a"): "leaf", ord("b"): "leaf"})
        saved = io.BytesIO()
        font.save(saved)
        files = {"fonts/a.ttf": saved.getvalue()}
        source = _document(
            f"{_say(f'a{space}b')}, {{sfx: {{text: 'a{space}b'}}}}",
            "{regular: fonts/a.ttf, display: fonts/a.ttf}",
        )
        assert not [f for f in diagnose_source(source, base=files) if f.rule == "font-file"]
        built = compile_panel(source, base=files)
        assert "<svg" in render(built.core, resources=built.resources)

    @pytest.mark.parametrize(
        ("script", "font", "key"),
        [
            ("{caption: {text: '\u00e9'}}", "{regular: fonts/a.ttf}", "regular"),
            (
                "{caption: {text: '\u00e9'}}",
                "{regular: fonts/b.ttf, italic: fonts/a.ttf}",
                "italic",
            ),
            (_say("_\u00e9_"), "{regular: fonts/b.ttf, italic: fonts/a.ttf}", "italic"),
            (
                _say("_\u00e9_"),
                "{regular: fonts/b.ttf, bold_italic: fonts/a.ttf}",
                "bold_italic",
            ),
            ("{sfx: {text: '\u00e9'}}", "{regular: fonts/b.ttf, display: fonts/a.ttf}", "display"),
        ],
        ids=["italic-stand-in", "italic", "bold-italic-stand-in", "bold-italic", "display"],
    )
    def test_the_key_is_the_one_that_named_the_face(
        self, script: str, font: str, key: str, work: _Counter
    ):
        files = {"fonts/a.ttf": _composites(LATER), "fonts/b.ttf": OTHER_REGULAR.read_bytes()}
        (finding,) = diagnose_source(_document(script, font), base=files)
        assert (finding.rule, finding.path) == ("font-file", ("lettering", "font", key))

    def test_a_letter_no_text_uses_is_not_drawn(self, work: _Counter):
        files = {"fonts/a.ttf": _broken()}
        assert diagnose_source(_document(_say("Hi.")), base=files) == []


#: What is said of each such letter, whichever way the document is met.
CAUSES = {
    "glyf": "is too large to letter with: a glyph of it expands to more than 16,384 ",
    "cff": "is too large to letter with: a glyph of it expands to more than 16,384 ",
    "damaged": "cannot be drawn: its outlines cannot be read",
}


def _from_the_command(*command: str) -> Callable[[bytes, Path, pytest.CaptureFixture[str]], str]:
    def said(data: bytes, folder: Path, capsys: pytest.CaptureFixture[str]) -> str:
        (folder / "a.ttf").write_bytes(data)
        source = folder / "a.panel.yaml"
        source.write_text(_document(_say(LATER), "a.ttf"), encoding="utf-8")
        assert main([*command, str(source)]) == 1
        output = capsys.readouterr()
        assert not (folder / "a.svg").exists()
        assert not (folder / "a.pdf").exists()
        return output.out + output.err

    return said


def _from_python(data: bytes, folder: Path, capsys: pytest.CaptureFixture[str]) -> str:
    source = f"cast: {{alice: {{reference: alice}}}}\nscript: [{_say(LATER)}]\n"
    with pytest.raises(MalformedAssetError) as raised:
        compile_panel(source, font=Font.from_bytes(data))
    return f"{raised.value.rule}: {raised.value.detail}"


#: Every way an author meets a letter of their font: three commands and `font=`.
ROUTES = {
    "check": _from_the_command("check"),
    "build": _from_the_command("build"),
    "live-text-pdf": _from_the_command("build", "--pdf", "--live-text"),
    "font-given": _from_python,
}


@pytest.mark.parametrize("route", ROUTES.values(), ids=list(ROUTES))
@pytest.mark.parametrize("fault", list(CAUSES))
def test_every_way_in_names_the_same_rule_and_cause(
    fault: str,
    route: Callable[[bytes, Path, pytest.CaptureFixture[str]], str],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    work: _Counter,
):
    face, _ = LATE[fault]
    said = route(face(LATER), tmp_path, capsys)
    assert "font-file: " in said
    assert CAUSES[fault] in said
    assert "U+00E9" in said
    assert "internal error" not in said
    assert "damaged font; build without" not in said


def test_a_comic_script_is_told_of_the_letter_too(work: _Counter):
    script = (
        "---\nlettering: {font: fonts/a.ttf}\ncast: {ALICE: {reference: alice}}\n---\n"
        f"Panel 1. A corner.\n\nALICE:\n{LATER}\n"
    )
    files = {"fonts/a.ttf": _composites(LATER)}
    (finding,) = diagnose(script, syntax="script", base=files)
    assert finding.rule == "font-file"
    with pytest.raises(PanelSyntaxError) as raised:
        scenet.compile(script, syntax="script", base=files)
    assert raised.value.rule == "font-file"


def test_a_sound_font_compiles_checks_and_prints_as_it_did(monkeypatch: pytest.MonkeyPatch):
    """Drawing each letter as the document is read changes nothing that comes out."""
    every = "{caption: {text: 'H\u00e9l\u00e8ne _waits_.'}}, " + _say(
        "Caf\u00e9, _d\u00e9j\u00e0_?"
    )
    faces = ", ".join(f"{role.value}: fonts/a.ttf" for role in Face)
    source = _document(f"{every}, {{sfx: {{text: 'CR\u00c2C'}}}}", f"{{{faces}}}")
    files = {"fonts/a.ttf": OTHER_REGULAR.read_bytes()}
    drawn: list[Face] = []

    def outputs() -> tuple[object, ...]:
        built = compile_panel(source, base=files)
        book = scenet.compile(source, base=files)
        return (
            diagnose_source(source, base=files),
            diagnose_source(source, base=files, deep=True),
            built.core.to_json(),
            built.notes,
            render(built.core, resources=built.resources),
            render_pdf(book.core, resources=book.resources),
            render_pdf(book.core, resources=book.resources, live_text=True),
        )

    now = outputs()

    def only_note(*_: object, **__: object) -> None:
        drawn.append(Face.REGULAR)

    for module in (pipeline, diagnostics):
        monkeypatch.setattr(module, "draw_lettering", only_note)
    assert outputs() == now
    assert drawn


def test_print_says_a_damaged_letter_cannot_be_read(work: _Counter):
    metrics = FontMetrics(Path("fonts/a.ttf"), data=_broken())
    with pytest.raises(RenderError) as refused:
        pdf_font(metrics, LATER)
    assert str(refused.value) == (
        "fonts/a.ttf cannot be embedded in print: not a TrueType or OpenType font that can be "
        "drawn: its outlines cannot be read"
    )


@pytest.mark.parametrize(
    ("face", "said"),
    [
        (_referring, VARC_WORDS),
        (_composites, "is too large to letter with: a glyph of it "),
        (lambda: EXTENDED_ALONE, NEEDS_NEWER),
    ],
    ids=["varc", "too-large", "extended-alone"],
)
def test_a_core_whose_resources_hold_a_refused_face_is_told_why(
    face: Callable[[], bytes], said: str, work: _Counter, monkeypatch: pytest.MonkeyPatch
):
    if said == NEEDS_NEWER:
        monkeypatch.setattr(text, "getTableClass", _no_class)
    font = Font.from_bytes(OTHER_REGULAR.read_bytes())
    built = compile_panel(
        f"cast: {{alice: {{reference: alice}}}}\nscript: [{_say('Hi.')}]", font=font
    )
    data = face()
    digest = FontMetrics.digest(data)
    named = built.core.fonts[Face.REGULAR].model_copy(update={"sha256": digest})
    core = built.core.model_copy(update={"fonts": {**built.core.fonts, Face.REGULAR: named}})
    with pytest.raises(RenderError) as refused:
        render(core, resources={digest: data})
    assert f"the font given under that digest in `resources=` {said}" in str(refused.value)
    assert "compile returned" not in str(refused.value)


def _pickled(error: object) -> Any:
    return pickle.loads(pickle.dumps(error))  # noqa: S301 -- its own object


@pytest.mark.parametrize(
    "error",
    [
        TooLargeError("its letters add up to too much", source=Path("fonts/a.ttf")),
        VariableCompositesError(source=Path("fonts/a.ttf")),
        ExtendedOutlinesError(source=Path("fonts/a.ttf")),
    ],
    ids=["too-large", "variable-composites", "extended-outlines"],
)
@pytest.mark.parametrize(
    "again",
    [copy.copy, _pickled],
    ids=["copy", "pickle"],
)
def test_a_refusal_survives_being_copied(
    error: TooLargeError | VariableCompositesError | ExtendedOutlinesError,
    again: Callable[[Any], Any],
):
    other = again(error)
    assert type(other) is type(error)
    assert (str(other), other.rule, other.source) == (str(error), error.rule, error.source)
    assert other.why == error.why


def _both_faults_yaml() -> str:
    return _document(_say(f"{LATER} \u6f22"))


def _both_faults_script() -> str:
    return (
        "---\nlettering: {font: fonts/a.ttf}\ncast: {ALICE: {reference: alice}}\n---\n"
        f"Panel 1. A corner.\n\nALICE:\n{LATER} \u6f22\n"
    )


@pytest.mark.parametrize("deep", [False, True], ids=["check", "deep"])
@pytest.mark.parametrize(
    ("source", "syntax"),
    [(_both_faults_yaml(), "yaml"), (_both_faults_script(), "script")],
    ids=["yaml", "script"],
)
def test_a_missing_letter_is_said_before_one_that_cannot_be_drawn(
    source: str, syntax: str, deep: bool, work: _Counter
):
    files = {"fonts/a.ttf": _composites(LATER)}
    findings = diagnose(source, syntax=syntax, base=files, deep=deep)
    assert [finding.rule for finding in findings] == ["missing-glyph"]
    with pytest.raises(PanelSyntaxError) as raised:
        scenet.compile(source, syntax=syntax, base=files)
    assert raised.value.rule == "missing-glyph"


#: Letters the probe leaves, each a glyph of one long contour: 38,156 against the face's budget.
FOUR = "\u00c0\u00c1\u00c2\u00c3"
CHARGE = MAX_CONTOUR_POINTS + MAX_CONTOUR_POINTS**2 // 256
ADDS_UP = "is too large to letter with: its letters add up to more than 100,000 points and parts"


def _four_heavy() -> bytes:
    """A sound `H`, and four letters each within every bound of a glyph."""
    names = [f"g{index}" for index in range(len(FOUR))]
    order = [".notdef", "sound", *names]
    cmap = {ord(PROBED): "sound", **{ord(c): n for c, n in zip(FOUR, names, strict=True)}}
    builder = _builder(order, cmap, truetype=True)
    glyphs: dict[str, Any] = {".notdef": TTGlyphPen(None).glyph(), "sound": _outline(3)}
    glyphs.update({name: _outline(MAX_CONTOUR_POINTS) for name in names})
    builder.setupGlyf(glyphs, calcGlyphBounds=False)
    return _saved(builder)


@pytest.fixture
def budget(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """A face's budget that three heavy letters pass, and each letter drawn from then on."""
    monkeypatch.setattr(text, "MAX_FACE_WORK", 100_000)
    assert 2 * CHARGE < 100_000 < 3 * CHARGE
    drawn: list[str] = []
    real = FontMetrics.outline

    def noted(metrics: FontMetrics, character: str) -> str:
        if character in FOUR:
            drawn.append(character)
        return real(metrics, character)

    monkeypatch.setattr(FontMetrics, "outline", noted)
    return drawn


def test_the_letters_of_a_panel_are_counted_together_before_one_is_drawn(budget: list[str]):
    files = {"fonts/a.ttf": _four_heavy()}
    source = _document(_say(FOUR))
    (finding,) = diagnose_source(source, base=files)
    assert (finding.rule, finding.path) == ("font-file", ("lettering", "font", "regular"))
    assert finding.message == f"font file 'fonts/a.ttf' {ADDS_UP}"
    with pytest.raises(PanelSyntaxError) as raised:
        compile_panel(source, base=files)
    assert raised.value.detail == finding.message
    with pytest.raises(MalformedAssetError) as given:
        compile_panel(
            f"cast: {{alice: {{reference: alice}}}}\nscript: [{_say(FOUR)}]\n",
            font=Font.from_bytes(files["fonts/a.ttf"]),
        )
    assert given.value.detail == f"this font {ADDS_UP}"
    assert not budget


def test_faces_of_one_file_share_its_budget(budget: list[str]):
    """The bytes are what is counted, however many keys name them."""
    data = _four_heavy()  # built once: a build a second later is stamped, so other bytes
    files = {"fonts/a.ttf": data, "fonts/b.ttf": data}
    source = _document(
        f"{_say(FOUR[:2])}, {{caption: {{text: '{FOUR[2:]}'}}}}",
        "{regular: fonts/a.ttf, italic: fonts/b.ttf}",
    )
    (finding,) = diagnose_source(source, base=files)
    assert ADDS_UP in finding.message
    assert not budget


def test_print_offers_outlines_where_only_its_own_count_refuses(budget: list[str]):
    """Each panel is within the budget, the face a whole page embeds is not."""
    files = {"fonts/a.ttf": _four_heavy()}
    panels = "".join(
        f"  - {{id: p{index}, script: [{_say(letters)}]}}\n"
        for index, letters in enumerate((FOUR[:2], FOUR[2:]))
    )
    cast = "cast: {alice: {reference: alice}}"
    source = f"lettering: {{font: fonts/a.ttf}}\n{cast}\npanels:\n{panels}"
    book = scenet.compile(source, base=files)
    assert render_pdf(book.core, resources=book.resources).startswith(b"%PDF")
    with pytest.raises(RenderError) as refused:
        render_pdf(book.core, resources=book.resources, live_text=True)
    assert f"{ADDS_UP}; build without --live-text to letter it in outlines" in str(refused.value)


def test_print_offers_outlines_for_a_notdef_only_print_counts(work: _Counter):
    data = _composites(PROBED, notdef=True)
    files = {"fonts/a.ttf": data}
    source = _document(_say(PROBED))
    assert not [f for f in diagnose_source(source, base=files) if f.rule == "font-file"]
    book = scenet.compile(source, base=files)
    built = compile_panel(source, base=files)
    assert "<svg" in render(built.core, resources=built.resources)
    assert render_pdf(book.core, resources=book.resources).startswith(b"%PDF")
    with pytest.raises(RenderError) as refused:
        render_pdf(book.core, resources=book.resources, live_text=True)
    assert "; build without --live-text to letter it in outlines" in str(refused.value)


def test_a_declared_face_of_the_bytes_of_font_is_named_by_its_key(work: _Counter):
    data = _composites(LATER)
    files = {"fonts/a.ttf": OTHER_REGULAR.read_bytes(), "fonts/b.ttf": data}
    source = _document(
        f"{{caption: {{text: '{LATER}'}}}}", "{regular: fonts/a.ttf, italic: fonts/b.ttf}"
    )
    font = Font.from_bytes(data)
    with pytest.raises(PanelSyntaxError) as raised:
        compile_panel(source, base=files, font=font)
    assert raised.value.loc == ("lettering", "font", "italic")
