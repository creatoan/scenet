"""`scenet check` reports every fault validation finds in a comic script, in one run (#369).

A panel that does not validate is reduced as a YAML panel is: each fault reported, then
deleted from a copy, and what is left checked again, its names too. `build` and the
library still refuse the first fault they meet, with the message they always gave, and
that error is one of the findings, word for word -- not always the first in reading
order, where two faults share a line or one comes before the line `build` meets first.
"""

import json
import re
from pathlib import Path
from typing import Any

import pytest

from scenet import diagnostics
from scenet.cli import main
from scenet.diagnostics import diagnose_file, diagnose_script
from scenet.errors import ScriptSyntaxError
from scenet.frontends.script_front import parse_script, parse_script_document
from scenet.ir import LIMITS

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


def test_a_fault_in_each_of_two_panels_is_two_findings() -> None:
    assert _found(TWO_PANELS) == [("invalid-field", 5), ("unknown-actor", 11)]


@pytest.mark.parametrize(
    "text",
    [
        TWO_PANELS,
        HEAD + "PANEL 1\n@staging: [ALICE left_of BOB, BOB left_of ALICE]\n\nALICE\nHi.\n",
        HEAD + "PANEL 1\n@cast: {BOB: 5}\n\nALICE\nHi.\n",
        "---\ncast: {ANA: {figure: ana}}\n---\n"
        + "PANEL 1\n@cast: {ANA: {figure: ana, pose: pointing}}\nANA\nHi.\n\n"
        + "PANEL 2\n@cast: {ANA: {figure: ana, facing: up}}\nANA\nHey.\n",
        # Two faults on one line, and a fault on a line before the one `build` meets first:
        # its error is still among the findings, though not the first.
        HEAD + "PANEL 1\n@cast: {ALICE: {pose: [x], expression: [y]}}\n\nALICE\nHi.\n",
        HEAD + "PANEL 1\n@camera: {shot: 5, angle: 7}\n\nALICE\nHi.\n",
        HEAD
        + "PANEL 1\n@staging: [ALICE left_of BOB, BOB left_of ALICE]\n@cast: {BOB: {facing: up}}\n"
        + "\nALICE\nHi.\n",
    ],
    ids=[
        "two-panels",
        "a-cycle",
        "a-member-not-a-mapping",
        "a-fault-normalising-finds",
        "two-faults-on-one-line",
        "two-camera-faults",
        "a-cycle-above-a-field-fault",
    ],
)
def test_the_error_build_raises_is_one_of_the_findings_word_for_word(text: str) -> None:
    """Its message and its line, word for word. The path is left out on purpose: `build`'s
    error carries none, where `check`'s finding names its panel and the field."""
    with pytest.raises(ScriptSyntaxError) as refused:
        parse_script(text)
    said = [
        (item.message, item.region.start.line if item.region else 0)
        for item in diagnose_script(text)
    ]
    assert (refused.value.detail, refused.value.line) in said


def test_a_field_fault_does_not_hide_an_unknown_actor_in_its_panel() -> None:
    text = (
        HEAD + "PANEL 1\n@cast: {ALICE: {pose: [x]}}\n@staging: [ALICE left_of ZED]\n\nALICE\nHi.\n"
    )
    assert _found(text) == [("invalid-field", 5), ("unknown-actor", 6)]
    assert "at cast.ALICE.pose:" in _messages(text)[0]
    assert "at staging.0:" in _messages(text)[1]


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


def test_a_member_deleted_whole_is_still_somebody_beside_an_unknown_actor() -> None:
    text = HEAD + "PANEL 1\n@cast: {BOB: 5}\n@staging: [BOB left_of ZED]\n\nALICE\nHi.\n"
    assert _found(text) == [("invalid-field", 5), ("unknown-actor", 6)]
    assert "names unknown actor 'ZED' as object;" in _messages(text)[1]


def test_a_front_matter_fault_every_panel_inherits_is_one_finding() -> None:
    text = (
        "---\ncast: {ALICE: {reference: alice}}\ncamera: {shot: 5}\n---\n"
        "PANEL 1\n\nALICE\nHi.\n\nPANEL 2\n\nALICE\nHey.\n"
    )
    assert _found(text) == [("invalid-field", 5)]


FACING_UP_TWICE = (
    HEAD
    + "PANEL 1\n@cast: {BOB: {facing: up}}\n\nALICE\nHi.\n\n"
    + "PANEL 2\n@cast: {BOB: {facing: up}}\n\nALICE\nHey.\n"
)


def _errors(text: str) -> list[diagnostics.Diagnostic]:
    return [item for item in diagnose_script(text) if item.level == "error"]


def test_one_fault_written_in_two_panels_is_two_findings_at_two_paths() -> None:
    first, second = _errors(FACING_UP_TWICE)
    assert (first.path, second.path) == (
        ("panels", "1", "cast", "BOB", "facing"),
        ("panels", "2", "cast", "BOB", "facing"),
    )
    assert first.fingerprint() != second.fingerprint()


def test_blank_lines_above_a_panel_move_its_finding_s_line_not_its_fingerprint() -> None:
    before = _errors(FACING_UP_TWICE)[1]
    after = _errors(FACING_UP_TWICE.replace("PANEL 2", "\n\n\nPANEL 2"))[1]
    assert after.path == before.path
    assert after.region is not None
    assert before.region is not None
    assert after.region.start.line == before.region.start.line + 3
    assert after.fingerprint() == before.fingerprint()


def test_a_front_matter_fault_two_panels_inherit_names_no_panel_in_its_path() -> None:
    text = (
        "---\ncast: {ALICE: {reference: alice}}\ncamera: {shot: 5}\n---\n"
        "PANEL 1\n\nALICE\nHi.\n\nPANEL 2\n\nALICE\nHey.\n"
    )
    (only,) = _errors(text)
    assert only.path == ("camera", "shot")


def test_a_fault_in_a_panel_does_not_hide_the_next_panel_s_unknown_puppet() -> None:
    text = (
        HEAD
        + "PANEL 1\n@cast: {ALICE: {pose: [x]}}\n\nALICE\nHi.\n\n"
        + "PANEL 2\n@cast: {BOB: {reference: nobody}}\n\nBOB\nHey.\n"
    )
    assert [rule for rule, _ in _found(text)] == ["invalid-field", "unknown-puppet"]


def test_a_reduced_panel_is_still_judged_by_the_names_left_in_it() -> None:
    # The member's pose is cut, and standing is no fault of the author's; the expression
    # left in it, which no puppet has, is.
    text = HEAD + "PANEL 1\n@cast: {ALICE: {pose: [x], expression: nope}}\n\nALICE\nHi.\n"
    assert [rule for rule, _ in _found(text)] == ["invalid-field", "unknown-expression"]


def test_a_fault_normalising_finds_does_not_hide_the_next_panel_s() -> None:
    text = (
        "---\ncast: {ANA: {figure: ana}}\n---\n"
        "PANEL 1\n@cast: {ANA: {figure: ana, pose: pointing}}\nANA\nHi.\n\n"
        "PANEL 2\n@cast: {ANA: {figure: ana, facing: up}}\nANA\nHey.\n"
    )
    found = [item for item in diagnose_script(text) if item.rule == "conflicting-cast"]
    assert [item.message.split(":")[0:2] for item in found] == [
        ["line 5", " in PANEL 1"],
        ["line 10", " in PANEL 2"],
    ]


def test_letters_are_not_judged_against_a_face_a_fault_took_away() -> None:
    # The font cut, the default face cannot draw these: the cut's doing, not the author's.
    text = HEAD + "PANEL 1\n@lettering: {font: [5]}\n\nALICE\n\u65e5\u672c\n"
    assert _found(text) == [("invalid-field", 5)]


def test_figures_are_not_judged_once_a_fault_took_their_picture_away() -> None:
    text = "---\ncast: {ANA: {figure: ana}}\n---\nPANEL 1\n@setting: {image: [x]}\n\nANA\nHi.\n"
    assert _found(text) == [("invalid-field", 5)]


def test_a_stand_in_for_a_member_deleted_whole_is_not_judged_by_its_puppet() -> None:
    # BOB stands in as a copy of ALICE's puppet, which is unknown: said of ALICE, once.
    text = (
        "---\ncast: {ALICE: {reference: nobody}, BOB: {reference: bob}}\n---\n"
        "PANEL 1\n@cast: {BOB: 5}\n\nALICE\nHi.\n\nBOB\nHey.\n"
    )
    found = [(item.rule, item.path) for item in diagnose_script(text)]
    assert found == [
        ("unknown-puppet", ("cast", "ALICE", "reference")),
        ("invalid-field", ("panels", "1", "cast", "BOB")),
    ]


def test_the_front_matter_is_read_once_however_many_panels_do_not_validate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Once a panel made a script of many refused panels quadratic in its size.
    reads: list[str] = []
    real = diagnostics._script_front_matter  # pyright: ignore[reportPrivateUsage] -- what is counted

    def counted(text: str) -> tuple[str, dict[str, Any]]:
        reads.append(text)
        return real(text)

    monkeypatch.setattr(diagnostics, "_script_front_matter", counted)
    panel = "PANEL {}\n@cast: {{ALICE: {{pose: [x]}}}}\n\nALICE\nHi.\n\n"

    def read(count: int) -> int:
        reads.clear()
        found = diagnose_script(HEAD + "".join(panel.format(n) for n in range(1, count + 1)))
        assert len(found) == count
        return len(reads)

    assert read(40) == read(1)


@pytest.mark.parametrize(
    ("body", "where"),
    [
        ("PANEL 1\n@camera: {shot: 3, angle: 4}\n", "camera.shot"),
        ("PANEL 1\n" + "ALICE: Hi.\n" * (LIMITS.events_per_panel + 1), "script"),
    ],
    ids=["two on one line", "of the whole script"],
)
def test_the_library_refuses_the_first_written(body: str, where: str) -> None:
    with pytest.raises(ScriptSyntaxError, match=f"in PANEL 1, at {re.escape(where)}: "):
        parse_script_document(HEAD + body)


def test_the_document_the_library_reads_still_refuses_the_first_fault() -> None:
    with pytest.raises(ScriptSyntaxError, match=re.escape("in PANEL 1, at cast.ALICE.pose")):
        parse_script_document(TWO_PANELS)


def test_the_same_script_twice_gives_the_same_findings() -> None:
    assert diagnose_script(TWO_PANELS) == diagnose_script(TWO_PANELS)


#: PANEL 1's first cue, on line 5, is too long, so a check deletes it and reads the rest; the
#: kanji is in the second cue, on line 8.
CUT_ABOVE_A_KANJI = HEAD + "PANEL 1\nALICE\n" + "word " * 401 + "\n\nBOB\nSecond 漢 line.\n"


def test_a_missing_glyph_below_a_cut_cue_is_at_its_own_cue(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A check that deletes a cue still says where the later ones are written: a finding with
    the file's name is read back to the script as one without is."""
    script = tmp_path / "page.script"
    script.write_text(CUT_ABOVE_A_KANJI, encoding="utf-8")
    assert main(["check", str(script)]) == 1
    (said,) = [line for line in capsys.readouterr().err.splitlines() if "missing-glyph" in line]
    assert said.startswith(f"{script}:8:1: missing-glyph: ")

    assert main(["check", "--format", "sarif", str(script)]) == 1
    (result,) = [
        item
        for item in json.loads(capsys.readouterr().out)["runs"][0]["results"]
        if item["ruleId"] == "scenet/missing-glyph"
    ]
    where = result["locations"][0]["physicalLocation"]
    assert where["artifactLocation"]["uri"].endswith("page.script")
    assert (where["region"]["startLine"], where["region"]["startColumn"]) == (8, 1)
    (named,) = [item for item in diagnose_file(script) if item.rule == "missing-glyph"]
    assert (named.path, named.source) == (("panels", "1", "script", 1, "say", "text"), script)
