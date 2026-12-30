"""What a comic script's notes say in full, where each points, and the edges of the rules (#358).

`tests/test_script_cues.py` says what each kind of line is. This holds the words of the notes,
their lines and their paths, and the cases one step away from those.
"""

from pathlib import Path

import pytest

from scenet.errors import ScriptSyntaxError
from scenet.frontends.script_front import (
    PanelLines,
    ScriptDocument,
    parse_script_document,
)
from scenet.ir import CaptionEvent, SayEvent, SfxEvent, SfxSize, Side

FRONT = "---\ncast: {MAYA: {reference: alice}, THEO: {reference: bob}}\n---\n"
FOR_THE_ARTIST = (
    "is not a word Scenet letters by, so it is left to the artist, and nothing is lettered or "
    "drawn for it"
)
A_PAUSE = (
    "is a pause, which is never lettered. To show it, end the speech there and give what follows "
    "a cue of its own"
)


def read(body: str, front: str = FRONT) -> ScriptDocument:
    """A script whose PANEL heading is on line 4, under `front`."""
    return parse_script_document(front + body)


def told(body: str, front: str = FRONT) -> list[str]:
    """What each note says, its line first."""
    return [note.message for note in read(body, front).notes]


def texts(document: ScriptDocument, panel: str = "1") -> list[str]:
    return [event.text for event in document.panels[panel].script]


def refusal(body: str, front: str = FRONT, source: Path | None = None) -> ScriptSyntaxError:
    with pytest.raises(ScriptSyntaxError) as raised:
        parse_script_document(front + body, source=source)
    return raised.value


class TestWhatANoteSays:
    """The whole of it: a writer reads the words, not the rule."""

    @pytest.mark.parametrize(
        ("body", "message"),
        [
            pytest.param(
                "MAYA & THEO\nHi.",
                "line 5: 'MAYA & THEO' is a cue for several speakers, and a balloon has one, so it "
                "is read as prose. Give each a cue and a line of their own",
                id="several-speakers",
            ),
            pytest.param(
                "ZED [whisper]\nHi.",
                "line 5: 'ZED [whisper]' is set nearly as a cue is, so it is read as prose. If "
                "somebody speaks, write the cue as 'ZED (whisper)'",
                id="square-brackets",
            ),
            pytest.param(
                "D\u2019ARCY\nHi.",
                "line 5: 'D\u2019ARCY' is set nearly as a cue is, so it is read as prose. If "
                "somebody speaks, write the cue as 'D'ARCY'",
                id="a-typographic-apostrophe",
            ),
            pytest.param(
                "MAYA\nTHEO\nHi.",
                "line 6: 'THEO' is under the cue for MAYA, so it is what MAYA says, with the lines "
                "under it. If THEO speaks, put a blank line above their cue",
                id="a-cue-under-a-cue",
            ),
            pytest.param(
                "CAPTION:\nMAYA\nis here.",
                "line 6: 'MAYA' is under a label with no text of its own, so it is the label's "
                "text. If MAYA speaks, write that text above their cue",
                id="a-cue-under-a-caption",
            ),
            pytest.param(
                "MAYA\nHi.\n\nShe leaves.",
                "line 8: a blank line ended the speech above, so this line is read as prose, and "
                "so is any other in this panel after a speech and a blank line. If it is said, "
                "take the blank line out",
                id="prose-after-a-speech",
            ),
            pytest.param(
                "MAYA\nHi.\n(whispering)\nCome closer.",
                "line 7: '(whispering)' is written inside a speech, whose balloon is of one kind. "
                "Write it on the cue's line, or give what follows a cue of its own",
                id="a-delivery-inside-a-speech",
            ),
            pytest.param(
                "MAYA\n(beat) Come closer.", f"line 6: '(beat)' {A_PAUSE}", id="a-pause-that-opens"
            ),
            pytest.param(
                "NARRATION (sadly): Later.", f"line 5: '(sadly)' {FOR_THE_ARTIST}", id="narration"
            ),
            pytest.param(
                "Junior: Die, you rat!",
                "line 5: nothing is lettered in this panel, and 'Junior: Die, you rat!' is set "
                "like somebody's line. If it is, cast them in the front matter and write their "
                "name in capitals above the line; if the panel is silent, write 'NO COPY' in it",
                id="a-panel-that-letters-nothing",
            ),
        ],
    )
    def test_it_is_said_in_full(self, body: str, message: str):
        assert told(f"PANEL 1\n{body}\n") == [message]

    def test_a_label_outside_the_panels_is_quoted(self):
        (message,) = told("NARRATION: Later.\nPANEL 1\nMAYA\nHi.\n")
        assert message.startswith("line 4: 'NARRATION: Later.' is set like a caption or a sound")

    def test_an_unknown_caption_kind_names_the_known_ones_and_who_speaks(self):
        message = str(refusal("PANEL 1\nCAPTION (maya): Later.\n"))
        assert "known kinds are " in message
        assert message.endswith("voice over. A caption MAYA speaks is written 'CAP/MAYA:'")

    def test_front_matter_yaml_cannot_read_at_all_has_no_line(self):
        message = str(refusal("PANEL 1\n", "---\nmeta: {a: \x01}\n---\n"))
        assert message.startswith("invalid front matter: ")


class TestWhoANoteNames:
    """Of two names that differ by their case, always the same one."""

    @pytest.mark.parametrize("cast", ["Ann: {}, ANN: {}", "ANN: {}, Ann: {}"])
    def test_both_in_the_front_matter(self, cast: str):
        front = f"---\ncast: {{{cast.replace('{}', '{reference: alice}')}}}\n---\n"
        (message,) = told("PANEL 1\nann: Hi.\n", front)
        assert "names ANN, but" in message

    def test_one_in_the_panel(self):
        (message,) = told("PANEL 1\n@cast: {Maya: {reference: bob}}\nmaya: Hi.\n")
        assert "names MAYA, but" in message


class TestANameAloneWithNothingUnderIt:
    """With a mark only a cue has, it is noted whatever follows; without one it may be prose."""

    @pytest.mark.parametrize("line", ["@Maya", "Maya:", "@ZED", "ZED ^", "1. ZED: Hi."])
    def test_it_is_noted(self, line: str):
        assert len(told(f"PANEL 1\nThe pier.\n{line}\n\nCAPTION: Later.\n")) == 1

    @pytest.mark.parametrize("line", ["Maya", "ZED [whisper]", "1. ZED"])
    def test_it_is_prose(self, line: str):
        assert told(f"PANEL 1\nThe pier.\n{line}\n\nCAPTION: Later.\n") == []

    def test_a_cue_with_its_colon_under_a_cue(self):
        assert len(told("PANEL 1\nMAYA\nTHEO:\n")) == 1
        assert told("PANEL 1\nMAYA\nTHEO\n") == []

    def test_a_name_with_a_long_parenthetical(self):
        line = "Maya (whispering, to herself, on the dark stairs)"
        (message,) = told(f"PANEL 1\n{line}\nCome closer.\n\nCAPTION: Later.\n")
        assert "names MAYA, but" in message


class TestWhereANotePoints:
    """At its own line, at a path no other note of its panel has."""

    def test_three_of_a_rule_on_one_line(self):
        found = read("PANEL 1\nMAYA (sigh, wink, nod)\nHi.\n").notes
        assert [note.path for note in found] == [
            ("panels", "1", "line", 1),
            ("panels", "1", "line", 1, 1),
            ("panels", "1", "line", 1, 2),
        ]

    def test_the_same_line_of_two_panels(self):
        found = read("PANEL 1\nMAYA (sigh)\nHi.\n\nPANEL 2\nMAYA (sigh)\nHo.\n").notes
        assert [note.path for note in found] == [
            ("panels", "1", "line", 1),
            ("panels", "2", "line", 1),
        ]

    @pytest.mark.parametrize(
        ("body", "line"),
        [
            pytest.param("NARRATION: *Later* on.", 5, id="on-a-label"),
            pytest.param("MAYA\n(*really* tired)", 6, id="in-what-was-held"),
        ],
    )
    def test_words_between_stars(self, body: str, line: int):
        assert [note.line for note in read(f"PANEL 1\n{body}\n").notes] == [line]

    def test_a_sound_from_somebody_the_panel_does_not_draw(self):
        body = "PANEL 1\nMAYA\nHi.\n\nFX (MAYA): TAP\nFX (THEO): BLAM\n"
        document = read(f"{body}\nTHEO (OP)\nHo.\n")
        (found,) = document.notes
        assert (found.rule, found.line) == ("unread-parenthetical", 9)
        assert found.path == ("panels", "1", "script", 2, "sfx", "from")
        sounds = [event for event in document.panels["1"].script if isinstance(event, SfxEvent)]
        assert [(sound.source, sound.text) for sound in sounds] == [("MAYA", "TAP"), (None, "BLAM")]

    def test_a_line_past_the_last_event_is_the_headings(self):
        lines = PanelLines(heading=4, events=(6,))
        assert [lines.line_of(("script", index)) for index in (0, 1)] == [6, 4]

    def test_a_refusal_names_its_file(self):
        body = "PANEL 1\nTHEO (OP)\nHi.\n\nSFX (THEO): BLAM\n"
        assert refusal(body, source=Path("one.script")).source == Path("one.script")


class TestALongCue:
    """One made long by its parentheticals: a cue where its name is cast."""

    def test_its_name_is_what_stands_before_the_first(self):
        document = read("PANEL 1\nMAYA (whispering) (to herself on the dark stairs)\nHi.\n")
        (said,) = document.panels["1"].script
        assert isinstance(said, SayEvent)
        assert (said.by, said.kind.value, said.text) == ("MAYA", "whisper", "Hi.")
        assert document.descriptions["1"] == ()

    def test_a_sentence_that_goes_on_is_prose(self):
        line = "MAYA (tired) climbs the stairs to the lamp room."
        document = read(f"PANEL 1\n{line}\n\nMAYA\nHi.\n")
        assert document.descriptions["1"] == (line,)

    def test_one_of_forty_characters_is_a_cue_as_ever(self):
        cue = "MAYA (whisper, shout, on the dark stair)"
        assert len(cue) == 40
        assert "cannot be both whisper and shout" in str(refusal(f"PANEL 1\n{cue}\nHi.\n"))

    def test_what_is_under_it_is_no_heading(self):
        body = (
            "PANEL 1\nMAYA (whispering, to herself, on the dark stairs)\nCase six (the empty one)."
        )
        assert texts(read(f"{body}\n")) == ["Case six (the empty one)."]


class TestAHeadingAfterALine:
    """What stands above a line says whether it is a heading."""

    @pytest.mark.parametrize(
        "above",
        [
            pytest.param("A lamp burns in the far corner (old, cracked, and dark).", id="prose"),
            pytest.param("Panel shows the pier.", id="a-sentence"),
        ],
    )
    def test_a_note_after_a_panels_number_opens_it_under_prose(self, above: str):
        assert list(read(f"PANEL 1\n{above}\nPANEL 2 (wide)\n").panels) == ["1", "2"]

    @pytest.mark.parametrize("label", ["Narration:", "1. Caption"])
    def test_under_a_label_it_is_the_labels_text(self, label: str):
        document = read(f"PANEL 1\n{label}\nPanel 2 (wide)\n")
        assert list(document.panels) == ["1"]
        assert texts(document) == ["Panel 2 (wide)"]

    def test_a_page_and_a_panel_with_capitals_open_under_prose(self):
        document = read("PANEL 7\nThe pier.\nPage 1, Panel 2\n")
        assert (list(document.panels), len(document.layout.pages)) == (["7", "2"], 1)

    def test_a_page_in_lower_case_roman_opens_with_its_panel(self):
        document = read("page iv, panel 2\nMAYA\nHi.\n")
        assert list(document.panels) == ["2"]
        assert len(document.layout.pages) == 1

    def test_a_panel_named_by_a_word_does_not_share_a_line_with_its_page(self):
        document = read("PAGE 1, PANEL ALPHA\nPANEL 1\nMAYA\nHi.\n")
        assert list(document.panels) == ["1"]
        assert [note.rule for note in document.notes] == ["looks-like-heading"]

    def test_the_first_line_may_be_the_page_that_is_missing(self):
        body = "PAGE 1 The coast.\nPANEL 1\nA pier.\nPAGE 2\nPANEL 1\nA boat.\n"
        message = str(refusal(body, front=""))
        assert message.endswith("; line 1, 'PAGE 1 The coast.', opens no page")


class TestWhatACueIsGiven:
    """Words on the cue's line, under it, and at the head of what is said."""

    def test_a_word_left_out_does_not_hide_the_next(self):
        document = read("PANEL 1\nMAYA (whisper)\n(shouting, small)\nHi.\n")
        (said,) = document.panels["1"].script
        assert isinstance(said, SayEvent)
        assert (said.kind.value, said.size.value) == ("whisper", "small")
        assert [note.line for note in document.notes] == [6]

    @pytest.mark.parametrize("cue", ["(OP, left)", "(left, OP)", "(OP) (left, left)"])
    def test_a_side_beside_an_off_panel_mark(self, cue: str):
        document = read(f"PANEL 1\nMAYA {cue}\nHi.\n")
        (said,) = document.panels["1"].script
        assert isinstance(said, SayEvent)
        assert said.off_panel is Side.LEFT
        assert document.notes == ()

    def test_a_second_side_is_noted(self):
        document = read("PANEL 1\nMAYA (OP, right, left)\nHi.\n")
        (said,) = document.panels["1"].script
        assert isinstance(said, SayEvent)
        assert said.off_panel is Side.RIGHT
        assert [note.message for note in document.notes] == [f"line 5: '(left)' {FOR_THE_ARTIST}"]

    def test_a_mark_said_again_under_the_cue_excuses_nothing(self):
        body = "PANEL 1\n@cast: {MAYA: {reference: alice}}\nMAYA (OP)\n(off)\nHi.\n"
        assert refusal(body).rule == "off-panel-speaker"

    def test_a_semicolon_parts_a_pause_from_a_note(self):
        assert told("PANEL 1\nMAYA (beat; sigh)\nHi.\n") == [
            f"line 5: '(beat)' {A_PAUSE}",
            f"line 5: '(sigh)' {FOR_THE_ARTIST}",
        ]

    @pytest.mark.parametrize("opening", ["(whispering)", "(beat)"])
    def test_a_cue_whose_line_is_a_delivery_gives_way_to_the_next(self, opening: str):
        document = read(f"PANEL 1\nMAYA: {opening}\nTHEO\nHi.\n")
        (said,) = document.panels["1"].script
        assert isinstance(said, SayEvent)
        assert (said.by, said.text) == ("THEO", "Hi.")

    def test_a_pause_between_two_words_leaves_a_space(self):
        assert texts(read("PANEL 1\nMAYA\nCome.(beat)I know.\n")) == ["Come. I know."]


class TestTheRestOfTheEdges:
    def test_two_blank_lines_end_a_speech_as_one_does(self):
        assert len(told("PANEL 1\nMAYA\nHi.\n\n\nShe leaves.\n")) == 1

    @pytest.mark.parametrize("mark", ["(NO COPY).", "(NO COPY.)", "NO COPY.", "(silent)"])
    def test_a_silent_mark_with_its_full_stop(self, mark: str):
        assert told(f"PANEL 1\nOld Zed\nCome.\n{mark}\n") == []

    def test_a_numbered_narration_is_a_caption(self):
        (caption,) = read("PANEL 1\n1. NARRATION: Later.\n").panels["1"].script
        assert isinstance(caption, CaptionEvent)
        assert caption.text == "Later."

    def test_a_size_in_capitals(self):
        (sound,) = read("PANEL 1\nFX (LARGE): BOOM\n").panels["1"].script
        assert isinstance(sound, SfxEvent)
        assert sound.size is SfxSize.LARGE

    def test_stars_round_a_whole_balloon_do_not_hide_the_next(self):
        document = read("PANEL 1\nMAYA\n*sigh*\n\nMAYA\nI *know* it.\n")
        assert [(note.rule, note.line) for note in document.notes] == [("looks-like-emphasis", 9)]

    @pytest.mark.parametrize("name", ["Junior", "Old Man Zed"])
    def test_a_name_over_two_lines_in_a_panel_that_letters_nothing(self, name: str):
        (message,) = told(f"PANEL 1\n{name}\nCome closer, all of you.\nNow, or never at all.\n")
        assert message.startswith(f"line 5: nothing is lettered in this panel, and '{name}' ")

    def test_a_number_of_ten_digits_is_more_than_a_page_holds(self):
        message = str(refusal("PAGE 1\n@tiers: 1234567890\nPANEL 1\n"))
        assert "places more panels than a page can hold" in message

    def test_a_cast_member_of_the_same_name_in_another_case_is_not_drawn(self):
        front = "---\ncast: {MAYA: {reference: alice}, maya: {reference: bob}}\n---\n"
        assert set(read("PANEL 1\nMAYA\nHi.\n", front).panels["1"].cast) == {"MAYA"}
