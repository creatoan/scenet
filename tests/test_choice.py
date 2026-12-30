"""Every choice among candidates compares quantised costs and breaks a tie by order (#440).

A cost is computed with shapely, `math` and numpy, whose last digits differ between maths
libraries -- glibc, the Windows runtime, macOS, emscripten -- and between GEOS builds. Two
candidates that a symmetric panel makes equal in theory then come out a few ulps apart, and
`cost < best_cost` picks whichever the platform's rounding favoured. Final rounding cannot
repair that: the choice is made before it. So every selection in `solve/` goes through one
helper, which lets a later candidate replace the best only if it is cheaper by more than a
quantum, so that the earlier candidate wins a tie explicitly.
"""

import ast
import math
import re
import textwrap
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any

import pytest
from shapely.geometry import Point as ShapelyPoint
from shapely.geometry import box

import scenet
from scenet import PanelCore
from scenet.core import Box
from scenet.errors import ScenetError
from scenet.geom import BBox
from scenet.solve import balloons, sfx, text
from scenet.solve.choice import COST_PLACES, QUANTUM, beaten, cheapest
from tests.images import contract, png
from tests.under_mutmut import reads_the_source

ROOT = Path(__file__).resolve().parents[1]
SOLVE = ROOT / "src" / "scenet" / "solve"
GALLERY = ROOT / "examples" / "gallery"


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
            # Two doubles either side of a nine-place half boundary: rounding each cost to
            # nine places would set them a whole quantum apart, and let the noise decide.
            (math.nextafter(0.3009217305, math.inf), math.nextafter(0.3009217305, -math.inf)),
            (math.nextafter(0.3009217305, -math.inf), math.nextafter(0.3009217305, math.inf)),
        ],
    )
    def test_a_difference_in_the_last_digits_is_a_tie(self, first: float, second: float):
        assert cheapest([("first", first), ("second", second)]) == "first"

    def test_a_difference_under_the_quantum_never_decides(self):
        assert cheapest([("a", 1.0), ("b", 1.0 - QUANTUM / 2)]) == "a"

    def test_a_difference_over_the_quantum_decides(self):
        assert cheapest([("a", 1.0), ("b", 1.0 - 2 * QUANTUM)]) == "b"

    def test_the_quantum_is_nine_places(self):
        assert COST_PLACES == 9
        assert QUANTUM == 10.0**-9

    @pytest.mark.parametrize("cost", [math.inf, math.nan])
    def test_a_cost_that_is_not_finite_is_never_chosen(self, cost: float):
        assert cheapest([("a", cost)]) is None
        assert cheapest([("a", cost), ("b", 5.0)]) == "b"

    def test_a_generator_is_read_once(self):
        assert cheapest((name, float(len(name))) for name in ("ccc", "a", "bb")) == "a"

    @pytest.mark.parametrize("more", [0.0, 0.5, QUANTUM / 2])
    def test_what_is_beaten_would_not_have_been_chosen(self, more: float):
        assert beaten(1.0 + QUANTUM / 4, best=1.0)
        assert cheapest([("best", 1.0), ("beaten", 1.0 + QUANTUM / 4 + more)]) == "best"
        assert not beaten(1.0, best=1.0)


# ---------------------------------------------------------------- nothing chooses around it

#: A scorer is a function with `score` or `cost` as a word of its name: `_score`,
#: `_score_caption`, `sfx._cost`, `_shape_score`. A new one named so is held to the rule.
SCORER = re.compile(r"(^|_)(score|cost)s?(_|$)")

#: Every `min`, `max`, `sorted` and `.sort` with a `key=` in `solve/`, by file, function and
#: callee, and why it chooses nothing by cost.
ALLOWED: dict[tuple[str, str, str], str] = {
    ("balloons.py", "_within_frame", "min"): (
        "the nearer of at most two crossings of a convex frame; points that coincide are equal"
    ),
    ("balloons.py", "_edge_point", "min"): (
        "the nearer of at most two crossings of a convex frame; points that coincide are equal"
    ),
    ("describe.py", "describe", "sorted"): "by a face's snapped x, then by name",
    ("staging.py", "horizontal_order", "sorted"): "by a constant anchor fraction, then by name",
    ("staging.py", "horizontal_order", "sort"): "by a constant anchor fraction, then by name",
    ("text.py", "_composed", "sorted"): "by an integer, the side of its letter a mark sits on",
    ("text.py", "_composed", "max"): "by how many marks a letter takes, in an order fixed before",
    ("staging.py", "solve_staging", "sorted"): "by integer depth, then by an order already made",
}

ORDERINGS = {"min", "max", "sorted", "sort"}
ARGS = {"argmin", "argmax", "nanargmin", "nanargmax", "argsort"}
INEQUALITIES = (ast.Lt, ast.LtE, ast.Gt, ast.GtE)


def _name(node: ast.AST) -> str:
    """The identifier an expression is rooted at: `best` in `best[0]`, `_score` in `_score(c)`."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, (ast.Subscript, ast.Starred)):
        return _name(node.value)
    if isinstance(node, ast.Call):
        return _name(node.func)
    return ""


def _costly(node: ast.AST) -> bool:
    name = _name(node)
    return name.startswith("best") or bool(SCORER.search(name))


def _walk(node: ast.AST, function: str, inside: bool) -> Iterator[tuple[ast.AST, str, bool]]:
    """Every node, with its enclosing function and whether a `cheapest(...)` call holds it."""
    yield node, function, inside
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        function = node.name
    if isinstance(node, ast.Call) and _name(node.func) == "cheapest":
        inside = True
    for child in ast.iter_child_nodes(node):
        yield from _walk(child, function, inside)


def violations(source: str, filename: str) -> list[str]:
    """What in one module of `solve/` chooses by cost around `cheapest`.

    - A call to a scorer, outside a `cheapest(...)` call and outside another scorer, whose
      cost it is part of.
    - `min`, `max`, `sorted` or `.sort` with a `key=`, unless `ALLOWED` says why; or, outside
      a scorer, with a cost among its arguments.
    - `argmin`, `argmax` and their kin, which choose by value whatever the values are.
    - `<`, `<=`, `>` or `>=` on a cost, a score, or anything named `best...`.
    """
    found: list[str] = []
    for node, function, inside in _walk(ast.parse(source), "", inside=False):
        where = f"{filename}:{getattr(node, 'lineno', 0)} in {function or 'the module'}"
        if isinstance(node, ast.Call):
            callee = _name(node.func)
            if SCORER.search(callee) and not inside and not SCORER.search(function):
                found.append(f"{where}: {callee}() outside cheapest()")
            if callee in ORDERINGS:
                keyed = any(keyword.arg == "key" for keyword in node.keywords)
                if keyed and (filename, function, callee) not in ALLOWED:
                    found.append(f"{where}: {callee}(key=...)")
                costed = any(_costly(argument) for argument in node.args)
                if costed and not SCORER.search(function):
                    found.append(f"{where}: {callee}() of a cost")
            if callee in ARGS:
                found.append(f"{where}: {callee}()")
        if (
            isinstance(node, ast.Compare)
            and any(isinstance(op, INEQUALITIES) for op in node.ops)
            and any(_costly(operand) for operand in (node.left, *node.comparators))
        ):
            found.append(f"{where}: a comparison of costs")
    return found


def _placing(statement: str) -> str:
    """A statement as it would sit in the solver, in a function placing a balloon."""
    return "def _place(candidates, scored, costs, best, best_penalty, penalty, c, np):\n" + (
        textwrap.indent(statement, "    ")
    )


class TestNothingChoosesAroundTheHelper:
    @pytest.mark.parametrize(
        "statement",
        [
            "min(candidates, key=lambda c: _score(c))",
            "min(candidates, key=cost)",
            "sorted(scored, key=itemgetter(1))",
            "if _score(c, x=1) < best:\n    pass",
            "if cost(c) < best:\n    pass",
            "if penalty < best_penalty:\n    pass",
            "np.argmin(costs)",
            "if cost < best_cost:\n    pass",
            "if best is None or cost < best[0]:\n    pass",
            "max(costs)",
            "candidates.sort(key=lambda c: c.x)",
        ],
    )
    def test_each_way_round_it_is_found(self, statement: str):
        assert violations(_placing(statement), "balloons.py") != []

    @pytest.mark.parametrize(
        "statement",
        [
            "best = cheapest((c, _score(c)) for c in candidates)",
            "slack = max(0.0, 1.0 - penalty)",
            "ordered = sorted(names)",
            "if c.x < 0:\n    pass",
        ],
    )
    def test_the_rest_is_left_alone(self, statement: str):
        assert violations(_placing(statement), "balloons.py") == []

    def test_a_scorer_may_add_up_other_costs(self):
        source = "def _score(c):\n    return _mass_cost(c) + max(0.0, _edge_cost(c))\n"
        assert violations(source, "balloons.py") == []

    def test_an_allowance_names_its_function(self):
        source = "def _other(points, origin):\n    return min(points, key=origin.distance_to)\n"
        assert violations(source, "balloons.py") != []

    @reads_the_source
    @pytest.mark.parametrize(
        "path", sorted(p for p in SOLVE.glob("*.py") if p.name != "choice.py"), ids=lambda p: p.name
    )
    def test_none_in_the_solver(self, path: Path):
        assert violations(path.read_text(encoding="utf-8"), path.name) == []

    @reads_the_source
    def test_every_allowance_is_still_needed(self):
        used = set()
        for path in SOLVE.glob("*.py"):
            for node, function, _ in _walk(ast.parse(path.read_text(encoding="utf-8")), "", False):
                if isinstance(node, ast.Call) and _name(node.func) in ORDERINGS:
                    used.add((path.name, function, _name(node.func)))
        assert set(ALLOWED) <= used


# ---------------------------------------------------------------- the quantum, measured


def _gallery_costs(monkeypatch: pytest.MonkeyPatch) -> list[list[float]]:
    """The finite costs of every choice the gallery makes, one list per choice."""
    seen: list[list[float]] = []

    def spy(scored: Iterable[tuple[Any, float]]) -> Any:
        listed = list(scored)
        seen.append([cost for _, cost in listed if math.isfinite(cost)])
        return cheapest(listed)

    for module in (balloons, sfx, text):
        monkeypatch.setattr(module, "cheapest", spy)
    for path in sorted(GALLERY.iterdir()):
        if path.suffix not in {".yaml", ".script"} or path.name == "manifest.yaml":
            continue
        try:
            scenet.compile_panel(path)
        except ScenetError:
            scenet.compile(path)
    return [costs for costs in seen if costs]


def test_the_quantum_sits_between_the_noise_and_every_real_margin(
    monkeypatch: pytest.MonkeyPatch,
):
    """In every choice the gallery makes, a cost is either within noise of the winner's --
    the last digits of a tie, about 1e-16 -- or further from it than ten quanta. A margin
    within a few quanta of the threshold would be decided by the noise again."""
    costs = _gallery_costs(monkeypatch)
    assert len(costs) > 100
    for choice in costs:
        winner = min(choice)
        for cost in choice:
            gap = cost - winner
            assert gap < 1e-12 or gap > 10 * QUANTUM, (gap, choice)


#: Below this, a legality margin is within reach of float noise (about 1e-15), and the
#: strict comparisons in `sfx.place_effects` would be decided by it.
LEGAL_MARGIN = 1e-6


def _effect_margins(
    placed: Iterable[sfx.PlacedEffect],
    *,
    actors: Any,
    panel: BBox,
    blocked: Iterable[BBox],
    bystanders: Any,
    inside: Any,
) -> Iterator[tuple[str, float]]:
    """How far each placed effect is from the edge of what is legal, by rule."""
    frame = box(panel.x, panel.y, panel.right, panel.bottom)
    faces = [*(a.face for a in actors.values()), *bystanders.faces]
    covers = [box(a.x, a.y, a.right, a.bottom) for a in blocked]
    effects = list(placed)
    for index, effect in enumerate(effects):
        zone = effect.zone
        yield "frame", frame.exterior.distance(zone)
        if inside is not None:
            yield "shape", inside.exterior.distance(zone)
        for face in faces:
            yield "face", zone.distance(ShapelyPoint(face.cx, face.cy)) - face.r
        for cover in covers:
            yield "inset", zone.distance(cover)
        for other in effects[:index]:
            yield "effect", zone.distance(other.zone)


def test_no_sound_effect_in_the_gallery_sits_on_a_legality_boundary(
    monkeypatch: pytest.MonkeyPatch,
):
    """`sfx.place_effects` compares strictly, with no epsilon, which is sound only while no
    example lands within float noise of a rule. Over the gallery, every placed effect's margin --
    to the frame, to a face, to another effect, to an inset -- is above 1e-6 (when this was
    written the closest were 4.5 to a face and 43 to the frame). A future example near the edge
    fails here, rather than having its position decided by the last digits."""
    margins: list[tuple[str, float]] = []
    real = balloons.place_effects

    def spy(events: Any, **kwargs: Any) -> Any:
        placed = real(events, **kwargs)
        margins.extend(
            _effect_margins(
                placed,
                actors=kwargs["actors"],
                panel=kwargs["panel"],
                blocked=kwargs.get("blocked", ()),
                bystanders=kwargs.get("bystanders", sfx.NOBODY),
                inside=kwargs.get("inside"),
            )
        )
        return placed

    monkeypatch.setattr(balloons, "place_effects", spy)
    for path in sorted(GALLERY.iterdir()):
        if path.suffix not in {".yaml", ".script"} or path.name == "manifest.yaml":
            continue
        try:
            scenet.compile_panel(path)
        except ScenetError:
            scenet.compile(path)
    assert len(margins) > 50
    assert [m for m in margins if m[1] <= LEGAL_MARGIN] == []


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
    return scenet.compile_panel(f"direction: {direction}\n{SYMMETRIC}", base=files).core


def _box(core: PanelCore) -> Box:
    (caption,) = core.captions
    return caption.box


class TestASymmetricPanel:
    """A tie in theory resolves the same way on every platform: to where reading starts.

    On macOS the two corners are a last digit apart, and before the helper right to left
    went top left. Where a platform computes them exactly equal, the old strict `<` kept
    the first too, and these would pass without the helper: `TestCheapest` holds the
    mechanism on every platform, with the pairs measured here."""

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
