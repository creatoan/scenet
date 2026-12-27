"""What the `diagnostics` mutation leg let through: what `check` says, and of which entry (#579).

And one of the `namespace` leg: how the model itself refuses a `meta:` that is no mapping.
"""

from pathlib import Path
from typing import Any

import pytest
from pydantic import TypeAdapter, ValidationError

from scenet.diagnostics import (
    Diagnostic,
    Position,
    Region,
    _in_place_of_read,
    _in_place_of_written,
    _in_source_order,
    _once_at_the_default,
    _Reduced,
    diagnose,
    diagnose_file,
)
from scenet.namespace import AssetHead

CAST = "cast: {a: {reference: alice}, b: {reference: bob}}\n"

#: A panel whose one balloon no placement holds, which only a deep check can say.
TIGHT = (
    "lettering: {size: 200}\n"
    "script: [{say: {by: a, text: A rather long line of words to say here.}}]\n"
)


class TestARelationDroppedFromAPanel:
    def test_it_is_said_of_the_line_that_writes_it(self):
        text = "cast:\n  a: {reference: alice}\n  b: null\nstaging:\n  - a left_of b\n"
        (found,) = diagnose(text, syntax="yaml")
        assert (found.rule, found.path) == ("dropped-relation", ("staging", 0))
        assert found.region == Region(start=Position(5, 5), end=Position(5, 16))


class TestAPanelThatAlsoLaysOutAPage:
    """The layout is refused, and the panel beside it is checked as any panel is."""

    def test_the_panel_s_files_are_read_beside_the_document(self, tmp_path: Path):
        (tmp_path / "mine.puppet.yaml").write_text("puppet: 5\n", encoding="utf-8")
        document = tmp_path / "one.panel.yaml"
        document.write_text(
            "cast: {a: {reference: ./mine.puppet.yaml}}\npage: {width: 800}\n", encoding="utf-8"
        )
        found = {item.rule: item for item in diagnose_file(document)}
        assert set(found) == {"puppet-file", "page-layout"}
        assert found["puppet-file"].source == tmp_path / "mine.puppet.yaml"

    def test_a_deep_check_still_compiles_it(self):
        found = diagnose(CAST + TIGHT + "page: {width: 800}\n", syntax="yaml", deep=True)
        assert {item.rule for item in found} == {"balloon-placement", "page-layout"}


def test_a_check_is_not_deep_unless_asked():
    assert diagnose(CAST + TIGHT, syntax="yaml") == []
    (found,) = diagnose(CAST + TIGHT, syntax="yaml", deep=True)
    assert found.rule == "balloon-placement"


def _finding(message: str, *, line: int | None = None) -> Diagnostic:
    region = None if line is None else Region(start=Position(line, 1), end=Position(line, 2))
    return Diagnostic(rule="unknown-key", message=message, region=region)


def test_a_finding_with_no_place_comes_first_and_the_rest_in_source_order():
    later, first, nowhere = _finding("b", line=3), _finding("a", line=1), _finding("c")
    assert _in_source_order([later, nowhere, first]) == [nowhere, first, later]


class TestWhatStandsInForADeletedEntry:
    """It keeps the entries after it at their index, and says nothing of its own."""

    def test_for_one_refused_as_written_it_is_a_caption(self):
        assert _in_place_of_written({"say": {}}) == {"caption": {"text": "x"}}

    def test_for_a_caption_read_it_keeps_whose_run_it_is_in(self):
        said = {"verb": "caption", "text": "Once", "kind": "spoken", "by": "a"}
        assert _in_place_of_read(said) == {**said, "text": "x"}

    @pytest.mark.parametrize("entry", [{"verb": "say", "by": "a", "text": "Hi"}, 5])
    def test_for_anything_else_it_is_a_bare_caption(self, entry: object):
        assert _in_place_of_read(entry) == {"verb": "caption", "text": "x"}


class TestARelationKeepsTheIndexItWasWrittenAt:
    """Past a relation dropped with whoever the panel leaves out."""

    def _as_written(self, staged: tuple[int, ...] | None, data: dict[str, Any]) -> object:
        return _Reduced((), "", None, staged=staged)._as_written(data)

    def test_each_is_put_back_where_it_stood(self):
        data = {"cast": {}, "staging": ["x", "y"]}
        assert self._as_written((1, 2), data) == {"cast": {}, "staging": [None, "x", "y"]}

    def test_with_none_dropped_the_panel_is_as_it_is(self):
        data: dict[str, Any] = {"staging": ["x"]}
        assert self._as_written(None, data) == data

    def test_a_staging_that_is_no_list_is_left(self):
        data: dict[str, Any] = {"staging": "x"}
        assert self._as_written((1,), data) == data


class TestWhatEveryPanelInheritsIsSaidOnce:
    """Each distinct message with its panel, as many as fit in what one finding says."""

    def _said(self, *lengths: int) -> str:
        head = len("in panel p0: ")
        entries = [
            (_finding(str(number) * (length - head)), f"p{number}")
            for number, length in enumerate(lengths)
        ]
        (found,) = _once_at_the_default(entries)
        return found.message

    def test_messages_that_just_fit_are_all_said(self):
        assert self._said(550, 550).count("in panel p") == 2

    def test_one_character_more_and_the_last_is_counted_instead(self):
        said = self._said(550, 551)
        assert said.count("in panel p") == 1
        assert said.endswith("and otherwise in 1 more panel")

    def test_the_first_is_said_however_long(self):
        said = self._said(1200, 1200)
        assert said.startswith("in panel p0: 000")
        assert said.endswith("and otherwise in 1 more panel")


def test_a_meta_that_is_no_mapping_is_refused_as_any_other_mapping_is():
    """`check` words it itself (#715); the model's own error is still pydantic's `dict_type`."""
    with pytest.raises(ValidationError) as expected:
        TypeAdapter(dict[str, Any]).validate_python(5)
    with pytest.raises(ValidationError) as caught:
        AssetHead.model_validate({"meta": 5})
    (other,) = expected.value.errors()
    (said,) = [item for item in caught.value.errors() if item["loc"] == ("meta",)]
    assert (said["type"], said["msg"]) == (other["type"], other["msg"])
