"""Whether reading a text takes time linear in its length, which untrusted text must (py/redos).

Equal work is compared: one read of a long text against as many reads of a short one as make up
its length. A linear reader takes as long for both, and a quadratic one 32 times as long for the
long text, or 16 times for `assert_linear_in_lines`; no bound is in seconds, so a slow machine
changes nothing.

Each span is timed with the garbage collector off, since it makes a run that allocates much
superlinear in the heap it finds, and in the CPU time of this process rather than on the clock,
which also counts the wait for a processor. Windows counts that time in ticks of 15.6 ms and may
leave one out, so a span is repeated until it is several ticks long.
"""

import gc
import time
from collections.abc import Callable
from typing import NamedTuple

import pytest

SHORT, LONG = 2_000, 64_000


class Hostile(NamedTuple):
    """A line that is one unit over and over, between a start and an end."""

    start: str
    unit: str
    end: str = ""

    def of(self, size: int) -> str:
        return self.start + self.unit * (size // len(self.unit)) + self.end


#: How long, in seconds, the short reads together are made to last: four ticks on Windows.
SPAN = 0.06
#: How many times as long the long read may take: 1 for a linear reader, 16 for a quadratic one.
BOUND = 4


def _seconds[T](read: Callable[[T], object], text: T, times: int) -> float:
    start = time.process_time()
    for _ in range(times):
        read(text)
    return time.process_time() - start


def assert_equal_work[T](read: Callable[[T], object], short: T, long: T, times: int) -> None:
    """Whether reading `long` takes as long as reading `short`, a `times`-th of it, `times` times.

    The best of three counts: noise can make one comparison wrong, and a reader that is not
    linear is wrong in each. The first good one is the answer, so a linear reader is timed once.
    """
    gc.collect()
    gc.disable()
    try:
        read(short)  # What a first read alone pays for, such as compiling a pattern.
        rounds = 1
        while (small := _seconds(read, short, rounds * times)) < SPAN:
            rounds *= 2
        measured: list[tuple[float, float]] = []
        for attempt in range(3):
            if attempt:
                small = _seconds(read, short, rounds * times)
            large = _seconds(read, long, rounds)
            if large < BOUND * small:
                return
            measured.append((small, large))
    finally:
        gc.enable()
    pytest.fail(f"the long text takes over {BOUND} times as long as equal work: {measured}")


def assert_linear(read: Callable[[str], object], line: Hostile) -> None:
    """Whether a line takes time linear in its length: the longer is 32 times the shorter."""
    assert_equal_work(read, line.of(SHORT), line.of(LONG), LONG // SHORT)


#: How many times over a script repeats its lines, for `assert_linear_in_lines`.
FEW, MANY = 250, 4_000


def assert_linear_in_lines(read: Callable[[str], object], repeated: Callable[[int], str]) -> None:
    """Whether a script of many lines takes time linear in how many there are: 16 times as many.

    `repeated` writes the script that says a thing so many times.
    """
    assert_equal_work(read, repeated(FEW), repeated(MANY), MANY // FEW)
