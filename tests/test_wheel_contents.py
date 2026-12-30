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

import pytest

from tests.under_mutmut import reads_the_source

ROOT = Path(__file__).resolve().parents[1]

#: Every font file the wheel carries, and every licence and font log beside them, one family a
#: folder.
FONT_FILES = [
    "scenet/fonts/bangers/Bangers-Regular.ttf",
    "scenet/fonts/bangers/OFL.txt",
    "scenet/fonts/comic-neue/ComicNeue-BoldItalic.ttf",
    "scenet/fonts/comic-neue/ComicNeue-Italic.ttf",
    "scenet/fonts/comic-neue/ComicNeue-Regular.ttf",
    "scenet/fonts/comic-neue/FONTLOG.txt",
    "scenet/fonts/comic-neue/OFL.txt",
    "scenet/fonts/source-sans-pro/OFL.txt",
    "scenet/fonts/source-sans-pro/SourceSansPro-BoldIt.ttf",
    "scenet/fonts/source-sans-pro/SourceSansPro-It.ttf",
    "scenet/fonts/source-sans-pro/SourceSansPro-Regular.ttf",
]


#: What the wheel's metadata must name as a licence file (PEP 639): the project's own licence,
#: the notices for what it incorporates, and the licence of each vendored family.
LICENSE_FILES = [
    "LICENSE",
    "THIRD_PARTY_NOTICES.md",
    "src/scenet/fonts/bangers/OFL.txt",
    "src/scenet/fonts/comic-neue/OFL.txt",
    "src/scenet/fonts/source-sans-pro/OFL.txt",
    "src/scenet/profiles/README.md",
]


# Built from the source tree, which mutmut rewrites: a wheel of its mutants tree is not the
# wheel, and building one under its memory cap is a child process it does not need.
@pytest.fixture(scope="module")
def wheel_names_and_metadata(tmp_path_factory: pytest.TempPathFactory) -> tuple[list[str], str]:
    out = tmp_path_factory.mktemp("wheel")
    uv = shutil.which("uv")
    assert uv is not None, "uv builds the wheel, as it does for a release"
    subprocess.run(  # noqa: S603 -- uv, found on the path, building this repository
        [uv, "build", "--wheel", "--quiet", "--out-dir", str(out), str(ROOT)],
        check=True,
        capture_output=True,
    )
    (wheel,) = out.glob("*.whl")
    with zipfile.ZipFile(wheel) as archive:
        (metadata,) = (n for n in archive.namelist() if n.endswith(".dist-info/METADATA"))
        return archive.namelist(), archive.read(metadata).decode()


@reads_the_source
def test_the_wheel_lists_every_shipped_face_and_its_licence(
    wheel_names_and_metadata: tuple[list[str], str],
):
    names, _ = wheel_names_and_metadata
    assert (
        sorted(
            name for name in names if name.startswith("scenet/fonts/") and not name.endswith("/")
        )
        == FONT_FILES
    )


@reads_the_source
def test_every_font_and_profile_in_the_wheel_has_its_licence_text_beside_it(
    wheel_names_and_metadata: tuple[list[str], str],
):
    names, _ = wheel_names_and_metadata
    shipped = {
        "scenet/fonts/": ("OFL.txt", (".ttf", ".otf")),
        "scenet/profiles/": ("README.md", (".icc",)),
    }
    for prefix, (licence, suffixes) in shipped.items():
        folders = {
            name.rsplit("/", 1)[0]
            for name in names
            if name.startswith(prefix) and name.endswith(suffixes)
        }
        assert folders, f"nothing under {prefix} to check"
        for folder in sorted(folders):
            assert f"{folder}/{licence}" in names, f"{folder} ships without {licence}"


@reads_the_source
def test_the_wheel_metadata_names_every_licence_file_it_ships(
    wheel_names_and_metadata: tuple[list[str], str],
):
    _, metadata = wheel_names_and_metadata
    declared = sorted(
        line.removeprefix("License-File: ")
        for line in metadata.splitlines()
        if line.startswith("License-File: ")
    )
    assert declared == sorted(LICENSE_FILES)
    names, _ = wheel_names_and_metadata
    for licence in LICENSE_FILES:
        assert any(n.endswith(f".dist-info/licenses/{licence}") for n in names), licence
    assert "License-Expression: 0BSD" in metadata
