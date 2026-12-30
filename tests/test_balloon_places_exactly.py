"""The arithmetic of where a balloon may go, to the unit (#458, #387).

The goldens and the generated panels hold what a reader sees. What decides it is a dozen small
functions, each asked thousands of times for a panel, whose answer at an edge -- a box that
touches, a panel read right to left, a frame that does not start at zero -- seldom shows in a
picture. They are asked here one at a time.
"""

import math
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any, cast

import pytest
from shapely.geometry import box

import scenet
from scenet.errors import BalloonPlacementError
from scenet.geom import BBox, Circle, Point
from scenet.ir import BalloonKind, Direction, PlacementZone, SayEvent, Side
from scenet.solve import balloons
from scenet.solve.balloons import (
    CLEAR_SHARE,
    RING_RADII,
    W_CUT,
    W_PACKED,
    W_STRUCK,
    W_TAIL_FACE,
    TailRoute,
    _best_place,
    _better_place,
    _caption_place,
    _curve_hits,
    _Down,
    _edge_point,
    _Fit,
    _fit_in,
    _Frame,
    _gap_between,
    _hits_box,
    _is_legal,
    _Lettering,
    _Limits,
    _Look,
    _look_positions,
    _overhang_cost,
    _packing_cost,
    _Place,
    _place_balloon,
    _Reads,
    _score_caption,
    _segment_hits_box,
    _Set,
    _set_where_it_fits,
    _shares_over,
    _spread_positions,
    _tail_shapes,
    _unstruck,
    _within_frame,
)
from scenet.solve.choice import QUANTUM
from scenet.solve.speakers import Bystanders, Speaker
from scenet.solve.text import Shapes, Typeface, lettered

PANEL = BBox(0.0, 0.0, 600.0, 400.0)
#: One that starts nowhere near zero, as a panel of a page does.
ELSEWHERE = BBox(700.0, 300.0, 600.0, 400.0)


def _positions(name: str, size: tuple[float, float], direction: Direction) -> list[BBox]:
    if name == "spread":
        return _spread_positions(size, ELSEWHERE, direction)
    return list(_look_positions(size, ELSEWHERE, [], [], direction))


@pytest.mark.parametrize("name", ["spread", "look"])
class TestPlacesAllOverAPanel:
    @pytest.mark.parametrize("spare", [0.0, 0.5])
    @pytest.mark.parametrize("across", [True, False], ids=["as wide", "as high"])
    def test_a_box_that_just_fits_has_some(self, name: str, spare: float, across: bool):
        size = (600.0 - spare, 40.0) if across else (100.0, 400.0 - spare)
        places = _positions(name, size, Direction.LTR)
        assert places
        assert all(ELSEWHERE.contains(place) for place in places)

    def test_right_to_left_they_are_the_mirror_image(self, name: str):
        size = (100.0, 40.0)
        left, right = (_positions(name, size, way) for way in (Direction.LTR, Direction.RTL))
        assert left[0].x == 700.0
        assert right[0].right == 1300.0
        mirrored = [700.0 + 1300.0 - place.right for place in left]
        assert [place.x for place in right] == pytest.approx(mirrored)
        assert [place.y for place in right] == [place.y for place in left]


class TestALineOfSight:
    TARGET = BBox(60.0, 0.0, 10.0, 10.0)

    def test_that_passes_beside_a_box_does_not_meet_it(self):
        """It is over the box, then level with it, and never both at once."""
        assert not _segment_hits_box(Point(0.0, 0.0), Point(100.0, 100.0), self.TARGET)

    def test_is_tried_at_its_twelfths(self):
        narrow = BBox(9.9, -1.0, 0.2, 2.0)
        assert _segment_hits_box(Point(0.0, 0.0), Point(120.0, 0.0), narrow)


def _tip(side: Side, gap: float) -> tuple[Point, ...]:
    """A thin tail this far from a box ten across, on one side of it.

    No side of it has the whole box beyond: only the box's own side is between them.
    """
    return {
        Side.TOP: (Point(5.0, -gap), Point(4.0, -30.0), Point(6.0, -31.0)),
        Side.BOTTOM: (Point(5.0, 10.0 + gap), Point(4.0, 40.0), Point(6.0, 41.0)),
        Side.LEFT: (Point(-gap, 5.0), Point(-30.0, 4.0), Point(-31.0, 6.0)),
        Side.RIGHT: (Point(10.0 + gap, 5.0), Point(40.0, 4.0), Point(41.0, 6.0)),
    }[side]


class TestATailAndABox:
    BOX = BBox(0.0, 0.0, 10.0, 10.0)

    @pytest.mark.parametrize("side", list(Side))
    @pytest.mark.parametrize(("gap", "over"), [(1.0, False), (0.0, False), (-1.0, True)])
    def test_a_thin_tip(self, side: Side, gap: float, over: bool):
        """Short of the box, touching it, and over it."""
        assert _hits_box(_tip(side, gap), self.BOX) is over

    @pytest.mark.parametrize("first", [0, 1, 2])
    @pytest.mark.parametrize("backwards", [False, True])
    @pytest.mark.parametrize(("away", "over"), [(1.0, False), (0.0, False), (-1.0, True)])
    def test_a_side_across_a_corner(self, first: int, backwards: bool, away: float, over: bool):
        """Whichever corner it is written from, and whichever way round."""
        corners = [Point(20.0 + away, 0.0), Point(0.0, 20.0 + away), Point(30.0, 30.0)]
        turned = corners[first:] + corners[:first]
        shape = tuple(reversed(turned) if backwards else turned)
        assert _hits_box(shape, self.BOX) is over
        # Two corners in one, wherever they are, take no side away.
        for index, corner in enumerate(shape):
            assert _hits_box((*shape[:index], corner, *shape[index:]), self.BOX) is over


class TestACurve:
    @pytest.mark.parametrize("sixteenth", [1, 8, 15])
    def test_is_followed_a_sixteenth_at_a_time(self, sixteenth: int):
        """Each step is on the curve, and what is drawn between two of them is a straight line."""
        start, control, end = Point(0.0, 0.0), Point(100.0, 400.0), Point(200.0, 0.0)
        along = sixteenth / 16
        on_it = Circle(200.0 * along, 2 * (1 - along) * along * 400.0, 0.01)
        assert _curve_hits(start, control, end, [on_it])


class TestDistancesAndShares:
    def test_boxes_level_with_each_other_are_apart_by_one_side_alone(self):
        one = BBox(0.0, 0.0, 20.0, 20.0)
        assert _gap_between(one, BBox(23.0, 5.0, 20.0, 20.0)) == 3.0
        assert _gap_between(one, BBox(5.0, 24.0, 20.0, 20.0)) == 4.0
        assert _gap_between(one, BBox(5.0, 5.0, 20.0, 20.0)) == 0.0

    def test_a_box_of_under_two_units_has_its_whole_share(self):
        assert _shares_over([BBox(0.0, 0.0, 1.0, 1.5)], [box(0, 0, 10, 10)]) == [1.0]


class TestTheFrame:
    def test_a_tail_to_a_mouth_inside_ends_at_the_mouth(self):
        mouth = Point(900.0, 500.0)
        assert _within_frame(Point(800.0, 400.0), mouth, _Frame(ELSEWHERE)) == mouth

    @pytest.mark.parametrize("size", [1.0, 0.001], ids=["units", "thousandths"])
    @pytest.mark.parametrize("over", [Side.TOP, Side.BOTTOM, Side.LEFT, Side.RIGHT])
    def test_a_bend_is_held_at_every_side(self, over: Side, size: float):
        """A tail 100 from a side and along it: the curve comes half as near as it bends."""

        def at(x: float, y: float) -> Point:
            return Point((700.0 + x) * size, (300.0 + y) * size)

        frame = _Frame(BBox(700.0 * size, 300.0 * size, 600.0 * size, 400.0 * size))
        for bend, inside in ((195.0, True), (205.0, False)):
            start, control, end = {
                Side.TOP: (at(100, 100), at(300, 100 - bend), at(500, 100)),
                Side.BOTTOM: (at(100, 300), at(300, 300 + bend), at(500, 300)),
                Side.LEFT: (at(100, 100), at(100 - bend, 200), at(100, 300)),
                Side.RIGHT: (at(500, 100), at(500 + bend, 200), at(500, 300)),
            }[over]
            assert frame.holds(start, control, end, 0.0) is inside
            # Ten wide on either side where it starts, two and a half where it bends most.
            assert not frame.holds(start, control, end, 20.0 * size)

    def test_a_tail_that_ends_on_the_edge_is_inside(self):
        """The curve would leave past its end, where there is no more of it."""
        start, control, end = Point(100.0, 10.0), Point(300.0, 0.9), Point(500.0, 0.0)
        assert _Frame(PANEL).holds(start, control, end, 0.0)

    @pytest.mark.parametrize(
        ("side", "met"),
        [
            (Side.TOP, (300.0, 50.0)),
            (Side.BOTTOM, (300.0, 400.0)),
            (Side.LEFT, (0.0, 200.0)),
            (Side.RIGHT, (600.0, 200.0)),
        ],
    )
    def test_a_tail_to_a_slanted_side_goes_straight_out(self, side: Side, met: tuple[float, float]):
        slanted = _Frame(PANEL, ((0.0, 0.0), (600.0, 100.0), (600.0, 400.0), (0.0, 400.0)))
        point = _edge_point(BBox(250.0, 180.0, 100.0, 40.0), side, slanted)
        assert (point.x, point.y) == pytest.approx(met)


#: A box already placed, and the size of the one a place is looked for.
PLACED = BBox(200.0, 100.0, 100.0, 50.0)
SIZE = (40.0, 20.0)
GAP = 8.0


def _scene(**given: Any) -> Any:
    """As much of a panel as a place is judged by."""
    speaker = Speaker(Circle(300.0, 350.0, 20.0), Point(300.0, 355.0))
    known = {
        "speakers": {"a": speaker},
        "hulls": {},
        "bystanders": Bystanders(),
        "panel": PANEL,
        "frame": _Frame(PANEL),
        "masses": [],
        "marks": [],
    }
    return cast("Any", SimpleNamespace(**(known | given)))


def _look(
    *,
    score: Callable[[BBox], float] = lambda _: 1.0,
    limits: _Limits | None = None,
    scene: Any = None,
    down: _Down | None = None,
    **given: Any,
) -> _Look:
    if down is None:
        down = _Down()
        down.add(PLACED, PLACED)

    def no_tail(_: BBox) -> list[tuple[Point, ...]]:
        return []

    def long_enough(_: BBox) -> TailRoute:
        return TailRoute(start=Point(0.0, 0.0), end=Point(0.0, 500.0))

    known: dict[str, Any] = {
        "own": [],
        "others": [],
        "speaker": Speaker(Circle(300.0, 350.0, 20.0), Point(300.0, 355.0)),
        "foreign": [],
        "tail": no_tail,
        "tail_from": long_enough,
        "em": 20.0,
        "gap": GAP,
        "usual": _Place(BBox(0.0, 0.0, *SIZE), True, 0.0),
        "covers": (0.0, 0.0),
        "room": PANEL,
        "reach": 1000.0,
    }
    return _Look(
        scene=scene or _scene(),
        score=score,
        down=down,
        limits=limits or _Limits(),
        **(known | given),
    )


def _beside(side: Side, gap: float) -> BBox:
    """A place this far from the one already down, on one side of it."""
    x, y = {
        Side.LEFT: (PLACED.x - gap - SIZE[0], 120.0),
        Side.RIGHT: (PLACED.right + gap, 120.0),
        Side.TOP: (220.0, PLACED.y - gap - SIZE[1]),
        Side.BOTTOM: (220.0, PLACED.bottom + gap),
    }[side]
    return BBox(x, y, *SIZE)


ONE_LINE = """\
panel: {size: [900, 600]}
cast: {ann: {reference: alice, at: center}}
script:
  - say: {by: ann, text: "There is nobody here at all, and nobody was."}
"""


class TestAFreePlace:
    @pytest.mark.parametrize("side", list(Side))
    @pytest.mark.parametrize(("gap", "clear"), [(GAP, True), (GAP - 0.01, False)])
    def test_is_the_gap_away_and_no_nearer(self, side: Side, gap: float, clear: bool):
        look, place = _look(), _beside(side, gap)
        assert look._is_clear(place) is clear
        # Straight over it is read before it, and never free.
        assert look.is_free(place) is (clear and side is not Side.TOP)

    def test_may_be_as_far_as_the_reach_and_no_farther(self):
        # Its centre is 130 above that of the face.
        place = BBox(280.0, 210.0, *SIZE)
        assert _look(reach=130.0).is_free(place)
        assert not _look(reach=129.9).is_free(place)

    def test_is_off_an_inset_and_a_bystanders_face(self):
        place = BBox(400.0, 250.0, *SIZE)
        assert _look().is_free(place)
        inset = _Limits(blocked=(BBox(420.0, 260.0, 100.0, 100.0),))
        assert not _look(limits=inset).is_free(place)
        passer_by = _scene(bystanders=Bystanders(faces=(Circle(420.0, 260.0, 15.0),)))
        assert not _look(scene=passer_by).is_free(place)

    def test_is_priced_once(self):
        asked: list[BBox] = []

        def score(candidate: BBox) -> float:
            asked.append(candidate)
            return 1.0

        look, place = _look(score=score), BBox(400.0, 250.0, *SIZE)
        assert look.cost(place) == look.cost(place)
        assert asked == [place]

    def test_is_looked_for_as_far_as_the_usual_places_go(self, monkeypatch: pytest.MonkeyPatch):
        looks: list[_Look] = []

        def looking(**given: Any) -> _Look:
            looks.append(_Look(**given))
            return looks[-1]

        monkeypatch.setattr(balloons, "_Look", looking)
        core = scenet.compile_panel(ONE_LINE).core
        (balloon,), (look,) = core.balloons, looks
        half = math.hypot(balloon.box.width, balloon.box.height) / 2
        ring = RING_RADII[-1] * (look.speaker.face.r + half)
        # The box is written to a few decimals.
        assert look.reach == pytest.approx(ring, abs=0.01)


class TestWhomAPlaceCovers:
    #: Ten boxes' width of somebody, from 400 across.
    BODY = box(400, 200, 800, 300)

    def _sorted(self, x: float, **given: Any) -> tuple[int, int]:
        off, no_worse = _look(**given).sorted_out([BBox(x, 220.0, *SIZE)])
        return len(off), len(no_worse)

    @pytest.mark.parametrize("who", ["own", "others"])
    def test_covering_as_much_is_no_worse_and_more_is(self, who: str):
        # A quarter and a half of a box 40 wide.
        for held, x, expected in ((0.25, 370.0, 1), (0.25, 380.0, 0), (0.5, 380.0, 1)):
            covers = (held, 0.0) if who == "own" else (0.0, held)
            assert self._sorted(x, covers=covers, **{who: [self.BODY]}) == (0, expected)

    def test_a_rounding_more_is_not_more(self):
        share = 0.25 - QUANTUM
        assert self._sorted(370.0, covers=(share, 0.0), own=[self.BODY]) == (0, 1)
        assert self._sorted(370.0, covers=(0.0, share), others=[self.BODY]) == (0, 1)

    def test_the_least_share_that_counts_does(self):
        # One of the hundred its box is wide, and a little less.
        for x, expected in ((301.0, (0, 1)), (300.9, (1, 0))):
            place = BBox(x, 220.0, 100.0, 10.0)
            off, no_worse = _look(own=[self.BODY], covers=(1.0, 0.0)).sorted_out([place])
            assert (len(off), len(no_worse)) == expected
        assert _shares_over([BBox(301.0, 220.0, 100.0, 10.0)], [self.BODY]) == [CLEAR_SHARE]


class TestOfTwoPlacesAsGood:
    """A step to either side of the best is as good: the one read first is taken."""

    START = _Place(BBox(280.0, 190.0, *SIZE), True, 0.0)

    @pytest.mark.parametrize("direction", list(Direction))
    def test_the_one_on_the_side_reading_starts_from(self, direction: Direction):
        look = _look(
            score=lambda place: 1000.0 - abs(place.x - 280.0),
            limits=_Limits(direction=direction),
            down=_Down(),
        )
        found = look.nearby(self.START, more=0.0, off_everybody=True).box
        assert (found.x > 280.0) is (direction is Direction.RTL)
        assert found.x != 280.0

    def test_the_upper(self):
        look = _look(score=lambda place: 1000.0 - abs(place.y - 190.0), down=_Down())
        assert look.nearby(self.START, more=0.0, off_everybody=True).box.y < 190.0


class TestABoxWithNobodyToStayNear:
    def test_keeps_its_spikes_off_anothers(self):
        """The corner it would have is free of words, and another burst reaches into it."""
        limits = _Limits(overhang=(20.0, 20.0))

        def place(down: _Down) -> _Place:
            found = _caption_place(
                _scene(),
                _Fit(),
                (100.0, 50.0),
                prefer=PlacementZone.TOP_LEFT,
                down=down,
                limits=limits,
                tail=None,
            )
            assert found is not None
            return found

        alone = place(_Down())
        # Nothing is added for a burst that meets none.
        assert alone.cost == _score_caption(
            alone.box,
            actors=_scene().speakers,
            hulls={},
            panel=PANEL,
            prefer=PlacementZone.TOP_LEFT,
            placed=[],
            masses=[],
            limits=limits,
        )
        # What is drawn there is another's spikes, and its words are off in the corner.
        reached = _Down()
        reached.add(
            BBox(0.0, 0.0, 0.0, 0.0), BBox(alone.box.x - 20.0, alone.box.y - 20.0, 9.0, 9.0)
        )
        moved = place(reached).box
        assert moved != alone.box
        assert not reached.meets(limits.drawn(moved))


def _thinking(where: str) -> str:
    return f"""\
panel: {{size: [900, 600]}}
cast: {{ann: {{reference: alice, at: center}}}}
script:
  - say: {{by: {where}, kind: thought, text: "Is anybody there?"}}
  - caption: {{text: "Nobody was."}}
"""


OFF_PANEL = _thinking("zoe, off_panel: left")


@pytest.mark.parametrize("source", [_thinking("ann"), OFF_PANEL], ids=["in the panel", "off it"])
class TestATailTried:
    def test_is_the_one_drawn(self, source: str, monkeypatch: pytest.MonkeyPatch):
        """In its own kind and type size, which say how wide a tail is and what it is made of."""
        routed: list[float] = []
        tried: list[tuple[BalloonKind, float]] = []
        route_tail, tail_shapes = balloons.route_tail, balloons._tail_shapes

        def routing(*args: Any, **named: Any) -> TailRoute:
            routed.append(named.get("em", 0.0))
            return route_tail(*args, **named)

        def shaping(*args: Any, **named: Any) -> Any:
            tried.append((named["kind"], named["em"]))
            return tail_shapes(*args, **named)

        monkeypatch.setattr(balloons, "route_tail", routing)
        monkeypatch.setattr(balloons, "_tail_shapes", shaping)
        core = scenet.compile_panel(source).core
        size = core.balloons[0].font_size
        assert routed == pytest.approx([size] * len(routed))
        assert {kind for kind, _ in tried} == {BalloonKind.THOUGHT}
        assert [em for _, em in tried] == pytest.approx([size] * len(tried))


SAID = SayEvent(by="a", text="Who is it?")


def _placed(scene: Any, at: _Set | None = None) -> _Set:
    """One line of `a`, placed as packed lettering is: no better place is looked for."""
    return _place_balloon(
        scene,
        _Fit(everywhere=True, packed=True),
        SAID,
        identifier="b0",
        order=0,
        down=_Down(),
        lettering=_Lettering.of(SAID, 20.0),
        at=at,
    )[1]


def _full_scene(**given: Any) -> Any:
    return _scene(limits=_Limits(), shapes=Shapes(Typeface()), **given)


class TestOneBalloon:
    def test_has_its_tail_bent_inside_the_panel(self, monkeypatch: pytest.MonkeyPatch):
        framed: list[Any] = []
        route_tail = balloons.route_tail

        def routing(*args: Any, **named: Any) -> TailRoute:
            framed.append(named.get("frame"))
            return route_tail(*args, **named)

        monkeypatch.setattr(balloons, "route_tail", routing)
        scene = _full_scene()
        _placed(scene)
        assert framed
        assert all(frame is scene.frame for frame in framed)

    def test_pays_for_a_tail_over_a_face_on_top_of_the_rest(self, monkeypatch: pytest.MonkeyPatch):
        """So of two such places, the better is still the better."""
        scores: list[Callable[[BBox], float]] = []

        def keeping(_scene: Any, _fit: Any, _usual: Any, score: Any, **_: Any) -> _Place:
            scores.append(score)
            return _Place(BBox(200.0, 100.0, *SIZE), True, 0.0)

        def crossing(crosses: bool) -> None:
            def asked(*_: object) -> bool:
                return crosses

            monkeypatch.setattr(balloons, "segment_intersects_circle", asked)

        monkeypatch.setattr(balloons, "_best_place", keeping)
        monkeypatch.setattr(balloons, "route_tail", _straight)
        away = Speaker(Circle(550.0, 350.0, 20.0), Point(550.0, 355.0))
        scene = _full_scene(speakers={**_scene().speakers, "b": away})
        _placed(scene)
        (score,) = scores
        place = BBox(200.0, 100.0, *SIZE)
        crossing(False)
        free = score(place)
        crossing(True)
        assert free > 0
        assert score(place) == pytest.approx(free + W_TAIL_FACE)

    def test_moved_to_another_place_is_judged_there(self):
        """It read well where it was; where it goes, somebody's words are struck out."""
        block = next(Shapes(Typeface()).of(lettered((SAID,), 0), 20.0))
        moved = _Place(BBox(200.0, 100.0, *SIZE), False, 0.0)
        found = _placed(_full_scene(), _Set(block, moved, rebroken=False, reads=_Reads.WELL))
        assert found.reads is _Reads.STRUCK


def _straight(place: BBox, aim: Point, *_: object, **__: object) -> TailRoute:
    return TailRoute(start=place.centre, end=aim)


def test_of_two_shapes_that_read_as_well_the_better_shape_is_kept():
    text = lettered((SAID,), 0)
    shapes = Shapes(Typeface())
    first, *others = shapes.of(text, 20.0)
    assert others

    def find(_: Any) -> _Place:
        return _Place(BBox(200.0, 100.0, *SIZE), False, 0.0)

    found = _set_where_it_fits(text, 20.0, shapes, _Fit(breaks=True), find, judge=_unstruck)
    assert found is not None
    assert (found.block, found.rebroken, found.reads) == (first, False, _Reads.STRUCK)


class TestTheSizeOfThePanel:
    """Type is set smaller where words have no room, or are drawn over, and for no less."""

    @pytest.mark.parametrize(
        ("at_its_own", "scale"),
        [(_Reads.UNPOINTED, 1.0), (_Reads.STRUCK, 0.9), (None, 0.9)],
        ids=["a tail too short to see", "words struck out", "no room"],
    )
    def test_is_kept_but_for_the_words(
        self, at_its_own: _Reads | None, scale: float, monkeypatch: pytest.MonkeyPatch
    ):
        """Smaller, all of it would read well."""
        tried: list[float] = []

        def laying_out(
            _scene: Any, fit: _Fit, *, better_than: _Reads | None, **_: Any
        ) -> tuple[Any, _Reads] | None:
            tried.append(fit.scale)
            if fit.scale != 1.0:
                return fit.scale, _Reads.WELL
            if at_its_own is None:
                raise BalloonPlacementError("no room")
            return None if better_than is not None else (fit.scale, at_its_own)

        monkeypatch.setattr(balloons, "_lay_out", laying_out)
        assert _fit_in(_scene(), size=20.0, caption_size=18.0, may_shrink=True) == scale
        assert min(tried) == scale


def test_lettering_meets_over_any_area_at_all():
    """Half a square unit is enough, of a burst over a burst or of either over a box."""
    down = _Down()
    down.add(BBox(100.0, 100.0, 50.0, 50.0), BBox(90.0, 90.0, 70.0, 70.0))
    onto_the_box = BBox(50.0, 50.0, 51.0, 50.5)
    onto_the_burst = BBox(50.0, 50.0, 41.0, 40.5)
    clear = BBox(0.0, 0.0, 10.0, 10.0)
    assert down.meets(onto_the_burst)
    assert not down.meets(clear)
    assert down.struck_by(clear, onto_the_box)
    assert down.struck_by(onto_the_burst, clear)
    assert not down.struck_by(clear, onto_the_burst)


def test_boxes_that_overlap_at_all_are_not_both_placed():
    there = BBox(100.0, 100.0, 50.0, 50.0)
    assert not _is_legal(BBox(50.0, 100.0, 50.01, 50.0), {}, PANEL, [there])
    assert _is_legal(BBox(50.0, 100.0, 50.0, 50.0), {}, PANEL, [there])


@pytest.mark.parametrize("bend", [0.1, 40.0], ids=["barely", "well"])
def test_a_tail_bent_the_other_way_is_the_mirror_image(bend: float):
    """What it is drawn over goes round the outside of the bend, whichever side that is."""

    def drawn(side: float) -> list[set[tuple[float, float]]]:
        route = TailRoute(
            Point(100.0, 300.0), Point(300.0, 300.0), control=Point(200.0, 300.0 + side * bend)
        )
        shapes = _tail_shapes(PLACED, route, kind=BalloonKind.SPEECH, em=20.0)
        return [
            {(round(at.x, 6), round(side * (at.y - 300.0), 6)) for at in shape} for shape in shapes
        ]

    assert drawn(1.0) == drawn(-1.0)


class TestTheSpikesOfAShout:
    """Nothing where they break no hard rule, and more than all the rest where they do."""

    @staticmethod
    def _cost(candidate: BBox, overhang: tuple[float, float], *faces: Circle) -> float:
        return _overhang_cost(
            candidate,
            {},
            PANEL,
            [],
            _Limits(overhang=overhang),
            bystanders=Bystanders(faces=faces),
        )

    @pytest.mark.parametrize("overhang", [(1.0, 0.0), (0.0, 1.0)], ids=["across", "down"])
    def test_cut_by_the_edge(self, overhang: tuple[float, float]):
        assert self._cost(BBox(0.0, 0.0, *SIZE), overhang) == W_CUT
        assert self._cost(BBox(50.0, 50.0, *SIZE), overhang) == 0.0

    def test_over_a_bystanders_face(self):
        beside = BBox(100.0, 100.0, *SIZE)
        face = Circle(beside.right + 15.0, beside.centre.y, 10.0)
        assert self._cost(beside, (10.0, 0.0), face) == W_CUT
        assert self._cost(beside, (4.0, 0.0), face) == 0.0


@pytest.mark.parametrize(
    ("x", "y", "touched"), [(950.0, 480.0, 0.0), (701.0, 480.0, 0.75), (950.0, 303.0, 0.25)]
)
def test_a_frame_away_from_zero_has_its_sides_where_they_are(x: float, y: float, touched: float):
    assert _Frame(ELSEWHERE).sides_touched(BBox(x, y, *SIZE), 4.0) == touched


class TestAFrameWithAHollow:
    """No panel has one today. The nearest side is still the one a tail ends on."""

    #: The panel with its right half cut out but for a strip at the far right.
    FRAME = _Frame(
        PANEL,
        [
            (0.0, 0.0),
            (300.0, 0.0),
            (300.0, 350.0),
            (500.0, 350.0),
            (500.0, 0.0),
            (600.0, 0.0),
            (600.0, 400.0),
            (0.0, 400.0),
        ],
    )

    def test_a_line_to_the_side(self):
        met = _edge_point(BBox(100.0, 90.0, 40.0, 20.0), Side.RIGHT, self.FRAME)
        assert met == Point(300.0, 100.0)

    def test_a_line_to_a_mouth_outside(self):
        met = _within_frame(Point(100.0, 100.0), Point(700.0, 100.0), self.FRAME)
        assert met == Point(300.0, 100.0)


class TestAPlaceAnywhereInThePanel:
    """Where none of the usual places is free, one is looked for all over the panel."""

    USUAL = BBox(-500.0, 0.0, *SIZE)

    def _found(self, down: _Down, direction: Direction = Direction.LTR) -> _Place:
        found = _best_place(
            _scene(),
            _Fit(everywhere=True),
            [self.USUAL],
            lambda place: 2.0 if PANEL.contains(place) else math.inf,
            down=down,
            limits=_Limits(direction=direction),
            tail=None,
        )
        assert found is not None
        return found

    @pytest.mark.parametrize("direction", list(Direction))
    def test_is_tried_from_the_side_reading_starts(self, direction: Direction):
        place = self._found(_Down(), direction)
        assert (place.clear, place.cost) == (True, 2.0)
        edge = 0.0 if direction is Direction.LTR else 600.0 - SIZE[0]
        assert place.box.x == edge

    def test_has_no_tail_tried_where_it_may_not_be(self):
        tried: list[BBox] = []

        def tail(place: BBox) -> list[tuple[Point, ...]]:
            tried.append(place)
            return []

        _best_place(
            _scene(limits=_Limits()),
            _Fit(everywhere=True, packed=True),
            [self.USUAL],
            lambda place: 2.0 if PANEL.contains(place) else math.inf,
            down=_Down(),
            limits=_Limits(),
            tail=tail,
        )
        assert tried
        assert self.USUAL not in tried

    def test_costs_more_where_words_are_struck_out(self):
        """Every place is: a burst fills the panel."""
        down = _Down()
        down.add(BBox(0.0, 0.0, 0.0, 0.0), PANEL)
        place = self._found(down)
        assert (place.clear, place.cost) == (False, 2.0 + W_STRUCK)


def _whole(place: BBox) -> Any:
    return box(place.x, place.y, place.right, place.bottom)


class TestABetterPlace:
    """Looked for where something is wrong with the usual one, above the speaker's head."""

    USUAL = BBox(250.0, 200.0, *SIZE)

    def _found(
        self,
        *,
        clear: bool = True,
        score: Callable[[BBox], float] = lambda _: 1.0,
        length: Callable[[BBox], float] = lambda _: 500.0,
        hulls: dict[str, Any] | None = None,
        down: _Down | None = None,
        options: int = 0,
    ) -> _Place:
        def tail(_: BBox) -> list[tuple[Point, ...]]:
            return []

        def tail_from(place: BBox) -> TailRoute:
            return TailRoute(start=Point(0.0, 0.0), end=Point(0.0, length(place)))

        return _better_place(
            _scene(hulls=hulls or {}),
            "a",
            _Place(self.USUAL, clear, 1.0),
            score,
            down=down or _Down(),
            limits=_Limits(),
            tail=tail,
            tail_from=tail_from,
            em=20.0,
            options=options,
        )

    def test_is_not_looked_for_where_nothing_is(self):
        found = self._found(score=lambda place: 1.0 if place == self.USUAL else 0.0)
        assert found.box == self.USUAL

    def test_leaves_the_tail_room_to_be_seen(self):
        """Nobody is covered and no word struck out: it is the tail alone."""
        found = self._found(
            score=lambda place: 9.0 if place == self.USUAL else 1.0,
            length=lambda place: 0.0 if place == self.USUAL else 500.0,
        )
        assert found.box != self.USUAL
        assert found.others == ()

    def test_keeps_two_bursts_from_meeting(self):
        """Its tail is long enough to see."""
        down = _Down()
        down.add(BBox(0.0, 0.0, 0.0, 0.0), self.USUAL)
        found = self._found(score=lambda place: 9.0 if place == self.USUAL else 1.0, down=down)
        assert found.box != self.USUAL

    @pytest.mark.parametrize(("deep", "moved"), [(16.0, True), (15.0, False)])
    def test_uncovers_the_speaker_from_the_least_share_that_counts(self, deep: float, moved: bool):
        """Half a unit across and sixteen down, of a box of forty by twenty, is that share."""
        over = _whole(BBox(self.USUAL.x, self.USUAL.y, 0.5, deep))
        assert (_shares_over([self.USUAL], [over])[0] >= CLEAR_SHARE) is moved
        assert (self._found(hulls={"a": over}).box != self.USUAL) is moved

    def test_uncovers_words_though_it_covers_the_speaker(self):
        """The speaker fills the panel, and the usual place is the cheapest but for the words."""
        found = self._found(
            clear=False,
            score=lambda place: 0.0 if place == self.USUAL else 1.0,
            hulls={"a": _whole(PANEL)},
        )
        assert (found.clear, found.box != self.USUAL) == (True, True)

    def test_a_captions_neighbour_keeps_no_more_than_the_gap(self, monkeypatch: pytest.MonkeyPatch):
        """A type size is what is kept from another speaker's balloon."""
        gaps: list[tuple[float, ...]] = []

        def looking(_size: Any, _room: Any, _boxes: Any, kept: Any, _way: Any) -> list[BBox]:
            gaps.append(tuple(kept))
            return []

        monkeypatch.setattr(balloons, "_look_positions", looking)
        for voice in (None, "a", "b"):
            down = _Down()
            down.add(BBox(0.0, 0.0, 9.0, 9.0), BBox(0.0, 0.0, 9.0, 9.0), (), voice)
            self._found(clear=False, down=down)
        assert gaps == [(GAP,), (GAP,), (20.0, GAP)]

    def test_is_better_itself_whatever_the_next_best_is(self, monkeypatch: pytest.MonkeyPatch):
        """The next best are for the lines that follow to choose from, once it is."""
        priced = iter([9.0, 0.5])

        def nearby(_look: _Look, best: _Place, **_: Any) -> _Place:
            return _Place(best.box, True, next(priced))

        monkeypatch.setattr(_Look, "nearby", nearby)
        down = _Down()
        down.add(BBox(0.0, 0.0, 0.0, 0.0), self.USUAL)
        assert self._found(options=1, down=down).box == self.USUAL


class TestPackedLettering:
    """Priced by how far a box is from where reading starts: down the panel, then across it."""

    @pytest.mark.parametrize("direction", list(Direction))
    def test_from_the_corner_reading_starts_in(self, direction: Direction):
        scene = _scene(panel=ELSEWHERE, limits=_Limits(direction=direction))

        def cost(across: float, down: float) -> float:
            x = 700.0 + across if direction is Direction.LTR else 1300.0 - across - 100.0
            return _packing_cost(BBox(x, 300.0 + down, 100.0, 40.0), scene, _Fit(packed=True))

        assert cost(0.0, 0.0) == 0.0
        assert cost(0.0, 100.0) == pytest.approx(W_PACKED * 0.25)
        assert cost(300.0, 0.0) == pytest.approx(W_PACKED * 0.3 * 0.5)

    def test_and_any_other_is_not(self):
        assert _packing_cost(BBox(500.0, 300.0, *SIZE), _scene(limits=_Limits()), _Fit()) == 0.0


def test_a_caption_set_tight_has_less_margin(monkeypatch: pytest.MonkeyPatch):
    normal = scenet.compile_panel(OFF_PANEL).core.captions[0]
    monkeypatch.setattr(balloons, "_FITS", (_Fit(tight=True),))
    tight = scenet.compile_panel(OFF_PANEL).core.captions[0]
    assert tight.font_size == normal.font_size
    assert tight.box.width < normal.box.width
    assert tight.box.height < normal.box.height
