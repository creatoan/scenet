"""Replay before a push what CI requires of a pull request, and say what it could not.

    uv run python scripts/prepush.py            # everything but the mutation shards
    uv run python scripts/prepush.py --fast     # the quick gates, and the changed tests
    uv run python scripts/prepush.py --full     # everything, the four shards included
    uv run python scripts/prepush.py --list     # what would run, and why not the rest

Each step runs the commands of the CI job it replays, as the workflows write them, with its
output captured to `.prepush/logs/<step>.log`. Independent steps run in parallel. The first
step to fail stops the rest, unless `--keep-going`; the output of a failed step is printed
whole, and the run ends with one table: each step, its result, how long it took and the
most memory one of its processes used. The exit status is 1 if any step failed.

Some of CI cannot be replayed here: *Tests on Windows* needs Windows (`scripts/pitfalls.py`
checks what it can statically), CodeQL and *Dependency review* need GitHub. A step that did
not run is named in the pull request's description.

The rest of the commands are this script's helpers, which the steps call:

    python scripts/prepush.py licenses
    python scripts/prepush.py package
    python scripts/prepush.py mutation --shard 1/4 --max-children 3
    python scripts/prepush.py mutation --tests tests/test_cli.py --max-children 3

`--windows [tests...]` asks the other question a laptop cannot answer: it dispatches
`.github/workflows/windows.yml` on this branch, as pushed, and waits for its verdict.
"""

import argparse
import contextlib
import io
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

ROOT = Path(__file__).resolve().parent.parent
#: Where the steps' logs and their extra environments live; `.gitignore` leaves it out.
STATE = Path(".prepush")
SHARDS = 4
#: The characters `cmd.exe` acts on in an argument, quoted or not.
_CMD_READS = frozenset('&|<>^%"')
#: The address space CI gives a mutation shard (`ulimit -v`, in KiB).
SHARD_MEMORY_KIB = 2097152
MODES = ("fast", "default", "full")

#: The checks the `main` ruleset requires, as GitHub names them. A test cannot read the
#: ruleset; `gh api repos/creatoan/scenet/rulesets` shows it.
REQUIRED = (
    "Lint, types and tests (Python 3.12)",
    "Lint, types and tests (Python 3.14)",
    "Documentation",
    "Dependency licenses",
    "Strict type check",
    "TypeScript",
    "Editor end to end",
    "Dependency review",
    *(f"Mutation clean run ({number} of {SHARDS})" for number in range(1, SHARDS + 1)),
    "Tests on Windows",
)

_NEEDS_WINDOWS = (
    "needs Windows: `--windows` asks GitHub for it, the pitfalls step checks what it can "
    "without it, and docs/maintainer/index.md#windows-pitfalls names the rest"
)
#: Every pull request check no step replays, and why.
NOT_REPLAYED = {
    "Tests on Windows": _NEEDS_WINDOWS,
    **{f"Tests on Windows (half {half} of 2)": _NEEDS_WINDOWS for half in (1, 2)},
    "Analyze (python)": "CodeQL runs on GitHub only",
    "Analyze (javascript-typescript)": "CodeQL runs on GitHub only",
    "Analyze (actions)": "CodeQL runs on GitHub only",
    "Dependency review": (
        "compares the dependency graph with GitHub's advisory database, on GitHub only"
    ),
}


@dataclass(frozen=True)
class Command:
    """One command of a step.

    Attributes:
        argv: The command, with `{tests}`, `{max_children}`, `{work}` and `{display}` filled
            in when it runs (see `expand`).
        cwd: Where it runs, from the repository's root.
        ci: The line of the workflow it replays, as CI writes it; "" for a stand-in.
    """

    argv: tuple[str, ...]
    cwd: str = "."
    ci: str = ""


@dataclass(frozen=True)
class Step:
    """One unit of the run: commands run in order, which stop at the first that fails.

    Attributes:
        name: What the table calls it.
        checks: The pull request checks it replays, or stands in for.
        commands: What it runs.
        modes: The modes it always runs in.
        what: One line saying what it checks.
        env: Variables set for its commands.
        triggers: Paths, or folders ending in `/`: a change under one runs it in
            `trigger_modes` as well.
        trigger_modes: The modes a change under `triggers` runs it in.
        tools: Programs it needs on `PATH`; without one it is skipped.
        forks: Whether it needs `fork()`, which Windows has not.
        print_tools: Whether Ghostscript and qpdf, when installed, are required, as in CI.
        also_replays: Lines of the workflows its helper runs, which `commands` cannot show.
    """

    name: str
    checks: tuple[str, ...]
    commands: tuple[Command, ...]
    modes: frozenset[str]
    what: str = ""
    env: tuple[tuple[str, str], ...] = ()
    triggers: tuple[str, ...] = ()
    trigger_modes: frozenset[str] = frozenset()
    tools: tuple[str, ...] = ()
    forks: bool = False
    print_tools: bool = False
    also_replays: tuple[str, ...] = ()

    @property
    def replays(self) -> tuple[str, ...]:
        """The lines of the workflows it runs, as `as_ci_runs_it` writes them."""
        lines = [command.ci for command in self.commands if command.ci]
        return tuple(as_ci_runs_it(line) for line in [*lines, *self.also_replays])

    @property
    def wants_tests(self) -> bool:
        """Whether it runs the changed test files, and so is skipped without one."""
        return any("{tests}" in command.argv for command in self.commands)


def _command(line: str, cwd: str = ".", argv: str = "") -> Command:
    """A command that replays one line of a workflow, run as written unless `argv` says."""
    return Command(tuple(shlex.split(argv or line)), cwd, line)


def _stand_in(argv: str, cwd: str = ".") -> Command:
    return Command(tuple(shlex.split(argv)), cwd)


def _modes(*names: str) -> frozenset[str]:
    return frozenset(names)


ALWAYS = _modes(*MODES)
THOROUGH = _modes("default", "full")
FULL = _modes("full")
LINT_314 = ("Lint, types and tests (Python 3.14)",)
LINT_312 = ("Lint, types and tests (Python 3.12)",)
SHARD_CHECKS = tuple(f"Mutation clean run ({n} of {SHARDS})" for n in range(1, SHARDS + 1))
#: An environment of its own for each older Python, so that the project's stays on 3.14.
OLD_PYTHONS = {
    version: (("UV_PROJECT_ENVIRONMENT", f".prepush/python{version}"), ("UV_PYTHON", version))
    for version in ("3.12", "3.13")
}
LEAK_CHECK = (("SCENET_LEAK_CHECK", "1"),)
CI_PYTHON = "uv run python scripts/check_python.py ${{ matrix.python }}"
CI_PYTEST = "uv run pytest ${{ matrix.python != '3.14' && '--no-cov' || '' }}"
CI_RANGES = "uv run python scripts/dependency_ranges.py ${{ matrix.end }}"
RANGE_CHECKS = tuple(f"Goldens on the {end} dependencies" for end in ("lowest", "latest"))
CI_CLEAN_RUN = (
    "uv run python scripts/mutation.py clean-run --shard ${{ matrix.shard }}/4 --max-children 4"
)


def _suite(version: str, *, modes: frozenset[str]) -> Step:
    return Step(
        name=f"tests-{version}",
        checks=(f"Lint, types and tests (Python {version})",),
        commands=(
            _command(
                CI_PYTHON, argv=f"uv run --all-groups python scripts/check_python.py {version}"
            ),
            _command(CI_PYTEST, argv="uv run --all-groups pytest --no-cov"),
        ),
        modes=modes,
        what=f"the suite on Python {version}, without coverage",
        env=OLD_PYTHONS[version],
    )


def _shard(number: int) -> Step:
    return Step(
        name=f"mutation-{number}",
        checks=(SHARD_CHECKS[number - 1],),
        commands=(
            _stand_in(
                f"uv run python scripts/prepush.py mutation --shard {number}/{SHARDS} "
                "--max-children {max_children}"
            ),
        ),
        modes=FULL,
        what=f"mutmut's clean run, shard {number} of {SHARDS}, in a copy of the tree",
        forks=True,
        also_replays=(CI_CLEAN_RUN,),
    )


#: Every step, in the order of the table.
STEPS: tuple[Step, ...] = (
    Step(
        name="lock",
        checks=(),
        commands=(_stand_in("uv lock --check"),),
        modes=ALWAYS,
        what="uv.lock is current, which every job's `uv sync --frozen` needs",
    ),
    Step(
        name="format",
        checks=LINT_314,
        commands=(_command("uv run ruff format --check ."),),
        modes=ALWAYS,
        what="ruff format",
    ),
    Step(
        name="lint",
        checks=LINT_314,
        commands=(
            _command("uv run ruff check --output-format=github .", argv="uv run ruff check ."),
        ),
        modes=ALWAYS,
        what="ruff check",
    ),
    Step(
        name="zizmor",
        checks=LINT_314,
        commands=(_command("uv run zizmor --offline --strict-collection .github/workflows"),),
        modes=ALWAYS,
        what="zizmor over the workflows, offline",
    ),
    Step(
        name="ty",
        checks=LINT_314,
        commands=(_command("uv run ty check"),),
        modes=ALWAYS,
        what="ty",
    ),
    Step(
        name="basedpyright",
        checks=("Strict type check",),
        commands=(_command("uv run basedpyright"),),
        modes=ALWAYS,
        what="basedpyright, strict",
    ),
    Step(
        name="pitfalls",
        checks=SHARD_CHECKS,
        commands=(_stand_in("uv run python scripts/pitfalls.py"),),
        modes=ALWAYS,
        what="tests that break in the mutants tree, and code that breaks on Windows, statically",
    ),
    Step(
        name="docs",
        checks=("Documentation",),
        commands=(
            # Every page read again, as on CI's fresh checkout: an incremental build reports
            # no warning of a page it does not read.
            _command(
                "uv run sphinx-build -W --keep-going -b html docs docs/_build/html",
                argv="uv run sphinx-build -E -W --keep-going -b html docs docs/_build/html",
            ),
            _command("uv run python scripts/site_versions.py check docs/_build/html"),
        ),
        modes=ALWAYS,
        what="the documentation, every warning an error, and the version each page states",
    ),
    Step(
        name="gallery",
        checks=("Gallery diagnostics",),
        commands=(
            _command(
                "uv run python scripts/check_gallery.py -o results.sarif",
                argv="uv run python scripts/check_gallery.py",
            ),
        ),
        modes=ALWAYS,
        what="`scenet check` over the gallery",
    ),
    Step(
        name="imports-3.12",
        checks=LINT_312,
        commands=(
            _stand_in("uv run --all-groups python scripts/check_python.py 3.12"),
            _stand_in("uv run --all-groups pytest --collect-only -q --no-cov"),
        ),
        modes=_modes("fast"),
        what="every module and test imported on the 3.12 floor, where a forward reference raises",
        env=OLD_PYTHONS["3.12"],
    ),
    Step(
        name="changed-tests",
        checks=LINT_314,
        commands=(_stand_in("uv run pytest --no-cov -p no:cacheprovider {tests}"),),
        modes=_modes("fast"),
        what="the changed test files, and those named after a changed module, leaks checked",
        env=LEAK_CHECK,
    ),
    Step(
        name="mutation-changed",
        checks=SHARD_CHECKS,
        commands=(
            _stand_in(
                "uv run python scripts/prepush.py mutation --max-children {max_children} "
                "--tests {tests}"
            ),
        ),
        modes=_modes("fast", "default"),
        what="mutmut's clean run, the changed test files alone, in a copy of the tree",
        forks=True,
    ),
    Step(
        name="tests-3.14",
        checks=LINT_314,
        commands=(
            _command(CI_PYTHON, argv="uv run python scripts/check_python.py 3.14"),
            _command(CI_PYTEST, argv="uv run pytest"),
        ),
        modes=THOROUGH,
        what="the suite, with the coverage gate and the leak check",
        env=LEAK_CHECK,
        print_tools=True,
    ),
    _suite("3.12", modes=THOROUGH),
    _suite("3.13", modes=FULL),
    Step(
        name="fuzz",
        checks=("Fuzz (short)",),
        commands=(_command("uv run pytest fuzz/test_fuzz.py --no-cov -p no:cacheprovider"),),
        modes=THOROUGH,
        what="Hypothesis against the fuzzing oracle",
    ),
    Step(
        name="licenses",
        checks=("Dependency licenses",),
        commands=(_stand_in("uv run python scripts/prepush.py licenses"),),
        modes=THOROUGH,
        what="the runtime dependencies' and the vendored fonts' licences, in an environment apart",
        triggers=(
            "pyproject.toml",
            "uv.lock",
            ".github/allowed-licenses.txt",
            "src/scenet/fonts/",
            "scripts/vendored_fonts.py",
        ),
        trigger_modes=_modes("fast"),
        also_replays=(
            "uv run --no-sync pip-licenses --format=markdown --with-urls",
            'uv run --no-sync pip-licenses --allow-only="$ALLOWED"',
            "uv run --no-sync python scripts/vendored_fonts.py",
        ),
    ),
    Step(
        name="ranges",
        checks=RANGE_CHECKS,
        commands=tuple(
            _command(CI_RANGES, argv=f"uv run python scripts/dependency_ranges.py {end}")
            for end in ("lowest", "latest")
        ),
        modes=THOROUGH,
        what="the goldens, on each dependency's floor and on the newest under its ceiling",
        triggers=("pyproject.toml", "uv.lock", "scripts/dependency_ranges.py"),
        trigger_modes=_modes("fast"),
    ),
    Step(
        name="package",
        checks=("Package",),
        commands=(_stand_in("uv run python scripts/prepush.py package"),),
        modes=THOROUGH,
        what="the sdist and the wheel: twine, the smoke test, the wheel again, the bytes twice",
        triggers=(
            "pyproject.toml",
            "README.md",
            "scripts/smoke_wheel.py",
            "scripts/check_reproducible.py",
            "src/scenet/fonts/",
        ),
        trigger_modes=_modes("fast"),
        also_replays=(
            "uv build",
            "uvx --from twine==6.1.0 twine check --strict dist/*",
            'uv run --no-project --with "$GITHUB_WORKSPACE"/dist/*.whl python '
            '"$GITHUB_WORKSPACE/scripts/smoke_wheel.py"',
            'uv build --wheel dist/*.tar.gz --out-dir "$RUNNER_TEMP/from-sdist"',
            "uv run --no-project python scripts/check_reproducible.py",
        ),
    ),
    Step(
        name="playground",
        checks=("TypeScript",),
        commands=(
            _command("npm ci", "playground"),
            _command("npm run typecheck", "playground"),
            _command("npm run test", "playground"),
            _command("npx --no-install vite build", "playground"),
            _command("uv build --wheel"),
            _command("npm run assets", "playground"),
            _command("npm run goldens", "playground"),
        ),
        modes=FULL,
        what="the playground: typecheck, tests, the bundle, its assets, the goldens under Pyodide",
        triggers=("playground/",),
        trigger_modes=THOROUGH | {"fast"},
        tools=("npm", "npx"),
    ),
    Step(
        name="editor",
        checks=("TypeScript", "Editor end to end"),
        commands=(
            _command("npm ci", "editor"),
            _command("npm run typecheck", "editor"),
            _command("npm run build", "editor"),
            _command("npm test", "editor"),
            _command(
                'npx --no-install vsce package --no-dependencies --out "$RUNNER_TEMP/scenet.vsix"',
                "editor",
                argv="npx --no-install vsce package --no-dependencies --out {work}/scenet.vsix",
            ),
            _command("xvfb-run -a npm run e2e", "editor", argv="{display} npm run e2e"),
        ),
        modes=FULL,
        what="the editor extension: typecheck, build, tests, `vsce package`, VS Code end to end",
        triggers=("editor/",),
        trigger_modes=THOROUGH | {"fast"},
        tools=("npm", "npx"),
    ),
    *(_shard(number) for number in range(1, SHARDS + 1)),
)


# ---------------------------------------------------------------- held to the workflows


def as_ci_runs_it(line: str) -> str:
    """A workflow's command line, less what only a runner needs, with its spaces collapsed.

    `cd folder && ` before a command, GitHub's annotation format and the SARIF file the
    gallery job uploads change nothing a contributor needs to see.
    """
    line = re.sub(r"^cd [^&]+&&\s*", "", line.strip())
    line = line.replace(" --output-format=github", "").replace(" -o results.sarif", "")
    return " ".join(line.split())


def replayed(line: str) -> bool:
    """Whether a step replays a command line of a workflow."""
    wanted = as_ci_runs_it(line)
    return any(wanted in step.replays for step in STEPS)


# ---------------------------------------------------------------- choosing the steps


@dataclass(frozen=True)
class Decision:
    """Whether a step runs this time, and why, or why not.

    Attributes:
        step: The step.
        runs: Whether it runs.
        reason: Why it is skipped; for a step that runs, what it leaves out, if anything.
        env: Variables this run adds to the step's own.
        tests: The test files `{tests}` stands for.
    """

    step: Step
    runs: bool
    reason: str = ""
    env: dict[str, str] = field(default_factory=dict[str, str])
    tests: tuple[str, ...] = ()


def tests_for(changed: Iterable[str]) -> list[str]:
    """The test files a change calls for: changed ones, and those named after a changed module.

    `src/scenet/emit/pdf_fonts.py` calls for `tests/test_pdf_fonts.py`, if there is one.
    """
    found: set[str] = set()
    for path in changed:
        name = Path(path).name
        if path.startswith("tests/") and name.startswith("test_") and name.endswith(".py"):
            found.add(path)
        elif path.startswith("src/scenet/") and name.endswith(".py") and name != "__init__.py":
            found.add(f"tests/test_{name}")
    return sorted(path for path in found if (ROOT / path).is_file())


def _flags(modes: frozenset[str]) -> str:
    return " and ".join(
        "the default" if mode == "default" else f"--{mode}" for mode in MODES if mode in modes
    )


def _missing_tools(step: Step, which: Callable[[str], str | None]) -> list[str]:
    return [tool for tool in step.tools if which(tool) is None]


def _decide(
    step: Step,
    *,
    mode: str,
    changed: Sequence[str],
    tests: tuple[str, ...],
    which: Callable[[str], str | None],
    platform: str,
) -> Decision:
    triggered = any(
        path == trigger or (trigger.endswith("/") and path.startswith(trigger))
        for path in changed
        for trigger in step.triggers
    )
    if mode not in step.modes and not (mode in step.trigger_modes and triggered):
        if mode in step.trigger_modes:
            reason = f"nothing changed under {', '.join(step.triggers)}"
        else:
            reason = f"runs with {_flags(step.modes | step.trigger_modes)}"
        return Decision(step, runs=False, reason=reason)
    missing = _missing_tools(step, which)
    if missing:
        return Decision(step, runs=False, reason=f"{', '.join(missing)} is not installed")
    if step.forks and platform == "win32":
        return Decision(step, runs=False, reason="mutmut needs fork(): run it under WSL")
    if step.wants_tests and not tests:
        return Decision(step, runs=False, reason="no test file changed")
    env: dict[str, str] = {}
    reason = ""
    if step.print_tools:
        if which("gs") and which("qpdf"):
            env["SCENET_REQUIRE_PRINT_TOOLS"] = "1"
        else:
            reason = "the print-plate tests skip: Ghostscript and qpdf are not installed"
    if step.forks and platform != "linux":
        reason = "the 2 GiB cap CI sets is not enforced here; the leak check stands in"
    return Decision(
        step, runs=True, reason=reason, env=env, tests=tests if step.wants_tests else ()
    )


def plan(
    mode: str,
    changed: Sequence[str],
    *,
    which: Callable[[str], str | None] = shutil.which,
    platform: str = sys.platform,
) -> list[Decision]:
    """Decide, for each step in order, whether it runs.

    Args:
        mode: `fast`, `default` or `full`.
        changed: The files changed since the base, from the repository's root.
        which: Finds a program on `PATH`, as `shutil.which` does.
        platform: `sys.platform`, or another to plan for.

    Returns:
        One decision per step, in the order of `STEPS`.
    """
    if mode not in MODES:
        raise ValueError(f"no mode {mode!r}: the modes are {', '.join(MODES)}")
    tests = tuple(tests_for(changed))
    return [
        _decide(step, mode=mode, changed=changed, tests=tests, which=which, platform=platform)
        for step in STEPS
    ]


def listing(decisions: Sequence[Decision]) -> str:
    """One line per step: its name, whether it runs, and why or why not."""
    width = max(len(decision.step.name) for decision in decisions)
    lines = [
        f"{d.step.name:<{width}}  {'run ' if d.runs else 'skip'}  "
        f"{d.reason or d.step.what}".rstrip()
        for d in decisions
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------- running them


@dataclass(frozen=True)
class Context:
    """What the placeholders of a command stand for in this run."""

    tests: tuple[str, ...] = ()
    max_children: int = 1
    work: str = ""
    display: tuple[str, ...] = ()


def expand(argv: Sequence[str], context: Context) -> list[str]:
    """A command's arguments with its placeholders filled in.

    `{tests}` is the test files, as arguments of their own; `{display}` is `xvfb-run -a`
    where a virtual display is needed and found, and nothing elsewhere.
    """
    expanded: list[str] = []
    for word in argv:
        if word == "{tests}":
            expanded.extend(context.tests)
        elif word == "{display}":
            expanded.extend(context.display)
        else:
            expanded.append(
                word.replace("{max_children}", str(context.max_children)).replace(
                    "{work}", context.work
                )
            )
    return expanded


@dataclass(frozen=True)
class Result:
    """How a step went.

    Attributes:
        step: The step.
        outcome: `passed`, `failed`, `skipped`, `stopped` (by another's failure) or
            `not run` (never started, for the same reason).
        seconds: How long it ran.
        peak: The most memory one of its processes used, in bytes, where it can be known.
        reason: Why it was skipped, or what it left out.
        log: Its captured output.
    """

    step: Step
    outcome: str
    seconds: float = 0.0
    peak: int | None = None
    reason: str = ""
    log: Path | None = None


def _peak(rusage: object) -> int:
    """`ru_maxrss` in bytes: Linux counts it in KiB, macOS in bytes."""
    size = int(getattr(rusage, "ru_maxrss", 0))
    return size if sys.platform == "darwin" else size * 1024


if sys.platform == "win32":
    #: `CreateProcess`'s flag: the process is held until resumed, so it is in its job before it
    #: can start another.
    _HELD = 0x00000004
    #: The rights a job needs of a process, and resuming it: terminate, set quota, suspend/resume.
    _RIGHTS = 0x0001 | 0x0100 | 0x0800
    #: A job's limit that ends what is in it when its last handle closes, as it does when this
    #: process ends, however it ends; and `JobObjectExtendedLimitInformation`, which sets it.
    _KILL_ON_CLOSE = 0x00002000
    _EXTENDED_LIMITS = 9

    class _BasicLimits(ctypes.Structure):
        _fields_ = (
            ("PerProcessUserTimeLimit", wintypes.LARGE_INTEGER),
            ("PerJobUserTimeLimit", wintypes.LARGE_INTEGER),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        )

    class _ExtendedLimits(ctypes.Structure):
        _fields_ = (
            ("BasicLimitInformation", _BasicLimits),
            ("IoInfo", ctypes.c_ulonglong * 6),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        )

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel32.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
    _kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    _kernel32.SetInformationJobObject.argtypes = (
        wintypes.HANDLE,
        ctypes.c_int,
        ctypes.c_void_p,
        wintypes.DWORD,
    )
    _kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    _kernel32.OpenProcess.restype = wintypes.HANDLE
    _kernel32.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    _kernel32.TerminateJobObject.argtypes = (wintypes.HANDLE, wintypes.UINT)
    _kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    _ntdll = ctypes.WinDLL("ntdll")
    _ntdll.NtResumeProcess.argtypes = (wintypes.HANDLE,)
    _ntdll.NtResumeProcess.restype = wintypes.LONG

    def _limit(job: int, flags: int) -> bool:
        """Set a job's limit flags; whether Windows did."""
        limits = _ExtendedLimits()
        limits.BasicLimitInformation.LimitFlags = flags
        size = ctypes.sizeof(limits)
        return bool(
            _kernel32.SetInformationJobObject(job, _EXTENDED_LIMITS, ctypes.byref(limits), size)
        )

else:
    _HELD = 0


def _release(process: subprocess.Popen[bytes]) -> int | None:
    """Let a step's process run; on Windows, first put it in a job of its own.

    The job holds the process and everything it starts, which Windows otherwise leaves running
    when the process is stopped, or when this one is ended. Returns the job's handle, or None
    where there is none.

    Raises:
        OSError: Windows refused a part of it; the process, which has not run, is ended.
    """
    if sys.platform != "win32":
        return None
    # The pid is still this process's: `Popen` holds it open.
    handle = _kernel32.OpenProcess(_RIGHTS, False, process.pid)
    job = _kernel32.CreateJobObjectW(None, None)
    refused = ""
    if not handle:
        refused = "open the process"
    elif not job:
        refused = "create a job"
    elif not _limit(job, _KILL_ON_CLOSE):
        refused = "set the job's limit"
    elif not _kernel32.AssignProcessToJobObject(job, handle):
        refused = "put the process in its job"
    elif _ntdll.NtResumeProcess(handle) < 0:
        refused = "resume the process"
    error = ctypes.get_last_error()
    if handle:
        _kernel32.CloseHandle(handle)
    if not refused:
        return job
    process.kill()
    process.wait()
    if job:
        _kernel32.CloseHandle(job)
    message = f"Windows refused to {refused} (error {error})"
    raise OSError(message)


def _forget(job: int | None, *, spare: bool) -> str:
    """Close a job's handle, and say what went wrong, or "".

    With `spare`, the job's limit is lifted first, so what a step left running goes on running;
    without it, closing the handle ends whatever is still in the job.
    """
    if sys.platform != "win32" or not job:
        return ""
    if spare and not _limit(job, 0):
        # Left open, so that it is this process's end that ends them, not now.
        error = ctypes.get_last_error()
        return f"Windows refused to lift the job's limit (error {error})"
    _kernel32.CloseHandle(job)
    return ""


def _program(argv: list[str], env: dict[str, str]) -> list[str]:
    """The command as Windows can start it: its program found on the step's PATH.

    `CreateProcess` adds only `.exe` to a bare name, so `npm` and `npx`, which are `.cmd` files
    there, are not found without it. Elsewhere the command is left as it is.

    Raises:
        OSError: An argument holds a character `cmd.exe`, which runs a `.cmd` file, would read
            as its own: `{work}` puts the temporary folder's path among them.
    """
    if sys.platform != "win32":
        return argv
    found = shutil.which(argv[0], path=env.get("PATH")) or argv[0]
    if found.lower().endswith((".cmd", ".bat")):
        for argument in argv[1:]:
            if _CMD_READS.intersection(argument):
                message = (
                    f"{argv[0]} is run by cmd.exe, which would read part of the argument "
                    f"{argument!r} as its own: use a TEMP folder whose path has none of "
                    f"{' '.join(sorted(_CMD_READS))}"
                )
                raise OSError(message)
    return [found, *argv[1:]]


class _Runner:
    """Runs the steps, a few at a time, and stops them all at the first failure."""

    def __init__(
        self, root: Path, logs: Path, keep_going: bool, echo: Callable[[str], None]
    ) -> None:
        self.root = root
        self.logs = logs
        self.keep_going = keep_going
        self.echo = echo
        self.stopping = threading.Event()
        self.lock = threading.Lock()
        #: The running processes, each with its job on Windows.
        self.processes: dict[subprocess.Popen[bytes], int | None] = {}
        #: What Windows refused to do while stopping one of them.
        self.unstopped: dict[subprocess.Popen[bytes], str] = {}
        self.started = time.monotonic()

    def _stop_all(self) -> None:
        self.stopping.set()
        with self.lock:
            for process, job in list(self.processes.items()):
                if problem := _terminate(process, job):
                    self.unstopped[process] = problem

    def _wait(self, process: subprocess.Popen[bytes]) -> tuple[int, int | None]:
        if hasattr(os, "wait4"):
            _, status, rusage = os.wait4(process.pid, 0)
            process.returncode = os.waitstatus_to_exitcode(status)
            return process.returncode, _peak(rusage)
        return process.wait(), None

    def _command(
        self, argv: list[str], cwd: Path, env: dict[str, str], log: IO[bytes], notes: list[str]
    ) -> tuple[int, int | None]:
        log.write(
            f"$ {shlex.join(argv)}  (in {cwd.relative_to(self.root).as_posix() or '.'})\n".encode()
        )
        log.flush()
        with self.lock:
            if self.stopping.is_set():
                return -1, None
            try:
                process = subprocess.Popen(  # noqa: S603 -- the steps' own commands
                    _program(argv, env),
                    cwd=cwd,
                    env=env,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    stdin=subprocess.DEVNULL,
                    start_new_session=sys.platform != "win32",
                    creationflags=_HELD,
                )
                self.processes[process] = _release(process)
            except OSError as error:
                log.write(f"{error}\n".encode())
                return 127, None
        try:
            return self._wait(process)
        finally:
            with self.lock:
                job = self.processes.pop(process, None)
                problem = self.unstopped.pop(process, "")
                # What Windows would not end is ended by closing the job with its limit on.
                problem = _forget(job, spare=not problem) or problem
            if problem:
                log.write(f"{problem}\n".encode())
                notes.append(problem)

    def run(self, decision: Decision, context: Context) -> Result:
        step = decision.step
        log_path = self.logs / f"{step.name}.log"
        work = Path(tempfile.mkdtemp(prefix=f"prepush-{step.name}-"))
        context = Context(
            tests=decision.tests,
            max_children=context.max_children,
            work=work.as_posix(),
            display=context.display,
        )
        env = {**os.environ, "UV_FROZEN": "1", **dict(step.env), **decision.env}
        began = time.monotonic()
        peak: int | None = None
        outcome = "passed"
        notes = [decision.reason] if decision.reason else []
        self.echo(f"[{began - self.started:7.1f}s] start   {step.name}")
        try:
            with log_path.open("wb") as log:
                for command in step.commands:
                    if self.stopping.is_set():
                        outcome = "stopped"
                        break
                    code, used = self._command(
                        expand(command.argv, context),
                        self.root / command.cwd,
                        env,
                        log,
                        notes,
                    )
                    if used is not None:
                        peak = max(peak or 0, used)
                    if code != 0:
                        outcome = "stopped" if self.stopping.is_set() else "failed"
                        break
        finally:
            shutil.rmtree(work, ignore_errors=True)
        seconds = time.monotonic() - began
        self.echo(
            f"[{time.monotonic() - self.started:7.1f}s] {outcome:<7} {step.name} ({seconds:.0f}s)"
        )
        if outcome == "failed" and not self.keep_going:
            self._stop_all()
        return Result(step, outcome, seconds, peak, "; ".join(notes), log_path)


def _terminate(process: subprocess.Popen[bytes], job: int | None) -> str:
    """Stop a step's process and everything it started, and say what went wrong, or ""."""
    with contextlib.suppress(ProcessLookupError, PermissionError):
        if sys.platform != "win32" and hasattr(os, "killpg"):
            os.killpg(process.pid, signal.SIGTERM)
        elif sys.platform == "win32" and job:
            if not _kernel32.TerminateJobObject(job, 1):
                error = ctypes.get_last_error()
                process.terminate()
                return f"Windows refused to end the step's processes (error {error})"
        else:
            process.terminate()
    return ""


def execute(
    decisions: Sequence[Decision],
    *,
    logs: Path,
    root: Path,
    jobs: int,
    keep_going: bool = False,
    context: Context | None = None,
    echo: Callable[[str], None] = lambda _: None,
) -> list[Result]:
    """Run the steps that run, `jobs` at a time, and say how each went.

    Args:
        decisions: What `plan` decided, in order.
        logs: Where each step's output is written, as `<name>.log`.
        root: Where the commands' folders are, the repository's root.
        jobs: How many steps may run at once.
        keep_going: Run every step even after one fails.
        context: What the placeholders stand for.
        echo: Told when each step starts and ends.

    Returns:
        One result per decision, in the same order.
    """
    logs.mkdir(parents=True, exist_ok=True)
    runner = _Runner(root, logs, keep_going, echo)
    context = context or Context()
    results: dict[int, Result] = {
        index: Result(decision.step, "skipped", reason=decision.reason)
        for index, decision in enumerate(decisions)
        if not decision.runs
    }
    pending = [index for index, decision in enumerate(decisions) if decision.runs]

    def work() -> None:
        while True:
            with runner.lock:
                if not pending or runner.stopping.is_set():
                    return
                index = pending.pop(0)
            results[index] = runner.run(decisions[index], context)

    workers = [threading.Thread(target=work) for _ in range(max(1, min(jobs, len(pending))))]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()
    for index in pending:
        results[index] = Result(decisions[index].step, "not run")
    return [results[index] for index in range(len(decisions))]


def exit_code(results: Iterable[Result]) -> int:
    """1 if any step failed, else 0: a skipped step is named, not failed."""
    return 1 if any(result.outcome == "failed" for result in results) else 0


# ---------------------------------------------------------------- the report


def summary(results: Sequence[Result]) -> str:
    """The table: each step, in order, its result, its time and its peak memory."""
    lines = [
        "| Step | Result | Seconds | Peak MiB | Note |",
        "|---|---|---:|---:|---|",
    ]
    for result in results:
        seconds = f"{result.seconds:.1f}" if result.outcome not in {"skipped", "not run"} else ""
        peak = f"{result.peak / 2**20:.0f}" if result.peak else ""
        lines.append(
            f"| {result.step.name} | {result.outcome} | {seconds} | {peak} | {result.reason} |"
        )
    return "\n".join(lines)


def unrun_note(results: Sequence[Result]) -> str:
    """What to name in the pull request's description: every step that did not run."""
    unrun = [result for result in results if result.outcome not in {"passed", "failed"}]
    if not unrun:
        return ""
    lines = ["Not run here, to name in the pull request's description:"]
    lines.extend(f"- `{result.step.name}`: {result.reason or result.outcome}" for result in unrun)
    return "\n".join(lines)


def _reminders(changed: Sequence[str], platform: str) -> list[str]:
    found: list[str] = []
    if platform != "win32":
        found.append(f"Tests on Windows is not replayed: {NOT_REPLAYED['Tests on Windows']}.")
    if any(path == "uv.lock" or path.endswith("package-lock.json") for path in changed):
        found.append(
            "A lockfile changed: Dependency review, a required check, runs on GitHub only."
        )
    return found


# ---------------------------------------------------------------- what changed


def _git(*arguments: str) -> str:
    return subprocess.run(  # noqa: S603 -- git, found on PATH
        ["git", *arguments],  # noqa: S607
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout


def changed_files(base: str) -> list[str]:
    """The files changed since where this branch left `base`, committed or not, and new ones."""
    try:
        start = _git("merge-base", "HEAD", base).strip()
    except subprocess.CalledProcessError:
        start = "HEAD"
    changed = _git("diff", "--name-only", start).splitlines()
    untracked = _git("ls-files", "--others", "--exclude-standard").splitlines()
    return sorted({*changed, *untracked} - {""})


# ---------------------------------------------------------------- Windows, on demand

#: How often, and how long apart, the new run is looked for after it is dispatched.
RUN_POLLS = 20
RUN_POLL_SECONDS = 3.0
WINDOWS_WORKFLOW = "windows.yml"
WINDOWS_STEP = Step(
    name="windows-on-demand",
    checks=("Tests on Windows",),
    commands=(),
    modes=frozenset(),
    what="`windows.yml` on GitHub, on this branch as pushed",
)
#: `gh`, as `ask_windows` calls it: the arguments, and back the status and what it wrote.
Gh = Callable[[list[str]], tuple[int, str]]


def failing_tests(log: str) -> list[str]:
    """The node ids pytest's short summary names as failed, each once, in order."""
    found = re.findall(r"FAILED (\S.*?)(?: - .*)?$", log, re.MULTILINE)
    return list(dict.fromkeys(found))


def _windows_runs(gh: Gh, branch: str) -> list[dict[str, object]]:
    code, listed = gh(
        [
            "run",
            "list",
            "--workflow",
            WINDOWS_WORKFLOW,
            "--branch",
            branch,
            "--event",
            "workflow_dispatch",
            "--limit",
            "20",
            "--json",
            "databaseId,headSha,url",
        ]
    )
    return json.loads(listed or "[]") if code == 0 else []


def ask_windows(
    *,
    tests: Sequence[str],
    extra: str,
    gh: Gh | None,
    branch: str,
    head: str,
    remote: str,
    sleep: Callable[[float], None] = time.sleep,
    echo: Callable[[str], None] = print,
    clock: Callable[[], float] = time.monotonic,
) -> int:
    """Run `windows.yml` on GitHub on this branch, as pushed, and wait for its verdict.

    Nothing is pushed: a branch GitHub does not hold at this commit is said to be, and
    nothing runs.

    Args:
        tests: Test files or node ids; none runs what `Tests on Windows` runs.
        extra: More arguments for pytest.
        gh: Runs `gh`; None when it is not installed.
        branch: The branch checked out.
        head: The commit checked out.
        remote: The commit GitHub holds for the branch; "" when it holds none.
        sleep: Waits between looks for the new run.
        echo: Says what happens.
        clock: Times the run.

    Returns:
        0 if the run passed, 1 otherwise.
    """
    if gh is None:
        echo("gh is not installed: get it from https://cli.github.com, then run gh auth login")
        return 1
    if gh(["auth", "status"])[0] != 0:
        echo("gh is not signed in to GitHub: run gh auth login")
        return 1
    if remote != head:
        where = "has no branch" if not remote else "holds another commit of the branch"
        echo(f"GitHub {where} {branch}: git push -u origin {branch}, then ask again")
        return 1
    seen = {run["databaseId"] for run in _windows_runs(gh, branch)}
    code, said = gh(
        [
            "workflow",
            "run",
            WINDOWS_WORKFLOW,
            "--ref",
            branch,
            "-f",
            f"tests={' '.join(tests)}",
            "-f",
            f"extra_args={extra}",
        ]
    )
    if code != 0:
        echo(said.strip() or f"gh could not dispatch {WINDOWS_WORKFLOW} on {branch}")
        if "not found on the default branch" in said:
            echo(
                f"{WINDOWS_WORKFLOW} is not on main yet: GitHub dispatches a workflow only once "
                "its file is on the default branch"
            )
        return 1
    run: dict[str, object] | None = None
    for _ in range(RUN_POLLS):
        sleep(RUN_POLL_SECONDS)
        run = next(
            (
                found
                for found in _windows_runs(gh, branch)
                if found["databaseId"] not in seen and found["headSha"] == head
            ),
            None,
        )
        if run is not None:
            break
    if run is None:
        echo(
            f"No run of {WINDOWS_WORKFLOW} showed up on {branch} within "
            f"{RUN_POLLS * RUN_POLL_SECONDS:.0f}s: see gh run list --workflow {WINDOWS_WORKFLOW}"
        )
        return 1
    number, url = str(run["databaseId"]), str(run["url"])
    echo(f"Watching {url}")
    began = clock()
    code, _ = gh(["run", "watch", number, "--exit-status", "--interval", "30"])
    outcome = "passed" if code == 0 else "failed"
    if code != 0:
        _, log = gh(["run", "view", number, "--log-failed"])
        failed = failing_tests(log)
        if failed:
            echo("Failed on Windows:")
            echo("\n".join(f"  {name}" for name in failed))
        echo("The end of the failed step's log:")
        echo("\n".join(log.splitlines()[-40:]))
    result = Result(WINDOWS_STEP, outcome, clock() - began, reason=url)
    for line in summary([result]).splitlines():
        echo(line)
    return exit_code([result])


def _real_gh() -> Gh | None:
    """`gh` from `PATH`, its output captured, but a run it watches shown as it goes."""
    found = shutil.which("gh")
    if found is None:
        return None

    def gh(argv: list[str]) -> tuple[int, str]:
        if argv[:2] == ["run", "watch"]:
            return subprocess.run([found, *argv], check=False).returncode, ""  # noqa: S603
        done = subprocess.run(  # noqa: S603 -- gh, found on PATH
            [found, *argv], capture_output=True, text=True, check=False
        )
        return done.returncode, done.stdout + done.stderr

    return gh


def _ask_windows(tests: Sequence[str], extra: str) -> int:
    branch = _git("rev-parse", "--abbrev-ref", "HEAD").strip()
    head = _git("rev-parse", "HEAD").strip()
    listed = _git("ls-remote", "origin", f"refs/heads/{branch}").split()
    if _git("status", "--porcelain", "--untracked-files=no").strip():
        print("Uncommitted changes are not asked about: GitHub runs the branch as pushed.")
    return ask_windows(
        tests=tests,
        extra=extra,
        gh=_real_gh(),
        branch=branch,
        head=head,
        remote=listed[0] if listed else "",
        echo=lambda line: print(line, flush=True),
    )


# ---------------------------------------------------------------- the helpers


def _run(argv: Sequence[str], cwd: Path = ROOT, env: dict[str, str] | None = None) -> int:
    """Run one command of a helper, saying what it is first."""
    print(f"$ {shlex.join(argv)}", flush=True)
    return subprocess.run(argv, cwd=cwd, env=env, check=False).returncode  # noqa: S603


def _first_failure(*codes: Callable[[], int]) -> int:
    for code in codes:
        status = code()
        if status:
            return status
    return 0


def licenses() -> int:
    """`Dependency licenses`: the runtime dependencies only, and the fonts the package vendors."""
    environment = ROOT / STATE / "licenses"
    env = {
        **os.environ,
        "UV_PROJECT_ENVIRONMENT": str(environment),
        "VIRTUAL_ENV": str(environment),
    }
    allowed_file = ROOT / ".github" / "allowed-licenses.txt"
    allowed = ";".join(
        line
        for line in allowed_file.read_text(encoding="utf-8").splitlines()
        if line and not line.startswith("#")
    )
    pins = str(ROOT / STATE / "dev-pins.txt")
    export = ["uv", "export", "--frozen", "--quiet", "--only-dev", "--no-emit-project"]
    return _first_failure(
        lambda: _run(["uv", "sync", "--frozen", "--no-dev", "--all-extras"], env=env),
        lambda: _run([*export, "--output-file", pins]),
        lambda: _run(["uv", "pip", "install", "--constraint", pins, "pip-licenses"], env=env),
        lambda: _run(
            ["uv", "run", "--no-sync", "pip-licenses", "--format=markdown", "--with-urls"], env=env
        ),
        lambda: _run(
            ["uv", "run", "--no-sync", "pip-licenses", f"--allow-only={allowed}"], env=env
        ),
        lambda: _run(
            ["uv", "run", "--no-sync", "python", str(ROOT / "scripts" / "vendored_fonts.py")],
            env=env,
        ),
    )


def _wheel_names(wheel: Path) -> list[str]:
    with zipfile.ZipFile(wheel) as archive:
        return sorted(archive.namelist())


def distributions(folder: Path) -> list[Path]:
    """The sdist and the wheel a build wrote, as CI's `dist/*` finds them: no dotfile."""
    return sorted(path for path in folder.iterdir() if not path.name.startswith("."))


def package() -> int:
    """`Package`: build, `twine check`, the smoke test, the wheel again, the bytes twice.

    The last is `scripts/check_reproducible.py`: the same bytes from two
    builds in two directories, as CI's job runs it.
    """
    with tempfile.TemporaryDirectory(prefix="prepush-package-") as temporary:
        dist = Path(temporary) / "dist"
        status = _run(["uv", "build", "--out-dir", str(dist)])
        if status:
            return status
        wheel, sdist = next(dist.glob("*.whl")), next(dist.glob("*.tar.gz"))
        smoke = Path(temporary) / "smoke"
        smoke.mkdir()
        again = Path(temporary) / "from-sdist"
        status = _first_failure(
            lambda: _run(
                [
                    "uvx",
                    "--from",
                    "twine==6.1.0",
                    "twine",
                    "check",
                    "--strict",
                    *map(str, distributions(dist)),
                ]
            ),
            lambda: _run(
                [
                    "uv",
                    "run",
                    "--no-project",
                    "--with",
                    str(wheel),
                    "python",
                    str(ROOT / "scripts" / "smoke_wheel.py"),
                ],
                cwd=smoke,
            ),
            lambda: _run(["uv", "build", "--wheel", str(sdist), "--out-dir", str(again)]),
            lambda: _run([sys.executable, str(ROOT / "scripts" / "check_reproducible.py")]),
        )
        if status:
            return status
        built, rebuilt = _wheel_names(wheel), _wheel_names(next(again.glob("*.whl")))
        if built != rebuilt:
            print("The wheel built from the sdist differs from the one built from the tree:")
            for name in sorted(set(built) ^ set(rebuilt)):
                print(
                    f"  {'only from the tree' if name in built else 'only from the sdist'}: {name}"
                )
            return 1
        print("The wheel built from the sdist holds the same files.")
        return 0


def _tree(root: Path) -> list[str]:
    """What git would copy: tracked files, and untracked ones not ignored, that exist."""
    listed = subprocess.run(
        ["git", "ls-files", "-co", "--exclude-standard", "-z"],  # noqa: S607
        cwd=root,
        capture_output=True,
        check=True,
    ).stdout.decode("utf-8")
    return sorted(path for path in listed.split("\0") if path and (root / path).is_file())


def copy_tree(root: Path, destination: Path) -> None:
    """Copy the working tree, uncommitted changes included, as a fresh checkout would hold it."""
    for path in _tree(root):
        target = destination / path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(root / path, target, follow_symlinks=False)


def _capped() -> None:
    """In the child, before it runs: the address space CI's `ulimit -v` gives a shard."""
    if sys.platform == "linux":
        import resource  # noqa: PLC0415 -- Linux only

        limit = SHARD_MEMORY_KIB * 1024
        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))


def mutation(shard: str, tests: Sequence[str], max_children: int) -> int:
    """Mutmut's clean run in a copy of the tree, as a shard of CI's or on some test files."""
    with tempfile.TemporaryDirectory(prefix="prepush-mutants-") as temporary:
        copy = Path(temporary) / "tree"
        copy_tree(ROOT, copy)
        if tests:
            argv = [
                sys.executable,
                "scripts/prepush.py",
                "clean-run-tests",
                "--max-children",
                str(max_children),
                *tests,
            ]
        else:
            argv = [
                sys.executable,
                "scripts/mutation.py",
                "clean-run",
                "--shard",
                shard,
                "--max-children",
                str(max_children),
            ]
        print(f"$ {shlex.join(argv)}  (in a copy of the tree)", flush=True)
        preexec = _capped if sys.platform == "linux" else None
        return subprocess.run(argv, cwd=copy, check=False, preexec_fn=preexec).returncode  # noqa: S603


#: A test of a module mutmut mutates (`solve/choice.py`, in the `solve/staging` leg). mutmut stops
#: before its forced-fail test when no selected test reaches a mutant, which a change to tests of
#: scripts or documents alone does; this one is always in the selection, so the step still proves
#: the changed tests pass in the mutants tree.
ANCHOR_TEST = "tests/test_choice.py"


def with_an_anchor(tests: Sequence[str]) -> list[str]:
    """The test files, and `ANCHOR_TEST` if they do not include it."""
    return [*tests] if ANCHOR_TEST in tests else [*tests, ANCHOR_TEST]


def clean_run_tests(tests: Sequence[str], max_children: int) -> int:
    """In a copy of the tree: `mutation.py clean-run`, on these test files alone."""
    import importlib.util  # noqa: PLC0415

    spec = importlib.util.spec_from_file_location("mutation", Path("scripts") / "mutation.py")
    if spec is None or spec.loader is None:
        return 1
    mutation_script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mutation_script)
    pyproject = Path("pyproject.toml")
    text = pyproject.read_text(encoding="utf-8")
    pyproject.write_text(
        mutation_script.for_a_shard(text, with_an_anchor(tests)), encoding="utf-8", newline="\n"
    )
    import mutmut.__main__ as mutmut_main  # noqa: PLC0415 -- it forks

    return mutation_script.clean_run(mutmut_main, max_children)


# ---------------------------------------------------------------- the command


def _max_children() -> int:
    """Mutmut's processes per shard: four shards share the machine."""
    return max(1, min(4, (os.cpu_count() or 4) // SHARDS))


def _display() -> tuple[str, ...]:
    """`xvfb-run -a` on Linux, where VS Code needs a display and has none; nothing elsewhere."""
    if sys.platform == "linux" and shutil.which("xvfb-run"):
        return ("xvfb-run", "-a")
    return ()


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    chosen = parser.add_mutually_exclusive_group()
    chosen.add_argument("--fast", action="store_const", const="fast", dest="mode")
    chosen.add_argument("--full", action="store_const", const="full", dest="mode")
    parser.add_argument("--keep-going", action="store_true", help="run every step after a failure")
    parser.add_argument("--list", action="store_true", help="say what would run, and run nothing")
    parser.add_argument("--jobs", type=int, default=os.cpu_count() or 4, help="steps at once")
    parser.add_argument("--base", default="origin/main", help="what the changes are measured from")
    parser.add_argument("--max-children", type=int, default=_max_children())
    parser.add_argument(
        "--windows",
        nargs="*",
        metavar="TEST",
        help="run windows.yml on GitHub on this branch, as pushed, and wait for it",
    )
    parser.add_argument("--windows-args", default="", help="more arguments for pytest there")
    helpers = parser.add_subparsers(dest="helper")
    helpers.add_parser("licenses", help="the Dependency licenses job")
    helpers.add_parser("package", help="the Package job")
    shard = helpers.add_parser("mutation", help="mutmut's clean run in a copy of the tree")
    shard.add_argument("--shard", default=f"1/{SHARDS}")
    shard.add_argument("--tests", nargs="+", default=[])
    shard.add_argument("--max-children", type=int, default=_max_children())
    tests = helpers.add_parser("clean-run-tests", help=argparse.SUPPRESS)
    tests.add_argument("--max-children", type=int, default=_max_children())
    tests.add_argument("tests", nargs="+")
    return parser.parse_args()


def main() -> int:
    """Run the helper asked for, or plan, run and report the steps."""
    # A Windows pipe is cp1252 by default, which cannot show every failed step's log.
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = _arguments()
    helpers: dict[str | None, Callable[[], int]] = {
        "licenses": licenses,
        "package": package,
        "mutation": lambda: mutation(args.shard, args.tests, args.max_children),
        "clean-run-tests": lambda: clean_run_tests(args.tests, args.max_children),
    }
    if args.helper in helpers:
        return helpers[args.helper]()
    if args.windows is not None:
        return _ask_windows(args.windows, args.windows_args)

    mode = args.mode or "default"
    changed = changed_files(args.base)
    decisions = plan(mode, changed)
    if args.list:
        print(listing(decisions))
        return 0
    print(f"Mode {mode}: {len(changed)} file(s) changed since {args.base}.", flush=True)
    results = execute(
        decisions,
        logs=ROOT / STATE / "logs",
        root=ROOT,
        jobs=args.jobs,
        keep_going=args.keep_going,
        context=Context(max_children=args.max_children, display=_display()),
        echo=lambda line: print(line, flush=True),
    )
    for result in results:
        if result.outcome == "failed" and result.log is not None:
            print(f"\n===== {result.step.name} failed: {result.log.relative_to(ROOT)} =====")
            print(result.log.read_text(encoding="utf-8", errors="replace"), flush=True)
    print()
    print(summary(results))
    note = unrun_note(results)
    for line in ([f"\n{note}"] if note else []) + _reminders(changed, sys.platform):
        print(line)
    return exit_code(results)


if __name__ == "__main__":
    sys.exit(main())
