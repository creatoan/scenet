"""Every note the compiler gives has a name.

A compile note is a sentence: something the compiler decided that the source did not
literally ask for -- a camera that retreated, a tail that bent, a face an inset covers. A
gallery example that shows one declares it in the manifest's `notes:`, as an example that
shows a check's note declares its rule. So each kind of sentence has a stable name too, as
each rule has, and the sentences themselves are free to be reworded.
"""

import re
from pathlib import Path
from typing import get_args

import pytest

import scenet
from scenet import Diagnostic
from scenet.diagnostics import COMPILE_NOTES, RULES, to_sarif
from scenet.pipeline import CompileNoteRule

ROOT = Path(__file__).resolve().parents[1]
DEBUG = ROOT / "docs" / "howto" / "debug_a_layout.md"
REFERENCE = ROOT / "docs" / "reference" / "diagnostics.md"

#: Two characters at a close-up in a panel too small for them: the camera retreats.
CROWDED = (
    "{panel: {size: [600.0, 400.0]}, camera: {shot: close_up},"
    " cast: {a: {reference: alice}, b: {reference: bob}}, staging: [a left_of b]}"
)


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

    def test_it_has_no_place_in_the_document(self):
        (note,) = scenet.compile_panel(CROWDED).notes
        assert (note.path, note.source, note.region, note.panel) == ((), None, None, None)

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
