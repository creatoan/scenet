"""A balloon that covers somebody is moved off them when there is somewhere to go (#387).

The ring round a speaker's head and the panel's corners are a sample of the places a balloon
can go. When the best of them covers a figure, `scenet.solve.balloons` looks at the places
between them, and these hold what it may choose: a place clear of everybody when there is one,
never one that covers more of anybody, no farther from the speaker than the ring goes, with room
for a tail, and where the lines after it have somewhere to go too.
"""

import math
from collections.abc import Callable
from pathlib import Path

import pytest
from shapely.geometry import Polygon

import scenet
from scenet.core_geometry import bbox_of
from scenet.geom import BBox, Circle, Point
from scenet.ir import BalloonKind, Direction, SayEvent
from scenet.solve import balloons
from scenet.solve.balloons import (
    CLEAR_SHARE,
    LOOK_AHEAD,
    RING_RADII,
    TAIL_ROOM,
    PlacedBalloon,
    _best_place,
    _Frame,
    _gap_between,
    _Laid,
    _look_positions,
    _Place,
    _segment_hits_box,
    _shares_over,
    place_script,
)
from scenet.solve.speakers import Speaker
from tests.invariants import assert_drawn_shapes_are_clear

GALLERY = Path(__file__).parent.parent / "examples" / "gallery"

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
    find: Callable[P, _Place | None], found: list[BBox]
) -> Callable[P, _Place | None]:
    """The same function, noting each place it finds."""

    def watched(*args: P.args, **kwargs: P.kwargs) -> _Place | None:
        place = find(*args, **kwargs)
        if place is not None:
            found.append(place.box)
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

    def test_is_left_alone_when_it_costs_more_than_covering_somebody(self, usual: list[BBox]):
        """A gap as high as a shout's words cuts its spikes, which is worse than a shoulder."""
        shout = SayEvent(by="a", text="Over here, quick!", kind=BalloonKind.SHOUT)
        body = _box(0.0, 0.0, 400.0, 400.0)
        (alone,) = _place({"a": _speaker(body)}, shout)
        for room, moved in ((14.0, False), (30.0, True)):
            usual.clear()
            under = 60.0 + alone.box.height + room
            insets = (
                BBox(400.0, 0.0, 200.0, 60.0),
                BBox(400.0, under, 200.0, PANEL.bottom - under),
            )
            (balloon,) = _place({"a": _speaker(body)}, shout, exclusions=insets)
            assert _share(usual[0], body) >= CLEAR_SHARE
            assert (balloon.box != usual[0]) is moved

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


def _none_better(_scene: object, _speaker: str, usual: _Place, *_: object, **__: object) -> _Place:
    """A second look that finds nothing."""
    return usual


def _alone(
    _scene: object, _fit: object, placed: tuple[_Laid, _Laid], *_: object, **__: int
) -> _Laid:
    """A balloon put at its own best place, whatever comes after it."""
    return placed[0]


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
        # Without a second look at the panel either, set another way.
        monkeypatch.setattr(balloons, "_FITS", balloons._FITS[:1])
        assert self._struck(self._two())

    def test_even_onto_the_speaker(self):
        everywhere = _box(0.0, 0.0, 600.0, 400.0)
        assert not self._struck(self._two(everywhere))


class TestTheLinesAfterIt:
    """The best place for a balloon may be the one the next line needed (#387)."""

    #: The gallery's first panel, which every page of the documentation starts from.
    PANEL = (
        "panel: {size: [1000, 800]}\n"
        "camera: {shot: medium_shot}\n"
        "cast:\n"
        "  alice: {reference: alice, pose: pointing, at: left_third}\n"
        "  bob: {reference: bob, pose: arms_crossed, at: right_third, facing: left}\n"
        "staging: [alice left_of bob, alice looking_at bob, alice ground_shared_with bob]\n"
        "script:\n"
        '  - say: {by: alice, text: "You forgot your umbrella!", prefer: top_left}\n'
        '  - say: {by: bob, text: "I know."}\n'
    )

    def _slack(self) -> float:
        """How far the second balloon is from the nearest side of the panel."""
        core = scenet.compile_panel(self.PANEL).core
        box = core.balloons[1].box
        return min(box.x, box.y, core.width - box.right, core.height - box.bottom)

    def test_are_left_a_place_of_their_own(self, monkeypatch: pytest.MonkeyPatch):
        assert self._slack() > 50
        monkeypatch.setattr(balloons, "_with_the_rest", _alone)
        assert self._slack() < 1

    def test_are_not_all_tried_in_a_panel_that_says_a_lot(self, monkeypatch: pytest.MonkeyPatch):
        """Each place tried has the rest of the script placed again, so the length is limited."""
        tried: list[int] = []

        def counted(
            _scene: object, _fit: object, placed: tuple[_Laid, _Laid], *_: object, **__: int
        ):
            tried.append(1)
            return placed[0]

        monkeypatch.setattr(balloons, "_with_the_rest", counted)
        body = _box(0.0, 0.0, 420.0, 400.0)
        lines = [_line("Yes.")] * (LOOK_AHEAD + 1)
        _place({"a": _speaker(body)}, *lines[:-1])
        assert tried
        tried.clear()
        _place({"a": _speaker(body)}, *lines)
        assert not tried

    #: Three lines by one speaker, with room for all of them as they are normally set.
    THREE = (
        "panel: {size: [900, 500]}\n"
        "lettering: {size: 30}\n"
        "camera: {shot: medium_close_up}\n"
        "cast: {alice: {reference: alice, at: center}}\n"
        "script:\n"
        '  - say: {by: alice, kind: whisper, text: "Nothing safe."}\n'
        '  - say: {by: alice, text: "Is the window last back.", prefer: top_left}\n'
        "  - say: {by: alice, kind: whisper, size: small, prefer: bottom_left, "
        'text: "Come about anymore what station safe before we somebody we safe is tomorrow."}\n'
    )

    def test_a_place_that_leaves_one_of_them_none_is_not_taken(
        self, monkeypatch: pytest.MonkeyPatch
    ):
        """The panel is set as it normally is, where it used to be called crowded."""
        assert not scenet.compile_panel(self.THREE).notes
        monkeypatch.setattr(balloons, "_with_the_rest", _alone)
        assert scenet.compile_panel(self.THREE).notes

    def test_a_balloon_is_not_left_on_somebody_to_save_a_distance(
        self, monkeypatch: pytest.MonkeyPatch
    ):
        def covering() -> int:
            core = scenet.compile_panel(GALLERY / "04-balloon-kinds.panel.yaml").core
            hulls = [Polygon(actor.hull) for actor in core.actors]
            boxes = [bbox_of(balloon.box) for balloon in core.balloons]
            return sum(share >= CLEAR_SHARE for share in _shares_over(boxes, hulls))

        with_it = covering()
        monkeypatch.setattr(balloons, "W_COVERING", 0.0)
        assert with_it < covering()


class TestRoomRoundIt:
    def test_two_speakers_are_kept_apart(self):
        """Nearer than an em, two balloons read as one."""
        core = scenet.compile_panel(
            "panel: {size: [900, 700], margin: 60}\n"
            "camera: {shot: medium_close_up}\n"
            "cast:\n"
            "  alice: {reference: alice, at: left_edge}\n"
            "  bob: {reference: bob, at: right_edge, facing: left}\n"
            "staging: [alice left_of bob]\n"
            "script:\n"
            '  - say: {by: alice, text: "Room enough?"}\n'
            '  - say: {by: bob, text: "Only just."}\n'
        ).core
        first, second = (bbox_of(balloon.box) for balloon in core.balloons)
        assert _gap_between(first, second) > 0.9 * core.balloons[0].font_size

    @pytest.mark.parametrize(
        ("size", "shot"), [("500, 700", "medium_shot"), ("500, 850", "full_shot")]
    )
    def test_the_spikes_of_two_shouts_do_not_meet(self, size: str, shot: str):
        """Their boxes were clear of each other, and one burst was drawn over the other."""
        lines = (
            ("I ran the whole way!", "You ran the wrong way!")
            if shot == "medium_shot"
            else ("Wait for me!", "Not that way!")
        )
        script = "".join(f"  - say: {{by: ren, kind: shout, text: {line}}}\n" for line in lines)
        core = scenet.compile_panel(
            f"panel: {{size: [{size}]}}\ncamera: {{shot: {shot}}}\n"
            f"cast: {{ren: {{reference: alice}}}}\nscript:\n{script}"
        ).core
        assert_drawn_shapes_are_clear(core)

    def test_nor_those_of_two_speakers(self):
        core = scenet.compile(GALLERY / "64-a-manga-script.script").panels["2-3"].core
        assert [balloon.kind for balloon in core.balloons] == [BalloonKind.SHOUT] * 2
        assert_drawn_shapes_are_clear(core)

    def test_the_frame_is_left_when_there_is_room(self, monkeypatch: pytest.MonkeyPatch):
        """In the corner of a close-up, a balloon stands off the frame and does not sit on it."""

        def slack() -> float:
            book = scenet.compile(GALLERY / "37-left-to-right.scene.yaml")
            core = book.panels["answers"].core
            box = core.balloons[0].box
            return min(box.x, core.height - box.bottom)

        assert slack() > 5
        monkeypatch.setattr(balloons, "W_TOUCH", 0.0)
        assert slack() < 1

    def test_no_side_of_the_frame_is_touched_in_the_middle(self):
        assert _Frame(PANEL).sides_touched(BBox(200.0, 200.0, 50.0, 50.0), 8.0) == 0.0
        assert _Frame(PANEL).sides_touched(BBox(0.0, 0.0, 50.0, 50.0), 8.0) == 2.0


class TestThePlacesLookedAt:
    SIZE = (100.0, 40.0)

    def test_run_from_edge_to_edge(self):
        places = list(_look_positions(self.SIZE, PANEL, [], [8.0], Direction.LTR))
        assert (places[0].x, places[0].y) == (0.0, 0.0)
        assert (places[-1].right, places[-1].bottom) == (PANEL.right, PANEL.bottom)

    def test_include_those_beside_and_under_what_is_placed(self):
        """A gap a little larger than the box is found, wherever the grid's steps fall."""
        other = BBox(151.0, 83.0, 90.0, 37.0)
        places = list(_look_positions(self.SIZE, PANEL, [other], [8.0], Direction.LTR))
        lefts, tops = {place.x for place in places}, {place.y for place in places}
        assert {other.right + 8.0, other.x - 8.0 - 100.0} <= lefts
        assert {other.bottom + 8.0, other.y - 8.0 - 40.0} <= tops

    def test_are_no_more_for_a_panel_that_says_a_lot(self):
        """Against the last few boxes only: the work must not grow with all of them."""
        many = [BBox(float(across), 83.0, 9.0, 37.0) for across in range(0, 600, 10)]
        some, all_of_them = (
            list(_look_positions(self.SIZE, PANEL, placed, [8.0])) for placed in (many[-6:], many)
        )
        assert some == all_of_them

    def test_are_mirrored_read_right_to_left(self):
        other = BBox(151.0, 83.0, 90.0, 37.0)
        mirrored = BBox(PANEL.right - other.right, other.y, other.width, other.height)
        ltr = _look_positions(self.SIZE, PANEL, [other], [8.0], Direction.LTR)
        rtl = _look_positions(self.SIZE, PANEL, [mirrored], [8.0], Direction.RTL)
        for one, two in zip(ltr, rtl, strict=True):
            assert one.x == pytest.approx(PANEL.right - two.right)
            assert one.y == two.y

    def test_are_tried_at_each_distance_from_a_box(self):
        other = BBox(151.0, 83.0, 90.0, 37.0)
        lefts = {place.x for place in _look_positions(self.SIZE, PANEL, [other], [8.0, 14.0])}
        assert {other.right + 8.0, other.right + 14.0} <= lefts

    def test_a_box_larger_than_the_panel_has_none(self):
        assert not list(_look_positions((700.0, 40.0), PANEL, [], [8.0], Direction.LTR))
