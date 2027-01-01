"""Set the umbrella story in three open-licence faces, for the lettering comparison page (#389).

The faces are Source Sans Pro (the default up to 0.17), Comic Neue Regular (the default since)
and Comic Neue Bold.

Writes `docs/images/lettering/<face>-<case>.svg`, six pictures of the gallery's page
(`examples/gallery/80-umbrella-for-two.scene.yaml`): three faces, each in mixed case and in
capitals.
The page `docs/explanation/lettering_faces.md` shows them at full size and at thumbnail size.

The page's source is copied to a temporary folder, the face is added to its `lettering:`
block, and the real compiler (`scenet build --embed-images`) draws it, so what the page shows
is what a user gets by naming that font. Capitals are the same text uppercased by this
script, because Scenet applies no case change (`docs/reference/language/lettering.md`).

Run it with `uv run python scripts/build_font_comparison.py`. Its output is deterministic.
"""

import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GALLERY = ROOT / "examples" / "gallery"
SOURCE_SANS = ROOT / "src" / "scenet" / "fonts" / "source-sans-pro"
OUT = ROOT / "docs" / "images" / "lettering"

#: Face name -> the `font:` to add to the page's `lettering:` block.
FACES: dict[str, str] = {
    "source-sans": (
        "{regular: fonts/SourceSansPro-Regular.ttf, "
        "italic: fonts/SourceSansPro-It.ttf, bold_italic: fonts/SourceSansPro-BoldIt.ttf}"
    ),
    "comic-neue-bold": "fonts/ComicNeue-Bold.ttf",
    "comic-neue-regular": "fonts/ComicNeue-Regular.ttf",
}

#: The page's own `lettering:` block, which the font is added to.
LETTERING = "\nlettering: {size: 44}\n"

TEXT = re.compile(r'(\btext: ")([^"]*)(")')


def _capitals(source: str) -> str:
    return TEXT.sub(lambda m: m.group(1) + m.group(2).upper() + m.group(3), source)


def _build(face: str, font: str, capitals: bool) -> Path:
    source = (GALLERY / "80-umbrella-for-two.scene.yaml").read_text(encoding="utf-8")
    if LETTERING not in source:
        raise ValueError(f"the page no longer says {LETTERING.strip()!r}")
    source = source.replace(LETTERING, f"\nlettering: {{size: 44, font: {font}}}\n", 1)
    if capitals:
        source = _capitals(source)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        shutil.copytree(GALLERY / "puppets", work / "puppets")
        (work / "fonts").mkdir()
        for folder in (GALLERY / "fonts", SOURCE_SANS):
            for file in folder.glob("*.ttf"):
                shutil.copy(file, work / "fonts" / file.name)
        (work / "page.scene.yaml").write_text(source, encoding="utf-8", newline="\n")
        subprocess.run(
            [
                sys.executable,
                "-c",
                "import sys; from scenet.cli import main; sys.exit(main())",
                "build",
                "--embed-images",
                "--quiet",
                "page.scene.yaml",
            ],
            cwd=work,
            check=True,
        )
        target = OUT / f"{face}-{'caps' if capitals else 'mixed'}.svg"
        shutil.copy(work / "page.page-1.svg", target)
        return target


def main() -> None:
    """Build all six pictures and print where each went."""
    OUT.mkdir(parents=True, exist_ok=True)
    for face, font in FACES.items():
        for capitals in (False, True):
            print(_build(face, font, capitals).relative_to(ROOT))


if __name__ == "__main__":
    main()
