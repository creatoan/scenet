"""Set the tour in three open-licence faces, for the lettering comparison page (#389).

The faces are Source Sans Pro (the default up to 0.17), Comic Neue Regular (the default since)
and Comic Neue Bold.

Writes `docs/images/lettering/<face>-<case>.svg`, six pictures of the gallery's tour
(`examples/gallery/38-tour.scene.yaml`): three faces, each in mixed case and in capitals.
The page `docs/explanation/lettering_faces.md` shows them at full size and at thumbnail size.

The tour's source is copied to a temporary folder, a `lettering:` block is added, and the
real compiler (`scenet build --embed-images`) draws it, so what the page shows is what a user
gets by naming that font. Capitals are the same text uppercased by this script, because
Scenet applies no case change (`docs/reference/language/lettering.md`).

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

#: Face name -> the `lettering:` block to add.
FACES: dict[str, str] = {
    "source-sans": (
        "lettering: {font: {regular: fonts/SourceSansPro-Regular.ttf, "
        "italic: fonts/SourceSansPro-It.ttf, bold_italic: fonts/SourceSansPro-BoldIt.ttf}}\n"
    ),
    "comic-neue-bold": "lettering: {font: fonts/ComicNeue-Bold.ttf}\n",
    "comic-neue-regular": "lettering: {font: fonts/ComicNeue-Regular.ttf}\n",
}

TEXT = re.compile(r'(\btext: ")([^"]*)(")')


def _capitals(source: str) -> str:
    return TEXT.sub(lambda m: m.group(1) + m.group(2).upper() + m.group(3), source)


def _build(face: str, block: str, capitals: bool) -> Path:
    source = (GALLERY / "38-tour.scene.yaml").read_text(encoding="utf-8")
    source = source.replace("\npages:\n", f"\n{block}\npages:\n", 1)
    if capitals:
        source = _capitals(source)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        shutil.copytree(GALLERY / "art", work / "art")
        shutil.copytree(GALLERY / "puppets", work / "puppets")
        (work / "fonts").mkdir()
        for folder in (GALLERY / "fonts", SOURCE_SANS):
            for font in folder.glob("*.ttf"):
                shutil.copy(font, work / "fonts" / font.name)
        (work / "tour.scene.yaml").write_text(source, encoding="utf-8", newline="\n")
        subprocess.run(
            [
                sys.executable,
                "-c",
                "import sys; from scenet.cli import main; sys.exit(main())",
                "build",
                "--embed-images",
                "--quiet",
                "tour.scene.yaml",
            ],
            cwd=work,
            check=True,
        )
        built = sorted(work.glob("*.svg"))
        target = OUT / f"{face}-{'caps' if capitals else 'mixed'}.svg"
        shutil.copy(built[0], target)
        return target


def main() -> None:
    """Build all six pictures and print where each went."""
    OUT.mkdir(parents=True, exist_ok=True)
    for face, block in FACES.items():
        for capitals in (False, True):
            print(_build(face, block, capitals).relative_to(ROOT))


if __name__ == "__main__":
    main()
