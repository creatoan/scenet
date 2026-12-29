"""Every line of a comic script is read as something, and the corpus says as what (#358).

`tests/script_corpus/` maps a line to its class: lines writers write, from the gallery's
scripts and from the scripts that lost a line without a word. `tests/script_lines.py` reads
each line's class from what the frontend did with it.
"""

from pathlib import Path

import pytest

from tests.script_lines import CLASSES, CORPUS, as_corpus, classes, read_corpus

FILES = sorted(CORPUS.glob("*.lines"), key=lambda path: path.name)
GALLERY = Path(__file__).parents[1] / "examples" / "gallery"


@pytest.mark.parametrize("path", FILES, ids=lambda path: path.stem)
def test_each_line_is_read_as_the_corpus_says(path: Path):
    rows = read_corpus(path)
    assert classes("".join(f"{line}\n" for _, line in rows)) == rows


@pytest.mark.parametrize("path", FILES, ids=lambda path: path.stem)
def test_the_corpus_knows_every_class_it_names(path: Path):
    named = {name.partition(" + ")[0] for name, _ in read_corpus(path)}
    assert named <= CLASSES.keys()


@pytest.mark.parametrize("path", FILES, ids=lambda path: path.stem)
def test_a_corpus_file_keeps_its_columns(path: Path):
    assert path.read_text(encoding="utf-8") == as_corpus(read_corpus(path))


@pytest.mark.parametrize("number", range(63, 69))
def test_the_gallery_scripts_are_in_the_corpus_as_they_are(number: int):
    """A gallery script that changes is read again, and its classes looked at."""
    (script,) = GALLERY.glob(f"{number}-*.script")
    rows = read_corpus(CORPUS / f"gallery-{script.stem}.lines")
    assert "".join(f"{line}\n" for _, line in rows) == script.read_text(encoding="utf-8")


def test_the_corpus_is_large_enough_to_mean_something():
    lines = {
        line
        for path in FILES
        for name, line in read_corpus(path)
        if name not in {"front matter", "blank"}
    }
    assert len(lines) >= 120


def test_the_corpus_has_a_line_of_every_class():
    used = {name.partition(" + ")[0] for path in FILES for name, _ in read_corpus(path)}
    assert used == CLASSES.keys()
