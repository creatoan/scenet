"""`scenet check` reports every fault validation finds in a comic script, in one run (#369).

A panel that does not validate is reduced as a YAML panel is: each fault reported, then
deleted from a copy, and what is left checked again, its names too. `build` and the
library still refuse the first fault, with the message they always gave, and that first
finding is the same one, word for word.
"""

import re

import pytest

from scenet.diagnostics import diagnose_script
from scenet.errors import ScriptSyntaxError
from scenet.frontends.script_front import parse_script, parse_script_document

_LATER = pytest.mark.xfail(
    strict=True, raises=AssertionError, reason="#369: a script reports its first fault only"
)

HEAD = "---\ncast: {ALICE: {reference: alice}, BOB: {reference: bob}}\n---\n"

# Line 5 holds PANEL 1's fault, line 11 PANEL 2's.
TWO_PANELS = (
    HEAD
    + "PANEL 1\n@cast: {ALICE: {pose: [x]}}\n\nALICE\nHi.\n\n"
    + "PANEL 2\n@staging: [ALICE left_of ZED]\n\nBOB\nHey.\n"
)


def _found(text: str) -> list[tuple[str, int]]:
    return [
        (item.rule, item.region.start.line if item.region else 0)
        for item in diagnose_script(text)
        if item.level == "error"
    ]


def _messages(text: str) -> list[str]:
    return [item.message for item in diagnose_script(text) if item.level == "error"]


@_LATER
def test_a_fault_in_each_of_two_panels_is_two_findings() -> None:
    assert _found(TWO_PANELS) == [("invalid-field", 5), ("unknown-actor", 11)]


@pytest.mark.parametrize(
    "text",
    [
        TWO_PANELS,
        HEAD + "PANEL 1\n@staging: [ALICE left_of BOB, BOB left_of ALICE]\n\nALICE\nHi.\n",
        HEAD + "PANEL 1\n@cast: {BOB: 5}\n\nALICE\nHi.\n",
    ],
    ids=["two-panels", "a-cycle", "a-member-not-a-mapping"],
)
def test_the_first_finding_is_the_fault_build_refuses_word_for_word(text: str) -> None:
    with pytest.raises(ScriptSyntaxError) as refused:
        parse_script(text)
    first = diagnose_script(text)[0]
    assert first.message == refused.value.detail
    assert first.region is not None
    assert first.region.start.line == refused.value.line
    assert first.path == ()


@_LATER
def test_a_field_fault_does_not_hide_an_unknown_actor_in_its_panel() -> None:
    text = (
        HEAD + "PANEL 1\n@cast: {ALICE: {pose: [x]}}\n@staging: [ALICE left_of ZED]\n\nALICE\nHi.\n"
    )
    assert _found(text) == [("invalid-field", 5), ("unknown-actor", 6)]
    assert "at cast.ALICE.pose:" in _messages(text)[0]
    assert "at staging.0:" in _messages(text)[1]


@_LATER
def test_a_cycle_and_an_unknown_actor_in_one_directive_are_two_findings() -> None:
    text = (
        HEAD
        + "PANEL 1\n@staging: [ALICE left_of BOB, BOB left_of ALICE, ALICE left_of ZED]\n"
        + "\nALICE\nHi.\n"
    )
    assert _found(text) == [("ordering-cycle", 5), ("unknown-actor", 5)]
    cycle, unknown = _messages(text)
    assert "at staging.1:" in cycle
    assert "at staging.2:" in unknown
    assert "'ZED'" in unknown


@_LATER
def test_a_member_deleted_whole_is_still_somebody_beside_an_unknown_actor() -> None:
    text = HEAD + "PANEL 1\n@cast: {BOB: 5}\n@staging: [BOB left_of ZED]\n\nALICE\nHi.\n"
    assert _found(text) == [("invalid-field", 5), ("unknown-actor", 6)]
    assert "'BOB'" not in _messages(text)[1]


def test_a_front_matter_fault_every_panel_inherits_is_one_finding() -> None:
    text = (
        "---\ncast: {ALICE: {reference: alice}}\ncamera: {shot: 5}\n---\n"
        "PANEL 1\n\nALICE\nHi.\n\nPANEL 2\n\nALICE\nHey.\n"
    )
    assert _found(text) == [("invalid-field", 5)]


@_LATER
def test_a_fault_in_a_panel_does_not_hide_the_next_panel_s_unknown_puppet() -> None:
    text = (
        HEAD
        + "PANEL 1\n@cast: {ALICE: {pose: [x]}}\n\nALICE\nHi.\n\n"
        + "PANEL 2\n@cast: {BOB: {reference: nobody}}\n\nBOB\nHey.\n"
    )
    assert [rule for rule, _ in _found(text)] == ["invalid-field", "unknown-puppet"]


@_LATER
def test_a_panel_left_with_a_fault_is_not_also_judged_by_its_names() -> None:
    # The member's pose is cut: what is left, standing, is no fault of the author's.
    text = HEAD + "PANEL 1\n@cast: {ALICE: {pose: [x], expression: nope}}\n\nALICE\nHi.\n"
    assert [rule for rule, _ in _found(text)] == ["invalid-field", "unknown-expression"]


def test_the_document_the_library_reads_still_refuses_the_first_fault() -> None:
    with pytest.raises(ScriptSyntaxError, match=re.escape("in PANEL 1, at cast.ALICE.pose")):
        parse_script_document(TWO_PANELS)


def test_the_same_script_twice_gives_the_same_findings() -> None:
    assert diagnose_script(TWO_PANELS) == diagnose_script(TWO_PANELS)
