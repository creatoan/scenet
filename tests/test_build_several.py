"""`scenet build` given several sources, as `scenet check` already is.

Each source is built as it is when given alone, in the order given, in one process, so the
fonts, the kerning and the puppet library load once instead of once a document. What only
several sources raise is stated here: `-o` must be a folder, two sources may not write the
same file, a source that fails does not stop the others, and each note names its source.
"""

import shutil
import struct
from pathlib import Path
from unittest.mock import ANY

import pytest

import scenet.cli
from scenet.cli import main
from tests.images import tiny_png

#: A panel the camera has to retreat for, so that it has a note to say.
CROWD = "camera: {shot: close_up}\ncast:\n" + "".join(
    f"  a{i}: {{reference: alice}}\n" for i in range(4)
)
PANEL = "cast: {alice: {reference: alice}}\nscript: [{say: {by: alice, text: Hello.}}]\n"
SCENE = (
    "cast: {alice: {reference: alice}}\n"
    "pages: [{tiers: [{panels: [one, two]}]}]\n"
    "panels: {one: {}, two: {}}\n"
)
BROKEN = "cast: {alice: {reference: alice}}\nscript: [{say: {by: nobody, text: Hi.}}]\n"
PICTURE = tiny_png(3, 2)
OTHER = tiny_png(5, 4)


def _files(root: Path) -> dict[str, bytes]:
    """Every file under `root`, by its path from it."""
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def _documents(folder: Path) -> list[Path]:
    """A panel with a note, a scene with pages and a panel, each written in `folder`."""
    folder.mkdir(parents=True, exist_ok=True)
    written = []
    for name, text in [
        ("crowd.panel.yaml", CROWD),
        ("story.scene.yaml", SCENE),
        ("duel.panel.yaml", PANEL),
    ]:
        (folder / name).write_text(text, encoding="utf-8")
        written.append(folder / name)
    return written


@pytest.fixture(autouse=True)
def _here(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Every path a test gives is relative, as a reader types it."""
    monkeypatch.chdir(tmp_path)


class TestEachSourceIsBuiltAsItIsAlone:
    FLAGS = ("--core", "--debug", "--strip", "--pdf", "--conditioning")

    @pytest.mark.parametrize("output", [None, "out", "out/"])
    def test_the_same_files_and_the_same_bytes(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], output: str | None
    ):
        alone = [Path("alone") / path.name for path in _documents(tmp_path / "alone")]
        together = [Path("together") / path.name for path in _documents(tmp_path / "together")]
        written = [] if output is None else ["-o", output]
        for source in alone:
            folder = [] if output is None else ["-o", f"alone-{output}"]
            assert main(["build", str(source), *folder, *self.FLAGS, "--quiet"]) == 0
        assert main(["build", *map(str, together), *written, *self.FLAGS, "--quiet"]) == 0
        assert capsys.readouterr() == ("", "")
        if output is None:
            assert _files(tmp_path / "together") == _files(tmp_path / "alone")
        else:
            assert _files(tmp_path / "out") == _files(tmp_path / "alone-out")
            assert len(_files(tmp_path / "out")) > 20

    def test_what_is_said_is_each_one_s_in_the_order_given(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ):
        """Each source's `wrote` lines on stdout and its notes on stderr, naming their source."""
        sources = [Path("docs") / path.name for path in _documents(tmp_path / "docs")]
        sources.reverse()
        out = err = ""
        for source in sources:
            assert main(["build", str(source), "--strip"]) == 0
            said = capsys.readouterr()
            out += said.out
            err += "".join(
                f"note: {source}: {line.removeprefix('note: ')}\n"
                if line.startswith("note: ")
                else f"{line}\n"
                for line in said.err.splitlines()
            )
        assert main(["build", *map(str, sources), "--strip"]) == 0
        said = capsys.readouterr()
        assert (said.out, said.err) == (out, err)
        assert f"{Path('docs/crowd.panel.yaml')}: note: camera-retreated: camera" in said.err

    def test_one_source_names_itself_in_its_notes_too(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ):
        (tmp_path / "crowd.panel.yaml").write_text(CROWD, encoding="utf-8")
        assert main(["build", "crowd.panel.yaml"]) == 0
        assert capsys.readouterr().err.startswith("crowd.panel.yaml: note: camera-retreated: ")

    def test_the_same_source_twice_is_a_clash(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ):
        (tmp_path / "duel.panel.yaml").write_text(PANEL, encoding="utf-8")
        assert main(["build", "duel.panel.yaml", "duel.panel.yaml"]) == 2
        assert "duel.svg" in capsys.readouterr().err
        assert sorted(_files(tmp_path)) == ["duel.panel.yaml"]


class TestOutputIsAFolder:
    @pytest.mark.parametrize("output", ["out.svg", "out/one.svg", "out.pdf", "OUT.SVG"])
    def test_a_file_name_is_refused_before_anything_is_written(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], output: str
    ):
        _documents(tmp_path / "docs")
        before = _files(tmp_path)
        assert main(["build", "docs/duel.panel.yaml", "docs/crowd.panel.yaml", "-o", output]) == 2
        assert _files(tmp_path) == before
        err = capsys.readouterr().err
        assert err.startswith("scenet: ")
        assert "several sources" in err
        assert output in err
        assert f"{Path(output).with_suffix('')}/" in err

    def test_a_folder_that_exists_is_one_even_with_a_dot(self, tmp_path: Path):
        _documents(tmp_path / "docs")
        (tmp_path / "out.svg").mkdir()
        assert (
            main(["build", "docs/duel.panel.yaml", "docs/crowd.panel.yaml", "-o", "out.svg"]) == 0
        )
        assert sorted(_files(tmp_path / "out.svg")) == ["crowd.svg", "duel.svg"]


class TestTwoSourcesNeverWriteTheSameFile:
    def test_the_same_name_beside_each_other(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ):
        (tmp_path / "duel.panel.yaml").write_text(PANEL, encoding="utf-8")
        (tmp_path / "duel.scene.yaml").write_text(PANEL, encoding="utf-8")
        (tmp_path / "other.panel.yaml").write_text(PANEL, encoding="utf-8")
        before = _files(tmp_path)
        assert (
            main(["build", "other.panel.yaml", "duel.panel.yaml", "duel.scene.yaml", "--core"]) == 2
        )
        assert _files(tmp_path) == before
        err = capsys.readouterr().err
        assert "duel.panel.yaml" in err
        assert "duel.scene.yaml" in err

    def test_the_same_name_from_two_folders_into_one(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ):
        for folder in ("a", "b"):
            (tmp_path / folder).mkdir()
            (tmp_path / folder / "duel.panel.yaml").write_text(PANEL, encoding="utf-8")
        assert main(["build", "a/duel.panel.yaml", "b/duel.panel.yaml", "-o", "out/"]) == 2
        assert not (tmp_path / "out").exists()
        err = capsys.readouterr().err
        assert str(Path("out/duel.svg")) in err

    def test_names_are_compared_ignoring_case(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ):
        for folder, name in (("a", "duel"), ("b", "DUEL")):
            (tmp_path / folder).mkdir()
            (tmp_path / folder / f"{name}.panel.yaml").write_text(PANEL, encoding="utf-8")
        assert main(["build", "a/duel.panel.yaml", "b/DUEL.panel.yaml", "-o", "out"]) == 2
        assert not (tmp_path / "out").exists()
        assert capsys.readouterr().err == (
            f"scenet: {Path('a/duel.panel.yaml')} and {Path('b/DUEL.panel.yaml')} would both "
            f"write {Path('out/DUEL.svg')} (and {Path('out/duel.svg')}); build them into "
            "different folders, or one at a time\n"
        )

    def test_one_picture_two_documents_link_is_copied_once(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ):
        (tmp_path / "art").mkdir()
        (tmp_path / "art" / "street.png").write_bytes(PICTURE)
        for name in ("one", "two"):
            (tmp_path / f"{name}.panel.yaml").write_text(
                f"{PANEL}setting: {{image: art/street.png}}\n", encoding="utf-8"
            )
        assert main(["build", "one.panel.yaml", "two.panel.yaml", "-o", "out"]) == 0
        assert _files(tmp_path / "out")["art/street.png"] == PICTURE
        out = capsys.readouterr().out
        assert out.count("wrote") == 3

    def test_two_pictures_at_one_link_are_a_clash(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ):
        for folder, picture in (("a", PICTURE), ("b", OTHER)):
            (tmp_path / folder / "art").mkdir(parents=True)
            (tmp_path / folder / "art" / "street.png").write_bytes(picture)
            (tmp_path / folder / f"{folder}.panel.yaml").write_text(
                f"{PANEL}setting: {{image: art/street.png}}\n", encoding="utf-8"
            )
        assert main(["build", "a/a.panel.yaml", "b/b.panel.yaml", "-o", "out"]) == 2
        assert not (tmp_path / "out").exists()
        assert str(Path("out/art/street.png")) in capsys.readouterr().err


class TestAFileIsOneFileHoweverItIsSpelled:
    """Two spellings of one file are one file: absolute and relative, `..`, a linked folder."""

    @pytest.mark.parametrize("spelling", ["absolute", "dot-dot", "link"])
    def test_two_documents_writing_it_are_a_clash(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], spelling: str
    ):
        (tmp_path / "c").mkdir()
        (tmp_path / "docs").mkdir()
        (tmp_path / "c" / "duel.panel.yaml").write_text(PANEL, encoding="utf-8")
        (tmp_path / "c" / "duel.scene.yaml").write_text(PANEL, encoding="utf-8")
        if spelling == "link":
            try:
                (tmp_path / "link").symlink_to(tmp_path / "c", target_is_directory=True)
            except OSError:
                pytest.skip("this system makes no symbolic link here")
        second = {
            "absolute": str(tmp_path / "c" / "duel.scene.yaml"),
            "dot-dot": str(Path("docs/../c/duel.scene.yaml")),
            "link": str(Path("link/duel.scene.yaml")),
        }[spelling]
        before = _files(tmp_path / "c")
        assert main(["build", str(Path("c/duel.panel.yaml")), second]) == 2
        assert _files(tmp_path / "c") == before
        assert "would both write" in capsys.readouterr().err

    @pytest.mark.parametrize("there", [False, True], ids=["new", "existing"])
    def test_two_pictures_whose_links_differ_in_case_are_a_clash(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], there: bool
    ):
        """Merged, only `Art/s.png` would be written, and `art/s.png` would not be found.

        With `out/Art/` already there, Windows resolves `out/art/s.png` to `out/Art/s.png`,
        so the paths are compared as written, not as resolved.
        """
        if there:
            (tmp_path / "out" / "Art").mkdir(parents=True)
        for folder, link in (("a", "Art/s.png"), ("b", "art/s.png")):
            (tmp_path / folder / Path(link).parent).mkdir(parents=True)
            (tmp_path / folder / link).write_bytes(PICTURE)
            (tmp_path / folder / f"{folder}.panel.yaml").write_text(
                f"{PANEL}setting: {{image: {link}}}\n", encoding="utf-8"
            )
        assert main(["build", "a/a.panel.yaml", "b/b.panel.yaml", "-o", "out"]) == 2
        assert _files(tmp_path / "out") == {}
        assert "would both write" in capsys.readouterr().err

    def test_one_document_writing_one_file_twice_does_as_it_does_alone(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ):
        """`art/x.png` and `art/sub/../x.png` are one file, which `_refuse_clashes` lets one
        document write twice; among several documents it still does."""
        (tmp_path / "art" / "sub").mkdir(parents=True)
        (tmp_path / "art" / "x.png").write_bytes(PICTURE)
        (tmp_path / "two.scene.yaml").write_text(
            "cast: {alice: {reference: alice}}\npanels:\n"
            "  one: {setting: {image: art/x.png}}\n"
            "  two: {setting: {image: art/sub/../x.png}}\n",
            encoding="utf-8",
        )
        (tmp_path / "duel.panel.yaml").write_text(PANEL, encoding="utf-8")
        assert main(["build", "two.scene.yaml", "-o", "first"]) == 0
        alone = capsys.readouterr()
        assert main(["build", "two.scene.yaml", "duel.panel.yaml", "-o", "out"]) == 0
        together = capsys.readouterr()
        said = alone.out.replace("first", "out").splitlines()
        assert together.out.splitlines()[: len(said)] == said
        noted = [
            line.replace("note: ", "note: two.scene.yaml: ", 1).replace("first", "out")
            for line in alone.err.splitlines()
        ]
        assert noted
        assert together.err.splitlines()[: len(noted)] == noted
        assert sum(line.startswith("wrote") for line in said) == 4
        assert _files(tmp_path / "out") == {**_files(tmp_path / "first"), "duel.svg": ANY}

    def test_a_picture_replaced_once_is_said_once(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ):
        (tmp_path / "art").mkdir()
        (tmp_path / "art" / "street.png").write_bytes(PICTURE)
        (tmp_path / "out" / "art").mkdir(parents=True)
        (tmp_path / "out" / "art" / "street.png").write_bytes(OTHER)
        for name in ("one", "two"):
            (tmp_path / f"{name}.panel.yaml").write_text(
                f"{PANEL}setting: {{image: art/street.png}}\n", encoding="utf-8"
            )
        assert main(["build", "one.panel.yaml", "two.panel.yaml", "-o", "out", "--quiet"]) == 0
        assert (tmp_path / "out" / "art" / "street.png").read_bytes() == PICTURE
        assert capsys.readouterr().err == (
            f"scenet: replaced {Path('out/art/street.png')}, which was not the picture "
            "art/street.png the document links\n"
        )

    @pytest.mark.parametrize("order", ["reader-first", "reader-last"])
    def test_a_copy_over_a_file_another_document_reads_is_refused(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], order: str
    ):
        """`a`'s copy of its `img.png` would replace `b/img.png`, which `b` draws."""
        for folder, picture in (("a", PICTURE), ("b", OTHER)):
            (tmp_path / folder).mkdir()
            (tmp_path / folder / "img.png").write_bytes(picture)
            (tmp_path / folder / f"{folder}.panel.yaml").write_text(
                f"{PANEL}setting: {{image: img.png}}\n", encoding="utf-8"
            )
        sources = ["a/a.panel.yaml", "b/b.panel.yaml"]
        if order == "reader-first":
            sources.reverse()
        before = _files(tmp_path)
        assert main(["build", *sources, "-o", "b/"]) == 2
        assert _files(tmp_path) == before
        assert capsys.readouterr().err == (
            f"scenet: {Path('a/a.panel.yaml')} would write {Path('b/img.png')}, which "
            f"{Path('b/b.panel.yaml')} reads; build them into different folders, or one at "
            "a time\n"
        )


class TestASourceThatFails:
    def test_the_others_are_still_built_and_it_exits_1(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ):
        _documents(tmp_path / "docs")
        (tmp_path / "docs" / "broken.panel.yaml").write_text(BROKEN, encoding="utf-8")
        sources = ["docs/duel.panel.yaml", "docs/broken.panel.yaml", "docs/crowd.panel.yaml"]
        assert main(["build", *sources, "-o", "out", "--quiet"]) == 1
        assert sorted(_files(tmp_path / "out")) == ["crowd.svg", "duel.svg"]
        err = capsys.readouterr().err
        assert err.startswith(f"scenet: {Path('docs/broken.panel.yaml')}:")
        assert err.count("\n") == 1

    @pytest.mark.parametrize(
        "text",
        ["cast: [\n", "cast:\n  a: {reference: nobody}\n"],
        ids=["found-reading-it", "found-compiling-it"],
    )
    def test_the_line_is_the_one_it_says_alone(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str
    ):
        """Named once: a line that starts with the document is said as it is alone."""
        (tmp_path / "bad.panel.yaml").write_text(text, encoding="utf-8")
        (tmp_path / "duel.panel.yaml").write_text(PANEL, encoding="utf-8")
        assert main(["build", "bad.panel.yaml"]) == 1
        alone = capsys.readouterr().err
        assert alone.startswith("scenet: bad.panel.yaml:")
        assert main(["build", "duel.panel.yaml", "bad.panel.yaml", "--quiet"]) == 1
        assert capsys.readouterr().err == alone

    def test_a_wider_root_before_does_not_widen_the_next(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ):
        """`sub/b` may not read `../secret.png` alone, and may not after `a` either."""
        (tmp_path / "secret.png").write_bytes(PICTURE)
        (tmp_path / "a.panel.yaml").write_text(
            f"{PANEL}setting: {{image: secret.png}}\n", encoding="utf-8"
        )
        (tmp_path / "sub").mkdir()
        (tmp_path / "sub" / "b.panel.yaml").write_text(
            f"{PANEL}setting: {{image: ../secret.png}}\n", encoding="utf-8"
        )
        source = str(Path("sub/b.panel.yaml"))
        assert main(["build", source, "--quiet"]) == 1
        alone = capsys.readouterr().err
        assert alone.startswith(f"scenet: {source}:")
        assert main(["build", "a.panel.yaml", source, "--quiet"]) == 1
        assert capsys.readouterr().err == alone
        assert (tmp_path / "a.svg").exists()
        assert not (tmp_path / "sub" / "b.svg").exists()

    def test_every_failure_is_reported(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]):
        for name in ("one", "two"):
            (tmp_path / f"{name}.panel.yaml").write_text(BROKEN, encoding="utf-8")
        assert main(["build", "one.panel.yaml", "two.panel.yaml"]) == 1
        err = capsys.readouterr().err.splitlines()
        assert [line.split(":")[1] for line in err] == [" one.panel.yaml", " two.panel.yaml"]

    def test_a_failure_with_no_line_names_its_document(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
        monkeypatch: pytest.MonkeyPatch,
    ):
        """Alone, `scenet: unknown character ...`; among others it says which document. The
        check places every fault of a document, so here it is one that finds nothing."""

        def nothing(*args: object, **kwargs: object) -> list[object]:
            return []

        monkeypatch.setattr("scenet.diagnostics.diagnose", nothing)
        (tmp_path / "bad.panel.yaml").write_text("cast:\n  a: {reference: nobody}\n", "utf-8")
        (tmp_path / "duel.panel.yaml").write_text(PANEL, encoding="utf-8")
        assert main(["build", "duel.panel.yaml", "bad.panel.yaml", "--quiet"]) == 1
        assert capsys.readouterr().err.startswith("scenet: bad.panel.yaml: unknown character")

    def test_a_picture_print_cannot_carry_fails_that_document_alone(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ):
        """A JPEG of twelve bits a sample, which PDF cannot hold, as `tests/test_cli_pdf.py`."""
        (tmp_path / "art").mkdir()
        frame = struct.pack(">BHHB", 12, 300, 400, 3) + bytes(9)
        jpeg = bytes([0xFF, 0xD8, 0xFF, 0xC0]) + struct.pack(">H", len(frame) + 2) + frame
        (tmp_path / "art" / "p.jpg").write_bytes(jpeg + bytes([0xFF, 0xD9]))
        (tmp_path / "art.panel.yaml").write_text(
            f"{PANEL}setting: {{image: art/p.jpg}}\n", encoding="utf-8"
        )
        (tmp_path / "duel.panel.yaml").write_text(PANEL, encoding="utf-8")
        sources = ["art.panel.yaml", "duel.panel.yaml"]
        assert main(["build", *sources, "--pdf", "-o", "out", "--quiet"]) == 1
        assert sorted(_files(tmp_path / "out")) == ["duel.pdf", "duel.svg"]
        err = capsys.readouterr().err
        assert err.startswith("scenet: art.panel.yaml: ")
        assert "art/p.jpg" in err

    def test_a_document_whose_own_outputs_clash_fails_alone_with_2(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ):
        (tmp_path / "clash.scene.yaml").write_text(
            "cast: {alice: {reference: alice}}\npanels: {one: {}, strip: {}}\n", encoding="utf-8"
        )
        (tmp_path / "broken.panel.yaml").write_text(BROKEN, encoding="utf-8")
        (tmp_path / "duel.panel.yaml").write_text(PANEL, encoding="utf-8")
        sources = ["broken.panel.yaml", "clash.scene.yaml", "duel.panel.yaml"]
        assert main(["build", *sources, "--strip", "-o", "out", "--quiet"]) == 2
        assert sorted(_files(tmp_path / "out")) == ["duel.svg"]
        assert "clash.strip.svg" in capsys.readouterr().err


class TestALinkThatLoops:
    """Python 3.12 raises on resolving a symbolic link that loops, even when not strict;
    a write there fails, and says so, as it does on main, and is no internal error."""

    @pytest.fixture
    def loop(self, tmp_path: Path) -> Path:
        try:
            (tmp_path / "loop").symlink_to("loop")
        except OSError:
            pytest.skip("this system makes no symbolic link here")
        for name in ("one", "two"):
            (tmp_path / f"{name}.panel.yaml").write_text(PANEL, encoding="utf-8")
        return tmp_path / "loop"

    @pytest.mark.parametrize(
        "argv",
        [
            ["one.panel.yaml", "-o", "loop/one.svg"],
            ["one.panel.yaml", "-o", "loop/"],
            ["one.panel.yaml", "two.panel.yaml", "-o", "loop/"],
        ],
        ids=["one-file", "one-folder", "several"],
    )
    def test_a_write_through_it_fails_as_a_file_does(
        self, loop: Path, capsys: pytest.CaptureFixture[str], argv: list[str]
    ):
        assert main(["build", *argv]) == 1
        err = capsys.readouterr().err
        assert err.startswith("scenet: loop")
        assert "internal error" not in err


class TestRefusedBeforeAnythingIsBuilt:
    def test_every_missing_source_is_named(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ):
        (tmp_path / "duel.panel.yaml").write_text(PANEL, encoding="utf-8")
        assert main(["build", "nope.panel.yaml", "duel.panel.yaml", "gone.script"]) == 2
        assert capsys.readouterr().err == (
            "scenet: no such file: nope.panel.yaml\nscenet: no such file: gone.script\n"
        )
        assert sorted(_files(tmp_path)) == ["duel.panel.yaml"]

    def test_an_unsupported_extension(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]):
        (tmp_path / "duel.panel.yaml").write_text(PANEL, encoding="utf-8")
        (tmp_path / "notes.txt").write_text("", encoding="utf-8")
        assert main(["build", "duel.panel.yaml", "notes.txt"]) == 2
        assert "notes.txt: unsupported extension" in capsys.readouterr().err
        assert sorted(_files(tmp_path)) == ["duel.panel.yaml", "notes.txt"]

    def test_a_root_that_does_not_hold_every_source(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ):
        for folder in ("a", "b"):
            (tmp_path / folder).mkdir()
            (tmp_path / folder / f"{folder}.panel.yaml").write_text(PANEL, encoding="utf-8")
        assert main(["build", "a/a.panel.yaml", "b/b.panel.yaml", "--root", "a"]) == 2
        assert f"{Path('b/b.panel.yaml')} is outside --root a" in capsys.readouterr().err
        assert sorted(_files(tmp_path)) == ["a/a.panel.yaml", "b/b.panel.yaml"]

    def test_with_no_root_each_document_has_its_own(self, tmp_path: Path):
        """A picture is found from each document's folder, as it is when built alone."""
        for folder in ("a", "b"):
            (tmp_path / folder / "art").mkdir(parents=True)
            (tmp_path / folder / "art" / f"{folder}.png").write_bytes(PICTURE)
            (tmp_path / folder / f"{folder}.panel.yaml").write_text(
                f"{PANEL}setting: {{image: art/{folder}.png}}\n", encoding="utf-8"
            )
        assert main(["build", "a/a.panel.yaml", "b/b.panel.yaml", "--quiet"]) == 0


class TestWatch:
    def test_every_source_is_watched_and_rebuilt(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        _documents(tmp_path / "docs")
        (tmp_path / "docs" / "art").mkdir()
        (tmp_path / "docs" / "art" / "p.png").write_bytes(PICTURE)
        (tmp_path / "docs" / "crowd.panel.yaml").write_text(
            f"{CROWD}setting: {{image: art/p.png}}\n", encoding="utf-8"
        )
        watched: list[set[Path]] = []

        def once(dependencies: set[Path], rebuild: object) -> None:
            """The watcher, which sees one change and stops."""
            watched.append(set(dependencies))
            for written in (tmp_path / "out").rglob("*.svg"):
                written.unlink()
            assert callable(rebuild)
            rebuild()

        monkeypatch.setattr(scenet.cli, "watch_loop", once)
        sources = ["docs/duel.panel.yaml", "docs/crowd.panel.yaml"]
        assert main(["build", *sources, "-o", "out", "--watch", "--quiet"]) == 0
        (dependencies,) = watched
        assert {(tmp_path / source).resolve() for source in sources} <= dependencies
        assert (tmp_path / "docs" / "art" / "p.png").resolve() in dependencies
        assert sorted(_files(tmp_path / "out")) == ["art/p.png", "crowd.svg", "duel.svg"]

    def test_a_refusal_is_watched_through_as_one_source_s_is(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ):
        _documents(tmp_path / "docs")

        def stop(dependencies: set[Path], rebuild: object) -> None:
            """The watcher, stopped at once."""

        monkeypatch.setattr(scenet.cli, "watch_loop", stop)
        sources = ["docs/duel.panel.yaml", "docs/gone.panel.yaml"]
        assert main(["build", *sources, "--watch"]) == 2
        assert "no such file" in capsys.readouterr().err


class TestTheGallery:
    def test_every_document_builds_into_one_folder(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ):
        """The case this was made for: every gallery document, in one call, into `out/`."""
        gallery = Path(__file__).parent.parent / "examples" / "gallery"
        shutil.copytree(gallery, tmp_path / "gallery")
        sources = sorted(
            path.relative_to(tmp_path).as_posix()
            for path in (tmp_path / "gallery").iterdir()
            if path.name.endswith((".panel.yaml", ".scene.yaml", ".script"))
        )
        assert len(sources) > 50
        assert main(["build", *sources, "-o", "out", "--quiet"]) == 0
        assert capsys.readouterr().err == ""
