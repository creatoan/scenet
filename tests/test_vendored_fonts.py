"""`scripts/vendored_fonts.py`: the licence check lists the fonts Scenet ships itself (#435).

`pip-licenses` reads what each installed distribution declares, and cannot see a file inside
one: the faces vendored in the `scenet` package would pass it unread. So the *Dependency
licenses* job runs this too. It lists every font file the package carries, with its family,
version and licence, and fails on one that has no licence beside it, or one whose licence does
not name the font's own copyright holder.
"""

import importlib.util
import shutil
import sys
from pathlib import Path
from types import ModuleType

import pytest

from scenet.solve.text import SHIPPED_FACES
from tests.borrowed_faces import GALLERY_FONTS, OTHER_REGULAR

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def script() -> ModuleType:
    path = ROOT / "scripts" / "vendored_fonts.py"
    spec = importlib.util.spec_from_file_location("vendored_fonts", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["vendored_fonts"] = module
    spec.loader.exec_module(module)
    return module


def test_it_passes_on_the_package_and_lists_every_shipped_face(script: ModuleType, capsys):
    assert script.main([]) == 0
    out = capsys.readouterr().out
    for path in SHIPPED_FACES.values():
        assert path.name in out
    assert "Comic Neue" in out
    assert "Source Sans Pro" in out
    assert "Bangers" in out
    assert "OFL-1.1" in out


def test_a_font_with_no_licence_beside_it_fails_and_is_named(script: ModuleType, tmp_path, capsys):
    family = tmp_path / "comic"
    family.mkdir()
    shutil.copy(OTHER_REGULAR, family / "ComicNeue-Bold.ttf")
    assert script.main([str(tmp_path)]) == 1
    assert "comic/ComicNeue-Bold.ttf: no OFL.txt beside it" in capsys.readouterr().err


def test_a_licence_of_another_holder_fails(script: ModuleType, tmp_path, capsys):
    family = tmp_path / "comic"
    family.mkdir()
    shutil.copy(OTHER_REGULAR, family / "ComicNeue-Bold.ttf")
    bangers = next(path for path in SHIPPED_FACES.values() if path.name.startswith("Bangers"))
    shutil.copy(bangers.parent / "OFL.txt", family / "OFL.txt")
    assert script.main([str(tmp_path)]) == 1
    assert "does not name its copyright holder" in capsys.readouterr().err


def test_a_licence_that_names_the_holder_passes(script: ModuleType, tmp_path):
    family = tmp_path / "comic"
    family.mkdir()
    shutil.copy(OTHER_REGULAR, family / "ComicNeue-Bold.ttf")
    shutil.copy(GALLERY_FONTS / "OFL.txt", family / "OFL.txt")
    assert script.main([str(tmp_path)]) == 0


def test_a_folder_with_no_font_fails(script: ModuleType, tmp_path, capsys):
    assert script.main([str(tmp_path)]) == 1
    assert "no font file" in capsys.readouterr().err
