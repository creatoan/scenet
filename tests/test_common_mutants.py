"""What `frontends/common` does to pydantic's error list, one rule at a time (#579).

`errors_of` is a chain of small rewrites of a list of errors. The documents that reach it
through `check` and `build` test the whole chain; these give each rewrite its own inputs,
the ones a real document rarely makes: two errors for one key, a sibling in another mapping,
a key beside one that is near it only in another case. Each states one behaviour.
"""

from typing import Any, cast

import pytest
from pydantic import ValidationError
from pydantic_core import ErrorDetails

from scenet import PanelIR
from scenet.compose import keys_at
from scenet.frontends.common import (
    _ALLOWED,
    _SUGGESTION,
    NO_COORDINATES,
    SIZE_INSTEAD,
    _keys_here,
    _limit_of,
    _merge_misspellings,
    _name_what_replaced,
    _say_unknown_keys,
    _says_the_place,
    faults_of_defaults,
    findings_of,
    pruned,
    summarise,
    unknown_key,
)
from scenet.limits import LIMITS


def _error(kind: str, loc: tuple[str | int, ...], msg: str = "m", **more: Any) -> ErrorDetails:
    made: dict[str, Any] = {"type": kind, "loc": loc, "msg": msg, "input": None, **more}
    return cast("ErrorDetails", made)


def _ctx(error: ErrorDetails) -> dict[str, Any]:
    """What an error carries in its `ctx`: always a mapping here."""
    return error.get("ctx") or {}


def _extra(*loc: str | int, **more: Any) -> ErrorDetails:
    return _error("extra_forbidden", loc, "Extra inputs are not permitted", **more)


def _missing(*loc: str | int) -> ErrorDetails:
    return _error("missing", loc, "Field required")


class TestAKeyMeantIsFoldedIntoTheMissingOne:
    def test_the_unknown_key_asks_and_the_missing_one_goes(self) -> None:
        errors = [_extra("cast", "a", "pos"), _missing("cast", "a", "pose")]
        (left,) = _merge_misspellings(errors)
        assert left["loc"] == ("cast", "a", "pos")
        assert left["msg"] == "Extra inputs are not permitted; did you mean 'pose'?"

    def test_the_error_given_is_not_changed(self) -> None:
        errors = [_extra("a", "pos"), _missing("a", "pose")]
        _merge_misspellings(errors)
        assert errors[0]["msg"] == "Extra inputs are not permitted"

    def test_a_key_lacking_in_another_mapping_is_not_the_one_meant(self) -> None:
        errors = [_extra("cast", "a", "pos"), _missing("cast", "b", "pose")]
        assert _merge_misspellings(errors) == errors

    def test_a_key_lacking_one_level_up_is_not_the_one_meant(self) -> None:
        errors = [_extra("cast", "a", "pos"), _missing("cast", "pose")]
        assert _merge_misspellings(errors) == errors

    def test_a_key_that_is_only_somewhat_like_it_is_not_the_one_meant(self) -> None:
        errors = [_extra("a", "exprs"), _missing("a", "expression")]
        assert _merge_misspellings(errors) == errors

    def test_each_missing_key_is_meant_once(self) -> None:
        errors = [_extra("a", "pos"), _extra("a", "pose "), _missing("a", "pose")]
        merged = _merge_misspellings(errors)
        assert [error["msg"] for error in merged] == [
            "Extra inputs are not permitted; did you mean 'pose'?",
            "Extra inputs are not permitted",
        ]

    def test_the_nearest_of_two_missing_keys_is_the_one_asked_about(self) -> None:
        errors = [_extra("a", "expresion"), _missing("a", "expression"), _missing("a", "pose")]
        merged = _merge_misspellings(errors)
        assert [error["msg"] for error in merged] == [
            "Extra inputs are not permitted; did you mean 'expression'?",
            "Field required",
        ]

    def test_the_rest_of_the_list_is_kept_after_one_is_folded(self) -> None:
        errors = [
            _extra("a", "pos"),
            _missing("a", "pose"),
            _error("int_type", ("b",)),
            _extra("c", "colour"),
        ]
        merged = _merge_misspellings(errors)
        assert [error["loc"] for error in merged] == [("a", "pos"), ("b",), ("c", "colour")]

    def test_another_word_for_a_missing_key_is_named(self) -> None:
        errors = [_extra("script", 0, "say", "speaker"), _missing("script", 0, "say", "by")]
        (left,) = _merge_misspellings(errors)
        assert left["msg"] == ("Extra inputs are not permitted; did you mean 'by' for 'speaker'?")

    def test_another_word_is_not_a_misspelling_of_a_key_not_missing(self) -> None:
        errors = [_extra("a", "speaker"), _missing("a", "text")]
        assert _merge_misspellings(errors) == errors

    def test_the_rest_of_the_list_is_kept_after_another_word_is_named(self) -> None:
        errors = [_extra("a", "speaker"), _missing("a", "by"), _extra("c", "colour")]
        merged = _merge_misspellings(errors)
        assert [error["loc"] for error in merged] == [("a", "speaker"), ("c", "colour")]

    def test_an_error_said_already_is_left_as_it_is(self) -> None:
        said = _extra("a", "pos", ctx={_ALLOWED: ("pose",), _SUGGESTION: None})
        errors = [said, _missing("a", "pose")]
        assert _merge_misspellings(errors) == errors

    def test_an_error_with_a_context_of_its_own_is_not_taken_for_said(self) -> None:
        errors = [_extra("a", "pos", ctx={"other": 1}), _missing("a", "pose")]
        (left,) = _merge_misspellings(errors)
        assert left["msg"].endswith("did you mean 'pose'?")

    def test_an_error_at_the_whole_document_is_kept(self) -> None:
        errors = [_error("value_error", ()), _extra("pos"), _missing("pose")]
        merged = _merge_misspellings(errors)
        assert [error["loc"] for error in merged] == [(), ("pos",)]


class TestEveryUnknownKeyIsSaid:
    def test_an_error_at_the_whole_document_passes_through(self) -> None:
        errors = [_extra()]
        assert _say_unknown_keys(errors, PanelIR, (), ()) == errors

    def test_an_error_at_an_index_passes_through(self) -> None:
        errors = [_extra("script", 0)]
        assert _say_unknown_keys(errors, PanelIR, (), ()) == errors

    def test_a_fault_beside_a_key_is_not_a_missing_key(self) -> None:
        errors = [_extra("cast", "a", "pos"), _error("string_type", ("cast", "a", "pose"))]
        said = _say_unknown_keys(errors, PanelIR, (), ())
        assert [error["loc"] for error in said] == [("cast", "a", "pos"), ("cast", "a", "pose")]

    def test_a_missing_key_that_the_mapping_does_not_take_is_not_meant(self) -> None:
        errors = [_extra("cast", "a", "pos"), _missing("cast", "a", "poz")]
        said = _say_unknown_keys(errors, PanelIR, (), ())
        assert [error["loc"] for error in said] == [("cast", "a", "pos"), ("cast", "a", "poz")]
        assert _ctx(said[0])[_SUGGESTION] == "pose"

    def test_a_missing_key_the_mapping_takes_is_the_suggestion_and_goes(self) -> None:
        errors = [_extra("cast", "a", "pos"), _missing("cast", "a", "pose")]
        (said,) = _say_unknown_keys(errors, PanelIR, (), ())
        assert said["msg"] == "unknown key 'pos'; did you mean 'pose'?"
        assert _ctx(said)[_SUGGESTION] == "pose"

    def test_a_coordinate_is_not_a_misspelling_of_a_missing_key(self) -> None:
        # Where nothing is known of the mapping, `X` is the only thing it could be near.
        errors = [_extra("zzz", "cast", "a", "x"), _missing("zzz", "cast", "a", "X")]
        said = _say_unknown_keys(errors, PanelIR, (), ())
        assert [error["loc"] for error in said] == [
            ("zzz", "cast", "a", "x"),
            ("zzz", "cast", "a", "X"),
        ]
        assert said[0]["msg"] == f"unknown key 'x': {NO_COORDINATES}"
        assert _ctx(said[0])[_ALLOWED] is None
        assert _ctx(said[0])[_SUGGESTION] is None

    def test_a_key_in_a_mapping_the_language_has_not_says_only_what_was_written(self) -> None:
        (said,) = _say_unknown_keys([_extra("zzz", "foo")], PanelIR, (), ())
        assert said["msg"] == "unknown key 'foo'"
        assert _ctx(said) == {_ALLOWED: None, _SUGGESTION: None}

    def test_the_context_an_error_had_is_kept(self) -> None:
        (said,) = _say_unknown_keys([_extra("zzz", "foo", ctx={"mine": 1})], PanelIR, (), ())
        assert _ctx(said) == {"mine": 1, _ALLOWED: None, _SUGGESTION: None}

    def test_a_size_is_said_where_a_panel_has_none(self) -> None:
        (said,) = _say_unknown_keys([_extra("panel", "width")], PanelIR, (), ())
        assert said["msg"] == f"unknown key 'width': {SIZE_INSTEAD}"

    def test_the_second_unknown_key_cannot_claim_a_missing_key_the_first_did(self) -> None:
        errors = [
            _extra("cast", "a", "pos"),
            _extra("cast", "a", "poss"),
            _missing("cast", "a", "pose"),
        ]
        said = _say_unknown_keys(errors, PanelIR, (), ())
        assert [error["loc"] for error in said] == [("cast", "a", "pos"), ("cast", "a", "poss")]
        assert [_ctx(error)[_SUGGESTION] for error in said] == ["pose", "pose"]

    def test_a_missing_key_of_another_mapping_is_not_meant(self) -> None:
        errors = [_extra("cast", "a", "pos"), _missing("cast", "b", "pose")]
        said = _say_unknown_keys(errors, PanelIR, (), ())
        assert [error["loc"] for error in said] == [("cast", "a", "pos"), ("cast", "b", "pose")]

    def test_another_word_for_a_key_is_the_key_it_stands_for(self) -> None:
        errors = [_extra("script", 0, "say", "speaker"), _missing("script", 0, "say", "by")]
        (said,) = _say_unknown_keys(errors, PanelIR, (), ())
        assert _ctx(said)[_SUGGESTION] == "by"
        assert said["msg"] == "unknown key 'speaker'; did you mean 'by'?"

    def test_a_misspelling_is_judged_by_the_keys_of_the_place_it_is_written_in(self) -> None:
        errors = [_extra("pos"), _missing("pose")]
        said = _say_unknown_keys(errors, PanelIR, ("cast", "a"), ())
        assert [error["loc"] for error in said] == [("pos",)]


class TestWhereTheKeysAreTaken:
    def test_a_scenes_panel_may_be_drawn_over_another(self) -> None:
        keys = _keys_here(PanelIR, ("panels", "p1"), (), scene_top=False)
        assert keys == keys_at(("panels", "p1"), {"panels": {}})
        assert keys is not None
        assert "over" in keys

    def test_a_part_of_a_document_that_is_no_scenes_is_read_as_a_panel(self) -> None:
        keys = _keys_here(PanelIR, ("script",), (0,), scene_top=False)
        assert keys == keys_at(("script", 0))
        assert keys is not None
        assert "say" in keys

    def test_the_top_a_scene_writes_once_is_not_a_panels(self) -> None:
        keys = _keys_here(PanelIR, (), (), scene_top=True)
        assert keys == keys_at((), {"panels": {}})
        assert keys is not None
        assert "panels" in keys
        assert "over" not in keys


class TestAPlaceNeedsNoCoordinates:
    @pytest.mark.parametrize("key", ["width", "height"])
    @pytest.mark.parametrize("where", [("panel",), ("page",), ("cast", "a", "panel")])
    def test_a_size_is_written_as_a_size(self, key: str, where: tuple[str, ...]) -> None:
        assert _says_the_place(key, where) == f"unknown key '{key}': {SIZE_INSTEAD}"

    def test_a_size_is_said_only_of_a_panel_or_a_page(self) -> None:
        assert _says_the_place("width", ("panel", "x")) is None
        assert _says_the_place("width", ()) is None

    @pytest.mark.parametrize("key", ["x", "y", "position", "width", "height"])
    def test_a_coordinate_on_a_member_or_an_entry_is_refused(self, key: str) -> None:
        said = f"unknown key '{key}': {NO_COORDINATES}"
        assert _says_the_place(key, ("cast", "a")) == said
        assert _says_the_place(key, ("script", 0, "say")) == said

    def test_a_coordinate_elsewhere_is_only_an_unknown_key(self) -> None:
        assert _says_the_place("x", ("camera",)) is None
        assert _says_the_place("x", ("script", "a", "say")) is None
        assert _says_the_place("x", ("cast",)) is None
        assert _says_the_place("x", ("script", 0)) is None

    def test_a_key_that_is_no_coordinate_is_only_an_unknown_key(self) -> None:
        assert _says_the_place("pos", ("cast", "a")) is None


class TestTheKeysListed:
    def test_exactly_twenty_are_all_listed(self) -> None:
        names = tuple(f"key{index:02}" for index in range(20))
        assert unknown_key("colour", names, None) == (
            f"unknown key 'colour'; the keys here are {', '.join(names)}"
        )

    def test_one_more_than_twenty_says_one_more(self) -> None:
        names = tuple(f"key{index:02}" for index in range(21))
        said = unknown_key("colour", names, None)
        assert said.endswith("key19, and 1 more")


class TestWhichLimitABoundIs:
    def test_text_of_no_name_is_held_to_the_length_of_text(self) -> None:
        error = _error("string_too_long", (0,), ctx={"max_length": LIMITS.characters_per_text})
        assert _limit_of(error) == "characters_per_text"

    def test_a_list_is_held_to_the_limit_of_what_it_lists(self) -> None:
        error = _error("too_long", ("cast",), ctx={"max_length": LIMITS.actors_per_panel})
        assert _limit_of(error) == "actors_per_panel"

    def test_an_error_that_is_no_bound_is_no_limit(self) -> None:
        assert _limit_of(_error("missing", ("cast",), ctx={"max_length": 1})) is None

    def test_a_bound_that_is_not_the_languages_is_no_limit(self) -> None:
        error = _error("too_long", ("cast",), ctx={"max_length": LIMITS.actors_per_panel + 1})
        assert _limit_of(error) is None


class TestWhatReplacedAKey:
    def test_a_retired_key_names_what_replaced_it_when_the_mapping_takes_it(self) -> None:
        errors = [
            _extra("insets", 0, "size", ctx={_ALLOWED: ("scale", "at"), _SUGGESTION: "at"}),
            _missing("insets", 0, "scale"),
        ]
        (said,) = _name_what_replaced(errors)
        assert _ctx(said)[_SUGGESTION] == "scale"
        assert said["msg"].startswith("an inset's 'size' is now its 'scale'")

    def test_what_replaced_it_is_no_suggestion_where_the_mapping_does_not_take_it(self) -> None:
        errors = [_extra("insets", 0, "size", ctx={_ALLOWED: ("at", "of"), _SUGGESTION: "at"})]
        (said,) = _name_what_replaced(errors)
        assert _ctx(said)[_SUGGESTION] is None
        assert _ctx(said)[_ALLOWED] == ("at", "of")

    def test_a_key_that_was_never_retired_is_left_alone(self) -> None:
        errors = [_extra("insets", 0, "colour", ctx={_ALLOWED: ("scale",), _SUGGESTION: None})]
        assert _name_what_replaced(errors) == errors

    def test_a_key_under_a_name_that_is_no_name_is_left_alone(self) -> None:
        errors = [_extra(0, 1, "size")]
        assert _name_what_replaced(errors) == errors


class TestPrunedOrder:
    def test_a_place_inside_one_already_deleted_goes_with_it(self) -> None:
        document = {"cast": {"a": {"pose": 5}}, "staging": ["x"], "zzz": 1}
        left = pruned(document, [("cast", "a"), ("cast", "a", "pose"), ("zzz",)])
        assert left.document == {"cast": {}, "staging": ["x"]}
        assert left.removed == (("cast", "a"), ("zzz",))

    def test_an_index_is_never_compared_with_a_key(self) -> None:
        document = {"a": [1, 2], "b": 1}
        left = pruned(document, [("a", 0), ("a", "k")])
        assert left.document == {"b": 1}

    def test_a_place_is_deleted_in_the_order_of_its_indexes(self) -> None:
        left = pruned({"a": list(range(12))}, [("a", 10), ("a", 9), ("a", 2)])
        assert left.removed == (("a", 2), ("a", 9), ("a", 10))


class TestWhatTheFindingsCarry:
    def test_an_unknown_key_carries_the_keys_and_the_nearest(self) -> None:
        with pytest.raises(ValidationError) as caught:
            PanelIR.model_validate({"cast": {"a": {"reference": "a", "pos": "x"}}})
        (found,) = findings_of(caught.value, model=PanelIR)
        assert found.suggestion == "pose"
        assert found.allowed is not None
        assert "pose" in found.allowed


def _invalid(document: dict[str, Any]) -> ValidationError:
    with pytest.raises(ValidationError) as caught:
        PanelIR.model_validate(document)
    return caught.value


class TestWhereAMessageReadsFrom:
    def test_a_part_of_a_document_says_the_keys_of_its_own_place(self) -> None:
        exc = _invalid({"reference": "a", "pos": "x"})
        # It was the cast member `a` that was read alone, as `check` reads one inside a scene.
        said = summarise(exc, model=PanelIR, within=("cast", "a"))
        assert "unknown key 'pos'; did you mean 'pose'?" in said

    def test_a_key_a_scene_writes_once_is_judged_by_the_scene(self) -> None:
        exc = _invalid({"pagse": 1})
        assert "did you mean 'page'?" in summarise(exc, model=PanelIR, inherited={"pagse": 1})
        assert "did you mean" not in summarise(exc, model=PanelIR)

    def test_a_default_that_is_not_a_panels_is_judged_by_the_scene(self) -> None:
        (fault,) = faults_of_defaults({"panels": {}})
        assert _ctx(fault)[_ALLOWED] == keys_at((), {"panels": {}})
