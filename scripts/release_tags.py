"""Which release tags the "since" files are mined from, and what is in none of them yet.

Shared by `build_api_pages.py`, `build_language_pages.py`, `build_diagnostics.py` and
`mine_cli_since.py`. Standard library only.

A release candidate, `v1.0.0rc1`, is not a release. What first appears in it is since 1.0, so
its tag is not mined, and no page moves when it is tagged.
"""

import re
import tomllib
from collections.abc import Iterable
from pathlib import Path

_FINAL = re.compile(r"v(\d+)\.(\d+)\.(\d+)")


def final(listed: Iterable[str]) -> list[str]:
    """The tags of final releases among `listed`, oldest first."""
    found = [match for tag in listed if (match := _FINAL.fullmatch(tag))]
    found.sort(key=lambda match: tuple(int(part) for part in match.groups()))
    return [match[0] for match in found]


def project_version(root: Path) -> str:
    """The version the checkout at `root` says it is."""
    text = (root / "pyproject.toml").read_text(encoding="utf-8")
    version: str = tomllib.loads(text)["project"]["version"]
    return version


def upcoming(tags: list[str], version: str) -> str:
    """The `X.Y` of the release that ships what none of `tags` has.

    The checkout's, when its version is past the last of them: a release being prepared, or
    its candidate. Otherwise the next minor release.
    """
    major, minor = (int(part) for part in tags[-1][1:].split(".")[:2])
    here = tuple(int(part) for part in version.split(".")[:2])
    if here > (major, minor):
        return f"{here[0]}.{here[1]}"
    return f"{major}.{minor + 1}"
