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
    _Headings,  # pyright: ignore[reportPrivateUsage]
    _Reader,  # pyright: ignore[reportPrivateUsage]
    _spread,  # pyright: ignore[reportPrivateUsage]
    parse_script_document,
)
from scenet.ir import CameraAngle, ShotType
from tests.linear_time import Hostile, assert_linear

GALLERY = Path(__file__).parent.parent / "examples" / "gallery"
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
        [
            "Page three panel layout",
            "Page three, panel shows Alice.",
            "Page layout, panel 2",
            "Page 3, Panel shows",
            "PAGE COVER, PANEL 2",
        ],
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
        assert (note.rule, note.line, note.path) == ("pages-as-one-page", 6, ("page", "2-3", 0))
        assert "is laid out as one page for now, named 2-3" in note.message

    @pytest.mark.parametrize("written", ["FIVE-SIX", "2 AND 3 .", " 2-3", "2-3."])
    def test_the_note_says_it_as_written_without_the_full_stop(self, written: str):
        (note,) = read(f"PAGES {written}\nPANEL 1\n").notes
        assert f": PAGES {written.strip(' .')} is a spread," in note.message

    @pytest.mark.parametrize(
        "written",
        [
            "PAGE 2-3",
            "Page 2\u20133",
            "PAGE TWO-THREE",
            "PLANCHE 2-3",
            "PAGE 2 & 3",
            "PAGE 2 AND 3",
        ],
    )
    def test_page_opens_a_spread_too_and_the_note_says_it_as_written(self, written: str):
        document = read(f"PAGE ONE\nPANEL 1\n{written} (DOUBLE PAGE SPREAD)\nPANEL 1\n")
        assert pages(document) == [["1-1"], ["2-3-1"]]
        (note,) = document.notes
        assert (note.rule, note.line) == ("pages-as-one-page", 6)
        assert note.message == (
            f"line 6: {written} is a spread, which is laid out as one page for now, named 2-3: "
            "its panels share one page's tiers"
        )

    def test_a_spread_of_two_words_each_is_read(self):
        document = read("PAGE ONE\nPANEL 1\nPAGE TWENTY-ONE and TWENTY-TWO\nPANEL 1\n")
        assert pages(document) == [["1-1"], ["21-22-1"]]

    @pytest.mark.parametrize(
        ("line", "opens"), [("PAGE 2-3", True), ("PAGE 2 & 3", False), ("PAGE 2 AND 3", False)]
    )
    def test_one_of_several_words_needs_a_blank_line_after_a_speech(self, line: str, opens: bool):
        close = read(f"PANEL 1\nMAYA: Hi.\n{line}\n\nPANEL 2\n")
        assert bool(close.layout.pages) is opens
        rule = "pages-as-one-page" if opens else "looks-like-heading"
        assert [note.rule for note in close.notes] == [rule]
        assert read(f"PANEL 1\nMAYA: Hi.\n\n{line}\nPANEL 2\n").layout.pages

    @pytest.mark.parametrize("line", ["PAGE 4-9", "PLANCHE 4-9", "Page FOUR\u2013NINE"])
    def test_page_with_a_longer_range_is_one_page_with_a_note(self, line: str):
        document = read(f"PAGE ONE\nPANEL 1\n{line}\nPANEL 1\n")
        assert pages(document) == [["1-1"], ["4-9-1"]]
        (note,) = document.notes
        assert (note.rule, note.line, note.path) == ("pages-as-one-page", 6, ("page", "4-9", 0))
        word = "PLANCHE" if line.startswith("PL") else "PAGE"
        assert note.message == (
            f"line 6: {line} is read as one page, named 4-9. If it means pages 4 to 9, give each "
            f"a heading, as '{word} 4'"
        )

    @pytest.mark.parametrize("label", ["3-2", "1-A", "1/22", "1/2", "1,2"])
    def test_any_other_label_names_its_page_as_it_is_written(self, label: str):
        page, _ = _Headings().read(f"PAGE {label}", 1)
        assert page is not None
        assert (page.label, page.numbers) == (label, None)
        assert read(f"PAGE {label}\nPANEL 1\n").notes == ()

    def test_one_line_opens_its_page_and_its_panel(self):
        document = read("PAGE 2-3, PANEL 1\nPAGE 2-3, PANEL 2\n")
        assert pages(document) == [["1", "2"]]
        assert [note.rule for note in document.notes] == ["pages-as-one-page"]

    def test_its_count_is_held_to(self):
        document = read("PAGES 2-3 (two panels)\nPANEL 1\n")
        assert [note.rule for note in document.notes] == ["pages-as-one-page", "panel-count"]
        assert "PAGE 2-3 says two panels, but 1 panel follows it" in document.notes[1].message

    @pytest.mark.parametrize(
        ("heading", "label", "kept"),
        [
            ("PAGE 2 (at night)\nPANEL 2", "2", ("(at night)",)),
            ("PAGE 2 (at night), PANEL 2", "2", ("(at night)",)),
            ("PAGES 2-3 (at night)\nPANEL 2", "2-3", ("(at night)",)),
            ("PAGES 2-3 ( at night )\nA storm.\nPANEL 2", "2-3", ("(at night)", "A storm.")),
            ("PAGE 2, PANEL 1\nPAGE 2 (at night), PANEL 2", "2", ("(at night)",)),
        ],
    )
    def test_a_note_after_a_pages_number_is_kept_as_a_note_on_it(
        self, heading: str, label: str, kept: tuple[str, ...]
    ):
        assert read(f"{heading}\n").page_notes == {label: kept}

    @pytest.mark.parametrize(
        "heading", ["PAGE 2 (one panel)", "PAGE 2 ()", "PAGES 2-3 (one panel)"]
    )
    def test_a_count_or_nothing_is_no_note(self, heading: str):
        assert read(f"{heading}\nPANEL 2\n").page_notes == {}


class TestAHeadingThatIsNotRead:
    @pytest.mark.parametrize(
        ("line", "how"),
        [
            ("PANEL 2 Maya climbs.", "as 'PANEL 2. Maya climbs the stairs.'"),
            ("CASE DEUX Maya monte.", "as 'CASE 2. Maya climbs the stairs.'"),
            ("VIGNETTE 2 Maya monte.", "as 'VIGNETTE 2. Maya climbs the stairs.'"),
            (
                "PLANCHE 2-3 La mer.",
                "Write 'PLANCHES 2-3' alone on its line, with a blank line above it",
            ),
            ("PAGE TWO is the splash.", "Write 'PAGE 2' alone on its line"),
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


class TestARangeThatIsNoSpread:
    def test_how_long_the_script_is_opens_no_page(self):
        document = read("The Lamp\nPages 1-22\n\nPANEL 1\nThe lamp.\n\nPANEL 2\nThe sea.\n")
        assert document.layout.pages == ()
        assert document.title_page == ("The Lamp", "Pages 1-22")
        (note,) = document.notes
        assert (note.rule, note.line) == ("looks-like-heading", 5)
        assert "is read as part of the title page. Two pages in a row are a spread" in note.message

    def test_in_lower_case_it_is_only_prose(self):
        assert read("The Lamp\npages 1-22\n\nPANEL 1\n").notes == ()

    @pytest.mark.parametrize("line", ["PAGES 4-9", "PLANCHES 4 à 9", "PAGES 3-2", "PAGES 2-2"])
    def test_it_is_prose_with_a_note(self, line: str):
        document = read(f"PAGE 1\nPANEL 1\n\n{line}\n\nPANEL 2\n")
        assert pages(document) == [["1"], ["2"]] or pages(document) == [["1", "2"]]
        assert len(document.layout.pages) == 1
        assert [note.rule for note in document.notes] == ["looks-like-heading"]


BLANK_OR_CAPITAL = "If it is a heading, a blank line above it or a capital makes it one"

#: Headings in lower case: each is one only with nothing but a blank line or a heading above it.
LOWER_CASE = [
    "panel two. It is dark.",
    "panel two",
    "panel 2",
    "panel 2 (wide)",
    "panel twenty one",
    "case 2",
    "page three",
    "page 2-3",
    "pages 4 and 5.",
    "page 3, panel 2",
    "Page 3, panel 2",
]


def opened(document: ScriptDocument) -> int:
    """How many pages and panels a script opens."""
    return len(document.panels) + len(document.layout.pages)


def test_a_panel_with_two_numbers_is_told_to_be_two():
    (note,) = read("PANEL 1\nPANEL 2-3 The sea.\n").notes
    assert note.message.endswith(
        "it is read as prose. Give each panel a heading of its own, its number followed by a full "
        "stop, as 'PANEL 2. Maya climbs the stairs.'"
    )


class TestLowerCase:
    """In lower case a heading's words are also how a sentence goes on, so where they are counts."""

    @pytest.mark.parametrize("line", LOWER_CASE)
    def test_under_text_it_is_text_with_a_note(self, line: str):
        document = read(f"PANEL 1\nThe same as\n{line}\n\nPANEL 9\n")
        assert document.descriptions["1"] == ("The same as", line)
        assert opened(document) == 2
        (note,) = document.notes
        assert (note.rule, note.line) == ("looks-like-heading", 6)
        assert note.message.endswith(f": it is read as prose. {BLANK_OR_CAPITAL}")

    @pytest.mark.parametrize("line", LOWER_CASE)
    def test_in_a_speech_it_is_spoken_with_a_note(self, line: str):
        document = read(f"PANEL 1\nMAYA\nLook at\n{line}\n\nPANEL 9\n")
        assert document.panels["1"].script[0].text == f"Look at {line}"
        assert opened(document) == 2
        (note,) = document.notes
        assert (note.rule, note.line) == ("looks-like-heading", 7)
        assert "a blank line above it" in note.message

    @pytest.mark.parametrize("line", LOWER_CASE)
    @pytest.mark.parametrize(
        "above", ["", "PAGE 1\nPANEL 8\n", "PANEL 1\nMAYA: Hi.\n\n", "PANEL 1\nThe lamp.\n---\n"]
    )
    def test_under_a_blank_line_a_rule_or_a_heading_it_is_one(self, above: str, line: str):
        without = opened(read(f"{above}PANEL 9\n"))
        document = read(f"{above}{line}\n\nPANEL 9\n")
        assert opened(document) > without
        assert "looks-like-heading" not in [note.rule for note in document.notes]

    @pytest.mark.parametrize("line", ["## panel 2", "**panel 2**", "__panel two.__", "## page 2"])
    def test_in_markdown_it_is_one_anywhere(self, line: str):
        for above in ("The lamp.", "MAYA: Hi."):
            document = read(f"PANEL 1\n{above}\n{line}\nPANEL 3\n")
            assert (opened(document), document.notes) == (3, ())

    @pytest.mark.parametrize("above", ["The lamp.\n", "\n", "MAYA: Hi.\n"])
    @pytest.mark.parametrize("line", ["page turn.", "panel closes.", "panel a", "page a."])
    def test_a_word_or_a_letter_is_prose_and_not_noted(self, above: str, line: str):
        document = read(f"PANEL 1\n{above}{line}\n")
        assert (opened(document), document.notes) == (1, ())

    @pytest.mark.parametrize("line", ["Panel two", "Page 3", "PANEL 2", "Panel A", "Page 3.5"])
    @pytest.mark.parametrize("above", ["The lamp.", "MAYA: Hi."])
    def test_with_a_capital_it_is_a_heading_anywhere(self, above: str, line: str):
        document = read(f"PANEL 1\n{above}\n{line}\n\nPANEL 9\n")
        assert (opened(document), document.notes) == (3, ())


class TestARomanNumeral:
    """It is a number, and names its page or its panel as it is written."""

    @pytest.mark.parametrize(
        ("line", "label"),
        [
            ("Page IV", "IV"),
            ("PAGE XII", "XII"),
            ("Page IV (two panels)", "IV"),
            ("Page I", "I"),
            ("Page I.", "I"),
            ("PLANCHE IV", "IV"),
        ],
    )
    @pytest.mark.parametrize("above", ["The lamp.", "MAYA: Hi.", ""])
    def test_it_opens_a_page(self, above: str, line: str, label: str):
        document = read(f"PAGE V\nPANEL 1\n{above}\n{line}\nPANEL 1\nPANEL 2\n")
        assert pages(document) == [["V-1"], [f"{label}-1", f"{label}-2"]]
        assert document.notes == ()

    @pytest.mark.parametrize(
        ("line", "label", "description"),
        [
            ("Panel II", "II", ()),
            ("CASE IV", "IV", ()),
            ("Panel II. The sea.", "II", ("The sea.",)),
            ("Panel I: The sea.", "I", ("The sea.",)),
            ("PANEL XIV - The sea.", "XIV", ("The sea.",)),
        ],
    )
    @pytest.mark.parametrize("above", ["The lamp.", "MAYA: Hi.", ""])
    def test_it_opens_a_panel(
        self, above: str, line: str, label: str, description: tuple[str, ...]
    ):
        document = read(f"PANEL 1\n{above}\n{line}\n")
        assert list(document.panels) == ["1", label]
        assert document.descriptions.get(label, ()) == description
        assert document.notes == ()

    def test_in_the_longer_forms_too(self):
        document = read("Page I, Panel I\nPAGE I, PANEL II (wide)\nPAGE II, PANEL I. The sea.\n")
        assert pages(document) == [["I-I", "I-II"], ["II-I"]]
        assert list(read("PANEL 1\n\npage 1, panel ii\n").panels) == ["1", "ii"]

    @pytest.mark.parametrize(
        "line",
        [
            "Page I tore out",
            "Page I tore out.",
            "Panel I love.",
            "PANEL I love.",
            "Page mix.",
            "Panel IIX",
            "Page IVB",
            "Case mix.",
        ],
    )
    def test_a_sentence_or_no_numeral_stays_prose(self, line: str):
        document = read(f"PANEL 1\nThe lamp.\n{line}\n")
        assert document.descriptions == {"1": ("The lamp.", line)}
        assert document.notes == ()

    @pytest.mark.parametrize("line", ["page iv", "page i.", "panel ii", "panel ii. The sea."])
    def test_in_lower_case_it_needs_a_blank_line_above(self, line: str):
        close = read(f"PANEL 1\nThe lamp.\n{line}\n\nPANEL 9\n")
        assert opened(close) == 2
        (note,) = close.notes
        assert note.message.endswith(BLANK_OR_CAPITAL)
        apart = read(f"PANEL 1\nThe lamp.\n\n{line}\n\nPANEL 9\n")
        assert (opened(apart), apart.notes) == (3, ())

    @pytest.mark.parametrize("line", ["PANEL II Maya climbs.", "PAGES II-III"])
    def test_a_line_that_only_opens_so_is_told_to_use_digits(self, line: str):
        (note,) = read(f"PANEL 1\n{line}\n").notes
        assert (note.rule, note.line) == ("looks-like-heading", 5)
        assert "Write its number in digits, " in note.message


class TestALabelThatIsAWord:
    """`PAGE ALPHA` names a page, and `Page turn.` is a sentence."""

    @pytest.mark.parametrize("line", ["PAGE ALPHA", "PANEL ALPHA", "PANEL Alpha.", "PAGE turn"])
    def test_in_capitals_it_is_a_heading_anywhere(self, line: str):
        document = read(f"PANEL 1\nThe lamp.\n{line}\nPANEL 3\n")
        assert (opened(document), document.notes) == (3, ())

    @pytest.mark.parametrize(
        "line", ["Page turn.", "Panel borders.", "Page Alpha", "Page vingt-deux"]
    )
    def test_otherwise_it_is_prose_noted_where_a_heading_stands(self, line: str):
        close = read(f"PANEL 1\nThe lamp.\n{line}\n")
        assert (close.descriptions, close.notes) == ({"1": ("The lamp.", line)}, ())
        word = line.split(maxsplit=1)[0].upper()
        for above, written in (("\n", line), ("The lamp.\n", f"## {line}")):
            document = read(f"PANEL 1\n{above}{written}\n")
            assert opened(document) == 1
            (note,) = document.notes
            assert (note.rule, note.line) == ("looks-like-heading", 6)
            assert note.message.endswith(f"If it is a heading, write '{word}' in capitals")

    def test_in_lower_case_markdown_does_not_note_it(self):
        assert read("PANEL 1\n\n**page turn.**\n").notes == ()


class TestASentenceThatWraps:
    """The longer forms are also how a sentence goes on, on a line of its own."""

    @pytest.mark.parametrize(
        "text",
        [
            "The newspaper lies open at\npages 4 and 5.",
            "Le journal est ouvert aux\npages 4 et 5.",
            "Same framing as\npage 1, panel 1.",
            "Same lamp as in\npage 1, panel 7.",
            "Same lamp as in\nPage 1, panel 7.",
            "It is the same as\npanel twenty one.",
            "It mirrors\npanel 7 (the wide one).",
            "The same as\npanel twenty-one: a lamp.",
            "It has\nPage three Panel layout",
            "It has\nPage borders, Panel 2.",
        ],
    )
    def test_it_stays_the_panels_description(self, text: str):
        document = read(f"PAGE 1\nPANEL 1\n\nPAGE 2\nPANEL 2\n{text}\n\nMAYA\nRead this.\n")
        assert list(document.panels) == ["1", "2"]
        assert document.descriptions["2"] == tuple(text.split("\n"))
        noted = text.split("\n")[1] not in {"Page three Panel layout", "Page borders, Panel 2."}
        assert [note.message.partition(". ")[2] for note in document.notes] == [
            BLANK_OR_CAPITAL
        ] * (noted)

    @pytest.mark.parametrize(
        "cue", ["MAYA\n", "MAYA: Look:\n", "1. MAYA (whisper):\n", "CAPTION:\n"]
    )
    @pytest.mark.parametrize(
        "line",
        [
            "Case six (the empty one).",
            "PANEL 6 (the empty one).",
            "Panel twenty one.",
            "Panel twenty-one. The lamp.",
            "Pages 4 and 5.",
            "Page 1, Panel 7: same lamp.",
            "pages 4 and 5.",
            "case six (the empty one).",
        ],
    )
    def test_words_in_a_speech_stay_in_it(self, cue: str, line: str):
        document = read(f"PANEL 1\n{cue}{line}\n\nPANEL 2\n")
        assert list(document.panels) == ["1", "2"]
        (event,) = document.panels["1"].script
        assert event.text.endswith(line)
        (note,) = document.notes
        assert note.rule == "looks-like-heading"
        assert note.message.endswith("If it is a heading, a blank line above it makes it one")

    @pytest.mark.parametrize("above", ["SFX: BLAM", "The lamp.", "MAYA: Hi.\n", "MAYA: Hi.\n---"])
    def test_a_heading_after_a_speech_is_one(self, above: str):
        assert list(read(f"PANEL 1\n{above}\nPANEL 2 (wide)\n").panels) == ["1", "2"]

    @pytest.mark.parametrize("speech", ["MAYA: Hi.", "MAYA\nHi.", "MAYA"])
    def test_a_heading_of_a_word_and_a_number_ends_a_speech(self, speech: str):
        assert list(read(f"PANEL 1\n{speech}\nPANEL 2\n").panels) == ["1", "2"]
        assert list(read(f"PANEL 1\n{speech}\nPanel 2. The sea.\n").panels) == ["1", "2"]

    def test_a_blank_line_above_it_makes_the_longer_one_a_panel(self):
        close = read("PANEL 1\nMAYA: Hi.\nPANEL 2 (wide)\n")
        assert (list(close.panels), [note.line for note in close.notes]) == (["1"], [6])
        apart = read("PANEL 1\nMAYA: Hi.\n\nPANEL 2 (wide)\n")
        assert (list(apart.panels), apart.notes) == (["1", "2"], ())

    def test_a_name_on_the_page_opens_no_speech(self):
        document = read("PAGE 1\nTHE COAST\nPAGE 1, PANEL 1\n")
        assert pages(document) == [["1"]]

    def test_the_casts_are_those_of_the_panels_that_are_opened(self):
        document = read(
            "PANEL 1\n@cast: {bob: {reference: bob}}\nMAYA\nCase six (the empty one).\n\n"
            "PANEL 2\n@cast: {zoe: {reference: alice}}\nzoe: Hi.\n"
        )
        (event,) = document.panels["2"].script
        assert (event.model_dump()["by"], event.text) == ("zoe", "Hi.")

    def test_no_gallery_script_wrapped_anywhere_opens_a_heading(self):
        """Each word of its prose and its speech may be the first on a line."""
        opened: list[tuple[str, str]] = []
        for script in sorted(GALLERY.glob("*.script")):
            document = parse_script_document(script.read_text(encoding="utf-8"))
            texts = [line for lines in document.descriptions.values() for line in lines]
            texts += [event.text for panel in document.panels.values() for event in panel.script]
            for text in texts:
                if _Headings().unread(text) is not None:
                    continue  # `PANEL 3 Closer.`, noted: its number alone on a line is a heading
                words = text.split()
                for at in range(1, len(words)):
                    headings = _Headings()
                    lines = ["PANEL 1", " ".join(words[:at]), " ".join(words[at:])]
                    found = [headings.read(line, 1) != (None, None) for line in lines]
                    if found != [True, False, False]:
                        opened.append((script.name, "\n".join(lines[1:])))
        assert opened == []


#: A line that is no heading, the one its note says to write, and the panel or page that opens.
ADVICE = [
    ("PANEL 2 Maya climbs.", "PANEL 2. Maya climbs the stairs.", "2"),
    ("PANEL #2 Maya climbs.", "PANEL 2. Maya climbs the stairs.", "2"),
    ("PANEL 2, Maya climbs.", "PANEL 2. Maya climbs the stairs.", "2"),
    ("PANEL 1A Maya climbs.", "PANEL 1A. Maya climbs the stairs.", "1A"),
    ("PANEL TWENTY ONE Maya climbs.", "PANEL 21. Maya climbs the stairs.", "21"),
    ("PANEL TWENTY-ONE Maya climbs.", "PANEL 21. Maya climbs the stairs.", "21"),
    ("CASE DEUX Maya monte.", "CASE 2. Maya climbs the stairs.", "2"),
    ("VIGNETTE 2 Maya monte.", "VIGNETTE 2. Maya climbs the stairs.", "2"),
    ("CASE VINGT-DEUX", None, None),
    ("CASE VINGT DEUX Maya monte.", None, None),
    ("PANEL 2nd Maya climbs.", "PANEL 2. Maya climbs the stairs.", "2"),
    ("PANEL 2-3 The sea.", "PANEL 2. Maya climbs the stairs.", "2"),
    ("PANEL 2-3. The sea.", "PANEL 2. Maya climbs the stairs.", "2"),
    ("CASE 02-3 La mer.", "CASE 2. Maya climbs the stairs.", "2"),
    ("PAGE 2 Maya climbs.", "PAGE 2", "2"),
    ("PAGES 2", "PAGE 2", "2"),
    ("PLANCHES DEUX", "PLANCHE 2", "2"),
    ("PLANCHE 2-3 La mer.", "PLANCHES 2-3", "2-3"),
    ("PLANCHE DEUX ET TROIS, la mer.", "PLANCHES 2-3", "2-3"),
    ("PAGES 2-3 The coast.", "PAGES 2-3", "2-3"),
    ("PAGES TWENTY-ONE AND TWENTY-TWO The coast.", "PAGES 21-22", "21-22"),
    ("PAGES 4-9", "PAGE 4", "4"),
    ("PLANCHES 4 à 9", "PLANCHE 4", "4"),
    ("PAGES 4-9 The coast.", "PAGE 4", "4"),
    ("PAGES 2-3-4", "PAGE 2", "2"),
    ("PAGES 3-2", "PAGE 3", "3"),
    ("PLANCHES 3-2", "PLANCHE 3", "3"),
    ("PLANCHE VINGT-DEUX", None, None),
    ("PAGES 2-2", "PAGE 2", "2"),
    ("PLANCHE 2-2", "PLANCHE 2", "2"),
    ("PAGES 1-999999999999", "PAGE 1", "1"),
    ("PLANCHE 1-999999999999", "PLANCHE 1", "1"),
    ("PLANCHE 2-", "PLANCHE 2", "2"),
]


@pytest.mark.parametrize("before", ["", "MAYA\nHi.\n"], ids=["in prose", "in a speech"])
@pytest.mark.parametrize(("line", "written", "label"), ADVICE)
def test_what_a_note_says_to_write_is_read_as_the_line_meant(
    before: str, line: str, written: str | None, label: str | None
):
    (note,) = read(f"PANEL 9\n{before}{line}\n").notes
    assert note.rule == "looks-like-heading"
    if written is None:
        paged = not line.startswith(("PANEL", "CASE"))
        how = "alone on its line" if paged else "with a full stop after it"
        assert note.message.endswith(f". Write its number in digits, {how}")
        return
    assert note.message.partition("read as")[2].count(f"'{written}'") == 1
    gap = "\n" if "with a blank line above it" in note.message else ""
    paged = written.startswith("P") and not written.startswith("PANEL")
    follow = "PANEL 1\n" if paged else ""
    document = read(f"PAGE 1\nPANEL 9\n{before}{gap}{written}\n{follow}")
    if paged:
        assert pages(document) == [["9"], ["1"]]
        assert document.layout.pages
        assert {*document.page_notes} <= {"1", label}
        return
    assert list(document.panels) == ["9", label]


class TestADirectiveThatIsNotRead:
    @pytest.mark.parametrize(
        "line", ["@shot medium_shot", "@shot:", "@shot :", "@SHOT:", "@over 1"]
    )
    def test_it_is_prose_with_a_note(self, line: str):
        document = read(f"PANEL 1\n{line}\n")
        assert document.descriptions == {"1": (line,)}
        (note,) = document.notes
        assert (note.rule, note.line) == ("looks-like-directive", 5)
        assert note.path == ("panels", "1", "line", 1)
        assert "so the line is read as prose" in note.message

    @pytest.mark.parametrize("line", ["@SHOT close_up", "@Shot close_up"])
    def test_its_case_does_not_matter(self, line: str):
        (note,) = read(f"PANEL 1\n{line}\n").notes
        assert f"'{line.split(maxsplit=1)[0]}' is set like a directive" in note.message
        assert note.message.endswith("Write '@shot: ' and its value on one line")

    def test_somebodys_name_is_not_one(self):
        document = read("The Lamp\n@claire_draws\n@aubert\n\nPANEL 1\n@claire_draws this one\n")
        assert document.title_page == ("The Lamp", "@claire_draws", "@aubert")
        assert document.notes == ()

    def test_nor_is_a_cast_members_whatever_its_case(self):
        script = "PANEL 1\n@cast: {Angle: {reference: bob}}\n@angle look at this\n"
        assert read(script).notes == ()

    def test_a_name_is_one_in_the_panel_that_casts_it(self):
        cast = "@cast: {Shot: {reference: bob}}\n"
        document = read(f"PANEL 1\n@shot x\n\nPANEL 2\n{cast}@shot x\n\nPANEL 3\n@shot x\n")
        assert [note.line for note in document.notes] == [5, 12]

    def test_the_cast_is_lowered_once_a_panel_however_many_lines_ask(self):
        lowered: list[str] = []

        class Name(str):
            __slots__ = ()

            def lower(self) -> str:
                lowered.append(self)
                return super().lower()

        reader = _Reader(
            None,
            frozenset({Name("MAYA"), Name("THEO")}),
            [frozenset({Name("ZED")}), frozenset({Name("Shot")})],
        )
        ask = "@shot close_up\n" * 50
        reader.read(f"{ask}PANEL 1\n{ask}PANEL 2\n{ask}", 0)
        assert sorted(lowered) == ["MAYA", "Shot", "THEO", "ZED"]
        assert len(reader.notes.made) == 100

    @pytest.mark.parametrize(
        ("script", "where"),
        [
            ("@shot close_up\nPANEL 1\n", ", under the PANEL heading it is for"),
            ("@tiers 1\nPANEL 1\n", ", right after a PAGE heading"),
            ("PANEL 1\n@tiers 1\n", ", right after a PAGE heading"),
            ("PAGE 1\n@tiers 1\nPANEL 1\n", ""),
        ],
    )
    def test_the_note_says_where_it_goes(self, script: str, where: str):
        (note,) = read(script).notes
        assert note.message.endswith(f"and its value on one line{where}")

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
        script = "@shot x\n@Cast\nPAGE 1\n@tiers 1\n@tiers 2\nPANEL 1\n"
        assert [note.path for note in read(script).notes] == [
            ("outside", "looks-like-directive", 0),
            ("outside", "looks-like-directive", 1),
            ("page", "1", 0, "outside", "looks-like-directive", 0),
            ("page", "1", 0, "outside", "looks-like-directive", 1),
        ]

    @pytest.mark.parametrize(
        "line",
        [
            "@x-status: draft",
            "@shot: close_up",
            "@ the docks",
            "@MAYA",
            "@bob",
            "@theo look",
            "@shot-list",
        ],
    )
    def test_what_is_no_directive_or_a_good_one_is_not_noted(self, line: str):
        script = f"PANEL 1\n@cast: {{bob: {{reference: bob}}}}\n{line}\n"
        assert "looks-like-directive" not in {note.rule for note in read(script).notes}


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

    def test_a_speaker_under_it_must_be_cast(self):
        raised = refusal("PANEL 1 (wide)\nZED\nHi.\n\nPANEL 2\n")
        assert (raised.rule, raised.line) == ("unknown-actor", 5)
        assert "is spoken by unknown actor 'ZED'" in str(raised)

    def test_numbers_that_repeat_need_a_page_above_the_first(self):
        raised = refusal("PANEL 1\n\nPAGE 2, PANEL 1\n")
        assert (raised.rule, raised.line) == ("duplicate-panel", 4)
        assert "PANEL 1 comes before any PAGE heading" in str(raised)
        assert list(read("PAGE 1\nPANEL 1\n\nPAGE 2, PANEL 1\n").panels) == ["1-1", "2-1"]

    def test_the_tiers_of_its_page_count_it(self):
        raised = refusal("PAGE 1\n@tiers: [1, 1]\nPANEL 1\n\nPANEL 2\n\nPANEL 3 (wide)\n")
        assert (raised.rule, raised.line) == ("page-layout", 5)
        assert "'@tiers' places 2 panels, but PAGE 1 has 3" in str(raised)

    def test_the_tiers_of_a_page_are_above_it(self):
        raised = refusal("PAGE 1\nPANEL 1 (wide)\n@tiers: [1]\nPANEL 2\n")
        assert (raised.rule, raised.line) == ("page-layout", 6)
        assert "belongs right after a PAGE heading, before its first panel" in str(raised)


class TestANumberUsedTwiceBecauseOfAPageThatIsNotOpened:
    """The error says which line opens no page, since its note is not reached."""

    @pytest.mark.parametrize("line", ["PAGES 4-9", "PLANCHES 4-9", "PAGE 2 The sea."])
    def test_on_one_page(self, line: str):
        raised = refusal(f"PAGE 1\nPANEL 1\n\n{line}\n\nPAGES 5-9\n\nPANEL 1\n")
        assert (raised.rule, raised.line) == ("duplicate-panel", 11)
        assert str(raised).endswith(
            f"or start each page with a PAGE heading; line 7, '{line}', opens no page"
        )

    def test_before_any_page(self):
        raised = refusal("PAGES 4-9\n\nPANEL 1\n\nPAGE 2\nPANEL 1\n")
        assert str(raised).endswith(
            "PANEL 1 comes before any PAGE heading; line 4, 'PAGES 4-9', opens no page"
        )

    @pytest.mark.parametrize(
        "script",
        [
            "Pages 1-22\n\nPANEL 1\n\nPANEL 1\n",
            "PANEL 1\nPANEL 6 Maya climbs.\n\nPANEL 1\n",
        ],
    )
    def test_a_line_elsewhere_or_of_a_panel_is_not_named(self, script: str):
        assert str(refusal(script)).endswith("or start each page with a PAGE heading")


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

    @pytest.mark.parametrize(
        ("line", "advice"),
        [
            (
                "PANEL 1 Maya climbs.",
                "Put a full stop after the number, as 'PANEL 1. Maya climbs the stairs.'",
            ),
            ("Panel discussion", "If it is a heading, write 'PANEL' in capitals"),
        ],
    )
    def test_a_line_that_opens_like_a_heading_is_named(self, line: str, advice: str):
        body = f"Pages 1-22\n\n{line}\n\n1. Wide.\n\nPANEL 2 Theo waits.\n"
        source = Path("pier.script")
        with pytest.raises(ScriptSyntaxError) as caught:
            parse_script_document(FRONT + body, source=source)
        raised = caught.value
        assert (raised.line, raised.source) == (6, source)
        assert str(raised) == (
            f"pier.script: line 6: no PANEL headings found; '{line}' opens like one, but is "
            f"not read as one. {advice}"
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
