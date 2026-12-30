"""Body plans and profile faces: a puppet that is not a person seen from the front (#462).

A puppet says what kind of body it has, `human` by default or `quadruped`, and the plan decides
which landmarks it must declare and which core poses it must have. A shot that names a landmark
the puppet does not declare crops at the next declared one below: it shows more, never less, and
is still a crop line plus a headroom in head heights. A face says how it is seen, `front` by
default or `profile`; only a front face must come in pairs, and a profile face's brows turn the
way the figure faces.

Every puppet written before either existed means what it meant: no key is required that was
not, and nothing a human puppet compiles to moves.
"""

import re
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

import scenet
from scenet.assets.contract import (
    CORE_POSES,
    DEFAULT_POSE,
    REQUIRED_LANDMARKS,
    BodyPlan,
    FaceView,
    Landmark,
    PuppetFileError,
    PuppetSpec,
    default_library,
    load_puppet,
    load_puppet_file,
)
from scenet.assets.kinematics import stature
from scenet.core import FaceStroke, PanelCore
from scenet.ir import ShotType
from scenet.safe_yaml import load
from scenet.schema import puppet_schema
from scenet.solve.camera import SHOT_TABLE, framed_as, visible_height
from tests.cores import drawn
from tests.strategies import dump

ROOT = Path(__file__).parent.parent
CONTRACT = ROOT / "docs" / "reference" / "asset_contract.md"
REX_PATH = "puppets/rex.puppet.yaml"
SIDE_PATH = "puppets/side.puppet.yaml"

#: Puppet files in the tree that are broken on purpose, to test the finding they give.
BROKEN = frozenset({"tests/finding_corpus/puppets/broken.puppet.yaml"})


def _example(name: str) -> str:
    """The puppet file the asset contract shows under this caption."""
    source = CONTRACT.read_text(encoding="utf-8")
    caption = rf"```\{{code-block\}} yaml\n:caption: {re.escape(name)}\n\n(.*?)```"
    block = re.search(caption, source, re.DOTALL)
    assert block is not None, name
    return block.group(1)


def _data(name: str) -> dict[str, Any]:
    loaded = load(_example(name))
    assert isinstance(loaded, dict)
    return loaded


def _rex() -> dict[str, Any]:
    return _data("rex.puppet.yaml")


def _side() -> dict[str, Any]:
    return _data("side.puppet.yaml")


def _compile(path: str, text: str, member: str, *, panel: str = "") -> PanelCore:
    source = f"{panel}cast: {{a: {{reference: {path}, {member}}}}}\n"
    return scenet.compile_panel(source, base={path: text.encode()}).core


def _refusal(data: dict[str, Any]) -> PuppetFileError:
    """The fault a puppet file of this data is, located at its key in the file."""
    with pytest.raises(PuppetFileError) as caught:
        load_puppet_file(REX_PATH, {REX_PATH: dump(data).encode()})
    return caught.value


def _committed_puppet_files() -> list[str]:
    return sorted(
        path.relative_to(ROOT).as_posix()
        for pattern in ("*.puppet.yaml", "*.puppet.json")
        for path in ROOT.rglob(pattern)
        if not any(
            part.startswith(".") or part in {"node_modules", "_build"}
            for part in path.relative_to(ROOT).parts
        )
    )


class TestEveryPuppetWrittenBeforeLoadsUnchanged:
    @pytest.mark.parametrize(
        "path", [path for path in _committed_puppet_files() if path not in BROKEN]
    )
    def test_a_committed_puppet_file_is_a_human_seen_from_the_front(self, path: str):
        puppet = load_puppet(ROOT / path)
        assert puppet.body_plan is BodyPlan.HUMAN
        assert puppet.face.view is FaceView.FRONT

    def test_there_are_files_to_load(self):
        assert len(_committed_puppet_files()) >= 4

    @pytest.mark.parametrize("name", sorted(default_library().names()))
    @pytest.mark.parametrize("shot", list(ShotType))
    def test_a_human_crops_where_the_shot_says(self, name: str, shot: ShotType):
        puppet = default_library().get(name)
        standing = stature(puppet, DEFAULT_POSE)
        crop = SHOT_TABLE[shot].crop
        assert standing.crop_landmark(crop) is crop
        assert standing.landmarks[standing.crop_landmark(crop)] == puppet.landmarks[crop]

    def test_neither_key_is_written_back(self):
        """A model dump of a puppet that left both out does not grow them unasked."""
        puppet = default_library().get("alice")
        dumped = puppet.model_dump(mode="json", by_alias=True, exclude_defaults=True)
        assert "body_plan" not in dumped
        assert "view" not in dumped["face"]


class TestLandmarksByPlan:
    def test_each_plan_requires_its_own(self):
        assert REQUIRED_LANDMARKS[BodyPlan.HUMAN] == tuple(Landmark)
        assert REQUIRED_LANDMARKS[BodyPlan.QUADRUPED] == (
            Landmark.HEAD_TOP,
            Landmark.EYES,
            Landmark.CHIN,
            Landmark.FEET,
        )

    def test_a_human_still_needs_all_nine(self):
        human = _rex()
        del human["body_plan"]
        fault = _refusal(human)
        assert "missing landmarks" in str(fault)
        assert fault.inner == ("landmarks",)

    def test_a_quadruped_needs_its_four(self):
        dog = _rex()
        del dog["landmarks"]["chin"]
        fault = _refusal(dog)
        assert "missing landmarks ['chin']" in str(fault)
        assert "a quadruped declares head_top, eyes, chin and feet" in str(fault)
        assert fault.inner == ("landmarks",)

    def test_what_it_declares_still_increases_downward(self):
        dog = _rex()
        dog["landmarks"]["shoulders"] = 90
        fault = _refusal(dog)
        assert "must increase downward" in str(fault)
        assert fault.inner == ("landmarks", "shoulders")

    def test_its_root_sits_at_a_landmark_it_declares(self):
        dog = _rex()
        del dog["root_landmark"]
        fault = _refusal(dog)
        assert "root_landmark 'waist'" in str(fault)
        assert fault.inner == ("root_landmark",)

    def test_an_unknown_plan_is_refused(self):
        with pytest.raises(ValueError, match="body_plan"):
            PuppetSpec.model_validate({**_rex(), "body_plan": "bird"})


def _fallback_table() -> dict[ShotType, tuple[Landmark, Landmark]]:
    """The asset contract's table: each shot, the landmark it names, where a quadruped crops."""
    source = CONTRACT.read_text(encoding="utf-8")
    rows = re.findall(r"^\| `([a-z_]+)` \| `([a-z_]+)` \| `([a-z_]+)` \|$", source, re.MULTILINE)
    return {ShotType(shot): (Landmark(names), Landmark(crops)) for shot, names, crops in rows}


class TestAShotCropsAtTheNextLandmarkBelow:
    @pytest.mark.parametrize("name", sorted(default_library().names()))
    def test_a_person_is_framed_by_the_shot_asked_for(self, name: str):
        puppet = stature(default_library().get(name), DEFAULT_POSE)
        assert [framed_as(puppet, shot) for shot in ShotType] == list(ShotType)

    def test_a_fallback_borrows_the_air_of_the_tightest_shot_cropping_there(self):
        rex = stature(PuppetSpec.model_validate(_rex()), DEFAULT_POSE)
        assert framed_as(rex, ShotType.MEDIUM_SHOT) is ShotType.FULL_SHOT
        assert framed_as(rex, ShotType.LONG_SHOT) is ShotType.LONG_SHOT
        assert framed_as(rex, ShotType.CLOSE_UP) is ShotType.CLOSE_UP
        four = _rex()
        del four["landmarks"]["shoulders"]
        four["root_landmark"] = "chin"
        plain = stature(PuppetSpec.model_validate(four), DEFAULT_POSE)
        assert framed_as(plain, ShotType.CLOSE_UP) is ShotType.FULL_SHOT

    @pytest.mark.parametrize("angle", ["low", "eye_level", "high"])
    def test_the_angle_scales_the_borrowed_headroom(self, angle: str):
        borrowed = _rex_at(ShotType.MEDIUM_SHOT, angle).camera
        own = _rex_at(ShotType.FULL_SHOT, angle).camera
        assert borrowed is not None
        assert own is not None
        assert (borrowed.headroom, borrowed.footroom, borrowed.scale) == (
            own.headroom,
            own.footroom,
            own.scale,
        )
        assert borrowed.shot == "medium_shot"

    def test_the_reference_table_is_what_a_quadruped_of_four_gets(self):
        four = _rex()
        del four["landmarks"]["shoulders"]
        four["root_landmark"] = "chin"
        puppet = PuppetSpec.model_validate(four)
        standing = stature(puppet, DEFAULT_POSE)
        table = _fallback_table()
        assert set(table) == set(ShotType)
        for shot, (names, crops) in table.items():
            assert SHOT_TABLE[shot].crop is names
            assert standing.crop_landmark(names) is crops
            assert visible_height(standing, shot) == puppet.landmarks[crops]

    def test_a_declared_landmark_is_its_own_crop(self):
        rex = stature(PuppetSpec.model_validate(_rex()), DEFAULT_POSE)
        assert rex.crop_landmark(Landmark.SHOULDERS) is Landmark.SHOULDERS
        assert rex.crop_landmark(Landmark.CHEST) is Landmark.FEET
        assert rex.landmarks[rex.crop_landmark(Landmark.CHEST)] == 320

    def test_it_never_shows_less(self):
        rex = stature(PuppetSpec.model_validate(_rex()), DEFAULT_POSE)
        order = list(Landmark)
        for landmark in Landmark:
            crops = rex.crop_landmark(landmark)
            assert crops in rex.landmarks
            assert order.index(crops) >= order.index(landmark)


def _inside(core: PanelCore, x: float, y: float) -> bool:
    return 0 <= x <= core.width and 0 <= y <= core.height


def _rex_at(shot: ShotType, angle: str = "eye_level") -> PanelCore:
    return _compile(
        REX_PATH,
        _example("rex.puppet.yaml"),
        "expression: happy",
        panel=f"camera: {{shot: {shot.value}, angle: {angle}}}\n",
    )


_REX_STANDING = stature(PuppetSpec.model_validate(_rex()), DEFAULT_POSE)
#: The shots that crop Rex at its feet: those that name `feet`, and those that name a
#: landmark it leaves out above them.
AT_FEET = [
    shot for shot in ShotType if _REX_STANDING.crop_landmark(SHOT_TABLE[shot].crop) is Landmark.FEET
]


class TestAQuadrupedCompiles:
    @pytest.mark.parametrize("shot", list(ShotType))
    def test_at_every_shot_with_its_face_centre_in_the_panel(self, shot: ShotType):
        core = _rex_at(shot)
        face = core.actor("a").face_exclusion
        assert _inside(core, face.cx, face.cy)

    @pytest.mark.parametrize("shot", AT_FEET)
    @pytest.mark.parametrize("pose", CORE_POSES[BodyPlan.QUADRUPED])
    @pytest.mark.parametrize("angle", ["low", "eye_level", "high"])
    @pytest.mark.parametrize("size", [(1000, 1000), (1200, 300), (300, 1200)])
    @pytest.mark.parametrize("facing", ["left", "right"])
    def test_whole_at_every_shot_that_crops_it_at_its_feet(
        self, shot: ShotType, pose: str, angle: str, size: tuple[int, int], facing: str
    ):
        """Every core pose keeps the drawing at or above the feet line, so all of it is in."""
        core = _compile(
            REX_PATH,
            _example("rex.puppet.yaml"),
            f"pose: {pose}, facing: {facing}",
            panel=f"panel: {{size: [{size[0]}, {size[1]}]}}\n"
            f"camera: {{shot: {shot.value}, angle: {angle}}}\n",
        )
        assert all(_inside(core, x, y) for x, y in core.actor("a").hull)

    def test_those_shots_are_the_ones_the_table_says(self):
        assert AT_FEET == [
            ShotType.LONG_SHOT,
            ShotType.FULL_SHOT,
            ShotType.MEDIUM_FULL_SHOT,
            ShotType.COWBOY_SHOT,
            ShotType.MEDIUM_SHOT,
            ShotType.MEDIUM_CLOSE_UP,
        ]

    def test_its_scale_never_decreases_down_the_ladder(self):
        scales = [_rex_at(shot).actor("a").transform.scale for shot in ShotType]
        assert scales == sorted(scales)

    @pytest.mark.parametrize("pose", CORE_POSES[BodyPlan.QUADRUPED])
    @pytest.mark.parametrize("facing", ["left", "right"])
    def test_in_every_core_pose_either_way(self, pose: str, facing: str):
        core = _compile(REX_PATH, _example("rex.puppet.yaml"), f"pose: {pose}, facing: {facing}")
        assert core.actor("a").pose == pose

    def test_a_wide_one_at_full_shot_stays_inside_a_narrow_panel(self):
        long = _rex()
        long["name"] = "dachshund"
        long["joints"]["hip"]["offset"] = [-420, 0]
        text = dump(long)
        core = _compile(
            "puppets/long.puppet.yaml",
            text,
            "at: center",
            panel="panel: {size: [240, 600]}\ncamera: {shot: full_shot}\n",
        )
        xs = [x for x, _ in core.actor("a").hull]
        ys = [y for _, y in core.actor("a").hull]
        assert min(xs) >= 0
        assert max(xs) <= core.width
        assert min(ys) >= 0
        assert max(ys) <= core.height


class TestALoneFigureAShotFramesWhole:
    """A shot that crops a figure at its feet shows all of it, so a lone one is fitted."""

    @pytest.mark.parametrize(("shot", "fitted"), [("full_shot", True), ("close_up", False)])
    def test_a_person_wider_than_a_narrow_panel(self, shot: str, fitted: bool):
        result = scenet.compile_panel(
            "panel: {size: [150, 600]}\n"
            f"camera: {{shot: {shot}}}\n"
            "cast: {a: {reference: alice, pose: pointing}}\n"
        )
        xs = [x for x, _ in result.core.actors[0].hull]
        assert (min(xs) >= 0 and max(xs) <= result.core.width) is fitted
        camera = result.core.camera
        assert camera is not None
        assert (camera.pullback < 1) is fitted
        assert any("camera retreated" in note.message for note in result.notes) is fitted


class TestProfileFaces:
    def test_the_example_compiles(self):
        core = _compile(SIDE_PATH, _example("side.puppet.yaml"), "expression: angry")
        assert {mark.id for mark in drawn(core.actor("a")).face_marks} >= {"brow_r", "eye_r"}

    @pytest.mark.parametrize(("facing", "sign"), [("right", 1), ("left", -1)])
    def test_the_inner_end_of_a_brow_is_on_the_side_it_faces(self, facing: str, sign: int):
        core = _compile(
            SIDE_PATH,
            _example("side.puppet.yaml"),
            f"expression: angry, facing: {facing}",
            panel="camera: {shot: close_up}\n",
        )
        (brow,) = [
            mark
            for mark in drawn(core.actor("a")).face_marks
            if mark.id == "brow_r" and isinstance(mark, FaceStroke)
        ]
        inner, *_, outer = brow.points
        assert sign * (inner[0] - outer[0]) > 0

    @pytest.mark.parametrize("facing", ["right", "left"])
    def test_a_front_face_keeps_its_inner_end_toward_the_centre(self, facing: str):
        core = scenet.compile_panel(
            "camera: {shot: close_up}\n"
            f"cast: {{a: {{reference: alice, expression: angry, facing: {facing}}}}}\n"
        ).core
        face = core.actor("a").face_exclusion
        brows = [
            mark
            for mark in drawn(core.actor("a")).face_marks
            if mark.id.startswith("brow") and isinstance(mark, FaceStroke)
        ]
        for brow in brows:
            inner, *_, outer = brow.points
            toward_centre = 1 if outer[0] < face.cx else -1
            assert toward_centre * (inner[0] - outer[0]) > 0
        assert len(brows) == 2

    def test_a_profile_may_declare_one_eye(self):
        puppet = PuppetSpec.model_validate(_side())
        assert puppet.face.view is FaceView.PROFILE
        assert set(puppet.face.features) == {"brow_r", "eye_r", "nose", "mouth"}

    def test_a_front_face_with_one_eye_is_still_refused(self):
        front = _side()
        del front["face"]["view"]
        with pytest.raises(ValueError, match="without its pair"):
            PuppetSpec.model_validate(front)

    def test_its_refusal_names_the_way_out(self):
        front = _side()
        del front["face"]["view"]
        fault = _refusal(front)
        assert "without its pair" in str(fault)
        assert "`face: {view: profile}`" in str(fault)
        assert fault.inner == ("face", "features", "brow_r")


def _errors(schema: dict[str, Any], document: Any) -> list[str]:
    return [error.message for error in Draft202012Validator(schema).iter_errors(document)]


def _missing_landmarks(document: Any) -> list[str]:
    """The landmarks the puppet schema says this puppet leaves out, each once."""
    return sorted(
        {
            error.message
            for error in Draft202012Validator(puppet_schema()).iter_errors(document)
            if tuple(error.absolute_path) == ("landmarks",) and error.validator == "required"
        }
    )


class TestTheSchema:
    @pytest.mark.parametrize("name", ["rex.puppet.yaml", "side.puppet.yaml"])
    def test_it_takes_both_examples(self, name: str):
        assert _errors(puppet_schema(), _data(name)) == []

    def test_it_refuses_a_front_face_with_one_eye(self):
        front = _side()
        del front["face"]["view"]
        assert _errors(puppet_schema(), front)
        front["face"]["view"] = "front"
        assert _errors(puppet_schema(), front)

    def test_it_requires_each_plans_landmarks(self):
        assert _missing_landmarks(_rex()) == []
        dog = _rex()
        del dog["landmarks"]["chin"]
        assert _missing_landmarks(dog) == ["'chin' is a required property"]
        human = _rex()
        del human["body_plan"]
        human["landmarks"] = {**human["landmarks"], "chest": 160, "waist": 200}
        assert _missing_landmarks(human) == [
            "'knees' is a required property",
            "'mid_thigh' is a required property",
        ]

    def test_its_root_sits_at_a_landmark_it_declares(self):
        """Mirrors the validator: rex leaves out `waist`, the default root landmark."""
        dog = _rex()
        dog["root_landmark"] = "waist"
        assert _missing_landmarks(dog) == ["'waist' is a required property"]
        del dog["root_landmark"]
        assert _missing_landmarks(dog) == ["'waist' is a required property"]
        dog["root_landmark"] = "chin"
        assert _missing_landmarks(dog) == []
        dog["root_landmark"] = "knees"
        assert _missing_landmarks(dog) == ["'knees' is a required property"]

    def test_it_requires_each_plans_core_poses(self):
        dog = _rex()
        del dog["poses"]["sitting"]
        assert _errors(puppet_schema(), dog)
        human = _side()
        human["poses"] = {**human["poses"], "sitting": {}}
        assert _errors(puppet_schema(), human) == []
        del human["poses"]["pointing"]
        assert _errors(puppet_schema(), human)
