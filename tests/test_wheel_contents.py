"""The wheel carries the shipped faces and their licences (#435).

The faces Scenet letters in are files of its own package now, not of a font package it
depends on: a wheel built without them would install, import, and fail at the first balloon.
So the wheel is built here, as `uv build` builds it for PyPI, and the font files inside it
are listed. `scripts/smoke_wheel.py` checks the same of an installed wheel, in the *Package*
job, from outside the repository.
"""

import shutil
import subprocess
import zipfile
from pathlib import Path

from tests.under_mutmut import reads_the_source

ROOT = Path(__file__).resolve().parents[1]

#: Every font file the wheel carries, and every licence beside them, one family a folder.
FONT_FILES = [
    "scenet/fonts/bangers/Bangers-Regular.ttf",
    "scenet/fonts/bangers/OFL.txt",
    "scenet/fonts/source-sans-pro/OFL.txt",
    "scenet/fonts/source-sans-pro/SourceSansPro-BoldIt.ttf",
    "scenet/fonts/source-sans-pro/SourceSansPro-It.ttf",
    "scenet/fonts/source-sans-pro/SourceSansPro-Regular.ttf",
]


# Built from the source tree, which mutmut rewrites: a wheel of its mutants tree is not the
# wheel, and building one under its memory cap is a child process it does not need.
@reads_the_source
def test_the_wheel_lists_every_shipped_face_and_its_licence(tmp_path: Path):
    uv = shutil.which("uv")
    assert uv is not None, "uv builds the wheel, as it does for a release"
    subprocess.run(  # noqa: S603 -- uv, found on the path, building this repository
        [uv, "build", "--wheel", "--quiet", "--out-dir", str(tmp_path), str(ROOT)],
        check=True,
        capture_output=True,
    )
    (wheel,) = tmp_path.glob("*.whl")
    with zipfile.ZipFile(wheel) as archive:
        names = archive.namelist()
    assert (
        sorted(
            name for name in names if name.startswith("scenet/fonts/") and not name.endswith("/")
        )
        == FONT_FILES
    )
