"""Documents are IR: every frontend returns a `DocumentIR`, and one registry names them (#438).

A syntax is one entry in :data:`scenet.frontends.registry.SYNTAXES`. The pipeline, the CLI,
`scenet check`, the MCP server and the playground all find a frontend there, so a syntax
added there and nowhere else compiles through each of them -- which the dummy syntax below
proves by touching nothing else.
"""

from pathlib import Path
from typing import Any

import anyio
import pytest
from mcp import Client
from mcp.types import CallToolResult

import scenet
from scenet import pipeline
from scenet.cli import main
from scenet.diagnostics import Diagnostic, diagnose, diagnose_file, diagnose_source
from scenet.errors import PanelSyntaxError, ScriptSyntaxError, SourceError
from scenet.frontends.registry import (
    SYNTAXES,
    Frontend,
    frontend_for,
    frontend_named,
    load_document,
)
from scenet.ir import DocumentIR, PanelIR
from scenet.mcp import build_server
from scenet.pipeline import compile_book_file, compile_script, compile_text

SCRIPT = (
    "---\n"
    "meta: {tool: drafts}\n"
    "cast: {ALICE: {reference: alice}, BOB: {reference: bob}}\n"
    "---\n"
    "PANEL 1\n"
    "ALICE\n"
    "\n"
    "BOB\n"
    "Hello.\n"
)


class TestEveryFrontendReturnsDocumentIR:
    @pytest.mark.parametrize(
        ("syntax", "text", "form", "panels"),
        [
            ("yaml", "cast: {a: {reference: alice}}", "panel", ["panel"]),
            ("yaml", "panels: {one: {}, two: {}}", "scene", ["one", "two"]),
            ("json", '{"panels": {"one": {}, "two": {}}}', "scene", ["one", "two"]),
            ("script", SCRIPT, "script", ["1"]),
        ],
    )
    def test_a_document_in_each_syntax(self, syntax: str, text: str, form: str, panels: list[str]):
        document = frontend_named(syntax).parse(text, source=None)
        assert isinstance(document, DocumentIR)
        assert document.form == form
        assert list(document.panels) == panels
        assert all(isinstance(panel, PanelIR) for panel in document.panels.values())

    def test_the_document_s_meta_is_kept(self):
        document = frontend_named("yaml").parse(
            "meta: {tool: drafts}\ncast: {a: {reference: alice}}", source=None
        )
        assert document.meta == {"tool": "drafts"}
        assert frontend_named("script").parse(SCRIPT, source=None).meta == {"tool": "drafts"}

    def test_a_script_s_notes_are_findings(self):
        document = frontend_named("script").parse(SCRIPT, source=Path("x.script"))
        (note,) = document.findings
        assert isinstance(note, Diagnostic)
        assert note.rule == "looks-like-dialogue"
        assert note.source == Path("x.script")
        assert note.region is not None
        assert note.region.start.line == 6

    def test_a_script_s_error_names_its_file(self):
        with pytest.raises(ScriptSyntaxError) as caught:
            frontend_named("script").parse(
                "---\ndirection: up\n---\nPANEL 1\nA room.\n", source=Path("x.script")
            )
        assert caught.value.source == Path("x.script")

    def test_what_reading_finds_is_what_check_reports(self):
        """One source for a script's notes: the frontend, which `check` reports as it is."""
        found = diagnose(SCRIPT, syntax="script")
        document = frontend_named("script").parse(SCRIPT, source=None)
        assert [item for item in found if item.rule == "looks-like-dialogue"] == list(
            document.findings
        )


class TestBookNotes:
    def test_a_comic_script_s_notes_reach_the_book_with_their_rule(self):
        book = compile_script(SCRIPT)
        assert [(note.rule, note.message) for note in book.notes] == [
            ("looks-like-dialogue", book.notes[0].message)
        ]
        assert book.notes[0].message.startswith("line 6: ")
        assert book.notes[0].path[0] == "1"

    def test_a_scene_has_none(self):
        assert compile_text("panels: {one: {}}", syntax="yaml").notes == ()


class TestOneRegistry:
    def test_the_old_registries_are_gone(self):
        assert not hasattr(pipeline, "FRONTENDS")
        assert not hasattr(pipeline, "DOCUMENT_LOADERS")

    def test_scene_document_is_not_public(self):
        assert "SceneDocument" not in scenet.__all__
        assert not hasattr(scenet, "SceneDocument")

    def test_every_extension_is_claimed_once(self):
        claimed = [extension for frontend in SYNTAXES.values() for extension in frontend.extensions]
        assert len(claimed) == len(set(claimed))
        assert sorted(claimed) == [".json", ".script", ".yaml", ".yml"]

    def test_each_entry_is_filed_under_its_own_name(self):
        assert all(name == frontend.name for name, frontend in SYNTAXES.items())

    @pytest.mark.parametrize(
        ("name", "syntax"),
        [
            ("a.panel.yaml", "yaml"),
            ("a.scene.YML", "yaml"),
            ("a.json", "json"),
            ("a.script", "script"),
        ],
    )
    def test_a_file_s_frontend_is_found_by_its_extension(self, name: str, syntax: str):
        assert frontend_for(Path(name)).name == syntax

    def test_an_unknown_extension_names_those_there_are(self):
        with pytest.raises(SourceError) as caught:
            frontend_for(Path("a.txt"))
        assert caught.value.detail == (
            "unsupported extension '.txt'; expected one of .json, .script, .yaml, .yml"
        )
        assert caught.value.source == Path("a.txt")

    def test_an_unknown_syntax_names_those_there_are(self):
        with pytest.raises(SourceError, match="unknown syntax 'xml'; expected one of"):
            frontend_named("xml")

    def test_a_loaded_document_s_error_names_its_file(self, tmp_path: Path):
        path = tmp_path / "bad.panel.yaml"
        path.write_text("cast: {a: {reference: alice, at: nowhere}}\n", encoding="utf-8")
        with pytest.raises(PanelSyntaxError) as caught:
            load_document(path)
        assert caught.value.source == path

    def test_a_loaded_script_that_is_not_utf_8_is_a_script_error(self, tmp_path: Path):
        path = tmp_path / "bad.script"
        path.write_bytes(b"PANEL 1\n\xff\n")
        with pytest.raises(ScriptSyntaxError) as caught:
            load_document(path)
        assert caught.value.source == path

    def test_a_script_file_that_cannot_be_read_is_a_script_error(self, tmp_path: Path):
        path = tmp_path / "bad.script"
        path.write_bytes(b"\xff")
        with pytest.raises(ScriptSyntaxError):
            compile_book_file(path)


class TestCheckBySyntax:
    def test_the_root_reaches_the_syntax_s_own_check(self, tmp_path: Path):
        """`check` by syntax is the syntax's own check, given everything the caller gave."""
        folder = tmp_path / "doc"
        folder.mkdir()
        (tmp_path / "x.ttf").write_bytes(b"not a font")
        text = "cast: {a: {reference: alice}}\nlettering: {font: ../x.ttf}\n"
        source = folder / "a.panel.yaml"
        for root in (folder, tmp_path):
            assert diagnose(text, syntax="yaml", source=source, root=root) == diagnose_source(
                text, source=source, root=root
            )
        assert diagnose(text, syntax="yaml", source=source, root=folder) != diagnose(
            text, syntax="yaml", source=source, root=tmp_path
        )


# ------------------------------------------------------------------ a dummy syntax


def _parse_dummy(text: str, *, source: Path | None = None) -> DocumentIR:
    """One panel, in which Alice says each line."""
    del source
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        raise PanelSyntaxError("Alice says nothing", rule="syntax")
    panel = PanelIR.model_validate(
        {
            "cast": {"alice": {"reference": "alice"}},
            "script": [{"by": "alice", "text": line} for line in lines],
        }
    )
    return DocumentIR(panels={"one": panel}, form="scene")


DUMMY = Frontend(name="dummy", extensions=(".dummy",), parse=_parse_dummy)


@pytest.fixture
def dummy(monkeypatch: pytest.MonkeyPatch) -> Frontend:
    """The dummy syntax, in the registry and nowhere else."""
    monkeypatch.setitem(SYNTAXES, DUMMY.name, DUMMY)
    return DUMMY


def _call(tool: str, arguments: dict[str, Any]) -> CallToolResult:
    served = build_server()

    async def go() -> CallToolResult:
        async with Client(served) as client:
            return await client.call_tool(tool, arguments)

    try:
        return anyio.run(go)
    finally:
        served.close()


@pytest.mark.usefixtures("dummy")
class TestADummySyntax:
    def test_it_compiles_by_name(self):
        book = compile_text("Hello.\nGoodbye.", syntax="dummy")
        assert list(book.panels) == ["one"]
        assert [balloon.lines for balloon in book.panels["one"].core.balloons] == [
            ("Hello.",),
            ("Goodbye.",),
        ]

    def test_it_builds_through_the_cli(self, tmp_path: Path):
        source = tmp_path / "hello.dummy"
        source.write_text("Hello.\n", encoding="utf-8")
        assert main(["build", str(source), "-o", str(tmp_path / "out"), "--quiet"]) == 0
        assert (tmp_path / "out" / "hello.one.svg").is_file()

    def test_check_passes_it(self, tmp_path: Path):
        source = tmp_path / "hello.dummy"
        source.write_text("Hello.\n", encoding="utf-8")
        assert diagnose_file(source, deep=True) == []
        assert main(["check", str(source)]) == 0

    def test_check_reports_what_does_not_parse(self, tmp_path: Path):
        source = tmp_path / "hello.dummy"
        source.write_text("", encoding="utf-8")
        assert main(["check", str(source)]) == 1

    def test_it_compiles_through_mcp(self):
        validated = _call("validate", {"source": "Hello.", "syntax": "dummy", "deep": True})
        assert not validated.is_error
        rendered = _call("render", {"source": "Hello.", "syntax": "dummy"})
        assert not rendered.is_error
        assert rendered.structured_content is not None
        assert [panel["name"] for panel in rendered.structured_content["panels"]] == ["one"]
