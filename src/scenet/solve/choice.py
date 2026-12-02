"""How the solver chooses among candidates: the cheapest, by quantised cost, earliest first.

Every placement the solver makes -- a balloon, a caption, a sound effect, where a line of
text breaks -- scores a fixed list of candidates and keeps the cheapest. The costs come from
shapely, `math` and numpy, whose last digits differ between maths libraries (glibc, the
Windows runtime, macOS, emscripten under Pyodide) and between GEOS builds. A symmetric panel
gives two candidates the same cost in theory, and in practice two numbers a few ulps apart:
`cost < best_cost` then picks whichever one the platform's rounding favoured, and the same
document lays out differently on two machines. Rounding coordinates on the way out cannot
repair a choice made before it (#440).

So a cost is rounded to `COST_PLACES` decimals before it is compared, and an exact tie goes
to the candidate tried first. The order candidates are generated in is therefore part of
the layout, and each generator says what its order is.
"""

import math
from collections.abc import Iterable

__all__ = ["COST_PLACES", "cheapest"]

#: Decimal places a cost is compared at. A cost is a sum of weighted terms of order one; the
#: noise between platforms sits near the sixteenth significant digit, and a margin that a
#: reader could see is many orders of magnitude above the ninth. The same reasoning snaps
#: solved positions in `scenet.solve.staging`.
COST_PLACES = 9


def cheapest[T](scored: Iterable[tuple[T, float]]) -> T | None:
    """The candidate with the lowest cost, costs compared at `COST_PLACES` decimals.

    An exact tie, after rounding, goes to the candidate that comes first. A cost that is not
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
    best_key: tuple[float, int] | None = None
    for index, (candidate, cost) in enumerate(scored):
        if not math.isfinite(cost):
            continue
        key = (round(cost, COST_PLACES), index)
        if best_key is None or key < best_key:
            best, best_key = candidate, key
    return best
