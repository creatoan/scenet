"""A comic script's headings, directives and shot names lose nothing in silence (#358).

`PANEL 1 (wide)`, `PAGE 1, PANEL 2` and `PAGES TWO-THREE` were read as prose or as a speaker,
and `@shot medium_shot` as a description. Each is read now, or named by a note at its line.
`tests/script_corpus/headings.lines` says what each line is; this says the rest.
"""

from pathlib import Path

import pytest

from scenet.errors import ScriptSyntaxError
from scenet.frontends.script_front import (
    ScriptDocument,
    ScriptNote,
    _spread,  # pyright: ignore[reportPrivateUsage]
    parse_script_document,
)
from scenet.ir import CameraAngle, ShotType
from tests.linear_time import Hostile, assert_linear

FRONT = "---\ncast: {MAYA: {reference: alice}}\n---\n"


def read(body: str) -> ScriptDocument:
    return parse_script_document(FRONT + body)


def pages(document: ScriptDocument) -> list[list[str]]:
    """Each page's panels, in reading order."""
    return [
        [placed.use for tier in page.tiers for placed in tier.panels]
        for page in document.layout.pages
    ]


def refusal(body: str) -> ScriptSyntaxError:
    with pytest.raises(ScriptSyntaxError) as raised:
        read(body)
    return raised.value


class TestANoteAfterAPanelsNumber:
    @pytest.mark.parametrize(
        ("heading", "label", "description"),
        [
            ("PANEL 1 (wide)", "1", "(wide)"),
            ("PANEL 1 (wide):", "1", "(wide)"),
            ("Panel One(wide)", "1", "(wide)"),
            ("CASE 4B (large) .", "4B", "(large)"),
            ("PANEL 1 (wide). Maya waits.", "1", "(wide). Maya waits."),
            ("PANEL 1 (wide) - Maya waits.", "1", "(wide) - Maya waits."),
            ("PANEL TWENTY ONE (wide)", "21", "(wide)"),
        ],
    )
    def test_it_is_a_heading_and_the_note_opens_the_description(
        self, heading: str, label: str, description: str
    ):
        document = read(f"{heading}\nMAYA\nHi.\n")
        assert document.descriptions == {label: (description,)}
        assert document.panels[label].description == description
        assert document.notes == ()

    @pytest.mark.parametrize(
        "line", ["Panel 2 (the wide one) is the last.", "Panel borders (all of them)"]
    )
    def test_a_sentence_with_a_parenthesis_stays_prose(self, line: str):
        assert read(f"PANEL 1\n{line}\n").descriptions == {"1": (line,)}

    def test_a_control_character_in_it_is_refused_at_its_line(self):
        raised = refusal("PANEL 1\nPANEL 2 (wi\u0007de)\n")
        assert raised.line == 5
        assert "this panel's description" in str(raised)


def test_a_numbered_cue_with_a_colon_is_a_cue_whoever_it_names():
    raised = refusal("PANEL 1\n1. ZED:\nHi.\n")
    assert (raised.rule, raised.line) == ("unknown-actor", 5)
    assert "is spoken by unknown actor 'ZED'" in str(raised)


class TestALabelOfTwoWords:
    @pytest.mark.parametrize(
        ("heading", "label"),
        [
            ("PANEL TWENTY ONE", "21"),
            ("Panel twenty one.", "21"),
            ("Panel twenty-one. The door.", "21"),
            ("CASE DIX SEPT : La porte.", "17"),
        ],
    )
    def test_it_is_a_number(self, heading: str, label: str):
        assert list(read(f"{heading}\n").panels) == [label]

    def test_two_words_that_are_no_number_are_no_heading(self):
        document = read("PANEL 1\nPanel borders crack\n")
        assert document.descriptions == {"1": ("Panel borders crack",)}


class TestAPageAndAPanelOnOneLine:
    @pytest.mark.parametrize(
        "heading",
        [
            "PAGE 1, PANEL 1",
            "PAGE 1 - PANEL 1",
            "PAGE 1 PANEL 1",
            "PAGE ONE. PANEL ONE",
            "Page 1: Panel 1.",
            "PLANCHE 1, CASE 1",
            "PAGE 1 (one panel), PANEL 1",
            "**PAGE 1, PANEL 1**",
        ],
    )
    def test_it_opens_both(self, heading: str):
        document = read(f"{heading}\nMAYA\nHi.\n")
        assert pages(document) == [["1"]]
        assert document.lines["1"].heading == 4
        assert document.notes == ()

    def test_the_panel_takes_its_description_and_its_note(self):
        document = read("PAGE 1, PANEL 1. The door.\nPAGE 1, PANEL 2 (wide)\n")
        assert document.descriptions == {"1": ("The door.",), "2": ("(wide)",)}

    def test_the_page_already_open_is_not_opened_again(self):
        document = read(
            "PAGE 1, PANEL 1\nPAGE ONE, PANEL 2\nPAGE 2, PANEL 1\nPAGE 2, PANEL 2\nPANEL 3\n"
        )
        assert pages(document) == [["1-1", "1-2"], ["2-1", "2-2", "2-3"]]

    def test_a_page_heading_then_the_two_together_is_one_page(self):
        assert pages(read("PAGE 1\nPAGE 1, PANEL 1\nPAGE 1, PANEL 2\n")) == [["1", "2"]]

    @pytest.mark.parametrize("again", ["PAGE 1\nPANEL 3\n", "PAGE 1, PANEL 3\n"])
    def test_a_page_closed_is_opened_again_as_its_heading_alone_does(self, again: str):
        document = read(f"PAGE 1\nPANEL 1\nPAGE 2\nPANEL 2\n{again}")
        assert pages(document) == [["1"], ["2"], ["3"]]

    @pytest.mark.parametrize("again", ["PAGE 1\nPANEL 1\n", "PAGE 1, PANEL 1\n"])
    def test_a_number_that_repeats_on_it_is_the_same_error(self, again: str):
        raised = refusal(f"PAGE 1\nPANEL 1\nPAGE 2\nPANEL 1\n{again}")
        assert raised.rule == "duplicate-panel"
        assert "PANEL 1 appears twice on page 1; the first is on line 5" in str(raised)

    def test_its_count_is_held_to(self):
        (note,) = read("PAGE 1 (two panels), PANEL 1\nPAGE 2, PANEL 2\n").notes
        assert (note.rule, note.line) == ("panel-count", 4)

    def test_a_count_on_a_later_heading_of_the_page_is_held_to(self):
        (note,) = read("PAGE 1, PANEL 1\nPAGE 1 (three panels), PANEL 2\n").notes
        assert (note.rule, note.line) == ("panel-count", 5)
        assert "says three panels, but 2 panels follow it" in note.message

    def test_the_first_count_stated_is_the_one_held_to(self):
        document = read("PAGE 1 (two panels), PANEL 1\nPAGE 1 (three panels), PANEL 2\n")
        assert document.notes == ()

    def test_a_cue_in_it_is_read_with_the_panels_own_cast(self):
        script = "PAGE 1, PANEL 1\nPAGE 1, PANEL 2\n@cast: {Bob: {reference: bob}}\nBob: Hi.\n"
        assert [event.text for event in read(script).panels["2"].script] == ["Hi."]

    @pytest.mark.parametrize(
        "line",
        ["Page three panel layout", "Page three, panel shows Alice.", "Page layout, panel 2"],
    )
    def test_a_sentence_that_names_both_stays_prose(self, line: str):
        assert read(f"PANEL 1\n{line}\n").descriptions == {"1": (line,)}


class TestASpread:
    @pytest.mark.parametrize(
        ("label", "pages"),
        [
            ("TWO-THREE", (2, 3)),
            ("2-3", (2, 3)),
            ("2\u20133", (2, 3)),
            ("2 & 3", (2, 3)),
            ("2/3", (2, 3)),
            ("2, 3", (2, 3)),
            ("2 and 3", (2, 3)),
            ("2 ET 3", (2, 3)),
            ("TWENTY-TWENTY-ONE", (20, 21)),
            ("TWENTY-ONE-TWENTY-TWO", (21, 22)),
            ("SEVENTY-SEVEN AND SEVENTY-EIGHT", (77, 78)),
            ("FIVE-SIX", (5, 6)),
            ("1" + " " * 37 + "-2", (1, 2)),
            ("2-3X", None),
            ("TWENTY-ONE", None),
            ("3-2", None),
            ("2-2", None),
            ("2", None),
            ("BORDERS-LINES", None),
            ("1-" + "9" * 12, None),
            ("1" + " " * 40 + "- 2", None),
        ],
    )
    def test_its_two_numbers_are_told_apart(self, label: str, pages: tuple[int, int] | None):
        assert _spread(label) == pages

    @pytest.mark.parametrize(
        "heading",
        ["PAGES TWO-THREE (double-page spread)", "PLANCHES 2-3", "Pages 2 and 3.", "PAGES 2-3:"],
    )
    def test_it_is_one_page_with_a_note(self, heading: str):
        document = read(f"PAGE ONE\nPANEL 1\n{heading}\nPANEL 1\nPANEL 2\n")
        assert pages(document) == [["1-1"], ["2-3-1", "2-3-2"]]
        (note,) = document.notes
        assert (note.rule, note.line, note.path) == ("spread-as-one-page", 6, ("page", "2-3", 0))
        assert "is laid out as one page for now, named 2-3" in note.message

    @pytest.mark.parametrize("written", ["FIVE-SIX", "2 AND 3 .", " 2-3", "2-3."])
    def test_the_note_says_it_as_written_without_the_full_stop(self, written: str):
        (note,) = read(f"PAGES {written}\nPANEL 1\n").notes
        assert f": PAGES {written.strip(' .')} is a spread," in note.message

    def test_its_count_is_held_to(self):
        document = read("PAGES 2-3 (two panels)\nPANEL 1\n")
        assert [note.rule for note in document.notes] == ["spread-as-one-page", "panel-count"]
        assert "PAGE 2-3 says two panels, but 1 panel follows it" in document.notes[1].message

    def test_page_2_3_reads_as_it_always_did(self):
        document = read("PAGE ONE\nPANEL 1\nPAGE 2-3\nPANEL 1\n")
        assert pages(document) == [["1-1"], ["2-3-1"]]
        assert document.notes == ()


class TestAHeadingThatIsNotRead:
    @pytest.mark.parametrize(
        ("line", "how"),
        [
            ("PANEL 2 Maya climbs.", "as 'PANEL 2. Maya climbs the stairs.'"),
            ("CASE DEUX Maya monte.", "as 'CASE DEUX. Maya climbs the stairs.'"),
            ("VIGNETTE 2 Maya monte.", "as 'VIGNETTE 2. Maya climbs the stairs.'"),
            ("PLANCHE 2-3", "Write 'PLANCHE 2' alone on its line"),
            ("PAGE TWO is the splash.", "Write 'PAGE TWO' alone on its line"),
        ],
    )
    def test_it_is_prose_with_a_note(self, line: str, how: str):
        document = read(f"PANEL 1\nThe stairs.\n{line}\n")
        assert document.descriptions == {"1": ("The stairs.", line)}
        assert document.notes == (
            ScriptNote(
                "looks-like-heading",
                f"line 6: '{line}' opens like a {line.split(maxsplit=1)[0]} heading, but is not "
                f"read as one: it is read as prose. "
                + (f"Put a full stop after the number, {how}" if how.startswith("as") else how),
                6,
                ("panels", "1", "line", 2),
            ),
        )

    @pytest.mark.parametrize(
        "line", ["Panel 2 mirrors it.", "PANEL borders are thick.", "PANELS 2 and 3 match."]
    )
    def test_a_sentence_is_not_noted(self, line: str):
        assert read(f"PANEL 1\n{line}\n").notes == ()


class TestADirectiveThatIsNotRead:
    @pytest.mark.parametrize("line", ["@shot medium_shot", "@shot:", "@shot :", "@page-break: 1"])
    def test_it_is_prose_with_a_note(self, line: str):
        document = read(f"PANEL 1\n{line}\n")
        assert document.descriptions == {"1": (line,)}
        (note,) = document.notes
        assert (note.rule, note.line) == ("looks-like-directive", 5)
        assert note.path == ("panels", "1", "line", 1)
        assert "so the line is read as prose" in note.message

    def test_the_note_says_how_to_write_it(self):
        (note,) = read("PANEL 1\n@shot close_up\n").notes
        assert note.message == (
            "line 5: '@shot' is set like a directive, but has no colon or no value, so the line "
            "is read as prose. Write '@shot: ' and its value on one line"
        )

    @pytest.mark.parametrize(
        ("script", "read_as"),
        [
            ("PANEL 1\nMAYA\n@shot close_up\n", "the text of the label above"),
            ("PANEL 1\nMAYA\nHi.\n@shot close_up\n", "part of the speech above"),
            ("@tiers 1\nPANEL 1\n", "part of the title page"),
            ("PAGE 1\n@tiers 1\nPANEL 1\n", "a note on the page"),
        ],
    )
    def test_the_note_says_what_it_is_read_as(self, script: str, read_as: str):
        (note,) = read(script).notes
        assert f"so the line is read as {read_as}." in note.message

    def test_each_outside_a_panel_has_a_path_of_its_own(self):
        script = "@a\n@b\nPAGE 1\n@tiers 1\n@tiers 2\nPANEL 1\n"
        assert [note.path for note in read(script).notes] == [
            ("outside", "looks-like-directive", 0),
            ("outside", "looks-like-directive", 1),
            ("page", "1", 0, "outside", "looks-like-directive", 0),
            ("page", "1", 0, "outside", "looks-like-directive", 1),
        ]

    @pytest.mark.parametrize(
        "line", ["@x-status: draft", "@shot: close_up", "@ the docks", "@MAYA", "@bob"]
    )
    def test_what_is_no_directive_or_a_good_one_is_not_noted(self, line: str):
        script = f"PANEL 1\n@cast: {{bob: {{reference: bob}}}}\n{line}\n"
        assert read(script).notes == ()


class TestALineNewlyReadAsAHeading:
    """It is held to what every heading is, by the error that `PANEL 2` or `PAGE 2` gives."""

    @pytest.mark.parametrize("heading", ["PANEL 2", "PANEL 2 (wide)", "PANEL TWO (wide)"])
    def test_its_number_may_not_be_another_panels(self, heading: str):
        raised = refusal(f"PANEL 2\nThe lamp.\n{heading}\n")
        assert (raised.rule, raised.line) == ("duplicate-panel", 6)
        assert str(raised) == (
            "line 6: PANEL 2 appears twice; the first is on line 4. Number panels straight "
            "through, or start each page with a PAGE heading"
        )

    @pytest.mark.parametrize(("page", "label"), [("PAGE 2", "2"), ("PAGES 2-3", "2-3")])
    @pytest.mark.parametrize(
        ("line", "says"),
        [
            (
                "MAYA",
                "MAYA speaks between PAGE {} and its first PANEL heading, so the line belongs to "
                "no panel. Is a PANEL heading missing above it?",
            ),
            (
                "SFX: BLAM",
                "'SFX: BLAM' is between PAGE {} and its first PANEL heading, so it belongs to no "
                "panel",
            ),
        ],
    )
    def test_nothing_is_said_between_a_page_and_its_first_panel(
        self, page: str, label: str, line: str, says: str
    ):
        raised = refusal(f"PANEL 1\nThe lamp.\n{page}\n{line}\nHi.\n")
        assert (raised.rule, raised.line) == ("invalid-field", 7)
        assert str(raised) == f"line 7: {says.format(label)}"


class TestShotNames:
    """English names are folded as French ones are: case, hyphens and spaces do not matter."""

    @pytest.mark.parametrize("shot", list(ShotType))
    def test_every_shot_is_read_however_it_is_spelled(self, shot: ShotType):
        spaced = shot.value.replace("_", " ")
        for written in (spaced, spaced.title(), spaced.replace(" ", "-"), shot.value.upper()):
            document = read(f"PANEL 1\n@shot: {written}\n")
            assert document.panels["1"].camera.shot is shot, written

    @pytest.mark.parametrize("angle", list(CameraAngle))
    def test_every_angle_too(self, angle: CameraAngle):
        written = angle.value.replace("_", "-").title()
        assert read(f"PANEL 1\n@angle: {written}\n").panels["1"].camera.angle is angle

    @pytest.mark.parametrize(
        ("written", "instead"),
        [("wide", "long_shot"), ("Cowboy", "cowboy_shot"), ("Medium Full", "medium_full_shot")],
    )
    def test_a_retired_name_says_what_to_write_however_it_is_spelled(
        self, written: str, instead: str
    ):
        raised = refusal(f"PANEL 1\n@shot: {written}\n")
        assert raised.line == 5
        assert f"write '{instead}'" in str(raised) or f"write '@shot: {instead}'" in str(raised)

    @pytest.mark.parametrize("written", ["CU", "closeup", "two shot"])
    def test_another_word_is_refused_as_written(self, written: str):
        assert f"unknown shot '{written}'" in str(refusal(f"PANEL 1\n@shot: {written}\n"))


class TestAScriptWithNoPanel:
    def test_a_numbered_line_is_named(self):
        source = Path("pier.script")
        with pytest.raises(ScriptSyntaxError) as caught:
            parse_script_document(
                f"{FRONT}The pier.\n\n12. Wide shot of the pier.\n13. Closer.\n", source=source
            )
        raised = caught.value
        assert (raised.line, raised.source) == (6, source)
        assert str(raised) == (
            "pier.script: line 6: no PANEL headings found, and a number alone opens no panel; "
            "write it 'PANEL 12.', with its description after it"
        )

    @pytest.mark.parametrize("body", ["The pier.\n", "12.5 metres of pier.\n", "12\n"])
    def test_any_other_has_no_line_to_name(self, body: str):
        raised = refusal(body)
        assert (raised.line, str(raised)) == (None, "no PANEL headings found")


@pytest.mark.parametrize(
    "line",
    [
        pytest.param(Hostile("PANEL 1", " ", "!"), id="a-gap-after-a-panel"),
        pytest.param(Hostile("PANEL 1 (x)", "\t", "!"), id="a-gap-after-its-note"),
        pytest.param(Hostile("PAGE 1 (x)", " ", "!"), id="a-gap-after-a-pages-note"),
        pytest.param(Hostile("PAGE 1", " PANEL"), id="panels-and-panels"),
        pytest.param(Hostile("PAGES ", "1-"), id="a-spread-of-hyphens"),
        pytest.param(Hostile("PANEL A", "- ", "!"), id="hyphens-and-spaces"),
    ],
)
def test_a_hostile_heading_is_read_in_linear_time(line: Hostile):
    """A script is untrusted input."""
    assert_linear(lambda text: parse_script_document(f"{FRONT}PANEL 9\n{text}\n", refused={}), line)
