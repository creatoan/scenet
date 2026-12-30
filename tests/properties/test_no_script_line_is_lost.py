"""No line of a comic script disappears in silence (#358).

Scripts are drawn from the lines writers write, well set and badly set, in any order. Each line
that is not blank must be in what the frontend read -- lettered, or in a description, the title
page or a page's notes, or a heading or a directive -- or be named by a finding at its line.

Two things hold a line to it. Every line that has words of its own carries one nobody else
writes, which must be in the document unless a note names the line. And a line that has none, a
cue or a heading, must have changed what the reader holds: `tests/script_lines.py` calls it
`lost` if it did not.
"""

import re

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from scenet.errors import ScriptSyntaxError
from scenet.frontends.script_front import (
    ScriptDocument,
    _PanelDraft,  # pyright: ignore[reportPrivateUsage]
    _Reader,  # pyright: ignore[reportPrivateUsage]
    parse_script_document,
)
from tests.script_lines import classes

FRONT = "---\ncast: {MAYA: {reference: alice}, THEO: {reference: bob}}\n---\n"
FIRST = FRONT.count("\n") + 1

#: Where the word of its own goes in a line, and what it looks like once there.
WORD = "§"
OWN = re.compile(r"zq\d+z", re.IGNORECASE)

SPEAKERS = ("MAYA", "THEO", "Maya", "theo", "@MAYA", "THEO ^", "MAYA & THEO", "MAYA/THEO")
ASKS = (
    *("", "", "", " (whisper)", " (OP)", " (V.O.)", " (left)", " (CONT'D)", " (beat)"),
    *(" (whisper; cont'd)", f" ({WORD})", f" (whispering, {WORD}, on the bottom stairs)"),
    *(" (whisper", " [whisper]"),
)
LABELS = (
    *("CAPTION", "CAP/MAYA", "SFX", "SFX (large)", "NARRATION", "Narration", "NARRATION/THEO"),
    *("FX", "Sound", "SOUND (THEO)", f"FX ({WORD})", f"NARRATION ({WORD})"),
)
OTHERS = (
    *("PANEL 2", "PANEL 3 (wide)", f"PANEL 4. {WORD}", f"PANEL 5 ({WORD})", f"CASE 6 {WORD}"),
    *("PAGE 2", "PAGE 2, PANEL 7", "PAGES 2-3", "PAGE 2 (splash)"),
    *("@shot: Close Up", "@shot close_up", "@shot:", "@angle: low", "@x-note: a tool's own"),
    *("(whispering)", "(OP)", "(beat)", "(un temps)", "(CONT'D)", f"({WORD})", f"({WORD}!)"),
    *("NO COPY", "SILENT.", "(silent)", "Sans paroles", "---"),
    *(f"{WORD} waits.", f"I *{WORD}* you.", f"Hi (beat) {WORD}.", f"1. MAYA: {WORD}"),
    *(f"Junior: {WORD}", f"NOTE: {WORD}", f"MAYA - {WORD}", f"**MAYA:** {WORD}"),
)

SAID = st.builds(
    "{}{}{}".format,
    st.sampled_from(SPEAKERS),
    st.sampled_from(ASKS),
    st.sampled_from(["", "", ":", f": {WORD}", f" : {WORD} (beat)", f": (whispering) {WORD}"]),
)
LABELLED = st.builds(
    "{}{}".format, st.sampled_from(LABELS), st.sampled_from(["", ":", f": {WORD}"])
)
LINES = st.one_of(SAID, SAID, LABELLED, st.sampled_from(OTHERS), st.just(""))


@st.composite
def scripts(draw: st.DrawFn) -> str:
    """A script of at most twelve lines, most of them in a panel."""
    above = draw(st.lists(LINES, max_size=2))
    under = draw(st.lists(LINES, min_size=1, max_size=10))
    lines = [*above, "PANEL 1", *under]
    return FRONT + "".join(
        f"{line.replace(WORD, f'zq{number}z')}\n" for number, line in enumerate(lines)
    )


def _words(document: ScriptDocument) -> str:
    """Every word the document holds for a reader: lettered, described, or beside the panels."""
    return " ".join(
        [
            *(event.text for panel in document.panels.values() for event in panel.script),
            *(line for lines in document.descriptions.values() for line in lines),
            *document.title_page,
            *(line for lines in document.page_notes.values() for line in lines),
        ]
    )


def unaccounted(script: str) -> list[str]:
    """The lines of a script that are neither in what was read of it nor named by a note.

    A refused script loses nothing: the error is the finding, and nothing is drawn.
    """
    try:
        document = parse_script_document(script)
    except ScriptSyntaxError as refused:
        return [] if refused.line is not None else [f"refused at no line: {refused}"]
    noted = {note.line for note in document.notes}
    held = _words(document)
    return [
        line
        for number, (name, line) in enumerate(classes(script), start=1)
        if number >= FIRST
        and number not in noted
        and name not in {"blank", "extension"}
        and (name == "lost" or not all(word in held for word in OWN.findall(line)))
    ]


def _nothing(*_: object) -> None:
    """A method that does nothing, in place of one that keeps a line."""


@settings(max_examples=300)
@given(script=scripts())
def test_every_line_is_read_or_named(script: str):
    assert unaccounted(script) == []


@pytest.mark.parametrize("line", [*OTHERS, *(f"{label}: {WORD}" for label in LABELS)])
def test_each_line_drawn_is_accepted_in_some_script(line: str):
    """The property is not empty: each line alone, in a panel with a speech, is no error."""
    script = f"{FRONT}PANEL 1\nTHEO: Hi.\n\n{line.replace(WORD, 'zq1z')}\nMAYA: Hi.\n"
    if line.startswith("PAGE"):
        script = script.replace("MAYA: Hi.", "PANEL 7\nMAYA: Hi.")
    if "PANEL 7" in line:
        script = script.replace("\nPANEL 7\n", "\n")
    parse_script_document(script)
    assert unaccounted(script) == []


@pytest.mark.parametrize(
    ("line", "owner", "method"),
    [
        ("The lamp is zq1z.", _PanelDraft, "describe"),
        ("MAYA (zq1z)", _Reader, "unlettered"),
        ("(beat)", _Reader, "unlettered"),
        ("@shot close_up", _PanelDraft, "describe"),
    ],
)
def test_a_line_dropped_in_silence_is_seen(
    line: str, owner: type, method: str, monkeypatch: pytest.MonkeyPatch
):
    """The property can fail: a frontend that drops a line, or its note, is caught."""
    script = (
        f"{FRONT}PANEL 1\nTHEO\n{line}\nHi.\n"
        if line == "(beat)"
        else (f"{FRONT}PANEL 1\n{line}\nHi.\n")
    )
    assert unaccounted(script) == []
    monkeypatch.setattr(owner, method, _nothing)
    monkeypatch.setattr(_Reader, "note_line", _nothing)
    assert line in unaccounted(script)
