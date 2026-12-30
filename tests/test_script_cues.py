"""A comic script's cues, deliveries and labels lose nothing in silence (#358).

A name in another case, a parenthetical on a line of its own and `NARRATION:` were prose, or
lettered as speech, with no word of it. Each is read now, or named by a note at its line.
`tests/script_corpus/` says what each line is; this says the rest.
"""

import contextlib

import pytest

from scenet.diagnostics import diagnose_script
from scenet.errors import ScriptSyntaxError
from scenet.frontends.script_front import (
    ScriptDocument,
    parse_script_document,
)
from scenet.ir import CaptionEvent, SayEvent, SfxEvent
from tests.linear_time import Hostile, assert_linear, assert_linear_in_lines

FRONT = "---\ncast: {MAYA: {reference: alice}, THEO: {reference: bob}}\n---\n"
DIALOGUE, ASIDE, STARS = "looks-like-dialogue", "unread-parenthetical", "looks-like-emphasis"


def read(body: str, front: str = FRONT) -> ScriptDocument:
    """A script whose body opens on line 4, under `front`."""
    return parse_script_document(front + body)


def notes(document: ScriptDocument) -> list[tuple[str, int]]:
    """Each note's rule, and its line in the body, the PANEL heading being line 1."""
    return [(note.rule, note.line - 3) for note in document.notes]


def said(document: ScriptDocument, panel: str = "1") -> list[tuple[str, str | None, str, str]]:
    """What a panel letters: the verb, who, the kind or the size, and the text."""
    found: list[tuple[str, str | None, str, str]] = []
    for event in document.panels[panel].script:
        match event:
            case SayEvent():
                found.append(("say", event.by, event.kind.value, event.text))
            case CaptionEvent():
                found.append(("caption", event.by, event.kind.value, event.text))
            case SfxEvent():
                found.append(("sfx", event.source, event.size.value, event.text))
    return found


def refusal(body: str) -> ScriptSyntaxError:
    with pytest.raises(ScriptSyntaxError) as raised:
        read(body)
    return raised.value


class TestANameThatIsNoCue:
    """Set nearly as a cue is, so read as it always was, with a note."""

    @pytest.mark.parametrize(
        "cue",
        [
            "Maya",
            "maya",
            "Mayá",
            "Maya:",
            "Maya (whisper)",
            "@MAYA",
            "@Maya",
            "MAYA ^",
            "ZED ^",
            "@ZED",
            "MAYA (whisper",
            "MAYA [whisper]",
            "MAYA\u2019S VOICE (OP)",
            "MAYA & THEO",
            "MAYA/THEO",
            "MAYA + THEO",
            "MAYA, THEO",
            "MAYA & THEO (whisper)",
            "MOM & DAD",
        ],
    )
    def test_its_line_and_the_next_are_the_description(self, cue: str):
        document = read(f"PANEL 1\n{cue}\nHello there.\n")
        assert document.descriptions == {"1": (cue, "Hello there.")}
        assert notes(document) == [(DIALOGUE, 2)]
        assert said(document) == []

    @pytest.mark.parametrize(
        "line",
        [
            "Maya: Theo! The lamp!",
            "Maya : \u00ab\u00a0Th\u00e9o\u00a0!\u00a0\u00bb",
            "MAYA & THEO: Run!",
            "Maya, Theo: Run!",
            "MOM & DAD: Run!",
            "MAYA\uff1a Run!",
        ],
    )
    def test_with_its_line_after_a_colon(self, line: str):
        document = read(f"PANEL 1\n{line}\n")
        assert document.descriptions == {"1": (line,)}
        assert notes(document) == [(DIALOGUE, 2)]

    def test_under_a_speech_it_is_lettered_there_as_it_was(self):
        document = read("PANEL 1\nTHEO\nHi.\nMaya\nHello there.\n")
        assert said(document) == [("say", "THEO", "speech", "Hi. Maya Hello there.")]
        assert notes(document) == [(DIALOGUE, 4)]
        assert "read as part of the speech above" in document.notes[0].message

    @pytest.mark.parametrize(
        "body",
        [
            # A name alone with nothing under it is prose, as is one that ends a line of it.
            "Maya\n\nMAYA: Hi.\n",
            "Maya\n@shot: close_up\nThe lamp.\nMAYA: Hi.\n",
            "Maya waits.\nMAYA: Hi.\n",
            "Maya, Theo\nand the keeper wait.\nMAYA: Hi.\n",
            "Maya, Theo and the keeper wait.\nMAYA: Hi.\n",
            "INT./EXT. LIGHTHOUSE\nThe lamp.\nMAYA: Hi.\n",
            "The lamp & the sea.\nMAYA: Hi.\n",
            "Salt/spray\nMAYA: Hi.\n",
            "Junior: Die!\nMAYA: Hi.\n",
            "& \nThe lamp.\nMAYA: Hi.\n",
        ],
    )
    def test_prose_is_not_noted(self, body: str):
        assert notes(read(f"PANEL 1\n{body}")) == []

    def test_the_note_names_the_cast_member_and_what_to_write(self):
        (note,) = read("PANEL 1\nMaya\nHello there.\n").notes
        assert note.message == (
            "line 5: 'Maya' names MAYA, but is not set as a cue, so it is read as prose. If MAYA "
            "speaks, write 'MAYA: ' and the line after it"
        )

    def test_a_cast_name_not_in_capitals_is_a_cue_only_with_its_line_after_it(self):
        front = "---\ncast: {Maya: {reference: alice}}\n---\n"
        document = read("PANEL 1\nMaya\nHello there.\nMaya: Hi.\n", front)
        assert said(document) == [("say", "Maya", "speech", "Hi.")]
        assert notes(document) == [(DIALOGUE, 2)]
        assert "a name alone on its line is a cue only in capitals" in document.notes[0].message

    def test_a_cue_set_with_a_mark_is_written_back_without_it(self):
        (note,) = read("PANEL 1\nZED ^\nHello.\n").notes
        assert "is set nearly as a cue is" in note.message
        assert note.message.endswith("If somebody speaks, write the cue as 'ZED'")

    def test_a_joint_cue_says_a_balloon_has_one_speaker(self):
        (note,) = read("PANEL 1\nMAYA & THEO\nRun!\n").notes
        assert "is a cue for several speakers, and a balloon has one" in note.message

    def test_a_cue_under_a_cue_is_still_its_line(self):
        document = read("PANEL 1\nMAYA\nTHEO\nHi.\n")
        assert said(document) == [("say", "MAYA", "speech", "THEO Hi.")]
        assert notes(document) == [(DIALOGUE, 3)]
        assert "'THEO' is under the cue for MAYA, so it is what MAYA says" in (
            document.notes[0].message
        )

    def test_a_name_called_out_is_a_speech_like_any_other(self):
        assert notes(read("PANEL 1\nMAYA\nTHEO\n\nTHEO\nWhat?\n")) == []

    @pytest.mark.parametrize("name", ["a cast of its own", "nobody"])
    def test_only_the_cast_of_the_panel_is_looked_for(self, name: str):
        extra = "@cast: {Zed: {reference: bob}}\n" if name == "a cast of its own" else ""
        document = read(f"PANEL 1\n{extra}MAYA: Hi.\n\nZED: Hi.\n")
        assert [rule for rule, _ in notes(document)] == [DIALOGUE]
        assert ("names Zed" in document.notes[0].message) is bool(extra)


class TestOutsideThePanels:
    """Nothing is lettered there, so a line set like lettering is noted and not refused."""

    @pytest.mark.parametrize(
        "line",
        ["MAYA: Hi.", "Maya: Hi.", "NARRATION: Midnight.", "SOUND: J. Smith", "FX (large): BLAM"],
    )
    @pytest.mark.parametrize(
        ("above", "where"),
        [
            ("", "before the first PANEL heading"),
            ("PAGE 1\n", "between PAGE 1 and its first PANEL heading"),
        ],
    )
    def test_it_is_noted_where_it_is(self, line: str, above: str, where: str):
        document = read(f"{above}{line}\nPANEL 1\nThe lamp.\n")
        assert notes(document) == [(DIALOGUE, 2 if above else 1)]
        assert where in document.notes[0].message
        assert "put it under a PANEL heading" in document.notes[0].message
        assert document.title_page + document.page_notes.get("1", ()) == (line,)

    def test_a_credit_is_not_noted(self):
        assert notes(read("Story: J. Smith\nSOUND DESIGN\nPANEL 1\nThe lamp.\n")) == []


class TestAParentheticalOnItsOwnLine:
    @pytest.mark.parametrize(
        ("aside", "kind"),
        [("(whispering)", "whisper"), ("(shout)", "shout"), ("(thinking)", "thought")],
    )
    def test_under_a_cue_it_says_how_the_line_is_said(self, aside: str, kind: str):
        document = read(f"PANEL 1\nMAYA\n{aside}\nCome closer.\n")
        assert said(document) == [("say", "MAYA", kind, "Come closer.")]
        assert notes(document) == []

    def test_voice_over_there_is_a_caption(self):
        document = read("PANEL 1\nMAYA\n(V.O.)\nI was young.\n")
        assert said(document) == [("caption", "MAYA", "spoken", "I was young.")]

    def test_two_are_read_as_one(self):
        document = read("PANEL 1\nMAYA\n(OP)\n(left)\n(whispering)\nOver here.\n")
        (event,) = document.panels["1"].script
        assert isinstance(event, SayEvent)
        assert (event.kind.value, str(event.off_panel)) == ("whisper", "left")
        assert notes(document) == []

    def test_one_is_joined_to_the_cues_own(self):
        document = read("PANEL 1\nMAYA (small)\n(whispering)\nCome closer.\n")
        (event,) = document.panels["1"].script
        assert isinstance(event, SayEvent)
        assert (event.kind.value, event.size.value) == ("whisper", "small")

    @pytest.mark.parametrize("aside", ["(wearily)", "(to Theo, w/ a smile)", "(left)"])
    def test_what_is_for_the_artist_is_not_lettered(self, aside: str):
        document = read(f"PANEL 1\nMAYA\n{aside}\nCome closer.\n")
        assert said(document) == [("say", "MAYA", "speech", "Come closer.")]
        assert notes(document) == [(ASIDE, 3)]
        assert f"'{aside}' is not a word Scenet letters by" in document.notes[0].message

    @pytest.mark.parametrize(
        ("body", "text"),
        [
            ("(sigh)\n", "(sigh)"),
            ("(sigh)\n\nThe lamp.\n", "(sigh)"),
            ("(sigh)\n(a long one)\n", "(sigh) (a long one)"),
            ("(sigh)\nTHEO: What?\n", "(sigh)"),
            ("Well.\n(sigh)\n", "Well. (sigh)"),
            ("(He's lying.)\n", "(He's lying.)"),
            ("(He's lying.)\nI know it.\n", "(He's lying.) I know it."),
            ("Well.\n(He's lying!)\nI know it.\n", "Well. (He's lying!) I know it."),
            ("()\nHm.\n", "() Hm."),
        ],
    )
    def test_one_that_is_what_is_said_is_lettered(self, body: str, text: str):
        document = read(f"PANEL 1\nMAYA\n{body}")
        assert said(document)[0] == ("say", "MAYA", "speech", text)
        assert ASIDE not in {rule for rule, _ in notes(document)}

    def test_inside_a_speech_it_is_noted(self):
        document = read("PANEL 1\nMAYA\nCome.\n(whispering)\nCloser.\n(wearily)\nPlease.\n")
        assert said(document) == [("say", "MAYA", "speech", "Come. Closer. Please.")]
        assert notes(document) == [(ASIDE, 4), (ASIDE, 6)]
        assert "is written inside a speech" in document.notes[0].message

    def test_a_caption_keeps_its_own(self):
        document = read("PANEL 1\nCAPTION\n(whispering)\nThe docks.\n(beat)\n")
        assert said(document) == [
            ("caption", None, "locale", "(whispering) The docks. (beat)"),
        ]

    @pytest.mark.parametrize(
        ("cue", "aside"),
        [
            ("MAYA (whisper)", "(thinking)"),
            ("MAYA (V.O.)", "(whispering)"),
            ("MAYA (OP)", "(V.O.)"),
        ],
    )
    def test_what_the_cue_cannot_take_is_noted_and_not_refused(self, cue: str, aside: str):
        before = said(read(f"PANEL 1\n{cue}\nHi.\n"))
        document = read(f"PANEL 1\n{cue}\n{aside}\nHi.\n")
        assert said(document) == before
        assert notes(document) == [(ASIDE, 3)]
        assert "cannot be added to what MAYA's cue says" in document.notes[0].message

    @pytest.mark.parametrize(
        "body",
        [
            "MAYA\n(OP)\nOver here.\n\nMAYA\nAnd here.\n",
            "MAYA: Here.\n\nMAYA\n(OP)\nOver here.\n",
            "@cast: {MAYA: {reference: alice}}\nMAYA\n(OP)\nOver here.\n",
            "MAYA\n(OP)\nOver here.\nSFX (MAYA): THUD\n",
        ],
    )
    def test_off_panel_there_gives_way_to_a_panel_that_draws_them(self, body: str):
        document = read(f"PANEL 1\n{body}")
        assert "MAYA" in document.panels["1"].cast
        assert [rule for rule, _ in notes(document)] == [ASIDE]
        assert "since this panel draws MAYA" in document.notes[0].message
        for event in document.panels["1"].script:
            assert not (isinstance(event, SayEvent) and event.off_panel)

    def test_off_panel_there_leaves_them_out_of_the_panel(self):
        document = read("PANEL 1\nMAYA\n(OP)\nOver here.\n\nTHEO\nWhere?\n")
        assert set(document.panels["1"].cast) == {"THEO"}
        assert notes(document) == []

    @pytest.mark.parametrize("aside", ["(wearily)", "(whispering)", "(beat)"])
    def test_a_cue_after_one_is_a_cue(self, aside: str):
        document = read(f"PANEL 1\nMAYA\n{aside}\nTHEO\nHi.\n")
        assert said(document)[-1] == ("say", "THEO", "speech", "Hi.")

    def test_a_voice_off_panel_after_one_is_a_cue(self):
        document = read("PANEL 1\nMAYA\n(beat)\nRADIO (OP)\nHi.\n")
        assert said(document) == [("say", "RADIO", "speech", "Hi.")]


class TestADeliveryThatOpensALine:
    """`MAYA: (whispering) Come closer.` is `MAYA (whispering): Come closer.`"""

    @pytest.mark.parametrize(
        ("cue", "same"),
        [
            ("MAYA: (whispering) Come.", "MAYA (whispering): Come."),
            ("MAYA:(whispering)Come.", "MAYA (whispering): Come."),
            ("MAYA\n(whispering) Come.", "MAYA (whispering): Come."),
            ("MAYA: (whispering)\nCome.", "MAYA (whispering): Come."),
            ("MAYA: (small) (whispering) Come.", "MAYA (small, whispering): Come."),
            ("MAYA: (whisper; cont'd) Come.", "MAYA (whispering): Come."),
            ("MAYA: (CONT'D) Come.", "MAYA: Come."),
            ("MAYA: (V.O.) Come.", "MAYA (V.O.): Come."),
            ("MAYA: (OP, left) Come.", "MAYA (OP, left): Come."),
            ("MAYA (OP): (left) Come.", "MAYA (OP, left): Come."),
            ("MAYA\u00a0: (murmure) Viens.", "MAYA (murmure): Viens."),
        ],
    )
    def test_it_draws_what_the_cue_would(self, cue: str, same: str):
        document, expected = read(f"PANEL 1\n{cue}\n"), read(f"PANEL 1\n{same}\n")
        assert document.panels["1"].script == expected.panels["1"].script
        assert notes(document) == []

    @pytest.mark.parametrize(
        "text",
        [
            "(sigh) I know.",
            "(whispering, sadly) I know.",
            "(left) I know.",
            "() I know.",
            "I know (whispering) it.",
            "I know. (whispering)",
        ],
    )
    def test_anything_else_is_said_as_it_is_written(self, text: str):
        document = read(f"PANEL 1\nMAYA: {text}\n")
        assert said(document) == [("say", "MAYA", "speech", text)]
        assert notes(document) == []

    def test_a_pause_beside_one_is_noted(self):
        document = read("PANEL 1\nMAYA: (beat) (whispering) Come.\n")
        assert said(document) == [("say", "MAYA", "whisper", "Come.")]
        assert notes(document) == [(ASIDE, 2)]

    def test_a_second_kind_is_noted_and_not_refused(self):
        document = read("PANEL 1\nMAYA (shouting): (whispering) Come.\n")
        assert said(document) == [("say", "MAYA", "shout", "Come.")]
        assert notes(document) == [(ASIDE, 2)]
        assert "cannot be added to what MAYA's cue says" in document.notes[0].message

    def test_a_caption_that_opens_with_one_keeps_it(self):
        document = read("PANEL 1\nCAPTION: (whispering) Dawn.\n")
        assert said(document) == [("caption", None, "locale", "(whispering) Dawn.")]


class TestAPause:
    @pytest.mark.parametrize(
        "pause",
        ["(beat)", "(Beat.)", "(a beat)", "(long beat)", "(pause)", "(un temps)", "(temps)"],
    )
    def test_it_is_never_lettered(self, pause: str):
        for body in (
            f"MAYA\n{pause}\nCome closer.\n",
            f"MAYA\nCome {pause} closer.\n",
            f"MAYA\nCome\n{pause}\ncloser.\n",
            f"MAYA: Come {pause} closer.\n",
            f"MAYA: {pause} Come closer.\n",
            f"MAYA: Come closer. {pause}\n",
            f"MAYA: {pause}\nCome closer.\n",
        ):
            document = read(f"PANEL 1\n{body}")
            assert said(document)[0][3].rstrip(".") == "Come closer"
            assert [rule for rule, _ in notes(document)] == [ASIDE]
            assert "is a pause, which is never lettered" in document.notes[0].message

    @pytest.mark.parametrize(
        ("text", "lettered"),
        [
            ("Come (beat), closer.", "Come, closer."),
            ("Come(beat)closer.", "Come closer."),
            ("(beat) (pause) Come.", "Come."),
            ("Come (beat) (pause) closer.", "Come closer."),
            ("Come (beat) (now) closer.", "Come (now) closer."),
            ("Come. (beat) ... closer", "Come. ... closer"),
            ("Come (now) closer.", "Come (now) closer."),
        ],
    )
    def test_what_is_around_it_is_spaced_as_words_are(self, text: str, lettered: str):
        assert said(read(f"PANEL 1\nMAYA: {text}\n"))[0][3] == lettered

    def test_with_nothing_else_said_nothing_is(self):
        document = read("PANEL 1\nMAYA\n(beat)\n\nTHEO: Hm.\n")
        assert said(document) == [("say", "THEO", "speech", "Hm.")]
        assert notes(document) == [(ASIDE, 3), (DIALOGUE, 2)]

    def test_on_the_cue_it_is_noted_as_one(self):
        document = read("PANEL 1\nMAYA (beat)\nHi.\n")
        assert notes(document) == [(ASIDE, 2)]
        assert "is a pause" in document.notes[0].message


class TestTheParentheticalsOfACue:
    @pytest.mark.parametrize("word", ["angrily", "left", "w/ a smile", "on the stairs"])
    def test_one_nobody_reads_is_noted(self, word: str):
        for body in (f"MAYA ({word})\nGo.\n", f"MAYA ({word}): Go.\n"):
            document = read(f"PANEL 1\n{body}")
            assert said(document) == [("say", "MAYA", "speech", "Go.")]
            assert notes(document) == [(ASIDE, 2)]
            assert f"'({word})'" in document.notes[0].message

    def test_each_is_noted_apart(self):
        document = read("PANEL 1\nMAYA (angrily, whisper, to Theo)\nGo.\n")
        assert notes(document) == [(ASIDE, 2), (ASIDE, 2)]
        assert len({note.path for note in document.notes}) == 2

    @pytest.mark.parametrize("word", ["CONT'D", "cont'd", "CONT", "continued", "SUITE", "suite"])
    def test_a_speech_that_goes_on_asks_for_nothing(self, word: str):
        for body in (f"MAYA ({word})\nGo.\n", f"MAYA ({word}): Go.\n", f"MAYA\n({word})\nGo.\n"):
            document = read(f"PANEL 1\n{body}")
            assert said(document) == [("say", "MAYA", "speech", "Go.")]
            assert notes(document) == []

    @pytest.mark.parametrize("words", ["whisper; cont'd", "cont'd; whisper", "whisper/CONT'D"])
    def test_a_semicolon_or_a_slash_parts_them(self, words: str):
        document = read(f"PANEL 1\nMAYA ({words})\nRun!\n")
        assert said(document) == [("say", "MAYA", "whisper", "Run!")]
        assert notes(document) == []

    def test_two_kinds_parted_by_a_semicolon_are_not_refused(self):
        document = read("PANEL 1\nMAYA (whisper; shout)\nRun!\n")
        assert said(document) == [("say", "MAYA", "whisper", "Run!")]
        assert notes(document) == [(ASIDE, 2)]

    def test_two_kinds_parted_by_a_comma_still_are(self):
        assert refusal("PANEL 1\nMAYA (whisper, shout)\nRun!\n").rule == "invalid-field"

    def test_a_cue_made_long_by_them_is_one(self):
        cue = "MAYA (whispering, to herself, on the bottom stairs)"
        document = read(f"PANEL 1\n{cue}\nHello?\n")
        assert said(document) == [("say", "MAYA", "whisper", "Hello?")]
        assert notes(document) == [(ASIDE, 2), (ASIDE, 2)]

    def test_a_long_one_ends_the_speech_above(self):
        cue = "THEO (whispering, to himself, on the bottom stairs)"
        document = read(f"PANEL 1\nMAYA: Hi.\n{cue}\nHello?\n")
        assert [text for *_, text in said(document)] == ["Hi.", "Hello?"]

    def test_a_long_line_that_names_nobody_is_prose(self):
        line = "THE STAIRS (seen from below, in the light of the lamp)"
        document = read(f"PANEL 1\n{line}\nMAYA: Hi.\n")
        assert document.descriptions == {"1": (line,)}


class TestWordsBetweenStars:
    @pytest.mark.parametrize("text", ["I *told* you.", "I **told** you.", "*Told* you."])
    def test_they_are_lettered_as_they_stand_with_a_note(self, text: str):
        for body in (f"MAYA: {text}\n", f"MAYA\n{text}\n", f"CAPTION: {text}\n"):
            document = read(f"PANEL 1\n{body}")
            assert said(document)[0][3] == text
            assert [rule for rule, _ in notes(document)] == [STARS]

    def test_the_note_writes_them_as_a_stress(self):
        (note,) = read("PANEL 1\nMAYA: I **told** you, *twice*.\n").notes
        assert note.message == (
            "line 5: '**told**' is lettered with its stars. To stress it, write it between "
            "underscores, '_told_'"
        )

    def test_a_wrapped_line_is_noted_where_it_is(self):
        document = read("PANEL 1\nMAYA\nI said so.\nI *told* you.\n")
        assert notes(document) == [(STARS, 4)]

    @pytest.mark.parametrize(
        "text", ["*sigh*", "*Sigh*...", "**gasp**!", "2 * 3 * 4", "Told* you.", "_told_ you"]
    )
    def test_a_sound_in_a_balloon_is_not_noted(self, text: str):
        assert notes(read(f"PANEL 1\nMAYA: {text}\n")) == []


class TestABlankLineInASpeech:
    def test_the_first_line_of_prose_after_one_is_noted(self):
        document = read(
            "PANEL 1\nMAYA\nCome closer.\n\nI said closer.\nShe waves.\n\nTHEO\nNo.\n\nHe goes.\n"
        )
        assert notes(document) == [(DIALOGUE, 5)]
        assert "a blank line ended the speech above" in document.notes[0].message
        assert document.descriptions == {"1": ("I said closer.", "She waves.", "He goes.")}

    def test_each_panel_has_its_own(self):
        panel = "MAYA\nHi.\n\nShe waves.\n"
        document = read(f"PANEL 1\n{panel}PANEL 2\n{panel}")
        assert notes(document) == [(DIALOGUE, 5), (DIALOGUE, 10)]

    @pytest.mark.parametrize(
        "body",
        [
            "MAYA: Hi.\n\nTHEO: Hi.\n",
            "MAYA: Hi.\n@shot: close_up\n\nShe waves.\n",
            "CAPTION\nMidnight.\n\nThe lamp.\n",
            "CAPTION: Midnight.\n\nThe lamp.\n",
            "SFX\nBLAM\n\nThe lamp.\n",
            "MAYA: Hi.\n\nNO COPY.\n",
        ],
    )
    def test_nothing_else_is(self, body: str):
        rules = [note.message for note in read(f"PANEL 1\n{body}").notes]
        assert not [message for message in rules if "a blank line ended" in message]

    def test_a_line_already_noted_has_one_note(self):
        document = read("PANEL 1\nMAYA\nHi.\n\nNOTE: redraw this.\n\nShe waves.\n")
        assert notes(document) == [(DIALOGUE, 5)]


class TestAPanelThatLettersNothing:
    @pytest.mark.parametrize("line", ["Junior: Die!", "Old Tom : Die!"])
    def test_a_line_set_like_dialogue_is_noted(self, line: str):
        document = read(f"PANEL 1\nThe lamp.\n{line}\nLong Tom: No!\n")
        assert notes(document) == [(DIALOGUE, 3)]
        assert "nothing is lettered in this panel" in document.notes[0].message
        assert "write 'NO COPY' in it" in document.notes[0].message

    def test_so_is_a_name_over_a_line(self):
        assert notes(read("PANEL 1\nOld Tom\nDie, you rat!\n")) == [(DIALOGUE, 2)]

    @pytest.mark.parametrize(
        "body",
        [
            "The lamp room, at night.\nIt is dark.\n",
            "Dark.\nThe lamp is out.\n",
            "The Old Lamp Room\nIt is dark.\n",
            "The lamp\nis out.\n",
            "Old Tom\n",
            "Old Tom\n\nThe lamp.\n",
            "Junior: Die!\nMAYA: No!\n",
            "Junior: Die!\nNO COPY\n",
            "The lamp: it is out.\n",
        ],
    )
    def test_prose_is_not(self, body: str):
        assert notes(read(f"PANEL 1\n{body}")) == []

    def test_its_heading_is_not(self):
        assert notes(read("PANEL 1. Night: the lamp is out.\n")) == []

    def test_one_note_is_enough(self):
        assert notes(read("PANEL 1\nTOM: Die!\nJunior: No!\n")) == [(DIALOGUE, 2)]


class TestASilentPanel:
    @pytest.mark.parametrize(
        "words",
        [
            "NO COPY",
            "NO DIALOGUE",
            "NO DIALOG",
            "SILENT",
            "SILENT PANEL",
            "MUETTE",
            "CASE MUETTE",
            "SANS TEXTE",
            "SANS PAROLES",
        ],
    )
    def test_it_says_so_in_words_kept_in_its_description(self, words: str):
        for line in (words, f"{words}.", f"({words})", f"({words}.)", words.capitalize()):
            for body, prose in (
                (f"{line}\n", (line,)),
                (f"The lamp.\n{line}\n", ("The lamp.", line)),
                (f"{line}\nThe lamp.\n", (line, "The lamp.")),
            ):
                document = read(f"PANEL 1\n{body}")
                assert document.descriptions == {"1": prose}
                assert document.notes == ()

    def test_a_cast_member_of_that_name_speaks(self):
        front = "---\ncast: {SILENT: {reference: alice}}\n---\n"
        document = read("PANEL 1\nSILENT\nHello.\n", front)
        assert said(document) == [("say", "SILENT", "speech", "Hello.")]

    def test_one_that_letters_something_is_as_it_was(self):
        document = read("PANEL 1\nThe lamp.\nSILENT\n\nMAYA: Hi.\n")
        assert notes(document) == [(DIALOGUE, 3)]
        assert "SILENT is a cue with nothing said under it" in document.notes[0].message
        assert document.descriptions == {"1": ("The lamp.",)}

    def test_prose_of_it_in_one_that_letters_something_stays(self):
        document = read("PANEL 1\nNo copy.\nMAYA: Hi.\n")
        assert document.descriptions == {"1": ("No copy.",)}
        assert notes(document) == []

    def test_a_speaker_may_say_so(self):
        document = read("PANEL 1\nMAYA\nSILENT\n")
        assert said(document) == [("say", "MAYA", "speech", "SILENT")]


class TestNarrationAndSound:
    @pytest.mark.parametrize(
        ("line", "event"),
        [
            ("NARRATION: Midnight.", ("caption", None, "locale", "Midnight.")),
            ("Narration : Midnight.", ("caption", None, "locale", "Midnight.")),
            ("NARRATION (editorial): See #3.", ("caption", None, "editorial", "See #3.")),
            ("NARRATION/MAYA: I ran.", ("caption", "MAYA", "spoken", "I ran.")),
            ("NARRATION / MAYA (V.O.): I ran.", ("caption", "MAYA", "spoken", "I ran.")),
            ("**NARRATION:** Midnight.", ("caption", None, "locale", "Midnight.")),
            ("FX: BLAM", ("sfx", None, "medium", "BLAM")),
            ("Sound: a bell", ("sfx", None, "medium", "a bell")),
            ("SOUND (large): BLAM", ("sfx", None, "large", "BLAM")),
            ("FX (THEO, small): tap", ("sfx", "THEO", "small", "tap")),
        ],
    )
    def test_each_is_a_caption_or_a_sound(self, line: str, event: tuple[str, str | None, str, str]):
        label, _, text = line.partition(":")
        bodies = [line] if line.startswith("**") else [line, f"{label}:\n{text.strip()}"]
        for body in bodies:
            document = read(f"PANEL 1\n{body}\n")
            assert said(document) == [event]
            assert notes(document) == []

    @pytest.mark.parametrize("label", ["NARRATION", "FX", "SOUND"])
    def test_alone_on_its_line_in_capitals_it_is_a_label(self, label: str):
        document = read(f"PANEL 1\n{label}\nBLAM\n")
        assert [text for *_, text in said(document)] == ["BLAM"]
        prose = read(f"PANEL 1\nThe lamp makes no\n{label.lower()}\nat all.\n")
        assert (said(prose), notes(prose)) == ([], [])

    def test_a_caption_wraps_only_under_its_label(self):
        document = read("PANEL 1\nNARRATION\nMidnight, and\nrain.\n\nNARRATION: Dawn.\nThe lamp.\n")
        assert [text for *_, text in said(document)] == ["Midnight, and rain.", "Dawn."]
        assert document.descriptions == {"1": ("The lamp.",)}

    @pytest.mark.parametrize(
        ("line", "word"),
        [
            ("NARRATION (slowly): Dawn.", "slowly"),
            ("NARRATION/MAYA (editorial): Dawn.", "editorial"),
            ("FX (THEO, MAYA): Dawn.", "MAYA"),
            ("FX (large, small): Dawn.", "small"),
            ("SOUND (ZED): Dawn.", "ZED"),
        ],
    )
    def test_a_word_it_cannot_take_is_noted(self, line: str, word: str):
        document = read(f"PANEL 1\n{line}\n")
        assert said(document)[0][3] == "Dawn."
        assert notes(document) == [(ASIDE, 2)]
        assert f"'({word})'" in document.notes[0].message

    @pytest.mark.parametrize("body", ["THEO (OP): Hi.\n", "@cast: {THEO: null}\n"])
    def test_a_sound_from_somebody_not_drawn_is_from_nobody(self, body: str):
        document = read(f"PANEL 1\n{body}FX (THEO): THUD\n")
        assert said(document)[-1] == ("sfx", None, "medium", "THUD")
        assert notes(document) == [(ASIDE, 3)]
        assert "PANEL 1 does not draw THEO" in document.notes[0].message

    @pytest.mark.parametrize("name", ["NARRATION", "FX", "SOUND"])
    def test_a_cast_member_of_that_name_speaks(self, name: str):
        front = f"---\ncast: {{{name}: {{reference: alice}}}}\n---\n"
        document = read(f"PANEL 1\n{name}: Hello.\n\n{name}\nAgain.\n", front)
        assert [event[:2] for event in said(document)] == [("say", name)] * 2

    @pytest.mark.parametrize("line", ["FX/MAYA: BLAM", "NARRATION/a b: Dawn.", "SOUNDS: many."])
    def test_what_is_none_of_them_is_prose(self, line: str):
        document = read(f"PANEL 1\n{line}\n")
        assert (said(document), document.descriptions) == ([], {"1": (line,)})

    @pytest.mark.parametrize("label", ["FX", "NARRATION"])
    def test_with_nothing_under_it_it_is_noted_and_not_refused(self, label: str):
        for after in ("", "\nThe lamp.\n", "THEO\nHi.\n"):
            document = read(f"PANEL 1\n{label}:\n{after}")
            assert notes(document) == [(DIALOGUE, 2)]
            assert f"{label} is a cue with nothing said under it" in document.notes[0].message

    def test_under_a_caption_it_is_its_text_as_it_was(self):
        document = read("PANEL 1\nCAPTION\nNARRATION: Dawn.\nSFX\nFX: BLAM\n")
        assert [text for *_, text in said(document)] == ["NARRATION: Dawn.", "FX: BLAM"]


class TestWhatIsStillRefusedSaysMore:
    def test_a_cast_members_caption_says_how_to_write_it(self):
        error = refusal("PANEL 1\nCAPTION (Maya): I was wrong.\n")
        assert (error.rule, error.line) == ("invalid-field", 5)
        assert str(error).endswith("A caption MAYA speaks is written 'CAP/MAYA:'")

    def test_anybody_elses_does_not(self):
        assert "CAP/" not in str(refusal("PANEL 1\nCAPTION (Zed): I was wrong.\n"))

    def test_a_sound_from_a_voice_off_panel_says_where_they_speak(self):
        error = refusal("PANEL 1\nTHEO (OP)\nHi.\nMAYA: What?\nSFX (THEO): THUD\n")
        assert (error.rule, error.line, error.panel) == ("unknown-actor", 8, "1")
        assert error.loc == ("panels", "1", "script", 2, "sfx", "from")
        assert "a sound comes from THEO, who speaks from off panel on line 5" in str(error)


class TestANumberedCueOfNobodyCast:
    """`1. ZED`: a numbered line is a cue only if its name is cast, so it was prose, unsaid."""

    @pytest.mark.parametrize("cue", ["1. ZED", "2) ZED", "1. ZED (whisper)", "1. ZED: Hi."])
    def test_it_is_noted(self, cue: str):
        document = read(f"PANEL 1\n{cue}\nHello.\n")
        assert document.descriptions == {"1": (cue, "Hello.")}
        (note,) = document.notes
        assert (note.rule, note.line) == (DIALOGUE, 5)
        assert "is set as a numbered cue, but ZED is not in this panel's cast" in note.message
        assert note.message.endswith("If ZED speaks, add them to the cast")

    @pytest.mark.parametrize("cue", ["1. Maya", "2) Maya:", "1 Maya: Hi.", "3. MAYA & THEO"])
    def test_so_is_one_set_nearly_as_a_cue(self, cue: str):
        document = read(f"PANEL 1\n{cue}\nHello.\n")
        assert notes(document) == [(DIALOGUE, 2)]

    @pytest.mark.parametrize("line", ["1 MORE TIME", "1. Wide shot", "1. ZED\n"])
    def test_a_line_of_prose_is_not(self, line: str):
        assert read(f"PANEL 1\n{line}\nThe sea is calm.\n").notes == ()


class TestASpeakerCastInAnotherCase:
    """`MAYA`, where the cast has `maya`: the error names who is meant."""

    FRONT = "---\ncast: {maya: {reference: alice}, THEO: {reference: bob}}\n---\n"

    @pytest.mark.parametrize("cue", ["MAYA", "MAYA (whisper)", "MAYA:"])
    def test_the_error_names_them(self, cue: str):
        with pytest.raises(ScriptSyntaxError) as raised:
            read(f"PANEL 1\n{cue}\nHi.\n", self.FRONT)
        assert (raised.value.rule, raised.value.line) == ("unknown-actor", 5)
        assert str(raised.value).endswith(
            "spoken by unknown actor 'MAYA'; cast is ['maya']. 'maya' differs only by its case: "
            "write both the same"
        )

    def test_a_check_says_the_same_in_each_panel(self):
        found = diagnose_script(f"{self.FRONT}PANEL 1\nMAYA\nHi.\n\nPANEL 2\nMAYA\nHo.\n")
        faults = [item for item in found if item.rule == "unknown-actor"]
        assert len(faults) == 2
        assert all("'maya' differs only by its case" in item.message for item in faults)

    def test_anybody_else_may_be_off_panel(self):
        with pytest.raises(ScriptSyntaxError, match="say so with off_panel") as raised:
            read("PANEL 1\nZED\nHi.\n", self.FRONT)
        assert "case" not in str(raised.value)

    def test_a_voice_off_panel_brings_nobody_into_the_picture(self):
        document = read("PANEL 1\nMAYA (OP)\nHi.\n", self.FRONT)
        assert document.panels["1"].cast == {}

    def test_a_panel_that_casts_them_as_written_is_read(self):
        body = "PANEL 1\n@cast: {MAYA: {reference: bob}}\nMAYA\nHi.\n"
        assert set(read(body, self.FRONT).panels["1"].cast) == {"MAYA"}


@pytest.mark.parametrize(
    "line",
    [
        pytest.param(Hostile("MAYA (", " "), id="a-parenthetical-left-open"),
        pytest.param(Hostile("NARRATION/", "a "), id="a-long-caption-speaker"),
        pytest.param(Hostile("NARRATION/a", " ", "!"), id="a-gap-after-a-speaker"),
        pytest.param(Hostile("FX ", "()"), id="empty-parentheticals"),
        pytest.param(Hostile("FX (", "a, "), id="a-long-list-left-open"),
        pytest.param(Hostile("", "("), id="opening-parentheses"),
        pytest.param(Hostile("MAYA: ", "(beat"), id="pauses-left-open"),
        pytest.param(Hostile("MAYA: ", "(beat) "), id="pauses"),
        pytest.param(Hostile("MAYA: ", "*a "), id="stars"),
        pytest.param(Hostile("MAYA: ", " ", "("), id="a-gap-before-a-parenthesis"),
        pytest.param(Hostile("MAYA", " &"), id="a-joint-cue"),
        pytest.param(Hostile("", "Old ", ":"), id="a-long-name"),
        pytest.param(Hostile("", "a", " ^"), id="a-long-word-with-a-mark"),
    ],
)
def test_a_hostile_line_is_read_in_linear_time(line: Hostile):
    """A script is untrusted input."""

    def as_prose_and_as_speech(text: str) -> None:
        with contextlib.suppress(ScriptSyntaxError):
            read(f"PANEL 1\n{text}\n\nMAYA\n{text}\n{text}\n")

    assert_linear(as_prose_and_as_speech, line)


@pytest.mark.parametrize(
    "line",
    [
        pytest.param("NOTE: redraw this\n", id="a-note-on-each-line-of-a-panel"),
        pytest.param("MAYA (sigh)\nHi.\n\n", id="a-note-on-each-cue"),
        pytest.param("(wearily)\nword *a* (beat) x\n", id="three-notes-on-each-line-of-a-speech"),
        pytest.param("*a*\n", id="nothing-but-stars"),
        pytest.param("NO COPY\n\n", id="a-silent-mark-beside-a-speech"),
        pytest.param("Maya\n", id="a-name-in-another-case"),
    ],
)
def test_a_script_of_many_notes_is_read_in_linear_time(line: str):
    """Nothing goes through every note, or the whole of a speech, for each line."""

    def to_the_end(text: str) -> None:
        # Its panel holds too much, which is asked once every line of it has been read.
        with contextlib.suppress(ScriptSyntaxError):
            read(text)

    assert_linear_in_lines(to_the_end, lambda times: f"PANEL 1\nMAYA\nHi.\n{line * times}")


@pytest.mark.parametrize("body", ["Maya: Hi.\n", "Old Zed\nCome.\n", "NO COPY\n"])
def test_a_script_of_many_panels_is_read_in_linear_time(body: str):
    assert_linear_in_lines(
        read, lambda times: "".join(f"PANEL {number}\n{body}" for number in range(times))
    )
