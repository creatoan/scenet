"""Every input the fuzzers ever found, replayed against the oracle on every run (#378).

`tests/fuzz_regressions/<entry point>/` holds one file per input, named for what it once did:
the fuzzers' finds, and inputs of bugs the oracle now refuses the output of. Each passes the
oracle of `tests/fuzzing.py` -- findings or a `ScenetError`, in time and memory, and none of
them wrong -- and a file put there before its fix fails here until the fix lands. The seeds, the
gallery's own documents, are fed to the oracle by `fuzz/test_fuzz.py`: the goldens already
compile each of them here.
"""

from pathlib import Path

import pytest

from tests.fuzzing import ENTRY_POINTS, REGRESSIONS, check, regressions, seed, seeds

KEPT = regressions()


class TestTheWeeklyCorpus:
    """What the weekly run is pointed at, seeded before Atheris starts.

    Minimising a crash points it at the crash file instead, and so does replaying one as
    `docs/maintainer/testing.md` says to: each ended in a `NotADirectoryError` (#547), so a
    failed week uploaded its crash without the minimised input beside it.
    """

    def test_an_empty_corpus_starts_from_every_entry_points_real_inputs(self, tmp_path: Path):
        corpus = tmp_path / "corpus"
        seed(corpus)
        entries = sorted(ENTRY_POINTS)
        expected = {
            bytes([entries.index(entry)]) + data for entry in entries for data in seeds(entry)
        }
        assert {path.read_bytes() for path in corpus.iterdir()} == expected

    def test_a_corpus_already_grown_is_left_as_it_is(self, tmp_path: Path):
        (tmp_path / "found").write_bytes(b"\x03panel: {}")
        seed(tmp_path)
        assert [path.name for path in tmp_path.iterdir()] == ["found"]

    def test_a_crash_file_is_not_a_corpus(self, tmp_path: Path):
        crash = tmp_path / "timeout-0736c8a1"
        crash.write_bytes(b"\x03panel: {}")
        seed(crash)
        assert crash.read_bytes() == b"\x03panel: {}"


def test_every_folder_is_an_entry_point():
    folders = {folder.name for folder in REGRESSIONS.iterdir() if folder.is_dir()}
    assert folders <= set(ENTRY_POINTS)


def test_some_were_kept():
    """The fonts that once failed half way through a compile, at the least."""
    assert {entry for entry, _ in KEPT} >= {"font"}


@pytest.mark.parametrize(
    ("entry", "path"), KEPT, ids=[f"{entry}/{path.name}" for entry, path in KEPT]
)
def test_it_passes_the_oracle(entry: str, path: Path):
    check(entry, path.read_bytes())
