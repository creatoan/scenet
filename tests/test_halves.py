"""The suite in two halves, which `Tests on Windows` runs in two jobs (`tests/halves.py`)."""

import os
import subprocess
import sys
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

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


def test_every_file_is_in_one_of_the_two_halves():
    assert {halves.half_of(path) for path in COUNTS} == {1, 2}
    assert halves.half_of("tests/test_written_tomorrow.py") in (1, 2)


def test_a_file_s_half_is_its_path_s_alone():
    """Two runners collect for themselves: nothing they find may move another file.

    Computed from what was collected, one test more on one runner shifted the split, and a
    file could be in neither half with both jobs green.
    """
    whole = [f"tests/test_{number}.py" for number in range(300)]
    alone = {path: halves.half_of(path) for path in [*whole, *halves.SECONDS_OF_SLOW_FILES]}
    alone["tests/test_new.py"] = halves.half_of("tests/test_new.py")
    for found in (whole, whole[1:], whole[::2], [*whole, "tests/test_new.py"]):
        for count in (1, 7):
            items = _items(Counter(dict.fromkeys([*found, *halves.SECONDS_OF_SLOW_FILES], count)))
            for number in (1, 2):
                kept = _run(f"{number}/2", items)
                assert {item.nodeid.partition("::")[0] for item in kept} == {
                    path
                    for path in [*found, *halves.SECONDS_OF_SLOW_FILES]
                    if alone[path] == number
                }


def test_a_path_is_placed_the_same_in_every_process():
    """`hash()` of a string differs from one process to the next; a digest does not."""
    paths = [f"tests/test_{letter}.py" for letter in "abcdefghijklmnop"]
    script = f"from tests.halves import half_of; print([half_of(path) for path in {paths}])"
    for seed in ("1", "2"):
        ran = subprocess.run(  # noqa: S603 -- this interpreter, on a script written here
            [sys.executable, "-c", script],
            cwd=ROOT,
            env={**os.environ, "PYTHONHASHSEED": seed},
            capture_output=True,
            text=True,
            check=True,
        )
        assert ran.stdout.strip() == str([halves.half_of(path) for path in paths])


def test_the_timed_files_are_split_by_their_time():
    seconds = [0, 0]
    for path, cost in halves.SECONDS_OF_SLOW_FILES.items():
        seconds[halves.half_of(path) - 1] += cost
    assert abs(seconds[0] - seconds[1]) <= max(halves.SECONDS_OF_SLOW_FILES.values())


def test_every_timed_file_is_there():
    assert [path for path in halves.SECONDS_OF_SLOW_FILES if not (ROOT / path).is_file()] == []


@pytest.mark.parametrize("given", ["0/2", "3/2", "1", "a/2", "1/0"])
def test_a_half_that_is_none_is_refused(given: str):
    with pytest.raises(pytest.UsageError):
        halves.parse(given)


class _Config:
    def __init__(self, half: str) -> None:
        self.deselected: list[Any] = []
        self.stash = pytest.Stash()
        self._half = half
        self.hook = SimpleNamespace(pytest_deselected=self._keep)

    def _keep(self, items: list[Any]) -> None:
        self.deselected.extend(items)

    def getoption(self, name: str) -> str:
        assert name == "half"
        return self._half


def _items(counts: Counter[str] = COUNTS) -> list[Any]:
    return [
        SimpleNamespace(nodeid=f"{path}::test_{number}")
        for path, count in counts.items()
        for number in range(count)
    ]


def _run(half: str, whole: list[Any], config: _Config | None = None) -> list[Any]:
    items = list(whole)
    halves.pytest_collection_modifyitems(cast("pytest.Config", config or _Config(half)), items)
    return items


def test_each_test_runs_in_exactly_one_half():
    whole = _items()
    ran: list[str] = []
    for number in (1, 2):
        config = _Config(f"{number}/2")
        items = _run("", whole, config)
        assert len(items) + len(config.deselected) == len(whole)
        ran += [item.nodeid for item in items]
    assert sorted(ran) == sorted(item.nodeid for item in whole)


def test_without_a_half_every_test_runs():
    config = _Config("")
    assert len(_run("", _items(), config)) == len(_items())
    assert config.deselected == []


@pytest.mark.parametrize(
    ("selected", "status", "expected"),
    [
        (True, pytest.ExitCode.NO_TESTS_COLLECTED, pytest.ExitCode.OK),
        (True, pytest.ExitCode.TESTS_FAILED, pytest.ExitCode.TESTS_FAILED),
        (False, pytest.ExitCode.NO_TESTS_COLLECTED, pytest.ExitCode.NO_TESTS_COLLECTED),
    ],
    ids=["the other half has them all", "a failure", "nothing was selected"],
)
def test_a_half_left_with_nothing_passes_only_when_the_other_has_it(
    selected: bool, status: pytest.ExitCode, expected: pytest.ExitCode
):
    """`-k` may leave every test in one half; one that matches none still fails."""
    path = "tests/test_cli.py"
    config = _Config(f"{3 - halves.half_of(path)}/2")
    assert _run("", _items(Counter({path: 2} if selected else {})), config) == []
    session = SimpleNamespace(config=config, exitstatus=status)
    halves.pytest_sessionfinish(cast("pytest.Session", session), status)
    assert session.exitstatus == expected
