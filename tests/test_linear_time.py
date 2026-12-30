"""What `tests/linear_time.py` answers depends on the reader, and not on the clock.

The clock is simulated: a reader here takes the seconds it is said to, so every answer is the
same on every machine. Windows counts CPU time in ticks of 15.6 ms, and at times leaves one
out: a script read in 20 ms measured 0.0 there, and a linear reader was called quadratic.
"""

import itertools
import time
from collections.abc import Callable

import pytest

from tests.linear_time import FEW, SHORT, Hostile, assert_linear, assert_linear_in_lines

TICK = 1 / 64


class Clock:
    """The CPU time of a process whose readers take the time they are said to."""

    def __init__(self) -> None:
        self.now = 0.4 * TICK
        self.asked = itertools.count()

    def reader(self, seconds: float, short: int, power: int) -> Callable[[str], object]:
        """One that takes `seconds` for a text of `short` characters."""

        def read(text: str) -> None:
            self.now += seconds * (len(text) / short) ** power

        return read

    def exact(self) -> float:
        return self.now

    def in_ticks(self) -> float:
        return self.now // TICK * TICK

    def in_ticks_with_one_lost(self) -> float:
        """Every second answer has one tick less, so each span measured is one short."""
        return self.in_ticks() - (next(self.asked) + 1) // 2 * TICK


def _lines(read: Callable[[str], object]) -> None:
    assert_linear_in_lines(read, lambda times: "x" * times)


def _characters(read: Callable[[str], object]) -> None:
    assert_linear(read, Hostile("", "x"))


#: Each helper, with how long its short text is here.
HELPERS = [
    pytest.param(_characters, SHORT, id="assert_linear"),
    pytest.param(_lines, FEW, id="assert_linear_in_lines"),
]


@pytest.mark.parametrize("kept", ["exact", "in_ticks", "in_ticks_with_one_lost"])
@pytest.mark.parametrize("seconds", [0.0001, 0.001, 0.0101, 0.0215, 0.1, 2.0])
@pytest.mark.parametrize(("helper", "short"), HELPERS)
class TestTheAnswer:
    def test_a_linear_reader_passes(
        self,
        monkeypatch: pytest.MonkeyPatch,
        helper: Callable[[Callable[[str], object]], None],
        short: int,
        seconds: float,
        kept: str,
    ) -> None:
        clock = Clock()
        monkeypatch.setattr(time, "process_time", getattr(clock, kept))
        helper(clock.reader(seconds, short, power=1))

    def test_a_quadratic_reader_fails(
        self,
        monkeypatch: pytest.MonkeyPatch,
        helper: Callable[[Callable[[str], object]], None],
        short: int,
        seconds: float,
        kept: str,
    ) -> None:
        clock = Clock()
        monkeypatch.setattr(time, "process_time", getattr(clock, kept))
        with pytest.raises(pytest.fail.Exception, match="times as long"):
            helper(clock.reader(seconds, short, power=2))
