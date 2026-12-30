"""Comic Neue, completed for the alphabets of `alphabets.yaml`, its own letters untouched (#389).

Comic Neue draws the letters of Western Europe and stops: no `ğ` in the regular, no `ō`, no
Greek and no Cyrillic. A document with one of them would be refused, or lettered in another
face, and a word in another face reads as another voice. So Scenet ships it completed, by
`scripts/build_lettering_face.py`, from Comic Neue's own marks and from fonts under the same
licence.

What is held here is what a reader of a page would see: nothing upstream drew right has moved,
every alphabet promised is whole in the three faces, no character of the face dialogue is lettered
in today is lost but those listed, a letter with a mark is spaced as the letter it is made of, and
the files are the ones the script writes.
"""

import hashlib
import importlib
import importlib.util
import sys
import unicodedata
from collections import Counter
from functools import cache
from importlib.resources import files
from itertools import pairwise
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import yaml
from fontTools.pens.basePen import BasePen
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.recordingPen import DecomposingRecordingPen, RecordingPen
from fontTools.ttLib import TTFont

import scenet
from scenet.emit.pdf import render_pdf
from scenet.solve.text import FontMetrics
from tests.under_mutmut import reads_the_source

ROOT = Path(__file__).resolve().parents[1]
UPSTREAM = ROOT / "examples" / "gallery" / "fonts"
COMPLETED = Path(str(files("scenet").joinpath("fonts", "comic-neue")))
SOURCE_SANS = COMPLETED.parent / "source-sans-pro"

FACES = ("ComicNeue-Regular.ttf", "ComicNeue-Italic.ttf", "ComicNeue-BoldItalic.ttf")
every_face = pytest.mark.parametrize("name", FACES, ids=[name[10:-4] for name in FACES])

#: The alphabets, and the letters, pairs and words of other scripts the tests ask about.
WRITTEN: dict[str, Any] = yaml.safe_load(
    Path(__file__).with_name("alphabets.yaml").read_text(encoding="utf-8")
)
LATIN: dict[str, str] = WRITTEN["latin"]
OTHER_SCRIPTS: dict[str, str] = WRITTEN["other_scripts"]


@cache
def _font(path: Path) -> Any:
    return TTFont(str(path))


@cache
def _metrics(path: Path) -> FontMetrics:
    return FontMetrics(path)


def _drawn(font: Any, glyph: str) -> list[Any]:
    glyphs = font.getGlyphSet()
    pen = DecomposingRecordingPen(glyphs)
    glyphs[glyph].draw(pen)
    return pen.value


def _bounds(font: Any, character: str) -> tuple[float, float, float, float]:
    glyphs = font.getGlyphSet()
    pen = BoundsPen(glyphs)
    glyphs[font.getBestCmap()[ord(character)]].draw(pen)
    assert pen.bounds is not None, f"{character!r} draws nothing"
    return pen.bounds


@pytest.fixture(scope="module")
def script() -> ModuleType:
    path = ROOT / "scripts" / "build_lettering_face.py"
    spec = importlib.util.spec_from_file_location("build_lettering_face", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["build_lettering_face"] = module
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------- what upstream drew


#: What the published files draw wrong, and nothing else may differ from them in.
DRAWN_WRONG = {
    "ComicNeue-Regular.ttf": "ţ",
    "ComicNeue-Italic.ttf": "ð¾",
    "ComicNeue-BoldItalic.ttf": "¾",
}


@every_face
def test_every_character_upstream_draws_keeps_its_outline_and_its_advance(name: str):
    before, after = _font(UPSTREAM / name), _font(COMPLETED / name)
    kept, now = before.getBestCmap(), after.getBestCmap()
    assert kept.keys() <= now.keys()
    for code, glyph in kept.items():
        if chr(code) in DRAWN_WRONG.get(name, ""):
            continue
        assert after["hmtx"][now[code]][0] == before["hmtx"][glyph][0], chr(code)
        assert _drawn(after, now[code]) == _drawn(before, glyph), chr(code)


@every_face
def test_eth_has_a_ring_for_its_bowl(name: str):
    """As published, the italic's is a crescent: its inner contour is a sliver 4 units high."""
    font = _font(COMPLETED / name)
    glyphs = font.getGlyphSet()
    pen = RecordingPen()
    glyphs[font.getBestCmap()[ord("ð")]].draw(pen)
    starts = [i for i, (operation, _) in enumerate(pen.value) if operation == "moveTo"]
    assert len(starts) == 2
    inner = BoundsPen(None)
    for operation, points in pen.value[starts[1] :]:
        getattr(inner, operation)(*points)
    assert inner.bounds is not None
    assert inner.bounds[3] - inner.bounds[1] > 200


@every_face
def test_three_quarters_does_not_read_as_one_quarter(name: str):
    """As published, both italics draw a one over the four."""
    font = _font(COMPLETED / name)
    one, three, four = (_shapes(font, character) for character in "¹³⁴")
    assert three + four <= _shapes(font, "¾")
    assert not one & _shapes(font, "¾")
    assert one + four <= _shapes(font, "¼")
    assert _shapes(font, "¼") != _shapes(font, "½") != _shapes(font, "¾")


@every_face
def test_the_small_t_with_a_cedilla_is_a_small_t(name: str):
    """As published, the regular shows the capital; the italics show this."""
    font, metrics = _font(COMPLETED / name), _metrics(COMPLETED / name)
    cmap = font.getBestCmap()
    assert _drawn(font, cmap[0x0163]) == _drawn(font, cmap[0x021B])
    assert font["hmtx"][cmap[0x0163]][0] == font["hmtx"][cmap[ord("t")]][0]
    for other in "aeiortTVAă.,":
        assert metrics.kerning("ţ", other) == metrics.kerning("ț", other), other
        assert metrics.kerning(other, "ţ") == metrics.kerning(other, "ț"), other


@every_face
def test_two_characters_share_a_drawing_only_where_they_may(name: str):
    """What would have found the three quarters: the shapes, wherever each one stands.

    One letter with a mark above and with the same mark below is made of the same shapes, and is
    let by; so are the characters `alphabets.yaml` lists.
    """
    font = _font(COMPLETED / name)
    alike: dict[frozenset[tuple[Any, int]], str] = {}
    for code in sorted(font.getBestCmap()):
        shapes = frozenset(_shapes(font, chr(code)).items())
        if shapes:
            alike[shapes] = alike.get(shapes, "") + chr(code)
    allowed = [set(group) for group in WRITTEN["one_drawing"]]
    shared = [
        group
        for group in alike.values()
        if len({unicodedata.normalize("NFD", character)[0] for character in group}) > 1
        and not any(set(group) <= together for together in allowed)
    ]
    assert shared == []


#: Letters whose cedilla or ogonek is one stroke with them.
OF_ONE_STROKE = "ÇçĄąĘęŞş"


@every_face
def test_a_letter_with_a_mark_is_made_of_its_own_letter(name: str):
    """A small letter drawn as its capital, or on another letter, is found here."""
    font = _font(COMPLETED / name)
    cmap = font.getBestCmap()
    wrong: list[str] = []
    for character in map(chr, cmap):
        letter, *marks = unicodedata.normalize("NFD", character)
        if not marks or "LATIN" not in unicodedata.name(character, ""):
            continue
        dotted = letter in "ij" and any(unicodedata.combining(mark) == 230 for mark in marks)
        base = {"i": "\u0131", "j": "\u0237"}[letter] if dotted else letter
        if ord(base) in cmap and not _shapes(font, base) <= _shapes(font, character):
            wrong.append(character)
    assert set(wrong) == set(OF_ONE_STROKE)


def _shapes(font: Any, character: str) -> Counter[tuple[Any, ...]]:
    """A character's contours, each wherever it stands."""
    found: list[list[Any]] = []
    for operation, points in _drawn(font, font.getBestCmap()[ord(character)]):
        if operation == "moveTo":
            found.append([])
        found[-1].append((operation, points))
    shapes: Counter[tuple[Any, ...]] = Counter()
    for contour in found:
        left, bottom = contour[0][1][0]
        shape = tuple(
            (operation, tuple((x - left, y - bottom) for x, y in points))
            for operation, points in contour
        )
        shapes[shape] += 1
    return shapes


@every_face
def test_every_pair_of_characters_upstream_kerns_is_kerned_as_before(name: str):
    before, after = _metrics(UPSTREAM / name), _metrics(COMPLETED / name)
    characters = [chr(code) for code in _font(UPSTREAM / name).getBestCmap()]
    if name == "ComicNeue-Regular.ttf":
        characters.remove("ţ")  # Kerned as the capital it showed.
    moved = {
        (left, right): after.kerning(left, right) - before.kerning(left, right)
        for left in characters
        for right in characters
        if before.kerning(left, right) != after.kerning(left, right)
    }
    # But for room made where a mark lay on the letter beside it, as in upstream's `fî`.
    font = _font(COMPLETED / name)
    for (left, right), more in moved.items():
        assert _dressed(left) or _dressed(right), left + right
        assert more > 0, left + right
        assert _room(font, left, right, before.kerning(left, right)) < 14, left + right


def _dressed(character: str) -> bool:
    return len(unicodedata.normalize("NFD", character)) > 1


def _room(font: Any, left: str, right: str, kerning: float) -> float:
    """The least distance between two characters, level by level, in thousandths of the type."""
    cmap = font.getBestCmap()
    ends, starts = (_levels(font, character) for character in (left, right))
    apart = font["hmtx"][cmap[ord(left)]][0] + 1000 * kerning
    return min(
        (
            apart + min(starts[level]) - max(ends[near])
            for level in starts
            for near in (level - 1, level, level + 1)
            if near in ends
        ),
        default=1000,
    )


@cache
def _levels(font: Any, character: str) -> dict[int, list[float]]:
    """Where an outline is at each level of its height, every 20 units."""
    levels: dict[int, list[float]] = {}

    def through(points: list[tuple[float, float]]) -> None:
        for step in range(33):
            t = step / 32
            now = points
            while len(now) > 1:
                now = [
                    (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t) for a, b in pairwise(now)
                ]
            levels.setdefault(round(now[0][1] / 20), []).append(now[0][0])

    class Flat(BasePen):
        def _moveTo(self, pt: Any) -> None:  # noqa: N802 -- fontTools calls it so
            pass

        def _lineTo(self, pt: Any) -> None:  # noqa: N802 -- fontTools calls it so
            through([self._start(), pt])

        def _curveToOne(self, pt1: Any, pt2: Any, pt3: Any) -> None:  # noqa: N802 -- fontTools calls it so
            through([self._start(), pt1, pt2, pt3])

        def _start(self) -> tuple[float, float]:
            point = self._getCurrentPoint()
            assert point is not None
            return point

    glyphs = font.getGlyphSet()
    glyphs[font.getBestCmap()[ord(character)]].draw(Flat(glyphs))
    return levels


@every_face
def test_a_mark_does_not_lie_on_the_letter_beside_it(name: str):
    """The tilde of `ĩ` is wider than the letter, and reached over the `f` before it."""
    font, metrics = _font(COMPLETED / name), _metrics(COMPLETED / name)
    for pair in WRITTEN["beside_a_mark"]:
        bare = unicodedata.normalize("NFD", pair[0])[0] + unicodedata.normalize("NFD", pair[1])[0]
        alone = _room(font, bare[0], bare[1], metrics.kerning(*bare))
        assert _room(font, pair[0], pair[1], metrics.kerning(*pair)) > min(alone - 4, 0), pair


@every_face
def test_the_line_metrics_are_upstreams(name: str):
    before, after = _font(UPSTREAM / name), _font(COMPLETED / name)
    for field in ("ascent", "descent", "lineGap"):
        assert getattr(after["hhea"], field) == getattr(before["hhea"], field)
    assert after["head"].unitsPerEm == before["head"].unitsPerEm


# ---------------------------------------------------------------- what it draws now


def _capitals(letters: str) -> str:
    """The capitals of `letters`; those with none of their own, or none in one letter, left out."""
    return "".join(
        letter.upper() for letter in letters if len(letter.upper()) == 1 and letter not in "ĸſ"
    )


@every_face
@pytest.mark.parametrize("language", [*LATIN, *OTHER_SCRIPTS])
def test_the_alphabet_of_a_language_is_whole(name: str, language: str):
    letters = OTHER_SCRIPTS.get(language) or "abcdefghijklmnopqrstuvwxyz" + LATIN[language]
    metrics = _metrics(COMPLETED / name)
    missing = [c for c in letters + _capitals(letters) if not metrics.has(c)]
    assert missing == []


@every_face
@pytest.mark.parametrize("language", [*LATIN, *OTHER_SCRIPTS])
def test_the_alphabet_of_a_language_is_whole_typed_as_letters_and_marks(name: str, language: str):
    """As macOS file names and some keyboards give it: `ở` is then an o, a horn and a hook."""
    metrics = _metrics(COMPLETED / name)
    letters = OTHER_SCRIPTS.get(language) or LATIN[language]
    typed = unicodedata.normalize("NFD", letters + _capitals(letters))
    assert [ascii(c) for c in typed if not metrics.has(c)] == []


@pytest.mark.parametrize(
    ("name", "today"), [*zip(FACES, ("Regular", "It", "BoldIt"), strict=True)], ids=str
)
def test_no_character_of_the_face_of_today_is_lost(name: str, today: str):
    """A document that is drawn today is still drawn when this becomes the default face."""
    before = _font(SOURCE_SANS / f"SourceSansPro-{today}.ttf").getBestCmap()
    after = _font(COMPLETED / name).getBestCmap()
    lost = "".join(chr(code) for code in sorted(before.keys() - after.keys()))
    assert lost == (WRITTEN["not_drawn"] if today == "Regular" else "")


@every_face
def test_a_letter_with_a_mark_is_as_wide_as_its_letter(name: str):
    """But for a horn, which stands beside the letter. Other scripts have Playpen Sans's widths."""
    font = _font(COMPLETED / name)
    cmap, before = font.getBestCmap(), _font(UPSTREAM / name).getBestCmap()
    looked_at = 0
    for character in map(chr, sorted(cmap.keys() - before.keys())):
        letter, *marks = unicodedata.normalize("NFD", character)
        if not marks or "\u031b" in marks or "LATIN" not in unicodedata.name(letter):
            continue
        looked_at += 1
        width = font["hmtx"][cmap[ord(letter)]][0]
        assert font["hmtx"][cmap[ord(character)]][0] == width, character
    assert looked_at > 300


@every_face
def test_the_marks_of_dialogue_are_there(name: str):
    metrics = _metrics(COMPLETED / name)
    assert [c for c in WRITTEN["marks"] if not metrics.has(c)] == []


@every_face
def test_every_letter_added_draws_something_and_takes_room(name: str):
    before, after = _font(UPSTREAM / name).getBestCmap(), _font(COMPLETED / name)
    for code, glyph in after.getBestCmap().items():
        if code in before or unicodedata.category(chr(code)) in ("Zs", "Cf"):
            continue
        assert _drawn(after, glyph), f"U+{code:04X} is blank"
        # The undertie joins two words, and is drawn between them as a mark over two letters is.
        in_the_line = unicodedata.combining(chr(code)) == 0 and chr(code) != "\u203f"
        assert (after["hmtx"][glyph][0] > 0) == in_the_line, f"U+{code:04X} takes no room"


@every_face
def test_a_letter_with_a_mark_is_the_letter_and_a_mark_above_it(name: str):
    font = _font(COMPLETED / name)
    cmap = font.getBestCmap()
    letter, marked = _drawn(font, cmap[ord("o")]), _drawn(font, cmap[ord("ō")])
    assert marked[: len(letter)] == letter
    assert font["hmtx"][cmap[ord("ō")]][0] == font["hmtx"][cmap[ord("o")]][0]
    # Comic Neue's own two-dotted o says where a mark sits over it: the macron's middle is there.
    slant = 0.2126 if "Italic" in name else 0.0

    def middle(character: str) -> float:
        left, bottom, right, top = _mark_bounds(font, character, "o")
        return (left + right) / 2 - slant * (bottom + top) / 2

    assert middle("ō") == pytest.approx(middle("ö"), abs=6)


def _mark_bounds(font: Any, character: str, letter: str) -> tuple[float, float, float, float]:
    cmap = font.getBestCmap()
    drawn = _drawn(font, cmap[ord(character)])[len(_drawn(font, cmap[ord(letter)])) :]
    pen = BoundsPen(None)
    for operation, points in drawn:
        getattr(pen, operation)(*points)
    assert pen.bounds is not None
    return pen.bounds


@every_face
def test_a_mark_over_a_letter_does_not_touch_it(name: str):
    font = _font(COMPLETED / name)
    added = font.getBestCmap().keys() - _font(UPSTREAM / name).getBestCmap().keys()
    looked_at = 0
    for character in sorted(map(chr, added)):
        letter, *marks = unicodedata.normalize("NFD", character)
        if [unicodedata.combining(mark) for mark in marks] != [230] or letter in "ij":
            continue
        if "LATIN" not in unicodedata.name(letter):
            continue
        looked_at += 1
        assert _mark_bounds(font, character, letter)[1] > _bounds(font, letter)[3], character
    assert looked_at > 100


#: A letter with marks, and the letter it is made of.
DRESSED = {"ō": "o", "ğ": "g", "ș": "s", "ķ": "k", "Ū": "U", "ẵ": "a", "ụ": "u", "Ở": "O", "ŵ": "w"}


@every_face
def test_a_letter_with_a_mark_is_kerned_as_its_letter(name: str):
    font, metrics = _font(COMPLETED / name), _metrics(COMPLETED / name)
    others = [chr(c) for c in _font(UPSTREAM / name).getBestCmap() if 0x20 <= c < 0x250]
    others = [other for other in others if not _dressed(other)]
    kerned = 0
    for dressed, letter in DRESSED.items():
        for other in others:
            for pair, bare in (
                (dressed + other, letter + other),
                (other + dressed, other + letter),
            ):
                as_the_letter = metrics.kerning(*bare)
                if _room(font, pair[0], pair[1], as_the_letter) > 14:
                    assert metrics.kerning(*pair) == as_the_letter, pair
            kerned += metrics.kerning(letter, other) != 0
    assert kerned > 0
    assert metrics.kerning("Ū", "ō") == metrics.kerning("U", "o")


@every_face
def test_greek_and_cyrillic_are_kerned(name: str):
    metrics = _metrics(COMPLETED / name)
    for pair in WRITTEN["closer"]:
        assert metrics.kerning(*pair) < -0.03, pair
    for pair in WRITTEN["as_they_stand"]:
        assert abs(metrics.kerning(*pair)) < 0.02, pair
    # The mark before a capital, and an accent before it, meet where Playpen Sans parts them.
    for pair in WRITTEN["further"]:
        assert metrics.kerning(*pair) > 0.02, pair


@every_face
def test_a_shaper_reads_the_kerning_as_scenet_does(name: str):
    """HarfBuzz is the oracle: another reader of the file spaces the new letters the same way."""
    hb: Any = importlib.import_module("uharfbuzz")
    font = hb.Font(hb.Face((COMPLETED / name).read_bytes()))
    metrics = _metrics(COMPLETED / name)
    off = {"liga": False, "calt": False, "ccmp": False, "mark": False}
    for word in WRITTEN["words"]:
        shaped = hb.Buffer()
        shaped.add_str(word)
        shaped.guess_segment_properties()
        hb.shape(font, shaped, {"kern": True, **off})
        width = sum(position.x_advance for position in shaped.glyph_positions)
        assert metrics.measure(word, 1000) == pytest.approx(width, abs=0.01), word


@every_face
def test_capitals_of_the_three_scripts_stand_as_high(name: str):
    font = _font(COMPLETED / name)
    latin = _bounds(font, "H")[3]
    for capital in WRITTEN["capitals"]:
        assert _bounds(font, capital)[3] == pytest.approx(latin, abs=20), capital
    small = _bounds(font, "x")[3]
    for letter in WRITTEN["small"]:
        assert _bounds(font, letter)[3] == pytest.approx(small, abs=20), letter


@every_face
def test_a_dot_below_y_clears_its_tail(name: str):
    font = _font(COMPLETED / name)
    left, _, _, top = _mark_bounds(font, "ỵ", "y")
    tail = [
        x for _, points in _drawn(font, font.getBestCmap()[ord("y")]) for x, y in points if y <= top
    ]
    # Measured upright: a slanted tail and a slanted dot lean together.
    assert left > max(tail)


# ---------------------------------------------------------------- the files


@reads_the_source
def test_the_committed_files_are_what_the_script_writes(script: ModuleType, tmp_path: Path):
    script.build(tmp_path)
    for name in FACES:
        assert (tmp_path / name).read_bytes() == (COMPLETED / name).read_bytes(), name


def test_every_source_is_the_file_it_was_checked_to_be(script: ModuleType):
    for source in script.SOURCES.values():
        assert hashlib.sha256(source.path.read_bytes()).hexdigest() == source.sha256


def test_a_source_that_changed_is_refused(
    script: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    other = tmp_path / "PlaypenSans.ttf"
    other.write_bytes(b"another file")
    changed = script.Source(other, script.SOURCES["playpen"].sha256)
    monkeypatch.setitem(script.SOURCES, "playpen", changed)
    with pytest.raises(SystemExit, match=r"PlaypenSans\.ttf is not the file"):
        script.build(tmp_path / "out")


@every_face
def test_the_font_says_it_is_completed_and_by_whom(name: str):
    names = _font(COMPLETED / name)["name"]
    before = _font(UPSTREAM / name)["name"]
    assert names.getDebugName(1) == "Comic Neue"
    assert names.getDebugName(6) == before.getDebugName(6)
    assert "extended by Scenet contributors" in names.getDebugName(5)
    many = {1: "one character", 2: "two characters"}[len(DRAWN_WRONG[name])]
    assert f"and {many} put right" in names.getDebugName(10)
    assert names.getDebugName(3) != before.getDebugName(3)
    assert names.getDebugName(0) == before.getDebugName(0)
    assert _font(COMPLETED / name)["OS/2"].fsType == 0


@every_face
def test_every_copyright_line_is_in_the_licence_and_in_the_font(name: str):
    licence = (COMPLETED / "OFL.txt").read_text(encoding="utf-8")
    said = _font(COMPLETED / name)["name"].getDebugName(10)
    folders = [UPSTREAM, *sorted((ROOT / "scripts" / "lettering_sources").glob("*/"))]
    assert len(folders) == 4
    for folder in folders:
        holder = (folder / "OFL.txt").read_text(encoding="utf-8").splitlines()[0]
        assert holder.startswith("Copyright ")
        assert holder in licence.splitlines()
        assert holder in said or folder == UPSTREAM
    assert (COMPLETED / "FONTLOG.txt").is_file()


@every_face
def test_a_panel_is_lettered_in_it_in_outlines_and_in_live_text(name: str, tmp_path: Path):
    (tmp_path / name).write_bytes((COMPLETED / name).read_bytes())
    document = tmp_path / "a.panel.yaml"
    said = [{"say": {"by": "a", "text": line}} for line in WRITTEN["lines"]]
    panel = {
        "panel": {"size": [1600, 900]},
        "lettering": {"font": name},
        "cast": {"a": {"reference": "alice"}},
        "script": said,
    }
    document.write_text(yaml.safe_dump(panel, allow_unicode=True), encoding="utf-8")
    book = scenet.compile(document)
    (compiled,) = book.panels.values()
    assert "<path" in scenet.render(compiled.core, resources=compiled.resources)
    pdf = render_pdf(book.core, resources=book.resources, live_text=True)
    assert b"ComicNeue" in pdf
