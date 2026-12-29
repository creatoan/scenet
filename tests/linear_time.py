"""Whether reading a line takes time linear in its length, which untrusted text must (py/redos).

Each run is timed with the garbage collector off, in the CPU time of this process rather than
on the clock, as `TestTimeOnUntrustedText` in `tests/test_safe_yaml.py` explains. The longer
line is 32 times the shorter: a linear reader takes 32 times as long, a quadratic one 1,024.
"""

import gc
import time
from collections.abc import Callable
from typing import NamedTuple

SHORT, LONG = 2_000, 64_000


class Hostile(NamedTuple):
    """A line that is one unit over and over, between a start and an end."""

    start: str
    unit: str
    end: str = ""

    def of(self, size: int) -> str:
        return self.start + self.unit * (size // len(self.unit)) + self.end


def _seconds(read: Callable[[str], object], line: str) -> float:
    best = float("inf")
    gc.collect()
    gc.disable()
    try:
        for _ in range(3):
            start = time.process_time()
            read(line)
            best = min(best, time.process_time() - start)
    finally:
        gc.enable()
    return best


def assert_linear(read: Callable[[str], object], line: Hostile) -> None:
    """The bound is well clear of both, as is its floor, under which a clock says nothing."""
    small, large = _seconds(read, line.of(SHORT)), _seconds(read, line.of(LONG))
    assert large < 300 * max(small, 0.005), (small, large)
