"""Gather the changelog entries that pull requests leave in `changelog.d/`.

Each pull request writes its entry in a file of its own, `changelog.d/<what-it-is>.<kind>.md`, so
that two open pull requests never edit the same lines of CHANGELOG.md; `changelog.d/README.md`
says what goes in one. At release they are gathered into CHANGELOG.md, verbatim, and removed.

    uv run python scripts/changelog_entries.py check              # every file can be gathered
    uv run python scripts/changelog_entries.py show               # Unreleased, with them in it
    uv run python scripts/changelog_entries.py release 0.2.0 2026-08-23
    uv run python scripts/changelog_entries.py check --released   # nothing is left, before tagging

A release candidate, `1.0.0rc1`, gets a section of its own, the notes of its GitHub release.
The final release takes the sections of its candidates into its own, so that its notes say
everything since the release before. The links at the foot of CHANGELOG.md are written with the
sections, one for each version.

`scripts/prepare_release.py` runs `release` with the rest of what a release changes.

Standard library only: the documentation build loads it too, to show the pending entries under
Unreleased in "What's new".
"""

import argparse
import datetime
import itertools
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

#: A file name's kind, and the section it goes to, in the sections' order.
KINDS = {
    "added": "Added",
    "breaking": "Changed (breaking)",
    "changed": "Changed",
    "deprecated": "Deprecated",
    "removed": "Removed",
    "fixed": "Fixed",
    "security": "Security",
    "known-limitations": "Known limitations",
}
#: The one kind with no section of its own: prose that opens the version's notes.
UPGRADING = "upgrading"
#: Every section Unreleased may already hold, in order. "Upgrading" was written as one once.
SECTIONS = (*list(KINDS.values())[:-1], "Upgrading", KINDS["known-limitations"])

#: What a release leaves under Unreleased, for a reader of the file on GitHub.
POINTER = (
    "Entries not yet released are in "
    "[`changelog.d/`](https://github.com/creatoan/scenet/tree/main/changelog.d), and gathered in "
    "the development site's "
    "[What's new](https://creatoan.github.io/scenet/dev/explanation/whats_new.html)."
)

_NAME = re.compile(rf"[a-z0-9]+(?:-[a-z0-9]+)*\.({'|'.join([*KINDS, UPGRADING])})\.md")
_HEADING = re.compile(r"^\s*#{1,6}(\s|$)", re.MULTILINE)
_UNRELEASED = "## [Unreleased]\n"
#: A release, or a release candidate of one.
_VERSION = r"\d+\.\d+\.\d+(?:rc[1-9]\d*)?"
#: The links at the foot, from Unreleased's: its address, then one line for each version.
_FOOT = re.compile(
    r"^\[Unreleased\]: (\S+)/compare/\S+\.\.\.HEAD\n(?:\[\d[^\]\n]*\]: \S+\n)*", re.MULTILINE
)


class EntryError(ValueError):
    """A file or a section that cannot be gathered without losing or misplacing text."""


def _pending(folder: Path) -> list[Path]:
    """The entry files, by name.

    A dot file, which a file manager leaves, is not one; a hidden Markdown file is listed, to be
    refused rather than left out.
    """
    if not folder.is_dir():
        return []
    found = [
        p
        for p in folder.iterdir()
        if p.name != "README.md" and (p.suffix == ".md" or not p.name.startswith("."))
    ]
    return sorted(found, key=lambda path: path.name)


def _read(path: Path) -> tuple[str, str]:
    """One file's kind, and its text without the final newline."""
    named = _NAME.fullmatch(path.name)
    if named is None:
        kinds = ", ".join([*KINDS, UPGRADING])
        raise EntryError(f"{path.name}: the name is <what-it-is>.<kind>.md, a kind of {kinds}")
    kind = named.group(1)
    if not path.is_file():  # a folder, or a link to nothing
        raise EntryError(f"{path.name}: not a file")
    try:
        text = path.read_bytes().decode("utf-8")
    except UnicodeDecodeError as error:
        raise EntryError(f"{path.name}: not UTF-8") from error
    if "\r" in text:
        raise EntryError(f"{path.name}: a carriage return; end lines with a newline alone")
    if not text.strip():
        raise EntryError(f"{path.name}: empty")
    if not text.endswith("\n") or text.endswith("\n\n"):
        raise EntryError(f"{path.name}: ends with exactly one newline")
    if text.startswith("\n"):
        raise EntryError(f"{path.name}: starts with a blank line")
    if _HEADING.search(text):
        raise EntryError(f"{path.name}: a heading; the file name says the section")
    text = text.removesuffix("\n")
    first, *rest = text.split("\n")
    if kind != UPGRADING and (
        not first.startswith("- ") or any(line and not line.startswith("  ") for line in rest)
    ):
        raise EntryError(f"{path.name}: one entry, starting `- `, its next lines indented two")
    return kind, text


def entries(folder: Path) -> dict[str, list[str]]:
    """The pending entries of each kind, in the order of their file names.

    Raises:
        EntryError: A file cannot be gathered; the message names it.
    """
    found: dict[str, list[str]] = {}
    for path in _pending(folder):
        kind, text = _read(path)
        found.setdefault(kind, []).append(text)
    return found


def _sections(body: str) -> tuple[str, dict[str, str]]:
    """The lines before a body's first section, and the text of each section."""
    opening, *parts = re.split(r"^### ", body.replace(POINTER, ""), flags=re.MULTILINE)
    written: dict[str, str] = {}
    for part in parts:
        title, _, text = part.partition("\n")
        if title not in SECTIONS or title in written:
            raise EntryError(f"CHANGELOG.md: a section `### {title}` unknown, or there twice")
        written[title] = text.strip("\n")
    return opening.strip("\n"), written


def _merged(found: dict[str, list[str]], *bodies: str) -> str:
    """A version's notes: what the `bodies` already hold, with `found` added by section."""
    parsed = [_sections(body) for body in bodies]
    merged = [text for text in (*found.get(UPGRADING, []), *(o for o, _ in parsed)) if text]
    added = {title: found.get(kind, []) for kind, title in KINDS.items()}
    for title in SECTIONS:
        written = [sections.get(title, "") for _, sections in parsed]
        lines = [text for text in (*written, *added.get(title, [])) if text]
        if lines:
            merged.append(f"### {title}\n\n" + "\n".join(lines))
    return "\n\n".join(merged)


def _order(version: str) -> tuple[int, ...]:
    """A version's place among versions: a candidate comes before its release."""
    release, _, candidate = version.partition("rc")
    return (*(int(part) for part in release.split(".")), int(candidate or sys.maxsize))


def _first_section(text: str) -> tuple[str, str]:
    """The body of the version at the head of `text`, and the versions after it."""
    _, _, after = text.partition("\n")
    next_one = re.search(r"^## \[", after, re.MULTILINE)
    start = next_one.start() if next_one else len(after)
    return after[:start], after[start:]


def _split(text: str) -> tuple[str, str, str]:
    """What precedes Unreleased, its body, and the released versions."""
    head, heading, rest = text.partition(_UNRELEASED)
    if not heading:
        raise EntryError("CHANGELOG.md: no `## [Unreleased]` heading")
    older = re.search(r"^## \[", rest, re.MULTILINE)
    start = older.start() if older else len(rest)
    return head, rest[:start], rest[start:]


def shown(text: str, folder: Path) -> str:
    """CHANGELOG.md as the documentation shows it: the pending entries under Unreleased."""
    found = entries(folder)
    if not found or _UNRELEASED not in text:
        return text
    head, body, older = _split(text)
    return f"{head}{_UNRELEASED}\n{_merged(found, body)}\n\n{older}"


def _linked(text: str) -> str:
    """CHANGELOG.md with the links at its foot written from its headings.

    Each version links what it changed since the one below it, and Unreleased what has changed
    since the newest.
    """
    foot = _FOOT.search(text)
    if foot is None:
        return text
    site = foot[1]
    versions = re.findall(rf"^## \[({_VERSION})\]", text, re.MULTILINE)
    links = [f"[Unreleased]: {site}/compare/v{versions[0]}...HEAD"]
    links += [
        f"[{newer}]: {site}/compare/v{older}...v{newer}"
        for newer, older in itertools.pairwise(versions)
    ]
    links.append(f"[{versions[-1]}]: {site}/releases/tag/v{versions[-1]}")
    return text[: foot.start()] + "".join(f"{link}\n" for link in links) + text[foot.end() :]


def _check_date(date: str, older: str) -> None:
    """Refuse a date the calendar lacks, or one before the newest release's in `older`."""
    try:  # `fromisoformat` alone takes `20260823` too
        day = datetime.date.fromisoformat(date).isoformat()
    except ValueError:
        day = None
    if day != date:
        raise EntryError(f"{date}: a date is a day of the calendar, written as 2026-08-23")
    newest = re.match(r"## \[[^\]]*\] - (\d{4}-\d{2}-\d{2})", older)
    if newest and date < newest[1]:
        raise EntryError(f"{date}: before {newest[1]}, the date of the newest release")


def released(text: str, folder: Path, version: str, date: str) -> str:
    """CHANGELOG.md with Unreleased and the pending entries made the section of `version`.

    A second run for the version at the top adds to its section: what was merged while its
    release pull request was open. A final release also takes in the sections of its release
    candidates, which go.

    Raises:
        EntryError: A file cannot be gathered, `version` is below the newest release, or `date`
            is not a day on or after that release's.
    """
    if not re.fullmatch(_VERSION, version):
        raise EntryError(f"{version}: a version is written as 1.2.3, or 1.2.3rc1")
    head, body, older = _split(text)
    _check_date(date, older)
    found = entries(folder)
    heading = f"## [{version}]"
    newest = re.match(rf"## \[({_VERSION})\]", older)
    if newest and _order(version) < _order(newest.group(1)):
        raise EntryError(f"{version}: below {newest.group(1)}, the newest release")
    bodies = [body]
    if older.startswith(heading):
        written, older = _first_section(older)
        bodies.insert(0, written)
    while "rc" not in version and older.startswith(f"## [{version}rc"):
        candidate, older = _first_section(older)
        bodies.insert(0, candidate)  # the newest stands first in the file: the oldest, here
    notes = _merged(found, *bodies)
    return _linked(f"{head}{_UNRELEASED}\n{POINTER}\n\n{heading} - {date}\n\n{notes}\n\n{older}")


def _tagged(root: Path, version: str) -> bool:
    """Whether `v<version>` is a tag of the checkout at `root`, whose section is then published."""
    if not (root / ".git").exists():
        return False
    git = shutil.which("git")
    if git is None:
        raise EntryError(f"git is not there to say whether v{version} is tagged")
    listed = subprocess.run(  # noqa: S603 -- git, found on PATH; the version is checked
        [git, "tag", "--list", f"v{version}"], cwd=root, capture_output=True, check=False
    )
    if listed.returncode:
        raise EntryError(f"git cannot say whether v{version} is tagged")
    return bool(listed.stdout.strip())


def _check(root: Path, *, released_all: bool) -> None:
    folder = root / "changelog.d"
    entries(folder)
    if not released_all:
        return
    left = [path.name for path in _pending(folder)]
    if left:
        raise EntryError("not yet in CHANGELOG.md: " + ", ".join(left))
    body = _split((root / "CHANGELOG.md").read_text(encoding="utf-8"))[1]
    written = body.replace(POINTER, "").strip()
    if written:
        first = written.splitlines()[0]
        raise EntryError(f"CHANGELOG.md: not yet released, under Unreleased: {first[:80]}")


def release(root: Path, version: str, date: str) -> None:
    """Gather the entries of `root`'s `changelog.d/` into its CHANGELOG.md, and remove them.

    Raises:
        EntryError: A file cannot be gathered, `version` is below the newest release or
            already tagged, or `date` will not do. Nothing is written.
    """
    changelog, folder = root / "CHANGELOG.md", root / "changelog.d"
    gathered = _pending(folder)
    text = changelog.read_text(encoding="utf-8")
    written = released(text, folder, version, date)  # also refuses a malformed version
    if _tagged(root, version):
        raise EntryError(f"{version}: v{version} is tagged, so its section is published")
    changelog.write_bytes(written.encode())
    for path in gathered:
        path.unlink()
    if f"\n## [{version}]" in text:
        print(f"CHANGELOG.md: adds to the section of {version}, now dated {date}")


def main(argv: list[str] | None = None, *, root: Path = ROOT) -> int:
    """Run one command; 1, with the reason on stderr, when it cannot."""
    parser = argparse.ArgumentParser(description="Gather the entries of changelog.d/.")
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="every file can be gathered")
    check.add_argument(
        "--released", action="store_true", help="and nothing is left to release, before a tag"
    )
    commands.add_parser("show", help="print Unreleased, with the pending entries in it")
    releasing = commands.add_parser("release", help="write them into CHANGELOG.md, and remove them")
    releasing.add_argument("version", help="without a leading v, e.g. 0.2.0")
    releasing.add_argument("date", help="the day of the release pull request, in UTC")
    args = parser.parse_args(argv)

    changelog, folder = root / "CHANGELOG.md", root / "changelog.d"
    try:
        if args.command == "check":
            _check(root, released_all=args.released)
        elif args.command == "show":
            body = _merged(entries(folder), _split(changelog.read_text(encoding="utf-8"))[1])
            # As bytes: a Windows console defaults to cp1252, which cannot print every entry.
            sys.stdout.buffer.write(f"{body}\n".encode())
        else:
            release(root, args.version, args.date)
    except EntryError as error:
        print(f"::error::{error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
