"""Every note the compiler gives has a name.

A compile note is a sentence: something the compiler decided that the source did not
literally ask for -- a camera that retreated, a tail that bent, a face an inset covers. A
gallery example that shows one declares it in the manifest's `notes:`, as an example that
shows a check's note declares its rule. So each kind of sentence has a stable name too, as
each rule has, and the sentences themselves are free to be reworded.
"""

import re
from dataclasses import replace
from pathlib import Path
from typing import get_args

import pytest

import scenet
from scenet import Diagnostic
from scenet.diagnostics import COMPILE_NOTES, RULES, to_sarif
from scenet.ir import Face
from scenet.pipeline import CompileNoteRule, CompileResult, compile_text
from scenet.solve.camera import Retreat
from scenet.solve.text import SHIPPED_FACES

ROOT = Path(__file__).resolve().parents[1]
DEBUG = ROOT / "docs" / "howto" / "debug_a_layout.md"
REFERENCE = ROOT / "docs" / "reference" / "diagnostics.md"

#: Two characters at a close-up in a panel too small for them: the camera retreats.
CROWDED = (
    "{panel: {size: [600.0, 400.0]}, camera: {shot: close_up},"
    " cast: {a: {reference: alice}, b: {reference: bob}}, staging: [a left_of b]}"
)

_PANEL = "camera: {shot: close_up}, staging: [a left_of b]"
_CAST = "panel: {size: [600.0, 400.0]}\ncast: {a: {reference: alice}, b: {reference: bob}}\n"

#: The same crowded panel twice, its panels a mapping, then a list, then a comic script's.
SCENE = f"{_CAST}panels: {{one: {{{_PANEL}}}, two: {{{_PANEL}}}}}\n"
LISTED = f"{_CAST}panels: [{{id: one, {_PANEL}}}, {{id: two, {_PANEL}}}]\n"
SCRIPT = (
    "---\npanel: {size: [600.0, 400.0]}\n"
    "cast: {ANN: {reference: alice}, BEN: {reference: bob}}\n---\n"
) + "".join(f"PANEL {number}\n@shot: close_up\n\nANN\nHi.\n\nBEN\nHello.\n\n" for number in (1, 2))


class TestTheNames:
    def test_each_is_lowercase_words_joined_by_hyphens(self):
        """Spelled as a check's rules are, since a manifest lists both side by side."""
        names = get_args(CompileNoteRule)
        assert names
        assert [name for name in names if not re.fullmatch(r"[a-z]+(-[a-z]+)*", name)] == []

    def test_none_is_also_a_checks_rule(self):
        """One name in `notes:` is one thing."""
        assert sorted(set(get_args(CompileNoteRule)) & set(RULES)) == []

    def test_each_is_explained_where_the_notes_are(self):
        """The how-to that reads the notes links each to its entry in the reference."""
        page = DEBUG.read_text(encoding="utf-8")
        link = "[`{0}`](../reference/diagnostics.md#{0})"
        assert [n for n in get_args(CompileNoteRule) if link.format(n) not in page] == []
        assert [
            n
            for n in get_args(CompileNoteRule)
            if f"### `{n}`" not in REFERENCE.read_text(encoding="utf-8")
        ] == []


class TestTheNotes:
    def test_a_note_is_a_diagnostic_with_its_name(self):
        """#348: one type for every note, a panel's as a book's."""
        (note,) = scenet.compile_panel(CROWDED).notes
        assert note == Diagnostic(rule="camera-retreated", message=note.message)
        assert note.message.startswith("camera retreated to ")

    @pytest.mark.parametrize(
        ("pullback", "said"),
        [(0.994, ["99%"]), (0.9949, ["99%"]), (0.9951, []), (0.9999, []), (1.0, [])],
    )
    def test_no_note_says_a_retreat_to_all_of_the_shot(self, pullback: float, said: list[str]):
        """Whatever it retreated for: 100% of the framing asked for is no retreat to a reader."""
        result = scenet.compile_panel(CROWDED)
        assert result.trace.camera is not None
        for reason in Retreat:
            camera = replace(result.trace.camera, pullback=pullback, retreated_for=reason)
            notes = replace(result, trace=replace(result.trace, camera=camera)).notes
            told = " ".join(n.message for n in notes if n.rule == "camera-retreated")
            assert re.findall(r"\d+%", told) == said

    def test_a_lone_panels_note_names_no_panel_and_no_file(self):
        """As an error in one does: there is no other panel, and a text came from no file."""
        (note,) = scenet.compile_panel(CROWDED).notes
        assert (note.path, note.source, note.region, note.panel) == ((), None, None, None)

    def test_a_note_names_the_file_compiled(self, tmp_path: Path):
        file = tmp_path / "crowded.panel.yaml"
        file.write_text(CROWDED, encoding="utf-8")
        (read,) = scenet.compile_panel(file).notes
        (given,) = scenet.compile_panel(CROWDED, path="crowded.panel.yaml").notes
        assert (read.source, given.source) == (file, Path("crowded.panel.yaml"))

    def test_a_note_names_its_panel_as_an_error_does(self):
        """The mapping form and the list form alike: the path holds the name."""
        for text in (SCENE, LISTED):
            book = scenet.compile(text)
            assert [
                (note.panel, note.path) for result in book.panels.values() for note in result.notes
            ] == [("one", ("panels", "one")), ("two", ("panels", "two"))]

    def test_a_scripts_panels_are_named_too(self):
        book = scenet.compile(SCRIPT, syntax="script", path="two.scenet")
        assert [
            (note.panel, note.path, note.source)
            for result in book.panels.values()
            for note in result.notes
        ] == [
            ("1", ("panels", "1"), Path("two.scenet")),
            ("2", ("panels", "2"), Path("two.scenet")),
        ]

    def test_a_note_on_the_lettering_is_placed_as_the_others_are(self):
        """It is found on another path than the rest, while the panel is lettered."""
        face = Path(SHIPPED_FACES[Face.REGULAR])
        text = (
            f"lettering: {{font: {face.name}}}\ncast: {{a: {{reference: alice}}}}\n"
            "panels: {one: {script: [{caption: {text: Later., kind: locale}}]}, two: {}}\n"
        )
        (note,) = scenet.compile(text, base=face.parent).panels["one"].notes
        assert (note.rule, note.panel) == ("italic-stand-in", "one")

    def test_the_same_note_in_two_panels_is_two_notes(self):
        """In a `set`, and in SARIF, where one fingerprint would make them one alert."""
        book = scenet.compile(SCENE, path="scene.yaml")
        found = [note for result in book.panels.values() for note in result.notes]
        assert len({note.message for note in found}) == 1
        assert len(set(found)) == 2
        (run,) = to_sarif(found)["runs"]
        prints = [result["partialFingerprints"] for result in run["results"]]
        assert prints[0] != prints[1]
        assert [
            result["locations"][0]["physicalLocation"]["artifactLocation"]["uri"]
            for result in run["results"]
        ] == ["scene.yaml", "scene.yaml"]

    def test_every_one_is_of_level_note(self):
        assert {Diagnostic(rule=rule, message="").level for rule in COMPILE_NOTES} == {"note"}

    def test_a_rule_no_catalogue_holds_still_has_no_level(self):
        with pytest.raises(KeyError, match="no-such-rule"):
            _ = Diagnostic(rule="no-such-rule", message="").level

    def test_sarif_takes_one_beside_a_finding(self):
        notes = scenet.compile_panel(CROWDED).notes
        (run,) = to_sarif([Diagnostic(rule="unknown-key", message="m"), *notes])["runs"]
        described = run["tool"]["driver"]["rules"]
        assert [(rule["name"], rule["defaultConfiguration"]["level"]) for rule in described] == [
            ("camera-retreated", "note"),
            ("unknown-key", "error"),
        ]
        assert described[0]["shortDescription"]["text"] == COMPILE_NOTES["camera-retreated"].summary
        assert [found["level"] for found in run["results"]] == ["error", "note"]

    def test_a_panel_with_nothing_to_say_has_no_note(self):
        assert scenet.compile_panel("cast: {a: {reference: alice}}").notes == ()


#: One character with every mark there is, at a framing that leaves no room for them. The
#: caption and the effect come first, so that a balloon's place among the balloons is not its
#: place in the script.
MARKED = """
panel: {size: [600.0, 400.0]}
camera: {shot: extreme_close_up}
cast:
  a: {reference: alice, marks: [squeans, plewds, grawlixes]}
script:
  - caption: {text: Later.}
  - say: {by: a, text: Oh.}
"""


def _with_curved_tails(result: CompileResult) -> CompileResult:
    """A compiled panel whose every tail had to bend, as no small document makes one do."""
    balloons = tuple(
        balloon.model_copy(
            update={"tail": balloon.tail.model_copy(update={"control": balloon.tail.start})}
        )
        for balloon in result.core.balloons
    )
    return replace(result, core=result.core.model_copy(update={"balloons": balloons}))


class TestWhereInThePanel:
    """A note says which balloon or whose mark it is about, so that no two are one."""

    def test_each_mark_run_off_the_panel_is_a_note_of_its_own(self):
        notes = [n for n in scenet.compile_panel(MARKED).notes if n.rule == "cropped-marks"]
        assert len(notes) > 1
        assert {note.path[:-1] for note in notes} == {("cast", "a", "marks")}
        assert len({note.fingerprint() for note in notes}) == len(notes)

    def test_a_mark_is_named_and_not_counted(self):
        """The marks are sorted when they are read, so a count would name another one."""
        for note in scenet.compile_panel(MARKED).notes:
            if note.rule == "cropped-marks":
                assert str(note.path[-1]) in note.message
        turned = MARKED.replace("squeans, plewds, grawlixes", "grawlixes, plewds, squeans")
        assert scenet.compile_panel(turned).notes == scenet.compile_panel(MARKED).notes

    def test_a_curved_tail_is_at_its_line_of_the_script(self):
        (note,) = [
            note
            for note in _with_curved_tails(scenet.compile_panel(MARKED)).notes
            if note.rule == "curved-tail"
        ]
        assert note.path == ("script", 1)

    def test_and_so_in_a_scene_and_a_comic_script(self):
        scene = SCENE.replace("staging:", "script: [{say: {by: b, text: No.}}], staging:")
        for book in (scenet.compile(scene), scenet.compile(SCRIPT, syntax="script")):
            for name, result in book.panels.items():
                found = [
                    (note.panel, note.path)
                    for note in _with_curved_tails(result).notes
                    if note.rule == "curved-tail"
                ]
                assert found == [
                    (name, ("panels", name, "script", index))
                    for index in range(len(result.core.balloons))
                ]
                assert found


class TestTheFile:
    def test_a_text_compiled_by_its_syntax_names_it_too(self):
        """What the MCP server, the command line and the playground call."""
        book = compile_text(CROWDED, syntax="yaml", source=Path("crowded.panel.yaml"))
        ((note,),) = [result.notes for result in book.panels.values()]
        assert note.source == Path("crowded.panel.yaml")


class TestEquality:
    def test_where_a_panel_was_written_is_not_what_it_compiled_to(self):
        """One panel from two files, and alone or in a scene, is one result."""
        text = "cast: {a: {reference: alice}}"
        alone = scenet.compile_panel(text)
        assert alone == scenet.compile_panel(text, path="a.panel.yaml")
        assert alone == scenet.compile(f"{text}\npanels: {{one: {{}}}}").panels["one"]
        assert alone != scenet.compile_panel("cast: {a: {reference: bob}}")
