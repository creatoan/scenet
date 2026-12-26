"""What `core.py` says and counts that no whole document had shown (#579).

A refusal quotes both sides of what disagrees; a book is counted document by document, and the
rest of it with it; a union's branch is chosen by the shape a value has.
"""

import json
import warnings
from typing import Any

import pytest
from pydantic import ValidationError

import scenet
from scenet.core import (
    CORE_FORMAT_VERSION,
    CoreRun,
    _check_runs,
    _could_be,
    _known,
    _panel_id,
    _schema_address,
)
from scenet.errors import CoreSyntaxError, RuleViolationError
from scenet.ir import Face

SCENE = (
    "cast: {a: {reference: alice}}\n"
    "panels: {one: {}, two: {}}\n"
    "pages: [{tiers: [{panels: [one, two]}]}]\n"
)


def _book() -> dict[str, Any]:
    return json.loads(scenet.compile(SCENE).core.to_json())


def _refused(payload: object) -> str:
    with pytest.raises(CoreSyntaxError) as caught:
        scenet.BookCore.from_json(json.dumps(payload))
    return str(caught.value)


def _nested(levels: int) -> dict[str, Any]:
    value: dict[str, Any] = {}
    for _ in range(levels):
        value = {"in": value}
    return value


class TestRunsThatDoNotSpellTheirLine:
    def test_both_are_quoted(self) -> None:
        runs = ((CoreRun(text="a", face=Face.REGULAR),),)
        with pytest.raises(ValueError, match=r"^the runs of line 0 spell 'a', not 'ab'$"):
            _check_runs(("ab",), runs)


class TestWhatNestsTooDeepInABook:
    def test_what_a_panel_s_entry_holds_beside_its_core_is_counted(self) -> None:
        payload = _book()
        payload["panels"][0]["extras"] = _nested(80)
        assert "it nests more than 64 deep" in _refused(payload)

    def test_a_book_that_is_no_object_is_said_to_be_none(self) -> None:
        assert _refused(5) == "invalid Book Core: a document is a JSON object, not a number"


class TestTheHeadersInABook:
    def test_one_after_an_entry_that_is_no_document_is_still_read(self) -> None:
        payload = _book()
        del payload["panels"][0]["core"]
        payload["pages"][0]["format"] = "scenet.panel"
        said = _refused(payload)
        assert 'at pages.0.format: it is "scenet.panel", and a page in a book' in said


class TestWhatANewerMinorWroteIsCut:
    def test_no_escape_of_a_long_kind_is_cut_in_two(self) -> None:
        payload = json.loads(
            scenet.compile("cast: {a: {reference: alice}}").panels["panel"].core.to_json()
        )
        payload["format_version"] = "2.9"
        payload["actors"][0]["drawing"] = {"kind": "\u00e9" * 60}
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            scenet.PanelCore.from_json(json.dumps(payload))
        (said,) = [str(item.message) for item in caught if "newer Scenet" in str(item.message)]
        assert "\\u00e9..." in said
        assert "\\..." not in said


class TestTheShapeABranchDescribes:
    def test_a_value_of_its_type_that_is_no_object_fits(self) -> None:
        assert _could_be("x", {"type": "string"}, {})

    def test_an_object_of_a_branch_that_names_no_key_fits(self) -> None:
        assert _could_be({"a": 1}, {"type": "object"}, {})

    def test_a_tag_that_says_another_branch_does_not_fit(self) -> None:
        branch = {"type": "object", "properties": {"kind": {"const": "stroke"}}}
        assert _could_be({"kind": "stroke"}, branch, {})
        assert not _could_be({"kind": "disc"}, branch, {})


class TestAPanelsIdInABook:
    def test_one_that_is_none_breaks_the_identifier_rule(self) -> None:
        with pytest.raises(RuleViolationError) as caught:
            _panel_id("a//b")
        assert caught.value.rule == "invalid-identifier"


class TestWhatTheSchemaIsBuiltFrom:
    """Called here: both run as `scenet.core` is imported, and no document reaches them after."""

    def test_the_values_a_language_has_are_examples(self) -> None:
        assert _known([CORE_FORMAT_VERSION]).json_schema_extra == {
            "examples": [CORE_FORMAT_VERSION]
        }

    def test_the_address_of_a_kind_s_schema_is_of_this_major(self) -> None:
        assert _schema_address("panel").endswith(r"/panel\.schema\.json$")
        assert r"/2\.(?:0|[1-9][0-9]{0,8})/" in _schema_address("panel")


class TestATagThatIsNoWord:
    def test_a_model_given_a_list_as_a_drawing_s_kind_says_so(self) -> None:
        panel = scenet.compile("cast: {a: {reference: alice}}").panels["panel"].core
        payload = json.loads(panel.to_json())
        payload["actors"][0]["drawing"]["kind"] = ["parts"]
        with pytest.raises(ValidationError, match=r'"kind" is \["parts"\], and the format has'):
            scenet.PanelCore.model_validate(payload)
