"""No tail runs over another line's words unless a note says so, and no tail disappears (#387).

A tail used to be tried along its middle, at thirteen points: a long one stepped over a short
caption, and one running close by a balloon had its base on the first letters. The solver now
tries the tail that is drawn, and a panel in which one is over words is set again, in smaller
type if nothing else will do, before it is taken so. The inputs are the ones an independent
review broke it with.
"""

import json
import math
from itertools import pairwise
from typing import Any

import pytest
from hypothesis import HealthCheck, example, given, settings
from hypothesis import strategies as st
from shapely import box as rectangle
from shapely.geometry import Point as ShapelyPoint
from shapely.geometry import Polygon
from shapely.ops import unary_union

import scenet
from scenet.core import Box, CoreBalloon, PanelCore, Tail
from scenet.errors import BalloonPlacementError, LayoutError, SfxPlacementError
from scenet.geom import BBox, Circle, Point
from scenet.ir import BalloonKind
from scenet.pipeline import CompileResult
from scenet.solve import balloons
from scenet.solve.balloons import (
    TAIL_SEEN,
    TailRoute,
    _Frame,
    _hits_box,
    _tail_shapes,
    route_tail,
)
from tests.invariants import TOLERANCE, assert_drawn_shapes_are_clear, drawn_tail
from tests.strategies import LIBRARY

CROWDED = "crowded-lettering"

TWO_SHOUTS = """\
panel: {size: [1000, 800]}
camera: {shot: full_shot}
cast:
  a: {reference: alice, at: left_third}
  b: {reference: bob, at: right_third}
script:
  - say: {by: b, kind: shout, text: "Key key never the the you never."}
  - say: {by: b, kind: shout, text: "Last at we rain ten you you."}
"""

A_LONG_TAIL = """\
panel: {size: [1500, 1100]}
camera: {shot: medium_shot}
lettering: {size: 24}
cast: {ann: {reference: alice, at: center}}
script:
  - caption: {text: "Ten.", prefer: middle_left}
  - say: {by: zoe, off_panel: left, prefer: middle_right,
          text: "Of home we rain is train never I of anymore everything!"}
"""

A_SHORT_WORD = """\
panel: {size: [600, 600]}
camera: {shot: close_up}
cast:
  ann: {reference: alice, at: center}
  bob: {reference: bob, at: right_third}
script:
  - say: {by: bob, text: "To."}
"""

ALL_FACE = """\
panel: {size: [400, 900]}
camera: {shot: close_up}
cast: {ann: {reference: alice, at: AT}}
script:
  - say: {by: ann, text: "TEXT"}
"""

NO_WAY_ROUND = """\
panel: {size: [400, 900]}
camera: {shot: long_shot}
cast: {ann: {reference: alice, at: right_edge}}
script:
  - say: {by: ann, text: "Café wait café stop!", size: small}
  - say: {by: ann, kind: shout, text: "Told we and everything train déjà stop stop the come était
          midnight me somebody at we me I?"}
  - say: {by: ann, text: "Please to ten last come and?"}
"""


#: Two whispers and a voice from above, whose tail bends round a face: only its last piece, the
#: tip, is over a word.
A_TIP = """\
panel: {size: [541, 489], margin: 10}
camera: {shot: medium_close_up}
cast: {ann: {reference: bob, expression: laughing, at: left_edge}}
script:
  - caption: {text: "qCwk0 8dQbjOA ;pf C0Of", kind: locale, tone: ink}
  - caption: {text: "Yes", kind: editorial}
  - say: {by: ann, kind: whisper, text: "no"}
  - say: {by: zoe, off_panel: top, text: "300 Qrz"}
"""

#: Lines that fit at the panel's own size only with a tail over words, and in smaller type
#: without.
CLEAN_ONLY_IF_SMALLER = """\
panel: {size: [400, 900]}
camera: {shot: medium_close_up}
cast:
  ann: {reference: bob, at: left_edge}
  bob: {reference: bob, at: center, facing: left}
  cat: {reference: bob, at: right_edge, facing: left}
script:
  - sfx: {text: KRAK, size: large}
  - say: {by: bob, kind: shout, text: "Nothing a is ten window key!", size: small}
  - caption: {text: "Anymore!", prefer: bottom_left}
  - say: {by: bob, kind: thought, text: "Everything?"}
"""


#: A second line whose nearest places are across somebody else's face from its speaker.
PAST_A_FACE = """\
panel: {size: [1000, 800]}
camera: {shot: medium_close_up}
lettering: {size: 40}
cast:
  ann: {reference: bob, at: left_edge}
  bob: {reference: alice, at: left_third}
script:
  - say: {by: ann, kind: whisper, text: "Of key anymore door."}
  - say: {by: ann, text: "Of?"}
"""


def _over_words(core: PanelCore) -> list[str]:
    """Each tail that is drawn over the box of another balloon's or a caption's words."""
    boxes = [(item.id, item.box) for item in (*core.balloons, *core.captions)]
    found: list[str] = []
    for balloon in core.balloons:
        tail = drawn_tail(balloon)
        for identifier, box in boxes:
            words = rectangle(box.x, box.y, box.right, box.bottom).buffer(-2 * TOLERANCE)
            if identifier != balloon.id and tail.intersection(words).area > TOLERANCE:
                found.append(f"the tail of {balloon.id} is over {identifier}")
    return found


def _is_said(result: CompileResult) -> bool:
    return any(note.rule == CROWDED for note in result.notes)


def _tails(core: PanelCore) -> list[float]:
    """How long each tail is, in ems."""
    return [
        math.dist(balloon.tail.start, balloon.tail.end) / balloon.font_size
        for balloon in core.balloons
    ]


def _loops_out(core: PanelCore) -> list[str]:
    """Each tail that is drawn past the edge of the panel."""
    panel = rectangle(0.0, 0.0, core.width, core.height).buffer(TOLERANCE)
    return [
        f"the tail of {balloon.id} leaves the panel"
        for balloon in core.balloons
        if drawn_tail(balloon).difference(panel).area > TOLERANCE
    ]


_WORDS = ["I", "we", "you", "no", "left", "rain", "train", "never", "come home", "umbrella"]
_SIZES = [[1200, 500], [900, 600], [1500, 1100], [1000, 800], [700, 700]]
_ZONES = ["top_left", "top_right", "middle_left", "middle_right", "bottom_left", "bottom_right"]


@st.composite
def _conversations(draw: st.DrawFn) -> str:
    """Two or three people side by side, and four to seven lines asked for all over the panel.

    What `strategies.panels` draws seldom has a tail near another line. Here voices off panel
    speak past faces from the other side, so tails are long, and many bend.
    """
    text = st.lists(st.sampled_from(_WORDS), min_size=1, max_size=4).map(" ".join)
    zone = st.sampled_from(_ZONES)
    cast = ["ann", "bob", "cat"][: draw(st.integers(2, 3))]
    places = draw(st.permutations(["left_third", "center", "right_third"]))
    script: list[dict[str, Any]] = []
    for _ in range(draw(st.integers(4, 7))):
        line: dict[str, Any] = {"text": draw(text)}
        who = draw(st.sampled_from(["caption", "off panel", "off panel", "cast"]))
        if who != "cast" or draw(st.booleans()):
            line["prefer"] = draw(zone)
        if who == "caption":
            script.append({"caption": line})
            continue
        if who == "off panel":
            line |= {"by": "zoe", "off_panel": draw(st.sampled_from(["left", "right", "top"]))}
        else:
            line["by"] = draw(st.sampled_from(cast))
            line["kind"] = draw(st.sampled_from(list(BalloonKind))).value
        script.append({"say": line})
    return json.dumps(
        {
            "panel": {"size": draw(st.sampled_from(_SIZES))},
            "camera": {"shot": draw(st.sampled_from(["medium_close_up", "medium_shot"]))},
            "cast": {
                name: {"reference": draw(st.sampled_from(["alice", "bob"])), "at": place}
                for name, place in zip(cast, places, strict=False)
            },
            "script": script,
        }
    )


def _compiled(source: str) -> CompileResult | None:
    try:
        return scenet.compile_panel(source, library=LIBRARY)
    except (BalloonPlacementError, LayoutError, SfxPlacementError):
        return None


@settings(max_examples=300, suppress_health_check=[HealthCheck.too_slow])
@given(_conversations())
@example(A_LONG_TAIL)
@example(A_TIP)
def test_no_tail_is_over_words_unless_a_note_says_the_panel_is_crowded(source: str):
    result = _compiled(source)
    assert result is None or _is_said(result) or _over_words(result.core) == []


@settings(max_examples=50, suppress_health_check=[HealthCheck.too_slow])
@given(_conversations())
def test_no_tail_leaves_the_panel(source: str):
    result = _compiled(source)
    assert result is None or _loops_out(result.core) == []


class TestATailOverWords:
    @pytest.mark.parametrize(
        "source", [TWO_SHOUTS, A_LONG_TAIL, A_TIP], ids=["shouts", "long tail", "tip"]
    )
    def test_has_the_panel_set_with_another_place(self, source: str):
        result = scenet.compile_panel(source)
        assert _over_words(result.core) == []
        assert not _is_said(result)

    def test_was_found_by_looking_everywhere(self, monkeypatch: pytest.MonkeyPatch):
        """Or the test above would say nothing of it."""
        monkeypatch.setattr(balloons, "_FITS", balloons._FITS[:1])
        assert _over_words(scenet.compile_panel(A_LONG_TAIL).core)

    def test_has_the_type_set_smaller_when_nothing_else_will_do(self):
        """Small words can be read, and struck out words cannot."""
        result = scenet.compile_panel(CLEAN_ONLY_IF_SMALLER)
        assert _over_words(result.core) == []
        (note,) = (note for note in result.notes if note.rule == CROWDED)
        assert "type of 28.35 units instead of 31.5" in note.message
        assert "drawn over" not in note.message

    def test_is_drawn_in_a_size_somebody_wrote_and_said(self):
        source = CLEAN_ONLY_IF_SMALLER.replace("camera:", "lettering: {size: 31.5}\ncamera:")
        result = scenet.compile_panel(source)
        assert _over_words(result.core)
        # The thought: the shout before it is `size: small`.
        assert result.core.balloons[1].font_size == 31.5
        (note,) = (note for note in result.notes if note.rule == CROWDED)
        assert "so it is set with words drawn over by a tail or a burst; use" in note.message

    def test_is_said_when_no_size_will_do_and_the_largest_that_fits_is_kept(self):
        result = scenet.compile_panel(NO_WAY_ROUND)
        assert _over_words(result.core)
        assert result.core.balloons[1].font_size == pytest.approx(28.35)
        (note,) = (note for note in result.notes if note.rule == CROWDED)
        assert (
            "type of 28.35 units instead of 31.5 and words drawn over by a tail or a burst; use"
        ) in note.message


class TestATailThatBends:
    """Round a face, and inside the panel: one that loops out is drawn as its two ends."""

    PANEL = _Frame(BBox(0.0, 0.0, 600.0, 400.0))
    START, MOUTH = BBox(20.0, 40.0, 100.0, 60.0), Point(560.0, 70.0)
    FACE = Circle(330.0, 70.0, 40.0)

    def test_goes_to_the_side_with_room(self):
        # Without a frame the first bend tried goes down; from low in the panel, only up fits.
        low = BBox(20.0, 300.0, 100.0, 60.0)
        mouth, face = Point(560.0, 330.0), Circle(330.0, 330.0, 40.0)
        free = route_tail(low, mouth, [face]).control
        held = route_tail(low, mouth, [face], frame=self.PANEL, em=20.0).control
        assert free is not None
        assert held is not None
        assert free.y > 330.0 > held.y

    def test_goes_straight_when_no_bend_stays_inside(self):
        thin = _Frame(BBox(0.0, 30.0, 600.0, 80.0))
        assert route_tail(self.START, self.MOUTH, [self.FACE]).is_curved
        assert not route_tail(self.START, self.MOUTH, [self.FACE], frame=thin).is_curved

    @pytest.mark.parametrize(
        ("bend", "half", "inside"),
        [(-60.0, 0.0, True), (-62.0, 0.0, False), (-60.0, 5.0, False), (460.0, 0.0, True)],
    )
    def test_is_held_to_the_edge_exactly(self, bend: float, half: float, inside: bool):
        """From 60 down, back to 60 down: the curve comes halfway to where it bends."""
        start, end = Point(100.0, 60.0), Point(500.0, 60.0)
        assert self.PANEL.holds(start, Point(300.0, bend), end, half) is inside

    def test_is_held_to_a_slanted_edge(self):
        slanted = _Frame(
            BBox(0.0, 0.0, 600.0, 400.0),
            ((0.0, 0.0), (600.0, 200.0), (600.0, 400.0), (0.0, 400.0)),
        )
        start, end = Point(50.0, 100.0), Point(550.0, 300.0)
        assert self.PANEL.holds(start, Point(500.0, 20.0), end, 0.0)
        assert not slanted.holds(start, Point(500.0, 20.0), end, 0.0)
        assert slanted.holds(start, Point(300.0, 150.0), end, 0.0)

    def test_and_may_start_on_the_edge(self):
        """The base of its tail is hidden by the balloon it leaves, so its corners may be out."""
        assert self.PANEL.holds(Point(300.0, 0.0), Point(400.0, 80.0), Point(500.0, 60.0), 9.0)


class TestATailAcrossAFace:
    def test_costs_the_place_it_runs_from(self, monkeypatch: pytest.MonkeyPatch):
        def across(core: PanelCore) -> bool:
            faces = {actor.id: actor.face_exclusion for actor in core.actors}
            return any(
                drawn_tail(balloon).intersects(ShapelyPoint(face.cx, face.cy).buffer(face.r / 2))
                for balloon in core.balloons
                for actor, face in faces.items()
                if actor != balloon.speaker
            )

        assert not across(scenet.compile_panel(PAST_A_FACE).core)
        monkeypatch.setattr(balloons, "W_TAIL_FACE", 0.0)
        assert across(scenet.compile_panel(PAST_A_FACE).core)


class TestTheBurstsOfTwoShouts:
    def test_are_apart_where_no_figure_is_covered(self):
        assert_drawn_shapes_are_clear(scenet.compile_panel(TWO_SHOUTS).core)


class TestATailIsSeen:
    def test_that_a_corner_left_nothing(self):
        assert min(_tails(scenet.compile_panel(A_SHORT_WORD).core)) > TAIL_SEEN

    @pytest.mark.parametrize(
        ("at", "text"),
        [
            ("center", "Come never at left home home train home midnight come ten left."),
            ("left_third", "Me you we window the told key you rain left you we."),
            ("right_third", "Please home key i left come home ten train you rain home."),
        ],
    )
    def test_in_a_panel_a_face_fills(self, at: str, text: str):
        core = scenet.compile_panel(ALL_FACE.replace("AT", at).replace("TEXT", text)).core
        assert min(_tails(core)) >= TAIL_SEEN

    def test_or_costs_more_than_covering_somebody(self):
        near = TailRoute(start=Point(0.0, 0.0), end=Point(0.0, 1.0))
        assert balloons._tail_cost(near, 30.0) > balloons.W_COVERING + balloons.W_OCCLUSION
        assert balloons._tail_cost(near, 30.0) < balloons.W_STRUCK

    def test_and_costs_nothing_once_it_shows(self):
        for em in (20.0, 35.0):
            route = TailRoute(start=Point(0.0, 0.0), end=Point(TAIL_SEEN * em, 0.0))
            assert balloons._shows(route, em)
            assert balloons._tail_cost(route, em) == 0.0


#: A balloon of two lines, and somewhere for its tail to go: straight down, and past a face.
BOX = BBox(100.0, 100.0, 160.0, 90.0)
MOUTH = Point(420.0, 460.0)
IN_THE_WAY = Circle(300.0, 325.0, 40.0)


class TestTheTailIsTheOneDrawn:
    @pytest.mark.parametrize("kind", BalloonKind)
    @pytest.mark.parametrize("faces", [[], [IN_THE_WAY]], ids=["straight", "bent"])
    @pytest.mark.parametrize("height", [90.0, 40.0], ids=["two lines", "one line"])
    def test_what_is_drawn_lies_in_what_the_solver_tries(
        self, kind: BalloonKind, faces: list[Circle], height: float
    ):
        place = BBox(BOX.x, BOX.y, BOX.width, height)
        route = route_tail(place, MOUTH, faces)
        assert (route.control is not None) == bool(faces)
        em = 30.0
        shapes = _tail_shapes(place, route, kind=kind, em=em)
        tried = unary_union([Polygon([(p.x, p.y) for p in shape]) for shape in shapes])
        balloon = CoreBalloon.model_construct(
            kind=kind,
            font_size=em,
            box=Box(x=place.x, y=place.y, width=place.width, height=place.height),
            tail=Tail(
                start=(route.start.x, route.start.y),
                end=(route.end.x, route.end.y),
                control=None if route.control is None else (route.control.x, route.control.y),
            ),
        )
        drawn = drawn_tail(balloon)
        assert drawn.difference(tried.buffer(1e-6)).area < 1e-6
        assert tried.area < 1.35 * drawn.area


_numbers = st.integers(min_value=-60, max_value=60).map(float)
_points = st.builds(Point, _numbers, _numbers)


@given(st.tuples(_points, _points, _points), _points, st.integers(1, 40), st.integers(1, 40))
def test_a_shape_is_over_a_box_when_they_share_an_area(
    corners: tuple[Point, Point, Point], at: Point, width: int, height: int
):
    """The same answer as shapely's, over whole numbers, where both are exact."""
    shape = Polygon([(point.x, point.y) for point in corners])
    target = BBox(at.x, at.y, float(width), float(height))
    shared = shape.intersection(rectangle(target.x, target.y, target.right, target.bottom)).area
    if shape.area > 0:
        assert _hits_box(corners, target) == (shared > 1e-9)
        # The tip of a tail is two corners in one.
        assert _hits_box((*corners, corners[2]), target) == (shared > 1e-9)


def test_a_bent_tail_is_tried_piece_by_piece():
    route = route_tail(BOX, MOUTH, [IN_THE_WAY])
    pieces = _tail_shapes(BOX, route, kind=BalloonKind.SPEECH, em=30.0)
    assert len(pieces) == balloons.TAIL_PIECES
    assert all(one[2:4] == (other[0], other[4]) for one, other in pairwise(pieces))
