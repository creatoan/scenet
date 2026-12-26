"""The rules of the page of `tests/invariants.py`, on a sample of generated panels (#385).

The properties in `tests/properties/` already hold every generated panel to the lettering
boxes, the sound effects, the words, the SVG and accessible output. These are the rules
that look at what is drawn, which cost more, so they are held on a sample: the panels of
`tests/invariants_sample.yaml`, drawn once by `tests/draw_invariants_sample.py` and
committed, the same on every machine and whatever Hypothesis or the strategies become. A
panel the compiler can no longer letter fails here too.

A panel that breaks a rule today is a line of `tests/invariants_known.yaml`, held as the
gallery's are (`tests/test_invariants_gallery.py`).

Not run under mutmut: each surviving mutant of the solver would compile the whole sample.
"""

from collections.abc import Callable
from functools import cache
from pathlib import Path
from typing import Any

import pytest
import yaml

import scenet
from scenet.core import PanelCore
from scenet.emit.svg import render
from tests.invariants import (
    FIGURES,
    assert_drawn_shapes_are_clear,
    assert_lettering_is_painted_last,
    assert_letters_are_inside,
    assert_no_balloon_covers_a_figure_needlessly,
    assert_nothing_leaves_the_panel,
    assert_tails_cross_no_balloon,
    assert_tails_cross_no_caption_or_sound,
    assert_tails_reach_the_mouth,
    held,
)
from tests.under_mutmut import UNDER_MUTMUT

pytestmark = pytest.mark.skipif(UNDER_MUTMUT, reason="a sweep of panels, too slow per mutant")

#: Each sampled panel by name: its `document`, its `margin` and, if it names files, `base`.
SAMPLE: dict[str, dict[str, Any]] = yaml.safe_load(
    Path(__file__).with_name("invariants_sample.yaml").read_text(encoding="utf-8")
)

#: The sampled panels that break a rule today, and what their balloons cover of a figure.
CASES, KNOWN, SHARES = held("sample")


@cache
def _core(name: str) -> PanelCore:
    panel = SAMPLE[name]
    return scenet.compile_panel(panel["document"], base=panel.get("base")).core


RULES: dict[str, Callable[[str], object]] = {
    "letters are inside": lambda name: assert_letters_are_inside(_core(name)),
    "drawn shapes are clear": lambda name: assert_drawn_shapes_are_clear(_core(name)),
    "tails cross no balloon": lambda name: assert_tails_cross_no_balloon(_core(name)),
    "tails cross no caption or sound": lambda name: assert_tails_cross_no_caption_or_sound(
        _core(name)
    ),
    "tails reach the mouth": lambda name: assert_tails_reach_the_mouth(_core(name)),
    "nothing leaves the panel": lambda name: assert_nothing_leaves_the_panel(_core(name)),
    FIGURES: lambda name: assert_no_balloon_covers_a_figure_needlessly(
        _core(name), margin=SAMPLE[name]["margin"], held=SHARES.get(name)
    ),
    "lettering is painted last": lambda name: assert_lettering_is_painted_last(render(_core(name))),
}


def test_the_sample_letters_something():
    """A rule run over nothing holds nothing: enough of the sample has something to check."""
    cores = [_core(name) for name in SAMPLE]
    assert sum(bool(core.balloons) for core in cores) > len(cores) / 4
    assert any(core.captions for core in cores)
    assert any(len(core.balloons) > 1 for core in cores), "no tail has a balloon to cross"


def test_every_sample_line_is_a_panel_and_a_rule():
    """A line about a panel or a rule that is gone would hold nothing."""
    for case in CASES:
        assert case["rule"] in RULES, case
        assert case["sample"] in SAMPLE, case


@pytest.mark.parametrize("name", SAMPLE)
def test_the_panel_keeps_every_rule(name: str):
    """Every rule but the ones this panel is known to break, all of them reported."""
    broken: list[str] = []
    for rule, check in RULES.items():
        if name in KNOWN.get(rule, {}):
            continue
        try:
            check(name)
        except AssertionError as found:
            broken.append(f"{rule}: {str(found).splitlines()[0]}")
    assert not broken, "\n".join([*broken, SAMPLE[name]["document"]])


@pytest.mark.parametrize(
    ("rule", "name"),
    [
        pytest.param(
            rule,
            name,
            marks=pytest.mark.xfail(reason=reason, raises=AssertionError, strict=True),
            id=f"{rule.replace(' ', '_')}-{name}",
        )
        for rule, panels in KNOWN.items()
        for name, reason in panels.items()
    ],
)
def test_a_known_break_is_still_broken(rule: str, name: str):
    RULES[rule](name)
