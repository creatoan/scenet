"""#368: every finding says what is wrong in Scenet's own words.

A finding is how a person or a model repairs a document, so each mistake in the table is
held to four things: one finding, at the token that is wrong, naming the key, and saying
what to write instead. A deny-list then scans every message for the wording of the
libraries underneath. Rows that fail today are strict xfails: the PR that fixes one
removes its mark, and a row that starts passing early is reported rather than missed.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import pytest

from scenet.diagnostics import Diagnostic, diagnose_file, diagnose_source

CORPUS = Path(__file__).resolve().parent / "rule_corpus"

#: Wording that belongs to pydantic or PyYAML, never to Scenet.
DENY = (
    "Extra inputs are not permitted",
    "Field required",
    "Input should be a valid",
    "Input should be '",
    "<unicode string>",
    "while parsing",
    "while scanning",
    "[type=",
)

_HEAD = "panel: {size: [420, 560]}\n"
_CAST = "cast:\n  alice: {reference: alice}\n  bob: {reference: bob}\n"


def _doc(
    *, head: str = "", cast: str = _CAST, tail: str = "", say: str = "{by: alice, text: Hello}"
) -> str:
    return f"{_HEAD}{head}{cast}{tail}script:\n  - say: {say}\n"


@dataclass(frozen=True)
class Mistake:
    """One authoring mistake, and what its finding must do."""

    text: str
    rule: str | None  # None: the document is valid and must give no finding
    line: int = 0  # where the finding must start; 0 means "not checked"
    column: int = 0
    says: tuple[str, ...] = ()  # each, case-folded, must be in the message


STRICT = "#368: the wording of this finding is not yet Scenet's own"

ROWS: dict[str, tuple[Mistake, bool]] = {
    # name: (the mistake, whether it already passes)
    "misspelt-top-level-key": (
        Mistake(_doc(head="camra: {shot: close_up}\n"), "unknown-key", 2, 1, ("camra", "camera")),
        False,
    ),
    "pos-for-pose": (
        Mistake(
            _doc(cast="cast:\n  alice: {reference: alice, pos: pointing}\n"),
            "unknown-key",
            3,
            32,
            ("pos", "pose"),
        ),
        False,
    ),
    "x-on-an-actor": (
        Mistake(
            _doc(cast="cast:\n  alice: {reference: alice, x: 10}\n"),
            "unknown-key",
            3,
            32,
            ("'x'", "no coordinates", "at:", "prefer:"),
        ),
        False,
    ),
    "position-on-an-actor": (
        Mistake(
            _doc(cast="cast:\n  alice: {reference: alice, position: left}\n"),
            "unknown-key",
            3,
            32,
            ("position", "no coordinates", "at:"),
        ),
        False,
    ),
    "say-without-by": (
        Mistake(_doc(say="{text: Hello}"), "missing-field", 0, 0, ("by", "say")),
        False,
    ),
    "speaker-for-by": (
        Mistake(
            _doc(say="{speaker: alice, text: Hello}"),
            None,  # the rule is whichever the fix settles on; count and words are held
            6,
            0,
            ("speaker", "by"),
        ),
        True,
    ),
    "size-as-a-string": (
        Mistake(
            _doc().replace("[420, 560]", "1000x800"), "invalid-field", 1, 0, ("size", "size: [")
        ),
        False,
    ),
    "colon-in-unquoted-text": (
        Mistake(_doc(say="{by: alice, text: Wait: what?}"), "syntax", 6, 0, ("quote",)),
        True,
    ),
    "colon-in-unquoted-block-text": (
        Mistake(
            _doc().replace(
                "{by: alice, text: Hello}", "\n      by: alice\n      text: Wait: what?"
            ),
            "syntax",
            8,
            0,
            ('text: "wait: what?"',),
        ),
        True,
    ),
    "apostrophe-in-single-quoted-text": (
        Mistake(
            _doc().replace(
                "{by: alice, text: Hello}", "\n      by: alice\n      text: 'It's fine'"
            ),
            "syntax",
            0,
            0,
            ("closing quote", "''", "other kind of quote"),
        ),
        True,
    ),
    "quotes-inside-double-quoted-text": (
        Mistake(
            _doc().replace(
                "{by: alice, text: Hello}", '\n      by: alice\n      text: "He said "no" twice"'
            ),
            "syntax",
            0,
            0,
            ("closing quote", "other kind of quote"),
        ),
        True,
    ),
    "apostrophe-in-inline-single-quoted-text": (
        Mistake(
            _doc(say="{by: alice, text: 'It's fine'}"),
            "syntax",
            6,
            0,
            ("closing quote", "''", "other kind of quote"),
        ),
        True,
    ),
    "quotes-inside-inline-double-quoted-text": (
        Mistake(
            _doc(say='{by: alice, text: "He said "no" twice"}'),
            "syntax",
            6,
            0,
            ("closing quote", "other kind of quote"),
        ),
        True,
    ),
    "unclosed-flow-mapping": (
        Mistake(_doc(say="{by: alice, text: Hi"), "syntax", 6, 0, ("never closed", "}")),
        True,
    ),
    "shot-closeup": (
        Mistake(
            _doc(head="camera: {shot: closeup}\n"),
            "invalid-field",
            2,
            0,
            ("shot", "did you mean", "close_up"),
        ),
        False,
    ),
    "at-left": (
        Mistake(
            _doc(cast="cast:\n  alice: {reference: alice, at: left}\n"),
            "invalid-field",
            3,
            0,
            ("did you mean", "left_edge", "left_third"),
        ),
        False,
    ),
    "kind-narration": (
        Mistake(
            _doc(say="{by: alice, text: Hi, kind: narration}"),
            "invalid-field",
            6,
            0,
            ("kind", "caption"),
        ),
        False,
    ),
    "by-differs-by-case": (
        Mistake(
            _doc(say="{by: Alice, text: Hi}"), "unknown-actor", 6, 0, ("did you mean", "alice")
        ),
        False,
    ),
    "by-narrator": (
        Mistake(
            _doc(say="{by: narrator, text: Hi}"), "unknown-actor", 6, 0, ("caption", "off_panel")
        ),
        False,
    ),
    "relation-in-words": (
        Mistake(
            _doc(tail="staging:\n  - alice is left of bob\n"),
            "invalid-field",
            0,
            0,
            ("left_of",),
        ),
        False,
    ),
    "unknown-pose": (
        Mistake(
            _doc(cast="cast:\n  alice: {reference: alice, pose: pointng}\n"),
            "unknown-pose",
            3,
            0,
            ("did you mean", "pointing"),
        ),
        False,
    ),
    "unknown-expression": (
        Mistake(
            _doc(cast="cast:\n  alice: {reference: alice, expression: happpy}\n"),
            "unknown-expression",
            3,
            0,
            ("did you mean", "happy"),
        ),
        False,
    ),
    "unknown-puppet": (
        Mistake(
            _doc(cast="cast:\n  alice: {reference: alise}\n"),
            "unknown-puppet",
            3,
            0,
            ("did you mean", "alice"),
        ),
        False,
    ),
    # The three that already pass: the document is valid, or the message already says it.
    "a-tab": (
        Mistake(_doc().replace("  - say", "\t- say"), "syntax", 6, 1, ("tab", "spaces")),
        True,
    ),
    "yes-and-no-as-cast-ids": (
        Mistake(
            "panel: {size: [420, 560]}\n"
            "cast: {yes: {reference: alice}, no: {reference: bob}}\n"
            "script:\n  - say: {by: yes, text: Hi}\n",
            None,
        ),
        True,
    ),
    "text-no": (Mistake(_doc(say="{by: alice, text: No}"), None), True),
}


def _check(text: str) -> list[Diagnostic]:
    return diagnose_source(text)


def _param(name: str) -> object:
    _, passes = ROWS[name]
    marks = (
        () if passes else (pytest.mark.xfail(strict=True, raises=AssertionError, reason=STRICT),)
    )
    return pytest.param(name, id=name, marks=marks)


@pytest.mark.parametrize("name", [_param(name) for name in ROWS])
def test_each_mistake_gives_one_finding_that_says_how_to_fix_it(name: str) -> None:
    mistake, _ = ROWS[name]
    found = _check(mistake.text)
    if mistake.rule is None and not mistake.says:
        assert found == []
        return
    assert len(found) == 1, [(f.rule, f.message) for f in found]
    finding = found[0]
    if mistake.rule is not None:
        assert finding.rule == mistake.rule
    message = finding.message.casefold()
    for word in mistake.says:
        assert word.casefold() in message, (word, finding.message)
    assert finding.region is not None
    if mistake.line:
        assert finding.region.start.line == mistake.line
    if mistake.column:
        assert finding.region.start.column == mistake.column


def _messages(findings: Sequence[Diagnostic]) -> list[str]:
    return [finding.message for finding in findings]


def _denied(messages: Sequence[str]) -> list[tuple[str, str]]:
    return [(phrase, message) for message in messages for phrase in DENY if phrase in message]


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="#368: messages in the mistake table still carry library wording",
)
def test_no_message_in_the_mistake_table_carries_a_library_phrase() -> None:
    messages = [m for row, _ in ROWS.values() for m in _messages(_check(row.text))]
    assert messages, "the table must produce messages to scan"
    assert _denied(messages) == []


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="#368: messages for the rule corpus still carry library wording",
)
def test_no_message_for_the_rule_corpus_carries_a_library_phrase() -> None:
    documents = sorted(
        path
        for path in CORPUS.iterdir()
        if path.is_file() and path.name.endswith((".yaml", ".script"))
    )
    assert documents
    messages = [m for path in documents for m in _messages(diagnose_file(path))]
    assert messages, "the corpus must produce messages to scan"
    assert _denied(messages) == []
