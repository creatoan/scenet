"""The weekly mutation run is split into legs, and each is held to a threshold (#345).

One job mutating all of `solve/` and `emit/` stopped finishing: three weekly runs were
cancelled at the 120-minute limit. `scripts/mutation.py` lists the legs; the workflow builds
its matrix from that list, runs each leg from nothing, and fails a leg whose score falls
below its threshold. `docs/maintainer/testing.md` gives the same scores and thresholds.
"""

import fnmatch
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any, ClassVar

import pytest
from mutmut.mutation.file_mutation import mutate_file_contents

from tests import under_mutmut
from tests.under_mutmut import reads_the_source

ROOT = Path(__file__).resolve().parents[1]
TESTING = ROOT / "docs" / "maintainer" / "testing.md"


@pytest.fixture(scope="module")
def mutation() -> ModuleType:
    """Import `scripts/mutation.py`, which is a script rather than a package module."""
    path = ROOT / "scripts" / "mutation.py"
    spec = importlib.util.spec_from_file_location("mutation_legs", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["mutation_legs"] = module
    spec.loader.exec_module(module)
    return module


def _only_mutate() -> list[str]:
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    return config["tool"]["mutmut"]["only_mutate"]


def _sources() -> list[str]:
    return sorted(path.relative_to(ROOT).as_posix() for path in (ROOT / "src").rglob("*.py"))


def _matching(patterns: list[str] | tuple[str, ...]) -> set[str]:
    files = [pattern.partition("::")[0] for pattern in patterns]
    return {path for path in _sources() if any(fnmatch.fnmatch(path, p) for p in files)}


def _mutants(source: str) -> set[str]:
    """The names mutmut gives the mutants of this source: `x_f…` and `xǁClassǁmethod…`."""
    return set(mutate_file_contents("src/scenet/solve/text.py", source).mutant_names)


def _parts(mutation: ModuleType) -> dict[str, list[str]]:
    """Each file split between legs, and the part each of its legs takes, in their order."""
    found: dict[str, list[str]] = {}
    for leg in mutation.LEGS:
        for path in leg.paths:
            file, split, part = path.partition("::")
            if split:
                found.setdefault(file, []).append(part)
    return found


#: A file holding everything that could tell one definition from the next wrongly.
_DEFINITIONS = """\
from dataclasses import dataclass

LIMIT = 3


def plain(a: int) -> int:
    return a + 1


def spread(
    a: dict[str, int] = {"k": 1},
    b: int = 2,
) -> list[int]:  # noqa: B006 -- a comment already on the header
    return [a["k"] + b]


def one_line(a: int) -> int: return a * 2


class Base:
    def method(self, a: int) -> int:
        return a - 1


@dataclass(frozen=True)
class Kept(Base):  # noqa: D101
    size: int = 0

    def other(self) -> int:
        return self.size * 3


def last(a: int) -> int:
    return a - LIMIT
"""

#: Three parts that make up `_DEFINITIONS`.
_THREE = ("..spread", "spread..Kept", "Kept..")


class TestTheLegs:
    @reads_the_source  # each leg's job narrows `only_mutate` to the leg before it runs
    def test_every_mutated_file_is_in_exactly_one_leg(self, mutation: ModuleType):
        """A new file under a mutated directory is mutated by the pull request's clean run
        at once, and fails this until it is given a leg, so no file goes unmutated weekly.
        A file split between legs is in one for each of its parts."""
        mutated = _matching(_only_mutate())
        seen: dict[str, list[str]] = {}
        for leg in mutation.LEGS:
            for pattern in leg.paths:
                split = "::" in pattern
                for path in _matching([pattern]):
                    assert split or path not in seen, f"{path} is in {seen[path]} and {leg.name}"
                    assert not split or "" not in seen.get(path, []), f"{path}: whole and split"
                    seen.setdefault(path, []).append(pattern.partition("::")[2])
        assert set(seen) == mutated

    def test_every_path_of_a_leg_names_a_file(self, mutation: ModuleType):
        for leg in mutation.LEGS:
            for path in leg.paths:
                assert (ROOT / path.partition("::")[0]).is_file(), f"{leg.name}: {path}"

    def test_each_part_of_a_split_file_starts_where_the_one_before_ends(self, mutation: ModuleType):
        """So the legs of a file, listed in the order of the file, leave no definition out and
        take none twice."""
        split = _parts(mutation)
        assert split
        for file, parts in split.items():
            assert len(parts) > 1, file
            ends = [part.partition("..") for part in parts]
            assert all(dots == ".." for _, dots, _ in ends), file
            assert [first for first, _, _ in ends] == ["", *(after for _, _, after in ends[:-1])], (
                file
            )
            assert ends[-1][2] == "", file

    @pytest.mark.parametrize(
        "module",
        [
            "src/scenet/frontends/*",
            "src/scenet/core*.py",
            "src/scenet/ir.py",
            "src/scenet/diagnostics.py",
        ],
    )
    def test_the_modules_past_solve_and_emit_are_mutated_in_legs_of_their_own(
        self, mutation: ModuleType, module: str
    ):
        """The issue's four, each apart from the solver, the emitters and one another."""
        files = _matching([module])
        assert files
        holding = [leg for leg in mutation.LEGS if _matching(leg.paths) & files]
        assert holding
        for leg in holding:
            assert _matching(leg.paths) <= files, leg.name

    @pytest.mark.parametrize(("name", "legs"), [("balloons", 6), ("text", 4)])
    def test_the_balloons_and_the_text_are_split_into_legs_of_their_own(
        self, mutation: ModuleType, name: str, legs: int
    ):
        """With the staging modules beside it, `solve/text` ran out of time (#485), and
        each of these two files alone ran out of it again (#579).

        Every function of the solver runs under most of the suite, the golden outputs
        above all, so each mutant costs minutes. Each file is split between legs that
        mutate nothing else.
        """
        parts = [leg for leg in mutation.LEGS if leg.name.startswith(f"solve/{name}")]
        assert [leg.name for leg in parts] == [f"solve/{name} {n}" for n in range(1, legs + 1)]
        for leg in parts:
            (path,) = leg.paths
            assert path.startswith(f"src/scenet/solve/{name}.py::"), leg.name

    def test_the_staging_is_a_leg_of_its_own(self, mutation: ModuleType):
        """The camera, the cast and the staging came out of the text's leg (#485)."""
        (staging,) = [leg for leg in mutation.LEGS if leg.name == "solve/staging"]
        assert _matching(staging.paths) == {
            f"src/scenet/solve/{name}.py"
            for name in ("__init__", "camera", "choice", "figures", "speakers", "staging")
        }

    @pytest.mark.parametrize(
        "module",
        [
            "schema.py",
            "safe_yaml.py",
            "images.py",
            "paths.py",
            "lettering.py",
            "assets/contract.py",
            "assets/artwork.py",
        ],
    )
    @reads_the_source  # a leg's job narrows `only_mutate` to the leg before it runs
    def test_no_module_is_left_without_a_leg(self, mutation: ModuleType, module: str):
        """The modules that were mutated by no leg (#518), each now in one."""
        path = f"src/scenet/{module}"
        assert path in _matching(_only_mutate())
        assert [leg.name for leg in mutation.LEGS if path in _matching(leg.paths)]

    def test_names_and_artifact_keys_are_unique(self, mutation: ModuleType):
        names = [leg.name for leg in mutation.LEGS]
        keys = [leg.key for leg in mutation.LEGS]
        assert len(set(names)) == len(names)
        assert len(set(keys)) == len(keys)
        assert all(re.fullmatch(r"[a-z0-9-]+", key) for key in keys)

    def test_every_threshold_is_a_whole_percent_at_or_under_its_score(self, mutation: ModuleType):
        for leg in mutation.LEGS:
            assert leg.threshold == int(leg.threshold), leg.name
            assert 0 < leg.threshold <= leg.score, leg.name


#: What `also_copy` leaves out: mutmut copies `src/`, `tests/` and `uv.lock` itself, and
#: `.claude/launch.json` is the editor's, which no test reads. The rest of `.claude/` is the
#: agents' own files, which the tests of the guard and of the skills read.
NOT_COPIED = {"src", "tests", "uv.lock", ".claude/launch.json"}


def _top(path: str) -> str:
    """The entry `also_copy` names for a tracked path: its first folder, two inside `.claude/`."""
    parts = path.split("/")
    return "/".join(parts[:2] if parts[0] == ".claude" else parts[:1])


def test_the_mutants_tree_holds_everything_at_the_top_of_the_repository():
    """mutmut's clean run runs the suite in `mutants/`, which holds `also_copy` and no more.

    `tests/test_contributor_docs.py` reads `CHANGELOG.md`, which was not copied, so the
    clean run failed before a single mutant was tried.
    """
    git = shutil.which("git")
    if git is None or not (ROOT / ".git").exists():
        pytest.skip("not a git checkout")
    listed = subprocess.run(  # noqa: S603 -- git, found on PATH, with literal arguments
        [git, "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout
    tracked = {_top(line) for line in listed.splitlines() if line}
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    copied = {entry.rstrip("/") for entry in config["tool"]["mutmut"]["also_copy"]}
    assert tracked - NOT_COPIED == copied


#: Two sessions of pytest in one process, as mutmut runs them: it writes each test's id
#: down in one and runs the test by that id in a later one.
_TWO_SESSIONS = """
import json
import sys

import pytest


class Ids:
    def __init__(self):
        self.ids = []

    def pytest_collection_modifyitems(self, items):
        self.ids = [item.nodeid for item in items]


sessions = []
for _ in range(2):
    ids = Ids()
    pytest.main(
        ["--collect-only", "-qq", "-o", "addopts=", "-p", "no:randomly", "-p", "no:cacheprovider",
         "tests"],
        plugins=[ids],
    )
    sessions.append(ids.ids)
with open(sys.argv[1], "w", encoding="utf-8") as out:
    json.dump(sessions, out)
"""


@pytest.mark.skipif(
    under_mutmut.UNDER_MUTMUT, reason="it collects the suite, which the normal run checks"
)
def test_every_test_keeps_its_id_in_a_second_session_in_the_same_process(tmp_path: Path):
    r"""mutmut finds a test by the id an earlier session of pytest gave it (#535).

    pytest keeps the ids a `parametrize` with `ids=` resolves on the mark, already escaped,
    and a second session in the same process escapes them again: `'2.0\\n'` became
    `'2.0\\\\n'`. The id mutmut held then matched no test, pytest exited 4, and every
    mutant that test reached was suspicious rather than killed: 227 of 582 in `compose`.
    An id given by hand is plain ASCII with no backslash, so there is nothing to escape.
    """
    found = tmp_path / "ids.json"
    subprocess.run(  # noqa: S603 -- this interpreter, running a literal script
        [sys.executable, "-c", _TWO_SESSIONS, str(found)],
        cwd=ROOT,
        capture_output=True,
        check=True,
    )
    first, second = json.loads(found.read_text(encoding="utf-8"))
    assert first
    assert [nodeid for nodeid in first if nodeid not in set(second)] == []


class TestTheMatrix:
    def test_a_scheduled_run_has_every_leg(self, mutation: ModuleType):
        matrix = json.loads(mutation.matrix())
        assert [leg["name"] for leg in matrix["include"]] == [leg.name for leg in mutation.LEGS]
        first = matrix["include"][0]
        leg = mutation.LEGS[0]
        assert first == {
            "name": leg.name,
            "key": leg.key,
            "paths": " ".join(leg.paths),
            "threshold": f"{leg.threshold:g}",
        }

    def test_named_legs_alone(self, mutation: ModuleType):
        wanted = [mutation.LEGS[-1].name, mutation.LEGS[0].name]
        matrix = json.loads(mutation.matrix(legs=",".join(wanted)))
        assert [leg["name"] for leg in matrix["include"]] == [
            mutation.LEGS[0].name,
            mutation.LEGS[-1].name,
        ]

    def test_an_unknown_leg_is_refused(self, mutation: ModuleType):
        with pytest.raises(SystemExit, match="no leg named 'nowhere'"):
            mutation.matrix(legs="nowhere")

    def test_a_path_is_one_leg_with_no_threshold(self, mutation: ModuleType):
        """A run on one file is a probe during triage, not a score to hold."""
        matrix = json.loads(mutation.matrix(path="src/scenet/solve/camera.py"))
        (leg,) = matrix["include"]
        assert leg["paths"] == "src/scenet/solve/camera.py"
        assert leg["threshold"] == ""
        assert re.fullmatch(r"path-[0-9a-f]{12}", leg["key"])

    def test_two_paths_do_not_share_an_artifact(self, mutation: ModuleType):
        one = json.loads(mutation.matrix(path="src/scenet/solve/camera.py"))
        two = json.loads(mutation.matrix(path="src/scenet/solve/text.py"))
        assert one["include"][0]["key"] != two["include"][0]["key"]


class TestNarrowing:
    def test_only_mutate_becomes_the_leg_s_paths(self, mutation: ModuleType):
        text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        narrowed = mutation.narrowed(text, ["src/scenet/core.py", "src/scenet/ir.py"])
        config = tomllib.loads(narrowed)["tool"]["mutmut"]
        assert config["only_mutate"] == ["src/scenet/core.py", "src/scenet/ir.py"]
        assert narrowed.replace(
            'only_mutate = ["src/scenet/core.py", "src/scenet/ir.py"]', ""
        ) == mutation.ONLY_MUTATE.sub("", text, count=1)

    def test_a_quote_cannot_escape_the_list(self, mutation: ModuleType):
        text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        narrowed = mutation.narrowed(text, ['src/scenet/core.py"]\nx = ["'])
        assert tomllib.loads(narrowed)["tool"]["mutmut"]["only_mutate"] == [
            "src/scenet/core.py]\nx = ["
        ]

    def test_a_file_with_no_only_mutate_is_refused(self, mutation: ModuleType):
        with pytest.raises(SystemExit, match="only_mutate"):
            mutation.narrowed("[tool.mutmut]\n", ["src/scenet/core.py"])

    def test_a_part_of_a_file_is_mutated_by_marking_the_rest(
        self, mutation: ModuleType, tmp_path: Path
    ):
        (tmp_path / "pyproject.toml").write_text(
            '[tool.mutmut]\nonly_mutate = ["src/*"]\n', encoding="utf-8"
        )
        (tmp_path / "some.py").write_text(_DEFINITIONS, encoding="utf-8")
        mutation.narrow(tmp_path, ["some.py::spread..Kept"])
        config = tomllib.loads((tmp_path / "pyproject.toml").read_text(encoding="utf-8"))
        assert config["tool"]["mutmut"]["only_mutate"] == ["some.py"]
        marked = (tmp_path / "some.py").read_text(encoding="utf-8")
        assert marked == mutation.left_to(_DEFINITIONS, "spread..Kept")

    def test_every_part_together_is_the_whole_file(self, mutation: ModuleType, tmp_path: Path):
        (tmp_path / "pyproject.toml").write_text(
            '[tool.mutmut]\nonly_mutate = ["src/*"]\n', encoding="utf-8"
        )
        (tmp_path / "some.py").write_text(_DEFINITIONS, encoding="utf-8")
        mutation.narrow(tmp_path, [f"some.py::{part}" for part in _THREE])
        config = tomllib.loads((tmp_path / "pyproject.toml").read_text(encoding="utf-8"))
        assert config["tool"]["mutmut"]["only_mutate"] == ["some.py"]
        assert (tmp_path / "some.py").read_text(encoding="utf-8") == _DEFINITIONS

    @pytest.mark.parametrize("again", ["some.py", "some.py::..spread", "*.py"])
    def test_a_source_still_marked_from_a_part_is_refused(
        self, mutation: ModuleType, tmp_path: Path, again: str
    ):
        """It would be mutated in part with every mutant tried, so no gate would see it."""
        before = '[tool.mutmut]\nonly_mutate = ["src/*"]\n'
        (tmp_path / "pyproject.toml").write_text(before, encoding="utf-8")
        marked = mutation.left_to(_DEFINITIONS, "spread..Kept")
        (tmp_path / "some.py").write_text(marked, encoding="utf-8")
        with pytest.raises(SystemExit, match=r"some\.py still has the marks .* restore it"):
            mutation.narrow(tmp_path, [again])
        assert (tmp_path / "pyproject.toml").read_text(encoding="utf-8") == before
        assert (tmp_path / "some.py").read_text(encoding="utf-8") == marked

    @pytest.mark.parametrize(
        ("part", "why"),
        [
            ("spread", "first..after"),
            ("nowhere..", "no top-level definition 'nowhere'"),
            ("..LIMIT", "no top-level definition 'LIMIT'"),
            ("Kept..spread", "holds no definition"),
        ],
    )
    def test_a_part_that_names_nothing_is_refused(self, mutation: ModuleType, part: str, why: str):
        """A definition renamed or moved in a split file fails the job, not the count."""
        with pytest.raises(SystemExit, match=why):
            mutation.left_to(_DEFINITIONS, part)


class TestAFileSplitByDefinition:
    """A leg may take part of a file: the top-level definitions from one up to another."""

    def test_the_parts_hold_every_mutant_once(self, mutation: ModuleType):
        whole = _mutants(_DEFINITIONS)
        parts = [_mutants(mutation.left_to(_DEFINITIONS, part)) for part in _THREE]
        assert all(parts)
        assert sum(map(len, parts)) == len(whole)
        assert set().union(*parts) == whole

    @reads_the_source  # mutmut has rewritten the file it would split
    def test_every_split_file_s_mutants_are_in_one_leg(self, mutation: ModuleType):
        """mutmut's own count: what its legs try is what the whole file holds, each once."""
        for file, parts in _parts(mutation).items():
            source = (ROOT / file).read_text(encoding="utf-8")
            whole = _mutants(source)
            found = [_mutants(mutation.left_to(source, part)) for part in parts]
            assert all(found), file
            assert sum(map(len, found)) == len(whole), file
            assert set().union(*found) == whole, file


def _stats(**changes: int) -> dict[str, Any]:
    stats = {
        "killed": 90,
        "survived": 8,
        "total": 100,
        "no_tests": 0,
        "skipped": 0,
        "suspicious": 0,
        "timeout": 2,
        "check_was_interrupted_by_user": 0,
        "segfault": 0,
    }
    stats.update(changes)
    return stats


class TestTheScore:
    def test_a_timeout_is_a_kill(self, mutation: ModuleType):
        assert mutation.Score.of(_stats()).percent == pytest.approx(92.0)

    def test_a_skipped_mutant_is_not_counted(self, mutation: ModuleType):
        score = mutation.Score.of(_stats(total=110, skipped=10))
        assert score.percent == pytest.approx(92.0)

    def test_a_mutant_no_test_reaches_is_not_a_kill(self, mutation: ModuleType):
        score = mutation.Score.of(_stats(killed=88, no_tests=2))
        assert score.percent == pytest.approx(90.0)

    def test_untried_mutants_are_counted(self, mutation: ModuleType):
        """`total` holds every mutant, tried or not, and nothing else says how many were
        left: the lesson of runs that looked clean because they stopped early."""
        score = mutation.Score.of(_stats(total=130))
        assert score.untried == 30
        assert mutation.Score.of(_stats()).untried == 0

    def test_the_summary_says_the_score_and_what_is_left(self, mutation: ModuleType):
        summary = mutation.Score.of(_stats(total=130)).markdown()
        assert "**70.8%** killed: 92 of 130 mutants" in summary
        assert "8 survived" in summary
        assert "30 never tried" in summary


class TestTheGate:
    def test_a_score_at_its_threshold_passes(self, mutation: ModuleType):
        assert mutation.failures(mutation.Score.of(_stats()), threshold="92") == []

    def test_a_score_below_its_threshold_fails(self, mutation: ModuleType):
        (failure,) = mutation.failures(mutation.Score.of(_stats()), threshold="93")
        assert "92.0% is below the threshold of 93%" in failure

    def test_a_run_that_left_mutants_untried_fails(self, mutation: ModuleType):
        (failure,) = mutation.failures(mutation.Score.of(_stats(total=101)), threshold="")
        assert "1 of 101 mutants were never tried" in failure

    def test_no_threshold_holds_only_the_finish(self, mutation: ModuleType):
        score = mutation.Score.of(_stats(killed=10, survived=88))
        assert score.untried == 0
        assert mutation.failures(score, threshold="") == []

    def test_no_stats_at_all_fails(self, mutation: ModuleType, tmp_path: Path):
        assert mutation.gate(tmp_path / "missing.json", threshold="90") == 1

    def test_the_gate_reads_the_file(self, mutation: ModuleType, tmp_path: Path):
        stats = tmp_path / "stats.json"
        stats.write_text(json.dumps(_stats()), encoding="utf-8", newline="\n")
        assert mutation.gate(stats, threshold="92") == 0
        assert mutation.gate(stats, threshold="95") == 1


class TestTheCleanRun:
    """The pull request's job runs mutmut up to its forced-fail test and stops there."""

    def test_it_stops_after_the_forced_fail_test(self, mutation: ModuleType):
        calls: list[str] = []

        class Main:
            def run_forced_fail_test(self, runner: object) -> None:
                calls.append(f"forced fail on {runner}")

            def _run(self, names: tuple[str, ...], max_children: int) -> None:
                calls.append(f"clean run, {max_children} children")
                self.run_forced_fail_test("the runner")
                calls.append("a mutant")

        def check(runner: object) -> int:
            calls.append(f"second worker on {runner}")
            return 0

        with pytest.raises(SystemExit) as stopped:
            mutation.clean_run(Main(), max_children=4, check=check)
        assert stopped.value.code == 0
        assert calls == [
            "clean run, 4 children",
            "forced fail on the runner",
            "second worker on the runner",
        ]

    def test_it_fails_when_the_check_does(self, mutation: ModuleType):
        class Main:
            def run_forced_fail_test(self, runner: object) -> None:
                pass

            def _run(self, names: tuple[str, ...], max_children: int) -> None:
                self.run_forced_fail_test("the runner")

        def refuses(_runner: object) -> int:
            return 1

        with pytest.raises(SystemExit) as stopped:
            mutation.clean_run(Main(), max_children=4, check=refuses)
        assert stopped.value.code == 1

    def test_a_mutmut_that_never_reaches_the_forced_fail_test_fails(self, mutation: ModuleType):
        class Main:
            def run_forced_fail_test(self, runner: object) -> None:
                pass

            def _run(self, names: tuple[str, ...], max_children: int) -> None:
                pass

        assert mutation.clean_run(Main(), max_children=4) == 1

    def test_mutmut_still_has_what_it_stops_at(self, mutation: ModuleType):
        """`_run` is mutmut's own, so a new mutmut that renamed it fails here first."""
        if sys.platform == "win32":
            pytest.skip("mutmut exits on import on Windows: it needs fork()")
        mutmut_main = pytest.importorskip("mutmut.__main__")
        assert callable(mutmut_main.run_forced_fail_test)
        assert callable(mutmut_main._run)  # pyright: ignore[reportPrivateUsage]


class _Workers:
    """A stand-in for mutmut's runner: what it was asked, and the codes its workers end in."""

    debug = False

    def __init__(self, *codes: int):
        self.codes = list(codes)
        self.asked: list[object] = []

    def startup(self) -> None:
        self.asked.append("startup")

    def submit(self, mutant: str, tests: list[str], cpu_seconds: int, estimated: float) -> None:
        self.asked.append((mutant, tests))

    def wait_for_result(self) -> SimpleNamespace:
        return SimpleNamespace(exit_code=self.codes.pop(0))

    def shutdown(self) -> None:
        self.asked.append("shutdown")


#: mutmut's own stats run, config and fork runner, on a tree of one test.
_WITH_MUTMUT_ITSELF = """
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import mutation
from mutmut.runners.harness import PytestRunner
from mutmut.workers.isolation import ForkRunner

mutation.ROOT = Path.cwd()
runner = PytestRunner()
assert runner.run_stats(tests=[]) == 0
sys.exit(10 + mutation.check_a_second_worker(ForkRunner(max_workers=1, test_runner=runner)))
"""

#: A test of that tree: it passes unless the process holds mutmut's thread.
_ALONE = """
import gc
import threading


def test_alone():
    held = [t for t in gc.get_objects() if isinstance(t, threading.Thread)]
    assert not [t for t in held if "mutmut" in t.name]
"""

#: The same, without looking.
_AT_EASE = """
import gc


def test_at_ease():
    gc.collect()
"""


class TestTheSecondWorker:
    """mutmut's parent holds a thread once it has forked a worker, so every later one does."""

    DURATIONS: ClassVar[dict[str, float]] = {"slow": 2.0, "quick": 0.1}

    def test_the_suite_runs_after_a_worker_that_only_starts_the_thread(self, mutation: ModuleType):
        workers = _Workers(0, 0)
        assert mutation.second_worker(workers, self.DURATIONS) == 0
        assert workers.asked == [
            "startup",
            ("", ["quick"]),
            ("", ["quick", "slow"]),
            "shutdown",
        ]
        assert workers.debug, "a failure has to say which test it was"

    @pytest.mark.parametrize("codes", [(1,), (0, 1)], ids=["the first", "the second"])
    def test_a_worker_that_fails_is_reported(
        self, mutation: ModuleType, codes: tuple[int, ...], capsys: pytest.CaptureFixture[str]
    ):
        workers = _Workers(*codes)
        assert mutation.second_worker(workers, self.DURATIONS) == 1
        assert workers.asked[-1] == "shutdown"
        assert "::error::A test fails in a worker" in capsys.readouterr().err

    def test_a_child_left_behind_is_not_taken_for_a_worker(self, mutation: ModuleType):
        """mutmut waits for any child, and looks up the pid it got among its workers."""

        class Stray(_Workers):
            strays = 2

            def wait_for_result(self) -> SimpleNamespace:
                if self.strays:
                    self.strays -= 1
                    raise KeyError(4242)
                return super().wait_for_result()

        workers = Stray(0, 1)
        assert mutation.second_worker(workers, self.DURATIONS) == 1
        assert workers.strays == 0

    def test_watchers_of_which_no_test_is_recorded_fail(
        self, mutation: ModuleType, capsys: pytest.CaptureFixture[str]
    ):
        """Or a mutmut that named its tests another way would leave nothing to run."""
        workers = _Workers()
        assert mutation.second_worker(workers, None) == 1
        assert workers.asked == []
        assert "::error::" in capsys.readouterr().err

    @pytest.mark.parametrize(
        ("selection", "recorded", "expected"),
        [
            (["tests/"], "tests/test_a.py::test_one", {"tests/test_a.py::test_one": 1.0}),
            (["tests/test_a.py"], "tests/test_a.py::T::t", {"tests/test_a.py::T::t": 1.0}),
            (["tests/test_b.py"], "tests/test_b.py::test_two", {}),
            (["tests/"], "mutants/tests/test_a.py::test_one", None),
            (["tests/test_a.py"], "tests/test_b.py::test_two", None),
        ],
        ids=["all", "in the shard", "no watcher in the shard", "other ids", "no watcher ran"],
    )
    def test_the_recorded_tests_of_the_shard_s_watchers(
        self,
        mutation: ModuleType,
        tmp_path: Path,
        selection: list[str],
        recorded: str,
        expected: dict[str, float] | None,
    ):
        (tmp_path / "tests").mkdir()
        (tmp_path / "tests" / "test_a.py").write_text("import gc\ngc.collect()\n", "utf-8")
        (tmp_path / "tests" / "test_b.py").write_text("x = 1\n", encoding="utf-8")
        assert mutation.watched({recorded: 1.0}, selection, tmp_path) == expected

    @pytest.mark.parametrize(
        ("source", "code"), [(_ALONE, 11), (_AT_EASE, 10)], ids=["fails", "passes"]
    )
    def test_with_mutmut_s_own_ids_and_runner(self, tmp_path: Path, source: str, code: int):
        if sys.platform == "win32":
            pytest.skip("mutmut exits on import on Windows: it needs fork()")
        pytest.importorskip("mutmut")
        for tree in (tmp_path, tmp_path / "mutants"):
            (tree / "tests").mkdir(parents=True)
            (tree / "tests" / "test_a.py").write_text(source, encoding="utf-8")
        (tmp_path / "pyproject.toml").write_text(
            '[tool.mutmut]\nsource_paths = ["tests"]\n'
            'pytest_add_cli_args_test_selection = ["tests/"]\n',
            encoding="utf-8",
        )
        done = subprocess.run(  # noqa: S603 -- this interpreter, on the script above
            [sys.executable, "-c", _WITH_MUTMUT_ITSELF, str(ROOT / "scripts")],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            timeout=300,
            check=False,
        )
        assert done.returncode == code, done.stdout + done.stderr
        assert "Running 1 tests" in done.stdout

    def test_with_no_test_to_run_no_worker_is_started(
        self, mutation: ModuleType, capsys: pytest.CaptureFixture[str]
    ):
        """mutmut runs the whole suite for an empty list of tests."""
        workers = _Workers()
        assert mutation.second_worker(workers, {}) == 0
        assert workers.asked == []
        assert "no second worker" in capsys.readouterr().out


class TestWhatLooksAtTheProcess:
    """The second worker runs only these: every test twice would pass the job's time limit."""

    @pytest.mark.parametrize(
        "call",
        [
            "gc.get_objects()",
            "gc.get_referrers(x)",
            "gc.collect()",
            "threading.enumerate()",
            "threading.active_count()",
            "multiprocessing.active_children()",
            "tracemalloc.start()",
            "sys.getrefcount(x)",
            "resource.getrusage(resource.RUSAGE_SELF)",
            'Path("/proc/self/status")',
            'os.listdir("/dev/fd")',
        ],
    )
    def test_a_file_is_found_by_what_it_calls(
        self, mutation: ModuleType, tmp_path: Path, call: str
    ):
        (tmp_path / "tests").mkdir()
        (tmp_path / "tests" / "test_a.py").write_text(f"x = {call}\n", encoding="utf-8")
        (tmp_path / "tests" / "test_b.py").write_text("x = 1\n", encoding="utf-8")
        assert mutation.process_watchers(tmp_path) == {"tests/test_a.py"}

    @pytest.mark.parametrize(
        "source",
        [
            "from gc import get_objects\n",
            "from threading import enumerate as running\n",
            "from resource import getrusage\n",
            "from tracemalloc import take_snapshot\n",
            "import gc as collector\ncollector.get_objects()\n",
            "import threading as t\nx = t.active_count\n",
        ],
    )
    def test_a_call_is_found_under_the_name_an_import_gives_it(
        self, mutation: ModuleType, tmp_path: Path, source: str
    ):
        (tmp_path / "tests").mkdir()
        (tmp_path / "tests" / "test_a.py").write_text(source, encoding="utf-8")
        assert mutation.process_watchers(tmp_path) == {"tests/test_a.py"}

    @pytest.mark.parametrize(
        "source",
        [
            "from gc import disable\n",
            "from threading import Thread\n",
            "import gc as collector\ncollector.disable()\n",
            "from .gc import get_objects\n",
        ],
    )
    def test_another_name_of_those_modules_is_not(
        self, mutation: ModuleType, tmp_path: Path, source: str
    ):
        (tmp_path / "tests").mkdir()
        (tmp_path / "tests" / "test_a.py").write_text(source, encoding="utf-8")
        assert mutation.process_watchers(tmp_path) == set()

    def test_a_helper_is_found_however_it_is_imported(self, mutation: ModuleType, tmp_path: Path):
        sources = {
            "test_looks.py": "import gc\ngc.collect()\n",
            "test_borrows.py": "from tests.test_looks import x\n",
            "helpers.py": "import gc\ngc.collect()\n",
            "test_dot_module.py": "from .helpers import x\n",
            "test_dot_name.py": "from . import helpers\n",
            "under/near.py": "from ..helpers import x\n",
            "under/test_up.py": "from .near import x\n",
            "test_neither.py": "from .other import x\n",
        }
        (tmp_path / "tests" / "under").mkdir(parents=True)
        for name, source in sources.items():
            (tmp_path / "tests" / name).write_text(source, encoding="utf-8")
        assert mutation.process_watchers(tmp_path) == {
            "tests/test_looks.py",
            "tests/test_borrows.py",
            "tests/test_dot_module.py",
            "tests/test_dot_name.py",
            "tests/under/test_up.py",
        }

    def test_a_file_that_imports_a_helper_that_looks_is_found(
        self, mutation: ModuleType, tmp_path: Path
    ):
        sources = {
            "helpers.py": "import threading\nrunning = threading.enumerate\nrunning()\n"
            "x = threading.enumerate()\n",
            "between.py": "from tests import helpers\n",
            "test_named.py": "from tests.helpers import x\n",
            "test_module.py": "from tests import (\n    helpers,\n)\n",
            "test_through.py": "import tests.between\n",
            "test_neither.py": "from tests import other\n",
        }
        (tmp_path / "tests" / "under").mkdir(parents=True)
        for name, source in sources.items():
            (tmp_path / "tests" / name).write_text(source, encoding="utf-8")
        (tmp_path / "tests" / "under" / "test_deeper.py").write_text(
            "from tests.helpers import x\n", encoding="utf-8"
        )
        assert mutation.process_watchers(tmp_path) == {
            "tests/test_named.py",
            "tests/test_module.py",
            "tests/test_through.py",
            "tests/under/test_deeper.py",
        }

    @reads_the_source
    def test_the_tree_s_own_are_found(self, mutation: ModuleType):
        found = mutation.process_watchers(ROOT)
        assert {"tests/test_mcp_folders.py", "tests/test_leaks.py"} <= found
        assert "tests/test_choice.py" not in found

    @reads_the_source
    def test_no_conftest_looks(self, mutation: ModuleType):
        """Its fixtures reach tests that neither call nor import it, which nothing finds."""
        conftests = [ROOT / "conftest.py", *(ROOT / "tests").rglob("conftest.py")]
        assert [p for p in conftests if p.exists() and mutation.looks(p.read_text("utf-8"))] == []

    def test_only_their_tests_are_run_again(self, mutation: ModuleType):
        durations = {"tests/test_a.py::test_one[x::y]": 1.0, "tests/test_b.py::test_two": 2.0}
        assert mutation.watching(durations, {"tests/test_a.py"}) == {
            "tests/test_a.py::test_one[x::y]": 1.0
        }


def _files_cell(path: str) -> str:
    """A leg's path as the table's Files column writes it."""
    file, _, part = path.removeprefix("src/scenet/").partition("::")
    first, _, after = part.partition("..")
    cell = f"`{file}`"
    if first:
        cell += f", from `{first}`"
    if after:
        cell += f" up to `{after}`" if first else f", up to `{after}`"
    return cell


class TestTheDocument:
    """`docs/maintainer/testing.md` gives each leg's score and threshold, as the script has
    them, and the run they were measured on."""

    @pytest.fixture(scope="class")
    @classmethod
    def rows(cls) -> dict[str, list[str]]:
        text = TESTING.read_text(encoding="utf-8")
        table = text.split("### Scores and thresholds", 1)[1].split("\n\n", 2)[1]
        found: dict[str, list[str]] = {}
        for line in table.splitlines()[2:]:
            cells = [cell.strip() for cell in line.strip("|").split("|")]
            found[cells[0].strip("`")] = cells
        return found

    def test_every_leg_has_a_row(self, mutation: ModuleType, rows: dict[str, list[str]]):
        assert list(rows) == [leg.name for leg in mutation.LEGS]

    def test_each_row_gives_its_leg_s_score_and_threshold(
        self, mutation: ModuleType, rows: dict[str, list[str]]
    ):
        for leg in mutation.LEGS:
            _, files, mutants, survivors, score, threshold, run = rows[leg.name]
            assert files == ", ".join(_files_cell(path) for path in leg.paths)
            assert int(mutants.replace(",", "")) == leg.mutants, leg.name
            assert int(survivors) == leg.survivors, leg.name
            assert score == f"{leg.score:.1f}%", leg.name
            assert threshold == f"{leg.threshold:g}%", leg.name
            assert (
                run == f"[`{leg.run}`](https://github.com/creatoan/scenet/actions/runs/{leg.run})"
            )


class TestTheStatsStayInThisProcess:
    """A child of mutmut's stats run imports the mutants with nothing to record into."""

    def test_the_stats_run_s_variable_is_dropped(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setenv("MUTANT_UNDER_TEST", "stats")
        under_mutmut.keep_the_stats_in_this_process()
        assert "MUTANT_UNDER_TEST" not in os.environ

    @pytest.mark.parametrize("value", ["", "fail", "scenet.ir.x_tag_by__mutmut_3"])
    def test_any_other_run_keeps_it(self, monkeypatch: pytest.MonkeyPatch, value: str):
        """A child of a mutant's run runs the mutant, and one of the forced-fail run fails."""
        monkeypatch.setenv("MUTANT_UNDER_TEST", value)
        under_mutmut.keep_the_stats_in_this_process()
        assert os.environ["MUTANT_UNDER_TEST"] == value

    def test_outside_mutmut_nothing_is_set(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.delenv("MUTANT_UNDER_TEST", raising=False)
        under_mutmut.keep_the_stats_in_this_process()
        assert "MUTANT_UNDER_TEST" not in os.environ


class TestTheCleanRunIsSharded:
    """The clean run is the suite three times over -- coverage, stats, clean -- each slower
    than a plain run, and the stats run three times slower with every function behind a
    trampoline. Run whole, it took 22 minutes. A pull request runs it as four shards of the
    test files, without the coverage pass, which decides only which lines get mutants."""

    def test_the_shards_split_the_test_files_between_them(self, mutation: ModuleType):
        files = mutation.test_files()
        shards = [mutation.shard(files, number, of=4) for number in range(1, 5)]
        assert all(shards)
        assert sorted(path for one in shards for path in one) == sorted(files)

    def test_every_test_file_is_found(self, mutation: ModuleType):
        files = mutation.test_files()
        assert "tests/test_mutation_legs.py" in files
        assert any(path.startswith("tests/properties/") for path in files)
        assert all(path.startswith("tests/") and path.endswith(".py") for path in files)
        assert len(files) == len(set(files))

    def test_the_shards_are_near_one_cost(self, mutation: ModuleType):
        """Or one comes near the job's time limit while the others finish in half of it."""
        files = mutation.test_files()
        costs = [
            sum(mutation.seconds_of(path) for path in mutation.shard(files, number, of=4))
            for number in range(1, 5)
        ]
        assert max(costs) < 1.05 * min(costs)

    def test_the_slowest_files_are_in_a_shard_each(self, mutation: ModuleType):
        timed = mutation.SECONDS_OF_SLOW_TESTS
        slowest = set(sorted(timed, key=timed.__getitem__)[-4:])
        files = mutation.test_files()
        shards = [mutation.shard(files, number, of=4) for number in range(1, 5)]
        assert [len(slowest & set(one)) for one in shards] == [1, 1, 1, 1]

    def test_every_timed_file_is_still_there(self, mutation: ModuleType):
        """A file renamed or removed would be weighed by its size again, and nobody told."""
        assert set(mutation.SECONDS_OF_SLOW_TESTS) - set(mutation.test_files()) == set()

    def test_a_file_the_table_does_not_know_is_weighed_by_its_size(
        self, mutation: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        """A new file, a renamed one, and a table whose files are all gone."""
        (tmp_path / "tests").mkdir()
        sizes = {"tests/test_big.py": 4000, "tests/test_new.py": 30, "tests/test_small.py": 20}
        for path, size in sizes.items():
            (tmp_path / path).write_bytes(b"#" * size)
        monkeypatch.setattr(mutation, "ROOT", tmp_path)
        assert mutation.seconds_of("tests/test_big.py") == 4000 * mutation.SECONDS_PER_BYTE
        shards = [mutation.shard(list(sizes), number, of=2) for number in (1, 2)]
        assert shards == [["tests/test_big.py"], ["tests/test_new.py", "tests/test_small.py"]]

    def test_a_timed_file_weighs_what_the_table_says(self, mutation: ModuleType):
        for path, seconds in mutation.SECONDS_OF_SLOW_TESTS.items():
            assert mutation.seconds_of(path) == seconds

    def test_a_shard_number_out_of_range_is_refused(self, mutation: ModuleType):
        with pytest.raises(SystemExit, match="shard 5 of 4"):
            mutation.shard(mutation.test_files(), 5, of=4)

    def test_the_configuration_runs_the_shard_s_files_without_coverage(self, mutation: ModuleType):
        text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        config = tomllib.loads(
            mutation.for_a_shard(text, ["tests/test_ir.py", "tests/test_page.py"])
        )
        mutmut = config["tool"]["mutmut"]
        assert mutmut["pytest_add_cli_args_test_selection"] == [
            "tests/test_ir.py",
            "tests/test_page.py",
        ]
        assert mutmut["mutate_only_covered_lines"] is False
        assert mutmut["only_mutate"] == _only_mutate()
