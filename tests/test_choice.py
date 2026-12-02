"""Every choice among candidates compares quantised costs and breaks a tie by order (#440).

A cost is computed with shapely, `math` and numpy, whose last digits differ between maths
libraries -- glibc, the Windows runtime, macOS, emscripten -- and between GEOS builds. Two
candidates that a symmetric panel makes equal in theory then come out a few ulps apart, and
`cost < best_cost` picks whichever the platform's rounding favoured. Final rounding cannot
repair that: the choice is made before it. So every selection in `solve/` goes through one
helper, which rounds each cost to `COST_PLACES` decimals and lets the earlier candidate win
an exact tie, explicitly.
"""

import math
import re
from pathlib import Path
from typing import Any

import pytest

from scenet import PanelCore, compile_source
from scenet.core import Box
from scenet.geom import BBox
from scenet.solve import balloons
from scenet.solve.choice import COST_PLACES, cheapest
from tests.images import contract, png

SOLVE = Path(__file__).resolve().parents[1] / "src" / "scenet" / "solve"


class TestCheapest:
    def test_the_lowest_cost_wins(self):
        assert cheapest([("a", 3.0), ("b", 1.0), ("c", 2.0)]) == "b"

    def test_nothing_to_choose_from_is_none(self):
        assert cheapest([]) is None

    def test_an_exact_tie_goes_to_the_earlier_candidate(self):
        assert cheapest([("a", 1.0), ("b", 1.0)]) == "a"
        assert cheapest([("b", 1.0), ("a", 1.0)]) == "b"

    @pytest.mark.parametrize(
        ("first", "second"),
        [
            # 0.1 + 0.2 is the classic: equal in theory, one ulp apart in binary.
            (0.1 + 0.2, 0.3),
            (0.3, 0.1 + 0.2),
            # What a symmetric panel produced on macOS: the mirror of a corner, a last digit off.
            (0.7736832279887038, 0.773683227988704),
            (0.773683227988704, 0.7736832279887038),
        ],
    )
    def test_a_difference_in_the_last_digits_is_a_tie(self, first: float, second: float):
        assert cheapest([("first", first), ("second", second)]) == "first"

    def test_a_difference_above_the_quantum_still_decides(self):
        step = 10.0**-COST_PLACES * 10
        assert cheapest([("a", 1.0), ("b", 1.0 - step)]) == "b"

    def test_the_quantum_is_far_above_the_noise_and_far_below_any_real_margin(self):
        assert COST_PLACES == 9

    @pytest.mark.parametrize("cost", [math.inf, math.nan])
    def test_a_cost_that_is_not_finite_is_never_chosen(self, cost: float):
        assert cheapest([("a", cost)]) is None
        assert cheapest([("a", cost), ("b", 5.0)]) == "b"

    def test_a_generator_is_read_once(self):
        assert cheapest((name, float(len(name))) for name in ("ccc", "a", "bb")) == "a"


class TestNoRawComparison:
    """The helper is the only place in `solve/` that compares one cost with another."""

    #: `cost < best_cost`, `score < best_score`, `cost < best[0]`, and the same mirrored.
    RAW = re.compile(r"\b\w*(cost|score)\w*(\[\w+\])?\s*[<>]=?[^>]|[<>]=?\s*\w*(cost|score)\b")

    def test_the_pattern_finds_what_it_is_for(self):
        for line in (
            "if cost < best_cost:",
            "if score < best_score:",
            "if best is None or cost < best[0]:",
            "if best_cost > cost:",
            "if cost <= best_cost:",
        ):
            assert self.RAW.search(line), line

    def test_the_pattern_leaves_the_rest_alone(self):
        for line in (
            "def _mass_cost(candidate: BBox) -> float:",
            "cost += W_EDGE * max(0.0, 1.0 - slack)",
            "if limits.direction is Direction.RTL:",
        ):
            assert not self.RAW.search(line), line

    @pytest.mark.parametrize(
        "path", sorted(p for p in SOLVE.glob("*.py") if p.name != "choice.py"), ids=lambda p: p.name
    )
    def test_none_outside_the_helper(self, path: Path):
        found = [
            f"{path.name}:{number}: {line.strip()}"
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
            if self.RAW.search(line.split("#", 1)[0])
        ]
        assert found == []


# ---------------------------------------------------------------- a symmetric panel

#: One figure dead centre, its face across the top-centre zone, so that a caption which
#: prefers the top centre cannot have it and is left the two top corners: mirror images,
#: equal in cost in theory. Every number is exact in binary, mirrored or not.
FIGURE = {
    "mid": {
        "face": {"center": [600, 60], "radius": 50},
        "mouth": [600, 90],
        "body": [[520, 60], [680, 60], [700, 600], [500, 600]],
    }
}

SYMMETRIC = """panel: {size: [1200, 600]}
cast:
  MID: {figure: mid}
setting: {image: art/p.png}
script:
  - caption: {text: "Midnight.", prefer: top_center}
"""

FRAME = BBox(0.0, 0.0, 1200.0, 600.0)


def _compile(direction: str) -> PanelCore:
    files = {"art/p.png": png(1200, 600), "art/p.art.yaml": contract((1200, 600), FIGURE)}
    return compile_source(f"direction: {direction}\n{SYMMETRIC}", base=files).core


def _box(core: PanelCore) -> Box:
    (caption,) = core.captions
    return caption.box


class TestASymmetricPanel:
    """A tie in theory resolves the same way on every platform: to where reading starts."""

    def test_the_two_corners_tie_in_theory_but_not_in_the_last_digit(
        self, monkeypatch: pytest.MonkeyPatch
    ):
        # The premise of the test, measured rather than assumed: if the corners stopped
        # tying, the choice below would be decided by a real margin and test nothing.
        scored: list[tuple[BBox, float]] = []
        score = balloons._score_caption

        def spy(candidate: BBox, **options: Any) -> float:
            cost = score(candidate, **options)
            scored.append((candidate, cost))
            return cost

        monkeypatch.setattr(balloons, "_score_caption", spy)
        _compile("ltr")
        top = [cost for candidate, cost in scored if candidate.y < 50 and math.isfinite(cost)]
        assert len(top) == 2
        left, right = top
        assert round(left, COST_PLACES) == round(right, COST_PLACES)

    def test_left_to_right_it_goes_top_left(self):
        box = _box(_compile("ltr"))
        assert box.x < FRAME.width / 2
        assert box.y < 50

    def test_right_to_left_it_goes_top_right(self):
        box = _box(_compile("rtl"))
        assert box.right > FRAME.width / 2
        assert box.y < 50

    def test_right_to_left_is_the_mirror(self):
        ltr, rtl = _box(_compile("ltr")), _box(_compile("rtl"))
        mirrored = FRAME.width - rtl.right
        assert (mirrored, rtl.y) == pytest.approx((ltr.x, ltr.y), abs=0.01)
