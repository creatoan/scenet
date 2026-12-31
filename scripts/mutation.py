"""The weekly mutation run's legs, and what `.github/workflows/mutation.yml` does with each.

One job mutating everything stopped finishing inside its time limit. The run is split
into the legs below instead. Each runs as its own job, from nothing, and fails when its
score falls below its threshold, or when it stops with mutants it never tried.
`docs/maintainer/testing.md` gives the same table, and a test holds the two together.

    python scripts/mutation.py matrix [--legs NAME,...] [--path GLOB]
    python scripts/mutation.py narrow PATH[::FIRST..AFTER]...
    python scripts/mutation.py report mutants/mutmut-cicd-stats.json
    python scripts/mutation.py gate mutants/mutmut-cicd-stats.json --threshold 90
    python scripts/mutation.py clean-run --shard 1/4 --max-children 4

`clean-run` is the pull request's check: `mutmut run` up to its forced-fail test, every
leg's files mutated, and no mutant after. A test that reads a generated file or the package's
source text breaks there and nowhere else (#139, #152, #193, #345). It then runs the tests
that look at the whole process (threads, the collector's objects, open files) once more, in a
worker forked after another, as mutmut runs every mutant but the first: a test that fails only
there counts each later mutant that reaches it as killed. Whole, the clean run took 22
minutes, so it runs as shards of the test files, each in a job of its own.
"""

import argparse
import ast
import hashlib
import io
import json
import re
import sys
import tokenize
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Protocol, cast

ROOT = Path(__file__).resolve().parent.parent
PYPROJECT = ROOT / "pyproject.toml"
TESTS = ROOT / "tests"
#: `[tool.mutmut]`'s list of what to mutate, over as many lines as it is written on.
ONLY_MUTATE = re.compile(r"^only_mutate = \[[^\]]*\]", re.MULTILINE)
#: The tests mutmut runs, and whether it mutates only the lines they cover.
TEST_SELECTION = re.compile(r"^pytest_add_cli_args_test_selection = \[[^\]]*\]", re.MULTILINE)
COVERED_LINES = re.compile(r"^mutate_only_covered_lines = \w+", re.MULTILINE)
#: What tells mutmut to pass over a function, or over every method of a class, on the last
#: line of its `def` or `class` header.
NO_MUTATE = "  # pragma: no mutate block"


@dataclass(frozen=True)
class Leg:
    """One job of the weekly run, and what its last full run measured.

    Attributes:
        name: What the job is called, and the row of the table in `testing.md`.
        paths: The files it mutates, as `only_mutate` patterns; `::first..after` after one
            leaves it the top-level definitions from `first` up to `after` (`left_to`).
        threshold: The lowest score that passes, in whole percent.
        score: The share of mutants killed when it was last measured, in percent.
        mutants: How many mutants that run tried.
        survivors: How many of them survived, each killed since or accepted in `testing.md`.
        run: The Actions run it was measured on, which survivors are numbered from.
    """

    name: str
    paths: tuple[str, ...]
    threshold: float
    score: float
    mutants: int
    survivors: int
    run: int

    @property
    def key(self) -> str:
        """The leg's name as its artifact is named: lower case, letters, digits and dashes."""
        return re.sub(r"[^a-z0-9]+", "-", self.name.lower()).strip("-")


def _in(directory: str, *names: str) -> tuple[str, ...]:
    return tuple(f"src/scenet/{directory}{name}" for name in names)


#: Every file `[tool.mutmut]` mutates, in exactly one leg each, or split between several,
#: sized to finish from nothing inside the job's 240 minutes on a four-core runner. Up to
#: 45 minutes go on syncing and on mutmut's coverage, stats and clean runs; then a mutant
#: takes from under a second to minutes, by how much of the suite reaches the function it
#: changed.
LEGS: tuple[Leg, ...] = (
    Leg(
        "solve/balloons 1",
        _in("solve/", "balloons.py::.._half_base"),
        97,
        98.3,
        481,
        8,
        52839534677,
    ),
    Leg(
        "solve/balloons 2",
        _in("solve/", "balloons.py::_half_base..route_tail"),
        98,
        98.9,
        539,
        6,
        52839534677,
    ),
    Leg(
        "solve/balloons 3",
        _in("solve/", "balloons.py::route_tail.._Laid"),
        97,
        97.8,
        500,
        11,
        52839534677,
    ),
    Leg(
        "solve/balloons 4",
        _in("solve/", "balloons.py::_Laid.._Look"),
        98,
        98.6,
        430,
        6,
        52839534677,
    ),
    Leg(
        "solve/balloons 5",
        _in("solve/", "balloons.py::_Look.._gap_between"),
        97,
        98.5,
        394,
        6,
        52839534677,
    ),
    Leg(
        "solve/balloons 6",
        _in("solve/", "balloons.py::_gap_between.."),
        98,
        98.6,
        591,
        8,
        52839534677,
    ),
    Leg("solve/backdrop", _in("solve/", "backdrop.py"), 99, 99.2, 1060, 8, 49476265604),
    Leg(
        "solve/text 1",
        _in("solve/", "text.py::..FontMetrics"),
        97,
        97.8,
        1325,
        29,
        52839534677,
    ),
    Leg(
        "solve/text 2",
        _in("solve/", "text.py::FontMetrics.._summed"),
        94,
        95.5,
        639,
        29,
        52839534677,
    ),
    Leg(
        "solve/text 3",
        _in("solve/", "text.py::_summed..layout_text"),
        95,
        96.5,
        254,
        9,
        52839534677,
    ),
    Leg(
        "solve/text 4",
        _in("solve/", "text.py::layout_text.."),
        97,
        97.6,
        209,
        5,
        52839534677,
    ),
    Leg(
        "solve/staging",
        _in(
            "solve/",
            "__init__.py",
            "camera.py",
            "choice.py",
            "figures.py",
            "speakers.py",
            "staging.py",
        ),
        97,
        97.5,
        448,
        11,
        44108642164,
    ),
    Leg(
        "solve/page",
        _in("solve/", "describe.py", "lines.py", "page.py", "sfx.py"),
        96,
        96.7,
        1414,
        46,
        43410981157,
    ),
    Leg("emit/pdf", _in("emit/", "pdf.py"), 97, 97.7, 1388, 32, 43410981157),
    Leg(
        "emit/pdf parts",
        _in("emit/", "pdf_fonts.py", "pdf_images.py"),
        95,
        97.0,
        1243,
        37,
        50622571920,
    ),
    Leg(
        "emit/svg", _in("emit/", "faces.py", "marks.py", "svg.py"), 98, 98.8, 1370, 16, 43410981157
    ),
    Leg(
        "emit/drawing",
        _in("emit/", "debug_svg.py", "geometry.py", "metadata.py", "page.py", "strip.py"),
        98,
        98.9,
        1093,
        12,
        43410981157,
    ),
    Leg(
        "emit/other",
        _in(
            "emit/",
            "__init__.py",
            "boxes.py",
            "cmyk.py",
            "conditioning.py",
            "depth.py",
            "export.py",
            "mask.py",
            "pose.py",
            "preview.py",
            "semantics.py",
            "turbulence.py",
        ),
        95,
        95.7,
        1006,
        43,
        43410981157,
    ),
    Leg("frontends/script", _in("frontends/", "script_front.py"), 97, 97.5, 2568, 63, 49129804051),
    Leg(
        "frontends/common",
        _in("frontends/", "__init__.py", "common.py", "registry.py"),
        99,
        99.4,
        1231,
        7,
        50900474308,
    ),
    Leg(
        "frontends/yaml",
        _in("frontends/", "positions.py", "yaml_front.py"),
        99,
        100.0,
        736,
        0,
        50900474308,
    ),
    Leg("core", _in("", "core.py", "core_geometry.py"), 96, 96.6, 911, 31, 47449621112),
    Leg("ir", _in("", "ir.py"), 98, 98.0, 812, 16, 45425131503),
    Leg("identifiers", _in("", "identifiers.py"), 100, 100.0, 46, 0, 44802722199),
    Leg("namespace", _in("", "namespace.py"), 100, 100.0, 96, 0, 44802728686),
    Leg("diagnostics", _in("", "diagnostics.py"), 96, 97.4, 3260, 86, 52771027231),
    Leg("compose", _in("", "compose.py"), 98, 98.8, 682, 8, 50905478683),
    Leg("limits", _in("", "limits.py"), 100, 100.0, 139, 0, 45907199603),
    Leg("safe_json", _in("", "safe_json.py"), 98, 98.3, 482, 8, 51483806587),
    Leg("schema", _in("", "schema.py"), 90, 90.4, 2002, 193, 46090729513),
    Leg("safe_yaml", _in("", "safe_yaml.py"), 89, 94.4, 1579, 88, 50900474308),
    Leg("images", _in("", "images.py"), 84, 84.0, 307, 49, 46086795695),
    Leg("paths", _in("", "lettering.py", "paths.py"), 99, 99.3, 1041, 7, 50922530633),
    Leg(
        "assets/contract",
        _in("assets/", "artwork.py", "contract.py"),
        88,
        88.7,
        326,
        37,
        46086795695,
    ),
)


# ---------------------------------------------------------------- the matrix


def _row(name: str, key: str, paths: tuple[str, ...], threshold: str) -> dict[str, str]:
    return {"name": name, "key": key, "paths": " ".join(paths), "threshold": threshold}


def matrix(legs: str = "", path: str = "") -> str:
    """The workflow's `strategy.matrix`, as JSON.

    Args:
        legs: Comma-separated leg names to run alone; every leg when empty.
        path: One `only_mutate` pattern to run instead of any leg, with no threshold:
            a probe during triage, not a score to hold.

    Returns:
        `{"include": [...]}`, one entry per job, each a name, an artifact key, the paths
        separated by spaces, and the threshold, empty when there is none.
    """
    if path:
        digest = hashlib.sha256(path.encode("utf-8")).hexdigest()[:12]
        rows = [_row(path, f"path-{digest}", (path,), "")]
    else:
        wanted = {name.strip() for name in legs.split(",") if name.strip()}
        unknown = sorted(wanted - {leg.name for leg in LEGS})
        if unknown:
            sys.exit(f"no leg named {unknown[0]!r}: the legs are in scripts/mutation.py")
        rows = [
            _row(leg.name, leg.key, leg.paths, f"{leg.threshold:g}")
            for leg in LEGS
            if not wanted or leg.name in wanted
        ]
    return json.dumps({"include": rows})


# ---------------------------------------------------------------- narrowing


def narrowed(text: str, paths: list[str]) -> str:
    """`pyproject.toml` with `[tool.mutmut]`'s `only_mutate` set to these paths alone."""
    line = "only_mutate = " + json.dumps([path.replace('"', "") for path in paths])
    replaced, count = re.subn(ONLY_MUTATE, lambda _: line, text, count=1)
    if count != 1:
        sys.exit("pyproject.toml has no only_mutate line to narrow")
    return replaced


def left_to(source: str, *parts: str) -> str:
    """`source` with mutmut told to pass over the top-level definitions no part holds.

    A part is `first..after`: the functions and classes written at the module's level, from
    the one named `first` up to but not including the one named `after`, an empty name
    standing for the start or the end of the file. Parts that follow one another hold each
    definition once, a new one too, and mutmut numbers each mutant as in the whole file.
    """
    nodes = [
        node
        for node in ast.parse(source).body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
    ]
    names = [node.name for node in nodes]
    kept = {index for part in parts for index in _held(names, part)}
    lines = source.split("\n")
    for index, node in enumerate(nodes):
        if index not in kept:
            lines[_header_end(lines, node.lineno - 1)] += NO_MUTATE
    return "\n".join(lines)


def _held(names: list[str], part: str) -> range:
    """Which of the definitions, named in the file's order, the part `first..after` holds."""
    first, dots, after = part.partition("..")
    if not dots:
        sys.exit(f"{part!r} is not a part of a file: write it first..after")
    for name in (first, after):
        if name and name not in names:
            sys.exit(f"no top-level definition {name!r} to split the file at")
    held = range(names.index(first) if first else 0, names.index(after) if after else len(names))
    if not held:
        sys.exit(f"the part {part!r} holds no definition")
    return held


def _header_end(lines: list[str], start: int) -> int:
    """The line holding the colon that ends the `def` or `class` header starting at `start`."""
    rest = io.StringIO("\n".join(lines[start:]))
    depth = 0
    for token in tokenize.generate_tokens(rest.readline):
        if token.type != tokenize.OP:
            continue
        if token.string in "([{":
            depth += 1
        elif token.string in ")]}":
            depth -= 1
        elif token.string == ":" and not depth:
            return start + token.start[0] - 1
    sys.exit(f"the header on line {start + 1} has no end")


def narrow(root: Path, paths: list[str]) -> None:
    """Have mutmut mutate these paths alone, in the checkout at `root`.

    `pyproject.toml` takes the files, and a file of which only a part is asked for has the
    rest marked in it. Both change files git tracks: a job's checkout is thrown away after.

    A file still marked by an earlier run, asked for whole or in part, is refused: mutmut
    would mutate what the marks leave and try all of it, so the gate would not tell.
    """
    wanted: dict[str, list[str]] = {}
    for path in paths:
        file, _, part = path.partition("::")
        wanted.setdefault(file, []).append(part)
    for file in wanted:
        for source in root.glob(file):
            if source.is_file() and NO_MUTATE in source.read_text(encoding="utf-8"):
                name = source.relative_to(root).as_posix()
                sys.exit(f"{name} still has the marks of an earlier `narrow`: restore it first")
    pyproject = root / "pyproject.toml"
    text = narrowed(pyproject.read_text(encoding="utf-8"), list(wanted))
    pyproject.write_text(text, encoding="utf-8", newline="\n")
    for file, parts in wanted.items():
        if all(parts):
            source = root / file
            marked = left_to(source.read_text(encoding="utf-8"), *parts)
            source.write_text(marked, encoding="utf-8", newline="\n")


# ---------------------------------------------------------------- the pull request's shards


def test_files() -> list[str]:
    """Every test file under `tests/`, as a path from the repository's root."""
    return sorted(path.relative_to(ROOT).as_posix() for path in TESTS.rglob("test_*.py"))


#: Seconds each of the slowest test files adds to a shard's clean run on CI, fitted from the
#: times of 236 shards (59 runs of `push` and the merge queue, 2026-12-21 to 24), each
#: shard's files read from its commit (`docs/maintainer/testing.md`). The next file by cost
#: adds 30 s.
SECONDS_OF_SLOW_TESTS: dict[str, int] = {
    "tests/test_security_model.py": 178,
    "tests/test_api_reference.py": 173,
    "tests/test_api_docstrings.py": 162,
    "tests/test_mcp_http.py": 105,
    "tests/test_mcp_folders.py": 104,
    "tests/test_golden.py": 68,
    "tests/test_error_shape.py": 63,
    "tests/test_bounded_messages.py": 57,
    "tests/test_site.py": 55,
    "tests/test_safe_yaml.py": 47,
}

#: Seconds a byte of any other test file adds: what the same fit left them, over their size.
SECONDS_PER_BYTE = 0.00031


def seconds_of(path: str) -> float:
    """What a test file is expected to add to a clean run: as timed, or else by its size."""
    timed = SECONDS_OF_SLOW_TESTS.get(path)
    return (ROOT / path).stat().st_size * SECONDS_PER_BYTE if timed is None else float(timed)


def shard(files: list[str], number: int, of: int) -> list[str]:
    """One of `of` shards of the test files, numbered from 1, near one cost in time.

    The costliest file goes to the shard that costs least so far, then the next costliest,
    and so on (`seconds_of`), so the split stays the same until the files change.
    """
    if not 1 <= number <= of:
        sys.exit(f"there is no shard {number} of {of}")
    shards: list[list[str]] = [[] for _ in range(of)]
    seconds = [0.0] * of
    costs = {path: seconds_of(path) for path in files}
    for path in sorted(files, key=lambda path: (-costs[path], path)):
        cheapest = seconds.index(min(seconds))
        shards[cheapest].append(path)
        seconds[cheapest] += costs[path]
    return sorted(shards[number - 1])


def for_a_shard(text: str, tests: list[str]) -> str:
    """`pyproject.toml` with mutmut running these tests alone, and mutating every line.

    The coverage pass, which decides which lines get mutants, is a run of the suite of its
    own, and a clean run tries no mutant, so it is left out.
    """
    selection = "pytest_add_cli_args_test_selection = " + json.dumps(tests)
    text, found = TEST_SELECTION.subn(lambda _: selection, text, count=1)
    text, covered = COVERED_LINES.subn("mutate_only_covered_lines = false", text, count=1)
    if not (found and covered):
        sys.exit("pyproject.toml has no test selection, or no mutate_only_covered_lines, to set")
    return text


# ---------------------------------------------------------------- the score


@dataclass(frozen=True)
class Score:
    """What `mutmut export-cicd-stats` counted, read the way the thresholds are.

    A timeout is a kill: the mutant made the tests hang, which they noticed. A skipped
    mutant is not counted. A mutant no test reaches counts as a survivor.

    Attributes:
        killed: Mutants the tests failed on, timeouts included.
        survived: Mutants the tests passed.
        tested: Every mutant but the skipped.
        untried: Mutants the run never reached. `total` counts them and nothing else says
            how many there are, so they are what is left once every outcome is counted.
        stats: The file as mutmut wrote it.
    """

    killed: int
    survived: int
    tested: int
    untried: int
    stats: dict[str, int]

    @classmethod
    def of(cls, stats: dict[str, Any]) -> "Score":
        """Read `mutmut-cicd-stats.json`'s counts."""
        counts = {key: int(value) for key, value in stats.items()}
        outcomes = sum(value for key, value in counts.items() if key != "total")
        return cls(
            killed=counts["killed"] + counts["timeout"],
            survived=counts["survived"] + counts["no_tests"],
            tested=counts["total"] - counts["skipped"],
            untried=counts["total"] - outcomes,
            stats=counts,
        )

    @property
    def percent(self) -> float:
        """The share of tested mutants killed; 0 when none was tested."""
        return 100 * self.killed / self.tested if self.tested else 0.0

    def markdown(self) -> str:
        """The job summary's lines: the score, then every count mutmut gave."""
        lines = [
            f"**{self.percent:.1f}%** killed: {self.killed} of {self.tested} mutants "
            f"({self.survived} survived, {self.untried} never tried).",
            "",
            "| | |",
            "|---|---|",
            *(f"| {key} | {value} |" for key, value in self.stats.items()),
        ]
        return "\n".join(lines)


def failures(score: Score, threshold: str) -> list[str]:
    """Why a leg fails: mutants it never tried, or a score below its threshold."""
    found: list[str] = []
    if score.untried:
        found.append(
            f"{score.untried} of {score.stats['total']} mutants were never tried, so the "
            "score counts them as survivors and its survivors are not the whole list"
        )
    if threshold and score.percent < float(threshold):
        found.append(
            f"{score.percent:.1f}% is below the threshold of {threshold}%: a new survivor "
            "is killed by a test, or accepted in docs/maintainer/testing.md"
        )
    return found


def gate(stats: Path, threshold: str) -> int:
    """Print each failure as a workflow error; 1 if there is any, or no stats at all."""
    if not stats.is_file():
        print(f"::error::{stats} is missing: mutmut tried no mutant", file=sys.stderr)
        return 1
    found = failures(Score.of(json.loads(stats.read_text(encoding="utf-8"))), threshold)
    for failure in found:
        print(f"::error::{failure}", file=sys.stderr)
    return 1 if found else 0


# ---------------------------------------------------------------- the clean run


class _Mutmut(Protocol):
    """The two functions of `mutmut.__main__` the clean run needs."""

    def run_forced_fail_test(self, runner: object, /) -> None: ...

    def _run(self, mutant_names: tuple[str, ...], max_children: int, /) -> None: ...


class _Stop(SystemExit):
    """Raised once the forced-fail test has passed, to leave `mutmut run` there."""


class _Result(Protocol):
    """How a worker of mutmut's ended."""

    @property
    def exit_code(self) -> int: ...


class _Runner(Protocol):
    """What the second worker needs of mutmut's runner, `ForkRunner` on Linux and macOS."""

    debug: bool

    def startup(self) -> None: ...

    def submit(
        self, mutant_name: str, tests: list[str], cpu_time_limit: int, estimated_time: float, /
    ) -> None: ...

    def wait_for_result(self) -> _Result: ...

    def shutdown(self) -> None: ...


#: CPU seconds a worker of the check may take: far more than the suite does.
_WORKER_CPU_SECONDS = 3600

#: What a test calls when it looks at the whole process rather than at what it made.
LOOKS_AT_THE_PROCESS = re.compile(
    r"\bgc\.(collect|get_objects|get_referrers|get_referents|get_count|get_stats)\("
    r"|\bthreading\.(enumerate|active_count)\("
    r"|\bmultiprocessing\.active_children\("
    r"|\btracemalloc\."
    r"|\bsys\.(getrefcount|getallocatedblocks|_current_frames)\("
    r"|\bgetrusage\("
    r"|/proc/self\b|/dev/fd\b|\bpsutil\b"
)


def looks(source: str) -> bool:
    """Whether a file calls something `LOOKS_AT_THE_PROCESS` matches, under whatever name.

    `from gc import get_objects` and `import gc as collector` count as the call written out.
    """
    if LOOKS_AT_THE_PROCESS.search(source):
        return True
    nodes = list(ast.walk(ast.parse(source)))
    renamed = {
        alias.asname: alias.name
        for node in nodes
        if isinstance(node, ast.Import)
        for alias in node.names
        if alias.asname
    }
    written_out = [
        f"{node.module}.{alias.name}("
        for node in nodes
        if isinstance(node, ast.ImportFrom) and not node.level
        for alias in node.names
    ] + [
        f"{renamed[node.value.id]}.{node.attr}("
        for node in nodes
        if isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id in renamed
    ]
    return any(LOOKS_AT_THE_PROCESS.search(call) for call in written_out)


def _imported(source: str, package: tuple[str, ...]) -> set[str]:
    """Every module a file of `package` may be importing, by its full name."""
    names: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = package[: len(package) - node.level + 1] if node.level else ()
            module = ".".join((*base, *((node.module,) if node.module else ())))
            names.add(module)
            names.update(f"{module}.{alias.name}" for alias in node.names)
    return names


def process_watchers(root: Path) -> set[str]:
    """The test files that look at the whole process, as paths under `root`.

    A file does if `looks` says so, or if it imports a module of the tests that does,
    another test file among them: a new test is found without being listed anywhere.
    """
    files = sorted((root / "tests").rglob("*.py"))
    sources = {path.relative_to(root): path.read_text(encoding="utf-8") for path in files}
    looking = {path for path, source in sources.items() if looks(source)}
    imports = {path: _imported(source, path.parent.parts) for path, source in sources.items()}
    while True:
        modules = {".".join(path.with_suffix("").parts) for path in looking}
        more = {path for path, names in imports.items() if names & modules} - looking
        if not more:
            return {path.as_posix() for path in looking if path.name.startswith("test_")}
        looking |= more


def watching(durations: Mapping[str, float], files: set[str]) -> dict[str, float]:
    """The tests of those files, by the ids mutmut gives them."""
    return {test: seconds for test, seconds in durations.items() if test.split("::")[0] in files}


def watched(
    durations: Mapping[str, float], selection: Sequence[str], root: Path
) -> dict[str, float] | None:
    """The recorded tests of the watchers among the files and directories mutmut was given.

    None when such a file is among them and no test of one is recorded: the ids are not what
    `watching` reads them as, and running nothing would pass.
    """
    files = {
        file
        for file in process_watchers(root)
        if any(PurePosixPath(file).is_relative_to(chosen) for chosen in selection)
    }
    found = watching(durations, files)
    return found if found or not files else None


def _ending(workers: _Runner) -> int:
    """How the worker ended. mutmut waits for any child, so one a test left behind is skipped."""
    while True:
        try:
            return workers.wait_for_result().exit_code
        except KeyError:  # the pid of no worker of its own
            continue


def second_worker(runner: object, durations: Mapping[str, float] | None) -> int:
    """Run the tests that look at the whole process in a worker forked after another.

    With no mutant, so that each of them passes unless the worker itself makes it fail.

    mutmut starts a thread that times its workers once it has forked the first, so every
    later worker is forked with one, ended. A test that looks at the whole process can fail
    there and nowhere else, and mutmut counts a mutant whose tests fail as killed.

    Args:
        runner: mutmut's runner, as it is before the first mutant.
        durations: Each test to run and the seconds it took, as `watched` gives them. A
            worker runs the quickest first and stops at the first failure.

    Returns:
        1 if a test failed in either worker or `watched` found none to run, 0 otherwise. It
        says why on standard error; the worker names the test.
    """
    if durations is None:
        print(
            "::error::A file that looks at the whole process is among the tests, and mutmut "
            "recorded no test under its name: the second worker has nothing to run "
            "(docs/maintainer/testing.md).",
            file=sys.stderr,
        )
        return 1
    tests = sorted(durations, key=durations.__getitem__)
    if not tests:  # mutmut runs the whole suite for an empty list
        print("No test here looks at the whole process: no second worker to run.")
        return 0
    print(f"Running {len(tests)} tests that look at the whole process in a second worker.")
    workers = cast("_Runner", runner)
    workers.debug = True  # or what a worker prints is thrown away
    # A worker ends without flushing, and forks with whatever is still buffered here.
    sys.stdout.flush()
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(line_buffering=True)
    workers.startup()
    try:
        # The first is only there to make mutmut start its thread, so it runs one test.
        for chosen in (tests[:1], tests):
            workers.submit("", chosen, _WORKER_CPU_SECONDS, sum(durations[t] for t in chosen))
            if _ending(workers) != 0:
                print(
                    "::error::A test fails in a worker forked after another, with no mutant: "
                    "mutmut would count every later mutant that reaches it as killed "
                    "(docs/maintainer/testing.md).",
                    file=sys.stderr,
                )
                return 1
        return 0
    finally:
        workers.shutdown()


def check_a_second_worker(runner: object) -> int:
    """`second_worker`, on what mutmut recorded of the tests it was given."""
    from mutmut.configuration import config  # noqa: PLC0415  # mutmut forks: Linux and macOS
    from mutmut.state import state  # noqa: PLC0415

    selection = config().pytest_add_cli_args_test_selection
    return second_worker(runner, watched(state().duration_by_test, selection, ROOT))


def clean_run(
    main: _Mutmut, max_children: int, check: Callable[[object], int] = check_a_second_worker
) -> int:
    """Run mutmut up to and including its forced-fail test, check a worker, then stop.

    `mutmut run` copies the tree into `mutants/`, rewrites every file it mutates, runs the
    suite there twice -- collecting stats, then clean -- and checks that a forced failure
    fails it. Only then does it try mutants. Every break of the weekly run so far was in
    those first steps, so a pull request runs them and nothing after.

    Args:
        main: `mutmut.__main__`, or a stand-in with the same two functions.
        max_children: Processes mutmut may fork.
        check: What to ask of the runner once the forced-fail test has passed: 0 to go on.

    Returns:
        1 if mutmut finished without reaching the forced-fail test, which means a new
        mutmut no longer runs it there. Exits 0 once it and the check have passed, and 1 if
        the check has not.
    """
    forced_fail = main.run_forced_fail_test

    def stop_after(runner: object) -> None:
        forced_fail(runner)
        print("The suite passes in the mutants tree, and a forced failure fails it.")
        raise _Stop(1 if check(runner) else 0)

    main.run_forced_fail_test = stop_after  # type: ignore[method-assign]  # the seam
    main._run((), max_children)  # pyright: ignore[reportPrivateUsage]
    print("::error::mutmut never reached its forced-fail test", file=sys.stderr)
    return 1


# ---------------------------------------------------------------- the command


def main() -> None:
    """Run one of the subcommands above."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    commands = parser.add_subparsers(dest="command", required=True)
    plan = commands.add_parser("matrix", help="print the workflow's matrix as JSON")
    plan.add_argument("--legs", default="")
    plan.add_argument("--path", default="")
    narrowing = commands.add_parser("narrow", help="have mutmut mutate these paths alone")
    narrowing.add_argument("paths", nargs="+")
    report = commands.add_parser("report", help="print the job summary's score")
    report.add_argument("stats", type=Path)
    hold = commands.add_parser("gate", help="fail below the threshold, or if unfinished")
    hold.add_argument("stats", type=Path)
    hold.add_argument("--threshold", default="")
    clean = commands.add_parser("clean-run", help="mutmut up to its forced-fail test")
    clean.add_argument("--shard", default="1/1", help="which of how many, e.g. 2/4")
    clean.add_argument("--max-children", type=int, default=4)
    args = parser.parse_args()

    if args.command == "matrix":
        print(matrix(args.legs, args.path))
    elif args.command == "narrow":
        narrow(ROOT, args.paths)
    elif args.command == "report":
        if args.stats.is_file():
            print(Score.of(json.loads(args.stats.read_text(encoding="utf-8"))).markdown())
        else:
            print("No mutant was tried.")
    elif args.command == "gate":
        sys.exit(gate(args.stats, args.threshold))
    else:
        number, _, of = args.shard.partition("/")
        tests = shard(test_files(), int(number), int(of))
        print(f"Shard {args.shard}: {len(tests)} test files.")
        text = PYPROJECT.read_text(encoding="utf-8")
        PYPROJECT.write_text(for_a_shard(text, tests), encoding="utf-8", newline="\n")
        import mutmut.__main__ as mutmut_main  # noqa: PLC0415  # Linux only: it forks

        sys.exit(clean_run(mutmut_main, args.max_children))  # type: ignore[arg-type]


if __name__ == "__main__":
    main()
