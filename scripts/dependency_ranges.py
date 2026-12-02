"""Compile the gallery on the lowest or the latest dependencies the ranges allow (#440).

The promise is the same bytes from the same release, with dependency versions inside the
ranges `pyproject.toml` declares. `uv.lock` pins one point inside them, and every other
job tests that point alone. This tests the two ends: a fresh environment, the wheel built
from the tree, the runtime dependencies resolved to each floor on the oldest Python, or to
the newest version under each ceiling on the newest, and `scripts/update_golden.py --check`
run against it -- every Core, every SVG and PDF digest, every finding.

    uv run python scripts/dependency_ranges.py lowest
    uv run python scripts/dependency_ranges.py latest

A red run names the goldens that moved. Either a range admits a version that writes other
bytes, and its end moves past it, or the difference is real and the promise is narrowed in
docs/reference/api/guarantees.md. docs/maintainer/dependencies.md says which, and how.
"""

import argparse
import subprocess
import sys
import tempfile
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class End:
    """One end of the ranges.

    Attributes:
        python: The interpreter it is resolved for and run on.
        resolution: What uv resolves each direct dependency to: `lowest-direct`, its floor;
            `highest`, the newest version its ceiling admits.
    """

    python: str
    resolution: str


#: The floors on the oldest Python the package supports, which is where an old build is
#: likeliest to lack a wheel; the ceilings on the newest. tests/test_dependency_ranges.py
#: holds both to `pyproject.toml`.
ENDS = {
    "lowest": End(python="3.12", resolution="lowest-direct"),
    "latest": End(python="3.14", resolution="highest"),
}


def _project() -> dict[str, Any]:
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]


def requirements() -> list[str]:
    """The runtime dependencies as `pyproject.toml` declares them, ranges and all."""
    return [str(line) for line in _project()["dependencies"]]


def _python(environment: Path) -> Path:
    if sys.platform == "win32":
        return environment / "Scripts" / "python.exe"
    return environment / "bin" / "python"


def commands(end: End, environment: Path) -> list[tuple[str, ...]]:
    """What testing one end runs, in order, from the repository's root.

    The package is built and installed as a wheel rather than linked to the tree: an
    editable install would test the source and the declared ranges, never what a user
    gets.

    Args:
        end: Which end.
        environment: An empty folder, which becomes the virtual environment.

    Returns:
        Each command's arguments.
    """
    dist = environment / "dist"
    python = str(_python(environment))
    # Named by its path: by name alone, `lowest-direct` would take the oldest Scenet on PyPI.
    wheel = dist / f"scenet-{_project()['version']}-py3-none-any.whl"
    return [
        ("uv", "venv", "--quiet", "--python", end.python, str(environment)),
        ("uv", "build", "--wheel", "--quiet", "--out-dir", str(dist), str(ROOT)),
        (
            "uv",
            "pip",
            "install",
            "--quiet",
            "--python",
            python,
            "--resolution",
            end.resolution,
            str(wheel),
            # Named again beside the wheel, because `lowest-direct` lowers only what it is
            # asked for directly: to the wheel alone they are transitive, and come out newest.
            *requirements(),
        ),
        # What was compared with, so that a red run says which versions disagreed.
        ("uv", "pip", "list", "--python", python),
        # Isolated, so that nothing but the wheel just installed can be imported as scenet.
        (python, "-I", "scripts/update_golden.py", "--check"),
    ]


def run(end: End) -> int:
    """Test one end in a temporary environment.

    Args:
        end: Which end.

    Returns:
        0 if every golden matched, else the exit status of the first command that failed.
    """
    with tempfile.TemporaryDirectory(prefix="scenet-ranges-") as folder:
        for command in commands(end, Path(folder) / "env"):
            print("$", " ".join(command), flush=True)
            status = subprocess.run(command, cwd=ROOT, check=False).returncode  # noqa: S603 -- uv, and the interpreter it made
            if status:
                return status
    return 0


def main(argv: list[str] | None = None) -> int:
    """Test the end named on the command line."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("end", choices=sorted(ENDS))
    return run(ENDS[parser.parse_args(argv).end])


if __name__ == "__main__":
    sys.exit(main())
