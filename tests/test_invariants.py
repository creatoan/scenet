"""Every invariant of `tests/invariants.py` is shown to fail on a picture that breaks its rule.

A check that nothing has ever failed proves nothing. So each rule is tried twice here: on a
panel that keeps it, and on the same panel broken on purpose, one way at a time. The panels
are compiled from the documents below, and the breaking is done on the resolved Panel Core,
which is what the rules are computed from. The one rule no Core can break -- the order the
emitter paints in -- is broken by breaking the emitter.

`assert_faces_are_framed` is shown to fail in `tests/test_golden_framing.py`.
"""

import math
from functools import cache

import pytest

import scenet
from scenet.core import (
    CoreBalloon,
    CoreCaption,
    CoreLine,
    CoreSfx,
    PageCore,
    PanelCore,
    Tail,
    paint_layers,
)
from scenet.core_geometry import bbox_of
from scenet.emit.svg import render
from scenet.pipeline import CompileResult
from tests.invariants import (
    TIP_REACH,
    assert_accessible,
    assert_drawn_shapes_are_clear,
    assert_effects_are_placed,
    assert_frames_are_placed,
    assert_lettering_is_painted_last,
    assert_lettering_is_placed,
    assert_letters_are_inside,
    assert_no_balloon_covers_a_figure_needlessly,
    assert_nothing_leaves_the_panel,
    assert_svg_is_sound,
    assert_tails_cross_no_balloon,
    assert_tails_cross_no_caption_or_sound,
    assert_tails_reach_the_mouth,
    assert_weather_is_under_lettering,
    assert_words_are_carried,
)

#: Two people, far apart in a wide panel, with every kind of lettering and rain.
DOCUMENT = """
panel: {size: [1600, 900], margin: 20}
camera: {shot: medium_full_shot}
cast:
  ana: {reference: alice}
  ben: {reference: bob}
staging: [ana left_of ben]
setting: {place: street, weather: rain}
script:
  - caption: {text: Later that day.}
  - say: {by: ana, text: Where were you all this time?}
  - say: {by: ben, text: Out!, kind: shout}
  - sfx: {text: KRAK, from: ben}
"""

PAGE = """
page: {size: [1000, 600], margin: 20, gutter: 20}
pages:
  - tiers:
      - panels: [one, two]
panels:
  one: {cast: {a: {reference: alice}}}
  two: {cast: {b: {reference: bob}}}
"""


@cache
def _result() -> CompileResult:
    return scenet.compile_panel(DOCUMENT)


def _core() -> PanelCore:
    core = _result().core
    assert len(core.balloons) == 2
    assert len(core.captions) == 1
    assert len(core.sfx) == 1
    return core


MARGIN = 20.0


def _balloon(core: PanelCore, index: int, **update: object) -> PanelCore:
    balloons = list(core.balloons)
    balloons[index] = balloons[index].model_copy(update=update)
    return core.model_copy(update={"balloons": tuple(balloons)})


def _moved(balloon: CoreBalloon, x: float, y: float) -> CoreBalloon:
    """The balloon with its box, letters and tail start moved to put the box at `(x, y)`."""
    dx, dy = x - balloon.box.x, y - balloon.box.y
    setting = tuple(
        line.model_copy(update={"origin": (line.origin[0] + dx, line.origin[1] + dy)})
        for line in balloon.setting
    )
    start = (balloon.tail.start[0] + dx, balloon.tail.start[1] + dy)
    return balloon.model_copy(
        update={
            "box": balloon.box.model_copy(update={"x": x, "y": y}),
            "setting": setting,
            "tail": balloon.tail.model_copy(update={"start": start}),
        }
    )


def _centre(item: CoreBalloon | CoreCaption) -> tuple[float, float]:
    return item.box.x + item.box.width / 2, item.box.y + item.box.height / 2


def _tail(core: PanelCore, index: int, **update: object) -> PanelCore:
    tail: Tail = core.balloons[index].tail
    return _balloon(core, index, tail=tail.model_copy(update=update))


def _lines(balloon: CoreBalloon, dx: float) -> tuple[CoreLine, ...]:
    return tuple(
        line.model_copy(update={"origin": (line.origin[0] + dx, line.origin[1])})
        for line in balloon.setting
    )


def _sfx(core: PanelCore, **update: object) -> PanelCore:
    effect: CoreSfx = core.sfx[0].model_copy(update=update)
    return core.model_copy(update={"sfx": (effect,)})


class TestLettersAreInside:
    def test_the_panel_keeps_it(self):
        assert_letters_are_inside(_core(), _result().resources)

    def test_a_letter_past_its_balloon(self):
        core = _core()
        wrong = _balloon(core, 0, setting=_lines(core.balloons[0], core.balloons[0].box.width / 2))
        with pytest.raises(AssertionError, match=r"b0: .* outside its balloon"):
            assert_letters_are_inside(wrong)

    def test_a_letter_on_the_outline_is_not_on_the_paper(self):
        """The outline is ink: a letter whose edge is on it is under it, not inside."""
        core = _core()
        balloon = core.balloons[0]
        left = min(line.origin[0] for line in balloon.setting)
        wrong = _balloon(core, 0, setting=_lines(balloon, balloon.box.x - left))
        with pytest.raises(AssertionError, match="b0"):
            assert_letters_are_inside(wrong)

    def test_a_letter_past_its_caption(self):
        core = _core()
        caption = core.captions[0]
        narrow = caption.box.model_copy(update={"width": caption.box.width / 2})
        wrong = core.model_copy(update={"captions": (caption.model_copy(update={"box": narrow}),)})
        with pytest.raises(AssertionError, match=r"c0: .* outside its caption"):
            assert_letters_are_inside(wrong)


class TestLetteringIsPaintedLast:
    def test_the_panel_keeps_it(self):
        assert_lettering_is_painted_last(render(_core()))

    def test_artwork_painted_over_lettering(self, monkeypatch: pytest.MonkeyPatch):
        """No Core can say this: the order is the emitter's, so the emitter is broken."""

        def lettering_first(core: PanelCore):
            behind, foreground = paint_layers(core)
            return behind, sorted(foreground, key=lambda item: hasattr(item, "depth"))

        monkeypatch.setattr("scenet.emit.svg.paint_layers", lettering_first)
        with pytest.raises(AssertionError, match="painted over lettering"):
            assert_lettering_is_painted_last(render(_core()))


class TestTailsCross:
    def test_the_panel_keeps_it(self):
        assert_tails_cross_no_balloon(_core())
        assert_tails_cross_no_caption_or_sound(_core())

    def test_a_tail_across_another_balloon(self):
        core = _core()
        wrong = _tail(core, 1, end=_centre(core.balloons[0]))
        with pytest.raises(AssertionError, match="tail of b1 crosses b0"):
            assert_tails_cross_no_balloon(wrong)

    def test_a_tail_across_a_caption(self):
        core = _core()
        wrong = _tail(core, 1, end=_centre(core.captions[0]))
        with pytest.raises(AssertionError, match="tail of b1 crosses c0"):
            assert_tails_cross_no_caption_or_sound(wrong)

    def test_a_tail_across_a_sound_effect(self):
        core = _core()
        xs, ys = zip(*core.sfx[0].zone, strict=True)
        wrong = _tail(core, 0, end=(sum(xs) / len(xs), sum(ys) / len(ys)))
        with pytest.raises(AssertionError, match="tail of b0 crosses s0"):
            assert_tails_cross_no_caption_or_sound(wrong)


class TestNoBalloonCoversAFigureNeedlessly:
    def test_the_panel_keeps_it(self):
        assert_no_balloon_covers_a_figure_needlessly(_core(), margin=MARGIN)

    def test_a_balloon_on_a_figure_with_room_beside_it(self):
        core = _core()
        body = bbox_of(core.actor("ana").bounds)
        moved = _moved(core.balloons[0], body.x, body.centre.y)
        wrong = core.model_copy(update={"balloons": (moved, core.balloons[1])})
        with pytest.raises(AssertionError, match=r"b0 covers .* although there is room"):
            assert_no_balloon_covers_a_figure_needlessly(wrong, margin=MARGIN)

    def test_what_is_held_may_not_grow_or_shrink_unsaid(self):
        core = _core()
        body = bbox_of(core.actor("ana").bounds)
        moved = _moved(core.balloons[0], body.x, body.centre.y)
        wrong = core.model_copy(update={"balloons": (moved, core.balloons[1])})
        with pytest.raises(AssertionError) as found:
            assert_no_balloon_covers_a_figure_needlessly(wrong, margin=MARGIN)
        share = float(str(found.value).split("covers ")[1].split("%")[0])
        assert_no_balloon_covers_a_figure_needlessly(wrong, margin=MARGIN, held={"b0": share})
        with pytest.raises(AssertionError, match="although there is room"):
            assert_no_balloon_covers_a_figure_needlessly(
                wrong, margin=MARGIN, held={"b0": share - 1}
            )
        with pytest.raises(AssertionError, match="update"):
            assert_no_balloon_covers_a_figure_needlessly(core, margin=MARGIN, held={"b0": share})

    def test_a_sliver_under_one_percent_is_no_fault(self):
        core = _core()
        box = core.balloons[0].box
        right = box.x + box.width
        sliver = ((right - 0.5, box.y), (right + 50, box.y), (right + 50, box.y + box.height),
                  (right - 0.5, box.y + box.height))  # fmt: skip
        assert 0.5 / box.width < 0.01
        actors = (core.actors[0].model_copy(update={"hull": sliver}), *core.actors[1:])
        assert_no_balloon_covers_a_figure_needlessly(
            core.model_copy(update={"actors": actors}), margin=MARGIN
        )

    def test_a_figure_that_fills_the_panel_leaves_no_room_to_ask_for(self):
        core = _core()
        everywhere = ((0.0, 0.0), (core.width, 0.0), (core.width, core.height), (0.0, core.height))
        actors = (core.actors[0].model_copy(update={"hull": everywhere}), *core.actors[1:])
        assert_no_balloon_covers_a_figure_needlessly(
            core.model_copy(update={"actors": actors}), margin=MARGIN
        )


class TestTailsReachTheMouth:
    def test_the_panel_keeps_it(self):
        assert_tails_reach_the_mouth(_core())

    def test_a_tail_that_stops_on_the_far_side_of_the_face(self):
        """Close enough to the face for `assert_lettering_is_placed`, not to the mouth."""
        core = _core()
        face, mouth = core.speaker("ana")
        dx, dy = face.cx - mouth[0], face.cy - mouth[1]
        away = math.hypot(dx, dy) or 1.0
        far = (face.cx + dx / away * 1.3 * face.r, face.cy + dy / away * 1.3 * face.r)
        assert math.dist(far, mouth) > TIP_REACH * face.r, "this puppet's mouth is near enough"
        wrong = _tail(core, 0, end=far)
        assert_lettering_is_placed(wrong, margin=MARGIN)
        with pytest.raises(AssertionError, match="tail of b0 ends"):
            assert_tails_reach_the_mouth(wrong)


class TestNothingLeavesThePanel:
    def test_the_panel_keeps_it(self):
        assert_nothing_leaves_the_panel(_core())

    def test_a_tail_that_bends_out_of_the_panel(self):
        core = _core()
        wrong = _tail(core, 0, control=(core.balloons[0].tail.start[0], -core.height))
        with pytest.raises(AssertionError, match="tail of b0 leaves the panel"):
            assert_nothing_leaves_the_panel(wrong)

    def test_the_spikes_of_a_shout_past_the_edge(self):
        core = _core()
        shout = core.balloons[1]
        wrong = core.model_copy(
            update={"balloons": (core.balloons[0], _moved(shout, shout.box.x, 0.0))}
        )
        with pytest.raises(AssertionError, match="b1 leaves the panel"):
            assert_nothing_leaves_the_panel(wrong)

    def test_a_caption_past_the_edge(self):
        core = _core()
        caption = core.captions[0]
        off = caption.box.model_copy(update={"x": core.width - caption.box.width / 2})
        wrong = core.model_copy(update={"captions": (caption.model_copy(update={"box": off}),)})
        with pytest.raises(AssertionError, match="c0 leaves the panel"):
            assert_nothing_leaves_the_panel(wrong)

    def test_a_sound_past_the_edge(self):
        core = _core()
        wrong = _sfx(core, zone=tuple((x + core.width, y) for x, y in core.sfx[0].zone))
        with pytest.raises(AssertionError, match="s0 leaves the panel"):
            assert_nothing_leaves_the_panel(wrong)

    def test_a_slanted_edge_cuts_as_the_panel_s_does(self):
        core = _core()
        cut = ((0.0, core.height / 2), (core.width, core.height / 2),
               (core.width, core.height), (0.0, core.height))  # fmt: skip
        with pytest.raises(AssertionError, match="leaves the panel"):
            assert_nothing_leaves_the_panel(core.model_copy(update={"outline": cut}))


class TestDrawnShapesAreClear:
    def test_the_panel_keeps_it(self):
        assert_drawn_shapes_are_clear(_core())

    def test_the_spikes_of_a_shout_over_a_face(self):
        """The box clears the face; the burst drawn around it does not."""
        core = _core()
        face, _ = core.speaker("ben")
        shout = core.balloons[1]
        beside = _moved(
            shout, face.cx - face.r - shout.box.width - 1, face.cy - shout.box.height / 2
        )
        wrong = core.model_copy(update={"balloons": (core.balloons[0], beside)})
        with pytest.raises(AssertionError, match="b1 is drawn over a face"):
            assert_drawn_shapes_are_clear(wrong)

    def test_two_balloons_drawn_into_each_other(self):
        core = _core()
        first, shout = core.balloons
        below = _moved(shout, first.box.x, first.box.y + first.box.height + 1)
        wrong = core.model_copy(update={"balloons": (first, below)})
        with pytest.raises(AssertionError, match="b1 is drawn over b0"):
            assert_drawn_shapes_are_clear(wrong)


class TestLetteringIsPlaced:
    def test_the_panel_keeps_it(self):
        assert_lettering_is_placed(_core(), margin=MARGIN)

    def test_a_balloon_over_a_face(self):
        core = _core()
        face, _ = core.speaker("ana")
        box = core.balloons[0].box
        over = _moved(core.balloons[0], face.cx - box.width / 2, face.cy - box.height / 2)
        with pytest.raises(AssertionError, match="covers a face"):
            assert_lettering_is_placed(
                core.model_copy(update={"balloons": (over, core.balloons[1])}), margin=MARGIN
            )

    def test_a_balloon_in_the_margin(self):
        core = _core()
        out = _moved(core.balloons[0], 1.0, core.balloons[0].box.y)
        with pytest.raises(AssertionError, match="leaves the margin"):
            assert_lettering_is_placed(
                core.model_copy(update={"balloons": (out, core.balloons[1])}), margin=MARGIN
            )

    def test_a_balloon_read_before_the_one_that_precedes_it(self):
        core = _core()
        first, second = core.balloons
        swapped = (first.model_copy(update={"order": second.order}),
                   second.model_copy(update={"order": first.order}))  # fmt: skip
        with pytest.raises(AssertionError, match="reads before"):
            assert_lettering_is_placed(core.model_copy(update={"balloons": swapped}), margin=MARGIN)

    def test_two_balloons_on_each_other(self):
        core = _core()
        first, second = core.balloons
        on = _moved(second, first.box.x, first.box.y)
        with pytest.raises(AssertionError, match="overlaps"):
            assert_lettering_is_placed(
                core.model_copy(update={"balloons": (first, on)}), margin=MARGIN
            )

    def test_a_tail_that_misses_its_speaker(self):
        core = _core()
        with pytest.raises(AssertionError, match="misses its speaker"):
            assert_lettering_is_placed(_tail(core, 0, end=(800.0, 850.0)), margin=MARGIN)


class TestEffectsArePlaced:
    def test_the_panel_keeps_it(self):
        assert_effects_are_placed(_core(), margin=MARGIN)

    def test_a_sound_on_a_face(self):
        core = _core()
        face, _ = core.speaker("ana")
        r = face.r
        zone = ((face.cx - r, face.cy - r), (face.cx + r, face.cy - r),
                (face.cx + r, face.cy + r), (face.cx - r, face.cy + r))  # fmt: skip
        with pytest.raises(AssertionError, match="covers a face"):
            assert_effects_are_placed(_sfx(core, zone=zone), margin=MARGIN)

    def test_a_sound_that_lost_a_letter(self):
        core = _core()
        with pytest.raises(AssertionError):
            assert_effects_are_placed(_sfx(core, glyphs=core.sfx[0].glyphs[:-1]), margin=MARGIN)


class TestWordsAreCarried:
    def test_the_panel_keeps_it(self):
        assert_words_are_carried(_core())

    def test_a_balloon_nobody_reading_by_ear_is_told_of(self):
        with pytest.raises(AssertionError, match="no label"):
            assert_words_are_carried(_balloon(_core(), 0, label=None))


class TestSvgIsSound:
    def test_the_panel_keeps_it(self):
        core = _core()
        sizes = [item.font_size for item in (*core.balloons, *core.captions, *core.sfx)]
        assert_svg_is_sound(render(core), size=(core.width, core.height), font_sizes=sizes)

    def test_a_coordinate_that_is_not_a_number(self):
        svg = render(_core()).replace('x="0" y="0"', 'x="nan" y="0"', 1)
        with pytest.raises(AssertionError, match="not finite"):
            assert_svg_is_sound(svg)

    def test_a_letter_at_another_size_than_measured(self):
        core = _core()
        with pytest.raises(AssertionError, match="scale"):
            assert_svg_is_sound(render(core), font_sizes=[1.0])


class TestAccessible:
    def test_the_panel_keeps_it(self):
        assert_accessible(render(_core()), _core())

    def test_a_name_that_leaves_words_out(self):
        core = _core()
        with pytest.raises(AssertionError):
            assert_accessible(render(core), _balloon(core, 0, label="Ana says something else."))


class TestWeatherIsUnderLettering:
    def test_the_panel_keeps_it(self):
        assert assert_weather_is_under_lettering(render(_core())) == 1

    def test_rain_over_a_balloon(self, monkeypatch: pytest.MonkeyPatch):

        def weather_last(core: PanelCore):
            behind, foreground = paint_layers(core)
            air = core.backdrop.atmosphere if core.backdrop is not None else None
            return behind, sorted(foreground, key=lambda item: item is air)

        monkeypatch.setattr("scenet.emit.svg.paint_layers", weather_last)
        with pytest.raises(AssertionError, match="above lettering"):
            assert_weather_is_under_lettering(render(_core()))


class TestFramesArePlaced:
    def test_two_frames_on_each_other(self):
        page: PageCore = scenet.compile(PAGE).pages[0]
        assert_frames_are_placed(page, margin=20.0)
        first, second = page.frames
        on = second.model_copy(update={"x": first.x, "y": first.y})
        with pytest.raises(AssertionError, match="overlap"):
            assert_frames_are_placed(page.model_copy(update={"frames": (first, on)}), margin=20.0)
