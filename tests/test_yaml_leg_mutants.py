"""Where a finding is placed, and what a scene's panel makes of it (#579).

The small decisions of `frontends/positions.py` and `frontends/yaml_front.py` that a whole
document seldom reaches by itself: a list whose first item is no mapping, a path one past
the end of a list, a mark that carries no buffer, a fault in a default a panel also writes.
"""

from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest
import yaml

from scenet.checks import checked
from scenet.compose import lowered
from scenet.diagnostics import Diagnostic, diagnose_source
from scenet.errors import CompositionError, PanelSyntaxError
from scenet.frontends.positions import (
    DOCUMENT_START,
    KEY,
    Origins,
    Position,
    Region,
    as_written,
    has_path,
    locate,
    syntax_error_region,
)
from scenet.frontends.yaml_front import _as_written, _in_the_scene, parse_scene_document


def _bare(**fields: object) -> yaml.Mark:
    """A mark that holds only the fields given: the way a made mark may lack a buffer or a name."""
    return cast("yaml.Mark", SimpleNamespace(**fields))


def _error_at(mark: yaml.Mark | None) -> yaml.YAMLError:
    return yaml.MarkedYAMLError(problem_mark=mark)


class TestAPathIsWrittenOrItIsNot:
    def test_an_index_one_past_the_end_is_not_written(self) -> None:
        assert has_path({"a": [1, 2]}, ("a", 1))
        assert not has_path({"a": [1, 2]}, ("a", 2))

    def test_a_key_step_stands_for_the_key_and_the_path_goes_on(self) -> None:
        assert has_path({"a": {"b": 1}}, ("a", KEY))
        assert has_path({"a": {"b": 1}}, ("a", KEY, "b"))

    def test_a_path_that_goes_on_past_a_key_step_must_still_be_written(self) -> None:
        assert not has_path({"a": 1}, ("a", KEY, "zzz"))

    def test_a_step_that_is_neither_there_nor_a_key_step_ends_it(self) -> None:
        assert not has_path({"a": 1}, ("b",))
        assert not has_path({"a": [1]}, ("a", "x"))


class TestAnItemThatNamesItself:
    def test_a_list_form_is_stepped_into_by_the_name_an_item_gives_itself(self) -> None:
        text = "cast:\n  - id: a\n    reference: x\n  - id: b\n    reference: y\n"
        region = locate(text, ("cast", "b", "reference"))
        assert region is not None
        assert region.start == Position(line=5, column=16)

    def test_an_item_that_is_no_mapping_is_passed_over_for_the_next(self) -> None:
        text = "cast:\n  - plain\n  - id: b\n    reference: y\n"
        region = locate(text, ("cast", "b", "reference"))
        assert region is not None
        assert region.start.line == 4


class TestAStepNoItemOfAListAnswersTo:
    """A path the compiler makes may name what a list does not hold: the panel's cast is a
    list, and the member is in the cast every panel shares."""

    def test_it_is_given_back_as_it_was_and_what_was_held_is_counted(self) -> None:
        text = "cast:\n  - {id: a, marks: [plewds]}\n"
        assert as_written(text, ("cast", "b", "marks")) == (("cast", "b", "marks"), 1)
        assert as_written(text, ("cast", "a", "marks", "squeans")) == (
            ("cast", 0, "marks", "squeans"),
            3,
        )

    def test_a_note_on_a_shared_member_is_placed_when_a_panel_lists_others(self) -> None:
        text = (
            "panel: {size: [600, 400]}\n"
            "camera: {shot: extreme_close_up}\n"
            "cast:\n"
            "  - {id: a, reference: alice, marks: [plewds]}\n"
            "panels:\n"
            "  - {id: one, cast: [{id: b, reference: bob}]}\n"
        )
        report = checked(text, deep=True)
        placed = [
            (path, item.panel, item.region.start.line if item.region else None)
            for item, path in zip(report.found, report.paths, strict=True)
            if item.rule == "cropped-marks"
        ]
        assert placed == [(("cast", 0, "marks", 0), "one", 4)]


class TestTheKeyStepOfAPath:
    def test_a_path_that_starts_with_it_names_the_document(self) -> None:
        region = locate("cast: {a: {}}\n", (KEY,))
        assert region is not None
        assert region.start == Position(line=1, column=1)


class TestWhereASyntaxErrorIs:
    def test_a_mark_with_no_buffer_is_where_it_says(self) -> None:
        region = syntax_error_region(_error_at(_bare(line=2, column=3)))
        assert region.start == Position(line=3, column=4)
        assert region.end == Position(line=3, column=5)

    def test_a_mark_with_no_name_is_a_yaml_mark(self) -> None:
        region = syntax_error_region(_error_at(_bare(line=0, column=1, buffer="a: b\0")))
        assert region.start == Position(line=1, column=2)

    def test_the_sentinel_the_reader_appends_is_not_a_character_of_the_last_line(self) -> None:
        # Marked past the final newline, on a line the document does not have.
        mark = yaml.Mark("<unicode string>", 9, 1, 0, "a: [1, 2\0", 9)
        region = syntax_error_region(_error_at(mark))
        assert region.start == Position(line=1, column=len("a: [1, 2") + 1)

    def test_an_error_with_no_mark_is_the_start_of_the_document(self) -> None:
        assert syntax_error_region(_error_at(None)) == DOCUMENT_START


def _finding(path: tuple[str | int, ...]) -> Diagnostic:
    return Diagnostic(rule="invalid-field", message="m", path=path)


def _origins(own: dict[str, object], defaults: dict[str, object]) -> Origins:
    """A scene of one panel, `p`, over those defaults."""
    return Origins(shared=defaults, panels={"p": own}, written={"p": own})


class TestAFaultInOnePanelOfAScene:
    def test_a_fault_in_the_panel_is_at_the_panel(self) -> None:
        found = _in_the_scene(_finding(("cast", "a")), "p", _origins({"cast": {"a": 1}}, {}), None)
        assert found.path == ("panels", "p", "cast", "a")

    def test_a_default_the_panel_does_not_write_is_at_the_default(self) -> None:
        found = _in_the_scene(
            _finding(("camera", "shot")), "p", _origins({}, {"camera": {"shot": 1}}), None
        )
        assert found.path == ("camera", "shot")

    def test_a_default_the_panel_writes_too_is_at_the_panel(self) -> None:
        document: dict[str, object] = {"camera": {"shot": 2}}
        found = _in_the_scene(_finding(("camera", "shot")), "p", _origins(document, document), None)
        assert found.path == ("panels", "p", "camera", "shot")

    def test_a_fault_of_the_whole_panel_is_at_the_panel(self) -> None:
        found = _in_the_scene(_finding(()), "p", _origins({}, {}), None)
        assert found.path == ("panels", "p")

    def test_a_path_no_default_writes_is_at_the_panel(self) -> None:
        found = _in_the_scene(_finding(("cast", "a")), "p", _origins({}, {"camera": {}}), None)
        assert found.path == ("panels", "p", "cast", "a")

    def test_the_finding_names_the_panel_by_the_name_it_is_given(self) -> None:
        # Given, and not read again from the path: a path is not read for a name no panel can have.
        origins = Origins(shared={}, panels={"old man": {}})
        found = _in_the_scene(_finding(("cast",)), "old man", origins, None)
        assert found.panel == "old man"

    def test_a_fault_in_a_default_is_in_no_panel(self) -> None:
        found = _in_the_scene(_finding(("camera",)), "p", _origins({}, {"camera": 1}), None)
        assert found.path == ("camera",)
        assert found.panel is None

    def test_the_finding_names_the_file(self) -> None:
        source = Path("scene.yaml")
        found = _in_the_scene(_finding(("cast",)), "p", _origins({}, {}), source)
        assert found.source == source


class TestAFaultIsPointedAtWhereTheDocumentWritesIt:
    def test_a_fault_already_there_is_given_back_as_it_is(self) -> None:
        found = lowered({"cast": {"a": {}}})
        exc = PanelSyntaxError("m", findings=[_finding(("cast", "a"))])
        assert _as_written(found, exc) is exc

    def test_a_fault_in_a_list_form_is_moved_to_its_item(self) -> None:
        found = lowered({"cast": [{"id": "a"}, {"id": "b", "at": "x"}]})
        exc = PanelSyntaxError("m", findings=[_finding(("cast", "b", "at"))])
        moved = _as_written(found, exc)
        assert moved is not exc
        assert isinstance(moved, PanelSyntaxError)
        assert [item.path for item in moved.findings] == [("cast", 1, "at")]

    def test_a_composition_error_is_moved_as_one(self) -> None:
        found = lowered({"cast": [{"id": "a"}, {"id": "b", "at": "x"}]})
        exc = CompositionError("m", findings=[_finding(("cast", "b", "at"))])
        moved = _as_written(found, exc)
        assert type(moved) is CompositionError
        assert [item.path for item in moved.findings] == [("cast", 1, "at")]

    def test_one_already_at_its_item_beside_one_that_moves_names_its_panel_too(self) -> None:
        found = lowered({"panels": [{"id": "a"}, {"id": "b"}]})
        faults = [_finding(("panels", "a", "over")), _finding(("panels", 1, "camera"))]
        moved = _as_written(found, PanelSyntaxError("m", findings=faults))
        assert [(item.path, item.panel) for item in moved.findings] == [
            (("panels", 0, "over"), "a"),
            (("panels", 1, "camera"), "b"),
        ]


_HEAD = "panel: {size: [400, 300]}\n"


class TestTheLayoutOfAScene:
    def test_a_key_the_page_does_not_take_lists_the_keys_it_takes(self) -> None:
        text = _HEAD + "page: {gutr: 5}\npanels:\n  a: {cast: {x: {reference: alice}}}\n"
        with pytest.raises(PanelSyntaxError) as caught:
            parse_scene_document(text)
        said = "unknown key 'gutr'; the keys here are size, margin, gutter, tier_gutter, bleed"
        assert caught.value.detail.endswith(f"at page.gutr: {said}")
        (found,) = caught.value.findings
        assert found.message == said
        assert found.allowed == ("size", "margin", "gutter", "tier_gutter", "bleed")
        assert found.path == ("page", "gutr")

    def test_a_misspelt_key_of_the_page_says_the_one_meant(self) -> None:
        text = _HEAD + "page: {margn: 5}\npanels:\n  a: {cast: {x: {reference: alice}}}\n"
        with pytest.raises(PanelSyntaxError) as caught:
            parse_scene_document(text)
        assert caught.value.findings[0].suggestion == "margin"


class TestAFaultInAPanelOfAScene:
    def test_it_keeps_the_rule_it_broke_and_names_its_panel(self) -> None:
        text = _HEAD + "panels:\n  a: {camera: {shot: zzz}}\n"
        with pytest.raises(PanelSyntaxError) as caught:
            parse_scene_document(text, source=Path("scene.yaml"))
        error = caught.value
        assert error.rule == "invalid-field"
        assert error.panel == "a"
        assert error.detail.startswith("in panel 'a': ")
        assert [item.path for item in error.findings] == [("panels", "a", "camera", "shot")]
        assert [item.source for item in error.findings] == [Path("scene.yaml")]

    def test_it_keeps_the_error_s_own_rule_and_not_its_first_finding_s(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # No reading of a panel raises such an error today, and an error may be built so.
        def refuses(*_: object, **__: object) -> None:
            raise PanelSyntaxError("m", rule="unknown-pose", findings=[_finding(("cast",))])

        monkeypatch.setattr("scenet.frontends.yaml_front._validate_panel", refuses)
        with pytest.raises(PanelSyntaxError) as caught:
            parse_scene_document(_HEAD + "panels: {a: {}}\n")
        assert caught.value.rule == "unknown-pose"
        assert [item.rule for item in caught.value.findings] == ["invalid-field"]

    def test_a_fault_a_panel_writes_over_a_default_is_in_the_panel(self) -> None:
        text = _HEAD + "camera: {shot: zzz}\npanels:\n  a: {camera: {shot: yyy}}\n"
        with pytest.raises(PanelSyntaxError) as caught:
            parse_scene_document(text)
        assert [item.path for item in caught.value.findings] == [("panels", "a", "camera", "shot")]

    def test_a_fault_a_panel_takes_from_a_default_is_where_the_default_is_written(self) -> None:
        text = _HEAD + "camera: {shot: zzz}\npanels:\n  a: {cast: {x: {reference: alice}}}\n"
        with pytest.raises(PanelSyntaxError) as caught:
            parse_scene_document(text)
        assert [item.path for item in caught.value.findings] == [("camera", "shot")]


class TestWhereASyntaxErrorMarkedPastTheEndIs:
    def test_the_last_character_of_the_last_line_counts_whatever_it_is(self) -> None:
        mark = yaml.Mark("<unicode string>", 8, 1, 0, "a: [1, X\0", 8)
        region = syntax_error_region(_error_at(mark))
        assert region.start == Position(line=1, column=len("a: [1, X") + 1)


def _refused(text: str) -> PanelSyntaxError:
    with pytest.raises(PanelSyntaxError) as caught:
        parse_scene_document(text)
    return caught.value


class TestWhatAFaultOfTheWholeTextSays:
    def test_a_key_written_twice_is_found_at_the_second(self) -> None:
        (found,) = _refused("cast: {}\ncast: {}\n").findings
        assert found.message.startswith("key 'cast' appears twice in one mapping")
        assert found.region == Region(Position(line=2, column=1), Position(line=2, column=5))

    def test_an_empty_source_is_found_at_its_start(self) -> None:
        (found,) = _refused("").findings
        assert found.message == "panel source is empty"
        assert found.region == DOCUMENT_START

    def test_a_source_that_is_no_mapping_is_found_where_it_is_written(self) -> None:
        (found,) = _refused("# a list\n\n- a\n- b\n").findings
        assert found.message == "expected a mapping at the top level, found a list"
        assert found.region is not None
        assert found.region.start == Position(line=3, column=1)

    def test_an_item_of_a_list_written_wrong_says_why(self) -> None:
        (found,) = _refused("cast: [{at: left_third}]\n").findings
        assert found.message == "each cast member in the list form says its `id`"


class TestWhatASceneSaysOfAMisspeltKey:
    def test_one_a_panel_writes_is_near_a_key_only_a_scene_s_panel_takes(self) -> None:
        error = _refused("panels: {one: {}, two: {ovr: one}}\n")
        assert error.detail == (
            "in panel 'two': invalid panel:\n  at ovr: unknown key 'ovr'; did you mean 'over'?"
        )

    def test_one_beside_panels_is_near_a_key_the_top_of_a_scene_takes(self) -> None:
        error = _refused("pag: {}\npanels: {one: {}}\n")
        assert error.detail == (
            "in panel 'one': invalid panel:\n  at pag: unknown key 'pag'; did you mean 'page'?"
        )


class TestTheMetaOfAScene:
    def test_it_is_kept_with_the_document(self) -> None:
        assert parse_scene_document("meta: {title: x}\npanels: {one: {}}\n").meta == {"title": "x"}

    def test_a_misspelt_key_of_it_is_found_with_the_keys_it_takes(self) -> None:
        (found,) = _refused("meta: {titel: x}\npanels: {one: {}}\n").findings
        assert found.allowed == ("title", "rights", "identifier", "creators", "date")
        assert found.suggestion == "title"


_MISPLACED = "cast: [{id: a, reference: alice, at: x}]"


def _refused_in_a_file(text: str) -> PanelSyntaxError:
    with pytest.raises(PanelSyntaxError) as caught:
        parse_scene_document(text, source=Path("scene.yaml"))
    return caught.value


class TestWhichPanelAFaultIsNamedBy:
    def test_one_taken_through_over_keeps_the_panel_it_was_found_in(self) -> None:
        # A panel may be called as a key is: `cast` here is the panel, and not the step after it.
        text = _HEAD + f"panels:\n  cast: {{over: one}}\n  one: {{{_MISPLACED}}}\n"
        (found,) = _refused_in_a_file(text).findings
        assert found.path == ("panels", "one", "cast", 0, "at")
        assert found.panel == "cast"

    def test_a_name_no_panel_can_have_is_not_given_as_the_panel(self) -> None:
        text = (
            _HEAD + f"panels:\n  - {{id: old man, {_MISPLACED}}}\n  - {{id: two, over: old man}}\n"
        )
        named = {item.path: item.panel for item in diagnose_source(text)}
        assert named == {
            ("panels", 0, "id"): None,
            ("panels", 0, "cast", 0, "at"): None,
        }


class TestWhatAnErrorsFindingSaysOfAnUnknownKey:
    def test_it_says_the_key_meant(self) -> None:
        (found,) = _refused_in_a_file(_HEAD + "panels: {one: {cmaera: {}}}\n").findings
        assert found.message == "unknown key 'cmaera'; did you mean 'camera'?"
        assert found.suggestion == "camera"

    def test_in_a_scene_s_panel_it_knows_the_keys_only_such_a_panel_takes(self) -> None:
        (found,) = _refused_in_a_file(_HEAD + "panels: {one: {ovr: two}}\n").findings
        assert found.suggestion == "over"

    def test_beside_panels_it_knows_the_keys_the_top_of_a_scene_takes(self) -> None:
        (found,) = _refused_in_a_file(_HEAD + "pag: {}\npanels: {one: {}}\n").findings
        assert found.suggestion == "page"


class TestPanelsThatAreNoPanels:
    def test_the_error_says_what_they_must_be_and_in_which_file(self) -> None:
        error = _refused_in_a_file(_HEAD + "panels: 3\n")
        said = "'panels' must be a mapping of name to panel, or a list of panels each with its `id`"
        assert str(error) == f"scene.yaml: {said}"
        (found,) = error.findings
        assert (found.message, found.path) == (said, ("panels",))
        assert found.source == Path("scene.yaml")


class TestWhoWritesWhatNoPanelWrites:
    def test_each_panel_asked_is_the_one_it_is_missing_from(self) -> None:
        # The panel that takes the other's values is asked first: its answer is not the other's.
        origins = Origins(written={"two": {"over": "one"}, "one": {"cast": {}}})
        assert origins.writer("two", ("script",)) == "two"
        assert origins.writer("one", ("script",)) == "one"

    def test_a_mapping_over_a_list_is_found_where_the_mapping_is_written(self) -> None:
        # Each panel has a fault of its own in `script`, and neither is moved to the other.
        text = _HEAD + (
            "panels:\n"
            "  one:\n"
            "    cast: {a: {reference: alice}}\n"
            "    script: [{say: {by: zed, text: hi}}]\n"
            "  two:\n"
            "    over: one\n"
            "    script: {say: {by: a, text: hi}}\n"
        )
        found = [
            (item.path, item.panel, item.region and item.region.start.line)
            for item in diagnose_source(text)
        ]
        assert found == [
            (("panels", "one", "script", 0, "say", "by"), "one", 5),
            (("panels", "two", "script"), "two", 8),
        ]

    def test_a_path_into_a_list_is_not_taken_past_a_mapping_written_over_it(self) -> None:
        origins = Origins(
            written={"two": {"over": "one", "script": {}}, "one": {"script": [{"say": {}}]}}
        )
        assert origins.writer("two", ("script", 0, "say")) == "two"
        assert origins.writer("one", ("script", 0, "say")) == "one"


class TestANameRefusedOverAKeyCalledKey:
    def test_it_is_found_at_the_name_and_not_at_that_key(self) -> None:
        text = _HEAD + 'cast: {"old man": {reference: alice, "[key]": 1}}\n'
        (found,) = (item for item in diagnose_source(text) if item.rule == "invalid-identifier")
        assert found.region is not None
        assert found.region.start == Position(line=2, column=8)
