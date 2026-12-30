"""A figure is framed in the pose it takes: `docs/reference/shot_types.md`, "A figure in a pose".

The camera used to read the puppet's standing landmarks whatever the figure did, so somebody
seated hung two heads above the floor at a full shot, and somebody bowing was framed where a
standing head would be. A long or full shot now measures the body as the pose draws it, a closer
one is composed on the head at the size it has standing, and nobody floats. A pose that moves only
the arms is framed exactly as before.

The poses here are this file's own, so that no change to a shipped one moves a test.
"""

from collections import Counter
from collections.abc import Callable
from dataclasses import replace
from itertools import pairwise, permutations
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

import scenet
from scenet.assets import kinematics
from scenet.assets.contract import (
    CORE_POSES,
    DEFAULT_LIBRARY_PATH,
    BodyPlan,
    Landmark,
    PuppetSpec,
    default_library,
)
from scenet.assets.kinematics import ResolvedPuppet, Stature, resolve, solve_pose, stature
from scenet.core import CoreActor, PanelCore
from scenet.frontends.yaml_front import parse_panel
from scenet.geom import BBox, Point
from scenet.ir import CameraAngle, ShotType
from scenet.safe_yaml import load
from scenet.solve.camera import SHOT_TABLE, CameraSolution, Retreat, headroom_for, solve_camera
from scenet.solve.staging import _fit_cast_across_frame, _tops
from tests.strategies import dump
from tests.test_body_plans import _example

ROOT = Path(__file__).resolve().parent.parent

SEATED: dict[str, float] = {"knee_l": -82, "ankle_l": 82, "knee_r": -90, "ankle_r": 90}
#: What each figure here can do beside what its puppet declares. None is a shipped pose.
POSES: dict[str, dict[str, float]] = {
    "on_a_seat": SEATED,
    "striding": {"knee_l": -25, "knee_r": 25},
    "leaping": {"spine": 12, "knee_l": -66, "ankle_l": 74, "knee_r": 30, "ankle_r": 60},
    "kneeling": {"ankle_l": 90, "ankle_r": 90},
    "bowing": {"spine": 80, "head": -20},
    "nodding": {"head": 10},
    "arms_out": {"elbow_l": 90, "elbow_r": -90},
    "flat_out": {"root": 90},
    "upside_down": {"root": 180},
}
SHOTS = list(ShotType)
ANGLES = list(CameraAngle)
HEIGHT = 600.0


def _shipped(name: str) -> dict[str, Any]:
    """A shipped puppet's file, with this module's poses added to its own."""
    data = load((DEFAULT_LIBRARY_PATH / f"{name}.puppet.yaml").read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    data["poses"] = {**data["poses"], **POSES}
    return data


def _rex() -> dict[str, Any]:
    data = load(_example("rex.puppet.yaml"))
    assert isinstance(data, dict)
    return data


def _bust() -> dict[str, Any]:
    """Alice drawn to the waist: nothing of her reaches the feet line she still declares."""
    data = _shipped("alice")
    data["parts"] = [
        part for part in data["parts"] if not str(part.get("to", "")).startswith(("knee", "ankle"))
    ]
    return data


def _with_a_sword() -> dict[str, Any]:
    """Alice with a blade from her hand to below the feet line, and a pose that raises it."""
    data = _shipped("alice")
    data["joints"]["tip"] = {"parent": "wrist_r", "offset": [0, 480]}
    data["parts"].append({"from": "wrist_r", "to": "tip", "width": 8})
    data["poses"]["on_guard"] = {"elbow_r": -150}
    return data


def _small() -> dict[str, Any]:
    """Somebody two and a half heads tall, whose knees are well under half a head from the feet."""
    data = _shipped("alice")
    data["landmarks"] |= {"shoulders": 110, "chest": 130, "waist": 160}
    data["landmarks"] |= {"mid_thigh": 190, "knees": 210, "feet": 250}
    data["joints"] = {
        "root": {"offset": [0, 0]},
        "head": {"parent": "root", "offset": [0, -70]},
    }
    data["parts"] = [{"at": "head", "offset": [0, -40], "radius": 50}]
    for side in "lr":
        data["joints"] |= {
            f"knee_{side}": {"parent": "root", "offset": [0, 50]},
            f"ankle_{side}": {"parent": f"knee_{side}", "offset": [0, 40]},
            f"elbow_{side}": {"parent": "root", "offset": [0, -45]},
            f"wrist_{side}": {"parent": f"elbow_{side}", "offset": [0, 40]},
        }
        data["parts"] += [
            {"from": "root", "to": f"knee_{side}", "width": 20},
            {"from": f"knee_{side}", "to": f"ankle_{side}", "width": 20},
            {"from": f"elbow_{side}", "to": f"wrist_{side}", "width": 10},
        ]
    data["anchors"] = {name: {"joint": "head"} for name in data["anchors"]}
    data["face"] |= {"joint": "head", "offset": [0, -40], "radius": 50}
    data["poses"] = {pose: {} for pose in CORE_POSES[BodyPlan.HUMAN]}
    data["poses"] |= {
        "nodding": {"head": 10},
        "seated": SEATED,
        "walking": {"knee_l": -24, "ankle_l": 8, "knee_r": 20, "ankle_r": 16},
        "shrugging": {"head": 10, "wrist_l": 80, "wrist_r": -80},
        "thinking": {"head": 10, "wrist_r": -140, "wrist_l": -80},
    }
    return data


def _spec(data: dict[str, Any]) -> PuppetSpec:
    return PuppetSpec.model_validate(data)


ALICE, BOB = _spec(_shipped("alice")), _spec(_shipped("bob"))


def _compiled(
    *cast: tuple[dict[str, Any], str],
    shot: ShotType,
    angle: CameraAngle = CameraAngle.EYE_LEVEL,
    width: float = 900,
    grounded: bool = True,
) -> PanelCore:
    """A panel of `(puppet, pose)` members, left to right in the order written."""
    places = {1: ["center"], 2: ["left_third", "right_third"]}[len(cast)]
    names = "ab"[: len(cast)]
    files = {
        f"puppets/{name}.puppet.yaml": dump(data).encode()
        for name, (data, _) in zip(names, cast, strict=True)
    }
    document: dict[str, Any] = {
        "panel": {"size": [width, HEIGHT]},
        "camera": {"shot": shot.value, "angle": angle.value},
        "cast": {
            name: {"reference": f"puppets/{name}.puppet.yaml", "pose": pose, "at": at}
            for name, (_, pose), at in zip(names, cast, places, strict=True)
        },
    }
    if len(cast) == 2:
        document["staging"] = ["a left_of b", *(["a ground_shared_with b"] if grounded else [])]
    return scenet.compile_panel(dump(document), base=files).core


def _lowest(actor: CoreActor) -> float:
    return max(y for _, y in actor.hull)


class TestAPoseThatMovesNeitherHeadNorFeet:
    """Exactly as before: not one digit of a figure that stands may move."""

    @pytest.mark.parametrize("name", sorted(default_library().names()))
    @pytest.mark.parametrize(
        "pose", ["standing_neutral", "arms_crossed", "hands_on_hips", "pointing", "arms_out"]
    )
    def test_it_has_the_landmarks_its_puppet_declares(self, name: str, pose: str):
        puppet = _spec(_shipped(name))
        posed = stature(puppet, pose)
        assert posed.landmarks == puppet.landmarks
        assert posed.root == puppet.landmarks[puppet.root_landmark]

    @pytest.mark.parametrize("shot", SHOTS)
    @pytest.mark.parametrize("angle", ANGLES)
    def test_it_is_framed_as_standing(self, shot: ShotType, angle: CameraAngle):
        def scale(pose: str) -> float:
            return solve_camera(
                stature(ALICE, pose), shot=shot, angle=angle, panel_height=HEIGHT
            ).scale

        assert scale("arms_out") == scale("standing_neutral")

    @pytest.mark.parametrize("angle", ANGLES)
    def test_thick_legs_standing_are_not_limited(self, angle: CameraAngle):
        """The limit on what hangs below the floor never draws a figure smaller than standing."""
        data = _shipped("alice")
        for part in data["parts"]:
            if str(part.get("to", "")).startswith("ankle"):
                part["width"] = 90
        standing = stature(_spec(data), "standing_neutral")
        camera = solve_camera(standing, shot=ShotType.FULL_SHOT, angle=angle, panel_height=HEIGHT)
        headroom = headroom_for(ShotType.FULL_SHOT, angle)
        assert standing.overhang == 45
        assert camera.scale == HEIGHT * (1.0 - headroom - 0.04) / 750


class TestTheTwoNumbersOfAPose:
    def test_somebody_seated_is_as_tall_as_from_their_head_to_their_soles(self):
        """Alice's shins are 190 long, and her hips 340 below the top of her head."""
        posed = stature(ALICE, "on_a_seat")
        assert posed.landmarks[Landmark.HEAD_TOP] == 0
        # The right foot is the lower: its thigh is level, and the left one's rises a little.
        assert posed.landmarks[Landmark.FEET] == pytest.approx(340 + 220 * 0.139173 + 190, abs=1e-3)
        assert posed.root == ALICE.landmarks[Landmark.WAIST]
        assert posed.overhang == pytest.approx(14)

    def test_a_head_that_is_lowered_takes_the_crop_lines_with_it(self):
        """Bowing brings the head down to the waist, and moves no foot."""
        posed = stature(ALICE, "bowing")
        lowered = 750 - posed.landmarks[Landmark.FEET]
        assert lowered > 200
        assert posed.root == pytest.approx(330 - lowered)
        assert posed.landmarks[Landmark.CHIN] == 100

    def test_a_knee_on_the_floor_rests_on_the_line(self):
        """A part that is off the floor when standing has no overhang to keep: it rests there."""
        posed = stature(ALICE, "kneeling")
        # The thigh's round cap, 17 below the knee, which is 10 + 220 below the waist.
        assert posed.landmarks[Landmark.FEET] == pytest.approx(330 + 230 + 17)

    def test_the_floor_is_never_above_the_chin(self):
        for pose in POSES:
            posed = stature(ALICE, pose)
            assert posed.landmarks[Landmark.FEET] >= posed.landmarks[Landmark.CHIN]
        assert stature(ALICE, "upside_down").landmarks[Landmark.FEET] == 100

    def test_a_bust_keeps_the_line_it_declares(self):
        """It is not drawn to its feet, so no pose of its says where the floor is."""
        bust = _spec(_bust())
        assert stature(bust, "on_a_seat").landmarks == bust.landmarks

    def test_a_blade_below_the_feet_does_not_move_the_floor_when_raised(self):
        armed = _spec(_with_a_sword())
        assert stature(armed, "on_guard").landmarks == armed.landmarks

    def test_a_puppet_with_nothing_drawn_keeps_its_landmarks(self):
        data = _shipped("alice")
        data["parts"] = []
        posed = stature(_spec(data), "on_a_seat")
        assert posed.landmarks == ALICE.landmarks

    def test_a_smooth_shape_stands_on_the_curve_it_is_drawn_with(self):
        """A boot's corners reach the line and its curve does not: the curve is what is drawn."""
        data = _shipped("alice")
        data["parts"].append(
            {"at": "ankle_r", "points": [[-20, 0], [40, 0], [0, 40]], "smooth": True}
        )
        posed = stature(_spec(data), "standing_neutral")
        assert 14 < posed.overhang < 40

    @pytest.mark.parametrize("times", [0.002, 100.0], ids=["metres", "pixels"])
    @pytest.mark.parametrize("pose", sorted(POSES))
    def test_the_units_a_puppet_is_drawn_in_change_nothing(self, times: float, pose: str):
        data = _shipped("alice")

        def scaled(value: Any) -> Any:
            if isinstance(value, list):
                return [scaled(each) for each in value]
            return value * times

        data["units_per_head"] *= times
        data["landmarks"] = {key: value * times for key, value in data["landmarks"].items()}
        for joint in data["joints"].values():
            joint["offset"] = scaled(joint["offset"])
        for part in data["parts"]:
            for key in ("width", "radius"):
                if key in part:
                    part[key] *= times
        data["face"]["radius"] *= times
        drawn, plain = stature(_spec(data), pose), stature(ALICE, pose)
        assert list(drawn.landmarks) == list(plain.landmarks)
        for landmark, value in plain.landmarks.items():
            assert drawn.landmarks[landmark] / times == pytest.approx(value, abs=1e-5)


class TestSomebodySeated:
    """The case that started it: feet on the floor, and the face in the panel, at every shot."""

    @pytest.mark.parametrize("shot", SHOTS)
    @pytest.mark.parametrize("angle", ANGLES)
    @pytest.mark.parametrize("name", ["alice", "bob"])
    def test_alone_the_face_is_in_the_panel(self, name: str, shot: ShotType, angle: CameraAngle):
        actor = _compiled((_shipped(name), "on_a_seat"), shot=shot, angle=angle).actor("a")
        assert 0 <= actor.face_exclusion.cy <= HEIGHT
        assert 0 <= actor.face_exclusion.cx <= 900

    @pytest.mark.parametrize("shot", [ShotType.LONG_SHOT, ShotType.FULL_SHOT])
    @pytest.mark.parametrize("pose", ["on_a_seat", "striding", "leaping", "kneeling", "bowing"])
    def test_the_lowest_part_is_at_the_foot_of_the_frame(self, shot: ShotType, pose: str):
        core = _compiled((_shipped("alice"), pose), shot=shot)
        standing = _compiled((_shipped("alice"), "standing_neutral"), shot=shot)
        lowest, before = _lowest(core.actor("a")), _lowest(standing.actor("a"))
        assert lowest <= HEIGHT
        # Where a standing figure's soles are, to within the round end of a leg.
        assert lowest == pytest.approx(before, abs=0.02 * HEIGHT)

    @pytest.mark.parametrize("shot", SHOTS)
    @pytest.mark.parametrize("seated_first", [True, False], ids=["seated-first", "seated-second"])
    def test_beside_somebody_standing_both_are_on_one_floor(
        self, shot: ShotType, seated_first: bool
    ):
        cast = [(_shipped("alice"), "on_a_seat"), (_shipped("alice"), "standing_neutral")]
        core = _compiled(*(cast if seated_first else cast[::-1]), shot=shot)
        seated, standing = (core.actor(name) for name in ("ab" if seated_first else "ba"))
        assert _lowest(seated) == pytest.approx(_lowest(standing), abs=0.02)
        # A seated head is lower than a standing one, by the length of a thigh less its rise.
        # A scale is written to two places.
        scale = seated.transform.scale
        assert seated.face_exclusion.cy - standing.face_exclusion.cy == pytest.approx(
            189.4 * scale, abs=1.0
        )
        for actor in (seated, standing):
            assert 0 <= actor.face_exclusion.cy <= HEIGHT

    def test_with_no_shared_ground_the_heads_are_level(self):
        core = _compiled(
            (_shipped("alice"), "on_a_seat"),
            (_shipped("alice"), "standing_neutral"),
            shot=ShotType.FULL_SHOT,
            grounded=False,
        )
        assert core.actor("a").face_exclusion.cy == core.actor("b").face_exclusion.cy

    def test_a_medium_full_shot_of_them_is_a_full_shot(self):
        """What is below the knees of somebody seated is their shins, so a crop there shows all."""
        medium_full, full, cowboy = (
            _compiled((_shipped("alice"), "on_a_seat"), shot=shot).actor("a").transform.scale
            for shot in (ShotType.MEDIUM_FULL_SHOT, ShotType.FULL_SHOT, ShotType.COWBOY_SHOT)
        )
        assert medium_full == full
        assert cowboy > full


class TestALineTooNearTheFloor:
    """Left out, when the pose brings the floor up to it; not when it is there anyway."""

    @pytest.mark.parametrize("pose", ["nodding", "walking", "shrugging", "thinking"])
    def test_a_small_puppet_on_its_feet_keeps_every_line(self, pose: str):
        small = _spec(_small())
        posed, standing = stature(small, pose), stature(small, "standing_neutral")
        feet = Landmark.FEET
        assert posed.landmarks[feet] < standing.landmarks[feet]
        assert posed.landmarks | {feet: 0} == standing.landmarks | {feet: 0}
        shorter = standing.landmarks[feet] / posed.landmarks[feet]
        assert shorter < 1.05
        for shot in SHOTS:
            was, now = (
                solve_camera(each, shot=shot, angle=CameraAngle.EYE_LEVEL, panel_height=HEIGHT)
                for each in (standing, posed)
            )
            whole = shot in (ShotType.LONG_SHOT, ShotType.FULL_SHOT)
            # A slanted shin goes a little further below the floor, so it may gain less.
            assert was.scale <= now.scale <= was.scale * (shorter + 1e-9 if whole else 1)

    def test_a_seat_takes_away_its_knees_and_thighs(self):
        small = _spec(_small())
        gone = set(small.landmarks) - set(stature(small, "seated").landmarks)
        assert gone == {Landmark.KNEES, Landmark.MID_THIGH}

    @pytest.mark.parametrize("above", [0.0, 1e-9, 1.0])
    def test_a_line_all_but_on_the_feet_line_stays_when_standing(self, above: float):
        """A floor no pose moved leaves none out, even one with nothing below it."""
        spec = ALICE.model_copy(
            update={"landmarks": ALICE.landmarks | {Landmark.KNEES: 750.0 - above}}
        )
        assert stature(spec, "standing_neutral").landmarks == spec.landmarks

    @pytest.mark.parametrize("angle", ANGLES)
    @pytest.mark.parametrize("shot", SHOTS)
    @pytest.mark.parametrize("name", ["alice", "small"])
    def test_sitting_down_slowly_steps_once(self, name: str, shot: ShotType, angle: CameraAngle):
        """The figure grows as it folds, but for one step back where the shot loses its line."""
        data = _small() if name == "small" else _shipped(name)
        data["poses"] |= {
            f"at_{turn}": {"knee_l": -turn, "ankle_l": turn, "knee_r": -turn, "ankle_r": turn}
            for turn in range(91)
        }
        spec = _spec(data)
        crops, scales = [], []
        for turn in range(91):
            posed = stature(spec, f"at_{turn}")
            crops.append(posed.crop_landmark(SHOT_TABLE[shot].crop))
            scales.append(solve_camera(posed, shot=shot, angle=angle, panel_height=HEIGHT).scale)
        steps = [turn for turn, (one, two) in enumerate(pairwise(crops)) if one is not two]
        assert len(steps) <= 1
        for turn, (one, two) in enumerate(pairwise(scales)):
            assert turn in steps or one <= two

    @pytest.mark.parametrize("pose", ["flat_out", "upside_down"])
    def test_somebody_as_long_as_they_are_tall_keeps_every_line(self, pose: str):
        """A closer shot of them leaves out as much as it does when they stand."""
        assert set(stature(ALICE, pose).landmarks) == set(Landmark)


#: Alice with her arms taken off: what of her a shot of the whole figure frames.
ARMLESS = ALICE.model_copy(
    update={
        "parts": tuple(
            part
            for part in ALICE.parts
            if not str(getattr(part, "to_joint", "")).startswith(("elbow", "wrist"))
        )
    }
)
_TURN = st.integers(min_value=-180, max_value=180)
_ANY_POSE = st.fixed_dictionaries({}, optional=dict.fromkeys(sorted(ALICE.joints), _TURN))
WHOLE = (ShotType.LONG_SHOT, ShotType.FULL_SHOT)
CLOSER = [shot for shot in SHOTS if shot not in WHOLE]


def _camera(
    posed: Stature, shot: ShotType, angle: CameraAngle = CameraAngle.EYE_LEVEL
) -> CameraSolution:
    return solve_camera(posed, shot=shot, angle=angle, panel_height=HEIGHT)


def _span(puppet: PuppetSpec, pose: str, camera: CameraSolution, root_y: float) -> BBox:
    return resolve(
        puppet, pose=pose, facing_right=True, scale=camera.scale, origin=Point(0.0, root_y)
    ).bounds


@settings(max_examples=150, deadline=None)
@given(pose=_ANY_POSE, angle=st.sampled_from(ANGLES), shot=st.sampled_from(WHOLE))
def test_the_body_is_in_the_panel_in_any_pose(
    pose: dict[str, int], angle: CameraAngle, shot: ShotType
):
    poses = {**ALICE.poses, "any": pose}
    alice, armless = (puppet.model_copy(update={"poses": poses}) for puppet in (ALICE, ARMLESS))
    posed = stature(alice, "any")
    camera = _camera(posed, shot, angle)
    root = camera.root_y_framed(posed)
    body = _span(armless, "any", camera, root)
    assert body.y >= camera.head_top_y - 1e-3
    assert body.bottom <= HEIGHT + 1e-3
    drawn = _span(alice, "any", camera, root)
    # The arms are in too, unless the figure is as small as it is standing at a full shot.
    standing = _camera(stature(alice, "standing_neutral"), ShotType.FULL_SHOT, angle)
    assert (drawn.y >= -1e-3 and drawn.bottom <= HEIGHT + 1e-3) or (camera.scale <= standing.scale)


def _armed(shins: int, blade: int, pose: dict[str, float]) -> PuppetSpec:
    """Alice with shins this wide and a blade this long, in a pose called `any`."""
    data = _shipped("alice")
    for part in data["parts"]:
        if str(part.get("to", "")).startswith("ankle"):
            part["width"] = shins
    data["joints"]["tip"] = {"parent": "wrist_r", "offset": [0, blade]}
    data["parts"].append({"from": "wrist_r", "to": "tip", "width": 8})
    data["poses"]["any"] = pose
    return _spec(data)


@settings(max_examples=150, deadline=None)
@given(
    shins=st.integers(8, 100),
    blade=st.integers(1, 480),
    pose=_ANY_POSE,
    angle=st.sampled_from(ANGLES),
    shot=st.sampled_from(WHOLE),
)
def test_a_figure_larger_than_standing_is_clear_of_the_frame(
    shins: int, blade: int, pose: dict[str, float], angle: CameraAngle, shot: ShotType
):
    """Rule 3: all that is drawn is 0.01 of the panel from its top and bottom."""
    armed = _armed(shins, blade, pose)
    posed = stature(armed, "any")
    camera = _camera(posed, shot, angle)
    drawn = _span(armed, "any", camera, camera.root_y_framed(posed))
    standing = _camera(stature(armed, "standing_neutral"), ShotType.FULL_SHOT, angle)
    clear = HEIGHT * 0.01 - 1e-3
    assert (drawn.y >= clear and drawn.bottom <= HEIGHT - clear) or (camera.scale <= standing.scale)


@pytest.mark.parametrize(("shins", "blade", "pose"), [(40, 1, "sitting"), (48, 300, "running")])
def test_thick_legs_and_a_long_blade_are_clear_of_the_frame(shins: int, blade: int, pose: str):
    """Both were once within 2 units of the frame."""
    armed = _armed(shins, blade, dict(ALICE.poses[pose]))
    posed = stature(armed, "any")
    camera = _camera(posed, ShotType.FULL_SHOT)
    drawn = _span(armed, "any", camera, camera.root_y_framed(posed))
    assert drawn.y >= HEIGHT * 0.01 - 1e-6
    assert drawn.bottom <= HEIGHT * 0.99 + 1e-6


class TestAShotOfTheWholeFigure:
    """Rule 3: it measures the body, not from the head to the floor."""

    @pytest.mark.parametrize("angle", ANGLES)
    @pytest.mark.parametrize("shot", WHOLE)
    def test_somebody_lying_down_is_the_size_they_are_standing(
        self, shot: ShotType, angle: CameraAngle
    ):
        lying, standing = (stature(ALICE, pose) for pose in ("flat_out", "standing_neutral"))
        assert lying.length == standing.length == 750
        assert _camera(lying, shot, angle).scale == _camera(standing, shot, angle).scale

    def test_a_handstand_is_measured_to_the_feet(self):
        """Her soles are up, 750 above the top of her head, and their round caps 14 more."""
        posed = stature(ALICE, "upside_down")
        assert posed.landmarks[Landmark.FEET] == 100
        assert posed.rise == pytest.approx(750 - 100 + 14)
        assert posed.length == pytest.approx(750 + 14)

    def test_raised_arms_are_no_part_of_the_body(self):
        data = _shipped("alice")
        data["poses"]["hands_up"] = {"elbow_l": 180, "elbow_r": 180}
        posed, standing = (stature(_spec(data), pose) for pose in ("hands_up", "standing_neutral"))
        assert posed.rise == standing.rise == standing.reach == 0
        assert posed.reach > 50
        assert _camera(posed, ShotType.FULL_SHOT).scale == (
            _camera(standing, ShotType.FULL_SHOT).scale
        )

    def test_arms_raised_from_a_crouch_make_it_smaller(self):
        """There is room to spare: the hands are kept in, and she is still larger than standing."""
        data = _shipped("alice")
        crouch = {"knee_l": -120, "ankle_l": 120, "knee_r": -120, "ankle_r": 120}
        data["poses"] |= {"low": crouch, "reaching": {**crouch, "elbow_l": 180, "elbow_r": 180}}
        spec = _spec(data)
        low, reaching, standing = (
            _camera(stature(spec, pose), ShotType.FULL_SHOT).scale
            for pose in ("low", "reaching", "standing_neutral")
        )
        assert standing < reaching < low

    def test_ears_above_the_head_top_count_for_nothing(self):
        data = _shipped("alice")
        data["parts"].append({"at": "neck", "points": [[-10, -80], [10, -80], [0, -180]]})
        assert stature(_spec(data), "standing_neutral").rise == 0
        assert stature(_spec(data), "nodding").reach < 5


class TestACloserShot:
    """Rule 4: it is composed on the head, at the size it has standing."""

    @pytest.mark.parametrize("angle", ANGLES)
    @pytest.mark.parametrize("shot", CLOSER)
    @pytest.mark.parametrize("pose", ["flat_out", "upside_down", "bowing"])
    def test_it_is_the_size_it_is_standing(self, pose: str, shot: ShotType, angle: CameraAngle):
        posed, standing = (stature(ALICE, each) for each in (pose, "standing_neutral"))
        if SHOT_TABLE[shot].crop in posed.landmarks:
            assert _camera(posed, shot, angle).scale == _camera(standing, shot, angle).scale

    @pytest.mark.parametrize("shot", [ShotType.LONG_SHOT, *CLOSER])
    def test_a_lone_figure_lying_down_rests_on_the_floor(self, shot: ShotType):
        """At the two closest shots the head alone reaches lower."""
        posed = stature(ALICE, "flat_out")
        camera = _camera(posed, shot)
        floor = camera.ground_y_of(posed, camera.root_y_framed(posed))
        full = SHOT_TABLE[ShotType.FULL_SHOT].footroom
        footroom = SHOT_TABLE[shot].footroom if shot in WHOLE else full
        assert floor >= HEIGHT * (1 - footroom) - 1e-6
        if shot not in (ShotType.BIG_CLOSE_UP, ShotType.EXTREME_CLOSE_UP):
            assert floor == pytest.approx(HEIGHT * (1 - footroom))
            head = _compiled((_shipped("alice"), "flat_out"), shot=shot).actor("a")
            middle, radius = head.face_exclusion.cy, 50 * head.transform.scale
            assert 0 <= middle - radius <= middle + radius <= HEIGHT


class TestNobodyFloats:
    """Rule 5."""

    def test_a_figure_that_retreats_for_the_width_stands_at_the_foot_of_the_panel(self):
        core = _compiled((_shipped("alice"), "arms_out"), shot=ShotType.FULL_SHOT, width=300)
        actor = core.actor("a")
        assert actor.transform.scale < 0.7
        assert _lowest(actor) == pytest.approx(HEIGHT * 0.96 + 14 * actor.transform.scale, abs=0.1)

    def test_what_is_below_the_floor_is_in_the_panel(self):
        """Round caps of 45, larger than the footroom at a close-up, hold the floor up."""
        data = _shipped("alice")
        for part in data["parts"]:
            if str(part.get("to", "")).startswith("ankle"):
                part["width"] = 90
        posed = stature(_spec(data), "flat_out")
        camera = _camera(posed, ShotType.MEDIUM_SHOT)
        floor = camera.ground_y_of(posed, camera.root_y_framed(posed))
        assert posed.overhang * camera.scale > HEIGHT * 0.04
        # And clear of the frame, by a hundredth of the panel.
        assert floor + posed.overhang * camera.scale == pytest.approx(HEIGHT * 0.99)

    def test_beside_others_it_is_no_lower_than_its_own_feet_would_be(self):
        """A long thin panel: the second is lying down, on no ground they share."""
        core = _compiled(
            (_shipped("bob"), "standing_neutral"),
            (_shipped("alice"), "flat_out"),
            shot=ShotType.FULL_SHOT,
            width=3000,
            grounded=False,
        )
        lying = core.actor("b")
        head_top = HEIGHT * SHOT_TABLE[ShotType.FULL_SHOT].headroom
        feet = head_top + 750 * lying.transform.scale
        assert feet < HEIGHT * 0.96 - 10
        # The widest of what is on the floor is her head, which rests on it with no overhang.
        assert _lowest(lying) == pytest.approx(feet, abs=0.02 * HEIGHT)


def _turning(joints: Callable[[int], dict[str, float]], end: int) -> list[Stature]:
    """Alice at every degree of a movement from standing."""
    poses = {f"at_{turn}": joints(turn) for turn in range(end + 1)}
    alice = ALICE.model_copy(update={"poses": {**ALICE.poses, **poses}})
    return [stature(alice, pose) for pose in poses]


def _rolling(turn: int) -> dict[str, float]:
    return {"root": turn}


def _bending(turn: int) -> dict[str, float]:
    return {"spine": turn}


def _sitting(turn: int) -> dict[str, float]:
    return {"knee_l": -turn, "ankle_l": turn, "knee_r": -turn, "ankle_r": turn}


class TestNoPoseMakesThePictureJump:
    """Degree by degree, but for one step where a closer shot becomes the full shot."""

    @pytest.mark.parametrize("angle", ANGLES)
    @pytest.mark.parametrize("shot", SHOTS)
    @pytest.mark.parametrize(
        ("joints", "end"),
        [(_rolling, 180), (_bending, 180), (_sitting, 90)],
        ids=["rolling", "bending", "sitting-down"],
    )
    def test_alone(
        self,
        joints: Callable[[int], dict[str, float]],
        end: int,
        shot: ShotType,
        angle: CameraAngle,
    ):
        figures = _turning(joints, end)
        crops = [posed.crop_landmark(SHOT_TABLE[shot].crop) for posed in figures]
        scales = [_camera(posed, shot, angle).scale for posed in figures]
        for (one, two), (was, now) in zip(pairwise(scales), pairwise(crops), strict=True):
            assert max(one, two) / min(one, two) < (1.03 if was is now else 1.14)

    @pytest.mark.parametrize("shot", SHOTS)
    @pytest.mark.parametrize("seated_first", [True, False], ids=["seated-first", "seated-second"])
    def test_sitting_down_beside_somebody_standing(self, shot: ShotType, seated_first: bool):
        standing = stature(BOB, "standing_neutral")
        scales = []
        for posed in _turning(_sitting, 90):
            pair = [posed, standing] if seated_first else [standing, posed]
            scales.append(_beside(*pair, shot=shot).scale)
        for one, two in pairwise(scales):
            assert max(one, two) / min(one, two) < 1.06


def _beside(
    *figures: Stature, shot: ShotType, angle: CameraAngle = CameraAngle.EYE_LEVEL
) -> CameraSolution:
    """The camera for figures on one ground line, in a panel wide enough for them."""
    names = "abc"[: len(figures)]
    cast = ", ".join(f"{name}: {{reference: alice, at: center}}" for name in names)
    staging = ", ".join(
        f"{one} left_of {two}, {one} ground_shared_with {two}" for one, two in pairwise(names)
    )
    panel = parse_panel(
        f"panel: {{size: [9000, {HEIGHT:.0f}]}}\n"
        f"camera: {{shot: {shot.value}, angle: {angle.value}}}\n"
        f"cast: {{{cast}}}\n"
        f"staging: [{staging}]\n"
    )
    return _fit_cast_across_frame(
        panel,
        dict.fromkeys(names, ALICE),
        dict(zip(names, figures, strict=True)),
        _camera(figures[0], shot, angle),
    )


def _for_the_feet(camera: CameraSolution) -> bool:
    """Whether it retreats for the feet by more than two ways of computing one height differ."""
    return camera.pullback < 1 - 1e-9 and camera.retreated_for is Retreat.FEET


class TestTwoOnOneGround:
    """Rule 6."""

    @pytest.mark.parametrize("shot", CLOSER)
    @pytest.mark.parametrize("seated_first", [True, False], ids=["seated-first", "seated-second"])
    def test_somebody_seated_is_shown_to_the_line_of_the_next_closer_shot(
        self, shot: ShotType, seated_first: bool
    ):
        cast = [(_shipped("alice"), "on_a_seat"), (_shipped("bob"), "standing_neutral")]
        core = _compiled(*(cast if seated_first else cast[::-1]), shot=shot)
        seated = core.actor("a" if seated_first else "b")
        lines = list(Landmark)
        promised = lines[max(lines.index(SHOT_TABLE[shot].crop) - 1, lines.index(Landmark.CHIN))]
        posed = stature(ALICE, "on_a_seat")
        down = posed.landmarks[posed.crop_landmark(promised)]
        # Her head's centre is 50 below its top.
        shown = seated.face_exclusion.cy + (down - 50) * seated.transform.scale
        assert shown <= HEIGHT + 0.5

    @pytest.mark.parametrize("shot", CLOSER)
    def test_who_is_written_first_changes_little(self, shot: ShotType):
        seated, standing = stature(ALICE, "on_a_seat"), stature(BOB, "standing_neutral")
        one, two = (
            _beside(*pair, shot=shot).scale for pair in ((seated, standing), (standing, seated))
        )
        assert max(one, two) / min(one, two) < 1.12

    @pytest.mark.parametrize("shot", CLOSER)
    def test_a_line_further_back_than_a_full_shot_is_the_full_shot(self, shot: ShotType):
        """Somebody lying down has their whole body near the floor, far below a standing head."""
        lying, tall = stature(ALICE, "flat_out"), stature(BOB, "standing_neutral")
        full = _beside(tall, lying, shot=ShotType.FULL_SHOT)
        camera = _beside(tall, lying, shot=shot)
        assert camera.scale >= full.scale
        if camera.scale == full.scale:
            assert camera.whole
            assert (camera.headroom, camera.footroom) == (full.headroom, full.footroom)
            assert camera.shot is shot
            assert camera.retreated_for is Retreat.SHORTER

    def test_the_medium_full_shot_of_somebody_lying_beside_somebody_standing_is_full(self):
        lying, tall = stature(ALICE, "flat_out"), stature(BOB, "standing_neutral")
        assert _beside(tall, lying, shot=ShotType.MEDIUM_FULL_SHOT).whole

    @pytest.mark.parametrize("angle", ANGLES)
    @pytest.mark.parametrize("pose", ["standing_neutral", *POSES])
    @pytest.mark.parametrize("posed_first", [True, False], ids=["posed-first", "posed-second"])
    def test_a_tighter_shot_never_draws_a_pair_smaller(
        self, pose: str, angle: CameraAngle, posed_first: bool
    ):
        pair = [stature(ALICE, pose), stature(BOB, "standing_neutral")]
        cast = pair if posed_first else pair[::-1]
        scales = [_beside(*cast, shot=shot, angle=angle).scale for shot in SHOTS]
        assert scales == sorted(scales)


SMALL = _spec(_small())


class TestTheFirstMemberCounts:
    """As tall as it is beside each of the others when both stand, so an order changes little."""

    @pytest.mark.parametrize("angle", ANGLES)
    @pytest.mark.parametrize("pose", ["standing_neutral", *POSES])
    @pytest.mark.parametrize("shot", WHOLE)
    def test_a_pair_in_one_pose_retreats_for_the_feet_only_as_it_does_standing(
        self, shot: ShotType, pose: str, angle: CameraAngle
    ):
        """Whichever is first. At a low angle Bob's head already needs it when both stand."""
        for pair in permutations((ALICE, BOB)):
            posed, stood = (
                _beside(*(stature(each, taken) for each in pair), shot=shot, angle=angle)
                for taken in (pose, "standing_neutral")
            )
            assert _for_the_feet(stood) or not _for_the_feet(posed)
            assert _for_the_feet(stood) == (
                shot is ShotType.FULL_SHOT and angle is CameraAngle.LOW and pair[0] is ALICE
            )

    @pytest.mark.parametrize("pose", ["standing_neutral", *POSES])
    @pytest.mark.parametrize("shot", CLOSER[:-2])
    def test_a_pair_in_one_pose_retreats_the_same_in_either_order(self, shot: ShotType, pose: str):
        """Not at the two closest, where the order counts for people who stand, too."""
        one, two = (
            _beside(*(stature(each, pose) for each in pair), shot=shot)
            for pair in permutations((ALICE, BOB))
        )
        assert one.pullback == pytest.approx(two.pullback)

    @pytest.mark.parametrize("shot", CLOSER + list(WHOLE))
    @pytest.mark.parametrize("seated_first", [True, False], ids=["seated-first", "seated-second"])
    def test_somebody_seated_beside_somebody_standing_counts_as_standing(
        self, shot: ShotType, seated_first: bool
    ):
        seated, standing = stature(ALICE, "on_a_seat"), stature(BOB, "standing_neutral")
        pair = [seated, standing] if seated_first else [standing, seated]
        first, tallest = _tops(pair, whole=shot in WHOLE)
        assert (first, tallest) == ((750 if seated_first else 782), 782)

    def test_somebody_seated_counts_by_whom_they_come_nearest_to_beside(self):
        """Beside each of the others in turn, and the largest is taken, to the unit."""
        seated, standing = (stature(ALICE, pose) for pose in ("on_a_seat", "standing_neutral"))
        # Seated too, and 1.8 times her size: 600 taller when both stand.
        tall = replace(
            seated,
            landmarks={line: 1.8 * down for line, down in seated.landmarks.items()},
            declared={line: 1.8 * down for line, down in seated.declared.items()},
            rise=1.8 * seated.rise,
        )
        sits = seated.above_floor(whole=True)
        assert _tops([seated, standing], whole=True) == (750, 750)
        # A back higher than the head counts where the whole figure is shown.
        humped = replace(seated, rise=seated.rise + 60)
        assert _tops([seated, humped], whole=True) == pytest.approx((sits + 60, sits + 60))
        assert _tops([seated, humped], whole=False)[0] == seated.above_floor(whole=False)
        assert _tops([seated, tall], whole=True) == (sits, pytest.approx(1.8 * sits))
        assert _tops([seated, standing, tall], whole=True) == (750, pytest.approx(1.8 * sits))

    def test_two_seated_count_as_they_are(self):
        seated = [stature(each, "on_a_seat") for each in (ALICE, BOB)]
        above = [each.above_floor(whole=True) for each in seated]
        assert above[0] < above[1]
        assert _tops(seated, whole=True) == (above[0], above[1])

    @pytest.mark.parametrize("shot", SHOTS)
    @pytest.mark.parametrize(
        "poses",
        [
            ("on_a_seat", "standing_neutral", "seated"),
            ("on_a_seat", "on_a_seat", "seated"),
            ("flat_out", "on_a_seat", "walking"),
            ("bowing", "upside_down", "nodding"),
        ],
        ids="-".join,
    )
    def test_of_three_only_who_is_first_matters(self, poses: tuple[str, ...], shot: ShotType):
        people = [
            stature(puppet, pose) for puppet, pose in zip((ALICE, BOB, SMALL), poses, strict=True)
        ]
        for first, one, two in permutations(people):
            camera = _beside(first, one, two, shot=shot)
            assert camera == _beside(first, two, one, shot=shot)
            above = [each.above_floor(whole=camera.whole) for each in (first, one, two)]
            counts, tallest = _tops([first, one, two], whole=camera.whole)
            assert above[0] <= counts <= tallest == max(above)
            # The tallest and everybody's feet are in, at a shot of whole figures.
            if camera.whole:
                assert tallest * camera.scale <= HEIGHT * (1 - camera.footroom) + 1e-6

    @pytest.mark.parametrize("angle", ANGLES)
    @pytest.mark.parametrize("pose", ["standing_neutral", *POSES])
    @pytest.mark.parametrize("shot", WHOLE)
    def test_three_in_one_pose_retreat_for_the_feet_only_as_they_do_standing(
        self, shot: ShotType, pose: str, angle: CameraAngle
    ):
        for people in permutations((ALICE, BOB, ALICE)):
            posed = _beside(*(stature(each, pose) for each in people), shot=shot, angle=angle)
            stood = _beside(
                *(stature(each, "standing_neutral") for each in people), shot=shot, angle=angle
            )
            assert _for_the_feet(stood) or not _for_the_feet(posed)


class TestTheLadder:
    """A tighter shot never draws a figure smaller, whatever it is doing."""

    @pytest.mark.parametrize("angle", ANGLES)
    @pytest.mark.parametrize("pose", ["standing_neutral", "nodding", "walking", "seated"])
    def test_of_a_small_person(self, pose: str, angle: CameraAngle):
        posed = stature(_spec(_small()), pose)
        scales = [
            solve_camera(posed, shot=shot, angle=angle, panel_height=HEIGHT).scale for shot in SHOTS
        ]
        assert scales == sorted(scales)

    @pytest.mark.parametrize("angle", ANGLES)
    @pytest.mark.parametrize("name", ["alice", "bob"])
    @pytest.mark.parametrize("pose", ["standing_neutral", *POSES])
    def test_of_a_person(self, name: str, pose: str, angle: CameraAngle):
        posed = stature(_spec(_shipped(name)), pose)
        scales = [
            solve_camera(posed, shot=shot, angle=angle, panel_height=HEIGHT).scale for shot in SHOTS
        ]
        assert scales == sorted(scales)

    @pytest.mark.parametrize("angle", ANGLES)
    @pytest.mark.parametrize("pose", CORE_POSES[BodyPlan.QUADRUPED])
    def test_of_a_dog(self, pose: str, angle: CameraAngle):
        posed = stature(_spec(_rex()), pose)
        scales = [
            solve_camera(posed, shot=shot, angle=angle, panel_height=HEIGHT).scale for shot in SHOTS
        ]
        assert scales == sorted(scales)


@settings(max_examples=150, deadline=None)
@given(
    pose=_ANY_POSE,
    angle=st.sampled_from(ANGLES),
)
def test_any_pose_is_framed_with_its_face_in_and_the_ladder_whole(
    pose: dict[str, int], angle: CameraAngle
):
    puppet = ALICE.model_copy(update={"poses": {**ALICE.poses, "any": pose}})
    posed = stature(puppet, "any")
    down = [posed.landmarks[mark] for mark in (Landmark.HEAD_TOP, Landmark.CHIN, Landmark.FEET)]
    assert down[0] < down[1] <= down[2]
    cameras = [solve_camera(posed, shot=shot, angle=angle, panel_height=HEIGHT) for shot in SHOTS]
    for looser, tighter in pairwise(cameras):
        assert looser.scale <= tighter.scale
    full = cameras[SHOTS.index(ShotType.FULL_SHOT)]
    # What hangs below the floor is in the panel, unless the figure is as small as standing.
    standing = solve_camera(
        stature(puppet, "standing_neutral"),
        shot=ShotType.FULL_SHOT,
        angle=angle,
        panel_height=HEIGHT,
    )
    floor = full.head_top_y + posed.landmarks[Landmark.FEET] * full.scale
    assert floor + posed.overhang * full.scale <= HEIGHT + 1e-6 or full.scale == standing.scale


class TestAFigureIsMeasuredOnce:
    """Counted, not timed: to measure a figure poses it, and a panel resolves it several times."""

    @pytest.fixture
    def posings(self, monkeypatch: pytest.MonkeyPatch) -> list[str]:
        """The pose of each call to `solve_pose`, as it is made."""
        seen: list[str] = []

        def counted(spec: PuppetSpec, pose: str) -> tuple[dict[str, Point], dict[str, float]]:
            seen.append(pose)
            return solve_pose(spec, pose)

        monkeypatch.setattr(kinematics, "solve_pose", counted)
        return seen

    @pytest.mark.parametrize("shot", [ShotType.FULL_SHOT, ShotType.MEDIUM_SHOT])
    def test_two_people_standing(self, posings: list[str], shot: ShotType):
        alice = _shipped("alice")
        _compiled((alice, "standing_neutral"), (alice, "standing_neutral"), shot=shot)
        # Each is measured, then drawn to see its width, its reach, and where it stands.
        assert posings == ["standing_neutral"] * 8

    @pytest.mark.parametrize("shot", [ShotType.FULL_SHOT, ShotType.MEDIUM_SHOT])
    def test_two_people_in_a_pose(self, posings: list[str], shot: ShotType):
        alice = _shipped("alice")
        _compiled((alice, "on_a_seat"), (alice, "on_a_seat"), shot=shot)
        assert Counter(posings) == {"standing_neutral": 2, "on_a_seat": 8}

    @pytest.mark.parametrize("pose", ["standing_neutral", "on_a_seat"])
    def test_what_it_is_given_is_what_it_would_measure(self, pose: str):
        def drawn(measured: Stature | None) -> ResolvedPuppet:
            return resolve(
                ALICE,
                pose=pose,
                facing_right=True,
                scale=2.0,
                origin=Point(0.0, 0.0),
                measured=measured,
            )

        assert drawn(stature(ALICE, pose)) == drawn(None)
