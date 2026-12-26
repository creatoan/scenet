"""Behaviours of `scenet.compose` the mutation run found nothing checking (#579)."""

import pytest

from scenet import PageLayout, SettingSpec
from scenet.compose import (
    Lowered,
    _declared,
    _reader,
    keys_at,
    keys_in,
    lowered,
    relation_text,
)


def test_a_union_is_read_through_to_the_model_it_holds():
    assert _reader(int | SettingSpec) is SettingSpec
    assert _reader(SettingSpec | None) is SettingSpec


def test_a_surface_key_comes_last_among_a_models_declared_keys():
    declared = _declared(SettingSpec)
    assert declared is not None
    assert list(declared)[-1] == "place"
    keys = keys_at(("setting",))
    assert keys is not None
    assert keys[-1] == "place"


def test_a_value_with_no_reader_has_no_declared_keys():
    assert _declared(None) is None


def test_a_step_below_a_free_form_value_is_unknown():
    assert keys_at(("setting", "place", "anything")) is None


def test_each_scene_key_alone_makes_the_document_a_scene():
    for key in ("panels", "pages", "page"):
        assert "panels" in (keys_at((), {key: {}}) or ()), key
    assert "panels" not in (keys_at((), {"PAGES": {}, "PAGE": {}}) or ())
    assert "panels" not in (keys_at(()) or ())


def test_keys_in_a_model_with_no_step_are_its_own():
    assert keys_in(PageLayout) == keys_in(PageLayout, ())
    assert "pages" in (keys_in(PageLayout) or ())


def test_a_path_is_mapped_through_a_prefix_of_one_step():
    found = Lowered(document={}, written={("a",): ("b", 0)})
    assert found.where(("a", "k")) == ("b", 0, "k")


@pytest.mark.parametrize(
    ("relation", "sentence"),
    [
        ({"object": "bob", "predicate": "left_of", "subject": "alice"}, "alice left_of bob"),
        ({"subject": "alice", "object": "bob"}, "alice  bob"),
        ("alice left_of bob", "alice left_of bob"),
    ],
    ids=["mapping", "a-part-missing", "text"],
)
def test_a_relation_reads_as_its_sentence(relation: object, sentence: str):
    """Subject, predicate, object, whatever order the mapping wrote them in; a part it does
    not write is left blank."""
    assert relation_text(relation) == sentence


def test_an_id_that_is_not_text_is_quoted_back_with_how_to_write_it():
    (fault,) = lowered({"cast": [{"id": 7}]}).faults
    assert fault.message == "a cast member's `id` is text: quote it, `id: '7'`"
