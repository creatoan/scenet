"""Findings as data: `scenet.check`, `scenet check --format json`, and standard input.

A program or a model that wants what is wrong with a document gets it as data, without
reading prose or SARIF, and without writing the document to a file first.
"""

import inspect
import io
import json
import string
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fontTools import subset
from fontTools.ttLib import TTFont
from jsonschema import Draft202012Validator

import scenet
from scenet import Diagnostic, Font, Limits, check, checks, diagnostics, pipeline
from scenet.assets.contract import PuppetLibrary
from scenet.checks import checked, findings_json
from scenet.cli import main
from scenet.diagnostics import COMPILE_NOTES, RULES, diagnose, diagnose_file
from scenet.frontends import script_front
from scenet.frontends.positions import Position, Region, has_path
from scenet.limits import LIMITS
from scenet.paths import document_text
from scenet.pipeline import CompileResult
from scenet.safe_yaml import load
from scenet.schema import findings_schema
from tests.images import contract, png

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


def _ascii_font() -> bytes:
    """Comic Neue cut down to printable ASCII: no accents."""
    face = TTFont(ROOT / "examples" / "gallery" / "fonts" / "ComicNeue-Regular.ttf")
    options = subset.Options()
    options.notdef_outline = True
    cutter = subset.Subsetter(options)
    cutter.populate(text=string.printable)
    cutter.subset(face)
    written = io.BytesIO()
    face.save(written)
    return written.getvalue()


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
        assert {item.rule for item in decided} == {"camera-retreated"}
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

    @pytest.mark.parametrize(
        ("syntax", "text", "line"),
        [
            ("yaml", VALID, 2),
            ("script", "---\ncast: {A: {reference: alice}}\n---\nPANEL 1\n\nA\nHi.\n", 6),
        ],
    )
    def test_a_note_on_a_balloon_is_at_its_line(
        self, syntax: str, text: str, line: int, monkeypatch: pytest.MonkeyPatch
    ):
        """As no small document bends a tail, the note is made here."""
        whole = CompileResult.notes.fget
        assert whole is not None

        def bent(result: CompileResult) -> tuple[Diagnostic, ...]:
            path = (*result._path, "script", 0)  # pyright: ignore[reportPrivateUsage]
            return (Diagnostic(rule="curved-tail", message="m", path=path),)

        monkeypatch.setattr(CompileResult, "notes", property(bent))
        (item,) = [i for i in scenet.check(text, syntax=syntax, deep=True) if _decided(i)]
        assert item.region is not None
        assert item.region.start.line == line

    def test_deep_compiles_with_the_library_and_the_folder_it_was_given(self, tmp_path: Path):
        """The compile a clean document gets is a call of its own."""
        puppet = next((ROOT / "examples" / "gallery").glob("puppets/*.puppet.yaml"))
        text = "cast: {pip: {reference: pip.puppet.yaml}}\n"
        assert scenet.check(text, base={"pip.puppet.yaml": puppet.read_bytes()}, deep=True) == []
        library = scenet.default_library()
        spec = library.get("alice")
        named = PuppetLibrary({"zoe": spec.model_copy(update={"name": "zoe"})})
        assert scenet.check("cast: {a: {reference: zoe}}", library=named, deep=True) == []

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


#: Cropped marks, and a cast that is a list or not, in the panel or shared by a scene. The
#: marks are not in the order they are sorted in.
_MARKED = "reference: alice, marks: [squeans, plewds]"
_CLOSE = "panel: {size: [600, 400]}\ncamera: {shot: extreme_close_up}\n"
LONE_MARKS = f"{_CLOSE}cast: {{a: {{{_MARKED}}}}}\n"
LISTED_CAST = f"{_CLOSE}cast:\n  - {{id: a, {_MARKED}}}\n"
SHARED_MARKS = f"{_CLOSE}cast: {{a: {{{_MARKED}}}}}\npanels:\n  - {{id: one}}\n  - {{id: two}}\n"
OWN_MARKS = f"{_CLOSE}panels: {{one: {{cast: {{a: {{{_MARKED}}}}}}}}}\n"
PART_SHARED = (
    f"{_CLOSE}cast: {{a: {{{_MARKED}}}}}\npanels: {{one: {{cast: {{a: {{expression: happy}}}}}}}}\n"
)


def _a_picture() -> tuple[str, dict[str, bytes]]:
    """A scene whose picture draws a figure nobody cast, under an inset that covers it."""
    figures = {
        "ana": {"face": {"center": [150, 200], "radius": 40}},
        "carl": {"face": {"center": [520, 80], "radius": 40}},
    }
    text = (
        "page: {size: [800, 600]}\n"
        "panels:\n"
        "  whole: {cast: {ANA: {figure: ana}}, setting: {image: p.png}}\n"
        "  small: {cast: {b: {reference: bob}}}\n"
        "pages: [{tiers: [{panels: [{use: whole, insets: "
        "[{use: small, at: top_right, scale: 0.4}]}]}]}]\n"
    )
    return text, {"p.png": png(600, 400), "p.art.yaml": contract((600, 400), figures, [])}


class TestWherePathsLead:
    """#372: each key, and each index from 0, of the document as it is written."""

    @pytest.mark.parametrize(
        "text",
        [
            NOTED,
            LISTED,
            json.dumps(load(LISTED)),
            LONE_MARKS,
            LISTED_CAST,
            SHARED_MARKS,
            OWN_MARKS,
            PART_SHARED,
        ],
        ids=[
            "scene",
            "listed",
            "json",
            "panel",
            "listed-cast",
            "shared-cast",
            "own-cast",
            "part-shared",
        ],
    )
    def test_every_one_leads_there(self, text: str):
        report = checked(text, deep=True)
        assert {item.rule for item in report.found} & set(COMPILE_NOTES)
        assert [path for path in report.paths if not has_path(load(text), path)] == []

    def test_a_list_has_an_index_whichever_found_it(self):
        report = checked(LISTED, deep=True)
        assert {item.rule for item in report.found} == {"word-limit", "camera-retreated"}
        assert {
            (item.panel, *path[:2]) for item, path in zip(report.found, report.paths, strict=True)
        } == {
            ("one", "panels", 0),
            ("two", "panels", 1),
        }

    @pytest.mark.parametrize(
        ("text", "above", "line"),
        [
            (LONE_MARKS, ("cast", "a"), 3),
            (LISTED_CAST, ("cast", 0), 4),
            (SHARED_MARKS, ("cast", "a"), 3),
            (OWN_MARKS, ("panels", "one", "cast", "a"), 3),
            (PART_SHARED, ("cast", "a"), 3),
        ],
        ids=["panel", "listed-cast", "shared-cast", "own-cast", "part-shared"],
    )
    def test_a_mark_is_at_its_place_in_the_list_its_author_wrote(
        self, text: str, above: tuple[str | int, ...], line: int
    ):
        report = checked(text, deep=True)
        marks = [
            (item, path)
            for item, path in zip(report.found, report.paths, strict=True)
            if item.rule == "cropped-marks"
        ]
        assert marks
        for item, path in marks:
            assert path[:-1] == (*above, "marks")
            assert item.path[-1] == ["squeans", "plewds"][int(path[-1])]
            assert item.region is not None
            assert item.region.start.line == line
        assert len({item.fingerprint() for item, _ in marks}) == len(marks)

    def test_a_figure_nobody_cast_is_at_the_picture(self):
        text, files = _a_picture()
        report = checked(text, base=files, deep=True)
        ((item, path),) = [
            each
            for each in zip(report.found, report.paths, strict=True)
            if each[0].rule == "inset-covers-face"
        ]
        assert item.path == ("panels", "whole", "setting", "image", "carl")
        assert path == ("panels", "whole", "setting", "image")
        assert has_path(load(text), path)

    def test_a_script_stops_at_the_marks(self):
        text = f"---\n{_CLOSE}cast: {{A: {{{_MARKED}}}}}\n---\nPANEL 1\nA\nHi.\n"
        report = checked(text, syntax="script", deep=True)
        found = {
            p for i, p in zip(report.found, report.paths, strict=True) if i.rule == "cropped-marks"
        }
        assert found == {("panels", "1", "cast", "A", "marks")}

    def test_the_command_writes_it(self, tmp_path: Path, capsys):
        path = tmp_path / "a.scene.yaml"
        path.write_text(SHARED_MARKS, encoding="utf-8")
        assert main(["check", "--deep", "--format", "json", str(path)]) == 0
        found = _reported(capsys)
        assert found
        assert {item["panel"] for item in found} == {"one", "two"}
        assert all(has_path(load(SHARED_MARKS), tuple(item["path"])) for item in found)


@pytest.mark.parametrize("panels", [2, 12])
def test_a_script_is_read_as_often_whatever_the_number_of_its_notes(
    panels: int, monkeypatch: pytest.MonkeyPatch
):
    """By the check, by the compile, and once for where the notes are: 1,200 took 49 s."""
    marks = "@cast: {ann: {reference: alice, marks: [squeans, plewds, grawlixes]}}"
    text = "---\ncast: {ann: {reference: alice}}\n---\n" + "".join(
        f"PANEL {number}\n@panel: {{size: [600, 400]}}\n"
        f"@camera: {{shot: extreme_close_up}}\n{marks}\n"
        for number in range(1, panels + 1)
    )
    parse = script_front.parse_script_document
    reads: list[str] = []

    def counted(text: str, **options: Any) -> Any:
        reads.append(text)
        return parse(text, **options)

    for module in (script_front, diagnostics, checks):
        monkeypatch.setattr(module, "parse_script_document", counted)
    found = check(text, syntax="script", deep=True)
    assert len(found) >= 3 * panels
    assert all(item.region is not None for item in found)
    assert len(reads) == 3


class TestTheArgumentsOfCompile:
    """What passes the check compiles with the same arguments, and what does not, does not."""

    def test_they_are_compiles(self):
        """All but `dependencies`, which is for a host that rebuilds."""
        compiled = dict(inspect.signature(scenet.compile).parameters)
        del compiled["dependencies"]
        checked = dict(inspect.signature(scenet.check).parameters)
        del checked["deep"]
        assert {name: (it.default, it.kind) for name, it in checked.items()} == {
            name: (it.default, it.kind) for name, it in compiled.items()
        }

    @pytest.mark.parametrize("deep", [False, True])
    @pytest.mark.parametrize("syntax", ["yaml", "script"])
    def test_a_letter_the_font_lacks_is_a_finding(self, syntax: str, deep: bool):
        """The font is given, so the document's own face, which has it, is not asked."""
        text = {
            "yaml": 'cast: {a: {reference: alice}}\nscript: [{say: {by: a, text: "\u00e9"}}]\n',
            "script": "---\ncast: {A: {reference: alice}}\n---\nPANEL 1\nA\n\u00e9\n",
        }[syntax]
        font = Font.from_bytes(_ascii_font())
        plain = scenet.check(text, syntax=syntax, deep=deep)
        given = scenet.check(text, syntax=syntax, font=font, deep=deep)
        assert plain == []
        assert [item.rule for item in given if item.level == "error"] == ["missing-glyph"]
        with pytest.raises(scenet.ScenetError) as caught:
            scenet.compile(text, syntax=syntax, font=font)
        assert caught.value.rule == "missing-glyph"
        assert scenet.check(text, syntax=syntax, deep=deep) == plain, "and no longer than the call"

    def test_a_letter_only_the_given_font_has_is_none(self, tmp_path: Path):
        """The reverse: the document's own face lacks it, and is not the one used."""
        narrow = tmp_path / "ascii.ttf"
        narrow.write_bytes(_ascii_font())
        wide = Font.from_bytes(
            (ROOT / "examples" / "gallery" / "fonts" / "ComicNeue-Regular.ttf").read_bytes()
        )
        text = (
            "lettering: {font: ascii.ttf}\ncast: {a: {reference: alice}}\n"
            'script: [{say: {by: a, text: "\\u00e9"}}]\n'
        )
        (item,) = scenet.check(text, base=tmp_path)
        assert item.rule == "missing-glyph"
        for deep in (False, True):
            assert scenet.check(text, base=tmp_path, font=wide, deep=deep) == []
        assert scenet.compile(text, base=tmp_path, font=wide).panels

    @pytest.mark.parametrize("deep", [False, True])
    def test_a_value_past_the_limits_is_a_finding(self, deep: bool):
        limits = Limits(actors_per_panel=1)
        found = scenet.check(NOTED, limits=limits, path="a.scene.yaml", deep=deep)
        over = [item for item in found if item.level == "error"]
        assert {item.rule for item in over} == {"limit"}
        with pytest.raises(scenet.ScenetError) as caught:
            scenet.compile(NOTED, limits=limits, path="a.scene.yaml")
        assert over == list(caught.value.findings)
        assert [item.region for item in over] == [item.region for item in caught.value.findings]
        assert scenet.check(NOTED, limits=Limits()) == scenet.check(NOTED)

    def test_a_limit_in_a_list_is_at_an_index(self):
        text = "panels:\n  - {id: one, cast: {a: {reference: alice}, b: {reference: bob}}}\n"
        (item,) = scenet.check(text, limits=Limits(actors_per_panel=1))
        assert (item.panel, item.path) == ("one", ("panels", 0, "cast"))

    def test_a_limit_is_said_beside_another_fault(self):
        text = "cast: {a: {reference: alise}, b: {reference: bob}}\n"
        for deep in (False, True):
            found = scenet.check(text, limits=Limits(actors_per_panel=1), deep=deep)
            assert sorted(item.rule for item in found) == ["limit", "unknown-puppet"]


class TestAFileTheDocumentNames:
    @pytest.fixture
    def folder(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
        """A document in a folder of the working directory, casting a puppet that is none."""
        below = tmp_path / "s1"
        below.mkdir()
        (below / "a.panel.yaml").write_text("cast: {a: {reference: b.puppet.yaml}}\n", "utf-8")
        (below / "b.puppet.yaml").write_text("name: b\nSECRETX: 1\n", "utf-8")
        monkeypatch.chdir(tmp_path)
        return below

    def test_its_own_keys_are_not_written(self, folder: Path, capsys):
        assert main(["check", "--format", "json", "s1/a.panel.yaml"]) == 1
        printed = capsys.readouterr().out
        assert "SECRETX" not in printed
        found = json.loads(printed)
        assert {item["file"] for item in found} == {"s1/b.puppet.yaml"}
        assert [item["path"] for item in found] == [[]] * len(found)

    def test_a_document_typed_absolute_has_it_so_too(self, folder: Path, capsys):
        main(["check", "--format", "json", str(folder / "a.panel.yaml")])
        found = _reported(capsys)
        assert {item["file"] for item in found} == {(folder / "b.puppet.yaml").as_posix()}

    def test_a_folder_nobody_typed_is_not_written(self, folder: Path, tmp_path: Path, capsys):
        """The root's marker is found by looking above the document, from its whole path."""
        (tmp_path / "scenet.toml").write_text("x = 1\n", "utf-8")
        assert main(["check", "--format", "json", "s1/a.panel.yaml"]) == 1
        (found,) = _reported(capsys)
        assert (found["file"], found["line"]) == ("scenet.toml", 1)


class TestAFileThatCannotBeRead:
    @pytest.mark.parametrize("form", ["text", "json", "sarif"])
    def test_it_is_a_finding_beside_the_others(self, tmp_path: Path, capsys, form: str):
        faulty, folder = tmp_path / "faulty.panel.yaml", tmp_path / "folder.panel.yaml"
        big = tmp_path / "big.panel.yaml"
        faulty.write_text(FAULTY, encoding="utf-8")
        folder.mkdir()
        big.write_bytes(b"#" * (LIMITS.document_bytes + 1))
        assert main(["check", "--format", form, str(big), str(faulty), str(folder)]) == 1
        captured = capsys.readouterr()
        said = captured.err if form == "text" else captured.out
        assert said.count("file-read") >= 2
        assert "unknown-actor" in said
        if form == "json":
            found = json.loads(said)
            assert [item["file"] for item in found if item["rule"] == "file-read"] == [
                big.as_posix(),
                folder.as_posix(),
            ]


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

    def test_a_value_an_author_wrote_is_cut_as_a_message_cuts_it(self):
        long = "x" * 500
        item = Diagnostic(rule="unknown-actor", message="m", allowed=(long,), suggestion=long)
        (written,) = json.loads(findings_json([item]))
        assert written["allowed"] == [written["suggestion"]]
        assert len(written["suggestion"]) < 200

    def test_a_fault_in_a_key_ends_in_the_marker(self):
        (item, *_) = json.loads(findings_json(scenet.check("cast: {old man: {reference: alice}}")))
        assert item["path"] == ["cast", "old man", "[key]"]
        described = findings_schema()["items"]["properties"]["path"]["description"]
        assert "[key]" in described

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
        assert "<stdin>:1:1: file-read: larger than" in capsys.readouterr().err
        pipe(b"#" * (LIMITS.document_bytes + 1))
        assert main(["build", "-", "-o", "out.svg"]) == 1
        assert "<stdin>: larger than" in capsys.readouterr().err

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
        to = ["-o", "out.svg"] if command == "build" else []
        monkeypatch.chdir(tmp_path)
        pipe(beside)
        assert main([command, "-", *to]) == 0
        monkeypatch.chdir(below)
        pipe(above)
        assert main([command, "-", *to]) == 1
        assert "outside" in capsys.readouterr().err
        pipe(above)
        assert main([command, "-", *to, "--root", str(tmp_path)]) == 0, "`--root` holds for it"
        (tmp_path / "scenet.toml").touch()
        pipe(above)
        assert main([command, "-", *to]) == 0

    def test_build_asks_where_to_write_it(
        self, pipe, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
    ):
        """A name nobody chose could be a file that is there, or a link to one."""
        monkeypatch.chdir(tmp_path)
        (tmp_path / "stdin.svg").write_text("mine", encoding="utf-8")
        pipe(VALID)
        assert main(["build", "-"]) == 2
        assert "-o" in capsys.readouterr().err
        assert (tmp_path / "stdin.svg").read_text(encoding="utf-8") == "mine"
        pipe(VALID)
        assert main(["build", "-", "-o", "out/"]) == 0
        assert [path.name for path in (tmp_path / "out").iterdir()] == ["stdin.svg"]

    def test_build_reads_the_kind_it_is_told(self, pipe, tmp_path: Path):
        pipe(SCRIPT)
        to = str(tmp_path / "one.svg")
        assert main(["build", "-", "--stdin-kind", "script", "-o", to]) == 0

    @pytest.mark.parametrize("end", [b"\r\n", b"\r"], ids=["crlf", "cr"])
    def test_a_line_may_end_as_in_a_file(self, pipe, capsys, end: bytes):
        """A block scalar would keep the CR in the text, and a script would not be split."""
        for document, kind in ((FAULTY, "panel"), (SCRIPT, "script")):
            reports: list[str] = []
            for data in (document.encode(), document.encode().replace(b"\n", end)):
                pipe(data)
                main(["check", "-", "--stdin-kind", kind, "--format", "json"])
                reports.append(capsys.readouterr().out)
            assert reports[0] == reports[1]
        assert document_text(b"a\r\nb\rc\n", Path("a.script")) == "a\nb\nc\n"

    def test_no_more_than_the_limit_is_asked_of_it(self, pipe, monkeypatch, capsys):
        """A pipe that never ends is refused, not read until memory does."""
        pipe(b"")
        asked: list[int] = []

        def endless(size: int = -1) -> bytes:
            asked.append(size)
            return b"#" * max(size, 0)

        monkeypatch.setattr("sys.stdin", SimpleNamespace(buffer=SimpleNamespace(read=endless)))
        assert main(["check", "-"]) == 1
        assert asked == [LIMITS.document_bytes + 1]

    @pytest.mark.parametrize("command", [["check", "-"], ["build", "-", "-o", "out.svg"]])
    def test_a_closed_one_is_a_usage_error(self, monkeypatch, capsys, command: list[str]):
        """As `<&-` leaves it."""
        monkeypatch.setattr("sys.stdin", None)
        assert main(command) == 2
        assert "standard input is closed" in capsys.readouterr().err

    def test_one_the_system_will_not_read_is_a_finding(self, monkeypatch, capsys):
        """A folder, say: `scenet check - < .`."""

        def refuses(_size: int) -> bytes:
            raise IsADirectoryError(21, "Is a directory")

        monkeypatch.setattr("sys.stdin", SimpleNamespace(buffer=SimpleNamespace(read=refuses)))
        assert main(["check", "-", "--format", "json"]) == 1
        (found,) = _reported(capsys)
        assert (found["rule"], found["file"]) == ("file-read", "<stdin>")

    def test_a_file_called_as_standard_input_is_reported_is_a_file(
        self, pipe, tmp_path: Path, monkeypatch, capsys
    ):
        """Only `-` is standard input, whatever a file is called."""
        monkeypatch.chdir(tmp_path)
        pipe(VALID)
        for command in ("check", "build"):
            assert main([command, "<stdin>"]) == 2
            assert "no such file" in capsys.readouterr().err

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
            assert main(["build", "-", "-o", "out.svg"]) == 1
            assert place in capsys.readouterr().err

    @pytest.mark.parametrize(
        ("arguments", "said"),
        [
            (["check", "-", "-"], "standard input can be read only once"),
            (["build", "-", "-"], "standard input can be read only once"),
            (["build", "-", "--watch"], "--watch"),
            (["build", "-"], "-o"),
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
