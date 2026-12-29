"""A balloon that covers somebody is moved off them when there is somewhere to go (#387).

The ring round a speaker's head and the panel's corners are a sample of the places a balloon
can go. When the best of them covers a figure, `scenet.solve.balloons` looks at the places
between them, and these hold what it may choose: a place clear of everybody when there is one,
never one that covers more of anybody, no farther from the speaker than the ring goes, and with
room for a tail.
"""

import math
from collections.abc import Callable

import pytest

from scenet.geom import BBox, Circle, Point
from scenet.ir import Direction, SayEvent
from scenet.solve import balloons
from scenet.solve.balloons import (
    CLEAR_SHARE,
    RING_RADII,
    TAIL_ROOM,
    PlacedBalloon,
    _best_place,
    _look_positions,
    _segment_hits_box,
    place_script,
)
from scenet.solve.speakers import Speaker

PANEL = BBox(0.0, 0.0, 600.0, 400.0)
FACE = Circle(300.0, 150.0, 50.0)
TYPE = 14.0


def _box(x: float, y: float, right: float, bottom: float) -> tuple[Point, ...]:
    return (Point(x, y), Point(right, y), Point(right, bottom), Point(x, bottom))


def _speaker(body: tuple[Point, ...], face: Circle = FACE) -> Speaker:
    return Speaker(face=face, mouth=Point(face.cx, face.cy + face.r / 2), body=body)


def _line(text: str = "Over here, quick!", by: str = "a") -> SayEvent:
    return SayEvent(by=by, text=text)


def _place(
    cast: dict[str, Speaker],
    *events: SayEvent,
    direction: Direction = Direction.LTR,
    exclusions: tuple[BBox, ...] = (),
) -> tuple[PlacedBalloon, ...]:
    return place_script(
        events or (_line(),),
        cast,
        PANEL,
        type_size=TYPE,
        direction=direction,
        exclusions=exclusions,
    ).balloons


def _share(place: BBox, body: tuple[Point, ...]) -> float:
    """How much of a place an upright rectangular body takes up."""
    left, top, right, bottom = body[0].x, body[0].y, body[2].x, body[2].y
    return place.overlap_area(BBox(left, top, right - left, bottom - top)) / place.area


def _watched[**P](
    find: Callable[P, tuple[BBox, bool] | None], found: list[BBox]
) -> Callable[P, tuple[BBox, bool] | None]:
    """The same function, noting each place it finds."""

    def watched(*args: P.args, **kwargs: P.kwargs) -> tuple[BBox, bool] | None:
        place = find(*args, **kwargs)
        if place is not None:
            found.append(place[0])
        return place

    return watched


@pytest.fixture
def usual(monkeypatch: pytest.MonkeyPatch) -> list[BBox]:
    """Every place that was the best of the usual ones, before a better is looked for."""
    found: list[BBox] = []

    monkeypatch.setattr(balloons, "_best_place", _watched(_best_place, found))
    return found


class TestAPlaceClearOfEverybody:
    def test_is_taken_when_the_usual_ones_cover_somebody(self, usual: list[BBox]):
        body = _box(0.0, 0.0, 400.0, 400.0)
        # A gap 60 units high, between two insets and between two places of the ring.
        insets = (BBox(400.0, 0.0, 200.0, 60.0), BBox(400.0, 120.0, 200.0, 280.0))
        (balloon,) = _place({"a": _speaker(body)}, exclusions=insets)
        assert _share(usual[0], body) == pytest.approx(1.0)
        assert _share(balloon.box, body) < CLEAR_SHARE

    def test_leaves_a_usual_place_that_is_clear_alone(self, usual: list[BBox]):
        body = _box(260.0, 200.0, 340.0, 400.0)
        (balloon,) = _place({"a": _speaker(body)})
        assert balloon.box == usual[0]

    def test_mirrors_when_the_panel_is_read_right_to_left(self):
        body = _box(180.0, 0.0, 420.0, 400.0)
        (left,) = _place({"a": _speaker(body)})
        (right,) = _place({"a": _speaker(body)}, direction=Direction.RTL)
        assert left.box.x == pytest.approx(PANEL.right - right.box.right)
        assert left.box.y == pytest.approx(right.box.y)


class TestWithNoPlaceClear:
    #: Somebody else on the right, and the speaker's own body everywhere left of them.
    OWN = _box(0.0, 0.0, 400.0, 400.0)
    OTHER = _box(400.0, 0.0, 600.0, 400.0)

    def test_no_more_of_anybody_is_covered(self, usual: list[BBox]):
        elsewhere = Circle(590.0, 390.0, 8.0)
        cast = {"a": _speaker(self.OWN), "b": _speaker(self.OTHER, elsewhere)}
        (balloon,) = _place(cast)
        for body in (self.OWN, self.OTHER):
            assert _share(balloon.box, body) <= _share(usual[0], body) + 1e-6

    def test_the_place_is_as_near_or_nearer(self, usual: list[BBox]):
        """Everywhere covers the speaker as much, so what is left to win is the distance."""
        body = _box(0.0, 0.0, 600.0, 400.0)
        (balloon,) = _place({"a": _speaker(body)})
        mouth = _speaker(body).mouth
        assert balloon.box.centre.distance_to(mouth) <= usual[0].centre.distance_to(mouth)


class TestHowFarItLooks:
    def test_no_farther_than_the_ring_goes(self):
        """The clear place across the panel would need a tail the length of it."""
        face = Circle(80.0, 100.0, 40.0)
        body = _box(0.0, 0.0, 440.0, 400.0)
        insets = (BBox(440.0, 0.0, 160.0, 60.0), BBox(440.0, 330.0, 160.0, 70.0))
        (balloon,) = _place({"a": _speaker(body, face)}, exclusions=insets)
        box = balloon.box
        ring = RING_RADII[-1] * (face.r + math.hypot(box.width, box.height) / 2)
        assert box.centre.distance_to(Point(face.cx, face.cy)) <= ring + 1e-6

    def test_a_tail_keeps_the_room_it_needs(self):
        """Against the face is the nearest place, and leaves nothing of the tail to see."""
        body = _box(0.0, 0.0, 600.0, 400.0)
        (balloon,) = _place({"a": _speaker(body)})
        tail = balloon.tail.start.distance_to(balloon.tail.end)
        assert tail >= 0.95 * TAIL_ROOM * TYPE

    def test_the_words_of_the_line_before_are_not_struck_out(self):
        body = _box(0.0, 0.0, 420.0, 400.0)
        first, second = _place({"a": _speaker(body)}, _line("One moment."), _line("I am coming."))
        assert not _segment_hits_box(second.tail.start, second.tail.end, first.box)
        assert first.box.overlap_area(second.box) == 0


def _none_better(*_: object, **__: object) -> None:
    """A second look that finds nothing."""


class TestATailThroughWords:
    """A usual place whose tail strikes out the line before is no better than one on somebody."""

    #: To the right of the speaker, so that their lines go one under the other.
    INSET = BBox(400.0, 0.0, 200.0, 400.0)

    def _two(self, body: tuple[Point, ...] = ()) -> tuple[PlacedBalloon, ...]:
        first, second = _line("One moment."), _line("I am coming.")
        return _place({"a": _speaker(body)}, first, second, exclusions=(self.INSET,))

    def _struck(self, two: tuple[PlacedBalloon, ...]) -> bool:
        first, second = two
        return _segment_hits_box(second.tail.start, second.tail.end, first.box)

    def test_has_the_balloon_moved(self, monkeypatch: pytest.MonkeyPatch):
        assert not self._struck(self._two())
        monkeypatch.setattr(balloons, "_better_place", _none_better)
        assert self._struck(self._two())

    def test_even_onto_the_speaker(self):
        everywhere = _box(0.0, 0.0, 600.0, 400.0)
        assert not self._struck(self._two(everywhere))


class TestThePlacesLookedAt:
    SIZE = (100.0, 40.0)

    def test_run_from_edge_to_edge(self):
        places = list(_look_positions(self.SIZE, PANEL, [], 8.0, Direction.LTR))
        assert (places[0].x, places[0].y) == (0.0, 0.0)
        assert (places[-1].right, places[-1].bottom) == (PANEL.right, PANEL.bottom)

    def test_include_those_beside_and_under_what_is_placed(self):
        """A gap a little larger than the box is found, wherever the grid's steps fall."""
        other = BBox(151.0, 83.0, 90.0, 37.0)
        places = list(_look_positions(self.SIZE, PANEL, [other], 8.0, Direction.LTR))
        lefts, tops = {place.x for place in places}, {place.y for place in places}
        assert {other.right + 8.0, other.x - 8.0 - 100.0} <= lefts
        assert {other.bottom + 8.0, other.y - 8.0 - 40.0} <= tops

    def test_are_no_more_for_a_panel_that_says_a_lot(self):
        """Against the last few boxes only: the work must not grow with all of them."""
        many = [BBox(float(across), 83.0, 9.0, 37.0) for across in range(0, 600, 10)]
        some, all_of_them = (
            list(_look_positions(self.SIZE, PANEL, placed, 8.0)) for placed in (many[-6:], many)
        )
        assert some == all_of_them

    def test_are_mirrored_read_right_to_left(self):
        other = BBox(151.0, 83.0, 90.0, 37.0)
        mirrored = BBox(PANEL.right - other.right, other.y, other.width, other.height)
        ltr = _look_positions(self.SIZE, PANEL, [other], 8.0, Direction.LTR)
        rtl = _look_positions(self.SIZE, PANEL, [mirrored], 8.0, Direction.RTL)
        for one, two in zip(ltr, rtl, strict=True):
            assert one.x == pytest.approx(PANEL.right - two.right)
            assert one.y == two.y

    def test_a_box_larger_than_the_panel_has_none(self):
        assert not list(_look_positions((700.0, 40.0), PANEL, [], 8.0, Direction.LTR))
