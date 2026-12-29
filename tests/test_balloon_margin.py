"""Every letter sits inside the outline drawn round it, with room to spare (#387, #458).

A balloon was sized as its text and a padding, whatever its shape. A rounded box holds that;
an ellipse or a burst cuts its corners off, where the first and the last lines begin and end.
And the corners of a tall speech balloon were rounded in proportion to its height, so from
three lines on they cut into its text too. The box of a thought or a shout is now sized from
the ellipse it is drawn round, and a corner's rounding stops at a fraction of the type size.

The outlines are the drawn ones, spikes and stroke included, and the letters are measured
from their ink: what a reader sees.
"""

import math
from pathlib import Path

import pytest
import shapely

import scenet
from scenet.core import Box, CoreBalloon, PanelCore
from scenet.diagnostics import diagnose_source
from scenet.emit import geometry
from scenet.emit.svg import render
from scenet.errors import BalloonPlacementError
from scenet.ir import BalloonKind
from scenet.lettering import typeface_of
from scenet.solve.balloons import (
    ELLIPSE_REACH,
    SPIKE_LINE,
    SPIKE_REACH,
)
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

#: The clear paper round the letters of any balloon, in ems.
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


@pytest.mark.parametrize("more", ["", ", size: small"])
@pytest.mark.parametrize("lines", LINES)
@pytest.mark.parametrize("kind", BalloonKind)
def test_every_kind_leaves_paper_round_its_letters(kind: BalloonKind, lines: int, more: str):
    core, balloon = _balloon(kind, lines, more=more)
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
    @pytest.mark.parametrize("lines", LINES)
    def test_it_is_as_round_however_many_lines_it_has(self, lines: int):
        _, balloon = _balloon(BalloonKind.SPEECH, lines)
        assert geometry.corner_radius(balloon) == pytest.approx(
            balloon.font_size * geometry.BALLOON_CORNER_LIMIT
        )

    def test_a_balloon_smaller_than_its_type_is_rounded_in_proportion(self):
        _, balloon = _balloon(BalloonKind.SPEECH, 1)
        thin = balloon.model_copy(update={"box": Box(x=0.0, y=0.0, width=300.0, height=20.0)})
        assert geometry.corner_radius(thin) == pytest.approx(20.0 * geometry.BALLOON_CORNER)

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


class TestAPanelWithNoRoom:
    """A larger balloon can find no place; the message says what gives it one, and is right."""

    LONG = (
        "Well, I got up late, missed the bus, walked all the way, lost my keys, and nobody told "
        "me the door was locked."
    )
    TOO_LONG = " ".join([LONG] * 3)

    def _source(
        self, kind: BalloonKind, *, text: str = TOO_LONG, width: int = 600, size: str = ""
    ) -> str:
        return (
            f"{size}panel: {{size: [{width}, 600]}}\n"
            "camera: {shot: close_up}\n"
            "cast: {alice: {reference: alice}}\n"
            f'script: [{{say: {{by: alice, kind: {kind.value}, text: "{text}"}}}}]\n'
        )

    @pytest.mark.parametrize("kind", BalloonKind)
    def test_it_is_refused_by_a_deep_check_in_the_words_of_the_compile(self, kind: BalloonKind):
        source = self._source(kind)
        with pytest.raises(BalloonPlacementError) as caught:
            scenet.compile_panel(source)
        errors = [
            found.message
            for found in diagnose_source(source, deep=True)
            if found.rule == "balloon-placement"
        ]
        assert errors == [str(caught.value)]

    @pytest.mark.parametrize("kind", BalloonKind)
    def test_each_thing_it_proposes_makes_room(self, kind: BalloonKind):
        with pytest.raises(BalloonPlacementError) as caught:
            scenet.compile_panel(self._source(kind))
        assert str(caught.value).endswith(
            "; use fewer words, a wider panel or a smaller `lettering.size`"
        )
        for better in (
            self._source(kind, text="Well, I got up late."),
            self._source(kind, width=1200),
            self._source(kind, size="lettering: {size: 8}\n"),
        ):
            assert_letters_are_inside(scenet.compile_panel(better).core)
