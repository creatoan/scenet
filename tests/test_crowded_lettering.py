"""A panel too full for its lettering as it is normally set: what gives way, and in what order.

`_FITS` in `scenet.solve.balloons` is the list. A panel that fits is set as it always was, and
these hold the rest: each way of setting it is reached by a panel, the floors hold, a size
somebody wrote is what they get, and words stay inside their outline all the way down.
"""

from collections.abc import Sequence
from dataclasses import replace

import pytest

from scenet.errors import BalloonPlacementError, SfxPlacementError
from scenet.geom import BBox, Circle, Point
from scenet.ir import (
    BalloonKind,
    CaptionEvent,
    CaptionKind,
    Direction,
    PlacementZone,
    SayEvent,
    ScriptEvent,
    SfxEvent,
    SfxSize,
    Side,
    TypeSize,
)
from scenet.solve import balloons
from scenet.solve.balloons import (
    CAPTION_FONT_SIZE_FRACTION,
    FONT_SIZE_FRACTION,
    SMALLEST_TYPE,
    TIGHT_CURVE_MARGIN,
    TIGHT_PADDING_FACTOR,
    Crowding,
    PlacedBalloon,
    ScriptLayout,
    _Down,
    _Fit,
    _Lettering,
    _segment_hits_box,
    _spread_positions,
    place_script,
)
from scenet.solve.speakers import Speaker
from scenet.solve.text import (
    OTHER_BREAKS,
    TARGET_ASPECT,
    Typeface,
    _shape_score,
    layout_text,
    line_breaks,
)

WAIT = "Wait for me!"
RAIN = "We have to leave before the rain starts."
TRAIN = "Nobody told me that the last train had already gone."
STATION = "I looked for you all over the station last night, and nobody had seen you."
SPEECH, SHOUT, THOUGHT = BalloonKind.SPEECH, BalloonKind.SHOUT, BalloonKind.THOUGHT


def _face(width: float, height: float, share: float, across: float = 0.5) -> dict[str, Speaker]:
    """A cast of one, whose face fills this share of the panel."""
    face = Circle(width * across, height * 0.45, min(width, height) * share)
    return {"a": Speaker(face=face, mouth=Point(face.cx, face.cy + face.r / 2))}


def _say(text: str, kind: BalloonKind = SPEECH, **more: object) -> SayEvent:
    return SayEvent.model_validate({"by": "a", "text": text, "kind": kind, **more})


def _set(
    width: float,
    height: float,
    share: float,
    *events: ScriptEvent,
    across: float = 0.5,
    direction: Direction = Direction.LTR,
    type_size: float | None = None,
    exclusions: Sequence[BBox] = (),
) -> ScriptLayout:
    return place_script(
        events,
        _face(width, height, share, across),
        BBox(0.0, 0.0, width, height),
        direction=direction,
        type_size=type_size,
        exclusions=exclusions,
    )


def _drawn(balloon: PlacedBalloon) -> tuple[float, float]:
    return balloon.box.width, balloon.box.height


class TestWhatGivesWay:
    """Each way of setting a panel, reached by a panel, and what it says it gave up."""

    def test_nothing_does_when_it_fits(self):
        layout = _set(600.0, 600.0, 0.2, _say(WAIT))
        assert layout.crowding is None
        assert layout.balloons[0].block == layout_text(WAIT, font_size=600.0 * FONT_SIZE_FRACTION)

    def test_a_place_is_looked_for_everywhere_first(self, monkeypatch: pytest.MonkeyPatch):
        """A free place that is none of the usual ones costs the panel nothing to say."""
        layout = _set(1000.0, 1000.0, 0.38, _say(RAIN, THOUGHT))
        assert layout.crowding is None
        assert layout.balloons[0].block == layout_text(RAIN, font_size=1000.0 * FONT_SIZE_FRACTION)
        monkeypatch.setattr(balloons, "_FITS", balloons._FITS[:1])
        with pytest.raises(BalloonPlacementError):
            _set(1000.0, 1000.0, 0.38, _say(RAIN, THOUGHT))

    @pytest.mark.parametrize(
        ("panel", "across", "events", "given_up"),
        [
            ((600.0, 600.0, 0.3), 0.5, [(TRAIN, SHOUT)], Crowding(rebroken=True)),
            (
                (600.0, 600.0, 0.4),
                0.35,
                [(WAIT, SPEECH), (RAIN, SHOUT)],
                Crowding(packed=True),
            ),
            (
                (600.0, 600.0, 0.3),
                0.5,
                [(WAIT, SPEECH), (TRAIN, SHOUT)],
                Crowding(rebroken=True, packed=True),
            ),
            (
                (600.0, 600.0, 0.3),
                0.5,
                [(RAIN, SHOUT), (TRAIN, SHOUT)],
                Crowding(tightened=True),
            ),
            (
                (500.0, 800.0, 0.34),
                0.5,
                [(RAIN, SHOUT), (RAIN, SHOUT)],
                Crowding(packed=True, tightened=True),
            ),
            (
                (1000.0, 1000.0, 0.4),
                0.35,
                [(STATION, SHOUT)],
                Crowding(rebroken=True, tightened=True, type_size=(31.5, 35.0)),
            ),
            (
                (1000.0, 1000.0, 0.4),
                0.5,
                [(TRAIN, SHOUT)],
                Crowding(rebroken=True, tightened=True, type_size=(28.0, 35.0)),
            ),
            (
                (1000.0, 1000.0, 0.4),
                0.35,
                [(TRAIN, SHOUT), (STATION, SHOUT)],
                Crowding(packed=True, tightened=True, type_size=(24.5, 35.0)),
            ),
        ],
        ids=[
            "line breaks",
            "packed",
            "line breaks, packed",
            "margin",
            "margin, packed",
            "type at 0.9",
            "type at 0.8",
            "type at 0.7, packed",
        ],
    )
    def test_each_thing_in_its_turn(
        self,
        panel: tuple[float, float, float],
        across: float,
        events: list[tuple[str, BalloonKind]],
        given_up: Crowding,
    ):
        said = [_say(text, kind) for text, kind in events]
        crowding = _set(*panel, *said, across=across).crowding
        assert crowding is not None
        assert crowding.type_size == pytest.approx(given_up.type_size)
        assert replace(crowding, type_size=None) == replace(given_up, type_size=None)

    def test_the_whole_panel_is_set_at_the_smaller_size(self):
        """One balloon in small type beside others would read as muttered."""
        layout = _set(1000.0, 1000.0, 0.4, _say(RAIN, SHOUT), _say(STATION, SHOUT))
        assert [balloon.block.font_size for balloon in layout.balloons] == [24.5, 24.5]

    def test_no_room_even_so_is_refused_as_it_first_was(self):
        with pytest.raises(BalloonPlacementError, match="no legal position for balloon 0 "):
            _set(600.0, 600.0, 0.4, _say(TRAIN, SHOUT), _say(STATION, SHOUT), across=0.35)

    def test_captions_and_voices_off_panel_give_way_too(self):
        narrow = "The last train to the coast, which nobody had told her about, had already gone."
        layout = _set(
            600.0,
            600.0,
            0.42,
            CaptionEvent(text=narrow),
            _say(TRAIN, THOUGHT, by="carol", off_panel=True),
        )
        assert layout.crowding is not None
        assert len(layout.captions) == len(layout.balloons) == 1

    def test_the_size_a_panel_of_captions_says_is_the_captions(self):
        layout = _set(1000.0, 1000.0, 0.44, CaptionEvent(text=f"{STATION} {STATION} {STATION}"))
        assert layout.crowding is not None
        assert layout.crowding.type_size is not None
        size, normal = layout.crowding.type_size
        assert normal == pytest.approx(1000.0 * CAPTION_FONT_SIZE_FRACTION)
        assert layout.captions[0].block.font_size == size < normal

    def test_a_sound_effect_with_no_room_is_set_smaller_with_the_rest(self):
        layout = _set(1000.0, 600.0, 0.4, SfxEvent(text="KRAK", size=SfxSize.LARGE))
        assert layout.effects[0].font_size == pytest.approx(75.6)
        assert layout.crowding is not None
        assert layout.crowding.type_size == pytest.approx((18.9, 21.0))
        # There is no box to have less margin, so none is said to.
        assert replace(layout.crowding, type_size=None) == Crowding()


class TestTheFloors:
    @pytest.mark.parametrize("fit", balloons._FITS)
    @pytest.mark.parametrize("size", [35.0, 21.0, 18.0, 15.75, 9.0])
    def test_type_is_never_brought_under_what_can_be_read(self, fit: _Fit, size: float):
        assert min(size, SMALLEST_TYPE) <= fit.type(size) <= size

    def test_a_size_somebody_wrote_is_what_they_get(self):
        events = [_say(STATION, SHOUT)]
        assert _set(1000.0, 1000.0, 0.4, *events, across=0.35).crowding is not None
        with pytest.raises(BalloonPlacementError):
            _set(1000.0, 1000.0, 0.4, *events, across=0.35, type_size=35.0)
        layout = _set(600.0, 600.0, 0.3, _say(TRAIN, SHOUT), type_size=21.0)
        assert layout.balloons[0].block.font_size == 21.0
        assert layout.crowding == Crowding(rebroken=True)

    def test_the_margins_come_down_and_no_further(self):
        block = layout_text(TRAIN, font_size=30.0)
        tight = _Lettering.of(_say(TRAIN), 30.0, _Fit(tight=True))
        assert tight.box_around(block) == pytest.approx(
            (
                block.width + 60.0 * TIGHT_PADDING_FACTOR,
                block.height + 60.0 * TIGHT_PADDING_FACTOR,
            )
        )
        curved = _Lettering.of(_say(TRAIN, THOUGHT), 30.0, _Fit(tight=True))
        assert curved.curve_margin == TIGHT_CURVE_MARGIN
        normal = _Lettering.of(_say(TRAIN, THOUGHT), 30.0)
        assert curved.box_around(block)[0] < normal.box_around(block)[0]

    def test_small_type_keeps_the_room_normal_type_has(self):
        for fit in (_Fit(), _Fit(tight=True)):
            normal = _Lettering.of(_say(WAIT), 40.0, fit)
            small = _Lettering.of(_say(WAIT, size=TypeSize.SMALL), 40.0, fit)
            assert small.font_size == 30.0
            assert small.font_size * small.padding_factor == pytest.approx(
                normal.font_size * normal.padding_factor
            )


class TestTheOtherShapesOfAText:
    def test_the_best_comes_first(self):
        first = next(line_breaks(TRAIN, font_size=30.0, typeface=Typeface()))
        assert first == layout_text(TRAIN, font_size=30.0)

    def test_each_has_a_number_of_lines_of_its_own_and_every_word(self):
        blocks = list(line_breaks(STATION, font_size=30.0, typeface=Typeface()))
        assert len(blocks) == OTHER_BREAKS + 1
        assert len({len(block.lines) for block in blocks}) == len(blocks)
        assert {" ".join(block.lines) for block in blocks} == {STATION}

    def test_they_come_best_first(self):
        for text in (RAIN, TRAIN, STATION):
            blocks = line_breaks(text, font_size=30.0, typeface=Typeface())
            costs = [_shape_score(block, TARGET_ASPECT) for block in blocks]
            assert costs == sorted(costs)

    def test_one_word_has_one_shape_and_no_word_an_empty_one(self):
        assert len(list(line_breaks("Wait!", font_size=30.0, typeface=Typeface()))) == 1
        (empty,) = line_breaks("", font_size=30.0, typeface=Typeface())
        assert empty.lines == ()


class TestWordsThatAreStruckOut:
    """A tail through words, or spikes over them, is what a crowded panel avoids next."""

    DOWN = _Down(
        boxes=[BBox(100.0, 100.0, 50.0, 20.0)],
        drawn=[BBox(90.0, 95.0, 70.0, 30.0)],
        tails=[(Point(120.0, 120.0), Point(125.0, 300.0), Point(130.0, 120.0))],
    )

    @pytest.mark.parametrize(
        ("placed", "spikes", "tail", "struck"),
        [
            (BBox(200.0, 100.0, 40.0, 20.0), 0.0, None, False),
            (BBox(155.0, 100.0, 40.0, 20.0), 0.0, None, True),
            (BBox(165.0, 100.0, 40.0, 20.0), 8.0, None, False),
            (BBox(165.0, 100.0, 40.0, 20.0), 20.0, None, True),
            (BBox(110.0, 200.0, 40.0, 20.0), 0.0, None, True),
            (BBox(200.0, 100.0, 40.0, 20.0), 0.0, Point(20.0, 110.0), True),
            (BBox(200.0, 100.0, 40.0, 20.0), 0.0, Point(400.0, 110.0), False),
        ],
        ids=[
            "clear",
            "under spikes",
            "spikes that meet",
            "spikes over the box",
            "under a tail",
            "its tail through the box",
            "its tail away",
        ],
    )
    def test_is_one_box_over_another(
        self, placed: BBox, spikes: float, tail: Point | None, struck: bool
    ):
        drawn = BBox(placed.x - spikes, placed.y, placed.width + 2 * spikes, placed.height)
        shapes = () if tail is None else [(placed.centre, tail, Point(placed.x, placed.bottom))]
        assert self.DOWN.struck_by(placed, drawn, shapes) is struck

    def test_a_way_with_none_is_taken_before_one_that_only_fits(self):
        """Three lines by one speaker, which fit sooner with a tail through the first."""
        events = [_say(WAIT), _say(TRAIN, SHOUT), _say(STATION, prefer=PlacementZone.BOTTOM_LEFT)]
        layout = _set(700.0, 700.0, 0.33, *events)
        assert layout.crowding is not None
        for balloon in layout.balloons:
            for other in layout.balloons:
                if other is not balloon:
                    assert not _segment_hits_box(balloon.tail.start, balloon.tail.end, other.box)


class TestWhereItIsPacked:
    PANEL = BBox(10.0, 20.0, 400.0, 300.0)

    def test_places_cover_the_panel_from_edge_to_edge(self):
        places = _spread_positions((40.0, 20.0), self.PANEL)
        assert min(place.x for place in places) == 10.0
        assert max(place.right for place in places) == pytest.approx(410.0)
        assert min(place.y for place in places) == 20.0
        assert max(place.bottom for place in places) == pytest.approx(320.0)

    def test_a_box_larger_than_the_panel_has_none(self):
        assert _spread_positions((401.0, 20.0), self.PANEL) == []
        assert _spread_positions((40.0, 301.0), self.PANEL) == []

    def test_read_right_to_left_they_are_the_mirror(self):
        """Mirrored panel and mirrored reading give the mirrored lettering, packed or not."""
        events = [_say(RAIN, SHOUT), _say(STATION, SHOUT)]
        width, height = 1000.0, 1000.0
        ltr = _set(width, height, 0.4, *events, across=0.4)
        rtl = _set(width, height, 0.4, *events, across=0.6, direction=Direction.RTL)
        assert ltr.crowding is not None
        assert ltr.crowding == rtl.crowding
        for one, other in zip(ltr.balloons, rtl.balloons, strict=True):
            assert other.box.x == pytest.approx(width - one.box.right)
            assert other.box.y == pytest.approx(one.box.y)
            assert _drawn(other) == _drawn(one)


class TestTheHardRulesStand:
    """Whatever gives way, no box covers a face, another box or an inset, or is misread."""

    INSET = BBox(620.0, 620.0, 380.0, 380.0)

    @pytest.mark.parametrize("direction", Direction)
    @pytest.mark.parametrize(
        "events",
        [
            (_say(STATION), _say(TRAIN, SHOUT)),
            (CaptionEvent(text=STATION), _say(TRAIN, THOUGHT), _say(WAIT, SHOUT)),
            (SfxEvent(text="BOOM"), _say(TRAIN), _say(STATION)),
            (_say(TRAIN, by="carol", off_panel=Side.LEFT), _say(RAIN), _say(WAIT, SHOUT)),
            (CaptionEvent(text=RAIN, kind=CaptionKind.SPOKEN, by="carol"), _say(STATION, SHOUT)),
        ],
        ids=["shout", "caption", "sound", "off panel", "spoken caption"],
    )
    def test_beside_an_inset(self, events: tuple[ScriptEvent, ...], direction: Direction):
        layout = _set(1000.0, 1000.0, 0.36, *events, direction=direction, exclusions=[self.INSET])
        assert layout.crowding is not None
        panel = BBox(0.0, 0.0, 1000.0, 1000.0)
        face = _face(1000.0, 1000.0, 0.36)["a"].face
        items = sorted([*layout.captions, *layout.balloons], key=lambda item: item.order)
        for index, item in enumerate(items):
            assert panel.contains(item.box)
            assert not item.box.intersects_circle(face)
            assert item.box.overlap_area(self.INSET) == 0
            for earlier in items[:index]:
                assert item.box.overlap_area(earlier.box) == 0
                assert balloons._reading_order_allows([earlier.box], item.box, direction)

    def test_a_sound_effect_is_still_refused_when_nothing_helps(self):
        with pytest.raises(SfxPlacementError):
            _set(300.0, 300.0, 0.49, SfxEvent(text="KRAKABOOOOOOOOOM", size=SfxSize.LARGE))
