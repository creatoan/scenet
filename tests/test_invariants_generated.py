"""The rules of the page of `tests/invariants.py`, on a sample of generated panels (#385).

The properties in `tests/properties/` already hold every generated panel to the lettering
boxes, the sound effects, the words, the SVG and accessible output. These are the rules
that look at what is drawn, which cost more, so they are held on a sample: `SAMPLE` panels
drawn with a fixed seed, the same on every machine and in every run, whatever the profile.
Each rule is a test of its own. The panels that break one today are counted in
`tests/invariants_known.yaml`, and the count may not grow.

Not run under mutmut: each surviving mutant of the solver would compile the whole sample.
"""

from collections.abc import Callable
from functools import cache

import pytest
from hypothesis import HealthCheck, Phase, given, seed, settings
from hypothesis.internal.conjecture import providers
from hypothesis.internal.constants_ast import Constants

import scenet
from scenet.core import PanelCore
from scenet.emit.svg import render
from scenet.errors import BalloonPlacementError, LayoutError, SfxPlacementError
from tests.invariants import (
    assert_drawn_shapes_are_clear,
    assert_lettering_is_painted_last,
    assert_letters_are_inside,
    assert_no_balloon_covers_a_figure_needlessly,
    assert_nothing_leaves_the_panel,
    assert_tails_cross_no_balloon,
    assert_tails_cross_no_caption_or_sound,
    assert_tails_reach_the_mouth,
    known_cases,
)
from tests.strategies import LIBRARY, Drawn, panels
from tests.under_mutmut import UNDER_MUTMUT

SEED = 385
SAMPLE = 40

pytestmark = pytest.mark.skipif(UNDER_MUTMUT, reason="a sweep of panels, too slow per mutant")


@cache
def _sample() -> tuple[tuple[Drawn, PanelCore], ...]:
    """The sampled panels the language has room to letter, each with its Core."""
    drawn_panels: list[Drawn] = []

    @seed(SEED)
    @settings(
        max_examples=SAMPLE,
        derandomize=False,
        database=None,
        deadline=None,
        phases=[Phase.generate],
        suppress_health_check=[HealthCheck.too_slow],
    )
    @given(panels())
    def draw(drawn: Drawn):
        drawn_panels.append(drawn)

    # Hypothesis also draws from the constants it finds in whatever modules happen to be
    # imported, so that a seed alone would not give the same panels in one test run as in
    # another. Without them it does.
    nothing = Constants()
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(providers, "_get_local_constants", lambda: nothing)
        draw()

    compiled: list[tuple[Drawn, PanelCore]] = []
    for drawn in drawn_panels:
        try:
            result = scenet.compile_panel(drawn.text, library=LIBRARY, base=drawn.base)
        except (BalloonPlacementError, LayoutError, SfxPlacementError):
            continue
        compiled.append((drawn, result.core))
    return tuple(compiled)


RULES: dict[str, Callable[[Drawn, PanelCore], object]] = {
    "letters are inside": lambda drawn, core: assert_letters_are_inside(core),
    "drawn shapes are clear": lambda drawn, core: assert_drawn_shapes_are_clear(core),
    "tails cross no balloon": lambda drawn, core: assert_tails_cross_no_balloon(core),
    "tails cross no caption or sound": (
        lambda drawn, core: assert_tails_cross_no_caption_or_sound(core)
    ),
    "tails reach the mouth": lambda drawn, core: assert_tails_reach_the_mouth(core),
    "nothing leaves the panel": lambda drawn, core: assert_nothing_leaves_the_panel(core),
    "no balloon covers a figure needlessly": (
        lambda drawn, core: assert_no_balloon_covers_a_figure_needlessly(core, margin=drawn.margin)
    ),
    "lettering is painted last": (
        lambda drawn, core: assert_lettering_is_painted_last(render(core))
    ),
}


#: How many panels of the sample break a rule today: the `sampled` lines of
#: `invariants_known.yaml`. The sample is the same in every run, so the count is too.
KNOWN: dict[str, int] = {
    case["rule"]: case["sampled"] for case in known_cases() if "sampled" in case
}


def test_the_sample_letters_something():
    """A rule run over nothing holds nothing: enough of the sample has something to check."""
    cores = [core for _, core in _sample()]
    assert sum(bool(core.balloons) for core in cores) > SAMPLE / 4
    assert any(core.captions for core in cores)
    assert any(len(core.balloons) > 1 for core in cores), "no tail has a balloon to cross"


@pytest.mark.parametrize("rule", RULES, ids=lambda rule: rule.replace(" ", "_"))
def test_no_more_sampled_panels_break_the_rule(rule: str):
    broken: list[str] = []
    for drawn, core in _sample():
        try:
            RULES[rule](drawn, core)
        except AssertionError as found:
            broken.append(f"{str(found).splitlines()[0]}\n{drawn.text}")
    held = KNOWN.get(rule, 0)
    assert len(broken) <= held, (
        f"{len(broken)} panels break it, where {held} may, the first:\n{broken[0]}"
    )


def test_every_sampled_line_names_a_rule():
    assert set(KNOWN) <= set(RULES)
