"""The file a finding is in, as a SARIF report names it.

A report's `uri` and its fingerprint are kept by whoever reads the report, so they must
name one file and only that file: two files of one name are two (#625), one file is the
same one however its path was typed, and no name of a folder outside the root is written.
"""

import hashlib
import json
import re
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any
from urllib.parse import unquote

import pytest

from scenet.cli import main
from scenet.diagnostics import FINGERPRINT_KEY, Diagnostic, diagnose_file, to_sarif
from scenet.findings import outside_folder, reported_path

NOBODY = "cast: {a: {reference: nobody}}\n"
#: A panel that names a puppet file in a folder beside its own, which it may read because an
#: empty `scenet.toml` marks the folder that holds both.
BESIDE = "cast: {pip: {reference: ../puppets/pip.puppet.yaml}}\n"


def _files(document: dict[str, Any]) -> list[tuple[str, str]]:
    """Each result's uri and fingerprint."""
    return [
        (
            result["locations"][0]["physicalLocation"]["artifactLocation"]["uri"],
            result["partialFingerprints"][FINGERPRINT_KEY],
        )
        for result in document["runs"][0]["results"]
    ]


def _write(path: Path, text: str = NOBODY) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def work(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The folder `scenet check` runs in, `proj/comics` under the test's own."""
    folder = tmp_path / "proj" / "comics"
    folder.mkdir(parents=True)
    monkeypatch.chdir(folder)
    return folder


class TestAFileOutsideTheRoot:
    def test_two_files_of_one_name_are_two_files(
        self, work: Path, capsys: pytest.CaptureFixture[str]
    ):
        _write(work.parent / "a" / "x.panel.yaml")
        _write(work.parent / "b" / "x.panel.yaml")
        assert (
            main(["check", "--format", "sarif", "../a/x.panel.yaml", "../b/x.panel.yaml"]) == 1
        )
        (one, first), (two, second) = _files(json.loads(capsys.readouterr().out))
        assert one != two
        assert first != second

    def test_it_is_named_under_a_folder_made_of_a_digest(self, work: Path):
        """The form is kept by its readers, so it is held to the letter: the digest is of the
        folder as the root sees it, and so the same wherever the project is checked out."""
        path = _write(work.parent / "a" / "x.panel.yaml")
        ((uri, _),) = _files(to_sarif(diagnose_file(path), root=work))
        assert uri == f"outside/{hashlib.sha256(b'../a').hexdigest()[:12]}/x.panel.yaml"

    def test_a_puppet_outside_is_not_the_file_of_that_name_inside(
        self, work: Path, capsys: pytest.CaptureFixture[str]
    ):
        """Checked from `proj/comics`, a fault in `../puppets/pip.puppet.yaml` was reported in
        `comics/pip.puppet.yaml`, a file with nothing wrong in it."""
        _write(work.parent / "scenet.toml", "")
        _write(work.parent / "puppets" / "pip.puppet.yaml", "name: pip\nbones: 3\n")
        _write(work / "pip.puppet.yaml", "")
        _write(work / "p.panel.yaml", BESIDE)
        assert main(["check", "--format", "sarif", "p.panel.yaml"]) == 1
        named = {uri for uri, _ in _files(json.loads(capsys.readouterr().out))}
        assert len(named) == 1
        assert re.fullmatch(r"outside/[0-9a-f]{12}/pip\.puppet\.yaml", named.pop())

    def test_it_does_not_depend_on_how_the_path_was_typed(self, work: Path):
        path = _write(work.parent / "a" / "x.panel.yaml")
        typed = [Path("../a/x.panel.yaml"), path, Path("../../proj/a/x.panel.yaml")]
        reports = [_files(to_sarif(diagnose_file(one), root=work)) for one in typed]
        assert reports[0]
        assert reports[1:] == reports[:1] * 2

    def test_no_folder_outside_is_named(self, work: Path):
        """What a report must not say is where the file is: a home folder holds a name."""
        path = _write(work.parent.parent / "someone" / "x.panel.yaml")
        assert "someone" not in json.dumps(to_sarif(diagnose_file(path), root=work))

    def test_another_drive_has_no_path_from_the_root(self):
        """Windows alone has one: there the digest is of the folder's own path."""
        root = PureWindowsPath("C:/proj")
        there = outside_folder(PureWindowsPath("D:/a"), root)
        assert there == f"outside/{hashlib.sha256(b'D:/a').hexdigest()[:12]}"
        assert there != outside_folder(PureWindowsPath("D:/b"), root)

    def test_every_platform_gives_a_folder_the_same_digest(self):
        assert outside_folder(PureWindowsPath("C:/w/a"), PureWindowsPath("C:/w/p")) == (
            outside_folder(PurePosixPath("/w/a"), PurePosixPath("/w/p"))
        )


class TestNoRoot:
    """`to_sarif(found)`: the root is the working directory, as for `scenet check`."""

    def test_an_absolute_path_is_not_written(self, work: Path):
        found = diagnose_file(_write(work / "x.panel.yaml"))
        assert [uri for uri, _ in _files(to_sarif(found))] == ["x.panel.yaml"]
        assert to_sarif(found) == to_sarif(found, root=work)

    def test_nor_one_outside_the_working_directory(self, work: Path):
        found = diagnose_file(_write(work.parent / "a" / "x.panel.yaml"))
        assert str(work.parent.parent) not in json.dumps(to_sarif(found))
        assert to_sarif(found) == to_sarif(found, root=work)


class TestAUriIsAUri:
    """SARIF 2.1.0 section 3.10: a `uri` is in the form RFC 3986 gives, so what a name may
    hold and a URI may not is percent-encoded, from its UTF-8 (3.10.4)."""

    @pytest.mark.parametrize(
        ("name", "written"),
        [
            pytest.param("a b.panel.yaml", "a%20b.panel.yaml", id="space"),
            pytest.param("a#1.panel.yaml", "a%231.panel.yaml", id="hash"),
            pytest.param("\u00e9.panel.yaml", "%C3%A9.panel.yaml", id="accent"),
            pytest.param("100%25.panel.yaml", "100%2525.panel.yaml", id="percent"),
        ],
    )
    def test_a_name_is_encoded_and_its_fingerprint_is_of_the_name(
        self, work: Path, name: str, written: str
    ):
        """The fingerprint is of the name itself: encoding the uri raised no alert again."""
        path = _write(work / "one" / name)
        (item,) = diagnose_file(path)
        ((uri, fingerprint),) = _files(to_sarif([item], root=work))
        assert uri == f"one/{written}"
        assert unquote(uri) == f"one/{name}"
        parts = [item.rule, '["cast","a","reference"]', f"one/{name}"]
        assert fingerprint == hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()[:32]

    def test_one_outside_the_root_is_encoded_too(self, work: Path):
        path = _write(work.parent / "a" / "a b.panel.yaml")
        ((uri, _),) = _files(to_sarif(diagnose_file(path), root=work))
        assert uri.endswith("/a%20b.panel.yaml")

    def test_a_name_that_is_not_unicode_is_still_reported(self):
        """Linux allows one, and Python reads it as lone surrogates: the whole report was
        lost to a `UnicodeEncodeError`."""
        item = Diagnostic(rule="syntax", message="m", source=Path("\udcff") / "\udcfe.panel.yaml")
        ((uri, fingerprint),) = _files(to_sarif([item], root=Path.cwd()))
        assert re.fullmatch(r"(%[0-9A-F]{2})+/(%[0-9A-F]{2})+\.panel\.yaml", uri)
        assert len(fingerprint) == 32
        ((uri, _),) = _files(to_sarif([item], root=Path.cwd() / "deeper"))
        assert re.fullmatch(r"outside/[0-9a-f]{12}/(%[0-9A-F]{2})+\.panel\.yaml", uri)

    def test_text_that_came_from_no_file_has_a_valid_uri(self):
        item = Diagnostic(rule="syntax", message="m")
        ((uri, _),) = _files(to_sarif([item]))
        assert uri == "%3Cstring%3E"


def test_a_file_inside_the_root_is_named_from_it(work: Path):
    assert reported_path(work / "sub" / "x.panel.yaml", root=work) == "sub/x.panel.yaml"
