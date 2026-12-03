"""List the fonts Scenet ships inside its own package, and check each has its licence (#435).

`pip-licenses` reads what each installed distribution declares about itself, and cannot see
a file inside one: the faces vendored under `scenet/fonts/` would pass it unread. So the
*Dependency licenses* job runs this after it::

    uv run --no-sync python scripts/vendored_fonts.py

It prints one row per font file -- where it is, its family and style, its version, and the
licence beside it -- and fails on a font with no `OFL.txt` in its folder, or one whose
`OFL.txt` does not start with the copyright line the font itself carries: a licence copied
from another family is no licence for this one. Given a folder, it checks that instead.
"""

import sys
from importlib.resources import files
from pathlib import Path

from fontTools.ttLib import TTFont

#: What a font file is called.
FONT_SUFFIXES = (".ttf", ".otf", ".ttc", ".woff", ".woff2")

#: The licence beside every font, as the SIL Open Font License asks.
LICENCE = "OFL.txt"

#: What a licence file must say to be the Open Font License.
OFL = "SIL OPEN FONT LICENSE Version 1.1"

#: `name` table entries: copyright, family, style, version.
COPYRIGHT, FAMILY, STYLE, VERSION = 0, 1, 2, 5


def _shipped() -> Path:
    return Path(str(files("scenet").joinpath("fonts")))


def check(folder: Path) -> tuple[list[str], list[str]]:
    """Every font under `folder`, as a table row, and every problem with its licence.

    Returns:
        The rows, and the problems, each naming the font by its path under `folder`.
    """
    rows: list[str] = []
    problems: list[str] = []
    fonts = sorted(path for path in folder.rglob("*") if path.suffix.lower() in FONT_SUFFIXES)
    if not fonts:
        problems.append(f"{folder}: no font file, so nothing was checked")
    for font in fonts:
        where = font.relative_to(folder).as_posix()
        name = TTFont(str(font), lazy=True)["name"]
        holder = name.getDebugName(COPYRIGHT) or ""
        licence = font.parent / LICENCE
        said = "none"
        if not licence.is_file():
            problems.append(f"{where}: no {LICENCE} beside it")
        else:
            text = licence.read_text(encoding="utf-8")
            if OFL not in text:
                problems.append(f"{where}: its {LICENCE} is not the SIL Open Font License 1.1")
            elif not holder or text.splitlines()[0] != holder:
                problems.append(f"{where}: its {LICENCE} does not name its copyright holder")
            else:
                said = f"OFL-1.1 ({font.parent.name}/{LICENCE})"
        family = name.getDebugName(FAMILY) or "?"
        style = name.getDebugName(STYLE) or "?"
        version = name.getDebugName(VERSION) or "?"
        rows.append(f"| {where} | {family} | {style} | {version} | {said} |")
    return rows, problems


def main(argv: list[str]) -> int:
    """Print the table; return 1 when a font's licence is missing or wrong."""
    folder = Path(argv[0]) if argv else _shipped()
    rows, problems = check(folder)
    print("| Font file | Family | Style | Version | Licence |")
    print("|---|---|---|---|---|")
    for row in rows:
        print(row)
    for problem in problems:
        print(f"vendored font: {problem}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
