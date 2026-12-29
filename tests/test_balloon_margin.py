"""Every letter sits inside the outline drawn round it, with room to spare (#387, #458).

A balloon was sized as its text and a padding, whatever its shape. A rounded box holds that;
an ellipse or a burst cuts its corners off, where the first and the last lines begin and end.
And the corners of a tall speech balloon were rounded in proportion to its height, so from
three lines on they cut into its text too. The box of a thought or a shout is now sized from
the ellipse it is drawn round, and a corner's rounding stops at what two lines have.

The outlines are the drawn ones, spikes and stroke included, and the letters are measured
from their ink: what a reader sees.
"""

import math
from pathlib import Path

import pytest
import shapely

import scenet
from scenet.core import Box, CoreBalloon, PanelCore
from scenet.emit import geometry
from scenet.emit.svg import render
from scenet.ir import BalloonKind
from scenet.lettering import typeface_of
from scenet.solve.balloons import (
    ELLIPSE_REACH,
    PADDING_FACTOR,
    SPIKE_LINE,
    SPIKE_REACH,
)
from scenet.solve.text import LINE_HEIGHT_FACTOR
from tests.invariants import (
    assert_letters_are_inside,
    assert_nothing_leaves_the_panel,
    drawn_outline,
    letters_of,
)

ROOT = Path(__file__).resolve().parent.parent

#: What a line breaker sets in one line, two, and so on to five.
LINES = {
    1: "Look out!",
    2: "She is going to notice the door.",
    3: "You painted every one of those windows yourself, did you not?",
    4: "Well, I got up late, missed the bus, walked all the way, lost my keys on the way, "
    "and found them again.",
    5: "Well, I got up late, missed the bus, walked all the way, lost my keys on the way, "
    "found them again, and then the door was locked anyway, so I just came back here.",
}

#: The clear paper round a thought's or a shout's letters, in ems.
CLEAR = 0.4


def _balloon(kind: BalloonKind, lines: int, *, more: str = "") -> tuple[PanelCore, CoreBalloon]:
    """A line of dialogue of this many lines, alone in a panel with room for it."""
    core = scenet.compile_panel(
        "panel: {size: [3000, 2400]}\n"
        "cast: {alice: {reference: alice}}\n"
        f'script: [{{say: {{by: alice, kind: {kind.value}, text: "{LINES[lines]}"{more}}}}}]\n'
    ).core
    (balloon,) = core.balloons
    assert len(balloon.lines) == lines
    return core, balloon


def _clearance(core: PanelCore, balloon: CoreBalloon) -> float:
    """The least paper between a letter's ink and the inside of the line, in ems."""
    paper = drawn_outline(balloon).buffer(-geometry.BALLOON_STROKE_WIDTH / 2)
    family = typeface_of(core, None)
    ink = [
        point
        for _, points in letters_of(balloon, {face: family.face(face) for face in core.fonts})
        for point in points
    ]
    return float(shapely.distance(paper.boundary, shapely.points(ink)).min()) / balloon.font_size


@pytest.mark.parametrize("lines", LINES)
@pytest.mark.parametrize("kind", BalloonKind)
class TestEveryKindHoldsItsLetters:
    def test_at_the_default_size(self, kind: BalloonKind, lines: int):
        core, _ = _balloon(kind, lines)
        assert_letters_are_inside(core)

    def test_in_small_type(self, kind: BalloonKind, lines: int):
        core, _ = _balloon(kind, lines, more=", size: small")
        assert_letters_are_inside(core)


@pytest.mark.parametrize("lines", LINES)
@pytest.mark.parametrize("kind", ELLIPSE_REACH)
def test_a_thought_or_a_shout_leaves_paper_round_its_letters(kind: BalloonKind, lines: int):
    core, balloon = _balloon(kind, lines)
    assert_letters_are_inside(core)
    assert _clearance(core, balloon) >= CLEAR


class TestTheSolverKnowsTheShapesItSizesFor:
    """The solver is told how far each outline reaches; the emitter draws it. They agree."""

    SIZES = ((90.0, 70.0), (300.0, 110.0), (640.0, 260.0), (1500.0, 90.0))

    @pytest.mark.parametrize("size", SIZES)
    def test_a_burst_lies_between_its_notches_and_its_spikes(self, size: tuple[float, float]):
        width, height = size
        points = geometry.burst(Box(x=0.0, y=0.0, width=width, height=height))
        reaches = [math.hypot((x / width - 0.5) * 2, (y / height - 0.5) * 2) for x, y in points]
        assert min(reaches) == pytest.approx(ELLIPSE_REACH[BalloonKind.SHOUT])
        assert max(reaches) == pytest.approx(1 + 2 * SPIKE_REACH)

    def test_a_thought_is_the_ellipse_in_its_box(self):
        assert ELLIPSE_REACH[BalloonKind.THOUGHT] == 1.0
        assert geometry.ellipse(Box(x=10.0, y=20.0, width=300.0, height=100.0)) == (
            160.0,
            70.0,
            150.0,
            50.0,
        )

    def test_a_spikes_line_is_half_outside_it(self):
        assert SPIKE_LINE == geometry.BALLOON_STROKE_WIDTH / 2


class TestASpeechBalloonsCorner:
    def test_two_lines_are_rounded_as_they_always_were(self):
        _, balloon = _balloon(BalloonKind.SPEECH, 2)
        assert geometry.corner_radius(balloon) == pytest.approx(
            balloon.box.height * geometry.BALLOON_CORNER, abs=0.01
        )

    def test_the_limit_is_what_two_lines_have(self):
        two_lines = 2 * LINE_HEIGHT_FACTOR + 2 * PADDING_FACTOR
        assert pytest.approx(two_lines * geometry.BALLOON_CORNER) == geometry.BALLOON_CORNER_LIMIT

    @pytest.mark.parametrize("lines", [3, 4, 5])
    def test_more_lines_are_rounded_no_more(self, lines: int):
        _, two = _balloon(BalloonKind.SPEECH, 2)
        _, taller = _balloon(BalloonKind.SPEECH, lines)
        assert taller.box.height > two.box.height
        assert geometry.corner_radius(taller) == pytest.approx(
            geometry.corner_radius(two), abs=0.01
        )

    def test_a_core_of_0_17_is_drawn_with_its_letters_inside(self):
        """Its box holds them; only its corners cut in, and a corner is the emitter's."""
        old = ROOT / "tests" / "data" / "core-0.17.0" / "53-too-many-words.core.json"
        core = PanelCore.from_json(old.read_text(encoding="utf-8"))
        assert max(len(balloon.lines) for balloon in core.balloons) == 5
        assert_letters_are_inside(core)
        assert render(core).startswith("<?xml") or render(core).startswith("<svg")


class TestAShoutsSpikes:
    """They reach past the box, and the panel's edge may no more cut them than the words."""

    @pytest.mark.parametrize(
        "zone", ["top_left", "top_right", "bottom_left", "bottom_right", "top_center"]
    )
    def test_they_stay_in_the_panel(self, zone: str):
        core = scenet.compile_panel(
            "panel: {size: [900, 700]}\n"
            "cast: {alice: {reference: alice}}\n"
            "script: [{say: {by: alice, kind: shout, "
            f'text: "Get out of there, all of you!", prefer: {zone}}}}}]\n'
        ).core
        assert_nothing_leaves_the_panel(core, bleed=0.0)

    @pytest.mark.parametrize("side", ["left", "right", "top", "bottom"])
    def test_so_do_a_voices_from_off_panel(self, side: str):
        core = scenet.compile_panel(
            "panel: {size: [900, 700]}\n"
            "cast: {alice: {reference: alice}}\n"
            "script: [{say: {by: guard, kind: shout, "
            f'text: "Open this door!", off_panel: {side}}}}}]\n'
        ).core
        assert_nothing_leaves_the_panel(core, bleed=0.0)

    def test_they_stay_in_a_slanted_panel(self):
        book = scenet.compile(
            "page: {size: [1600, 1200], margin: 60}\n"
            "cast: {alice: {reference: alice}}\n"
            "pages: [{tiers: [{slant: 18, panels: [one, two]}]}]\n"
            "panels:\n"
            "  one: {script: [{say: {by: alice, kind: shout, text: Get out of there!, "
            "prefer: top_right}}]}\n"
            "  two: {script: [{say: {by: alice, kind: shout, text: Get out of there!, "
            "prefer: top_left}}]}\n"
        )
        for result in book.panels.values():
            assert_nothing_leaves_the_panel(result.core, bleed=0.0)

    def test_a_panel_with_no_place_for_them_still_compiles(self):
        """A spike cut by the edge is a blemish; refusing the panel over it would be worse."""
        line = "{say: {by: alice, kind: shout, text: 'Get out of there, all of you!'}}"
        core = scenet.compile_panel(
            "panel: {size: [600, 700]}\n"
            "camera: {shot: close_up}\n"
            "cast: {alice: {reference: alice, at: left_third},"
            " bob: {reference: bob, at: right_third}}\n"
            f"script: [{line}, {line}]\n"
        ).core
        assert_letters_are_inside(core)
        with pytest.raises(AssertionError, match="b1 leaves the panel"):
            assert_nothing_leaves_the_panel(core)
