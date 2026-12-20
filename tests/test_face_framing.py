"""A lone figure's face stays in the panel at every shot, even when its hull cannot (#651).

The face's *drawn width* is its disc cut to the silhouette's own left and right extent: the
part of the face that is actually drawn. Staging holds that width inside the panel's usable
area, above the strong panel bounds, so a pointing arm that widens the hull can no longer drag
the face off the frame. Where the drawn width is wider than the usable area it cannot be held
inside, and its centre is held on the middle of the panel instead.

A hull that already fits is placed exactly as before: the hold is implied by the bounds then.
"""

import pytest
from kiwisolver import Constraint, Solver

from scenet.assets.contract import PuppetLibrary, default_library
from scenet.assets.kinematics import resolve
from scenet.frontends.yaml_front import parse_panel
from scenet.ir import AnchorX, ShotType
from scenet.solve import staging
from scenet.solve.staging import ANCHOR_FRACTIONS, Placement, solve_staging

# Solved positions are snapped to a millionth; this is well above that and far below a pixel.
EPS = 1e-4

WIDTH = 420.0
HEIGHT = 560.0

CLOSE_SHOTS = (
    ShotType.MEDIUM_SHOT,
    ShotType.MEDIUM_CLOSE_UP,
    ShotType.CLOSE_UP,
    ShotType.BIG_CLOSE_UP,
    ShotType.EXTREME_CLOSE_UP,
)


@pytest.fixture(scope="module")
def library() -> PuppetLibrary:
    return default_library()


def _lone(
    library: PuppetLibrary,
    *,
    shot: ShotType,
    reference: str = "alice",
    pose: str = "pointing",
    facing: str = "right",
    at: str = "center",
    margin: float = 0.0,
    width: float = WIDTH,
) -> Placement:
    source = (
        f"panel: {{size: [{width}, {HEIGHT}], margin: {margin}}}\n"
        f"camera: {{shot: {shot.value}}}\n"
        f"cast: {{a: {{reference: {reference}, pose: {pose}, facing: {facing}, at: {at}}}}}\n"
    )
    (placement,), _ = solve_staging(parse_panel(source), library)
    return placement


class _SolverWithoutTheHold(Solver):
    """Staging's solver, minus every constraint at `FRAMING`: the solve as it was before."""

    def addConstraint(self, constraint: Constraint) -> None:  # noqa: N802 -- kiwisolver's name
        if constraint.strength() != staging.FRAMING:
            super().addConstraint(constraint)


def _drawn_face(placement: Placement, library: PuppetLibrary) -> tuple[float, float]:
    """The face disc cut to the silhouette's own horizontal extent, in panel units."""
    posed = resolve(
        library.get(placement.reference),
        pose=placement.pose,
        expression=placement.expression,
        facing_right=placement.facing_right,
        scale=placement.scale,
        origin=placement.origin,
    )
    face = posed.face
    bounds = posed.bounds
    return max(face.cx - face.r, bounds.x), min(face.cx + face.r, bounds.right)


def _hull_x(placement: Placement, library: PuppetLibrary) -> tuple[float, float]:
    bounds = resolve(
        library.get(placement.reference),
        pose=placement.pose,
        expression=placement.expression,
        facing_right=placement.facing_right,
        scale=placement.scale,
        origin=placement.origin,
    ).bounds
    return bounds.x, bounds.right


def _assert_face_framed(left: float, right: float, *, width: float, margin: float) -> None:
    usable = width - 2 * margin
    if right - left <= usable + EPS:
        assert left >= margin - EPS, f"the face's drawn width starts at {left}, before {margin}"
        assert right <= width - margin + EPS, f"the face's drawn width ends at {right}"
    else:
        assert (left + right) / 2 == pytest.approx(width / 2, abs=EPS)


class TestAPointingFiguresFaceStaysInThePanel:
    @pytest.mark.parametrize("shot", list(ShotType))
    @pytest.mark.parametrize("facing", ["left", "right"])
    @pytest.mark.parametrize("margin", [0.0, 20.0])
    def test_at_every_shot(
        self, library: PuppetLibrary, shot: ShotType, facing: str, margin: float
    ):
        placement = _lone(library, shot=shot, facing=facing, margin=margin)
        left, right = _drawn_face(placement, library)
        _assert_face_framed(left, right, width=WIDTH, margin=margin)

    @pytest.mark.parametrize("at", [anchor.value for anchor in AnchorX])
    @pytest.mark.parametrize("shot", CLOSE_SHOTS)
    def test_whatever_anchor_it_was_asked_for(
        self, library: PuppetLibrary, at: str, shot: ShotType
    ):
        placement = _lone(library, shot=shot, at=at)
        left, right = _drawn_face(placement, library)
        _assert_face_framed(left, right, width=WIDTH, margin=0.0)

    @pytest.mark.parametrize("reference", ["alice", "bob"])
    @pytest.mark.parametrize("shot", CLOSE_SHOTS)
    def test_its_face_centre_is_inside_too(
        self, library: PuppetLibrary, reference: str, shot: ShotType
    ):
        placement = _lone(library, shot=shot, reference=reference)
        posed = resolve(
            library.get(placement.reference),
            pose=placement.pose,
            expression=placement.expression,
            facing_right=placement.facing_right,
            scale=placement.scale,
            origin=placement.origin,
        )
        assert 0 <= posed.face.cx <= WIDTH


class TestAFaceWiderThanThePanelIsCentred:
    def test_the_tightest_shot_is_the_case_this_covers(self, library: PuppetLibrary):
        placement = _lone(library, shot=ShotType.EXTREME_CLOSE_UP)
        left, right = _drawn_face(placement, library)
        assert right - left > WIDTH
        assert (left + right) / 2 == pytest.approx(WIDTH / 2, abs=EPS)

    def test_inside_a_margin_whatever_anchor_was_asked_for(self, library: PuppetLibrary):
        # The margins are the same on both sides, so the usable area's middle is the panel's.
        placement = _lone(library, shot=ShotType.EXTREME_CLOSE_UP, margin=40.0, at="left_edge")
        left, right = _drawn_face(placement, library)
        assert right - left > WIDTH - 80.0
        assert (left + right) / 2 == pytest.approx(WIDTH / 2, abs=EPS)


class TestAHullThatFitsIsPlacedAsBefore:
    @pytest.mark.parametrize("at", [anchor.value for anchor in AnchorX])
    @pytest.mark.parametrize(
        "shot", [ShotType.LONG_SHOT, ShotType.FULL_SHOT, ShotType.MEDIUM_FULL_SHOT]
    )
    def test_its_hull_is_centred_on_its_anchor(
        self, library: PuppetLibrary, at: str, shot: ShotType
    ):
        placement = _lone(library, shot=shot, at=at, pose="standing_neutral", width=1200.0)
        left, right = _hull_x(placement, library)
        assert left >= 0
        assert right <= 1200.0
        target = 1200.0 * ANCHOR_FRACTIONS[AnchorX(at)]
        assert (left + right) / 2 == pytest.approx(target, abs=EPS)

    @pytest.mark.parametrize("margin", [0.0, 20.0])
    @pytest.mark.parametrize("at", ["left_edge", "right_edge"])
    @pytest.mark.parametrize(
        "shot",
        [ShotType.FULL_SHOT, ShotType.MEDIUM_FULL_SHOT, ShotType.COWBOY_SHOT, ShotType.MEDIUM_SHOT],
    )
    def test_where_its_anchor_pushes_it_against_an_edge(
        self,
        library: PuppetLibrary,
        monkeypatch: pytest.MonkeyPatch,
        shot: ShotType,
        at: str,
        margin: float,
    ):
        # An edge anchor asks for more room than the panel has on that side, so the strong
        # bound binds and the figure sits flush with the margin. The hold must not move it.
        placement = _lone(library, shot=shot, at=at, margin=margin, width=600.0)
        left, right = _hull_x(placement, library)
        assert left >= margin - EPS
        assert right <= 600.0 - margin + EPS
        flush = left == pytest.approx(margin, abs=EPS) or right == pytest.approx(
            600.0 - margin, abs=EPS
        )
        assert flush, "the anchor does not push this figure against an edge"

        monkeypatch.setattr(staging, "Solver", _SolverWithoutTheHold)
        before = _lone(library, shot=shot, at=at, margin=margin, width=600.0)
        assert placement == before

    def test_where_a_neighbour_pushes_it_against_an_edge(
        self, library: PuppetLibrary, monkeypatch: pytest.MonkeyPatch
    ):
        source = (
            "panel: {size: [600, 560], margin: 20}\n"
            "camera: {shot: medium_shot}\n"
            "cast:\n"
            "  alice: {reference: alice, pose: pointing, at: right_edge}\n"
            "  bob: {reference: bob, at: right_edge}\n"
            "staging:\n"
            "  - alice left_of bob\n"
        )
        placements, _ = solve_staging(parse_panel(source), library)
        hulls = [_hull_x(placement, library) for placement in placements]
        assert all(left >= 20 - EPS and right <= 580 + EPS for left, right in hulls)
        assert max(right for _, right in hulls) == pytest.approx(580, abs=EPS)

        monkeypatch.setattr(staging, "Solver", _SolverWithoutTheHold)
        before, _ = solve_staging(parse_panel(source), library)
        assert placements == before
