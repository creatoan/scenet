"""Findings as data: `scenet.check`, `scenet check --format json`, and standard input.

A program or a model that wants what is wrong with a document gets it as data, without
reading prose or SARIF, and without writing the document to a file first.
"""

import io
import json
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

import scenet
from scenet import Diagnostic, pipeline
from scenet.checks import findings_json
from scenet.cli import main
from scenet.diagnostics import COMPILE_NOTES, RULES, diagnose, diagnose_file
from scenet.frontends.positions import Position, Region
from scenet.limits import LIMITS
from scenet.safe_yaml import load
from scenet.schema import findings_schema

ROOT = Path(__file__).resolve().parents[1]

VALID = "cast: {alice: {reference: alice}}\nscript: [{say: {by: alice, text: Hi.}}]\n"
FAULTY = "cast:\n  alice: {reference: alise}\nscript:\n  - say: {by: bpb, text: Hello}\n"
SCRIPT = "---\ncast: {ANN: {reference: alice}}\n---\nPANEL 1\nANN\n"

#: Compiles, with a note from the check and one from the compiler, in each of two panels.
_WORDS = " ".join(["so"] * 26)
_CROWDED = (
    "{camera: {shot: close_up}, staging: [a left_of b], "
    f'script: [{{say: {{by: a, text: "{_WORDS}"}}}}]}}'
)
NOTED = (
    "panel: {size: [1200, 900]}\ncast: {a: {reference: alice}, b: {reference: bob}}\n"
    f"panels:\n  one: {_CROWDED}\n  two: {_CROWDED}\n"
)

LISTED = NOTED.replace("  one: {", "  - {id: one, ").replace("  two: {", "  - {id: two, ")
LONE = (
    "panel: {size: [600, 400]}\ncamera: {shot: close_up}\n"
    "cast: {a: {reference: alice}, b: {reference: bob}}\nstaging: [a left_of b]\n"
)
TWICE = (
    "---\npanel: {size: [600, 400]}\ncast: {ANN: {reference: alice}, BEN: {reference: bob}}\n---\n"
) + "".join(f"PANEL {n}\n@shot: close_up\n\nANN\nHi.\n\nBEN\nHello.\n\n" for n in (1, 2))


def _decided(item: Diagnostic) -> bool:
    """Whether it is the compiler's note, and not the check's."""
    return item.rule in COMPILE_NOTES


#: A line with nowhere to go, which only placing it can tell: in a panel, in each of two
#: panels of a scene, and in a comic script.
_LONG = "There is no room anywhere in this panel for a line this long."
_TIGHT = "camera: {shot: extreme_close_up}\ncast: {ANN: {reference: alice}}\n"
_SAID = f'script: [{{say: {{by: ANN, text: "{_LONG}"}}}}]'
NO_ROOM = f"panel: {{size: [300, 300]}}\n{_TIGHT}{_SAID}\n"
NO_ROOM_TWICE = (
    f"panel: {{size: [300, 300]}}\n{_TIGHT}panels:\n  one: {{{_SAID}}}\n  two: {{{_SAID}}}\n"
)
NO_ROOM_SCRIPT = f"---\npanel: {{size: [300, 300]}}\n{_TIGHT}---\nPANEL 1\nANN\n{_LONG}\n"


def _counting_compiles(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """A list that grows by one each time a panel is compiled."""
    whole = pipeline._compile_ir  # pyright: ignore[reportPrivateUsage] -- what is counted
    calls: list[int] = []

    def counted(*args: Any, **kwargs: Any) -> Any:
        calls.append(1)
        return whole(*args, **kwargs)

    monkeypatch.setattr(pipeline, "_compile_ir", counted)
    return calls


#: Every key of a finding, in the order it is written.
KEYS = [
    "rule",
    "level",
    "message",
    "panel",
    "path",
    "file",
    "line",
    "column",
    "end_line",
    "end_column",
    "allowed",
    "suggestion",
]


class _Input(io.TextIOWrapper):
    """A standard input holding some bytes, as a pipe gives them."""

    def __init__(self, data: bytes) -> None:
        super().__init__(io.BytesIO(data), encoding="ascii")


@pytest.fixture
def pipe(monkeypatch: pytest.MonkeyPatch):
    """Put a document on standard input."""

    def put(document: str | bytes) -> None:
        data = document if isinstance(document, bytes) else document.encode()
        monkeypatch.setattr("sys.stdin", _Input(data))

    return put


def _reported(capsys: pytest.CaptureFixture[str]) -> list[dict[str, Any]]:
    """The JSON report on stdout, held to the published schema."""
    found = json.loads(capsys.readouterr().out)
    Draft202012Validator(findings_schema()).validate(found)
    return found


class TestCheck:
    def test_it_finds_what_the_command_finds(self, tmp_path: Path):
        path = tmp_path / "faulty.panel.yaml"
        path.write_text(FAULTY, encoding="utf-8")
        found = scenet.check(path)
        assert found == diagnose_file(path)
        assert "unknown-actor" in {item.rule for item in found}

    def test_a_valid_document_has_none(self):
        assert scenet.check(VALID) == []
        assert scenet.check(VALID, deep=True) == []

    def test_a_text_is_checked_as_the_file_its_path_names(self):
        (found,) = scenet.check(SCRIPT, path="one.script")
        assert (found.rule, found.source) == ("looks-like-dialogue", Path("one.script"))
        assert scenet.check(SCRIPT, syntax="script") == [
            Diagnostic(rule=found.rule, message=found.message, path=found.path)
        ]

    def test_a_path_with_a_path_is_refused_as_compile_refuses_it(self, tmp_path: Path):
        with pytest.raises(scenet.SourceError, match=r"check\(\) takes path= with a text only"):
            scenet.check(tmp_path / "a.panel.yaml", path="b.panel.yaml")

    def test_a_call_that_is_wrong_raises(self, tmp_path: Path):
        """What is wrong with the call is no finding in the document."""
        with pytest.raises(scenet.MissingFileError):
            scenet.check(tmp_path / "none.panel.yaml")
        with pytest.raises(scenet.SourceError, match="unknown syntax"):
            scenet.check(VALID, syntax="toml")
        with pytest.raises(scenet.SourceError, match="unsupported extension"):
            scenet.check(tmp_path / "notes.txt")

    def test_a_file_that_is_not_utf8_is_a_finding(self, tmp_path: Path):
        path = tmp_path / "latin.panel.yaml"
        path.write_bytes(b"cast: {\xe9: {}}\n")
        assert scenet.check(path) == diagnose_file(path)
        assert [item.rule for item in scenet.check(path)] == ["syntax"]

    def test_files_are_read_from_base(self, tmp_path: Path):
        text = "setting: {image: nowhere.png}\n"
        (found,) = scenet.check(text, base=tmp_path)
        assert found.rule == "image-file"

    def test_deep_says_what_the_compiler_decided_after_what_the_check_found(self):
        found = scenet.check(NOTED, deep=True)
        book = scenet.compile(NOTED)
        decided = [note for result in book.panels.values() for note in result.notes]
        assert decided
        assert found == [*scenet.check(NOTED), *decided]
        assert {item.level for item in found} == {"note"}

    @pytest.mark.parametrize(
        ("syntax", "text", "lines"),
        [
            ("yaml", NOTED, [4, 5]),
            ("yaml", LISTED, [4, 5]),
            ("json", json.dumps(load(NOTED), indent=1), None),
            ("script", TWICE, [5, 14]),
        ],
        ids=["mapping", "list", "json", "script"],
    )
    def test_a_compilers_note_is_at_the_line_that_names_its_panel(
        self, syntax: str, text: str, lines: list[int] | None
    ):
        """Where an author goes to change the panel."""
        decided = [item for item in scenet.check(text, syntax=syntax, deep=True) if _decided(item)]
        places = {item.panel: item.region.start.line for item in decided if item.region}
        if lines is None:
            written = text.splitlines()
            lines = [written.index(f'  "{name}": {{') + 1 for name in ("one", "two")]
        assert list(places.values()) == lines

    def test_a_lone_panels_note_has_no_line(self, tmp_path: Path, capsys):
        path = tmp_path / "lone.panel.yaml"
        path.write_text(LONE, encoding="utf-8")
        assert main(["check", "--deep", str(path)]) == 0
        assert capsys.readouterr().err.startswith(f"{path}: note: camera-retreated: camera ")

    def test_deep_compiles_a_valid_document_once(self, monkeypatch: pytest.MonkeyPatch):
        calls = _counting_compiles(monkeypatch)
        scenet.check(NOTED, deep=True)
        assert len(calls) == 2, "two panels, each compiled once"

    @pytest.mark.parametrize(
        ("syntax", "text", "compiles"),
        [("yaml", NO_ROOM, 1), ("yaml", NO_ROOM_TWICE, 3), ("script", NO_ROOM_SCRIPT, 1)],
        ids=["panel", "scene", "script"],
    )
    def test_deep_finds_what_only_the_solver_can(
        self, syntax: str, text: str, compiles: int, monkeypatch: pytest.MonkeyPatch
    ):
        """Where the deep check places it, and compiled again only to look at other panels."""
        assert scenet.check(text, syntax=syntax) == []
        expected = diagnose(text, syntax=syntax, deep=True)
        calls = _counting_compiles(monkeypatch)
        found = scenet.check(text, syntax=syntax, deep=True)
        assert {item.rule for item in found} == {"balloon-placement"}
        assert found == expected
        assert [item.region for item in found] == [item.region for item in expected]
        assert [item.panel for item in found] == [item.panel for item in expected]
        assert len(calls) == compiles

    def test_deep_never_calls_clean_what_does_not_compile(self, monkeypatch: pytest.MonkeyPatch):
        """Were the check to miss a fault the compile finds, the compile's is said."""

        def refuses(*_: object, **__: object) -> None:
            raise scenet.LayoutError("nothing fits")

        monkeypatch.setattr("scenet.checks.compile_text", refuses)
        assert [item.rule for item in scenet.check(VALID, deep=True)] == ["layout"]


class TestJson:
    def test_a_finding_is_one_flat_object(self, tmp_path: Path, capsys):
        path = tmp_path / "faulty.panel.yaml"
        path.write_text(FAULTY, encoding="utf-8")
        assert main(["check", "--format", "json", str(path)]) == 1
        found = _reported(capsys)
        assert [list(item) for item in found] == [KEYS] * len(found)
        actor = next(item for item in found if item["rule"] == "unknown-actor")
        assert actor["level"] == "error"
        assert actor["path"] == ["script", 0, "say", "by"]
        assert actor["file"] == path.as_posix()
        assert (actor["line"], actor["column"], actor["end_line"]) == (4, 15, 4)
        assert actor["panel"] is None

    def test_what_is_allowed_and_the_nearest_are_there(self):
        (item,) = json.loads(findings_json(scenet.check("panle: {size: [10, 10]}\n")))
        assert "panel" in item["allowed"]
        assert item["suggestion"] == "panel"

    def test_a_valid_document_is_an_empty_list(self, tmp_path: Path, capsys):
        path = tmp_path / "good.panel.yaml"
        path.write_text(VALID, encoding="utf-8")
        assert main(["check", "--format", "json", str(path)]) == 0
        assert _reported(capsys) == []

    def test_a_note_does_not_fail_and_names_its_panel(self, tmp_path: Path, capsys):
        path = tmp_path / "noted.scene.yaml"
        path.write_text(NOTED, encoding="utf-8")
        assert main(["check", "--deep", "--format", "json", str(path)]) == 0
        found = _reported(capsys)
        assert {item["level"] for item in found} == {"note"}
        assert {item["panel"] for item in found} == {"one", "two"}

    def test_a_note_with_no_place_has_no_line(self):
        """`null`, and not a first line it is not on."""
        (item,) = json.loads(findings_json([Diagnostic(rule="curved-tail", message="m")]))
        places = ("file", "line", "column", "end_line", "end_column", "allowed", "suggestion")
        assert {item[key] for key in places} == {None}
        assert item["path"] == []

    def test_it_is_ascii_whatever_the_document_holds(self):
        """So no console's code page can change it, and half a surrogate pair is no fault."""
        written = findings_json([Diagnostic(rule="syntax", message="é \ud800", panel="é")])
        assert written.isascii()
        assert json.loads(written)[0]["message"] == "é \ud800"

    def test_o_writes_the_report(self, tmp_path: Path, capsys):
        path, report = tmp_path / "faulty.panel.yaml", tmp_path / "report.json"
        path.write_text(FAULTY, encoding="utf-8")
        main(["check", "--format", "json", str(path)])
        printed = capsys.readouterr().out
        assert main(["check", "--format", "json", "-o", str(report), str(path)]) == 1
        assert report.read_text(encoding="utf-8") == printed


class TestTheSchema:
    def test_it_names_every_key_a_finding_has(self):
        item = findings_schema()["items"]
        assert list(item["properties"]) == KEYS
        assert item["required"] == KEYS
        assert all(item["properties"][key]["description"] for key in KEYS)

    def test_a_key_or_a_rule_added_later_is_no_fault(self):
        """What the reference promises: a later release may add either."""
        region = Region(Position(1, 1), Position(1, 2))
        (item,) = json.loads(findings_json([Diagnostic(rule="syntax", message="", region=region)]))
        validator = Draft202012Validator(findings_schema())
        validator.validate([{**item, "rule": "not-yet-written", "added": 1}])
        assert not validator.is_valid([{**item, "level": "warning"}])

    def test_the_command_writes_it_and_the_site_serves_it(self, capsys):
        assert main(["schema", "--findings"]) == 0
        printed = capsys.readouterr().out
        shipped = ROOT / "editor" / "schemas" / "findings.schema.json"
        assert shipped.read_text(encoding="utf-8") == printed


class TestStandardInput:
    @pytest.mark.parametrize(
        ("kind", "document"),
        [("panel", VALID), ("scene", NOTED), ("panel", '{"cast": {"a": {"reference": "alice"}}}')],
    )
    def test_check_reads_a_dash_from_it(self, pipe, capsys, kind: str, document: str):
        pipe(document)
        assert main(["check", "-", "--stdin-kind", kind]) == 0
        assert "<stdin>: ok" in capsys.readouterr().out

    def test_a_finding_is_in_stdin(self, pipe, capsys):
        pipe(FAULTY)
        assert main(["check", "-"]) == 1
        assert "<stdin>:4:15: unknown-actor: " in capsys.readouterr().err

    def test_a_script_is_named_as_one(self, pipe, capsys):
        pipe(SCRIPT)
        assert main(["check", "-", "--stdin-kind", "script", "--format", "json"]) == 0
        (found,) = _reported(capsys)
        assert (found["rule"], found["file"]) == ("looks-like-dialogue", "<stdin>")

    def test_it_is_checked_beside_a_file(self, pipe, tmp_path: Path, capsys):
        path = tmp_path / "good.panel.yaml"
        path.write_text(VALID, encoding="utf-8")
        pipe(FAULTY)
        assert main(["check", str(path), "-"]) == 1
        assert "<stdin>:4:15:" in capsys.readouterr().err

    def test_no_more_than_a_document_may_hold_is_read(self, pipe, capsys):
        pipe(b"#" * (LIMITS.document_bytes + 1))
        assert main(["check", "-"]) == 1
        said = capsys.readouterr().err
        assert "<stdin>: larger than" in said
        pipe(b"#" * (LIMITS.document_bytes + 1))
        assert main(["build", "-"]) == 1
        assert capsys.readouterr().err == said

    def test_bytes_that_are_not_utf8_are_the_documents_fault(self, pipe, tmp_path, capsys):
        pipe(b"cast: {\xe9: {}}\n")
        assert main(["check", "-"]) == 1
        assert "syntax: not UTF-8 text: byte 7 is 0xe9" in capsys.readouterr().err
        pipe(b"cast: {\xe9: {}}\n")
        assert main(["build", "-", "-o", str(tmp_path / "x.svg")]) == 1
        assert "not UTF-8 text: byte 7 is 0xe9" in capsys.readouterr().err

    @pytest.mark.parametrize("command", ["check", "build"])
    def test_a_file_it_names_is_read_from_the_working_directory(
        self, pipe, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys, command: str
    ):
        """As for a file that lay there: `..` leaves the folder, unless a `scenet.toml` above
        makes the folder that holds it the root."""
        (tmp_path / "pip.puppet.yaml").write_bytes(
            next((ROOT / "examples" / "gallery").glob("puppets/*.puppet.yaml")).read_bytes()
        )
        below = tmp_path / "below"
        below.mkdir()
        beside = "cast: {pip: {reference: pip.puppet.yaml}}\n"
        above = "cast: {pip: {reference: ../pip.puppet.yaml}}\n"
        monkeypatch.chdir(tmp_path)
        pipe(beside)
        assert main([command, "-"]) == 0
        monkeypatch.chdir(below)
        pipe(above)
        assert main([command, "-"]) == 1
        assert "outside" in capsys.readouterr().err
        (tmp_path / "scenet.toml").touch()
        pipe(above)
        assert main([command, "-"]) == 0

    def test_build_writes_stdin_svg_in_the_working_directory(
        self, pipe, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
    ):
        monkeypatch.chdir(tmp_path)
        pipe(VALID)
        assert main(["build", "-"]) == 0
        assert [path.name for path in tmp_path.iterdir()] == ["stdin.svg"]
        assert "wrote stdin.svg" in capsys.readouterr().out

    def test_build_writes_what_the_file_builds(self, pipe, tmp_path: Path, capsys):
        path = tmp_path / "a.panel.yaml"
        path.write_text(VALID, encoding="utf-8")
        pipe(VALID)
        assert main(["build", "-", "-o", str(tmp_path / "piped.svg")]) == 0
        assert main(["build", str(path)]) == 0
        assert (tmp_path / "piped.svg").read_bytes() == (tmp_path / "a.svg").read_bytes()

    def test_build_places_a_fault_in_it(self, pipe, capsys):
        """At its line, as it does in a file, whichever way the error knew its place."""
        for document, place in (
            (FAULTY, "<stdin>:4:15: unknown-actor"),
            ("setting: {place: park, masses: []}\n", "<stdin>:1:"),
            ('cast: {a: {reference: alice}}\nscript: [{say: {by: a, text: "\\u4e00"}}]\n', ":2:"),
        ):
            pipe(document)
            assert main(["build", "-"]) == 1
            assert place in capsys.readouterr().err

    @pytest.mark.parametrize(
        ("arguments", "said"),
        [
            (["check", "-", "-"], "standard input can be read only once"),
            (["build", "-", "-"], "standard input can be read only once"),
            (["build", "-", "--watch"], "--watch"),
            (["check", "a.panel.yaml", "--stdin-kind", "panel"], "--stdin-kind"),
            (["build", "a.panel.yaml", "--stdin-kind", "panel"], "--stdin-kind"),
        ],
    )
    def test_a_call_that_means_nothing_is_a_usage_error(
        self, tmp_path: Path, monkeypatch, capsys, arguments: list[str], said: str
    ):
        (tmp_path / "a.panel.yaml").write_text(VALID, encoding="utf-8")
        monkeypatch.chdir(tmp_path)
        assert main(arguments) == 2
        assert said in capsys.readouterr().err
        assert not list(tmp_path.glob("*.svg"))

    def test_a_file_called_dash_is_reached_by_its_folder(self, tmp_path: Path, monkeypatch, capsys):
        """`./-`, as every command that reads `-` from standard input has it."""
        monkeypatch.chdir(tmp_path)
        assert main(["check", "./-"]) == 2
        assert "no such file" in capsys.readouterr().err


def test_every_rule_the_catalogue_holds_can_be_written():
    found = [Diagnostic(rule=rule, message="m") for rule in RULES]
    assert [item["rule"] for item in json.loads(findings_json(found))] == list(RULES)
