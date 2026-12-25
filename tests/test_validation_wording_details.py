"""The cases of #368's wording that tell one decision of it from the next (#579).

`tests/test_validation_wording.py` says what each kind of message is. These hold where it
differs: a document nobody wrote, a fault deeper in a scene, a mapping's key, and the few
things the rewrite of pydantic's errors must carry along.
"""

from typing import Any

import pytest
from pydantic import ValidationError
from pydantic_core import ErrorDetails

from scenet import PanelIR
from scenet.diagnostics import diagnose_source
from scenet.errors import PanelSyntaxError, RuleViolationError, SourceError
from scenet.frontends.common import (
    _in_our_words,
    _staged,
    _without_branches,
    as_staged,
    errors_of,
    parse_relation,
    summarise,
)
from scenet.frontends.registry import SYNTAXES, frontend_named


def _said(kind: str, loc: tuple[str | int, ...], *, authored: bool, **ctx: Any) -> str:
    error: ErrorDetails = {"type": kind, "loc": loc, "msg": "m", "input": None, "ctx": ctx}
    (worded,) = _in_our_words([error], authored=authored)
    return str(worded["msg"])


def _messages(text: str) -> list[str]:
    return [item.message for item in diagnose_source(text)]


class TestADocumentNobodyWrote:
    """A Core or a puppet file is told what is wrong, and given nothing to write."""

    @pytest.mark.parametrize(
        ("kind", "loc", "ctx", "message"),
        [
            ("tuple_type", ("size",), {}, "'size' takes a list"),
            ("float_type", ("margin",), {}, "'margin' takes a number"),
            ("missing", ("use",), {}, "the document needs 'use'"),
            (
                "too_long",
                ("size",),
                {"max_length": 2, "actual_length": 3},
                "'size' takes at most 2 items, not 3",
            ),
            ("model_type", ("cast", "a"), {}, "'a' is a mapping"),
            ("model_type", ("masses", 0), {}, "an item of 'masses' is a mapping"),
            ("model_type", ("staging", 0), {}, "an item of 'staging' is a sentence"),
        ],
    )
    def test_is_given_no_example(
        self, kind: str, loc: tuple[str | int, ...], ctx: dict[str, Any], message: str
    ) -> None:
        assert _said(kind, loc, authored=False, **ctx) == message


class TestAnItemOfAList:
    def test_of_staging_is_a_sentence(self) -> None:
        text = "cast: {alice: {reference: alice}}\nstaging: [5]\n"
        assert _messages(text) == ["a staging entry is a sentence, as in 'alice left_of bob'"]

    def test_of_a_list_with_no_example_is_only_a_mapping(self) -> None:
        assert _said("model_type", ("qux", 0), authored=True) == "an item of 'qux' is a mapping"

    def test_past_a_bound_is_named_as_the_language_names_it(self) -> None:
        said = _said("greater_than", ("size", 0), authored=True, gt=0)
        assert said == "a side of 'size' must be more than 0"


class TestAKeyLeftOutDeeper:
    def test_a_cast_member_of_a_scenes_panel_may_be_a_figure(self) -> None:
        assert _messages("panels:\n  a: {cast: {alice: {}}}\n") == [
            "cast member 'alice' needs 'reference', a puppet, or 'figure', a drawing: "
            "write 'reference: alice'"
        ]

    def test_a_reference_elsewhere_is_no_cast_members(self) -> None:
        said = _said("missing", ("other", "reference"), authored=True)
        assert said == "'other' needs 'reference': write 'reference: alice'"


class TestAValueDeeper:
    def test_a_narrators_kind_in_a_scenes_panel_is_a_caption(self) -> None:
        text = (
            "panels:\n  a:\n    cast: {alice: {reference: alice}}\n"
            "    script: [{say: {by: alice, text: Hi, kind: narration}}]\n"
        )
        (message,) = _messages(text)
        assert "write a caption entry instead" in message

    def test_a_retired_shot_in_a_scenes_panel_suggests_its_name(self) -> None:
        (found,) = diagnose_source("panels:\n  a: {camera: {shot: wide}}\n")
        assert found.suggestion == "long_shot"

    def test_the_only_value_a_word_begins_is_suggested(self) -> None:
        (found,) = diagnose_source("camera: {shot: extreme}\n")
        assert found.message.endswith("; did you mean 'extreme_close_up'?")
        assert found.suggestion == "extreme_close_up"


def test_a_name_that_is_no_text_is_said_of_its_mapping() -> None:
    with pytest.raises(ValidationError) as caught:
        PanelIR.model_validate({"cast": {5: {"reference": "alice"}}})
    assert "a name in 'cast' takes text, not a number" in summarise(caught.value, model=PanelIR)


def test_a_first_step_is_never_a_branch_of_bleed() -> None:
    assert _without_branches(("bool", "x", "bleed")) == ("bool", "x", "bleed")
    assert _without_branches(("bleed", "bool")) == ("bleed",)


def test_an_entry_of_staging_that_is_no_sentence_is_quoted() -> None:
    with pytest.raises(PanelSyntaxError) as caught:
        parse_relation("alice is left of bob")
    assert str(caught.value).startswith("staging entry 'alice is left of bob' is not of the form")


def test_a_relation_past_the_last_one_kept_stays_where_it_is() -> None:
    assert as_staged(("staging", 2), [0, 1]) == ("staging", 2)
    assert as_staged(("staging", 1), [0, 3]) == ("staging", 3)


def test_a_rule_moved_to_the_relation_written_keeps_its_words_and_its_rule() -> None:
    broken = RuleViolationError("no room", rule="ordering-cycle", loc=("staging", 0))
    error: ErrorDetails = {
        "type": "value_error",
        "loc": (),
        "msg": "Value error, no room",
        "input": None,
        "ctx": {"error": broken},
    }
    there = _staged(error, [4]).get("ctx", {})["error"]
    assert isinstance(there, RuleViolationError)
    assert (there.detail, there.rule, there.loc) == ("no room", "ordering-cycle", ("staging", 4))


def test_an_error_keeps_its_rule_when_no_relation_was_dropped() -> None:
    with pytest.raises(ValidationError) as caught:
        PanelIR.model_validate(
            {
                "cast": {"a": {"reference": "a"}},
                "staging": [{"subject": "a", "predicate": "left_of", "object": "nobody"}],
            }
        )
    (error,) = errors_of(caught.value)
    broken = error.get("ctx", {})["error"]
    assert (broken.rule, broken.loc) == ("unknown-actor", ("staging", 0))


def test_a_syntax_there_is_not_lists_those_there_are() -> None:
    with pytest.raises(SourceError) as caught:
        frontend_named("xml")
    assert str(caught.value) == f"unknown syntax 'xml'; expected one of {', '.join(SYNTAXES)}"
    assert ", " in ", ".join(SYNTAXES)
