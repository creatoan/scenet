"""Download the inventories the documentation links other projects with.

Sphinx's intersphinx turns `dict` in a signature into a link to Python's documentation by
reading that site's `objects.inv`. Fetched while building, another site's outage turned the
Documentation check and the Pages deploy red, so each inventory is committed in
`docs/_inventories/`, and this downloads them again. `docs/conf.py` says which projects and
from where.

    uv run python scripts/refresh_inventories.py           # rewrite those whose entries differ
    uv run python scripts/refresh_inventories.py --check   # say which are stale, write nothing

A file is rewritten when its entries differ, not when only its bytes do: a site compresses
its inventory anew on every build. `--check`, which the weekly link check runs, fails on what
would break a link: an entry gone or at another address, or a site that now answers from
elsewhere. An entry only added is not stale: nothing built links it yet, and the first
reference that needs it fails the build, which says to refresh.

Exit status: 0 when nothing is left to do, 1 when an inventory is stale or a site moved, 2
when one could not be downloaded or read. Only the standard library, so the weekly job
installs nothing.
"""

import argparse
import ast
import http.client
import re
import sys
import time
import urllib.request
import zlib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

ROOT = Path(__file__).resolve().parent.parent
CONF = ROOT / "docs" / "conf.py"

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

    @property
    def breaks_links(self) -> bool:
        """Whether a link built from the committed inventory may now lead nowhere."""
        return bool(self.removed or self.moved)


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


def entries(raw: bytes) -> Entries:
    """Each object an inventory holds: its address, priority and display name."""
    head, found, body = raw.partition(_BODY)
    if not head.startswith(_HEADER) or not found:
        raise BadInventoryError("not a version 2 inventory")
    inflate = zlib.decompressobj()
    try:
        text = inflate.decompress(body, MAX_TEXT)
    except zlib.error as error:
        raise BadInventoryError(f"the compressed part cannot be read: {error}") from error
    if inflate.unconsumed_tail:
        raise BadInventoryError(f"it holds more than {MAX_TEXT} bytes")
    if not inflate.eof:
        raise BadInventoryError("the compressed part is cut short")
    result: Entries = {}
    for line in text.decode("utf-8", errors="replace").splitlines():
        match = _LINE.fullmatch(line)
        if match is None:
            continue
        name, role, priority, address, display = match.groups()
        # A trailing `$` in an address stands for the name.
        if address.endswith("$"):
            address = address[:-1] + name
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


def _describe(changes: Changes, out: TextIO) -> None:
    for label, keys in (
        ("added", changes.added),
        ("removed", changes.removed),
        ("moved", changes.moved),
        ("relabelled", changes.relabelled),
    ):
        if not keys:
            continue
        print(f"  {len(keys)} {label}", file=out)
        # Another site's names: each follows a dash, so none begins a line of a runner's
        # log, where `::` would start a workflow command.
        for role, name in keys[:SHOWN]:
            print(f"    - {role} {name}", file=out)


def _one(source: Source, fetched: Fetch, *, check: bool, out: TextIO) -> int:
    url = f"{source.base}/objects.inv"
    try:
        raw, answered = fetched(url)
        new = entries(raw)
    except (OSError, http.client.HTTPException, BadInventoryError) as error:
        print(f"{source.name}: could not read {url}: {error!r}", file=out)
        return 2
    base = answered.rsplit("/", 1)[0]
    if base != source.base:
        print(
            f"{source.name}: now answers from {base}, and its links are built from "
            f"{source.base}. Put the new address in intersphinx_mapping, in docs/conf.py.",
            file=out,
        )
        return 1
    try:
        old = entries(source.path.read_bytes())
    except (OSError, BadInventoryError):
        old = {}
    changes = compare(old, new)
    if not changes:
        print(f"{source.name}: unchanged", file=out)
        return 0
    if check:
        stale = not old or changes.breaks_links
        print(f"{source.name}: {'stale' if stale else 'has new entries, not stale'}", file=out)
        _describe(changes, out)
        return int(stale)
    source.path.parent.mkdir(parents=True, exist_ok=True)
    source.path.write_bytes(raw)
    print(f"{source.name}: written, {len(raw)} bytes", file=out)
    _describe(changes, out)
    return 0


def run(projects: list[Source], fetched: Fetch, *, check: bool, out: TextIO) -> int:
    """Refresh or check every project, and return the worst status any of them had."""
    worst = max(_one(source, fetched, check=check, out=out) for source in projects)
    if check and worst:
        print(
            "\nRefresh with `uv run python scripts/refresh_inventories.py` and open a pull "
            "request; docs/maintainer/dependencies.md says more.",
            file=out,
        )
    return worst


def main(argv: list[str] | None = None) -> int:
    """Run from the command line."""
    parser = argparse.ArgumentParser(description="Refresh the committed intersphinx inventories.")
    parser.add_argument("--check", action="store_true", help="write nothing; fail when stale")
    args = parser.parse_args(argv)
    return run(sources(CONF), fetch, check=args.check, out=sys.stdout)


if __name__ == "__main__":
    sys.exit(main())
