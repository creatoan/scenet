"""Download the inventories the documentation links other projects with.

Sphinx's intersphinx turns `dict` in a signature into a link to Python's documentation by
reading that site's `objects.inv`. Fetched while building, another site's outage turned the
Documentation check and the Pages deploy red, so each inventory is committed in
`docs/_inventories/`, and this downloads them again. `docs/conf.py` says which projects and
from where.

    uv run python scripts/refresh_inventories.py           # rewrite those whose entries differ
    uv run python scripts/refresh_inventories.py --check   # say which are stale, write nothing
    uv run python scripts/refresh_inventories.py --linked  # rewrite linked.txt from a build

`--linked` builds the documentation, so it needs the `docs` group; with `--check` it says
whether `linked.txt` is stale and writes nothing.

A file is rewritten when its entries differ, not when only its bytes do: a site compresses
its inventory anew on every build. `--check`, which the weekly link check runs, fails only on
what the documentation would feel: an address it links that the site no longer names, a site
that now answers from elsewhere, or an inventory that cannot be read. `linked.txt`, beside
the inventories, lists those addresses, and the documentation build holds it to its pages.
Every other change is counted and passes: the sites remove and move entries most weeks, and
an entry we do not link breaks nothing here.

Exit status: 0 when nothing is left to do, 1 when something is stale or a site moved, 2
when an inventory could not be downloaded or read, or the documentation not built. Only the
standard library, so the weekly job installs nothing.
"""

import argparse
import ast
import http.client
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
import zlib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

ROOT = Path(__file__).resolve().parent.parent
CONF = ROOT / "docs" / "conf.py"
#: Every address the built pages link through an inventory, one to a line.
LINKED = ROOT / "docs" / "_inventories" / "linked.txt"
#: Set to a path, the documentation build writes that list there instead of checking it.
WRITE_LINKED = "SCENET_WRITE_LINKED_ADDRESSES"
REWRITE = "uv run python scripts/refresh_inventories.py --linked"
_LINKED_HEADER = (
    "# Every address the documentation links through an inventory, sorted, one to a line.\n"
    f"# Written by `{REWRITE}`; the documentation\n"
    "# build fails while this differs from what its pages link, and the weekly check of the\n"
    "# inventories fails when a site no longer names one of them.\n"
)

#: The largest of them is under 200 kB, and under 2 MB decompressed.
MAX_BYTES = 5_000_000
MAX_TEXT = 50_000_000

ATTEMPTS = 3
TIMEOUT = 30
AGENT = "scenet-inventory-refresh"

#: How many names of each kind of change are printed.
SHOWN = 10

_HEADER = b"# Sphinx inventory version 2\n"
_BODY = b"compressed using zlib.\n"
#: `name domain:role priority address display`, as Sphinx reads a line.
_LINE = re.compile(r"(.+?)\s+(\S+)\s+(-?\d+)\s+?(\S*)\s+(.*)")

Entries = dict[tuple[str, str], tuple[str, str, str]]
Fetch = Callable[[str], tuple[bytes, str]]


class BadInventoryError(ValueError):
    """What was downloaded is not a whole version 2 inventory."""


@dataclass(frozen=True)
class Source:
    """One project: its name, where its documentation is, and the committed inventory."""

    name: str
    base: str
    path: Path


@dataclass(frozen=True)
class Changes:
    """How a downloaded inventory differs from the committed one, by (role, name)."""

    added: list[tuple[str, str]]
    removed: list[tuple[str, str]]
    moved: list[tuple[str, str]]
    #: The same address, under another display name or priority.
    relabelled: list[tuple[str, str]]

    def __bool__(self) -> bool:
        """Whether anything differs at all."""
        return any((self.added, self.removed, self.moved, self.relabelled))


def sources(conf: Path) -> list[Source]:
    """The projects `intersphinx_mapping` names, read without running the configuration."""
    for node in ast.parse(conf.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "intersphinx_mapping"
            for target in node.targets
        ):
            mapping: dict[str, tuple[str, str]] = ast.literal_eval(node.value)
            return [
                Source(name, base, conf.parent / location)
                for name, (base, location) in mapping.items()
            ]
    raise ValueError(f"{conf} does not set intersphinx_mapping")


def _decoded(raw: bytes) -> str:
    # Strictly, as Sphinx reads it: what it would refuse is not written.
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as error:
        raise BadInventoryError(f"it is not UTF-8: {error}") from error


def entries(raw: bytes) -> Entries:
    """Each object an inventory holds: its address, priority and display name."""
    head, found, body = raw.partition(_BODY)
    if not head.startswith(_HEADER) or not found:
        raise BadInventoryError("not a version 2 inventory")
    _decoded(head)
    inflate = zlib.decompressobj()
    try:
        text = inflate.decompress(body, MAX_TEXT)
    except zlib.error as error:
        raise BadInventoryError(f"the compressed part cannot be read: {error}") from error
    if inflate.unconsumed_tail:
        raise BadInventoryError(f"it holds more than {MAX_TEXT} bytes")
    if not inflate.eof:
        raise BadInventoryError("the compressed part is cut short")
    if inflate.unused_data:
        raise BadInventoryError("there are bytes after the compressed part")
    result: Entries = {}
    for line in _decoded(text).splitlines():
        match = _LINE.fullmatch(line)
        if match is None:
            continue
        name, role, priority, address, display = match.groups()
        # A trailing `$` in an address stands for the name.
        if address.endswith("$"):
            address = address[:-1] + name
        # Sphinx joins it to the base, where a leading `/` replaces the path, and `//` the
        # host: the link would leave the site.
        if address.startswith("/"):
            raise BadInventoryError(f"the address of {name!r} starts with /: {address!r}")
        result.setdefault((role, name), (address, priority, display))
    if not result:
        raise BadInventoryError("it holds no entry")
    return result


def compare(old: Entries, new: Entries) -> Changes:
    """What differs between two inventories' entries."""
    shared = old.keys() & new.keys()
    moved = sorted(key for key in shared if old[key][0] != new[key][0])
    return Changes(
        added=sorted(new.keys() - old.keys()),
        removed=sorted(old.keys() - new.keys()),
        moved=moved,
        relabelled=sorted(key for key in shared if old[key] != new[key] and key not in moved),
    )


def _urls(found: Entries, base: str) -> set[str]:
    return {f"{base}/{address}" for address, _, _ in found.values()}


def addresses(projects: list[Source]) -> set[str]:
    """Every address the committed inventories can link."""
    return {
        url for source in projects for url in _urls(entries(source.path.read_bytes()), source.base)
    }


def linked_addresses(path: Path) -> set[str]:
    """The addresses `linked.txt` lists: a line each, `#` for a comment."""
    lines = path.read_text(encoding="utf-8").splitlines()
    return {line for line in lines if line and not line.startswith("#")}


def write_list(path: Path, addresses: set[str] | list[str]) -> None:
    """Write `linked.txt`: sorted, each address once, the same bytes on every platform."""
    lines = "".join(f"{address}\n" for address in sorted(set(addresses)))
    path.write_text(_LINKED_HEADER + lines, encoding="utf-8", newline="\n")


def build_list(into: Path, folder: Path) -> bool:
    """Build the documentation in `folder`, having it write its list `into`."""
    command = [sys.executable, "-m", "sphinx", "-q", "-E", "-b", "html"]
    command += ["-d", str(folder / "doctrees"), str(CONF.parent), str(folder / "html")]
    env = {**os.environ, WRITE_LINKED: str(into)}
    built = subprocess.run(command, env=env, check=False)  # noqa: S603 -- this repository's docs
    return built.returncode == 0 and into.is_file()


def relist(*, check: bool, out: TextIO) -> int:
    """Rewrite `linked.txt` from a build, or with `check` say whether it is stale."""
    with tempfile.TemporaryDirectory() as folder:
        fresh = Path(folder) / "linked.txt"
        if not build_list(fresh, Path(folder)):
            _say(out, "The documentation did not build: run `uv sync --all-groups` first.")
            return 2
        listed = linked_addresses(LINKED) if LINKED.is_file() else set[str]()
        built = linked_addresses(fresh)
        for sign, addresses in (("+", built - listed), ("-", listed - built)):
            for address in sorted(addresses):
                _say(out, f"{sign} {address}")
        stale = not LINKED.is_file() or LINKED.read_bytes() != fresh.read_bytes()
        if check:
            _say(out, f"linked.txt is stale: run `{REWRITE}`" if stale else "linked.txt: unchanged")
            return int(stale)
        LINKED.write_bytes(fresh.read_bytes())
        _say(out, f"linked.txt: {len(built)} addresses")
        return 0


def broken_links(old: Entries, new: Entries, linked: set[str], base: str) -> list[str]:
    """The linked addresses the committed inventory names and the fresh one does not."""
    return sorted(linked & (_urls(old, base) - _urls(new, base)))


def fetch(url: str) -> tuple[bytes, str]:
    """The bytes at an address and the address that answered, trying a few times."""
    request = urllib.request.Request(url, headers={"User-Agent": AGENT})  # noqa: S310 -- https
    for attempt in range(1, ATTEMPTS + 1):
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT) as response:  # noqa: S310
                answered = response.geturl()
                body = response.read(MAX_BYTES + 1)
            break
        except (OSError, http.client.HTTPException):
            if attempt == ATTEMPTS:
                raise
            time.sleep(5 * attempt)
    # Not tried again: the same address would answer the same way.
    if not answered.startswith("https://"):
        raise OSError(f"redirected away from https, to {answered}")
    if len(body) > MAX_BYTES:
        raise OSError(f"more than {MAX_BYTES} bytes")
    return body, answered


def _say(out: TextIO, text: str) -> None:
    """Print a line that may hold another site's words.

    A runner reads `::command` at the start of a line, and `##[command]` anywhere in one. No
    line here starts with another's words, and `##[` is broken up wherever it is.
    """
    print(text.replace("##[", "## ["), file=out)


def _describe(changes: Changes, out: TextIO, *, names: bool) -> None:
    for label, keys in (
        ("added", changes.added),
        ("removed", changes.removed),
        ("moved", changes.moved),
        ("relabelled", changes.relabelled),
    ):
        if not keys:
            continue
        _say(out, f"  {len(keys)} {label}")
        for role, name in keys[:SHOWN] if names else []:
            _say(out, f"    - {role} {name}")


def _one(source: Source, fetched: Fetch, linked: set[str], *, check: bool, out: TextIO) -> int:
    url = f"{source.base}/objects.inv"
    try:
        raw, answered = fetched(url)
        new = entries(raw)
    except (OSError, http.client.HTTPException, BadInventoryError) as error:
        _say(out, f"{source.name}: could not read {url}: {error!r}")
        return 2
    base = answered.rsplit("/", 1)[0]
    if base != source.base:
        _say(
            out,
            f"{source.name}: now answers from {base}, and its links are built from "
            f"{source.base}. Put the new address in intersphinx_mapping, in docs/conf.py.",
        )
        return 1
    try:
        old = entries(source.path.read_bytes())
    except (OSError, BadInventoryError):
        old = {}
    changes = compare(old, new)
    if not changes:
        _say(out, f"{source.name}: unchanged")
        return 0
    broken = broken_links(old, new, linked, source.base)
    stale = not old or bool(broken)
    if check:
        state = "stale" if stale else "changed, and no link of the documentation's is broken"
        _say(out, f"{source.name}: {state}")
    else:
        source.path.parent.mkdir(parents=True, exist_ok=True)
        source.path.write_bytes(raw)
        _say(out, f"{source.name}: written, {len(raw)} bytes")
    for address in broken:
        _say(out, f"  linked, and gone: {address}")
    _describe(changes, out, names=not check)
    return int(check and stale)


def run(
    projects: list[Source], fetched: Fetch, *, check: bool, out: TextIO, linked: set[str]
) -> int:
    """Refresh or check every project, and return the worst status any of them had."""
    worst = max(_one(source, fetched, linked, check=check, out=out) for source in projects)
    if check and worst:
        _say(
            out,
            "\nRefresh with `uv run python scripts/refresh_inventories.py` and open a pull "
            "request; docs/maintainer/dependencies.md says more.",
        )
    return worst


def main(argv: list[str] | None = None) -> int:
    """Run from the command line."""
    parser = argparse.ArgumentParser(description="Refresh the committed intersphinx inventories.")
    parser.add_argument("--check", action="store_true", help="write nothing; fail when stale")
    parser.add_argument(
        "--linked", action="store_true", help="rewrite linked.txt from a documentation build"
    )
    args = parser.parse_args(argv)
    if args.linked:
        return relist(check=args.check, out=sys.stdout)
    linked = linked_addresses(LINKED)
    return run(sources(CONF), fetch, check=args.check, out=sys.stdout, linked=linked)


if __name__ == "__main__":
    sys.exit(main())
