"""Every Panel Core of the gallery keeps the rules of `tests/invariants.py` (#385).

A golden pins bytes, not what is right. The gallery's Cores are what its pictures are drawn
from, so they are what is held here, to the rules of the page: every lettered one of them.
They change only when a golden does, which is when somebody has to look. The rules about the
SVG as a file and about accessible output are held on every generated panel already
(`tests/properties/`).

A Panel Core records neither its margin nor the page's bleed, so the margin is read from the
gallery document the golden was built from, and the bleed from its Page Core golden. Its
own fonts are read from the gallery's folder by the digest the Core names them by.

A picture that breaks a rule today is a line of `tests/invariants_known.yaml`, with the issue
that fixes it. It is a strict expected failure, so that the fix fails that test, which is
when the line is taken out -- except a balloon over a figure, which is a matter of degree:
it may cover as much as it does today, and no more or less. Faces are held by
`tests/test_golden_framing.py`.

Not run under mutmut: the gallery's Cores are fixed, so what a mutant could change here is
only the drawing, and every surviving mutant of the emitter would draw the whole gallery.
"""

import hashlib
from collections.abc import Callable
from functools import cache
from pathlib import Path

import pytest

from scenet.core import PageCore, PanelCore
from scenet.emit.svg import render
from scenet.frontends.script_front import load_script
from scenet.frontends.yaml_front import load_panel, load_scene
from scenet.ir import PanelIR
from tests.invariants import (
    assert_drawn_shapes_are_clear,
    assert_effects_are_placed,
    assert_lettering_is_painted_last,
    assert_lettering_is_placed,
    assert_letters_are_inside,
    assert_no_balloon_covers_a_figure_needlessly,
    assert_nothing_leaves_the_panel,
    assert_tails_cross_no_balloon,
    assert_tails_cross_no_caption_or_sound,
    assert_tails_reach_the_mouth,
    known_cases,
)
from tests.under_mutmut import UNDER_MUTMUT

ROOT = Path(__file__).resolve().parent.parent
GALLERY = ROOT / "examples" / "gallery"
CORES = ROOT / "tests" / "golden" / "core"

SUFFIXES = (".panel.yaml", ".scene.yaml", ".script")

pytestmark = pytest.mark.skipif(UNDER_MUTMUT, reason="a sweep of goldens, too slow per mutant")

GOLDENS = {
    path.name.removesuffix(".core.json"): path
    for path in sorted(CORES.glob("*.core.json"))
    if ".page-" not in path.name
}

#: The one rule held by degree rather than as an expected failure.
FIGURES = "no balloon covers a figure needlessly"

#: The lines of `invariants_known.yaml` about the gallery.
_HELD = [case for case in known_cases() if "picture" in case]

#: The pictures that break a rule today, by rule, each with why.
KNOWN: dict[str, dict[str, str]] = {}
#: For `FIGURES`, what each picture's balloons cover today, in percent.
SHARES: dict[str, dict[str, float]] = {}
for case in _HELD:
    if case["rule"] == FIGURES:
        SHARES.setdefault(case["picture"], {})[case["balloon"]] = case["share"]
    else:
        reason = f"{case.get('grade', 'broken today')}, {case['issue']}"
        KNOWN.setdefault(case["rule"], {})[case["picture"]] = reason


@cache
def _core(name: str) -> PanelCore:
    return PanelCore.from_json(GOLDENS[name].read_text(encoding="utf-8"))


def _is_lettered(name: str) -> bool:
    core = _core(name)
    return bool(core.balloons or core.captions or core.sfx)


#: The goldens with something to letter, which is what the rules of the page are about.
LETTERED = [name for name in GOLDENS if _is_lettered(name)]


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


def _margin(name: str) -> float:
    """The margin the golden's panel was authored with."""
    stem, _, panel = name.partition(".")
    return _panels(_documents()[stem])[panel or "panel"].panel.margin


def _bleed(name: str) -> float:
    """How far past the trim the pages of the golden's document bleed."""
    page = CORES / f"{name.partition('.')[0]}.page-1.core.json"
    if not page.exists():
        return 0.0
    return PageCore.from_json(page.read_text(encoding="utf-8")).bleed


@cache
def _fonts() -> dict[str, bytes]:
    """The gallery's own font files, by digest; the shipped faces need none."""
    found = (path.read_bytes() for path in sorted(GALLERY.glob("fonts/*.[ot]tf")))
    return {hashlib.sha256(data).hexdigest(): data for data in found}


def _svg(name: str) -> str:
    return render(_core(name), resources=_fonts())


RULES: dict[str, Callable[[str], object]] = {
    "lettering is placed": lambda name: assert_lettering_is_placed(
        _core(name), margin=_margin(name)
    ),
    "sound effects are placed": lambda name: assert_effects_are_placed(
        _core(name), margin=_margin(name)
    ),
    "letters are inside": lambda name: assert_letters_are_inside(_core(name), _fonts()),
    "drawn shapes are clear": lambda name: assert_drawn_shapes_are_clear(_core(name)),
    "tails cross no balloon": lambda name: assert_tails_cross_no_balloon(_core(name)),
    "tails cross no caption or sound": lambda name: assert_tails_cross_no_caption_or_sound(
        _core(name)
    ),
    "tails reach the mouth": lambda name: assert_tails_reach_the_mouth(_core(name)),
    "nothing leaves the panel": lambda name: assert_nothing_leaves_the_panel(
        _core(name), bleed=_bleed(name)
    ),
    FIGURES: lambda name: assert_no_balloon_covers_a_figure_needlessly(
        _core(name), margin=_margin(name), held=SHARES.get(name)
    ),
    "lettering is painted last": lambda name: assert_lettering_is_painted_last(_svg(name)),
}


def _known(name: str) -> list[str]:
    return [rule for rule, pictures in KNOWN.items() if name in pictures]


def test_there_are_goldens_to_hold():
    """A rule run over nothing holds nothing: most of the gallery is lettered."""
    assert len(LETTERED) > len(GOLDENS) / 2


def test_every_known_case_is_a_lettered_golden_and_a_rule():
    """A line about a picture or a rule that is gone would hold nothing."""
    for case in _HELD:
        assert case["rule"] in RULES, case
        assert case["picture"] in LETTERED, case


@pytest.mark.parametrize("name", LETTERED)
def test_the_picture_keeps_every_rule(name: str):
    """Every rule but the ones this picture is known to break, all of them reported."""
    broken: list[str] = []
    for rule, check in RULES.items():
        if rule in _known(name):
            continue
        try:
            check(name)
        except AssertionError as found:
            broken.append(f"{rule}: {str(found).splitlines()[0]}")
    assert not broken, "\n".join(broken)


@pytest.mark.parametrize(
    ("rule", "name"),
    [
        pytest.param(
            rule,
            name,
            marks=pytest.mark.xfail(reason=reason, raises=AssertionError, strict=True),
            id=f"{rule.replace(' ', '_')}-{name}",
        )
        for rule, pictures in KNOWN.items()
        for name, reason in pictures.items()
    ],
)
def test_a_known_break_is_still_broken(rule: str, name: str):
    RULES[rule](name)
