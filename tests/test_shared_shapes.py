"""A text is broken into lines once a type size, however often its panel is laid out (#458).

A full panel is laid out up to twelve times, and a balloon that covers somebody has every
later line placed again for each place tried. Each time broke the same words into the same
lines again. A hundred long captions took half a minute to refuse, and a second before it.
These count the texts that are measured, which is the same on every machine.
"""

from collections import Counter
from itertools import islice
from typing import Any

import pytest

import scenet
from scenet.errors import BalloonPlacementError
from scenet.ir import Face
from scenet.solve import balloons
from scenet.solve.text import Shapes, Styled, TextBlock, Typeface, _Runs, line_breaks

LINE = Styled.of("I looked for you all over the station last night, and nobody had seen you.")
OTHER = Styled.of("Nobody told me that the last train had already gone.")

NO_ROOM = """\
panel: {size: [300, 300]}
camera: {shot: close_up}
cast: {alice: {reference: alice, at: center}}
script:
  - say: {by: alice, text: "Nobody told me that the last train had already gone, and nobody will."}
  - say: {by: alice, text: "I looked for you all over the station last night. Nobody saw you."}
"""

A_SECOND_LOOK = """\
panel: {size: [1500, 1100]}
camera: {shot: medium_shot}
lettering: {size: 24}
cast: {ann: {reference: alice, at: center}}
script:
  - caption: {text: "Ten.", prefer: middle_left}
  - say: {by: zoe, off_panel: left, prefer: middle_right,
          text: "Of home we rain is train never I of anymore everything!"}
"""


@pytest.fixture
def measured(monkeypatch: pytest.MonkeyPatch) -> Counter[tuple[str, float]]:
    """How often each text was measured for its line breaks at each type size."""
    tally: Counter[tuple[str, float]] = Counter()
    made = _Runs.__init__

    def counting(
        runs: _Runs, words: list[Styled], gaps: Any, typeface: Typeface, font_size: float
    ) -> None:
        tally[" ".join(word.text for word in words), font_size] += 1
        made(runs, words, gaps, typeface, font_size)

    monkeypatch.setattr(_Runs, "__init__", counting)
    return tally


@pytest.fixture
def layouts(monkeypatch: pytest.MonkeyPatch) -> Counter[float]:
    """How often a panel was laid out at each scale of its type."""
    tally: Counter[float] = Counter()
    lay_out = balloons._lay_out

    def counting(scene: Any, fit: balloons._Fit, **how: Any) -> Any:
        tally[fit.scale] += 1
        return lay_out(scene, fit, **how)

    monkeypatch.setattr(balloons, "_lay_out", counting)
    return tally


class TestTheShapesOfAText:
    def test_are_those_of_its_line_breaks_in_order(self):
        shapes = Shapes(Typeface())
        expected = list(line_breaks(LINE, font_size=30.0, typeface=Typeface()))
        assert list(shapes.of(LINE, 30.0)) == expected
        assert list(shapes.of(LINE, 30.0)) == expected

    def test_are_worked_out_once(self, measured: Counter[tuple[str, float]]):
        shapes = Shapes(Typeface())
        first, again = list(shapes.of(LINE, 30.0)), list(shapes.of(LINE, 30.0))
        assert [id(block) for block in first] == [id(block) for block in again]
        assert measured == {(LINE.text, 30.0): 1}

    def test_are_worked_out_only_as_far_as_they_are_asked_for(
        self, monkeypatch: pytest.MonkeyPatch
    ):
        """Most panels ask for the best alone, which costs a third of them all."""
        given: list[TextBlock] = []

        def counting(*args: Any, **kwargs: Any) -> Any:
            for block in line_breaks(*args, **kwargs):
                given.append(block)
                yield block

        monkeypatch.setattr("scenet.solve.text.line_breaks", counting)
        shapes = Shapes(Typeface())
        next(shapes.of(LINE, 30.0))
        next(shapes.of(LINE, 30.0))
        assert len(given) == 1
        list(islice(shapes.of(LINE, 30.0), 3))
        assert len(given) == 3

    def test_may_be_read_twice_at_a_time(self):
        shapes = Shapes(Typeface())
        expected = list(line_breaks(LINE, font_size=30.0, typeface=Typeface()))
        one, other = shapes.of(LINE, 30.0), shapes.of(LINE, 30.0)
        assert [next(one), next(other), next(other), next(one)] == [
            expected[0],
            expected[0],
            expected[1],
            expected[1],
        ]
        assert [*one] == [*other] == expected[2:]

    def test_are_another_texts_or_sizes_own(self):
        shapes = Shapes(Typeface())
        slanted = Styled.of(LINE.text, Face.ITALIC)
        for text, size in ((LINE, 30.0), (LINE, 24.0), (OTHER, 30.0), (slanted, 30.0)):
            alone = next(line_breaks(text, font_size=size, typeface=Typeface()))
            assert next(shapes.of(text, size)) == alone


class TestAPanel:
    def test_measures_a_text_once_a_size_through_every_way_of_setting_it(
        self, measured: Counter[tuple[str, float]], layouts: Counter[float]
    ):
        with pytest.raises(BalloonPlacementError):
            scenet.compile_panel(NO_ROOM)
        assert layouts.total() == len(balloons._FITS)
        assert len(layouts) == 4
        assert set(measured.values()) == {1}
        # The first line at each scale; the second is never reached.
        assert 1 <= len(measured) <= 2 * len(layouts)

    def test_measures_it_once_when_the_rest_is_placed_again(
        self, measured: Counter[tuple[str, float]], layouts: Counter[float]
    ):
        assert scenet.compile_panel(A_SECOND_LOOK).core.balloons
        assert layouts.total() > 1
        assert len(measured) == 2
        assert set(measured.values()) == {1}

    def test_shares_the_shapes_of_two_lines_that_say_the_same(
        self, measured: Counter[tuple[str, float]]
    ):
        source = A_SECOND_LOOK.replace(
            "Of home we rain is train never I of anymore everything!", "Ten."
        ).replace("caption: {", "caption: {kind: spoken, by: zoe, ")
        scenet.compile_panel(source)
        assert set(measured.values()) == {1}


def test_the_other_shapes_are_not_searched_for_again(monkeypatch: pytest.MonkeyPatch):
    """The first search notes what each wrapping costs, and only those chosen are made again."""
    wrapped = 0
    breaks = _Runs.breaks

    def counting(runs: _Runs, measure: float) -> tuple[list[tuple[int, int]], list[float], float]:
        nonlocal wrapped
        wrapped += 1
        return breaks(runs, measure)

    monkeypatch.setattr(_Runs, "breaks", counting)
    blocks = line_breaks(LINE, font_size=30.0, typeface=Typeface())
    next(blocks)
    searched = wrapped
    others = len(list(blocks))
    assert others > 1
    assert wrapped == searched + others
