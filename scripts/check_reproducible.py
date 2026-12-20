"""Build the wheel and the sdist twice, in two directories, and compare the bytes (#400).

    uv run python scripts/check_reproducible.py

Determinism is a rule for what the compiler writes, and this holds the artefacts to it. The
tree is copied (what git tracks, and what it would track) into two directories of different
names and depths, at different times, each is built with `uv build`, and `SOURCE_DATE_EPOCH`
is the time of the last commit. It proves that the build does not depend on the folder it ran
in or on the time the copy was made; it does not say how a release is built. Nothing is built
in the tree itself. The exit status is 1 if the two builds differ in a byte, or if either wrote
no wheel or no sdist.

This needs only the standard library, `git` and `uv`.
"""

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Mapping
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

#: A build: the source tree, the directory to write into, and `SOURCE_DATE_EPOCH`.
Builder = Callable[[Path, Path, str], None]


def _git(root: Path, *args: str) -> bytes:
    git = shutil.which("git")
    if git is None:
        raise SystemExit("git is needed to know what the build reads and when it was committed")
    return subprocess.run(  # noqa: S603 -- git, found on the path, in the repository
        [git, *args], cwd=root, check=True, capture_output=True
    ).stdout


def source_date_epoch(root: Path) -> str:
    """The time of the last commit, in whole seconds, for `SOURCE_DATE_EPOCH`."""
    return _git(root, "log", "-1", "--format=%ct").decode().strip()


def copy_tree(root: Path, destination: Path) -> None:
    """Copy what a build would read: every file git tracks or would, and not `.git`."""
    names = _git(root, "ls-files", "--cached", "--others", "--exclude-standard", "-z")
    for raw in sorted(set(names.split(b"\0")) - {b""}):
        name = raw.decode()
        source = root / name
        # A file deleted since the last commit is still listed by `--cached`.
        if not source.is_file():
            continue
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        # Not `copy2`: the copy's times are the time of copying, so the two differ.
        shutil.copy(source, target)


def uv_build(source: Path, out: Path, epoch: str) -> None:
    """Build the sdist and the wheel of `source` into `out`, as `uv build` does."""
    uv = shutil.which("uv")
    if uv is None:
        raise SystemExit("uv builds the distributions: it is needed here")
    subprocess.run(  # noqa: S603 -- uv, found on the path, building a copy of this repository
        [uv, "build", "--quiet", "--out-dir", str(out), str(source)],
        check=True,
        env={**os.environ, "SOURCE_DATE_EPOCH": epoch},
    )


def digests(folder: Path) -> dict[str, str]:
    """The SHA-256 of each distribution in `folder`, by name; `uv` writes a dotfile beside them."""
    return {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(folder.iterdir())
        if path.is_file() and not path.name.startswith(".")
    }


def differences(first: Mapping[str, str], second: Mapping[str, str]) -> list[str]:
    """What differs between two builds' digests, one line per file, in name order."""
    found: list[str] = []
    for name in sorted(first.keys() | second.keys()):
        if name not in second:
            found.append(f"{name}: only the first build wrote it")
        elif name not in first:
            found.append(f"{name}: only the second build wrote it")
        elif first[name] != second[name]:
            found.append(f"{name}: the bytes differ")
    return found


def check(root: Path, build: Builder) -> list[str]:
    """Build twice from copies of `root` in two different places; what differs, or `[]`."""
    epoch = source_date_epoch(root)
    with tempfile.TemporaryDirectory(prefix="scenet-reproducible-") as temporary:
        base = Path(temporary)
        # Different names and different depths: a build that records where it ran differs.
        places = (base / "one" / "scenet", base / "two" / "nested" / "checkout-of-scenet")
        results: list[dict[str, str]] = []
        for number, place in enumerate(places):
            copy_tree(root, place)
            out = base / f"out-{number}"
            out.mkdir()
            build(place, out, epoch)
            results.append(digests(out))
    missing = [
        f"{kind}: a build wrote no {kind}, so there is nothing to compare"
        for kind, suffix in (("wheel", ".whl"), ("sdist", ".tar.gz"))
        for names in results
        if not any(name.endswith(suffix) for name in names)
    ]
    return sorted(set(missing)) or differences(*results)


def main() -> int:
    """Check this repository, and say each distribution's digest when they agree."""
    findings = check(ROOT, uv_build)
    for line in findings:
        print(f"NOT REPRODUCIBLE  {line}", file=sys.stderr)
    if not findings:
        print("Two builds, in two directories, wrote the same bytes.")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
