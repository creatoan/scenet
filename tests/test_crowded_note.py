"""The note a crowded panel gives, end to end: what it says, and that check and build agree."""

from pathlib import Path

import pytest
import yaml

import scenet
from scenet.diagnostics import diagnose_source
from scenet.errors import BalloonPlacementError
from scenet.pipeline import _crowded_note
from scenet.solve.balloons import SMALLEST_TYPE, Crowding
from tests.invariants import assert_letters_are_inside, clear_paper

RULE = "crowded-lettering"
DOCUMENTS: dict[str, str] = yaml.safe_load(
    Path(__file__).with_name("crowded_panels.yaml").read_text(encoding="utf-8")
)

#: The clear paper left round the letters by the least margin, in ems.
LEAST_PAPER = 0.08


def _panel(size: str, *, lettering: str = "", kind: str = "shout") -> str:
    return (
        f"panel: {{size: [{size}]}}\n{lettering}camera: {{shot: close_up}}\n"
        "cast: {alice: {reference: alice}}\n"
        f"script: [{{say: {{by: alice, kind: {kind}, "
        'text: "Nobody told me that the last train had already gone!"}}]\n'
    )


def _notes(source: str) -> list[str]:
    result = scenet.compile_panel(source)
    return [str(note.message) for note in result.notes if note.rule == RULE]


class TestWhatItSays:
    def test_nothing_when_the_lettering_fits(self):
        assert _notes(_panel("1600, 900")) == []

    def test_what_was_given_up_and_what_to_do(self):
        (said,) = _notes(_panel("600, 600"))
        assert said == (
            "the lettering did not fit as it is normally set, so it is set with other line "
            "breaks, less margin and type of 16.8 units instead of 21; use fewer words or a "
            "wider panel"
        )

    @pytest.mark.parametrize(
        ("crowding", "given_up"),
        [
            (Crowding(rebroken=True), "other line breaks"),
            (Crowding(packed=True), "its boxes packed together"),
            (Crowding(packed=True, tightened=True), "its boxes packed together and less margin"),
            (Crowding(type_size=(24.5, 35.0)), "type of 24.5 units instead of 35"),
            (Crowding(struck=True), "words drawn over by a tail or a burst"),
            (
                Crowding(tightened=True, struck=True),
                "less margin and words drawn over by a tail or a burst",
            ),
            (
                Crowding(rebroken=True, packed=True, tightened=True, type_size=(15.75, 21.0)),
                "other line breaks, its boxes packed together, less margin and type of 15.75 "
                "units instead of 21",
            ),
        ],
    )
    def test_it_names_only_what_was_done(self, crowding: Crowding, given_up: str):
        (note,) = _crowded_note(crowding)
        assert f"so it is set with {given_up}; use" in note.message

    def test_a_written_size_is_not_said_to_be_smaller(self):
        source = _panel("1000, 800", lettering="lettering: {size: 24}\n")
        assert scenet.compile_panel(source).core.balloons[0].font_size == 24.0
        (said,) = _notes(source)
        assert "with other line breaks; use" in said


class TestCheckAndBuildAgree:
    def test_on_a_panel_that_gives_way(self):
        source = _panel("600, 600")
        assert _notes(source)
        found = diagnose_source(source, deep=True)
        assert [item.rule for item in found if item.level == "error"] == []

    def test_on_a_written_size_with_no_room(self):
        source = _panel("600, 600", lettering="lettering: {size: 24}\n")
        with pytest.raises(BalloonPlacementError) as caught:
            scenet.compile_panel(source)
        found = diagnose_source(source, deep=True)
        assert [item.message for item in found if item.level == "error"] == [str(caught.value)]


@pytest.mark.parametrize("name", DOCUMENTS)
class TestWhatAReleaseAcceptedIsAccepted:
    """Documents 0.17 drew: random words, most with letters across the line then."""

    def test_and_is_set_to_be_read(self, name: str):
        for panel in scenet.compile(DOCUMENTS[name], syntax="yaml").panels.values():
            core = panel.core
            assert_letters_are_inside(core)
            tightened = any("less margin" in note.message for note in panel.notes)
            for balloon in core.balloons:
                assert clear_paper(core, balloon) >= (LEAST_PAPER if tightened else 0.4)
            for item in (*core.balloons, *core.captions):
                assert item.font_size >= SMALLEST_TYPE

    def test_and_a_deep_check_finds_no_fault(self, name: str):
        found = diagnose_source(DOCUMENTS[name], deep=True)
        assert [item.rule for item in found if item.level == "error"] == []


def test_every_one_of_them_gives_way():
    """Or the two above would say nothing of it."""
    for name, text in DOCUMENTS.items():
        panels = scenet.compile(text, syntax="yaml").panels.values()
        assert any(note.rule == RULE for panel in panels for note in panel.notes), name
