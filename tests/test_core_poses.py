"""The ten core poses of a person, as the shipped puppets and the gallery's draw them (#388).

A name in the core is a promise about a drawing: a document that writes `sitting` is read as
somebody seated, whoever is cast. So each pose is held here to what makes it that pose, on
every puppet Scenet draws, in the puppet's own units, facing right (+x), with y down.
"""

from itertools import combinations
from pathlib import Path

import pytest

from scenet.assets.contract import (
    CORE_POSES,
    BodyPlan,
    Landmark,
    PuppetSpec,
    default_library,
    load_puppet,
)
from scenet.assets.kinematics import (
    ResolvedBlob,
    ResolvedCapsule,
    ResolvedPuppet,
    ResolvedShape,
    resolve,
    stature,
)
from scenet.geom import Point

ROOT = Path(__file__).parent.parent
PIP = ROOT / "examples" / "gallery" / "puppets" / "pip.puppet.yaml"
HUMAN = CORE_POSES[BodyPlan.HUMAN]
PUPPETS = {
    "alice": default_library().get("alice"),
    "bob": default_library().get("bob"),
    "pip": load_puppet(PIP),
}

pytestmark = pytest.mark.parametrize("name", sorted(PUPPETS))


def _drawn(name: str, pose: str) -> tuple[PuppetSpec, ResolvedPuppet]:
    puppet = PUPPETS[name]
    return puppet, resolve(puppet, pose=pose, facing_right=True, scale=1.0, origin=Point(0.0, 0.0))


def _apart(a: Point, b: Point) -> float:
    return a.distance_to(b)


def _covers(part: ResolvedCapsule | ResolvedBlob | ResolvedShape, at: Point) -> bool:
    """Whether a part's ink is over a point; a shape, which no core figure has, never is."""
    if isinstance(part, ResolvedBlob):
        return _apart(part.centre, at) <= part.radius
    if isinstance(part, ResolvedShape):
        return False
    dx, dy = part.end.x - part.start.x, part.end.y - part.start.y
    length = dx * dx + dy * dy
    along = ((at.x - part.start.x) * dx + (at.y - part.start.y) * dy) / length if length else 0.0
    along = min(1.0, max(0.0, along))
    return _apart(Point(part.start.x + along * dx, part.start.y + along * dy), at) <= part.width / 2


def _silhouette(name: str, pose: str) -> frozenset[tuple[int, int]]:
    """The cells of a tenth of a head the figure fills: what is left of it, filled black."""
    puppet, figure = _drawn(name, pose)
    cell = puppet.units_per_head / 10
    box = figure.bounds
    return frozenset(
        (column, row)
        for column in range(int(box.x // cell), int((box.x + box.width) // cell) + 1)
        for row in range(int(box.y // cell), int((box.y + box.height) // cell) + 1)
        if any(
            _covers(part, Point((column + 0.5) * cell, (row + 0.5) * cell)) for part in figure.parts
        )
    )


def test_every_pose_is_told_from_the_others_filled_black(name: str):
    shapes = {pose: _silhouette(name, pose) for pose in HUMAN}
    for one, other in combinations(HUMAN, 2):
        different = len(shapes[one] ^ shapes[other])
        assert different >= 20, (one, other, different)


def test_walking_strides_with_an_arm_forward_and_one_back(name: str):
    puppet, figure = _drawn(name, "walking")
    joints, head = figure.joints, puppet.units_per_head
    assert joints["ankle_l"].x - joints["ankle_r"].x > head
    assert joints["wrist_r"].x > joints["shoulder_r"].x
    assert joints["wrist_l"].x < joints["shoulder_l"].x


def test_running_leans_with_a_knee_up_and_a_foot_kicked_back(name: str):
    puppet, figure = _drawn(name, "running")
    joints, head = figure.joints, puppet.units_per_head
    assert joints["head"].x > joints["root"].x
    assert joints["knee_l"].y < joints["knee_r"].y
    assert joints["ankle_r"].x < joints["knee_r"].x - head / 2
    # Both elbows are bent, which is what a walk's are not.
    for side in "lr":
        arm = _apart(joints[f"shoulder_{side}"], joints[f"elbow_{side}"])
        fore = _apart(joints[f"elbow_{side}"], joints[f"wrist_{side}"])
        assert _apart(joints[f"shoulder_{side}"], joints[f"wrist_{side}"]) < 0.8 * (arm + fore)


def test_sitting_has_level_thighs_and_an_upright_back(name: str):
    puppet, figure = _drawn(name, "sitting")
    joints, head = figure.joints, puppet.units_per_head
    for side in "lr":
        hip, knee, ankle = (joints[f"{joint}_{side}"] for joint in ("hip", "knee", "ankle"))
        assert abs(knee.y - hip.y) < 0.4 * head
        assert knee.x - hip.x > head
        assert ankle.y - knee.y > head
        # The hands rest on the lap: over the thighs, and no higher than the forearm is long.
        wrist = joints[f"wrist_{side}"]
        assert hip.x < wrist.x < knee.x
        assert hip.y - 0.5 * head < wrist.y < hip.y
    assert joints["head"].x == joints["root"].x


def test_sitting_has_both_soles_on_the_floor(name: str):
    """One lower than the other would leave a foot in the air: a figure stands on the lowest."""
    _, figure = _drawn(name, "sitting")
    assert figure.joints["ankle_l"].y == pytest.approx(figure.joints["ankle_r"].y)


def test_sitting_is_well_clear_of_every_line_a_shot_would_lose(name: str):
    """A shot becomes the full shot where its line leaves less than half a head of the body out.

    So a change of a few degrees to a pose near such a line would change the size at that shot.
    Seated, the body ends between the lines of a medium full and a cowboy shot, a quarter of a
    head or more from both on every puppet.
    """
    puppet = PUPPETS[name]
    seated = stature(puppet, "sitting")
    head, feet = puppet.units_per_head, puppet.landmarks[Landmark.FEET]
    for line, down in puppet.landmarks.items():
        if line is not Landmark.FEET:
            least = min(0.5 * head, (feet - down) / 2)
            assert abs(seated.length - down - least) > 0.25 * head, line


def test_waving_has_one_hand_up_clear_of_the_face(name: str):
    _, figure = _drawn(name, "waving")
    joints = figure.joints
    assert joints["wrist_r"].y < joints["shoulder_r"].y
    assert _apart(joints["wrist_r"], joints["head"]) > figure.face.r
    assert joints["wrist_l"].y > joints["shoulder_l"].y


def test_shrugging_has_both_hands_out_to_the_sides(name: str):
    _, figure = _drawn(name, "shrugging")
    joints = figure.joints
    _, standing = _drawn(name, "standing_neutral")
    for side, out in (("l", -1.0), ("r", 1.0)):
        shoulder, elbow, wrist = (
            joints[f"{joint}_{side}"] for joint in ("shoulder", "elbow", "wrist")
        )
        assert out * wrist.x > out * elbow.x > out * shoulder.x
        assert wrist.y < elbow.y
        assert shoulder.y < standing.joints[f"shoulder_{side}"].y


def test_thinking_has_a_hand_at_the_chin_and_the_other_under_its_elbow(name: str):
    puppet, figure = _drawn(name, "thinking")
    joints, head = figure.joints, puppet.units_per_head
    wrist, mouth = joints["wrist_r"], figure.anchors["mouth"]
    assert _apart(wrist, joints["head"]) < 0.75 * head
    # At the chin, not over the mouth.
    assert wrist.y > mouth.y
    assert joints["elbow_r"].y > wrist.y + 0.4 * head
    assert _apart(joints["wrist_l"], joints["elbow_r"]) < 0.3 * head


@pytest.mark.parametrize("pose", HUMAN)
def test_no_limb_covers_an_eye_or_the_mouth(name: str, pose: str):
    _, figure = _drawn(name, pose)
    for limb in figure.capsules:
        for anchor in ("eyes", "mouth"):
            assert not _covers(limb, figure.anchors[anchor]), (pose, anchor)
