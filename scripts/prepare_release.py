"""Prepare a release: set its version everywhere, and gather its changelog.

    uv run python scripts/prepare_release.py 0.18.0
    uv run python scripts/prepare_release.py 1.0.0rc1 2027-01-05

The date is the day of the release pull request, in UTC: today unless given. Every place is
read and checked before the first is written, so it changes them all or none. It tags,
publishes and commits nothing; docs/maintainer/releasing.md says what follows.

A release candidate, `1.0.0rc1`, is not the latest release. It gets its version and its
changelog section; what a reader installs, and what is marked not yet released, stay as they
were. What it brings is since 1.0, its release's number, all the same.
"""

import argparse
import re
import subprocess
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import changelog_entries
from site_versions import Version

ROOT = Path(__file__).resolve().parent.parent

HOW_TO = "docs/howto/build_in_ci.md"
STATUS = "docs/explanation/status.md"
CLI_PAGE = "docs/reference/cli.md"
#: The release each name, key, option and diagnostic is said to have come in.
SINCE = (
    "docs/reference/api/since.toml",
    "docs/reference/language/since.toml",
    "docs/reference/cli.since.toml",
    "docs/reference/diagnostics.since.toml",
)
#: What writes the pages that show those releases; `build_spec.py` last, which copies them.
GENERATORS = (
    "build_api_pages.py",
    "build_language_pages.py",
    "build_diagnostics.py",
    "build_spec.py",
)
NOT_YET = ", not yet released"


class ReleaseError(ValueError):
    """A version that cannot be released, or a file that lost the place a release writes."""


def npm_version(version: Version) -> str:
    """The version as npm and the VS Code packager take it: `1.0.0rc1` is `1.0.0-rc.1`.

    Example:
        >>> from scripts.prepare_release import npm_version
        >>> from scripts.site_versions import Version
        >>> npm_version(Version.parse("1.0.0rc1"))
        '1.0.0-rc.1'
    """
    final = f"{version.major}.{version.minor}.{version.patch}"
    return f"{final}-rc.{version.candidate}" if version.is_candidate else final


def _read(root: Path, name: str) -> str:
    try:
        return (root / name).read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise ReleaseError(f"{name}: cannot be read") from error


def _set(name: str, text: str, pattern: str, value: str, count: int | None = None) -> str:
    """`text` with `value` between the two groups of every match of `pattern`.

    Raises:
        ReleaseError: It does not match `count` times, or, with no count, at all.
    """
    written, found = re.subn(pattern, lambda match: f"{match[1]}{value}{match[2]}", text)
    if found != count if count is not None else not found:
        expected = "at least one" if count is None else str(count)
        raise ReleaseError(f"{name}: expected its version in {expected} place(s), found {found}")
    return written


def _versions(root: Path, old: Version, new: Version) -> dict[str, str]:
    """Every file that says which version this is, saying `new`."""
    was = re.escape(str(old))
    was_npm = re.escape(npm_version(old))
    places = {
        "pyproject.toml": (rf'(?m)^(\[project\]\n(?:(?!\[).*\n)*?version = "){was}(")', 1),
        "uv.lock": (rf'(\nname = "scenet"\nversion = "){was}(")', 1),
        "server.json": (rf'("version": "){was}(")', 2),
        "editor/package.json": (rf'(?m)^(  "version": "){was_npm}(")', 1),
        "editor/package-lock.json": (rf'("name": "scenet",\s+"version": "){was_npm}(")', 2),
    }
    written: dict[str, str] = {}
    for name, (pattern, count) in places.items():
        value = npm_version(new) if name.startswith("editor/") else str(new)
        written[name] = _set(name, _read(root, name), pattern, value, count)
    return written


def _how_to(root: Path, new: Version) -> str:
    """The CI how-to, installing `new` and saying it was checked with it."""
    text = _set(HOW_TO, _read(root, HOW_TO), r"(scenet==)[\w.+-]*\w()", str(new))
    return _set(HOW_TO, text, r"(Last checked with Scenet )[\w.+-]*\w()", str(new), 1)


def _previous(changelog: str, new: Version) -> Version:
    """The newest final release the CHANGELOG has, other than the one being made."""
    for found in re.findall(r"^## \[(\d+\.\d+\.\d+)\]", changelog, re.MULTILINE):
        release = Version.parse(found)
        if release != new:
            return release
    raise ReleaseError("CHANGELOG.md: no earlier release")


def _releases_in(root: Path, new: Version) -> tuple[dict[str, str], str | None]:
    """What a release or its candidate does to the releases the documentation names.

    What is new since the last release is said to come in the next minor one, `0.18`, and
    on the status page to be not yet released. If it comes in another after all, `1.0`, or
    `0.17` in a patch release, the number follows, for a candidate too. The mark goes with
    the final release only.

    Returns:
        The files that change, and the number this release does not have, if there is one.
    """
    previous = _previous(_read(root, "CHANGELOG.md"), new)
    expected = f"{previous.major}.{previous.minor + 1}"
    skipped = expected if new.minor_name != expected else None
    written: dict[str, str] = {}
    status = _read(root, STATUS)
    if skipped:
        for name in SINCE:
            text = _read(root, name)
            written[name] = text.replace(f'= "{skipped}"\n', f'= "{new.minor_name}"\n')
        page = _read(root, CLI_PAGE)
        written[CLI_PAGE] = page.replace(f"*Since {skipped}.*", f"*Since {new.minor_name}.*")
        status = status.replace(f"| {skipped}{NOT_YET} |", f"| {new.minor_name}{NOT_YET} |")
    if not new.is_candidate:
        status = status.replace(f"| {new.minor_name}{NOT_YET} |", f"| {new.minor_name} |")
    written[STATUS] = status
    changed = {name: text for name, text in written.items() if text != _read(root, name)}
    return changed, skipped


def _still_naming(root: Path, number: str) -> list[str]:
    """Each line of a reader's page that still names a release what is new does not come in."""
    pages = [root / "README.md", *sorted((root / "docs").rglob("*.md"))]
    said = re.compile(rf"(?<![\d.]){re.escape(number)}(?![\d])")
    found: list[str] = []
    for page in pages:
        name = page.relative_to(root).as_posix()
        if not page.is_file() or "_build" in page.parts or name.startswith("docs/maintainer/"):
            continue
        lines = page.read_text(encoding="utf-8").splitlines()
        found += [f"{name}:{at}: {line}" for at, line in enumerate(lines, 1) if said.search(line)]
    return found


def _regenerate(root: Path) -> None:
    """Write the pages that show which release each thing came in."""
    for script in GENERATORS:
        subprocess.run(  # noqa: S603 -- this interpreter, running this project's scripts
            [sys.executable, str(root / "scripts" / script)], cwd=root, check=True
        )


def prepare(root: Path, text: str, date: str, regenerate: Callable[[Path], None]) -> None:
    """Make the checkout at `root` the release `text`.

    Raises:
        ReleaseError: The version cannot be released, or a file cannot take it, and nothing
            is written; or the rest is done and the generated pages could not be written.
        changelog_entries.EntryError: The changelog cannot be gathered.
    """
    try:
        new = Version.parse(text)
    except ValueError:
        new = None
    if new is None or str(new) != text:  # the tag is `v` and these very characters
        raise ReleaseError(f"{text}: a version is written as 1.2.3, or 1.2.3rc1")

    said = re.search(r'(?m)^version = "([^"]*)"$', _read(root, "pyproject.toml"))
    if said is None:
        raise ReleaseError("pyproject.toml: no version")
    old = Version.parse(said[1])
    if new < old:
        raise ReleaseError(f"{text}: below {old}, the version of this checkout")

    written = _versions(root, old, new)
    releases, skipped = _releases_in(root, new)
    written.update(releases)
    if not new.is_candidate:
        written[HOW_TO] = _how_to(root, new)

    changelog_entries.release(root, text, date)  # the last check, and the first write
    for name, content in written.items():
        (root / name).write_bytes(content.encode("utf-8"))

    if skipped:
        try:  # even where this run renumbered nothing: an earlier one may have stopped here
            regenerate(root)
        except subprocess.CalledProcessError as error:
            raise ReleaseError(
                "the generated pages are not written. Run `uv sync --all-groups`, then run the "
                "same command again"
            ) from error
        left = _still_naming(root, skipped)
        if left:
            print(f"These lines still name {skipped}; this release is {new.minor_name}:")
            print("\n".join(f"  {line}" for line in left))


def main(
    argv: list[str] | None = None,
    *,
    root: Path = ROOT,
    regenerate: Callable[[Path], None] = _regenerate,
) -> int:
    """Prepare one release; 1, with the reason on stderr, when it cannot."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("version", help="without a leading v: 0.18.0, or 1.0.0rc1")
    parser.add_argument(
        "date",
        nargs="?",
        default=datetime.now(UTC).date().isoformat(),
        help="the day of the release pull request, in UTC (default: today)",
    )
    args = parser.parse_args(argv)
    try:
        prepare(root, args.version, args.date, regenerate)
    except (ReleaseError, changelog_entries.EntryError) as error:
        print(f"::error::{error}", file=sys.stderr)
        return 1
    print(
        f"\nPrepared {args.version}. Read its section of CHANGELOG.md and write its opening, "
        "then: uv sync --all-groups && uv run pytest"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
