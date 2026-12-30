"""How the solver chooses among candidates: the cheapest by more than a quantum, earliest first.

Every placement the solver makes -- a balloon, a caption, a sound effect, where a line of
text breaks -- scores a fixed list of candidates and keeps the cheapest. The costs come from
shapely, `math` and numpy, whose last digits differ between maths libraries (glibc, the
Windows runtime, macOS, emscripten under Pyodide) and between GEOS builds. A symmetric panel
gives two candidates the same cost in theory, and in practice two numbers a few ulps apart:
`cost < best_cost` then picks whichever one the platform's rounding favoured, and the same
document lays out differently on two machines. Rounding coordinates on the way out cannot
repair a choice made before it.

So a later candidate replaces the best so far only if it is cheaper by more than `QUANTUM`,
and a tie goes to the candidate tried first. The order candidates are generated in is
therefore part of the layout, and each generator says what its order is.

Rounding each cost to `COST_PLACES` decimals and comparing the rounded values would not do:
two costs equal in theory can sit either side of a half-quantum boundary, round a whole
quantum apart, and let the noise decide after all. A margin has no such boundary for a tie:
only a real difference of about one quantum is near the edge, and the gallery's smallest is
thousands of quanta (`tests/test_choice.py` measures it).

What this settles is the comparison of costs. Which candidates are legal at all is decided
before, by the geometry's own predicates -- containment, distance, overlap -- and those are
not quantised here.
"""

import math
from collections.abc import Iterable

__all__ = ["COST_PLACES", "QUANTUM", "beaten", "cheapest"]

#: Decimal places a cost is compared at. A cost is a sum of weighted terms of order one; the
#: noise between platforms sits near the sixteenth significant digit, six orders below. The
#: same reasoning snaps solved positions in `scenet.solve.staging`.
COST_PLACES = 9

#: How much cheaper a candidate must be than the best so far to replace it.
QUANTUM = 10.0**-COST_PLACES


def beaten(so_far: float, best: float) -> bool:
    """Whether a cost that can only grow has lost already, so that working it out may stop.

    It saves work and settles nothing: `cheapest` would not have chosen what ends up dearer
    than the best, by however little.

    Args:
        so_far: What a candidate costs before the rest of it is added.
        best: The least any candidate before it cost.

    Example:
        >>> from scenet.solve.choice import beaten
        >>> beaten(2.0, best=1.5), beaten(1.5, best=1.5)
        (True, False)
    """
    return so_far > best


def cheapest[T](scored: Iterable[tuple[T, float]]) -> T | None:
    """The cheapest candidate, where only a difference of more than `QUANTUM` counts.

    Candidates are read in order, and one replaces the best so far only if its cost is lower
    by more than `QUANTUM`; so of costs closer than that, the first wins. A cost that is not
    finite -- infinite for a candidate scored as illegal, or NaN -- is never chosen.

    Args:
        scored: Each candidate with its cost, in the order they were generated. Read once.

    Returns:
        The cheapest candidate, or None if there was none with a finite cost.

    Example:
        >>> from scenet.solve.choice import cheapest
        >>> cheapest([("left", 0.1 + 0.2), ("right", 0.3)])
        'left'
        >>> cheapest([("right", 0.3), ("left", 0.1 + 0.2)])
        'right'
        >>> cheapest([("nowhere", float("inf"))]) is None
        True
    """
    best: T | None = None
    best_cost = math.inf
    for candidate, cost in scored:
        if not math.isfinite(cost):
            continue
        if best is None or cost < best_cost - QUANTUM:
            best, best_cost = candidate, cost
    return best
