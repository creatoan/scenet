"""A finding in a comic script names its panel, at a path of a scene's shape (#617).

A script's paths began with the panel's label, `("1", "cast", ...)`. A label is free text, so
`PANEL cast` gave the path of the front matter's own `cast`, and nothing could tell the two
apart: a panel is under `panels`, as in a scene, and what is not under it is in no panel.
"""

import json
from pathlib import Path
from typing import Any

import pytest

import scenet
from scenet.cli import main
from scenet.diagnostics import Diagnostic, diagnose_script, to_sarif
from scenet.errors import ScenetError
from scenet.frontends.positions import Origins
from scenet.frontends.script_front import parse_script_ir

pytest.importorskip("mcp")

from scenet import mcp

FRONT = "---\ncast: {ALICE: {reference: alice}, BOB: {reference: bob}}\n---\n"


def _checked(text: str) -> list[tuple[str, tuple[str | int, ...], str | None]]:
    return [(item.rule, item.path, item.panel) for item in diagnose_script(text, deep=True)]


def _raised(text: str) -> ScenetError:
    with pytest.raises(ScenetError) as caught:
        scenet.compile(text, syntax="script")
    return caught.value


def _agree(text: str, rule: str, path: tuple[str | int, ...], panel: str | None) -> None:
    """`check` finds this alone, and `compile` raises it, at the same path and panel."""
    assert _checked(text) == [(rule, path, panel)]
    exc = _raised(text)
    assert (exc.rule, exc.loc) == (rule, path)
    assert [(item.rule, item.path, item.panel) for item in exc.findings] == [(rule, path, panel)]


class TestCheckAndCompileAgree:
    @pytest.mark.parametrize("label", ["1", "cast", "panels", "script"])
    def test_a_fault_resolving_a_panel(self, label: str):
        """Whatever the label: `PANEL cast` is not the front matter's `cast`."""
        text = f"{FRONT}PANEL {label}\n@cast: {{BOB: {{pose: nope}}}}\nALICE\nHi.\nBOB\nHo.\n"
        _agree(text, "unknown-pose", ("panels", label, "cast", "BOB", "pose"), label)

    @pytest.mark.parametrize("label", ["1", "cast"])
    def test_a_fault_validating_a_panel(self, label: str):
        """The error had a line and neither a path nor a panel, where `check` had both."""
        text = f"{FRONT}PANEL {label}\n@cast: {{BOB: {{facing: up}}}}\nBOB\nHo.\n"
        _agree(text, "invalid-field", ("panels", label, "cast", "BOB", "facing"), label)
        assert _raised(text).panel == label

    def test_a_panel_that_writes_the_front_matter_s_value_again(self):
        front = FRONT.removesuffix("---\n") + "camera: {shot: huge}\n---\n"
        text = f"{front}PANEL 1\n@camera: {{shot: vast}}\nALICE\nHi.\n"
        _agree(text, "invalid-field", ("panels", "1", "camera", "shot"), "1")

    def test_a_relation_a_panel_stages(self):
        text = f"{FRONT}PANEL 1\n@staging: [ALICE sideways of BOB]\nALICE\nHi.\nBOB\nHo.\n"
        _agree(text, "invalid-field", ("panels", "1", "staging", 0), "1")

    def test_a_relation_a_panel_stages_over_the_front_matter_s(self):
        front = FRONT.removesuffix("---\n") + "staging: [ALICE left_of BOB]\n---\n"
        text = f"{front}PANEL 1\n@staging: [ALICE sideways of BOB]\nALICE\nHi.\nBOB\nHo.\n"
        _agree(text, "invalid-field", ("panels", "1", "staging", 0), "1")
        assert _raised(text).panel == "1"

    def test_a_speaker_nobody_cast(self):
        text = f"{FRONT}PANEL 1\nCARL\nHi.\n"
        _agree(text, "unknown-actor", ("panels", "1", "script", 0, "say", "by"), "1")

    def test_an_over_that_names_no_panel_to_be_over(self):
        text = f"{FRONT}PANEL 1\n@over: 1\nALICE\nHi.\n"
        _agree(text, "composition", ("panels", "1", "over"), "1")

    def test_a_panel_named_by_its_page(self):
        text = f"{FRONT}PAGE 1\n\nPANEL 1\nALICE\nHi.\n\nPAGE 2\n\nPANEL 1\n@over: 9\nALICE\nHi.\n"
        _agree(text, "composition", ("panels", "2-1", "over"), "2-1")


class TestTheFrontMatterIsInNoPanel:
    @pytest.mark.parametrize(
        ("written", "path"),
        [
            ("camera: {shot: huge}", ("camera", "shot")),
            ("staging: [ALICE sideways of BOB]", ("staging", 0)),
            # The first is about somebody the panel does not draw, and is gone from it.
            ("staging: [EVE left of BOB, ALICE sideways of BOB]", ("staging", 1)),
        ],
    )
    @pytest.mark.parametrize("label", ["1", "camera", "staging"])
    def test_a_fault_validating_what_the_panels_inherit(
        self, label: str, written: str, path: tuple[str | int, ...]
    ):
        front = FRONT.replace("BOB:", "EVE: {reference: alice}, BOB:")
        front = front.removesuffix("---\n") + f"{written}\n---\n"
        _agree(f"{front}PANEL {label}\nALICE\nHi.\nBOB\nHo.\n", "invalid-field", path, None)

    def test_an_actor_no_puppet_has(self):
        """Beside a panel called `cast`, which has the same fault of its own."""
        text = (
            "---\ncast: {BOB: {reference: nobody}, ALICE: {reference: alice}}\n---\n"
            "PANEL cast\n@cast: {ALICE: {reference: nobody}}\nALICE\nHi.\nBOB\nHo.\n"
        )
        assert _checked(text) == [
            ("unknown-puppet", ("cast", "BOB", "reference"), None),
            ("unknown-puppet", ("panels", "cast", "cast", "ALICE", "reference"), "cast"),
        ]

    def test_a_page_is_in_no_panel(self):
        text = f"{FRONT}PAGE ONE (TWO PANELS)\n\nPANEL 1\nALICE\nHi.\n"
        assert _checked(text) == [("panel-count", ("page", "1", 0), None)]


@pytest.mark.parametrize(
    ("declared", "written", "writer"),
    [
        ({"cast": {"A": {}}}, {}, None),
        ({"cast": {"A": {}}}, {"cast": {"A": {}}}, "1"),
        ({}, {"cast": {"A": {}}}, "1"),
        # Written nowhere, as a field that is missing is: not the front matter's.
        ({}, {}, "1"),
    ],
)
def test_the_front_matter_s_own_is_what_it_alone_writes(
    declared: dict[str, Any], written: dict[str, Any], writer: str | None
):
    origins = Origins(shared=declared, panels={"1": written}, written={"1": written})
    assert origins.writer("1", ("cast", "A")) == writer


@pytest.mark.parametrize(
    "panel",
    [
        pytest.param("EVE (O.S.)\nHm.\n\nBOB\nHo.\n", id="off panel"),
        pytest.param("@cast: {EVE: null}\nBOB\nHo.\n", id="left out"),
    ],
)
def test_a_relation_no_longer_applying_is_at_its_entry_in_the_front_matter_s_list(panel: str):
    """The second as written, the first being about nobody the panel draws."""
    text = (
        "---\ncast: {EVE: {reference: alice}, CARL: {reference: bob}, BOB: {reference: bob}}\n"
        f"staging: [CARL left_of BOB, EVE left_of BOB]\n---\nPANEL 1\n{panel}"
    )
    assert _checked(text) == [("dropped-relation", ("panels", "1", "staging", 1), "1")]


#: A cue with nothing said under it, in the second panel: a note, so the script compiles.
NOTED = f"{FRONT}PANEL 1\nALICE\nHi.\n\nPANEL 2\nBOB\nHo.\n\nALICE\n"


class TestEveryReportNamesThePanel:
    def test_the_note(self):
        ((rule, path, panel),) = _checked(NOTED)
        assert (rule, path[:2], panel) == ("looks-like-dialogue", ("panels", "2"), "2")
        (note,) = scenet.compile(NOTED, syntax="script").notes
        assert (note.path, note.panel) == (path, "2")

    def test_mcp_files_it_under_its_panel(self):
        report = mcp.compile_panel(NOTED, syntax="script")
        assert report.notes == []
        assert [[note.rule for note in panel.notes] for panel in report.panels] == [
            [],
            ["scenet/looks-like-dialogue"],
        ]

    def test_the_text(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]):
        path = tmp_path / "a.script"
        path.write_text(NOTED, encoding="utf-8")
        assert main(["check", str(path)]) == 0
        assert ": note: looks-like-dialogue: [panel 2] line 12: " in capsys.readouterr().err

    def test_sarif(self):
        document = to_sarif(diagnose_script(NOTED))
        (result,) = json.loads(json.dumps(document))["runs"][0]["results"]
        assert result["locations"][0]["logicalLocations"] == [
            {"name": "2", "fullyQualifiedName": "panels.2", "kind": "object"}
        ]


def test_a_word_count_is_the_panel_s():
    text = f"{FRONT}PANEL 1\nALICE\n{'word ' * 60}\n"
    assert _checked(text) == [
        ("word-limit", ("panels", "1", "script"), "1"),
        ("word-limit", ("panels", "1", "script", 0, "say", "text"), "1"),
    ]


def test_a_document_says_where_a_script_panel_is():
    assert parse_script_ir(f"{FRONT}PANEL 1\nALICE\nHi.\n").path_to("1") == ("panels", "1")


def test_two_panels_with_one_fault_are_two_alerts():
    fault = "@cast: {BOB: {pose: nope}}\nBOB\nHo.\n"
    found: list[Diagnostic] = diagnose_script(f"{FRONT}PANEL 1\n{fault}\nPANEL 2\n{fault}")
    assert [item.panel for item in found] == ["1", "2"]
    assert len({item.fingerprint() for item in found}) == 2
