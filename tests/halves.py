"""`--half N/2`: one of two halves of the suite, for the two jobs behind `Tests on Windows`.

The suite ran near that job's limit of 30 minutes on a slow runner, and was cut there with
every test passing. A half holds whole files, so a module's fixtures are built once, and is
chosen from the tests pytest has collected: every test file, doctest and documentation example
is in exactly one half, new ones too.
"""

from collections import Counter
from collections.abc import Mapping

import pytest

#: Seconds each of the slowest files takes on `windows-latest`, setup and teardown included,
#: as `--durations=0` timed them (run 52781891626, 2026-12-30). Fit them again when one half
#: is regularly much slower than the other.
SECONDS_OF_SLOW_FILES: dict[str, int] = {
    "tests/test_prepare_release.py": 106,
    "tests/test_mutation_legs.py": 84,
    "tests/test_golden.py": 83,
    "tests/test_script_cues.py": 62,
    "tests/test_comic_neue_completed.py": 48,
    "tests/test_safe_yaml.py": 39,
    "tests/test_number_ranges.py": 38,
    "tests/test_book_render.py": 33,
    "tests/test_bounded_messages.py": 31,
    "tests/test_mcp_folders.py": 30,
    "tests/test_gallery.py": 27,
    "tests/test_tails_over_words.py": 26,
    "tests/test_mcp_http.py": 26,
    "tests/test_site.py": 20,
    "tests/test_mcp_results.py": 20,
    "tests/properties/test_broken_documents.py": 19,
    "tests/test_emanata.py": 16,
    "tests/properties/test_agreement_check_and_build.py": 15,
    "tests/test_crowded_note.py": 15,
    "tests/test_script_headings.py": 15,
    "tests/properties/test_schema_parity.py": 14,
    "tests/test_validation_wording.py": 14,
    "tests/test_compile_entry.py": 13,
    "tests/test_diagnostics_reference.py": 13,
    "tests/test_build_several.py": 11,
    "tests/test_pdf.py": 11,
    "tests/test_pdf_live_text.py": 11,
}

#: Seconds one test of any other file takes: what the same run left them, over their number.
SECONDS_PER_TEST = 0.026


def seconds_of(path: str, tests: int) -> float:
    """What a file is expected to take: as timed, or else by how many tests it holds."""
    return SECONDS_OF_SLOW_FILES.get(path, tests * SECONDS_PER_TEST)


def files_of(tests: Mapping[str, int], number: int, of: int) -> set[str]:
    """The files of one of `of` shares, numbered from 1, near one cost in time.

    `tests` holds each file's number of tests. The costliest file goes to the share that costs
    least so far, then the next costliest, and so on, as `scripts/mutation.py` shards.
    """
    shares: list[set[str]] = [set() for _ in range(of)]
    seconds = [0.0] * of
    costs = {path: seconds_of(path, count) for path, count in tests.items()}
    for path in sorted(costs, key=lambda path: (-costs[path], path)):
        cheapest = seconds.index(min(seconds))
        shares[cheapest].add(path)
        seconds[cheapest] += costs[path]
    return shares[number - 1]


def parse(given: str) -> tuple[int, int]:
    """`1/2` as `(1, 2)`; anything that is not a half of two is a usage error."""
    if given not in ("1/2", "2/2"):
        msg = f"--half takes 1/2 or 2/2, not {given!r}"
        raise pytest.UsageError(msg)
    number, _, of = given.partition("/")
    return int(number), int(of)


def _file_of(item: pytest.Item) -> str:
    """The file a test is in, as its node id names it: `/` on every system."""
    return item.nodeid.partition("::")[0]


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--half",
        default="",
        metavar="N/2",
        help="run one of two halves of the suite, whole files, as `Tests on Windows` does",
    )


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    given = str(config.getoption("half"))
    if not given:
        return
    number, of = parse(given)
    mine = files_of(Counter(map(_file_of, items)), number, of)
    others = [item for item in items if _file_of(item) not in mine]
    items[:] = [item for item in items if _file_of(item) in mine]
    config.hook.pytest_deselected(items=others)
