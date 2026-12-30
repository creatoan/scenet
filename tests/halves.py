"""`--half N/2`: one of two halves of the suite, for the two jobs behind `Tests on Windows`.

The suite ran near that job's limit of 30 minutes on a slow runner, and was cut there with
every test passing. A half holds whole files, so a module's fixtures are built once, and a
file's half follows from its path alone: every test file, doctest and documentation example
is in exactly one half, new ones too, whatever each job collected.
"""

import hashlib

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


def _split_by_time() -> dict[str, int]:
    """The timed files' halves: the costliest to the half that costs less so far, and so on."""
    seconds = [0, 0]
    halves: dict[str, int] = {}
    for path, cost in sorted(SECONDS_OF_SLOW_FILES.items(), key=lambda kv: (-kv[1], kv[0])):
        cheapest = seconds.index(min(seconds))
        halves[path] = cheapest + 1
        seconds[cheapest] += cost
    return halves


_TIMED_HALVES = _split_by_time()

#: Set when a half is left with no test while the other holds some.
_ALL_IN_THE_OTHER = pytest.StashKey[bool]()


def half_of(path: str) -> int:
    """1 or 2, by the path alone: a timed file from the table, any other by its digest.

    Each job collects for itself, so nothing else it finds may decide: computed from what was
    collected, one test more on one runner moved files, some into neither half.
    """
    digest = hashlib.sha256(path.encode("utf-8")).digest()
    return _TIMED_HALVES.get(path, 1 + digest[0] % 2)


def parse(given: str) -> int:
    """`1/2` as 1; anything that is not a half of two is a usage error."""
    if given not in ("1/2", "2/2"):
        msg = f"--half takes 1/2 or 2/2, not {given!r}"
        raise pytest.UsageError(msg)
    return int(given.partition("/")[0])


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


# Last, after `-k` and `-m` have deselected, so a half left empty by them can be told apart
# from a selection that matched nothing.
@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    given = str(config.getoption("half"))
    if not given:
        return
    number = parse(given)
    mine = [item for item in items if half_of(_file_of(item)) == number]
    others = [item for item in items if half_of(_file_of(item)) != number]
    config.stash[_ALL_IN_THE_OTHER] = bool(others) and not mine
    items[:] = mine
    config.hook.pytest_deselected(items=others)


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    if exitstatus == pytest.ExitCode.NO_TESTS_COLLECTED and session.config.stash.get(
        _ALL_IN_THE_OTHER, False
    ):
        session.exitstatus = pytest.ExitCode.OK
