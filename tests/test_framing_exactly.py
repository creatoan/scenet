"""The arithmetic of framing a figure in a pose, to the unit (#388).

The goldens and `tests/test_posed_framing.py` hold what a reader sees, over shipped puppets and
poses. None of them has a back higher than its head, a line missing in the middle of the body or
units a thousand times smaller, so a wrong sign or a dropped argument in what handles those
showed nowhere. The figures here are measured by hand, and no puppet is drawn.
"""

from dataclasses import replace

import pytest

from scenet.assets.contract import Landmark, default_library
from scenet.assets.kinematics import Stature, resolve
from scenet.frontends.yaml_front import parse_panel
from scenet.geom import Point
from scenet.ir import CameraAngle, ShotType
from scenet.solve.camera import (
    ROUNDING,
    SHOT_TABLE,
    CameraSolution,
    Retreat,
    _whole_limit,
    framed_as,
    headroom_for,
    solve_camera,
)
from scenet.solve.choice import QUANTUM, cheapest
from scenet.solve.speakers import speaker_of
from scenet.solve.staging import (
    _extent_of,
    _ground_line_limit,
    _shown_down_to,
    _tops,
    _vertical_placement,
)

HEIGHT = 600.0
STANDING = {
    Landmark.HEAD_TOP: 0.0,
    Landmark.CHIN: 100.0,
    Landmark.SHOULDERS: 140.0,
    Landmark.CHEST: 220.0,
    Landmark.WAIST: 330.0,
    Landmark.MID_THIGH: 450.0,
    Landmark.KNEES: 550.0,
    Landmark.FEET: 700.0,
}
FOLDED = {line: down for line, down in STANDING.items() if down < 400} | {Landmark.FEET: 500.0}
#: Bent over: the head 500 above the floor, the back 60 higher, and 700 tall standing.
BENT = Stature(
    name="bent",
    landmarks=FOLDED,
    declared=STANDING,
    root=300.0,
    overhang=0.0,
    rise=60.0,
    reach=60.0,
    length=560.0,
)
UPRIGHT = replace(
    BENT, name="upright", landmarks=STANDING, root=330.0, rise=0.0, reach=0.0, length=700.0
)
PAIR = parse_panel(
    "panel: {size: [900, 600]}\n"
    "cast:\n  a: {reference: alice, at: left_third}\n  b: {reference: alice, at: right_third}\n"
    "staging: [a left_of b, a ground_shared_with b]\n"
)


def _camera(shot: ShotType, *, whole: bool, scale: float = 1.0) -> CameraSolution:
    """Headroom of 60 units and footroom of 24, in a panel 600 high."""
    return CameraSolution(
        scale=scale,
        headroom=0.1,
        footroom=0.04,
        panel_height=HEIGHT,
        shot=shot,
        reference="bent",
        whole=whole,
    )


class TestABackHigherThanTheHead:
    """A shot of the whole figure leaves its headroom over the back, a closer one over the head."""

    def test_the_headroom_is_over_what_the_shot_measures(self):
        camera = _camera(ShotType.FULL_SHOT, whole=True, scale=2.0)
        # The root is 300 below the head, and the head 60 below the back.
        assert camera.root_y_hung(BENT, above=560.0) == 60 + (300 + 60) * 2
        assert camera.root_y_hung(BENT, above=500.0) == 60 + 300 * 2

    @pytest.mark.parametrize(
        ("shot", "whole", "over_the_back"),
        [
            # A closer shot that became a full one, for a ground line.
            (ShotType.MEDIUM_SHOT, True, True),
            # Bent, it has no knees to crop at: the shot shows it whole.
            (ShotType.MEDIUM_FULL_SHOT, False, True),
            (ShotType.MEDIUM_SHOT, False, False),
        ],
    )
    def test_alone(self, shot: ShotType, whole: bool, over_the_back: bool):
        # So large that the floor is below the panel, and nothing is lowered to rest on it.
        camera = _camera(shot, whole=whole, scale=2.0)
        assert camera.root_y_framed(BENT) == 60 + (300 + 60 * over_the_back) * 2

    def test_on_a_shared_ground(self):
        assert _tops([BENT], whole=True) == (560.0, 560.0)
        assert _tops([BENT], whole=False) == (500.0, 500.0)
        ys = _vertical_placement(
            PAIR, {"a": BENT, "b": BENT}, _camera(ShotType.FULL_SHOT, whole=True)
        )
        # The floor is 560 below the headroom of 60, and the root 200 above the floor.
        assert ys == {"a": 420.0, "b": 420.0}

    def test_the_camera_steps_back_for_the_back(self):
        limit, kept = _ground_line_limit(
            PAIR, {"a": BENT, "b": BENT}, _camera(ShotType.FULL_SHOT, whole=True)
        )
        assert limit == pytest.approx(HEIGHT * (1 - 0.1 - 0.04) / 560)
        assert kept is Retreat.FEET

    def test_in_a_closer_shot_who_is_shorter_is_told_by_the_head(self):
        """With the back it is as tall as the other, and it is its head that must be shown."""
        humped = replace(BENT, rise=300.0)
        limit, kept = _ground_line_limit(
            PAIR, {"a": UPRIGHT, "b": humped}, _camera(ShotType.MEDIUM_SHOT, whole=False)
        )
        # Shown down to the chest, 280 above the floor, under the roomiest headroom: the table's.
        roomiest = max(
            0.1, *(spec.headroom for spec in SHOT_TABLE.values() if spec.crop is not Landmark.FEET)
        )
        assert limit == pytest.approx(HEIGHT * (1 - roomiest) / (700 - 280))
        assert kept is Retreat.SHORTER


class TestTheFloor:
    def test_a_small_pair_is_lowered_to_the_footroom(self):
        camera = _camera(ShotType.FULL_SHOT, whole=True, scale=0.5)
        ys = _vertical_placement(PAIR, {"a": UPRIGHT, "b": UPRIGHT}, camera)
        # The floor 24 above the bottom edge, and the root 370 above it at half size.
        assert ys == pytest.approx({"a": 576 - 185, "b": 576 - 185})

    def test_a_rounding_error_moves_nobody(self):
        camera = _camera(ShotType.FULL_SHOT, whole=True)
        less, more = ROUNDING * HEIGHT / 10, ROUNDING * HEIGHT * 10
        assert camera.drop_to_rest(576 - less, 0.0) == 0.0
        assert camera.drop_to_rest(576 - more, 0.0) == pytest.approx(more, rel=1e-3)

    def test_a_line_on_the_floor_is_no_distance_above_it(self):
        flat = replace(BENT, landmarks={Landmark.HEAD_TOP: 0.0, Landmark.FEET: 100.0})
        assert _shown_down_to(flat, ShotType.MEDIUM_SHOT) == 0.0


class TestALineMissingInTheMiddle:
    def test_the_shot_takes_the_air_of_the_one_that_crops_at_the_next(self):
        chestless = {line: down for line, down in STANDING.items() if line is not Landmark.CHEST}
        figure = replace(UPRIGHT, landmarks=chestless)
        assert framed_as(figure, ShotType.MEDIUM_CLOSE_UP) is ShotType.MEDIUM_SHOT


class TestTheUnitsAFigureIsMeasuredIn:
    @pytest.mark.parametrize("angle", list(CameraAngle))
    def test_a_figure_with_much_below_its_floor_is_as_large_as_standing(self, angle: CameraAngle):
        """However small its units are: here what is below the floor is half of one."""
        tiny = replace(
            BENT,
            landmarks={line: down / 100 for line, down in FOLDED.items()},
            declared={line: down / 100 for line, down in STANDING.items()},
            overhang=0.5,
            reach=0.0,
        )
        standing = HEIGHT * (1 - headroom_for(ShotType.FULL_SHOT, angle) - 0.04) / 7
        assert _whole_limit(tiny, ShotType.FULL_SHOT, angle, HEIGHT, 0.04) == pytest.approx(
            standing
        )


class TestWhatIsRecorded:
    def test_a_camera_names_the_puppet_it_was_given(self):
        def named(name: str | None) -> str:
            return solve_camera(
                UPRIGHT,
                shot=ShotType.FULL_SHOT,
                angle=CameraAngle.EYE_LEVEL,
                panel_height=HEIGHT,
                named=name,
            ).reference

        assert named(None) == "upright"
        assert named("puppets/mine.puppet.yaml") == "puppets/mine.puppet.yaml"

    def test_a_face_is_measured_from_the_root_as_the_body_is(self):
        alice = default_library().get("alice")
        extents = []
        for x in (0.0, 300.0):
            root = Point(x, 500.0)
            posed = resolve(alice, pose="pointing", facing_right=True, scale=1.0, origin=root)
            extents.append(_extent_of(posed, root))
        here, there = extents
        assert (there.face_left, there.face_right) == pytest.approx(
            (here.face_left, here.face_right)
        )
        assert here.left <= here.face_left < here.face_right <= here.right

    def test_three_points_are_a_body_and_two_are_not(self):
        alice = default_library().get("alice")
        posed = resolve(
            alice, pose="pointing", facing_right=True, scale=1.0, origin=Point(0.0, 0.0)
        )
        corners = (Point(0.0, 0.0), Point(10.0, 0.0), Point(0.0, 10.0))
        assert speaker_of(replace(posed, hull=corners)).body == corners
        assert speaker_of(replace(posed, hull=corners[:2])).body == ()


def test_a_candidate_cheaper_by_a_quantum_and_no_more_does_not_win():
    assert cheapest([("first", QUANTUM), ("cheaper", 0.0)]) == "first"
    assert cheapest([("first", 2 * QUANTUM), ("cheaper", 0.0)]) == "cheaper"
