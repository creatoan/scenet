"""An unknown key is said in Scenet's own words, at the key, with what was allowed (#368, A2b).

One pre-pass words it (`errors_of`), so `check`, `build`, a comic script's front matter and
MCP agree; the finding is placed at the key and never changes its path, which is what its
fingerprint is made of.
"""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from scenet import PanelIR
from scenet.cli import main
from scenet.compose import keys_at
from scenet.diagnostics import (
    Diagnostic,
    _once_at_the_default,
    diagnose,
    to_sarif,
)
from scenet.frontends.common import errors_of, pointed_at, unknown_key
from scenet.frontends.positions import KEY
from scenet.mcp import _finding
from scenet.safe_yaml import echo

HEAD = "panel: {size: [420, 560]}\n"


def _cast(member: str) -> str:
    cast = f"cast:\n  alice: {{reference: alice, {member}}}\n"
    return f"{HEAD}{cast}script:\n  - say: {{by: alice, text: Hi}}\n"


def diagnose_yaml(text: str) -> list[Diagnostic]:
    return diagnose(text, syntax="yaml")


def _start(found: Diagnostic) -> tuple[int, int]:
    assert found.region is not None
    return (found.region.start.line, found.region.start.column)


def _end(found: Diagnostic) -> tuple[int, int]:
    assert found.region is not None
    return (found.region.end.line, found.region.end.column)


def _only(text: str, syntax: str = "yaml") -> Diagnostic:
    (found,) = diagnose(text, syntax=syntax)
    return found


class TestTheWords:
    def test_a_near_key_is_one_the_author_is_asked_about(self):
        found = _only(_cast("pos: pointing"))
        assert found.message == "unknown key 'pos'; did you mean 'pose'?"
        assert found.suggestion == "pose"

    def test_a_key_that_is_near_nothing_lists_what_is_taken_here(self):
        found = _only(_cast("colour: red"))
        assert found.message == (
            "unknown key 'colour'; the keys here are reference, pose, expression, marks, at, "
            "facing, figure"
        )
        assert found.suggestion is None

    def test_a_long_set_is_listed_to_twenty_and_says_how_many_more(self):
        names = tuple(f"key{index:02}" for index in range(25))
        said = unknown_key("colour", names, None)
        assert (
            said == f"unknown key 'colour'; the keys here are {', '.join(names[:20])}, and 5 more"
        )

    def test_a_mapping_that_takes_no_keys_says_so(self):
        assert unknown_key("a", (), None) == "unknown key 'a'; nothing is written here as a key"

    def test_no_set_is_known(self):
        assert unknown_key("a", None, None) == "unknown key 'a'"

    def test_what_is_taken_is_what_the_language_declares_in_its_order(self):
        found = _only(_cast("colour: red"))
        assert found.allowed == keys_at(("cast", "alice"))

    def test_a_key_written_in_full_case_is_suggested(self):
        assert _only(_cast("Pose: pointing")).suggestion == "pose"

    def test_a_long_key_is_cut_in_the_message(self):
        found = _only(_cast("k" * 500 + ": 1"))
        assert "k" * 500 not in found.message
        assert len(found.message) < 500

    def test_a_scene_panel_may_be_drawn_over_another(self):
        found = _only("panels:\n  a: {ovre: b}\n")
        assert found.suggestion == "over"
        assert "over" in (found.allowed or ())

    def test_a_key_that_was_required_is_the_one_meant(self):
        # `referense` is near `reference`, which this member lacks: one finding, not two.
        found = _only(f"{HEAD}cast:\n  alice: {{referense: alice}}\n")
        assert found.rule == "unknown-key"
        assert found.suggestion == "reference"
        assert "reference" in found.message

    def test_speaker_is_written_for_by(self):
        cast = "cast:\n  alice: {reference: alice}\n"
        found = _only(f"{HEAD}{cast}script:\n  - say: {{speaker: alice, text: Hi}}\n")
        assert found.suggestion == "by"


class TestACoordinateHint:
    @pytest.mark.parametrize("key", ["x", "y", "position", "width", "height"])
    def test_on_a_cast_member(self, key: str):
        found = _only(_cast(f"{key}: 10"))
        assert found.message == (
            f"unknown key '{key}': Scenet takes no coordinates; use `at:` or `prefer:`"
        )

    @pytest.mark.parametrize("key", ["x", "y", "position", "width", "height"])
    def test_on_a_script_entry(self, key: str):
        cast = "cast:\n  alice: {reference: alice}\n"
        text = f"{HEAD}{cast}script:\n  - say: {{by: alice, text: Hi, {key}: 1}}\n"
        assert "Scenet takes no coordinates" in _only(text).message

    @pytest.mark.parametrize("where", ["panel", "page"])
    @pytest.mark.parametrize("key", ["width", "height"])
    def test_a_size_under_panel_or_page_says_how_to_write_one(self, where: str, key: str):
        text = (
            f"{where}: {{size: [420, 560], {key}: 10}}\n"
            if where == "panel"
            else f"panels: {{a: {{}}}}\npage: {{{key}: 10}}\n"
        )
        found = diagnose_yaml(text)
        assert any("size: [width, height]" in item.message for item in found), found

    def test_a_coordinate_hint_is_no_suggestion(self):
        assert _only(_cast("x: 10")).suggestion is None


class TestAtTheKey:
    def test_the_region_starts_at_the_key_not_its_value(self):
        found = _only(_cast("pos: pointing"))
        assert _start(found) == (3, 29)
        assert _end(found) == (3, 32)  # the end of `pos`

    def test_the_path_still_ends_at_the_key_never_after_it(self):
        found = _only(_cast("pos: pointing"))
        assert found.path == ("cast", "alice", "pos")

    def test_a_default_beside_panels_is_at_its_key(self):
        found = _only("script:\n  - say: {by: a, text: Hi}\npanels:\n  p: {}\n")
        assert found.rule == "unknown-key"
        assert _start(found) == (1, 1)

    def test_a_document_key_on_a_panel_is_at_its_key(self):
        found = _only("panels:\n  a: {scenet: '0.15'}\n")
        assert found.rule == "unknown-key"
        assert _start(found) == (2, 7)

    def test_a_script_front_matter_description_is_at_its_key(self):
        text = (
            "---\ndescription: Two people\ncast: {A: {reference: alice}}\n---\nPANEL 1\n\nA\nHi.\n"
        )
        found = _only(text, "script")
        assert found.rule == "unknown-key"
        assert _start(found) == (2, 1)

    def test_a_script_front_matter_cast_member_key_is_at_its_key(self):
        text = "---\ncast: {A: {reference: alice, pos: pointing}}\n---\nPANEL 1\n\nA\nHi.\n"
        found = _only(text, "script")
        assert found.rule == "unknown-key"
        assert found.message.endswith("unknown key 'pos'; did you mean 'pose'?")
        assert _start(found)[1] == 30

    def test_pointed_at_adds_the_key_for_an_unknown_key_only(self):
        assert pointed_at("unknown-key", ("cast", "a", "pos")) == ("cast", "a", "pos", KEY)
        assert pointed_at("invalid-field", ("cast", "a", "pos")) == ("cast", "a", "pos")
        assert pointed_at("unknown-key", ()) == ()
        assert pointed_at("unknown-key", ("script", 0)) == ("script", 0)
        assert pointed_at("unknown-key", ("a", KEY)) == ("a", KEY)

    def test_a_fingerprint_is_made_of_the_path_so_it_does_not_move(self):
        found = _only(_cast("pos: pointing"))
        assert (
            found.fingerprint()
            == Diagnostic(
                rule="unknown-key", message="x", path=("cast", "alice", "pos")
            ).fingerprint()
        )


class TestWhatIsSaid:
    def test_the_fields_are_set_on_the_finding(self):
        found = _only(_cast("pos: pointing"))
        assert found.allowed == keys_at(("cast", "alice"))
        assert found.suggestion == "pose"
        assert found.suggestion in (found.allowed or ())

    def test_sarif_says_both(self):
        result = to_sarif([_only(_cast("pos: pointing"))])["runs"][0]["results"][0]
        assert result["properties"]["suggestion"] == "pose"
        assert result["properties"]["allowed"] == list(keys_at(("cast", "alice")) or ())

    def test_mcp_says_both(self):
        said = _finding(_only(_cast("pos: pointing")))
        assert said.suggestion == "pose"
        assert said.allowed == list(keys_at(("cast", "alice")) or ())

    def test_a_long_key_is_cut_in_what_sarif_and_mcp_say_of_it(self):
        long = "k" * 500
        found = Diagnostic(rule="unknown-key", message="m", allowed=(long, "b"), suggestion=long)
        said = _finding(found)
        assert said.suggestion is not None
        assert len(said.suggestion) < 100
        assert all(len(entry) < 100 for entry in said.allowed or ())
        assert said.suggestion in (said.allowed or [])
        properties = to_sarif([found])["runs"][0]["results"][0]["properties"]
        assert properties["suggestion"] == said.suggestion
        assert properties["allowed"] == said.allowed

    def test_a_suggestion_that_is_not_allowed_is_not_kept(self):
        assert (
            Diagnostic(rule="unknown-key", message="m", allowed=("a",), suggestion="b").suggestion
            is None
        )


class TestOneRuleEverywhere:
    @pytest.mark.parametrize(
        ("name", "text"),
        [
            ("a.panel.yaml", _cast("pos: pointing")),
            ("a.panel.yaml", _cast("x: 10")),
            ("a.panel.yaml", "camra: {shot: close_up}\n"),
            ("a.scene.yaml", "panels:\n  one: {camra: {shot: close_up}}\n"),
            ("a.scene.yaml", "camra: {shot: close_up}\npanels: {one: {}, two: {}}\n"),
            ("a.scene.yaml", "pagee: {size: [100, 100]}\npanels: {one: {}, two: {}}\n"),
            ("a.json", json.dumps({"camra": {}})),
        ],
    )
    def test_build_says_what_check_says_at_the_same_place(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str, text: str
    ):
        path = tmp_path / name
        path.write_text(text, encoding="utf-8")
        assert main(["check", str(path)]) == 1
        checked = capsys.readouterr().err.splitlines()
        assert main(["build", str(path), "-o", f"{tmp_path}/out/"]) == 1
        built = capsys.readouterr().err.splitlines()
        assert built
        assert [line.removeprefix("scenet: ") for line in built] == [
            line for line in checked if line in {entry.removeprefix("scenet: ") for entry in built}
        ]
        assert "Extra inputs" not in "".join(built)

    def test_a_scene_default_found_by_every_panel_keeps_what_it_said(self):
        found = diagnose_yaml("camra: {shot: close_up}\npanels: {one: {}, two: {}}\n")
        (item,) = [entry for entry in found if entry.rule == "unknown-key"]
        assert item.suggestion == "camera"
        assert "camera" in (item.allowed or ())

    def test_panels_that_do_not_agree_on_what_is_allowed_say_none(self):
        first = Diagnostic(
            rule="unknown-key", message="m", path=("k",), allowed=("a", "b"), suggestion="a"
        )
        other = Diagnostic(rule="unknown-key", message="m", path=("k",), allowed=("a", "c"))
        (merged,) = _once_at_the_default([(first, "one"), (other, "two")])
        assert (merged.allowed, merged.suggestion) == (None, None)
        (same,) = _once_at_the_default([(first, "one"), (first, "two")])
        assert (same.allowed, same.suggestion) == (("a", "b"), "a")


class TestWhatIsLeftAlone:
    def test_without_a_model_the_message_is_the_librarys(self):
        # What is read from disk -- an asset, a Core file -- is never worded from the keys.
        with pytest.raises(ValidationError) as caught:
            PanelIR.model_validate({"cmaera": {}})
        (error,) = errors_of(caught.value)
        assert error["msg"] == "Extra inputs are not permitted"
        (worded,) = errors_of(caught.value, model=PanelIR)
        assert worded["msg"].startswith("unknown key 'cmaera'")


class TestTheTopOfAScene:
    """A key beside `panels:` is judged against what a scene's top takes, not a panel's."""

    SCENE = "panels: {one: {}, two: {}}\n"

    def _top(self, key: str) -> Diagnostic:
        (found,) = [
            item for item in diagnose_yaml(f"{key}: 1\n{self.SCENE}") if item.rule == "unknown-key"
        ]
        return found

    def test_a_misspelt_page_is_page_not_panel(self):
        found = _only(f"pagee: {{size: [100, 100]}}\n{self.SCENE}")
        assert found.suggestion == "page"
        assert found.message == "unknown key 'pagee'; did you mean 'page'?"

    def test_a_misspelt_direction_is_direction(self):
        assert self._top("directon").suggestion == "direction"

    def test_a_misspelt_defaults_is_defaults(self):
        assert self._top("defualts").suggestion == "defaults"

    @pytest.mark.parametrize("key", ["direction", "page", "pages", "panels", "scenet", "defaults"])
    def test_what_a_scene_takes_is_allowed(self, key: str):
        assert key in (self._top("colour").allowed or ())

    @pytest.mark.parametrize("key", ["script", "description", "over"])
    def test_what_only_a_panel_takes_is_not(self, key: str):
        assert key not in (self._top("colour").allowed or ())

    def test_over_beside_panels_is_not_a_key_here(self):
        found = self._top("over")
        assert "over" not in (found.allowed or ())
        assert found.message.startswith("unknown key 'over'; the keys here are ")

    def test_a_misspelt_over_is_not_over(self):
        assert self._top("ovr").suggestion is None

    def test_a_default_every_panel_overrides_is_judged_the_same(self):
        text = "directon: rtl\npanels: {one: {directon: ltr}, two: {directon: ltr}}\n"
        at_the_top = [item for item in diagnose_yaml(text) if item.path == ("directon",)]
        assert [item.suggestion for item in at_the_top] == ["direction"]

    def test_a_panels_own_key_is_still_a_panels(self):
        found = _only("panels:\n  one: {ovre: two}\n  two: {}\n")
        assert found.suggestion == "over"
        assert found.path == ("panels", "one", "ovre")


class TestAKeyThatForgesAFinding:
    FORGED = "\nx.panel.yaml:9:9: fake: forged"

    def test_the_message_is_one_line(self):
        found = _only(_cast(f"{json.dumps(self.FORGED)}: 1"))
        assert "\n" not in found.message
        assert "x.panel.yaml:9:9" in found.message  # said, but as text, on the one line

    def test_what_is_echoed_has_no_control_character(self):
        assert echo("a\nb\x1b[31m\u2028c") == "a\\nb\\x1b[31m\\u2028c"

    def test_the_cut_counts_what_is_shown(self):
        assert len(echo("\n" * 500)) <= 83

    def test_build_prints_one_line_for_it(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]):
        path = tmp_path / "a.panel.yaml"
        path.write_text(_cast(f"{json.dumps(self.FORGED)}: 1"), encoding="utf-8")
        assert main(["build", str(path), "-o", f"{tmp_path}/out/"]) == 1
        assert len(capsys.readouterr().err.splitlines()) == 1


class TestTheMessageAndTheFieldsAgree:
    def test_a_suggestion_the_set_does_not_hold_is_not_asked_about(self):
        assert unknown_key("pos", ("at", "facing"), "pose") == (
            "unknown key 'pos'; the keys here are at, facing"
        )
