"""Figures on one ground line are all framed: `docs/reference/shot_types.md`, "Figures on one
ground line".

The camera is composed on one head, so a shorter figure standing on the same floor as a tall
one used to drop below the panel, face and all, and a taller one could be cut off at the top.
The line now hangs from the group's first member in cast order, is lowered to keep the
tallest head in, and the camera retreats until everyone shorter is shown down to the line of the
next closer shot -- and, at a shot cropped at the feet, every foot is in the frame too.

Alice is 750 units tall, head top to feet, with her chin at 100; pip, the gallery's child,
is 500 with the same chin.
"""

import math
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

import pytest

import scenet
from scenet.assets.contract import DEFAULT_POSE, Landmark, PuppetSpec, default_library, library_for
from scenet.assets.kinematics import ResolvedPuppet, Stature, resolve, stature
from scenet.frontends.yaml_front import parse_panel
from scenet.ir import ShotType
from scenet.solve import staging
from scenet.solve.camera import SHOT_TABLE, CameraSolution, Retreat
from scenet.solve.staging import (
    _fit_cast_across_frame,
    _ground_line_limit,
    _shown_down_to,
    solve_staging,
)
from tests.invariants import assert_faces_are_framed
from tests.test_body_plans import _example

ROOT = Path(__file__).resolve().parent.parent
#: A document beside the gallery's, so that pip is found where the gallery keeps it.
BESIDE_PIP = ROOT / "examples" / "gallery" / "ground-line.panel.yaml"

# Solved positions are snapped to a millionth; this is far above that and far below a pixel.
EPS = 1e-4

PIP = "puppets/pip.puppet.yaml"
REX = "puppets/rex.puppet.yaml"
#: The puppet files these panels cast, by the path they write: the gallery's child, and the
#: dog the asset contract shows.
FILES = {PIP: (BESIDE_PIP.parent / PIP).read_bytes(), REX: _example("rex.puppet.yaml").encode()}


def _source(
    cast: tuple[tuple[str, str], ...],
    shot: ShotType,
    *,
    size: tuple[int, int] = (900, 900),
    grounded: bool = True,
    angle: str = "eye_level",
) -> str:
    """A panel of `(id, reference)` members, left to right in the order written."""
    places = (
        ("left_third", "right_third") if len(cast) == 2 else ("left_edge", "center", "right_edge")
    )
    camera = f"camera: {{shot: {shot.value}, angle: {angle}}}"
    lines = [f"panel: {{size: [{size[0]}, {size[1]}]}}", camera, "cast:"]
    lines += [
        f"  {name}: {{reference: {reference}, at: {at}}}"
        for (name, reference), at in zip(cast, places, strict=False)
    ]
    if grounded:
        neighbours = list(pairwise(name for name, _ in cast))
        relations = [f"{a} ground_shared_with {b}" for a, b in neighbours]
        relations += [f"{a} left_of {b}" for a, b in neighbours]
        lines.append(f"staging: [{', '.join(relations)}]")
    return "\n".join(lines) + "\n"


def _staged(source: str) -> tuple[dict[str, ResolvedPuppet], CameraSolution]:
    """Every actor posed where staging puts it, and the camera that framed them."""
    panel = parse_panel(source)
    library = library_for(panel.puppets(), FILES, default_library())
    placements, camera = solve_staging(panel, library)
    posed = {
        placement.actor_id: resolve(
            library.get(placement.reference),
            pose=placement.pose,
            expression=placement.expression,
            facing_right=placement.facing_right,
            scale=placement.scale,
            origin=placement.origin,
        )
        for placement in placements
    }
    return posed, camera


ALICE_FIRST = (("alice", "alice"), ("pip", PIP))
PIP_FIRST = (("pip", PIP), ("alice", "alice"))


class TestAShortFigureBesideATallOne:
    @pytest.mark.parametrize("size", [(900, 900), (2400, 900)], ids=["square", "wide"])
    @pytest.mark.parametrize("cast", [ALICE_FIRST, PIP_FIRST], ids=["alice-first", "pip-first"])
    @pytest.mark.parametrize("shot", list(ShotType))
    def test_both_faces_and_the_shorter_chin_are_in_the_panel(
        self, cast: tuple[tuple[str, str], ...], shot: ShotType, size: tuple[int, int]
    ):
        source = _source(cast, shot, size=size)
        assert_faces_are_framed(scenet.compile_panel(source, path=BESIDE_PIP).core)
        posed, _ = _staged(source)
        height = size[1]
        assert posed["pip"].landmarks[Landmark.CHIN] <= height + EPS
        assert posed["alice"].landmarks[Landmark.HEAD_TOP] >= -EPS
        assert posed["pip"].landmarks[Landmark.FEET] == pytest.approx(
            posed["alice"].landmarks[Landmark.FEET], abs=EPS
        )

    @pytest.mark.parametrize("cast", [ALICE_FIRST, PIP_FIRST], ids=["alice-first", "pip-first"])
    @pytest.mark.parametrize("shot", [ShotType.LONG_SHOT, ShotType.FULL_SHOT])
    def test_a_shot_of_the_feet_keeps_everyone_s_in_the_footroom(
        self, cast: tuple[tuple[str, str], ...], shot: ShotType
    ):
        posed, _ = _staged(_source(cast, shot))
        floor = 900 * (1 - SHOT_TABLE[shot].footroom)
        for figure in posed.values():
            assert figure.landmarks[Landmark.FEET] <= floor + EPS

    @pytest.mark.parametrize("size", [(900, 900), (3000, 300)], ids=["square", "strip"])
    @pytest.mark.parametrize("angle", ["low", "eye_level", "high"])
    @pytest.mark.parametrize("short", [PIP, REX], ids=["pip", "rex"])
    @pytest.mark.parametrize("short_first", [False, True], ids=["alice-first", "short-first"])
    def test_the_scale_never_decreases_down_the_shot_ladder(
        self, short: str, short_first: bool, angle: str, size: tuple[int, int]
    ):
        """Rex beside alice once came out larger at a cowboy shot than at a medium one."""
        cast = (("alice", "alice"), ("small", short))
        if short_first:
            cast = cast[::-1]
        scales = [
            _staged(_source(cast, shot, size=size, angle=angle))[1].scale for shot in SHOT_TABLE
        ]
        assert scales == sorted(scales)

    def test_the_first_cast_member_hangs_the_line(self):
        """Pip is written first and sorts after alice: pip's head keeps the shot's headroom.

        A high long shot leaves air enough above pip for alice's head, so the line stays
        where pip's head puts it.
        """
        source = _source(PIP_FIRST, ShotType.LONG_SHOT, angle="high")
        posed, camera = _staged(source)
        assert posed["pip"].landmarks[Landmark.HEAD_TOP] == pytest.approx(
            900 * camera.headroom, abs=EPS
        )

    @pytest.mark.parametrize("shot", list(ShotType))
    def test_renaming_the_actors_moves_nothing(self, shot: ShotType):
        """The ids once chose the ground line: `zoe` sorts after `pip`, `alice` before."""
        named = _staged(_source(ALICE_FIRST, shot))[0]
        renamed = _staged(_source((("zoe", "alice"), ("amy", PIP)), shot))[0]
        assert renamed["zoe"].hull == named["alice"].hull
        assert renamed["amy"].hull == named["pip"].hull


class TestNobodyShorterNothingMoves:
    @pytest.mark.parametrize("shot", list(ShotType))
    def test_equal_heights_on_one_line(self, shot: ShotType):
        source = _source((("a", "alice"), ("b", "alice")), shot, size=(4000, 900))
        posed, camera = _staged(source)
        assert camera.pullback == 1.0
        for figure in posed.values():
            assert figure.landmarks[Landmark.HEAD_TOP] == pytest.approx(
                900 * camera.headroom, abs=EPS
            )

    @pytest.mark.parametrize("shot", list(ShotType))
    def test_no_shared_ground(self, shot: ShotType):
        source = _source(ALICE_FIRST, shot, size=(4000, 900), grounded=False)
        posed, camera = _staged(source)
        assert camera.pullback == 1.0
        for figure in posed.values():
            assert figure.landmarks[Landmark.HEAD_TOP] == pytest.approx(
                900 * camera.headroom, abs=EPS
            )


#: What a figure shorter than the tallest is shown at least down to: the next closer shot's line.
SHOWN_TO = {
    ShotType.MEDIUM_FULL_SHOT: Landmark.MID_THIGH,
    ShotType.COWBOY_SHOT: Landmark.WAIST,
    ShotType.MEDIUM_SHOT: Landmark.CHEST,
    ShotType.MEDIUM_CLOSE_UP: Landmark.SHOULDERS,
    ShotType.CLOSE_UP: Landmark.CHIN,
    ShotType.BIG_CLOSE_UP: Landmark.CHIN,
    ShotType.EXTREME_CLOSE_UP: Landmark.CHIN,
}


class TestTheLineAShorterFigureIsShownTo:
    @pytest.mark.parametrize("shot", list(SHOWN_TO))
    def test_it_is_that_of_the_next_closer_shot(self, shot: ShotType):
        pip = stature(library_for({"pip": PIP}, FILES, default_library()).get(PIP), DEFAULT_POSE)
        line = pip.landmarks[Landmark.FEET] - pip.landmarks[SHOWN_TO[shot]]
        assert _shown_down_to(pip, shot) == line

    @pytest.mark.parametrize("cast", [ALICE_FIRST, PIP_FIRST], ids=["alice-first", "pip-first"])
    @pytest.mark.parametrize("angle", ["low", "eye_level", "high"])
    @pytest.mark.parametrize("shot", list(SHOWN_TO))
    def test_a_child_is_shown_to_it(
        self, cast: tuple[tuple[str, str], ...], shot: ShotType, angle: str
    ):
        posed, _ = _staged(_source(cast, shot, angle=angle))
        assert posed["pip"].landmarks[SHOWN_TO[shot]] <= 900 + EPS

    @pytest.mark.parametrize("shot", list(SHOWN_TO))
    def test_a_dog_with_no_such_line_is_shown_to_the_nearest_above(self, shot: ShotType):
        """Rex declares the line of his back, 180 above his feet, and none between it and them."""
        rex = stature(library_for({"rex": REX}, FILES, default_library()).get(REX), DEFAULT_POSE)
        assert _shown_down_to(rex, shot) == (220 if SHOWN_TO[shot] is Landmark.CHIN else 180)


class TestTheNoteNamesTheTighterLimit:
    @staticmethod
    def _notes(
        cast: tuple[tuple[str, str], ...], shot: ShotType, size: tuple[int, int] = (900, 900)
    ) -> list[str]:
        result = scenet.compile_panel(_source(cast, shot, size=size), path=BESIDE_PIP)
        return [n.message for n in result.notes if n.rule == "camera-retreated"]

    def test_a_shorter_figure_that_would_be_cut_too_high(self):
        assert self._notes(ALICE_FIRST, ShotType.MEDIUM_CLOSE_UP) == [
            "camera retreated to 54% of the requested 'medium_close_up' framing so that "
            "every shorter figure on the shared ground line would be shown at least down to the "
            "line of the next closer shot"
        ]

    def test_feet_that_would_be_below(self):
        assert self._notes(PIP_FIRST, ShotType.FULL_SHOT) == [
            "camera retreated to 70% of the requested 'full_shot' framing so that "
            "everyone on the shared ground line would have their feet clear of the bottom edge"
        ]

    def test_a_panel_too_narrow_is_the_tighter_limit(self):
        (note,) = self._notes(ALICE_FIRST, ShotType.MEDIUM_CLOSE_UP, size=(300, 900))
        assert note.endswith("framing so the cast would fit across the panel")


def _standing(puppets: dict[str, PuppetSpec]) -> dict[str, Stature]:
    return {name: stature(puppet, DEFAULT_POSE) for name, puppet in puppets.items()}


def _with_height(puppet: PuppetSpec, *, feet: float) -> PuppetSpec:
    """The puppet `feet` units tall, head top to feet, with its chin 100 below its head top."""
    chin, was = puppet.landmarks[Landmark.CHIN], puppet.landmarks[Landmark.FEET]
    # The lines between are squeezed with it: a puppet has them all above its feet.
    landmarks = {
        landmark: down if down < chin else 100.0 + (down - chin) * (feet - 100.0) / (was - chin)
        for landmark, down in puppet.landmarks.items()
    }
    return puppet.model_copy(update={"landmarks": landmarks})


#: The puppets of the boundary tests, by id: every limit they make is an exact binary fraction.
HEIGHTS = {"tall": 750.0, "short": 500.0, "low": 400.0, "tiny": 300.0}


def _retreated(
    *cast: str, scale: float, height: float, headroom: float, footroom: float, shot: ShotType
) -> CameraSolution:
    """The camera staging leaves, given one at `scale`, for `cast` on one ground line."""
    members = tuple((name, "alice") for name in cast)
    panel = parse_panel(_source(members, shot, size=(9000, 900)))
    alice = default_library().get("alice")
    puppets = {name: _with_height(alice, feet=HEIGHTS[name]) for name in cast}
    camera = CameraSolution(
        scale=scale,
        headroom=headroom,
        footroom=footroom,
        panel_height=height,
        shot=shot,
        reference="alice",
        whole=SHOT_TABLE[shot].crop is Landmark.FEET,
    )
    return _fit_cast_across_frame(panel, puppets, _standing(puppets), camera)


@dataclass(frozen=True, kw_only=True)
class _Boundary:
    """A panel whose one binding limit on the scale is `limit`."""

    cast: tuple[str, str]
    height: float
    headroom: float = 0.0
    footroom: float = 0.0
    shot: ShotType
    limit: float
    why: Retreat

    def at(self, scale: float) -> CameraSolution:
        return _retreated(
            *self.cast,
            scale=scale,
            height=self.height,
            headroom=self.headroom,
            footroom=self.footroom,
            shot=self.shot,
        )


BOUNDARIES = {
    # The short chin under a line hung from the tall head: 350 / (750 - 400).
    "chin-from-the-first-head": _Boundary(
        cast=("tall", "short"),
        height=700.0,
        headroom=0.5,
        shot=ShotType.BIG_CLOSE_UP,
        limit=1.0,
        why=Retreat.SHORTER,
    ),
    # The short chin under a line that stands the tall head at the top: 700 / 350.
    "chin-from-the-top": _Boundary(
        cast=("short", "tall"),
        height=700.0,
        shot=ShotType.BIG_CLOSE_UP,
        limit=2.0,
        why=Retreat.SHORTER,
    ),
    # The first member's feet in the footroom: 375 / 750.
    "feet-from-the-first-head": _Boundary(
        cast=("tall", "short"),
        height=1500.0,
        headroom=0.25,
        footroom=0.5,
        shot=ShotType.FULL_SHOT,
        limit=0.5,
        why=Retreat.FEET,
    ),
    # The tallest member's feet in the footroom: 750 / 750.
    "feet-from-the-top": _Boundary(
        cast=("short", "tall"),
        height=1500.0,
        footroom=0.5,
        shot=ShotType.FULL_SHOT,
        limit=1.0,
        why=Retreat.FEET,
    ),
}


class TestEachLimitAtItsBoundary:
    """A scale exactly at a limit stands; the next one up retreats to it."""

    @pytest.mark.parametrize("name", list(BOUNDARIES))
    def test_at_the_limit_and_past_it(self, name: str):
        case = BOUNDARIES[name]
        assert not case.at(case.limit).was_pulled_back
        past = case.at(math.nextafter(case.limit, math.inf))
        assert past.scale == case.limit
        assert past.was_pulled_back
        assert past.retreated_for is case.why

    @pytest.mark.parametrize("other", ["short", "low"], ids=["below-the-chin", "level-with-it"])
    def test_a_first_member_no_taller_than_a_chin_sets_no_limit_of_its_own(self, other: str):
        """A line hung from a head no higher than a chin cannot push that chin off the bottom."""
        camera = _retreated(
            "tiny",
            other,
            "tall",
            scale=100.0,
            height=700.0,
            headroom=0.0,
            footroom=0.0,
            shot=ShotType.BIG_CLOSE_UP,
        )
        # The lowest chin is the tiny one's, under the tall head at the top: 700 / (750 - 200).
        assert camera.scale == 700.0 / 550.0

    def test_the_width_wins_a_tie(self, monkeypatch: pytest.MonkeyPatch):
        """Where both limits are one scale, the note says the cast would not fit across."""

        def across(*_: object) -> float:
            return 1.0

        def on_the_ground(*_: object) -> tuple[float, Retreat]:
            return 1.0, Retreat.SHORTER

        monkeypatch.setattr(staging, "_width_limit", across)
        monkeypatch.setattr(staging, "_ground_line_limit", on_the_ground)
        camera = _retreated(
            "tall",
            "short",
            scale=2.0,
            height=700.0,
            headroom=0.0,
            footroom=0.0,
            shot=ShotType.MEDIUM_SHOT,
        )
        assert camera.retreated_for is Retreat.WIDTH

    @pytest.mark.parametrize("tall", [("a", "b"), ("c", "d")], ids=["first-line", "second-line"])
    def test_the_tightest_of_two_ground_lines_limits_the_shot(self, tall: tuple[str, str]):
        panel = parse_panel(
            "panel: {size: [900, 900]}\n"
            "camera: {shot: full_shot}\n"
            "cast:\n"
            "  a: {reference: alice, at: left_edge}\n"
            "  b: {reference: alice, at: left_third}\n"
            "  c: {reference: alice, at: right_third}\n"
            "  d: {reference: alice, at: right_edge}\n"
            "staging: [a ground_shared_with b, c ground_shared_with d]\n"
        )
        alice = default_library().get("alice")
        puppets = {
            name: _with_height(alice, feet=750.0 if name in tall else 500.0) for name in "abcd"
        }
        camera = CameraSolution(
            scale=100.0,
            headroom=0.0,
            footroom=0.5,
            panel_height=1500.0,
            shot=ShotType.FULL_SHOT,
            reference="alice",
            whole=True,
        )
        # The tall pair's line: 750 / 750. The short pair's alone would allow 750 / 500.
        assert _ground_line_limit(panel, _standing(puppets), camera) == (1.0, Retreat.FEET)
