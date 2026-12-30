"""The suite in two halves, which `Tests on Windows` runs in two jobs (`tests/halves.py`)."""

from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from tests import halves

ROOT = Path(__file__).resolve().parents[1]

#: Files of every kind the suite collects, with a count of tests each.
COUNTS = Counter(
    {
        "tests/test_security_model.py": 40,
        "tests/test_golden.py": 700,
        "tests/test_cli.py": 120,
        "tests/test_ir.py": 90,
        "src/scenet/ir.py": 12,
        "docs/reference/shot_types.md": 3,
        "README.md": 5,
    }
)


def _both(counts: Counter[str]) -> list[set[str]]:
    return [halves.files_of(counts, number, 2) for number in (1, 2)]


def test_every_file_is_in_exactly_one_half():
    one, other = _both(COUNTS)
    assert one
    assert other
    assert one | other == set(COUNTS)
    assert not one & other


def test_a_new_test_file_is_in_exactly_one_half():
    counts = COUNTS + Counter({"tests/test_written_tomorrow.py": 9})
    holders = [half for half in _both(counts) if "tests/test_written_tomorrow.py" in half]
    assert len(holders) == 1


def test_the_split_is_the_same_in_whatever_order_the_files_are_found():
    reversed_ = Counter(dict(reversed(COUNTS.items())))
    assert _both(reversed_) == _both(COUNTS)


def test_the_split_goes_by_time_and_not_by_the_number_of_files():
    slow = next(iter(halves.SECONDS_OF_SLOW_FILES))
    counts = Counter({slow: 1, **{f"tests/test_{letter}.py": 1 for letter in "abcdefgh"}})
    alone = [half for half in _both(counts) if slow in half]
    assert alone == [{slow}]


def test_a_file_that_is_not_timed_costs_what_its_tests_do():
    assert halves.seconds_of("tests/test_new.py", 10) == 10 * halves.SECONDS_PER_TEST
    slow, seconds = next(iter(halves.SECONDS_OF_SLOW_FILES.items()))
    assert halves.seconds_of(slow, 10_000) == seconds


def test_every_timed_file_is_there():
    assert [path for path in halves.SECONDS_OF_SLOW_FILES if not (ROOT / path).is_file()] == []


@pytest.mark.parametrize("given", ["0/2", "3/2", "1", "a/2", "1/0"])
def test_a_half_that_is_none_is_refused(given: str):
    with pytest.raises(pytest.UsageError):
        halves.parse(given)


class _Config:
    def __init__(self, half: str) -> None:
        self.deselected: list[Any] = []
        self._half = half
        self.hook = SimpleNamespace(pytest_deselected=self._keep)

    def _keep(self, items: list[Any]) -> None:
        self.deselected.extend(items)

    def getoption(self, name: str) -> str:
        assert name == "half"
        return self._half


def _items() -> list[Any]:
    return [
        SimpleNamespace(nodeid=f"{path}::test_{number}")
        for path, count in COUNTS.items()
        for number in range(count)
    ]


def test_each_test_runs_in_exactly_one_half():
    whole = _items()
    ran: list[str] = []
    for number in (1, 2):
        items = list(whole)
        config = _Config(f"{number}/2")
        halves.pytest_collection_modifyitems(config, items)  # pyright: ignore[reportArgumentType]
        assert len(items) + len(config.deselected) == len(whole)
        ran += [item.nodeid for item in items]
    assert sorted(ran) == sorted(item.nodeid for item in whole)


def test_without_a_half_every_test_runs():
    items = _items()
    config = _Config("")
    halves.pytest_collection_modifyitems(config, items)  # pyright: ignore[reportArgumentType]
    assert len(items) == len(_items())
    assert config.deselected == []
