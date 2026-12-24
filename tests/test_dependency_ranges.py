"""The runtime dependencies are bounded on both sides, and both ends are tested (#440).

The promise is the same bytes from the same release, with dependency versions inside the
declared ranges. A range with a floor only made that promise about versions nobody had
seen: fontTools 4.69 subsets fonts differently from 4.68, and moved every live-text PDF
golden. So each runtime dependency stops before the next minor after the one the goldens
were generated with, which `uv.lock` names; CI compiles the gallery on the lowest and the
latest versions each range allows (`scripts/dependency_ranges.py`), and under Pyodide, whose
builds set the floors (`playground/scripts/pyodide-goldens.ts`).
"""

import importlib.util
import re
import sys
import tomllib
from importlib.metadata import requires, version
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import yaml
from packaging.markers import Marker
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name
from packaging.version import Version

ROOT = Path(__file__).resolve().parents[1]
PYPROJECT: dict[str, Any] = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
LOCK: dict[str, Any] = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
RUNTIME = [Requirement(line) for line in PYPROJECT["project"]["dependencies"]]

FLOORS = {">=", "==", "~=", "==="}
CEILINGS = {"<", "<=", "==", "~=", "==="}


def _locked(name: str) -> Version:
    wanted = canonicalize_name(name)
    (found,) = [
        Version(package["version"])
        for package in LOCK["package"]
        if canonicalize_name(package["name"]) == wanted
    ]
    return found


def _next_minor(of: Version) -> Version:
    return Version(f"{of.major}.{of.minor + 1}")


def _ids(requirement: Requirement) -> str:
    return requirement.name


def test_the_six_runtime_dependencies_are_all_here():
    """None of them supplies font bytes: the shipped faces are Scenet's own files (#435)."""
    names = {canonicalize_name(requirement.name) for requirement in RUNTIME}
    assert names == {
        "pydantic",
        "pyyaml",
        "kiwisolver",
        "shapely",
        "fonttools",
        "numpy",
    }


@pytest.mark.parametrize("requirement", RUNTIME, ids=_ids)
class TestEachRuntimeDependency:
    def test_it_has_a_floor(self, requirement: Requirement):
        assert {spec.operator for spec in requirement.specifier} & FLOORS

    def test_it_has_a_ceiling(self, requirement: Requirement):
        """Floor-only is how a new minor reached a fresh install unseen."""
        assert {spec.operator for spec in requirement.specifier} & CEILINGS

    def test_the_locked_version_is_inside(self, requirement: Requirement):
        assert _locked(requirement.name) in requirement.specifier

    def test_the_next_minor_after_the_locked_one_is_outside(self, requirement: Requirement):
        """A ceiling further off admits a minor no golden was generated with."""
        assert _next_minor(_locked(requirement.name)) not in requirement.specifier

    def test_the_installed_version_is_inside(self, requirement: Requirement):
        """Whatever environment the suite runs in, it compares with goldens it may hold to."""
        assert Version(version(requirement.name)) in requirement.specifier


def test_fonttools_is_held_below_4_69():
    """4.69 moves 68 live-text PDF goldens: raise this on purpose, with the goldens."""
    (fonttools,) = [r for r in RUNTIME if canonicalize_name(r.name) == "fonttools"]
    assert Version("4.68.0") in fonttools.specifier
    assert Version("4.69.0") not in fonttools.specifier


def test_the_comment_says_why():
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    head = text[: text.index("dependencies = [")]
    assert "#440" in head
    assert "update_golden.py" in head


# ---------------------------------------------------------------- both ends, compiled


@pytest.fixture(scope="module")
def ranges() -> ModuleType:
    """Import `scripts/dependency_ranges.py`, which is a script rather than a package module."""
    path = ROOT / "scripts" / "dependency_ranges.py"
    spec = importlib.util.spec_from_file_location("dependency_ranges", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["dependency_ranges"] = module
    spec.loader.exec_module(module)
    return module


def _classifier_pythons() -> list[str]:
    return [
        found.group(1)
        for classifier in PYPROJECT["project"]["classifiers"]
        if (found := re.fullmatch(r"Programming Language :: Python :: (3\.\d+)", classifier))
    ]


class TestBothEnds:
    def test_the_lowest_resolves_each_floor_on_the_oldest_python(self, ranges: ModuleType):
        lowest = ranges.ENDS["lowest"]
        assert lowest.resolution == "lowest-direct"
        assert PYPROJECT["project"]["requires-python"] == f">={lowest.python}"

    def test_the_latest_resolves_each_ceiling_on_the_newest_python(self, ranges: ModuleType):
        latest = ranges.ENDS["latest"]
        assert latest.resolution == "highest"
        assert latest.python == max(_classifier_pythons(), key=Version)

    def test_the_package_is_installed_from_the_tree_not_linked(self, ranges: ModuleType):
        commands = ranges.commands(ranges.ENDS["lowest"], Path("env"))
        install = next(command for command in commands if "install" in command)
        assert "--resolution" in install
        assert "lowest-direct" in install
        assert "-e" not in install
        assert "--editable" not in install

    def test_each_range_is_asked_for_directly(self, ranges: ModuleType):
        """To the wheel alone the ranges are transitive, and `lowest-direct` lowers none."""
        commands = ranges.commands(ranges.ENDS["lowest"], Path("env"))
        install = next(command for command in commands if "install" in command)
        for line in PYPROJECT["project"]["dependencies"]:
            assert line in install

    def test_it_ends_in_the_golden_check(self, ranges: ModuleType):
        *_, check = ranges.commands(ranges.ENDS["latest"], Path("env"))
        assert check[-2:] == ("scripts/update_golden.py", "--check")

    def test_ci_runs_both(self):
        workflow = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))
        job = workflow["jobs"]["dependency-ranges"]
        assert sorted(job["strategy"]["matrix"]["end"]) == ["latest", "lowest"]
        runs = " ".join(step.get("run", "") for step in job["steps"])
        assert "uv run python scripts/dependency_ranges.py ${{ matrix.end }}" in runs

    def test_ci_runs_the_goldens_under_pyodide(self):
        workflow = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))
        runs = [step.get("run", "") for step in workflow["jobs"]["typescript"]["steps"]]
        assert any("npm run goldens" in run for run in runs)


# ---------------------------------------------------------------- the documentation toolchain


def _locked_on(name: str, python: str) -> Version:
    """The version of a development dependency that CPython of one release installs."""
    environment = {
        "python_full_version": f"{python}.0",
        "python_version": python,
        "platform_python_implementation": "CPython",
    }
    (found,) = [
        Version(package["version"])
        for package in LOCK["package"]
        if package["name"] == name
        and any(
            Marker(marker).evaluate(environment)
            for marker in package.get("resolution-markers", ['python_version >= "3"'])
        )
    ]
    return found


class TestDocutilsIsPatched:
    """Both advisories are fixed in docutils 0.23.1 (GHSA-c3cf-rq9c-2hg9, GHSA-v94f-35v7-v735).

    Sphinx 9.2, which admits it, has dropped Python 3.12, and every Sphinx for 3.12 stops
    below docutils 0.23. `[tool.uv] override-dependencies` lifts that cap, so that the 3.12
    job keeps running every test that reads the documentation.
    """

    def test_no_resolution_holds_a_vulnerable_one(self):
        locked = [Version(p["version"]) for p in LOCK["package"] if p["name"] == "docutils"]
        assert locked
        assert all(found >= Version("0.23.1") for found in locked), locked

    def test_the_documentation_is_built_with_a_sphinx_that_admits_it(self):
        """The published site is built on `.python-version`, which gets Sphinx 9.2 or later."""
        python = (ROOT / ".python-version").read_text(encoding="utf-8").strip()
        assert _locked_on("sphinx", python) >= Version("9.2")

    def test_only_a_sphinx_below_9_2_has_a_docutils_outside_its_own_range(self):
        """What the installed Sphinx declares, against the docutils beside it.

        On the Python that builds the site it is inside; on 3.12 it is not, which is the
        override at work.
        """
        (declared,) = [
            requirement.specifier
            for requirement in map(Requirement, requires("sphinx") or [])
            if requirement.name == "docutils"
        ]
        inside = Version(version("docutils")) in declared
        assert inside == (Version(version("sphinx")) >= Version("9.2"))

    def test_the_override_goes_when_no_sphinx_needs_it(self):
        """Once 3.12 is dropped, every locked Sphinx admits the fix: remove the override then."""
        overridden = [
            line
            for line in PYPROJECT["tool"]["uv"].get("override-dependencies", [])
            if Requirement(line).name == "docutils"
        ]
        sphinxes = [Version(p["version"]) for p in LOCK["package"] if p["name"] == "sphinx"]
        capped = any(found < Version("9.2") for found in sphinxes)
        assert bool(overridden) == capped
