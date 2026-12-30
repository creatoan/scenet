"""No tail runs over another line's words unless a note says so, and no tail disappears (#387).

A tail used to be tried along its middle, at thirteen points: a long one stepped over a short
caption, and one running close by a balloon had its base on the first letters. The solver now
tries the tail that is drawn, and a panel in which one is over words is set again, with nothing
smaller, before it is taken so. The inputs are the ones an independent review broke it with.
"""

import math
from itertools import pairwise

import pytest
from hypothesis import given
from hypothesis import strategies as st
from shapely import box as rectangle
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
    SMALLEST_TYPE,
    TAIL_SEEN,
    TailRoute,
    _hits_box,
    _tail_shapes,
    route_tail,
)
from tests.invariants import TOLERANCE, assert_drawn_shapes_are_clear, drawn_tail
from tests.strategies import LIBRARY, Drawn, panels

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
camera: {shot: close_up}
direction: rtl
cast:
  ann: {reference: bob, at: left_edge, facing: left}
  bob: {reference: alice, at: left_third}
  cat: {reference: bob, at: right_third}
script:
  - say: {by: ann, kind: thought, text: "Left left anymore nothing anymore me never to."}
  - say: {by: cat, kind: thought, text: "Told last come is it and is and?", prefer: top_left}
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


@given(panels())
def test_no_tail_is_over_words_unless_a_note_says_the_panel_is_crowded(drawn: Drawn):
    try:
        result = scenet.compile_panel(drawn.text, library=LIBRARY, base=drawn.base)
    except (BalloonPlacementError, LayoutError, SfxPlacementError):
        return
    assert _is_said(result) or _over_words(result.core) == []


class TestATailOverWords:
    @pytest.mark.parametrize("source", [TWO_SHOUTS, A_LONG_TAIL], ids=["shouts", "long tail"])
    def test_has_the_panel_set_with_another_place(self, source: str):
        result = scenet.compile_panel(source)
        assert _over_words(result.core) == []
        assert not _is_said(result)

    def test_was_found_by_looking_everywhere(self, monkeypatch: pytest.MonkeyPatch):
        """Or the test above would say nothing of it."""
        monkeypatch.setattr(balloons, "_FITS", balloons._FITS[:1])
        assert _over_words(scenet.compile_panel(A_LONG_TAIL).core)

    def test_is_said_when_there_is_no_way_round(self):
        result = scenet.compile_panel(NO_WAY_ROUND)
        assert _over_words(result.core)
        (note,) = (note for note in result.notes if note.rule == CROWDED)
        assert "so it is set with words drawn over by a tail or a burst; use" in note.message

    def test_does_not_make_the_type_smaller(self):
        core = scenet.compile_panel(NO_WAY_ROUND).core
        assert core.balloons[0].font_size > 1.5 * SMALLEST_TYPE
        assert core.balloons[0].font_size == pytest.approx(0.035 * core.height)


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
        # A bent tail is tried in straight pieces, which cut its curve by a unit or less.
        assert drawn.difference(tried.buffer(1.0 if faces else 1e-6)).area < 1e-6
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


def test_a_bent_tail_is_tried_piece_by_piece():
    route = route_tail(BOX, MOUTH, [IN_THE_WAY])
    pieces = _tail_shapes(BOX, route, kind=BalloonKind.SPEECH, em=30.0)
    assert len(pieces) == balloons.TAIL_PIECES
    assert all(one[1:3] == (other[0], other[3]) for one, other in pairwise(pieces))
