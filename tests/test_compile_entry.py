"""The one entry point: `scenet.compile` for any document, `compile_panel` for one panel (#437).

`compile` takes a document's text, or a `Path` to its file, in any syntax Scenet reads, and
returns a `Book`; `compile_panel` is the same for a document of one panel, and returns its
`CompileResult`. Each replaced several functions that differed in what they took and what
they returned, so these hold that the replacements compile exactly what `scenet build`
does, byte for byte.
"""

import os
from pathlib import Path, PurePath

import pytest

import scenet
from scenet import Book, CompileResult, Limits, PanelSyntaxError, SourceError
from scenet.frontends.positions import DOCUMENT_START

ROOT = Path(__file__).resolve().parent.parent
GALLERY = ROOT / "examples" / "gallery"
CORES = ROOT / "tests" / "golden" / "core"

#: Every gallery document, as `scenet build` reads them for the goldens.
DOCUMENTS = sorted(
    path
    for path in GALLERY.iterdir()
    if path.name.endswith((".panel.yaml", ".scene.yaml", ".script"))
)

PANEL = "cast: {a: {reference: alice}}\nscript: [{say: {by: a, text: Hi.}}]\n"
SCENE = "cast: {a: {reference: alice}}\npanels: {one: {}, two: {}}\n"
SCRIPT = "---\ncast: {A: {reference: alice}}\n---\nPANEL 1\nA\nHi.\n"
JSON = '{"cast": {"a": {"reference": "alice"}}}'
TWO = "cast: {a: {reference: alice}, b: {reference: bob}}\n"


def _stem(path: Path) -> str:
    """What `scenet build` names a document's outputs after: no `.panel`, `.scene` or syntax."""
    for suffix in (".panel.yaml", ".scene.yaml", ".script"):
        if path.name.endswith(suffix):
            return path.name.removesuffix(suffix)
    raise AssertionError(path)


def _cores(stem: str, book: Book) -> dict[str, str]:
    """Each Core a book compiles to, by the golden file `scenet build --core` writes it as."""
    single = list(book.panels) == ["panel"]
    cores = {
        f"{stem}.core.json" if single else f"{stem}.{name}.core.json": result.core.to_json()
        for name, result in book.panels.items()
    }
    cores.update(
        (f"{stem}.page-{number}.core.json", page.to_json())
        for number, page in enumerate(book.pages, start=1)
    )
    return cores


class TestTheGalleryCompilesAsItsGoldens:
    @pytest.mark.parametrize("path", DOCUMENTS, ids=lambda path: path.name)
    def test_a_path_compiles_to_its_goldens(self, path: Path):
        """What `scenet.compile` makes of a file is what `scenet build` wrote, byte for byte."""
        cores = _cores(_stem(path), scenet.compile(path))
        assert cores
        for name, core in cores.items():
            assert core == (CORES / name).read_text(encoding="utf-8"), name

    @pytest.mark.parametrize("path", DOCUMENTS, ids=lambda path: path.name)
    def test_its_text_compiles_as_the_file_does(self, path: Path):
        """The text, with the path it came from, is the file: same syntax, same folder."""
        text = path.read_text(encoding="utf-8")
        stem = _stem(path)
        assert _cores(stem, scenet.compile(text, path=path)) == _cores(stem, scenet.compile(path))


class TestSyntax:
    @pytest.mark.parametrize(
        ("name", "text"),
        [
            ("a.panel.yaml", PANEL),
            ("a.scene.YML", SCENE),
            ("a.script", SCRIPT),
            ("a.JSON", JSON),
        ],
    )
    def test_it_is_guessed_from_the_lowercased_suffix(self, tmp_path: Path, name: str, text: str):
        path = tmp_path / name
        path.write_text(text, encoding="utf-8")
        assert scenet.compile(path).panels
        assert scenet.compile(text, path=path).panels

    def test_text_with_no_path_is_yaml(self):
        assert list(scenet.compile(SCENE).panels) == ["one", "two"]

    def test_json_is_yaml_s_carrier(self):
        assert list(scenet.compile(JSON).panels) == ["panel"]

    def test_syntax_names_it_for_plain_text(self):
        assert list(scenet.compile(SCRIPT, syntax="script").panels) == ["1"]

    def test_syntax_wins_over_the_suffix(self, tmp_path: Path):
        path = tmp_path / "written.txt"
        path.write_text(SCRIPT, encoding="utf-8")
        assert list(scenet.compile(path, syntax="script").panels) == ["1"]

    @pytest.mark.parametrize("name", ["notes.txt", "panel", "a.yaml.bak"])
    def test_an_unknown_suffix_is_a_source_error(self, tmp_path: Path, name: str):
        path = tmp_path / name
        path.write_text(PANEL, encoding="utf-8")
        with pytest.raises(SourceError, match="unsupported extension"):
            scenet.compile(path)
        with pytest.raises(SourceError, match="unsupported extension"):
            scenet.compile(PANEL, path=path)

    def test_an_unknown_syntax_is_a_source_error(self):
        with pytest.raises(SourceError, match="unknown syntax 'toml'"):
            scenet.compile(PANEL, syntax="toml")

    def test_a_path_given_as_text_is_said_to_be_one(self):
        """A file name in a `str` is a document of one word: the error says to pass a Path."""
        with pytest.raises(SourceError) as caught:
            scenet.compile("examples/gallery/01-two-characters.panel.yaml")
        assert any("Path(" in note for note in caught.value.__notes__)

    def test_a_document_is_not_said_to_be_a_path(self):
        with pytest.raises(SourceError) as caught:
            scenet.compile("panel: {size: [0, 100]}")
        assert not getattr(caught.value, "__notes__", [])

    def test_path_may_be_a_str(self, tmp_path: Path):
        """`path=` as a `str` is the same path: the syntax and the folder are its."""
        path = tmp_path / "a.script"
        assert list(scenet.compile(SCRIPT, path=str(path)).panels) == ["1"]
        with pytest.raises(SourceError) as caught:
            scenet.compile("panel: {size: [0, 100]}", path=str(tmp_path / "a.panel.yaml"))
        assert caught.value.source == tmp_path / "a.panel.yaml"

    def test_any_path_like_is_a_path(self, tmp_path: Path):
        """A path-like that is not a `Path` -- a `PurePath`, an `os.DirEntry` -- is one too."""
        path = tmp_path / "a.scene.yaml"
        path.write_text(SCENE, encoding="utf-8")
        (entry,) = os.scandir(tmp_path)
        assert list(scenet.compile(entry).panels) == ["one", "two"]
        assert list(scenet.compile(SCENE, path=PurePath(path)).panels) == ["one", "two"]
        assert scenet.compile_panel(SCENE.replace("panels: {one: {}, two: {}}\n", ""), path=entry)

    def test_a_path_and_a_path_is_refused(self, tmp_path: Path):
        """`path=` names where a text came from: a file is its own."""
        path = tmp_path / "a.panel.yaml"
        path.write_text(PANEL, encoding="utf-8")
        with pytest.raises(SourceError, match="path="):
            scenet.compile(path, path=path)


class TestCompilePanel:
    def test_it_returns_the_panel(self):
        result = scenet.compile_panel(PANEL)
        assert isinstance(result, CompileResult)
        assert result.core.balloons[0].lines == ("Hi.",)

    def test_it_is_the_panel_compile_returns(self, tmp_path: Path):
        path = tmp_path / "a.panel.yaml"
        path.write_text(PANEL, encoding="utf-8")
        alone = scenet.compile_panel(path).core.to_json()
        assert alone == scenet.compile(path).panels["panel"].core.to_json()
        assert alone == scenet.compile_panel(PANEL, path=path).core.to_json()

    @pytest.mark.parametrize(
        ("text", "syntax"), [(SCENE, None), (SCRIPT, "script"), ("panels: {one: {}}", "yaml")]
    )
    def test_a_scene_is_refused_with_what_to_call(self, text: str, syntax: str | None):
        """A scene or a script is a book, not a panel: the error names `compile`."""
        with pytest.raises(SourceError, match=r"scenet\.compile\b") as caught:
            scenet.compile_panel(text, syntax=syntax)
        assert caught.value.rule == "document-kind"

    def test_a_bad_panel_is_refused_as_compile_refuses_it(self):
        with pytest.raises(PanelSyntaxError) as alone:
            scenet.compile_panel("panel: {size: [0, 100]}")
        with pytest.raises(PanelSyntaxError) as whole:
            scenet.compile("panel: {size: [0, 100]}")
        assert (alone.value.rule, alone.value.loc, str(alone.value)) == (
            whole.value.rule,
            whole.value.loc,
            str(whole.value),
        )


class TestLimits:
    def test_a_tighter_limit_is_a_located_limit_error(self):
        with pytest.raises(PanelSyntaxError) as caught:
            scenet.compile(TWO, limits=Limits(actors_per_panel=1))
        assert caught.value.rule == "limit"
        assert caught.value.loc == ("cast",)
        assert "at most 1 people" in str(caught.value)
        (finding,) = caught.value.findings
        assert finding.region is not None
        assert finding.region.start.line == 1

    def test_in_a_scene_it_names_the_panel(self):
        text = "panels: {p: {cast: {a: {reference: alice}, b: {reference: bob}}}}\n"
        with pytest.raises(PanelSyntaxError) as caught:
            scenet.compile(text, limits=Limits(actors_per_panel=1))
        assert caught.value.loc == ("panels", "p", "cast")

    def test_a_script_is_held_at_its_start(self):
        """A comic script has no place for a path: the limit is placed at the start, as
        `scenet check` and the MCP server place it, never left without one."""
        script = (
            "---\ncast: {A: {reference: alice}, B: {reference: bob}}\n---\n"
            "PANEL 1\nA\nHi.\n\nB\nHello.\n"
        )
        with pytest.raises(PanelSyntaxError) as caught:
            scenet.compile(script, syntax="script", limits=Limits(actors_per_panel=1))
        assert caught.value.rule == "limit"
        (finding,) = caught.value.findings
        assert finding.region == DOCUMENT_START

    def test_compile_panel_holds_to_them_too(self):
        with pytest.raises(PanelSyntaxError, match="at most 1 people"):
            scenet.compile_panel(TWO, limits=Limits(actors_per_panel=1))

    def test_within_them_it_compiles(self):
        assert scenet.compile(TWO, limits=Limits(actors_per_panel=2)).panels

    def test_a_file_is_named(self, tmp_path: Path):
        path = tmp_path / "two.panel.yaml"
        path.write_text(TWO, encoding="utf-8")
        with pytest.raises(PanelSyntaxError) as caught:
            scenet.compile(path, limits=Limits(actors_per_panel=1))
        assert caught.value.source == path


class TestDependencies:
    def test_a_path_records_itself_and_what_it_reads(self, tmp_path: Path):
        path = GALLERY / "42-your-own-font.scene.yaml"
        read: set[Path] = set()
        scenet.compile(path, dependencies=read)
        assert path.resolve() in read
        assert any(found.suffix == ".ttf" for found in read)

    def test_text_records_what_it_reads(self):
        path = GALLERY / "42-your-own-font.scene.yaml"
        read: set[Path] = set()
        scenet.compile(path.read_text(encoding="utf-8"), path=path, dependencies=read)
        assert any(found.suffix == ".ttf" for found in read)

    def test_compile_panel_records_them_too(self, tmp_path: Path):
        path = tmp_path / "a.panel.yaml"
        path.write_text(PANEL, encoding="utf-8")
        read: set[Path] = set()
        scenet.compile_panel(path, dependencies=read)
        assert path.resolve() in read
