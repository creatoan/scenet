"""No Core golden frames a face wrongly, so that a wrong picture cannot be approved as one.

A golden pins bytes, not what is right: before #656 the goldens held a face off its panel,
and they were reviewed and merged. `assert_faces_are_framed` states what
`docs/reference/shot_types.md` promises, and every panel Core of `tests/golden/core/` is
held to it here.

A Panel Core records neither its margin nor the page's bleed, so the margin is read from
the gallery document the golden was built from, and the bleed from its Page Core golden.
"""

from functools import cache
from pathlib import Path

import pytest

from scenet.core import CoreActor, CoreFigure, Disc, PageCore, PanelCore
from scenet.frontends.script_front import load_script
from scenet.frontends.yaml_front import load_panel, load_scene
from scenet.ir import Fit, PanelIR
from tests.invariants import assert_faces_are_framed

ROOT = Path(__file__).resolve().parent.parent
GALLERY = ROOT / "examples" / "gallery"
CORES = ROOT / "tests" / "golden" / "core"

SUFFIXES = (".panel.yaml", ".scene.yaml", ".script")

PANEL_GOLDENS = sorted(path for path in CORES.glob("*.core.json") if ".page-" not in path.name)


@cache
def _documents() -> dict[str, Path]:
    """Each gallery document, by the stem `scenet build` names its outputs after."""
    return {
        path.name.removesuffix(suffix): path
        for path in sorted(GALLERY.iterdir())
        for suffix in SUFFIXES
        if path.name.endswith(suffix)
    }


@cache
def _panels(path: Path) -> dict[str, PanelIR]:
    if path.name.endswith(".panel.yaml"):
        return {"panel": load_panel(path)}
    if path.name.endswith(".scene.yaml"):
        return load_scene(path)
    return load_script(path)


def _margin(golden: Path) -> float:
    """The margin the golden's panel was authored with."""
    stem, _, name = golden.name.removesuffix(".core.json").partition(".")
    return _panels(_documents()[stem])[name or "panel"].panel.margin


def _bleed(golden: Path) -> float:
    """How far past the trim the pages of the golden's document bleed."""
    stem = golden.name.partition(".")[0]
    page = CORES / f"{stem}.page-1.core.json"
    if not page.exists():
        return 0.0
    return PageCore.from_json(page.read_text(encoding="utf-8")).bleed


def _golden(name: str) -> PanelCore:
    return PanelCore.from_json((CORES / f"{name}.core.json").read_text(encoding="utf-8"))


class TestNoGoldenFramesAFaceWrongly:
    def test_there_are_goldens_to_hold(self):
        assert any(_golden(path.name.removesuffix(".core.json")).actors for path in PANEL_GOLDENS)

    @pytest.mark.parametrize("golden", PANEL_GOLDENS, ids=lambda path: path.name)
    def test_every_face_is_framed(self, golden: Path):
        core = PanelCore.from_json(golden.read_text(encoding="utf-8"))
        assert_faces_are_framed(core, margin=_margin(golden), bleed=_bleed(golden))


def _moved(actor: CoreActor, dx: float = 0.0, dy: float = 0.0) -> CoreActor:
    """The actor's face and silhouette moved, as a wrong placement would leave them."""
    face = actor.face_exclusion
    return actor.model_copy(
        update={
            "face_exclusion": Disc(cx=face.cx + dx, cy=face.cy + dy, r=face.r),
            "hull": tuple((x + dx, y + dy) for x, y in actor.hull),
        }
    )


def _with_actor(core: PanelCore, actor: CoreActor) -> PanelCore:
    return core.model_copy(update={"actors": (actor, *core.actors[1:])})


class TestTheInvariantCatchesAWrongFraming:
    """Each promise broken on a golden that keeps it, so that the check is seen to fail."""

    def test_a_face_off_the_side_of_its_panel(self):
        core = _golden("02-shot-ladder.full_shot")
        wrong = _with_actor(core, _moved(core.actors[0], dx=core.width))
        with pytest.raises(AssertionError, match="centre"):
            assert_faces_are_framed(wrong)

    def test_a_face_below_its_panel(self):
        core = _golden("02-shot-ladder.full_shot")
        wrong = _with_actor(core, _moved(core.actors[0], dy=core.height))
        with pytest.raises(AssertionError, match="centre"):
            assert_faces_are_framed(wrong)

    def test_a_face_whose_centre_is_in_but_whose_drawn_width_is_not(self):
        core = _golden("02-shot-ladder.full_shot")
        face = core.actors[0].face_exclusion
        wrong = _with_actor(core, _moved(core.actors[0], dx=face.r / 2 - face.cx))
        with pytest.raises(AssertionError, match="drawn"):
            assert_faces_are_framed(wrong)

    def test_a_face_in_the_margin(self):
        core = _golden("02-shot-ladder.full_shot")
        actor = core.actors[0]
        face = actor.face_exclusion
        # Where the face as drawn starts: its disc cut to the silhouette, as the spec says.
        drawn_from = max(face.cx - face.r, actor.bounds.x)
        flush = _with_actor(core, _moved(actor, dx=-drawn_from))
        assert_faces_are_framed(flush)
        with pytest.raises(AssertionError, match="drawn"):
            assert_faces_are_framed(flush, margin=1.0)

    def test_a_face_wider_than_its_panel_and_off_its_middle(self):
        core = _golden("02-shot-ladder.extreme_close_up")
        face = core.actors[0].face_exclusion
        assert 2 * face.r > core.width, "the face of this golden is wider than the panel"
        assert_faces_are_framed(core)
        wrong = _with_actor(core, _moved(core.actors[0], dx=1.0))
        with pytest.raises(AssertionError, match="centred"):
            assert_faces_are_framed(wrong)

    def test_a_face_cut_by_the_trim_of_a_bleeding_panel(self):
        golden = CORES / "73-panels-that-bleed.look.core.json"
        core = PanelCore.from_json(golden.read_text(encoding="utf-8"))
        bleed = _bleed(golden)
        assert bleed > 0
        assert_faces_are_framed(core, bleed=bleed)
        with pytest.raises(AssertionError, match="drawn"):
            assert_faces_are_framed(_with_actor(core, _moved(core.actors[0], dx=1.0)), bleed=bleed)

    @staticmethod
    def _with_a_figure_beside(core: PanelCore) -> PanelCore:
        outside = Disc(cx=core.width + 10.0, cy=core.height / 2, r=5.0)
        figure = CoreFigure(figure="ana", face_exclusion=outside)
        return core.model_copy(update={"figures": (figure,)})

    def test_a_figure_s_face_outside_a_picture_that_is_shown_whole(self):
        core = _golden("35-figures.waiting")
        assert core.backdrop is not None
        assert core.backdrop.image is not None
        assert core.backdrop.image.fit is Fit.CONTAIN
        with pytest.raises(AssertionError, match="centre"):
            assert_faces_are_framed(self._with_a_figure_beside(core))

    def test_a_cover_crop_may_leave_a_figure_s_face_outside(self):
        core = _golden("58-a-mouth-cropped-away")
        assert core.backdrop is not None
        assert core.backdrop.image is not None
        assert core.backdrop.image.fit is Fit.COVER
        assert any(figure.face_exclusion.cx > core.width for figure in core.figures)
        assert_faces_are_framed(core)
