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


def setup_uv_steps() -> list[tuple[str, str | None]]:
    """(where, the `with.version` input) of each `astral-sh/setup-uv` step."""
    out: list[tuple[str, str | None]] = []
    for path in FILES:
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
        for number, step in enumerate(_steps(document), start=1):
            if str(step.get("uses", "")).startswith("astral-sh/setup-uv@"):
                version = (step.get("with") or {}).get("version")
                out.append(
                    (f"{path.name} step {number}", None if version is None else str(version))
                )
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
    # The reader this test replaces took any `version:` line; only `with.version` pins.
    document = yaml.safe_load(
        "jobs:\n  a:\n    steps:\n      - uses: astral-sh/setup-uv@abc\n"
        "        env:\n          version: '0.13.10'\n"
    )
    (step,) = _steps(document)
    assert (step.get("with") or {}).get("version") is None


def test_ci_checks_the_lockfile_is_current():
    ci = yaml.safe_load((GITHUB / "workflows" / "ci.yml").read_text(encoding="utf-8"))
    runs = [str(s.get("run", "")) for s in _steps(ci)]
    assert any("uv lock --check" in r for r in runs)
