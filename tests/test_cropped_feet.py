"""The `cropped-feet` note: a long or full shot that cuts a figure at the feet says so.

A shot is composed on the first of the cast, and a figure sharing no ground is framed alone,
its head under the top of the panel. So a figure much taller than the first runs off the
bottom, at a shot whose name says the whole body.
"""

from pathlib import Path

import pytest

import scenet
from scenet.assets.contract import BonePart, Landmark, PuppetLibrary, PuppetSpec, default_library
from scenet.ir import ShotType
from scenet.pipeline import compile_text

ROOT = Path(__file__).resolve().parent.parent
#: A document beside the gallery's, so that pip is found where the gallery keeps it.
BESIDE_PIP = ROOT / "examples" / "gallery" / "cropped-feet.panel.yaml"
PIP = "puppets/pip.puppet.yaml"


def _source(
    *cast: tuple[str, str],
    shot: str = "full_shot",
    size: tuple[int, int] = (900, 900),
    staging: str = "",
) -> str:
    places = (
        ("left_third", "right_third") if len(cast) == 2 else ("left_edge", "center", "right_edge")
    )
    lines = [f"panel: {{size: [{size[0]}, {size[1]}]}}", f"camera: {{shot: {shot}}}", "cast:"]
    lines += [
        f"  {name}: {{reference: {reference}, at: {at}}}"
        for (name, reference), at in zip(cast, places, strict=False)
    ]
    if staging:
        lines.append(f"staging: [{staging}]")
    return "\n".join(lines) + "\n"


def _rules(source: str, library: PuppetLibrary | None = None) -> list[str]:
    result = scenet.compile_panel(source, path=BESIDE_PIP, library=library)
    return [note.rule for note in result.compile_notes]


def _notes(source: str, library: PuppetLibrary | None = None) -> list[str]:
    result = scenet.compile_panel(source, path=BESIDE_PIP, library=library)
    return [note.message for note in result.compile_notes if note.rule == "cropped-feet"]


CHILD_FIRST = (("p", PIP), ("b", "alice"))


class TestAFigureCutAtTheFeet:
    @pytest.mark.parametrize("shot", ["long_shot", "full_shot"])
    def test_a_taller_figure_after_a_shorter_one_is_named(self, shot: str):
        assert _notes(_source(*CHILD_FIRST, shot=shot)) == [
            f"the feet of b are below the frame: the {shot} is composed on p, and a taller "
            "figure that shares no ground with p runs off the bottom; stand them on one ground "
            "with `ground_shared_with` under `staging:`, or ask for a tighter shot"
        ]

    def test_one_note_names_every_such_figure_in_cast_order(self):
        (note,) = _notes(_source(("p", PIP), ("z", "bob"), ("a", "alice")))
        assert note.startswith("the feet of z, a are below the frame")

    def test_a_crowd_is_named_a_few_at_a_time(self):
        tall = "".join(f"  a{index:02}: {{reference: alice}}\n" for index in range(25))
        source = (
            "panel: {size: [10000, 900]}\n"
            "camera: {shot: full_shot}\n"
            f"cast:\n  p: {{reference: {PIP}}}\n{tall}"
        )
        (note,) = _notes(source)
        assert "a19, and 5 more are below the frame" in note

    def test_its_first_fix_takes_it_away(self):
        source = _source(*CHILD_FIRST, staging="p ground_shared_with b")
        assert _rules(source) == ["camera-retreated"]

    def test_its_second_fix_takes_it_away(self):
        assert _rules(_source(*CHILD_FIRST, shot="medium_full_shot")) == []


class TestNothingToSay:
    def test_the_taller_figure_written_first(self):
        assert _rules(_source(("b", "alice"), ("p", PIP))) == []

    def test_figures_close_enough_in_height_for_the_footroom(self):
        assert _rules(_source(("a", "alice"), ("b", "bob"))) == []

    @pytest.mark.parametrize(
        "shot",
        [s.value for s in ShotType if s not in {ShotType.LONG_SHOT, ShotType.FULL_SHOT}],
    )
    def test_a_tighter_shot_cuts_the_body_by_what_it_is(self, shot: str):
        assert "cropped-feet" not in _rules(_source(*CHILD_FIRST, shot=shot))

    def test_a_figure_drawn_without_feet(self):
        alice = default_library().get("alice")
        bust = alice.model_copy(update={"parts": [p for p in alice.parts if not _is_leg(p)]})
        assert _rules(_source(("p", PIP), ("b", "bust")), _library(bust=bust)) == []

    def test_a_pose_that_draws_nothing_below_the_frame(self):
        alice = default_library().get("alice")
        legs_up = {**alice.poses, "legs_up": {"knee_l": 180.0, "knee_r": 180.0}}
        legs_up["legs_up"] |= {"ankle_l": 180.0, "ankle_r": 180.0}
        kneeling = alice.model_copy(update={"poses": legs_up})
        source = _source(("p", PIP), ("b", "kneeling")).replace(
            "reference: kneeling,", "reference: kneeling, pose: legs_up,"
        )
        assert _rules(source, _library(kneeling=kneeling)) == []


class TestARetreatedCamera:
    def test_a_figure_the_retreat_left_cut_is_still_named(self):
        """The retreat was for the width: `camera-retreated` says nothing of the feet."""
        source = _source(*CHILD_FIRST, size=(300, 900))
        assert _rules(source) == ["camera-retreated", "cropped-feet"]

    def test_a_figure_the_retreat_brought_in_is_not(self):
        source = _source(*CHILD_FIRST, size=(200, 900))
        assert _rules(source) == ["camera-retreated"]


def test_a_panel_that_bleeds_is_cut_at_the_trim():
    """Feet in the bleed are cut off with it, however far the art runs past the trim."""
    alice = default_library().get("alice")
    source = (
        "page: {size: [900, 900], margin: 0, gutter: 0, bleed: 30}\n"
        "cast:\n"
        "  s: {reference: shorter, at: left_third}\n"
        "  b: {reference: alice, at: right_third}\n"
        "pages:\n"
        "  - tiers:\n"
        "      - panels: [{use: one, bleed: [bottom]}]\n"
        "panels:\n"
        "  one: {camera: {shot: full_shot}}\n"
    )
    book = compile_text(source, syntax="yaml", library=_library(shorter=_shorter(alice, 36.0)))
    ((_, result),) = book.panels.items()
    feet = result.trace.posed["b"].landmarks[Landmark.FEET]
    assert 900 < feet < result.core.height
    assert [note.rule for note in result.compile_notes] == ["cropped-feet"]


def _library(**puppets: PuppetSpec) -> PuppetLibrary:
    shipped = default_library()
    return PuppetLibrary({"alice": shipped.get("alice"), "bob": shipped.get("bob"), **puppets})


def _is_leg(part: object) -> bool:
    return isinstance(part, BonePart) and part.to_joint.startswith(("knee", "ankle"))


def _shorter(puppet: PuppetSpec, by: float) -> PuppetSpec:
    """The puppet with shins `by` units shorter, so it stands that much less tall."""
    joints = dict(puppet.joints)
    for name in ("ankle_l", "ankle_r"):
        x, y = joints[name].offset
        joints[name] = joints[name].model_copy(update={"offset": (x, y - by)})
    landmarks = {**puppet.landmarks, Landmark.FEET: puppet.landmarks[Landmark.FEET] - by}
    return puppet.model_copy(update={"joints": joints, "landmarks": landmarks})
