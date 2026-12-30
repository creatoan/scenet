"""Every error carries its rule, its place, its file, its panel and its findings (#441).

Only some errors knew which rule they broke and where; for the rest, `scenet check` guessed
afterwards from the error's class, and `compile_book` wrote the panel's name onto an
exception already in flight. Here every error is built knowing all of it, so the one that
reaches a caller is the whole account:

- `rule`, an id from :data:`RULES <scenet.diagnostics.RULES>`;
- `loc`, the path to the value at fault, from the top of the document;
- `source`, the file, when the document was read from one;
- `panel`, the panel being compiled, when it was raised compiling one;
- `findings`, every fault it stands for, as the :class:`Diagnostic
  <scenet.diagnostics.Diagnostic>` `scenet check` reports.

The corpus of rules and the table of single mistakes are walked to hold every document
fault to it, and the source is read to hold the code to building errors rather than
amending them.
"""

import ast
import copy
import dataclasses
import inspect
import json
import pickle
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

import scenet
import scenet.diagnostics
import scenet.errors
from scenet import (
    BalloonPlacementError,
    CoreSyntaxError,
    FileReadError,
    LayoutError,
    MalformedAssetError,
    PanelCore,
    PanelSyntaxError,
    RenderError,
    ScenetError,
    UnknownActorError,
    UnknownPoseError,
    render_strip,
)
from scenet.checks import findings_json
from scenet.cli import main
from scenet.diagnostics import RULES, Diagnostic, diagnose_source, to_sarif
from scenet.errors import RuleViolationError
from scenet.findings import Diagnostic as Finding
from scenet.frontends.script_front import parse_script_ir
from scenet.frontends.yaml_front import parse_scene_document
from scenet.ir import DocumentIR
from scenet.limits import Limits
from scenet.solve.text import DEFAULT_FONT_PATH, FontMetrics
from tests.images import tiny_png
from tests.strategies import LIBRARY, MISTAKES, mistakes
from tests.under_mutmut import reads_the_source

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "scenet"
CORPUS = ROOT / "tests" / "rule_corpus"
GALLERY = ROOT / "examples" / "gallery"

#: Every error class `scenet.errors` exports.
CLASSES = [
    item
    for name in scenet.errors.__all__
    if isinstance(item := getattr(scenet.errors, name), type) and issubclass(item, ScenetError)
]

#: The corpus documents whose rule is an error: compiling one must raise it.
REFUSED = sorted(
    path
    for path in CORPUS.iterdir()
    if path.is_file()
    and path.name.split(".")[0] in RULES
    and RULES[path.name.split(".")[0]].level == "error"
)


def _rule_of(path: Path) -> str:
    return path.name.split(".")[0]


def _refusal(path: Path) -> ScenetError:
    """What compiling a corpus document raises, read as `scenet build` reads it, beside the
    gallery whose pictures, fonts and puppet it names."""
    text = path.read_text(encoding="utf-8")
    with pytest.raises(ScenetError) as caught:
        scenet.compile(text, path=path, base=GALLERY)
    return caught.value


# ---------------------------------------------------------------- the shape


class TestEveryClassHasARule:
    @pytest.mark.parametrize("error", CLASSES, ids=lambda error: error.__name__)
    def test_its_rule_is_in_the_catalogue(self, error: type[ScenetError]):
        assert error.RULE in RULES, f"{error.__name__}.RULE is {error.RULE!r}"

    @pytest.mark.parametrize(
        "error",
        [error for error in CLASSES if error is not ScenetError],
        ids=lambda error: error.__name__,
    )
    def test_no_class_but_the_root_is_a_bug_by_default(self, error: type[ScenetError]):
        """`internal` is what a bug is reported as: no error a caller can provoke is one."""
        assert error.RULE != "internal"

    def test_the_rule_violation_is_one_too(self):
        """It escapes as itself where no pydantic validator wraps it: from the page solver."""
        assert issubclass(RuleViolationError, ScenetError)
        assert issubclass(RuleViolationError, ValueError)


class TestTheShapeIsUniform:
    def test_an_error_built_with_nothing_but_a_message(self):
        exc = LayoutError("no room")
        assert (exc.rule, exc.loc, exc.source, exc.panel) == ("layout", (), None, None)
        assert exc.findings == (Diagnostic(rule="layout", message="no room"),)

    def test_an_error_built_with_everything(self):
        exc = UnknownPoseError(
            "unknown pose 'x'", loc=("cast", "a", "pose"), source=Path("a.panel.yaml"), panel="one"
        )
        assert exc.rule == "unknown-pose"
        assert exc.loc == ("cast", "a", "pose")
        assert exc.source == Path("a.panel.yaml")
        assert exc.panel == "one"
        (finding,) = exc.findings
        assert finding == Diagnostic(
            rule="unknown-pose",
            message="unknown pose 'x'",
            path=("cast", "a", "pose"),
            source=Path("a.panel.yaml"),
        )

    def test_a_rule_given_wins_over_the_class(self):
        assert PanelSyntaxError("x", rule="unknown-place").rule == "unknown-place"

    def test_several_findings_give_the_first_as_the_rule_and_place(self):
        found = (
            Diagnostic(rule="unknown-key", message="a", path=("cmaera",)),
            Diagnostic(rule="invalid-field", message="b", path=("panel", "size")),
        )
        exc = PanelSyntaxError("two faults", findings=found)
        assert (exc.rule, exc.loc, exc.findings) == ("unknown-key", ("cmaera",), found)

    def test_a_finding_is_the_public_type_wherever_it_is_imported_from(self):
        assert Finding is Diagnostic

    def test_the_message_of_a_key_error_is_not_quoted_in_its_finding(self):
        (finding,) = UnknownActorError("no actor 'b' in panel").findings
        assert finding.message == "no actor 'b' in panel"

    def test_the_finding_names_no_file_in_its_message(self):
        """The file is the finding's `source`: in the message too, it would be there twice,
        and the path as typed could be absolute."""
        exc = PanelSyntaxError("bad", source=Path("a.panel.yaml"))
        assert str(exc) == "a.panel.yaml: bad"
        assert exc.findings[0].message == "bad"

    def test_a_file_that_cannot_be_read_keeps_what_the_system_said(self):
        with pytest.raises(FileReadError) as caught:
            scenet.compile_panel(Path("no-such.panel.yaml"))
        exc = caught.value
        assert exc.rule == "file-read"
        assert exc.filename == "no-such.panel.yaml"
        assert exc.source == Path("no-such.panel.yaml")


class TestCallsHaveRulesToo:
    """An error about the call rather than the document is in the catalogue as well."""

    def test_a_core_that_does_not_read_back(self):
        with pytest.raises(CoreSyntaxError) as caught:
            PanelCore.from_json('{"width": 100}')
        assert caught.value.rule == "core-document"

    def test_a_renderer_with_nothing_to_draw(self):
        with pytest.raises(RenderError) as caught:
            render_strip([])
        assert caught.value.rule == "render-input"

    @pytest.mark.parametrize("debug", [False, True])
    def test_two_panels_of_a_strip_with_one_name(self, debug: bool):
        """Each name is its group's id, and an SVG's ids are each written once (#348)."""
        core = scenet.compile_panel("cast: {a: {reference: alice}}").core
        with pytest.raises(RenderError, match="two panels of this strip are named 'a'") as caught:
            render_strip([("a", core), ("b", core), ("a", core)], debug=debug)
        assert caught.value.rule == "render-input"

    def test_an_actor_a_core_does_not_hold(self):
        core = scenet.compile_panel("cast: {a: {reference: alice}}").core
        with pytest.raises(UnknownActorError) as caught:
            core.actor("b")
        assert caught.value.rule == "unknown-actor"

    def test_limits_that_are_none(self):
        with pytest.raises(ScenetError) as caught:
            Limits(actors_per_panel=500)
        assert caught.value.rule == "host-limits"

    @pytest.mark.parametrize("option", ["root", "output"])
    def test_a_folder_for_a_server_that_is_not_on_stdio(
        self, option: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        pytest.importorskip("mcp")
        import scenet.mcp  # noqa: PLC0415 -- the optional extra
        from scenet.mcp import serve  # noqa: PLC0415 -- the optional extra

        def no_server(**_: object) -> None:
            raise AssertionError("the refusal must come before any server is built")

        monkeypatch.setattr(scenet.mcp, "build_server", no_server)

        folders: dict[str, Any] = {option: tmp_path}
        with pytest.raises(ScenetError) as caught:
            serve(transport="streamable-http", **folders)
        assert caught.value.rule == "server-options"
        assert "for a server on stdio" in str(caught.value)

    def test_a_font_that_cannot_be_measured(self, tmp_path: Path):
        path = tmp_path / "x.ttf"
        path.write_bytes(b"not a font")
        with pytest.raises(MalformedAssetError) as caught:
            FontMetrics(path)
        assert caught.value.rule == "font-file"


# ---------------------------------------------------------------- the corpus and the mistakes


class TestEveryRefusalSaysItsRule:
    @pytest.mark.parametrize("path", REFUSED, ids=lambda path: path.name)
    def test_a_corpus_document_raises_its_rule(self, path: Path):
        exc = _refusal(path)
        assert exc.rule == _rule_of(path), f"{type(exc).__name__}: {exc}"
        assert exc.findings[0].rule == exc.rule

    @pytest.mark.parametrize("kind", sorted(MISTAKES))
    @settings(max_examples=5, suppress_health_check=[HealthCheck.too_slow])
    @given(data=st.data())
    def test_a_mistake_raises_its_rule_at_its_place(
        self, kind: str, data: st.DataObject, tmp_path_factory: pytest.TempPathFactory
    ):
        mistake = data.draw(mistakes(kind))
        with pytest.raises(ScenetError) as caught:
            scenet.compile(mistake.text, library=LIBRARY, base=mistake.files or None)
        exc = caught.value
        assert exc.rule == mistake.rule, f"{type(exc).__name__}: {exc}"
        assert exc.loc[: len(mistake.path)] == mistake.path


class TestEveryRefusalSaysWhere:
    """The pose refusal and the no-cast refusal were the two messages the artist trial saw
    with no file and no line (#351): every refusal names the file, and a place in it."""

    @pytest.mark.parametrize("path", REFUSED, ids=lambda path: path.name)
    def test_a_corpus_document_names_its_file_and_a_place(self, path: Path):
        exc = _refusal(path)
        assert exc.source == path
        assert all(finding.source == path for finding in exc.findings)
        (first, *_) = exc.findings
        assert exc.loc or first.region is not None, f"{exc.rule} has no place: {exc}"

    def test_the_pose_refusal(self, tmp_path: Path):
        path = tmp_path / "a.panel.yaml"
        path.write_text("cast: {a: {reference: alice, pose: cartwheel}}\n", encoding="utf-8")
        with pytest.raises(UnknownPoseError) as caught:
            scenet.compile_panel(path)
        assert (caught.value.source, caught.value.loc) == (path, ("cast", "a", "pose"))

    def test_the_no_cast_refusal_is_gone(self):
        """The other was "panel has no cast": a panel may have none now (#364)."""
        assert scenet.compile_panel("setting: {place: street}").core.actors == ()

    def test_a_solver_refusal_in_a_panel_of_a_scene(self, tmp_path: Path):
        """The solver knows the balloon, and nothing of the file or the panel around it."""
        path = tmp_path / "a.scene.yaml"
        path.write_text(
            "panels:\n"
            "  one: {cast: {a: {reference: alice}}}\n"
            "  two:\n"
            "    lettering: {size: 400}\n"
            "    cast: {a: {reference: alice}}\n"
            "    script: [{say: {by: a, text: Hello.}}]\n"
            "pages: [{tiers: [{panels: [one, two]}]}]\n",
            encoding="utf-8",
        )
        with pytest.raises(BalloonPlacementError) as caught:
            scenet.compile(path)
        exc = caught.value
        assert (exc.source, exc.panel, exc.loc[:2]) == (path, "two", ("panels", "two"))


class TestAPanelIsNamedByTheError:
    SCENE = (
        "panels:\n"
        "  one: {cast: {a: {reference: alice}}}\n"
        "  two: {cast: {a: {reference: alice, pose: cartwheel}}}\n"
        "pages: [{tiers: [{panels: [one, two]}]}]\n"
    )

    def test_compiling_a_scene(self):
        with pytest.raises(UnknownPoseError) as caught:
            scenet.compile(self.SCENE)
        exc = caught.value
        assert exc.panel == "two"
        assert exc.loc == ("panels", "two", "cast", "a", "pose")

    def test_compiling_a_script(self):
        """A script's panels are named by their headings, and a path in it starts there."""
        script = (
            "---\ncast: {ALICE: {reference: alice}}\n---\n"
            "PANEL 1\nALICE\nHi.\n\nPANEL 2\n@cast: {ALICE: {pose: flying}}\nALICE\nHello.\n"
        )
        with pytest.raises(UnknownPoseError) as caught:
            scenet.compile(script, syntax="script")
        exc = caught.value
        assert exc.panel == "2"
        assert exc.loc == ("panels", "2", "cast", "ALICE", "pose")

    def test_check_points_at_the_panel_it_names(self):
        """The deep check of a scene read which panel from the error, not from a message."""
        (finding,) = [
            item for item in diagnose_source(self.SCENE, deep=True) if item.level == "error"
        ]
        assert finding.path[:2] == ("panels", "two")

    def test_a_panel_compiled_alone_names_none(self):
        with pytest.raises(UnknownPoseError) as caught:
            scenet.compile_panel("cast: {a: {reference: alice, pose: cartwheel}}")
        assert caught.value.panel is None


# ---------------------------------------------------------------- the source


def _assigned_attributes(tree: ast.AST) -> list[tuple[int, str]]:
    """Every `name.attribute = ...` where `name` is an exception caught by `except ... as`,
    or the parameter of a function that takes an error."""
    found: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        names: set[str] = set()
        body: list[ast.stmt] = []
        if isinstance(node, ast.ExceptHandler) and node.name:
            names, body = {node.name}, node.body
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            names = {
                argument.arg
                for argument in node.args.args + node.args.kwonlyargs
                if argument.annotation is not None and "Error" in ast.unparse(argument.annotation)
            }
            body = node.body
        for statement in body:
            for inner in ast.walk(statement):
                targets = (
                    inner.targets
                    if isinstance(inner, ast.Assign)
                    else [inner.target]
                    if isinstance(inner, ast.AugAssign | ast.AnnAssign)
                    else []
                )
                found += [
                    (statement.lineno, f"{target.value.id}.{target.attr}")
                    for target in targets
                    if isinstance(target, ast.Attribute)
                    and isinstance(target.value, ast.Name)
                    and target.value.id in names
                ]
    return found


class TestNoErrorIsAmended:
    def test_the_check_finds_what_it_is_for(self):
        tree = ast.parse(
            "try:\n    pass\nexcept ScenetError as exc:\n    exc.panel = name\n    raise\n"
            "def f(found: Lowered, exc: PanelSyntaxError) -> None:\n    exc.loc = ()\n"
        )
        assert sorted(_assigned_attributes(tree)) == [(4, "exc.panel"), (7, "exc.loc")]

    @reads_the_source
    @pytest.mark.parametrize(
        "path", sorted(SRC.rglob("*.py")), ids=lambda path: path.relative_to(SRC).as_posix()
    )
    def test_no_code_assigns_to_an_error(self, path: Path):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        assert _assigned_attributes(tree) == []

    @reads_the_source
    def test_no_rule_is_inferred_from_a_class(self):
        """`scenet check` reads the rule an error carries; it no longer keeps a table."""
        source = inspect.getsource(scenet.diagnostics)
        assert "_rule_for_scenet_error" not in source
        assert "_RULE_FOR_ERROR_TYPE" not in source


class TestAFaultInAFileTheDocumentNames:
    """`findings` is what `scenet check` reports, whichever file the fault is in."""

    PICTURE = "cast: {ANA: {figure: ana}}\nsetting: {image: p.png}\n"

    def _agree(self, document: Path) -> tuple[scenet.ScenetError, Finding]:
        """The error and its one finding, once held to what the check says."""
        with pytest.raises(scenet.ScenetError) as caught:
            scenet.compile(document)
        (found,) = caught.value.findings
        (checked,) = scenet.check(document)
        assert found == checked
        assert (found.region, found.message) == (checked.region, checked.message)
        assert found.fingerprint() == checked.fingerprint()
        return caught.value, found

    def test_a_puppet_is_named_and_none_of_its_keys(self, tmp_path: Path):
        (tmp_path / "p.puppet.yaml").write_text("name: p\nSECRETX: 1\n", encoding="utf-8")
        document = tmp_path / "a.panel.yaml"
        document.write_text("cast: {a: {reference: p.puppet.yaml}}\n", encoding="utf-8")
        error, found = self._agree(document)
        assert (found.source, found.path) == (tmp_path / "p.puppet.yaml", ())
        assert (error.source, error.loc) == (document, ("cast", "a", "reference"))
        assert "SECRETX" not in repr(found)

    @pytest.mark.parametrize(
        "contract",
        [
            b"size: [30, 20]\nSECRETX: 1\n",
            b"size: [31, 20]\nfigures: {ana: {face: {center: [9, 9], radius: 4}}}\n",
            b"size: [30, 20]\nsize: [30, 20]\n",
            b"- size\n",
            b"\xff",
            b"size: [\n",
            b"scenet: 99\nsize: [30, 20]\n",
        ],
        ids=["key", "size", "twice", "list", "bytes", "syntax", "later"],
    )
    def test_so_is_a_contract_at_every_place_one_is_refused(self, tmp_path: Path, contract: bytes):
        (tmp_path / "p.png").write_bytes(tiny_png(30, 20))
        (tmp_path / "p.art.yaml").write_bytes(contract)
        document = tmp_path / "a.panel.yaml"
        document.write_text(self.PICTURE, encoding="utf-8")
        error, found = self._agree(document)
        assert (found.source, found.path) == (tmp_path / "p.art.yaml", ())
        assert (error.source, error.loc) == (document, ("setting", "image"))

    def _contract_fault(self, folder: Path, key: str) -> Finding:
        """What the check says of a contract with that key, which none has."""
        (folder / "p.png").write_bytes(tiny_png(30, 20))
        (folder / "p.art.yaml").write_text(f"size: [30, 20]\n{key}: 1\n", encoding="utf-8")
        document = folder / "a.panel.yaml"
        document.write_text(self.PICTURE, encoding="utf-8")
        return self._agree(document)[1]

    def test_two_faults_of_one_rule_in_one_file_are_two_alerts(self, tmp_path: Path):
        """The key is in the fingerprint, which is a digest, and nowhere else."""
        first, second = (self._contract_fault(tmp_path, key) for key in ("SECRETX", "SECRETY"))
        assert first == second
        assert first.fingerprint(root=tmp_path) != second.fingerprint(root=tmp_path)
        # What it was when `path` held the key.
        before = dataclasses.replace(first, path=("SECRETX",))
        assert first.fingerprint(root=tmp_path) == before.fingerprint(root=tmp_path)

    def test_a_finding_given_a_path_has_the_fingerprint_of_that(self, tmp_path: Path):
        found = self._contract_fault(tmp_path, "SECRETX")
        moved = dataclasses.replace(found, path=("cast", "a"))
        plain = Finding(rule=found.rule, message="", path=("cast", "a"), source=found.source)
        assert moved.fingerprint() == plain.fingerprint()

    def test_no_output_says_a_key_of_the_file(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ):
        found = self._contract_fault(tmp_path, "SECRETX")
        said = [repr(found), str(found), json.dumps(to_sarif([found])), findings_json([found])]
        for form in ("text", "json", "sarif"):
            main(["check", "--format", form, str(tmp_path / "a.panel.yaml")])
            said.append("".join(capsys.readouterr()))
        assert all("p.art.yaml" in text for text in said)
        assert not [text for text in said if "SECRETX" in text]

    def test_files_sent_with_the_document_are_reported_in_it(self):
        """There is no such file to open: where the document names it is all there is."""
        text = "cast: {a: {reference: p.puppet.yaml}}\n"
        with pytest.raises(scenet.ScenetError) as caught:
            scenet.compile(text, path="a.panel.yaml", base={"p.puppet.yaml": b"name: p\n"})
        (found,) = caught.value.findings
        assert (found.source, found.path) == (Path("a.panel.yaml"), ("cast", "a", "reference"))

    @pytest.mark.parametrize("name", ["a\0b", "a\ud800b"], ids=["nul", "half-a-pair"])
    def test_a_name_no_system_can_hold_does_not_change_which_file_is_named(
        self, tmp_path: Path, name: str
    ):
        """The puppet when the document's own name is one, for it can still be read; and the
        document when the folder's is, for nothing in it can."""
        (tmp_path / "p.puppet.yaml").write_text("pose: 1\n", encoding="utf-8")
        text, key = "cast: {a: {reference: p.puppet.yaml}}\n", ("cast", "a", "reference")
        named, lost = tmp_path / f"{name}.panel.yaml", tmp_path / name / "a.panel.yaml"
        for path, at in [(named, (tmp_path / "p.puppet.yaml", ())), (lost, (lost, key))]:
            with pytest.raises(PanelSyntaxError) as caught:
                scenet.compile(text, path=path)
            (checked,) = scenet.check(text, path=path)
            for found in (caught.value.findings[0], checked):
                assert (found.rule, found.source, found.path) == ("puppet-file", *at)
            assert (caught.value.source, caught.value.loc) == (path, key)

    def test_a_key_of_the_file_that_is_no_text_is_reported_all_the_same(self, tmp_path: Path):
        """Half of a surrogate pair, which enters the fingerprint and cannot be encoded."""
        first, second = (self._contract_fault(tmp_path, f'"{key}"') for key in ("\\ud800", "b"))
        assert first.source == tmp_path / "p.art.yaml"
        assert first.fingerprint(root=tmp_path) != second.fingerprint(root=tmp_path)
        assert "p.art.yaml" in json.dumps(to_sarif([first])) + findings_json([first])


class TestAFontIsAtTheKeyThatNamesIt:
    """From a compile as from `scenet check`, whichever way the font is written."""

    ALICE = "cast: {a: {reference: alice}}\n"

    @pytest.mark.parametrize(
        ("name", "text", "where"),
        [
            ("a.panel.yaml", ALICE + "lettering: {font: f.ttf}\n", ()),
            ("a.panel.yaml", ALICE + "lettering: {font: {regular: f.ttf}}\n", ("regular",)),
            (
                "a.panel.yaml",
                ALICE + "lettering: {font: {regular: good.ttf, italic: f.ttf}}\n",
                ("italic",),
            ),
            ("a.scene.yaml", ALICE + "panels: {one: {lettering: {font: f.ttf}}}\n", ()),
            ("a.script", f"---\n{ALICE}---\nPANEL 1\n@lettering: {{font: f.ttf}}\n", ()),
        ],
        ids=["alone", "regular", "italic", "panel", "directive"],
    )
    def test_a_font_is_reported_where_the_document_names_it(
        self, tmp_path: Path, name: str, text: str, where: tuple[str, ...]
    ):
        (tmp_path / "good.ttf").write_bytes(DEFAULT_FONT_PATH.read_bytes())
        (tmp_path / "f.ttf").write_bytes(b"no font")
        document = tmp_path / name
        document.write_text(text, encoding="utf-8")
        with pytest.raises(scenet.ScenetError) as caught:
            scenet.compile(document)
        (found,), (checked,) = caught.value.findings, scenet.check(document)
        assert found == checked
        assert found.fingerprint() == checked.fingerprint()
        assert found.source == document
        assert found.path[-2 - len(where) :] == ("lettering", "font", *where)

    @pytest.mark.parametrize("name", ["1000", "-0", "1.50", "1e3", "true", "false"])
    def test_a_name_that_reads_as_a_number_is_as_written_and_at_the_same_key(
        self, tmp_path: Path, name: str
    ):
        document = tmp_path / "a.panel.yaml"
        document.write_text(f"{self.ALICE}lettering: {{font: {name}}}\n", encoding="utf-8")
        with pytest.raises(scenet.ScenetError) as caught:
            scenet.compile(document)
        assert caught.value.loc == ("lettering", "font")
        assert f"font file '{name}' was not found" in str(caught.value)
        assert caught.value.findings == tuple(scenet.check(document))

    def test_how_a_font_was_written_is_no_part_of_what_it_is(self):
        alone, regular = (
            scenet.parse_panel(f"lettering: {{font: {font}}}").lettering.font
            for font in ("f.ttf", "{regular: f.ttf}")
        )
        assert alone == regular
        assert repr(alone) == repr(regular)
        assert alone is not None
        assert type(alone.regular) is str


class TestWhereADocumentAsReadPlacesAFault:
    """`DocumentIR` carries which panel writes which value, whichever way it was made."""

    LISTED = "cast:\n  - {id: B, reference: bob}\n  - {id: A, reference: alice, pose: nosuch}\n"

    @pytest.mark.parametrize(
        "document",
        [
            parse_scene_document("panels: [{id: one}]"),
            parse_script_ir(f"---\n{LISTED}---\nPANEL 1\nA\nHi.\n"),
            parse_script_ir("PANEL 1\nCAPTION: Hi.\n"),
            DocumentIR(panels={}),
        ],
        ids=["scene", "listed script", "script", "by hand"],
    )
    def test_it_is_pickled_and_copied(self, document: DocumentIR):
        read = pickle.loads(pickle.dumps(document))  # noqa: S301 -- made on the line above
        assert read == document
        assert copy.deepcopy(document) == document
        path = ("cast", "A", "pose")
        assert read._origins.as_written(path) == document._origins.as_written(path)

    def _told(
        self, folder: Path, text: str, *, name: str = "a.script", limits: Limits | None = None
    ) -> tuple[scenet.ScenetError, list[Finding]]:
        document = folder / name
        document.write_text(text, encoding="utf-8")
        with pytest.raises(scenet.ScenetError) as caught:
            scenet.compile(document, limits=limits)
        found = [
            item
            for item in scenet.check(document, deep=True, limits=limits)
            if item.level == "error"
        ]
        assert caught.value.loc in [item.path for item in found]
        return caught.value, found

    def test_a_member_of_a_script_s_list_is_at_its_index(self, tmp_path: Path):
        error, (found,) = self._told(tmp_path, f"---\n{self.LISTED}---\nPANEL 1\nA\nHi.\n")
        assert (error.loc, error.panel) == (("cast", 1, "pose"), "1")
        assert (found.path, found.panel) == (("cast", 1, "pose"), None)
        assert found.region is not None
        assert found.region.start.line == 4

    def test_so_is_one_validation_refuses(self, tmp_path: Path):
        two = "cast:\n  - {id: B, figure: f}\n  - {id: A, figure: f}\n"
        error, found = self._told(tmp_path, f"---\n{two}---\nPANEL 1\nA\nHi.\n\nB\nHo.\n")
        assert (error.rule, error.loc) == ("conflicting-cast", ("cast", 1, "figure"))
        assert error.loc in [item.path for item in found]

    def test_so_is_one_a_directive_lists(self, tmp_path: Path):
        directive = "@cast: [{id: B, reference: bob}, {id: A, reference: alice, pose: nosuch}]"
        error, (found,) = self._told(tmp_path, f"PANEL 1\n{directive}\nA\nHi.\n")
        assert error.loc == found.path == ("panels", "1", "cast", 1, "pose")

    def test_a_limit_asked_for_is_at_the_panel_s_index(self, tmp_path: Path):
        text = "panels: [{id: one, cast: [{id: a, reference: alice}, {id: b, reference: bob}]}]"
        error, (found,) = self._told(
            tmp_path, text, name="a.scene.yaml", limits=Limits(actors_per_panel=1)
        )
        assert error.loc == found.path == ("panels", 0, "cast")
        assert error.findings[0].panel == found.panel == "one"

    def test_pages_without_panels_are_at_one_key(self, tmp_path: Path):
        text = (
            "cast: {a: {reference: alice}}\npages: [{tiers: [{panels: [a]}]}]\n"
            "page: {size: [500, 500]}\n"
        )
        error, (found,) = self._told(tmp_path, text, name="a.scene.yaml")
        assert error.loc == found.path == ("page",)

    @pytest.mark.parametrize(
        ("panels", "where"),
        [("5", ("panels",)), ("{one: {}, two: 5}", ("panels", "two"))],
    )
    def test_panels_that_are_no_mapping_have_a_place(
        self, tmp_path: Path, panels: str, where: tuple[str, ...]
    ):
        error, (found,) = self._told(tmp_path, f"panels: {panels}\n", name="a.scene.yaml")
        assert error.loc == found.path == where

    def test_reading_that_stops_below_a_panel_at_fault_hides_nothing_of_it(self, tmp_path: Path):
        three = "{A: {figure: F}, B: {figure: F}, C: {figure: F}}"
        text = (
            f"---\ncast: {three}\n---\nPANEL 1\nA (OP)\nHi.\n\n"
            "PANEL 2\n@cast: {A: {reference: bob}}\nA (OP)\nHi.\n"
        )
        error, found = self._told(tmp_path, text)
        assert error.rule == "conflicting-cast"
        assert [item.rule for item in found] == ["conflicting-cast", "off-panel-speaker"]

    @pytest.mark.parametrize("first", ["{A: {reference: bob}}", "{A: {reference: alice, zz: 1}}"])
    def test_and_says_no_fault_twice(self, tmp_path: Path, first: str):
        """Read again, a script stops at the panel above, never where it stopped before."""
        stops = "@cast: {A: {reference: bob}}\nA (OP)\nHi.\n"
        text = (
            f"---\ncast: {{A: {{reference: alice}}}}\n---\nPANEL 1\n@cast: {first}\nA\nHi.\n"
            f"@staging: [A left_of Z]\n\nPANEL 2\n{stops}\nPANEL 3\n{stops}"
        )
        _, found = self._told(tmp_path, text)
        assert [item.rule for item in found].count("off-panel-speaker") == 1
        assert len(found) == len(set(found)) == 2
