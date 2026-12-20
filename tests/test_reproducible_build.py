"""The wheel and the sdist are the same bytes wherever and whenever they are built (#400).

Determinism is a rule for what the compiler writes; this holds the artefacts to it.
`scripts/check_reproducible.py` copies the tree into two different directories, builds each
with `SOURCE_DATE_EPOCH` set from the commit, and compares the bytes. These tests hold its
parts, and run it once on this repository, as the *Package* job does.
"""

import hashlib
import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

from tests.under_mutmut import reads_the_source

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def check() -> ModuleType:
    """Import `scripts/check_reproducible.py`, which is a script rather than a package module."""
    path = ROOT / "scripts" / "check_reproducible.py"
    spec = importlib.util.spec_from_file_location("check_reproducible", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_reproducible"] = module
    spec.loader.exec_module(module)
    return module


def _git(root: Path, *args: str) -> str:
    git = shutil.which("git")
    assert git is not None
    return subprocess.run(  # noqa: S603 -- git, found on the path, in a temporary repository
        [git, *args], cwd=root, check=True, capture_output=True, text=True
    ).stdout


@pytest.fixture
def repository(tmp_path: Path) -> Path:
    """A small repository: one commit, a file changed since, a new one, an ignored one."""
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "--quiet")
    _git(root, "config", "user.name", "Scenet contributors")
    _git(root, "config", "user.email", "contributors@example.invalid")
    (root / ".gitignore").write_text("ignored.txt\n", encoding="utf-8")
    (root / "kept.txt").write_text("one\n", encoding="utf-8")
    (root / "gone.txt").write_text("deleted since\n", encoding="utf-8")
    _git(root, "add", ".")
    _git(root, "commit", "--quiet", "--message", "first", "--date", "2001-02-03T04:05:06Z")
    (root / "kept.txt").write_text("two\n", encoding="utf-8")
    (root / "new.txt").write_text("untracked\n", encoding="utf-8")
    (root / "ignored.txt").write_text("left out\n", encoding="utf-8")
    (root / "gone.txt").unlink()
    return root


class TestTheEpoch:
    def test_it_is_the_time_of_the_last_commit(self, check: ModuleType, repository: Path):
        committed = _git(repository, "log", "-1", "--format=%ct").strip()
        assert check.source_date_epoch(repository) == committed

    def test_it_is_a_whole_number_of_seconds(self, check: ModuleType, repository: Path):
        assert check.source_date_epoch(repository).isdecimal()


class TestTheCopy:
    def test_it_copies_what_a_build_would_read(
        self, check: ModuleType, repository: Path, tmp_path: Path
    ):
        copy = tmp_path / "copy"
        check.copy_tree(repository, copy)
        assert sorted(p.name for p in copy.iterdir() if p.is_file()) == [
            ".gitignore",
            "kept.txt",
            "new.txt",
        ]
        assert (copy / "kept.txt").read_text(encoding="utf-8") == "two\n"

    def test_a_copy_is_made_now_whatever_the_age_of_the_file(
        self, check: ModuleType, repository: Path, tmp_path: Path
    ):
        """A build that recorded a file's time would differ between copies, so they must."""
        old = 981173106  # 2001-02-03
        os.utime(repository / "kept.txt", (old, old))
        copy = tmp_path / "copy"
        check.copy_tree(repository, copy)
        assert (copy / "kept.txt").stat().st_mtime > old + 86400 * 365

    def test_it_leaves_out_the_repository_itself(
        self, check: ModuleType, repository: Path, tmp_path: Path
    ):
        copy = tmp_path / "copy"
        check.copy_tree(repository, copy)
        assert not (copy / ".git").exists()


class TestTheComparison:
    def test_equal_builds_differ_in_nothing(self, check: ModuleType):
        assert (
            check.differences({"a.whl": "1", "a.tar.gz": "2"}, {"a.tar.gz": "2", "a.whl": "1"})
            == []
        )

    def test_a_changed_byte_is_named(self, check: ModuleType):
        found = check.differences({"a.whl": "1", "a.tar.gz": "2"}, {"a.whl": "1", "a.tar.gz": "3"})
        assert found == ["a.tar.gz: the bytes differ"]

    def test_a_file_one_build_lacks_is_named(self, check: ModuleType):
        found = check.differences({"a.whl": "1"}, {"a.whl": "1", "a.tar.gz": "2"})
        assert found == ["a.tar.gz: only the second build wrote it"]
        found = check.differences({"a.whl": "1", "a.tar.gz": "2"}, {"a.whl": "1"})
        assert found == ["a.tar.gz: only the first build wrote it"]

    def test_the_findings_are_in_name_order(self, check: ModuleType):
        found = check.differences({"b": "1", "a": "1"}, {"b": "2", "a": "2"})
        assert [line.split(":")[0] for line in found] == ["a", "b"]


SAME = {"p-1.0-py3-none-any.whl": b"same", "p-1.0.tar.gz": b"same"}


class TestTheCheck:
    @staticmethod
    def _builder(contents: dict[str, bytes], seen: list[tuple[Path, str]]):
        def build(source: Path, out: Path, epoch: str) -> None:
            seen.append((source, epoch))
            for name, data in contents.items():
                (out / name).write_bytes(data)

        return build

    def test_it_builds_twice_in_two_directories_from_the_commit(
        self, check: ModuleType, repository: Path
    ):
        seen: list[tuple[Path, str]] = []
        assert check.check(repository, self._builder(SAME, seen)) == []
        (first, epoch), (second, again) = seen
        assert first != second
        assert first.name != second.name
        assert len(first.parts) != len(second.parts)
        assert epoch == again == check.source_date_epoch(repository)

    def test_it_never_builds_in_the_tree_it_checks(self, check: ModuleType, repository: Path):
        seen: list[tuple[Path, str]] = []
        check.check(repository, self._builder(SAME, seen))
        assert all(repository not in (source, *source.parents) for source, _ in seen)

    def test_builds_that_differ_are_reported(self, check: ModuleType, repository: Path):
        counter = iter(range(10))

        def build(source: Path, out: Path, epoch: str) -> None:
            (out / "p-1.0-py3-none-any.whl").write_bytes(str(next(counter)).encode())
            (out / "p-1.0.tar.gz").write_bytes(b"same")

        assert check.check(repository, build) == ["p-1.0-py3-none-any.whl: the bytes differ"]

    def test_a_build_that_writes_nothing_is_a_failure(self, check: ModuleType, repository: Path):
        def build(source: Path, out: Path, epoch: str) -> None:
            return

        findings = check.check(repository, build)
        assert len(findings) == 2
        assert all("nothing to compare" in finding for finding in findings)

    @pytest.mark.parametrize(
        ("only", "missing"),
        [("p-1.0-py3-none-any.whl", "sdist"), ("p-1.0.tar.gz", "wheel")],
    )
    def test_both_distributions_are_needed(
        self, check: ModuleType, repository: Path, only: str, missing: str
    ):
        """Two builds that both leave out one agree, and prove nothing about it."""

        def build(source: Path, out: Path, epoch: str) -> None:
            (out / only).write_bytes(b"same")

        (finding,) = check.check(repository, build)
        assert finding.startswith(f"{missing}: a build wrote no {missing}")

    def test_the_digest_is_of_the_bytes(self, check: ModuleType, tmp_path: Path):
        (tmp_path / "x.whl").write_bytes(b"abc")
        assert check.digests(tmp_path) == {"x.whl": hashlib.sha256(b"abc").hexdigest()}


@reads_the_source
def test_this_repository_builds_the_same_bytes_twice(check: ModuleType):
    """The real thing: `uv build` in two copies of this tree, both distributions."""
    if shutil.which("uv") is None:
        pytest.skip("uv builds the distributions, as it does for a release")
    assert check.check(ROOT, check.uv_build) == []
