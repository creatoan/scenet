"""CI runs one uv release, and the lockfile is checked (#400).

A local uv once rewrote the `revision` line of `uv.lock` and broke a release (#342): two uv
versions disagreed about the lockfile. Every `astral-sh/setup-uv` step installs the same exact
release, so CI cannot drift, and `uv lock --check` in CI fails when `uv.lock` is not current.
The workflows are the source of the exact version. `pyproject.toml` holds only a floor, because
Dependabot runs its own uv and refuses a project whose `required-version` it does not satisfy.
This test fails when a step is unpinned or differs from the others, or when the pin falls below
the floor.
"""

import re
import tomllib
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
GITHUB = ROOT / ".github"
FILES = sorted(
    [*GITHUB.glob("workflows/*.y*ml"), *GITHUB.glob("actions/**/action.y*ml")],
)
FLOOR = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["uv"][
    "required-version"
]


def _steps(document: Any) -> list[dict[str, Any]]:
    """Every step of every job, and of a composite action."""
    found: list[dict[str, Any]] = []
    if not isinstance(document, dict):
        return found
    for job in (document.get("jobs") or {}).values():
        found.extend(s for s in job.get("steps") or [] if isinstance(s, dict))
    runs = document.get("runs")
    if isinstance(runs, dict):
        found.extend(s for s in runs.get("steps") or [] if isinstance(s, dict))
    return found


def pins_in(document: Any) -> list[str | None]:
    """The `with.version` input of each `astral-sh/setup-uv` step of one parsed document."""
    out: list[str | None] = []
    for step in _steps(document):
        if str(step.get("uses", "")).startswith("astral-sh/setup-uv@"):
            version = (step.get("with") or {}).get("version")
            out.append(None if version is None else str(version))
    return out


def setup_uv_steps() -> list[tuple[str, str | None]]:
    """(where, the `with.version` input) of each `astral-sh/setup-uv` step."""
    out: list[tuple[str, str | None]] = []
    for path in FILES:
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
        out.extend((path.name, version) for version in pins_in(document))
    return out


def _tuple(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def test_there_are_setup_uv_steps_to_check():
    assert len(setup_uv_steps()) >= 20


def test_every_step_pins_an_exact_version():
    bad = [
        (w, v) for w, v in setup_uv_steps() if v is None or not re.fullmatch(r"\d+\.\d+\.\d+", v)
    ]
    assert not bad, f"setup-uv needs `with: version: X.Y.Z`: {bad}"


def test_every_step_pins_the_same_version():
    versions = {v for _, v in setup_uv_steps()}
    assert len(versions) == 1, f"setup-uv steps disagree: {sorted(versions, key=str)}"


def test_the_pin_satisfies_the_floor_in_pyproject():
    match = re.fullmatch(r">=(\d+\.\d+(?:\.\d+)?)", FLOOR)
    assert match, f"[tool.uv] required-version must be a floor like '>=0.13', not {FLOOR!r}"
    (pin,) = {v for _, v in setup_uv_steps()}
    assert pin is not None
    floor = _tuple(match.group(1))
    assert _tuple(pin)[: len(floor)] >= floor


def test_a_version_in_env_does_not_count():
    # Only `with.version` pins; the same key under `env:` must read as unpinned.
    document = yaml.safe_load(
        "jobs:\n  a:\n    steps:\n      - uses: astral-sh/setup-uv@abc\n"
        "        env:\n          version: '0.13.10'\n"
    )
    assert pins_in(document) == [None]


def test_a_version_under_with_counts():
    document = yaml.safe_load(
        "jobs:\n  a:\n    steps:\n      - uses: astral-sh/setup-uv@abc\n"
        "        with:\n          version: '0.13.10'\n"
    )
    assert pins_in(document) == ["0.13.10"]


def test_ci_checks_the_lockfile_is_current():
    ci = yaml.safe_load((GITHUB / "workflows" / "ci.yml").read_text(encoding="utf-8"))
    checks = [s for s in _steps(ci) if str(s.get("run", "")).strip() == "uv lock --check"]
    assert len(checks) == 1
    # It runs once, like Format and Lint: on one leg of the matrix, and on no other condition.
    assert checks[0].get("if") == "matrix.python == '3.14'"


# The `revision` line of uv.lock is what a different uv rewrote in #342, and `uv lock --check`
# does not notice it. The value the pinned uv writes sits here; Dependabot's uv (0.13.7 when
# this was written) writes the same one. Bump it together with the pin, when a uv release
# changes it.
LOCK_REVISION = 5


def test_the_lockfile_revision_is_the_one_the_pinned_uv_writes():
    lock = (ROOT / "uv.lock").read_text(encoding="utf-8")
    match = re.search(r"^revision = (\d+)$", lock, re.MULTILINE)
    assert match, "uv.lock has no revision line"
    assert int(match.group(1)) == LOCK_REVISION
