"""Text measurement and line breaking.

Line breaking is judged on craft, not just correctness. A balloon that technically
holds its text but strands a single word on its own line reads as bad lettering, so
several tests below encode what a letterer would actually do.
"""

import math
from collections.abc import Callable, Sequence
from itertools import product
from pathlib import Path
from typing import Any

import pytest
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from hypothesis import given
from hypothesis import strategies as st

import scenet.solve.text as text_module
from scenet.ir import Face
from scenet.limits import LIMITS
from scenet.solve.choice import cheapest
from scenet.solve.text import (
    DEFAULT_FONT_PATH,
    FORMER_FACES,
    ITALIC_FONT_PATH,
    LINE_PENALTY,
    TARGET_ASPECT,
    FontMetrics,
    Styled,
    TextBlock,
    Typeface,
    _added,
    _Runs,
    _shape_score,
    _summed,
    _words,
    balloon_size,
    candidate_measures,
    layout_text,
    line_breaks,
    load_metrics,
    styled,
    wrap_styled,
    wrap_to_width,
)


@pytest.fixture(scope="module")
def metrics() -> FontMetrics:
    return load_metrics()


class TestMetrics:
    def test_font_is_a_declared_dependency_not_a_system_lookup(self, metrics: FontMetrics):
        """Determinism requires a fixed font. 'Whatever this machine has installed' is
        the opposite of reproducible, so it ships as a dependency."""
        assert metrics.path.exists()
        assert metrics.path.suffix == ".ttf"

    def test_wider_characters_measure_wider(self, metrics: FontMetrics):
        assert metrics.advance("m") > metrics.advance("i")

    def test_measurement_scales_linearly_with_size(self, metrics: FontMetrics):
        assert metrics.measure("hello", 40) == pytest.approx(2 * metrics.measure("hello", 20))

    def test_unknown_characters_do_not_crash(self, metrics: FontMetrics):
        """A panel may contain anything; an unmapped glyph must measure, not explode."""
        assert metrics.measure("中文", 40) >= 0

    def test_metrics_are_cached(self):
        assert load_metrics() is load_metrics()


class TestWrapping:
    def test_text_fitting_the_measure_stays_on_one_line(self, metrics: FontMetrics):
        assert wrap_to_width("short", metrics, 40, 10_000) == ["short"]

    def test_wrapping_happens_at_spaces(self, metrics: FontMetrics):
        lines = wrap_to_width("one two three four", metrics, 40, metrics.measure("one two", 40))
        assert all(" " in line or len(line.split()) == 1 for line in lines)
        assert " ".join(lines) == "one two three four"

    def test_an_overlong_word_overflows_rather_than_breaking(self, metrics: FontMetrics):
        """Hyphenating mid-word in comic lettering looks like a mistake; the balloon
        widening to fit is the correct outcome."""
        assert wrap_to_width("antidisestablishmentarianism", metrics, 40, 10) == [
            "antidisestablishmentarianism"
        ]

    def test_empty_text_yields_no_lines(self, metrics: FontMetrics):
        assert wrap_to_width("   ", metrics, 40, 100) == []


class TestCandidateMeasures:
    def test_candidates_are_contiguous_word_runs(self, metrics: FontMetrics):
        """The measures worth trying are exactly the widths a line could have, and a
        line is always some run of adjacent words."""
        widths = candidate_measures(["a", "bb", "ccc"], metrics, 40)
        assert len(widths) == 6  # a, bb, ccc, "a bb", "bb ccc", "a bb ccc"
        assert widths == sorted(widths)

    def test_the_good_break_is_reachable(self, metrics: FontMetrics):
        """A regression guard. Dividing total width by line count -- the obvious
        shortcut -- never proposes the measure fitting 'You forgot your', so the good
        two-line break is unreachable and the search settles for a ragged three-line
        block."""
        words = ["You", "forgot", "your", "umbrella!"]
        widths = candidate_measures(words, metrics, 40)
        assert metrics.measure("your umbrella!", 40) in widths


class TestLineBreakingCraft:
    def test_a_short_phrase_is_never_split(self, metrics: FontMetrics):
        """Purely on aspect ratio, breaking 'I know.' scores marginally better than
        leaving it alone. No letterer would do that, hence the per-line penalty."""
        assert layout_text("I know.", font_size=40, metrics=metrics).lines == ("I know.",)

    def test_no_word_is_stranded_alone(self, metrics: FontMetrics):
        block = layout_text("You forgot your umbrella!", font_size=40, metrics=metrics)
        assert len(block.lines) == 2
        assert all(len(line.split()) >= 2 for line in block.lines)

    def test_long_text_wraps_into_a_balloon_shaped_block(self, metrics: FontMetrics):
        block = layout_text(
            "This is a considerably longer line of dialogue that must wrap to stay readable.",
            font_size=40,
            metrics=metrics,
        )
        assert len(block.lines) > 2
        balloon_width, balloon_height = balloon_size(block)
        assert 1.2 < balloon_width / balloon_height < 2.6

    @pytest.mark.parametrize(
        "text",
        [
            "Wait.",
            "I know.",
            "You forgot your umbrella!",
            "Get out of the way, right now, before it lands on you!",
        ],
    )
    def test_balloons_land_in_a_natural_aspect_range(self, metrics: FontMetrics, text: str):
        width, height = balloon_size(layout_text(text, font_size=40, metrics=metrics))
        assert 1.0 < width / height < 3.0, text

    def test_no_line_overflows_the_block_width(self, metrics: FontMetrics):
        block = layout_text(
            "The quick brown fox jumps over the lazy dog", font_size=40, metrics=metrics
        )
        for line in block.lines:
            assert metrics.measure(line, 40) <= block.width + 0.01

    def test_wrapping_preserves_the_text(self, metrics: FontMetrics):
        text = "Nothing may be silently dropped or duplicated by wrapping."
        block = layout_text(text, font_size=40, metrics=metrics)
        assert " ".join(block.lines) == text

    @pytest.mark.parametrize(
        "text",
        [
            "Theo? The lamp is out --",
            "-- because somebody forgot the oil.",
            "I was going to -- never mind.",
            "Well ... maybe not.",
            "And then \u2014 nothing.",
            "So\u2026 \u2026 \u2026 that was it.",
        ],
    )
    def test_a_dash_or_an_ellipsis_keeps_to_its_word(self, metrics: FontMetrics, text: str):
        """Blambot: "no space before or after an ellipsis or double dash" -- so the mark
        belongs to the word it is written against, and a line never starts with one
        after the first, nor holds one alone. Checked at every measure the search tries."""
        words = text.split()
        for measure in candidate_measures(words, metrics, 40):
            lines = wrap_to_width(text, metrics, 40, measure)
            assert " ".join(lines) == text
            for index, line in enumerate(lines):
                assert any(character.isalnum() for character in line), (measure, lines)
                if index:
                    assert not line.startswith(("-", "\u2014", "\u2013", ".", "\u2026")), lines

    @pytest.mark.parametrize("text", ["Wait --", "-- Wait"])
    def test_with_only_one_word_beside_it(self, metrics: FontMetrics, text: str):
        narrow = metrics.measure("Wait", 40)
        assert wrap_to_width(text, metrics, 40, narrow) == [text]

    def test_each_space_keeps_the_face_it_was_written_in(self):
        """A stressed span across two words, then plain ones: the space inside the span
        is bold italic, the ones after it are not."""
        lines = wrap_styled(styled("_one two_ three four"), Typeface(), 40, 10_000)
        assert [line.runs for line in lines] == [
            (("one two", Face.BOLD_ITALIC), (" three four", Face.REGULAR))
        ]

    def test_plain_text_is_wrapped_and_measured_in_the_face_given(self, metrics: FontMetrics):
        italic = load_metrics(str(FORMER_FACES[Face.ITALIC]))
        text = "mmmm mmmm"
        assert metrics.measure(text, 40) > italic.measure(text, 40)
        assert wrap_to_width(text, italic, 40, italic.measure(text, 40)) == [text]
        assert italic.measure(text, 40) in candidate_measures(["mmmm", "mmmm"], italic, 40)

    def test_the_space_it_keeps_is_set_in_the_face_around_it(self):
        """Inside a stressed span the space is bold italic, as a space between two
        stressed words is -- one run, not three."""
        block = layout_text(styled("_out --_"), font_size=40)
        assert block.runs == ((("out --", Face.BOLD_ITALIC),),)

    def test_a_dash_written_against_its_word_was_always_one_word(self, metrics: FontMetrics):
        narrow = metrics.measure("out--", 40)
        assert wrap_to_width("lamp is out--", metrics, 40, narrow) == ["lamp", "is", "out--"]

    def test_empty_text_produces_an_empty_block(self, metrics: FontMetrics):
        block = layout_text("", font_size=40, metrics=metrics)
        assert block.lines == ()
        assert block.width == 0.0


class TestRaggedness:
    def test_equal_lines_are_not_ragged(self, metrics: FontMetrics):
        block = layout_text("aaaa aaaa", font_size=40, metrics=metrics)
        assert block.raggedness < 0.35

    def test_single_line_is_never_ragged(self, metrics: FontMetrics):
        assert layout_text("solo", font_size=40, metrics=metrics).raggedness == 0.0


class TestOutlines:
    def test_every_character_yields_an_advance(self, metrics: FontMetrics):
        outlines = metrics.glyph_outlines("Hi!")
        assert len(outlines) == 3
        assert all(advance > 0 for _path, advance in outlines)

    def test_outline_advances_sum_to_the_measured_width(self, metrics: FontMetrics):
        """The outlines and the measurement must agree exactly, or rendered lettering
        drifts away from the box that was sized for it."""
        text = "Hello, world!"
        total = sum(advance for _path, advance in metrics.glyph_outlines(text)) * 40
        assert total == pytest.approx(metrics.measure(text, 40))

    def test_visible_characters_have_path_data(self, metrics: FontMetrics):
        paths = [path for path, _ in metrics.glyph_outlines("Hi")]
        assert all(path.startswith("M") for path in paths)


class TestAnOutlineIsDrawnOncePerFace:
    """A glyph is drawn the first time a face is asked for it, then looked up.

    Lettering asks for the same few glyphs thousands of times over a book, and drawing one
    is most of what emitting it costs. What is kept is a pure function of the font's bytes,
    so no output can depend on what an earlier compile in the process asked for.
    """

    @pytest.fixture
    def draws(self, monkeypatch: pytest.MonkeyPatch) -> list[str]:
        """The glyphs drawn, by name, in the order they were drawn."""
        drawn: list[str] = []

        class Counted(text_module.SVGPathPen):
            def _moveTo(self, pt: tuple[float, float]) -> None:  # noqa: N802 -- fontTools' name
                drawn.append("move")
                super()._moveTo(pt)

        monkeypatch.setattr(text_module, "SVGPathPen", Counted)
        return drawn

    def test_a_glyph_asked_for_again_is_not_drawn_again(self, draws: list[str]):
        fresh = FontMetrics(DEFAULT_FONT_PATH)
        first = fresh.outline("o")
        once = len(draws)
        assert once > 0
        assert [fresh.outline("o") for _ in range(3)] == [first] * 3
        assert len(draws) == once

    def test_every_letter_of_a_line_is_drawn_once(self, draws: list[str]):
        fresh = FontMetrics(DEFAULT_FONT_PATH)
        fresh.glyph_outlines("oooo")
        assert len(draws) == fresh.outline("o").count("M") == 2  # the bowl's two contours

    def test_what_is_looked_up_is_what_a_fresh_face_draws(self):
        warm = FontMetrics(DEFAULT_FONT_PATH)
        text = "Hello, AVA! \u00e9\u2026"
        warm.glyph_outlines(text)
        assert warm.glyph_outlines(text) == FontMetrics(DEFAULT_FONT_PATH).glyph_outlines(text)

    def test_each_face_keeps_its_own(self):
        """Kept on the face, never across faces: the same letter is another drawing."""
        roman, italic = FontMetrics(DEFAULT_FONT_PATH), FontMetrics(ITALIC_FONT_PATH)
        assert roman.outline("a") != italic.outline("a")
        assert italic.outline("a") == FontMetrics(ITALIC_FONT_PATH).outline("a")

    def test_a_character_the_face_lacks_is_answered_and_not_kept(self):
        fresh = FontMetrics(DEFAULT_FONT_PATH)
        absent = [chr(code) for code in range(0x4E00, 0x4E00 + 64)]
        assert not any(fresh.has(character) for character in absent)
        assert [fresh.outline(character) for character in absent] == [""] * len(absent)
        assert [fresh.glyph_pdf_path(character) for character in absent] == [""] * len(absent)
        fresh.outline("A")
        fresh.glyph_pdf_path("A")
        assert (list(fresh._outlines), list(fresh._pdf_paths)) == (["A"], ["A"])

    def test_characters_drawn_with_one_glyph_draw_it_once(self, draws: list[str], tmp_path: Path):
        """What is kept is bounded by the glyphs a face has, not by the characters it maps.

        A format 13 character map maps every code point there is to one glyph in a file of a
        few kilobytes, so a cache by character would grow with every document read.
        """
        many = [chr(code) for code in range(0x4E00, 0x4E00 + 2000)]
        fresh = FontMetrics(_one_glyph_for_many(tmp_path / "many.ttf", many))
        outlines = {fresh.outline(character) for character in many}
        pdf_paths = {fresh.glyph_pdf_path(character) for character in many}
        assert len(outlines) == len(pdf_paths) == 1
        assert outlines != {""}
        assert pdf_paths != {""}
        assert len(draws) == 1  # the square's one contour, drawn once for SVG
        assert len(fresh._outlines) == len(fresh._pdf_paths) == 1


def _one_glyph_for_many(path: Path, characters: Sequence[str]) -> Path:
    """A font whose character map sends every one of `characters` to one square glyph."""
    pen = TTGlyphPen(None)
    pen.moveTo((100, 0))
    pen.lineTo((100, 500))
    pen.lineTo((500, 500))
    pen.lineTo((500, 0))
    pen.closePath()
    builder = FontBuilder(1000, isTTF=True)
    builder.setupGlyphOrder([".notdef", "square"])
    builder.setupCharacterMap({ord(character): "square" for character in characters})
    builder.setupGlyf({".notdef": TTGlyphPen(None).glyph(), "square": pen.glyph()})
    builder.setupHorizontalMetrics({".notdef": (500, 0), "square": (600, 100)})
    builder.setupHorizontalHeader(ascent=800, descent=-200)
    builder.save(str(path))
    return path


class TestDeterminism:
    def test_layout_is_repeatable(self, metrics: FontMetrics):
        text = "The same input must always produce the same line breaking."
        first = layout_text(text, font_size=37.5, metrics=metrics)
        second = layout_text(text, font_size=37.5, metrics=metrics)
        assert first == second


def _every_measure_tried(content: Styled, typeface: Typeface, font_size: float) -> TextBlock:
    """The search as it was: every run's width tried as the measure, each wrapped afresh."""
    words, gaps = _words(content)
    base = content.faces[0] if content.faces else Face.REGULAR
    line_height = typeface.face(base).line_height(font_size)

    def line(start: int, end: int) -> Styled:
        joined = words[start]
        for index in range(start + 1, end):
            joined = joined + Styled.of(" ", gaps[index - 1]) + words[index]
        return joined

    def wrapped(measure: float) -> TextBlock:
        lines, start = [], 0
        for index in range(1, len(words)):
            if typeface.measure(line(start, index + 1), font_size) > measure:
                lines.append(line(start, index))
                start = index
        lines.append(line(start, len(words)))
        widths = tuple(typeface.measure(each, font_size) for each in lines)
        return TextBlock(
            tuple(each.text for each in lines),
            max(widths),
            len(lines) * line_height,
            font_size,
            line_height,
            widths,
            tuple(each.runs for each in lines),
        )

    widest = max(typeface.measure(word, font_size) for word in words)
    measures = sorted(
        {
            typeface.measure(line(start, end), font_size)
            for start in range(len(words))
            for end in range(start + 1, len(words) + 1)
        }
    )
    best = cheapest(
        (block, _shape_score(block, TARGET_ASPECT))
        for block in (wrapped(measure) for measure in measures if measure >= widest)
    )
    assert best is not None
    return best


#: Words of every width, a stressed one, and marks that keep to their word.
_SOME_WORDS = ["I", "a", "ill", "told", "you", "umbrella!", "WAIT", "mm", "_told_", "--", "..."]


# The search for the best block (#547), held to the search it replaced. Property tests are
# module functions: as methods, mutmut's clean run fails Hypothesis' `differing_executors`.


@given(words=st.lists(st.sampled_from(_SOME_WORDS), min_size=1, max_size=24))
def test_the_search_chooses_the_block_trying_every_measure_chooses(words: list[str]):
    content = styled(" ".join(words))
    assert layout_text(content, font_size=37.5) == _every_measure_tried(content, Typeface(), 37.5)


@given(words=st.lists(st.sampled_from(_SOME_WORDS), min_size=1, max_size=24))
def test_each_run_is_as_wide_as_measuring_it_whole(words: list[str]):
    """Carried on a word at a time, a run's width is still `measure`'s, to the bit."""
    content = styled(" ".join(words))
    split, gaps = _words(content)
    typeface = Typeface()
    # Widest first too: a run narrower than one already carried is summed again.
    widening, narrowing = (_Runs(split, gaps, typeface, 37.5) for _ in range(2))
    for start in range(len(split)):
        ends = range(start + 1, len(split) + 1)
        for runs, order in ((widening, ends), (narrowing, reversed(ends))):
            for end in order:
                line = runs.line(start, end)
                assert line.text == " ".join(word.text for word in split[start:end])
                assert runs.width(start, end) == typeface.measure(line, 37.5)


@given(words=st.lists(st.sampled_from(_SOME_WORDS), min_size=1, max_size=24))
def test_each_wrapping_breaks_where_greedy_wrapping_breaks(words: list[str]):
    """Carried on from the last measure, the breaks are still the greedy ones, and each
    line as wide as `measure` makes it: widening, as the search asks, and narrowing too."""
    split, gaps = _words(styled(" ".join(words)))
    typeface = Typeface()
    runs, fresh = _Runs(split, gaps, typeface, 37.5), _Runs(split, gaps, typeface, 37.5)
    measures = _candidates_by_hand(split, gaps, typeface, 37.5)
    for measure in [*measures, *reversed(measures)]:
        spans, widths, overflow = runs.breaks(measure)
        assert (spans, overflow) == _greedy_by_hand(len(split), fresh.width, measure)
        assert widths == [typeface.measure(runs.line(start, end), 37.5) for start, end in spans]


# The public wrapping helpers as they were before #371: each line rebuilt and measured glyph
# by glyph again for every word tried on it, and every run of words measured whole. Kept
# here as the oracle the faster helpers are held to, to the bit.


def _line_by_hand(words: Sequence[Styled], gaps: Sequence[Face], start: int, end: int) -> Styled:
    line = words[start]
    for index in range(start + 1, end):
        line = line + Styled.of(" ", gaps[index - 1]) + words[index]
    return line


def _greedy_by_hand(
    count: int, width: Callable[[int, int], float], measure: float
) -> tuple[list[tuple[int, int]], float]:
    spans: list[tuple[int, int]] = []
    overflow = math.inf
    start = 0
    for index in range(1, count):
        wider = width(start, index + 1)
        if wider > measure:
            spans.append((start, index))
            overflow = min(overflow, wider)
            start = index
    spans.append((start, count))
    return spans, overflow


def _wrapped_by_hand(
    text: Styled, typeface: Typeface, font_size: float, measure: float
) -> list[Styled]:
    words, gaps = _words(text)
    if not words:
        return []
    spans, _ = _greedy_by_hand(
        len(words),
        lambda start, end: typeface.measure(_line_by_hand(words, gaps, start, end), font_size),
        measure,
    )
    return [_line_by_hand(words, gaps, start, end) for start, end in spans]


def _candidates_by_hand(
    words: Sequence[Styled], gaps: Sequence[Face], typeface: Typeface, font_size: float
) -> list[float]:
    widths = {
        typeface.measure(_line_by_hand(words, gaps, start, end), font_size)
        for start in range(len(words))
        for end in range(start + 1, len(words) + 1)
    }
    return sorted(widths)


#: Measures to wrap at besides every run's width: none at all, between two runs, past them.
_ODD_MEASURES = st.one_of(
    st.floats(allow_nan=False, min_value=-1.0, max_value=4_000.0),
    st.sampled_from([0.0, -math.inf, math.inf]),
)


@given(
    words=st.lists(st.sampled_from(_SOME_WORDS), max_size=24),
    others=st.lists(_ODD_MEASURES, max_size=4),
)
def test_wrapping_breaks_where_it_did_before_371(words: list[str], others: list[float]):
    """Every line, its text and its faces, as the helper rebuilding each line made it: at
    every measure the search tries, and at measures between and beyond them."""
    content = styled(" ".join(words))
    split, gaps = _words(content)
    typeface = Typeface()
    for measure in [*_candidates_by_hand(split, gaps, typeface, 37.5), *others]:
        expected = _wrapped_by_hand(content, typeface, 37.5, measure)
        assert wrap_styled(content, typeface, 37.5, measure) == expected
        plain = _wrapped_by_hand(Styled.of(content.text), typeface, 37.5, measure)
        assert wrap_to_width(content.text, typeface.face(Face.REGULAR), 37.5, measure) == [
            line.text for line in plain
        ]


def _typed(widths: list[float]) -> list[tuple[str, float]]:
    """Widths with their types: an empty run measures the integer `0` times the size."""
    return [(type(width).__name__, width) for width in widths]


def _candidates_before_371(words: list[str], metrics: FontMetrics, size: float) -> list[float]:
    split = [Styled.of(word) for word in words]
    gaps = [Face.REGULAR] * max(len(words) - 1, 0)
    return _candidates_by_hand(split, gaps, Typeface(regular=metrics), size)


@given(
    words=st.lists(st.text(alphabet="aimW_-.— ", max_size=6), max_size=16),
    size=st.sampled_from([37.5, 40]),
)
def test_the_candidate_measures_are_the_ones_before_371(words: list[str], size: float):
    """Every run's width, to the bit, once each, in order: empty words, and words with a
    space inside, included, since a caller may pass any list."""
    metrics = load_metrics()
    assert _typed(candidate_measures(words, metrics, size)) == _typed(
        _candidates_before_371(words, metrics, size)
    )


@pytest.mark.parametrize(
    "words",
    [
        pytest.param([""], id="alone"),
        pytest.param(["a", ""], id="last"),
        pytest.param(["", "a"], id="first"),
        pytest.param(["", ""], id="both"),
    ],
)
def test_an_empty_word_measures_as_it_did_before_371(words: list[str]):
    """An empty word is a run of nothing, `0` wide, and a run it ends ends on the space
    before it: `[""]` raised `IndexError`, and `["a", ""]` measured its empty run as wide
    as a space."""
    metrics = load_metrics()
    assert _typed(candidate_measures(words, metrics, 40)) == _typed(
        _candidates_before_371(words, metrics, 40)
    )
    assert candidate_measures(words, metrics, 40)[0] == 0
    split, gaps = [Styled.of(word) for word in words], [Face.REGULAR] * (len(words) - 1)
    typeface = Typeface(regular=metrics)
    runs = _Runs(split, gaps, typeface, 40)
    for start in range(len(words)):
        for end in range(start + 1, len(words) + 1):
            alone = typeface.measure(_line_by_hand(split, gaps, start, end), 40)
            assert _typed([runs.width(start, end)]) == _typed([alone])


@pytest.mark.parametrize("words", [["", "a"], ["", "", "ab"], ["a", "", "b"]])
def test_a_line_that_starts_with_an_empty_word_is_as_wide_as_it_measures(words: list[str]):
    """Nothing was summed for the empty word, so the line's sum starts from nothing."""
    split, gaps = [Styled.of(word) for word in words], [Face.REGULAR] * (len(words) - 1)
    typeface = Typeface()
    whole = _line_by_hand(split, gaps, 0, len(words))
    spans, widths, overflow = _Runs(split, gaps, typeface, 40).breaks(1000.0)
    assert (spans, overflow) == ([(0, len(words))], math.inf)
    assert widths == [typeface.measure(whole, 40)]


class _Stepping:
    """A family whose letters are each as wide as it is told, and are never kerned."""

    def __init__(self, wide: dict[str, float]) -> None:
        self._wide = wide

    def face(self, _: Face) -> "_Stepping":
        return self

    def step(self, letter: str, _following: str | None) -> float:
        return self._wide[letter]

    def letters(self, text: Styled) -> tuple[str, ...]:
        return tuple(text.text)

    def steps(self, text: Styled) -> list[float]:
        return [self._wide[letter] for letter in text.text]


def test_a_line_is_summed_as_the_builtin_sum_does_whatever_its_letters_are():
    """Widths so far apart that what is lost in rounding, and put back, is all there is."""
    wide = {" ": 1.0, "a": 0.1, "b": 1e16, "c": -1e16, "d": 1e32, "e": math.inf}
    family: Any = _Stepping(wide)
    for letters in product("abcde", repeat=4):
        split = [Styled.of("a"), Styled.of("".join(letters))]
        runs = _Runs(split, [Face.REGULAR], family, 1.0)
        (width,) = runs.breaks(math.inf)[1]
        expected = sum(family.steps(runs.line(0, 2)))
        assert _typed([width]) == _typed([expected]), letters


@given(items=st.lists(st.floats(allow_nan=False, width=64), max_size=40))
def test_the_running_sum_is_the_builtin_sum_to_the_bit(items: list[float]):
    total, compensation = 0.0, 0.0
    for item in items:
        total, compensation = _added(total, compensation, item)
    expected = sum(items)
    assert math.copysign(1.0, _summed(total, compensation)) == math.copysign(1.0, expected)
    assert _summed(total, compensation) == expected or math.isnan(expected)


class TestTheSearchForTheBestBlock:
    """An 83-word caption took a minute to lay out under the weekly fuzzer (#547).

    Every run of words was tried as the measure, and each try wrapped the text afresh,
    measuring each line glyph by glyph again: cubic in the words before a glyph was read.
    Between two runs' widths the wrapping cannot change, so only the measures at which it
    does are tried now, and a run's width is carried on from the narrower one before it.
    """

    @pytest.mark.parametrize("word", ["a", "mm", "Masses"])
    def test_a_caption_at_the_length_limit_steps_each_character_at_most_twice(
        self, monkeypatch: pytest.MonkeyPatch, word: str
    ):
        """The fuzzer's caption had 83 words; a text may hold 2,000 characters, and one
        of 1,000 one-letter words wrapped all of them anew for each width it tried."""
        stepped = 0
        step = FontMetrics.step

        def counted(self: FontMetrics, character: str, following: str | None = None) -> float:
            nonlocal stepped
            stepped += 1
            return step(self, character, following)

        monkeypatch.setattr(FontMetrics, "step", counted)
        text = " ".join([word] * (LIMITS.characters_per_text // (len(word) + 1)))
        layout_text(text, font_size=30)
        assert 0 < stepped <= 2 * len(text)


class _Tally(list[float]):
    """A run's steps, counting each one read: every addition to a line's width reads one."""

    def __init__(self, items: list[float], read: list[int]) -> None:
        super().__init__(items)
        self._read = read

    def __getitem__(self, index):
        self._read[0] += 1
        return super().__getitem__(index)


class TestTheWrappingHelpers:
    """`wrap_styled` rebuilt each line a word at a time and measured it glyph by glyph again
    for every word tried on it, and `candidate_measures` measured every run of words whole:
    quadratic and cubic in the words (#371). Each character is stepped once now, and its
    end of a line once more; and its step is added to a line's width at most twice when
    wrapping, and once for each run it is in for the measures."""

    @staticmethod
    def _counting(monkeypatch: pytest.MonkeyPatch) -> tuple[list[int], list[int]]:
        stepped, added = [0], [0]
        step, made = FontMetrics.step, _Runs.__init__

        def counted(self: FontMetrics, character: str, following: str | None = None) -> float:
            stepped[0] += 1
            return step(self, character, following)

        def tallied(
            self: _Runs,
            words: Sequence[Styled],
            gaps: Sequence[Face],
            typeface: Typeface,
            font_size: float,
        ) -> None:
            made(self, words, gaps, typeface, font_size)
            self._ahead = _Tally(self._ahead, added)

        monkeypatch.setattr(FontMetrics, "step", counted)
        monkeypatch.setattr(_Runs, "__init__", tallied)
        return stepped, added

    @pytest.mark.parametrize("word", ["a", "mm", "Masses"])
    def test_wrapping_text_at_the_length_limit_costs_each_character_at_most_twice(
        self, monkeypatch: pytest.MonkeyPatch, word: str
    ):
        text = " ".join([word] * (LIMITS.characters_per_text // (len(word) + 1)))
        metrics = load_metrics()
        measure = metrics.measure(" ".join([word] * 12), 30)
        stepped, added = self._counting(monkeypatch)
        lines = wrap_to_width(text, metrics, 30, measure)
        assert len(lines) > 1
        assert 0 < stepped[0] <= 2 * len(text)
        assert 0 < added[0] <= 2 * len(text)

    @pytest.mark.parametrize("word", ["a", "mm", "Masses"])
    def test_the_measures_of_a_long_text_add_each_character_once_a_run(
        self, monkeypatch: pytest.MonkeyPatch, word: str
    ):
        """There are as many runs as pairs of words, so the measures are quadratic in the
        words by nature: each run is carried on from the one before it, not summed again."""
        stepped, added = self._counting(monkeypatch)
        words = [word] * 120
        text = " ".join(words)
        candidate_measures(words, load_metrics(), 30)
        assert 0 < stepped[0] <= 2 * len(text)
        # Each first word's sum reaches every character after it once: half of
        # words * characters. Summed again for each run, it would be a third of that again
        # times the words.
        assert 0 < added[0] <= len(words) * len(text) // 2 + len(text)


def _font_without_a_character_map(path: Path) -> Path:
    """A TrueType font with glyphs and metrics but no `cmap` table at all."""
    builder = FontBuilder(1000, isTTF=True)
    builder.setupGlyphOrder([".notdef"])
    builder.setupGlyf({".notdef": TTGlyphPen(None).glyph()})
    builder.setupHorizontalMetrics({".notdef": (500, 0)})
    builder.setupHorizontalHeader(ascent=800, descent=-200)
    builder.save(str(path))
    return path


class TestAFontThatCannotBeMeasured:
    """`FontMetrics` promises a `ValueError` for a font with no usable Unicode character
    map. A font with no `cmap` table at all raised `KeyError: 'cmap'` instead, from inside
    fontTools, before the check that names the problem was reached."""

    def test_a_font_with_no_character_map_is_refused_as_documented(self, tmp_path: Path):
        font = _font_without_a_character_map(tmp_path / "bare.ttf")
        with pytest.raises(ValueError, match="no usable Unicode character map"):
            FontMetrics(font)


class TestAFreshFontMetrics:
    """`load_metrics` is cached, so a test that only ever measures through it uses the
    instance built at import, and never runs the constructor it means to test. These
    build their own."""

    @pytest.fixture
    def fresh(self) -> FontMetrics:
        return FontMetrics(DEFAULT_FONT_PATH)

    def test_it_remembers_which_font_it_read(self, fresh: FontMetrics):
        assert fresh.path == DEFAULT_FONT_PATH

    def test_it_reads_the_em_from_the_head_table(self, fresh: FontMetrics):
        font = TTFont(str(DEFAULT_FONT_PATH))
        assert fresh.units_per_em == font["head"].unitsPerEm == 1000  # ty: ignore[missing-attribute]  # pyright: ignore[reportAttributeAccessIssue]

    def test_it_measures_exactly_as_the_cached_instance_does(self, fresh: FontMetrics):
        text = "You forgot your umbrella!"
        assert fresh.measure(text, 37) == load_metrics().measure(text, 37) > 0

    def test_an_unmapped_character_measures_as_the_missing_glyph(self, fresh: FontMetrics):
        """U+6F22 has no glyph in the font, so it advances by `.notdef`, read here from
        the font's own `hmtx` -- not by nothing, and not by one unit. The compile refuses
        such a character (#457); measuring it still answers."""
        font = TTFont(str(DEFAULT_FONT_PATH))
        notdef = font["hmtx"][".notdef"][0]
        assert notdef > 1
        assert fresh.advance("\u6f22") == notdef / 1000

    def test_an_unmapped_default_ignorable_takes_no_room(self, fresh: FontMetrics):
        """U+200D, a zero-width joiner, has no glyph in the font either: it draws nothing,
        so it measures as nothing (#457), where it once took `.notdef`'s width."""
        assert not fresh.has("\u200d")
        assert fresh.advance("\u200d") == 0

    def test_outlines_come_from_its_own_glyphs(self, fresh: FontMetrics):
        drawn, missing = fresh.glyph_outlines("A\u200d")
        assert drawn[0].startswith("M")
        assert missing == ("", fresh.advance("\u200d"))

    def test_a_missing_glyph_does_not_end_the_outlines(self, fresh: FontMetrics):
        """A character the font lacks is drawn as nothing and passed over; the letters
        after it are still drawn."""
        missing, drawn = fresh.glyph_outlines("\u200dA")
        assert missing == ("", fresh.advance("\u200d"))
        assert drawn[0].startswith("M")


class TestTheEmptyBlock:
    def test_text_with_no_words_is_exactly_the_empty_block(self, metrics: FontMetrics):
        """Every field, not just the lines: a caller sizes a balloon from all of them."""
        block = layout_text("   ", font_size=40, metrics=metrics)
        assert block == TextBlock((), 0.0, 0.0, 40, 50.0, ())


class TestAWordWithNoWidth:
    """Combining marks advance by nothing, so a word made only of them is 0 wide. Every
    block the search builds then scores infinity, none is chosen, and the fallback sets
    the word on a line of its own rather than lettering nothing."""

    def test_it_is_set_on_one_line_of_its_own(self, metrics: FontMetrics):
        block = layout_text("\u0301\u0301", font_size=30, metrics=metrics)
        assert block == TextBlock(
            ("\u0301\u0301",), 0.0, 37.5, 30, 37.5, (0.0,), ((("\u0301\u0301", Face.REGULAR),),)
        )


def _block(width: float, height: float) -> TextBlock:
    return TextBlock(("a",), width, height, 16, height, (width,))


class TestShapeScore:
    def test_a_block_with_no_width_or_no_height_is_never_chosen(self):
        assert _shape_score(_block(0.0, 37.5), TARGET_ASPECT) == math.inf
        assert _shape_score(_block(80.0, 0.0), TARGET_ASPECT) == math.inf

    def test_a_block_smaller_than_one_unit_is_still_scored(self):
        assert math.isfinite(_shape_score(_block(1.0, 0.5), TARGET_ASPECT))
        assert math.isfinite(_shape_score(_block(0.5, 0.25), TARGET_ASPECT))

    def test_one_line_at_the_target_aspect_scores_nothing(self):
        assert _shape_score(_block(80.0, 40.0), 2.0) == 0.0

    def test_each_line_after_the_first_costs_the_line_penalty(self):
        two = TextBlock(("a", "b"), 80.0, 40.0, 16, 20.0, (80.0, 80.0))
        assert _shape_score(two, 2.0) == pytest.approx(LINE_PENALTY)


def test_every_shape_of_a_text_keeps_its_faces():
    """The others as the best: a panel with no room for the best is lettered in one of them."""
    content = styled("We _have_ to go _now_, all of us.")
    blocks = list(line_breaks(content, font_size=24.0, typeface=Typeface()))
    assert len(blocks) > 1
    for block in blocks:
        assert ["".join(said for said, _ in runs) for runs in block.runs] == list(block.lines)
        stressed = [said for runs in block.runs for said, face in runs if face is Face.BOLD_ITALIC]
        assert " ".join(stressed) == "have now"


def test_a_block_is_shaped_as_it_is_asked_to_be():
    narrow, wide = (
        layout_text("We have to go.", font_size=24.0, target_aspect=aspect) for aspect in (0.3, 6.0)
    )
    assert (len(narrow.lines), len(wide.lines)) == (4, 1)
