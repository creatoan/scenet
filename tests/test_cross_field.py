"""The checks read across a panel's fields, each fault its own (#349, #369).

`cross_field_faults` gives every fault of the names a panel uses and the order its staging
makes, in a fixed order: references (staging, then script, each by index), cycles
(horizontal, then depth), figures. The panel's validators raise the first of their own
family, so the library reads as it always did.
"""

import pytest
import yaml

from scenet import PanelIR, PanelSyntaxError, parse_panel
from scenet.frontends.common import normalise
from scenet.ir import CROSS_FIELD_LATER, cross_field_faults


def _panel(text: str) -> PanelIR:
    """The panel, its fields valid, its cross-field checks left for later."""
    return PanelIR.model_validate(normalise(yaml.safe_load(text)), context=CROSS_FIELD_LATER)


def _faults(text: str, *cut: str) -> list[tuple[str, tuple[str | int, ...]]]:
    return [
        (fault.rule, fault.loc) for fault in cross_field_faults(_panel(text), cut=frozenset(cut))
    ]


def _messages(text: str, *cut: str) -> list[str]:
    return [fault.detail for fault in cross_field_faults(_panel(text), cut=frozenset(cut))]


CAST = "cast: {a: {reference: alice}, b: {reference: bob}}\n"


def test_a_valid_panel_has_none() -> None:
    assert _faults(CAST + "staging: [a left_of b]\nscript:\n  - say: {by: a, text: Hi}\n") == []


def test_the_order_is_staging_then_script_then_cycles_then_figures() -> None:
    text = (
        CAST
        + "staging: [b in_front_of a, a left_of b, b left_of a, a in_front_of b, zed left_of a]\n"
        + "script:\n  - say: {by: maya, text: Hi}\n  - say: {by: a, text: Hi}\n"
        + "  - sfx: {text: BANG, from: kim}\n"
    )
    assert _faults(text) == [
        ("unknown-actor", ("staging", 4)),
        ("unknown-actor", ("script", 0, "say", "by")),
        ("unknown-actor", ("script", 2, "sfx", "from")),
        ("ordering-cycle", ("staging", 2)),
        ("ordering-cycle", ("staging", 0)),
    ]


def test_the_figures_come_last_and_each_is_its_own() -> None:
    text = (
        "cast: {a: {figure: a}, b: {figure: b}}\n"
        "staging: [a looking_at b, b looking_at a]\n"
        "script:\n  - say: {by: kim, text: Hi}\n"
    )
    assert _faults(text) == [
        ("unknown-actor", ("script", 0, "say", "by")),
        ("figure-staging", ("staging", 0)),
        ("figure-staging", ("staging", 1)),
    ]


def test_two_figures_played_by_one_and_a_mixed_cast_are_each_a_fault() -> None:
    text = "cast: {a: {figure: f}, b: {figure: f}, c: {reference: alice}}\n"
    assert _faults(text) == [
        ("conflicting-cast", ("cast", "c", "reference")),
        ("conflicting-cast", ("cast", "b", "figure")),
    ]


def test_staging_between_two_puppets_beside_a_figure_stages_no_figure() -> None:
    # The mixed cast is the fault; a relation naming no figure is not one of its own.
    text = "cast: {a: {figure: f}, b: {reference: alice}, c: {reference: bob}}\n"
    assert _faults(text + "staging: [b left_of c]\n") == [
        ("conflicting-cast", ("cast", "b", "reference")),
    ]


def test_every_member_naming_a_puppet_beside_a_figure_is_a_fault() -> None:
    text = "cast: {a: {figure: a}, b: {figure: b}}\n"
    panel = _panel(text)
    members = {
        "a": panel.cast["a"].model_copy(update={"reference": "alice"}),
        "b": panel.cast["b"].model_copy(update={"pose": "sitting"}),
    }
    found = cross_field_faults(panel.model_copy(update={"cast": members}))
    assert [(fault.rule, fault.loc) for fault in found] == [
        ("conflicting-cast", ("cast", "a", "reference")),
        ("conflicting-cast", ("cast", "b", "pose")),
    ]


def test_two_disjoint_cycles_are_two_faults() -> None:
    text = (
        "cast: {a: {reference: alice}, b: {reference: bob}, c: {reference: alice},"
        " d: {reference: bob}}\n"
        "staging: [a left_of b, c left_of d, b left_of a, d left_of c]\n"
    )
    assert _faults(text) == [("ordering-cycle", ("staging", 2)), ("ordering-cycle", ("staging", 3))]


def test_an_order_two_relations_reach_is_not_a_cycle() -> None:
    # `b` stands after `a` both directly and by way of `c`, and `d` stands before `a`, which
    # the search reaches last: by then `a` is finished, not on the way to anywhere.
    text = (
        "cast: {a: {reference: alice}, b: {reference: bob}, c: {reference: alice},"
        " d: {reference: bob}}\n"
        "staging: [a left_of b, a left_of c, c left_of b, d left_of a]\n"
    )
    assert _faults(text) == []


def test_a_cycle_through_somebody_nobody_casts_is_not_a_cycle() -> None:
    # The relations naming `zed` are faults of their own; the order skips them.
    text = CAST + "staging: [a left_of zed, zed left_of a]\n"
    assert _faults(text) == [("unknown-actor", ("staging", 0)), ("unknown-actor", ("staging", 1))]


def test_a_relation_naming_two_unknown_actors_is_one_fault_naming_both() -> None:
    assert _messages(CAST + "staging: [x left_of y]\n") == [
        "staging relation 'left_of' names unknown actors 'x' as subject and 'y' as object; "
        "cast is ['a', 'b']"
    ]


def test_a_relation_naming_one_unknown_actor_says_which_end() -> None:
    assert _messages(CAST + "staging: [a left_of y, y left_of b]\n") == [
        "staging relation 'left_of' names unknown actor 'y' as object; cast is ['a', 'b']",
        "staging relation 'left_of' names unknown actor 'y' as subject; cast is ['a', 'b']",
    ]


def test_a_name_cut_counts_as_known() -> None:
    text = (
        CAST
        + "staging: [a left_of zed, zed left_of a, b looking_at zed]\n"
        + "script:\n  - say: {by: zed, text: Hi}\n  - sfx: {text: BANG, from: zed}\n"
    )
    assert _faults(text, "zed") == []


def test_a_name_cut_is_known_at_either_end_of_a_relation() -> None:
    text = CAST + "staging: [zed left_of kim, kim left_of zed]\n"
    assert _faults(text, "zed") == [
        ("unknown-actor", ("staging", 0)),
        ("unknown-actor", ("staging", 1)),
    ]
    assert all("'zed'" not in message for message in _messages(text, "zed"))


def test_a_cycle_through_a_name_cut_is_not_judged() -> None:
    text = CAST + "staging: [a left_of zed, zed left_of b, b left_of a]\n"
    assert _faults(text, "zed") == []


def test_a_member_still_cast_is_ordered_though_its_name_was_given_as_cut() -> None:
    text = CAST + "staging: [a left_of b, b left_of a]\n"
    assert _faults(text, "a", "b") == [("ordering-cycle", ("staging", 1))]


def test_somebody_heard_from_off_panel_may_be_looked_at_but_not_staged() -> None:
    text = (
        CAST
        + "staging: [a looking_at carol, carol left_of a]\n"
        + "script:\n  - say: {by: carol, text: Hi, off_panel: true}\n"
    )
    assert _faults(text) == [("unknown-actor", ("staging", 1))]
    assert "speaks from off panel" in _messages(text)[0]


def test_somebody_drawn_is_not_heard_from_off_panel_even_beside_a_cut() -> None:
    text = CAST + "script:\n  - say: {by: a, text: Hi, off_panel: true}\n"
    assert _faults(text, "a") == [("off-panel-speaker", ("script", 0, "say", "by"))]


def test_a_caption_names_nobody_the_cast_must_hold() -> None:
    text = CAST + "script:\n  - caption: {text: Later., kind: spoken, by: narrator}\n"
    assert _faults(text) == []


@pytest.mark.parametrize(
    ("text", "first"),
    [
        (
            CAST + "staging: [a left_of zed]\nscript:\n  - say: {by: maya, text: Hi}\n",
            "names unknown actor 'zed'",
        ),
        (
            CAST + "staging: [a left_of b, b left_of a, a in_front_of b, b in_front_of a]\n",
            "horizontal ordering is cyclic",
        ),
        ("cast: {a: {figure: a}}\nstaging: [a looking_at a2]\n", "names unknown actor 'a2'"),
    ],
)
def test_the_library_refuses_the_first_as_it_always_did(text: str, first: str) -> None:
    with pytest.raises(PanelSyntaxError, match=first):
        parse_panel(text)


@pytest.mark.parametrize(
    "text",
    [
        CAST + "staging: [a left_of zed]\nscript:\n  - say: {by: maya, text: Hi}\n",
        CAST + "staging: [a left_of b, b left_of a, a in_front_of b, b in_front_of a]\n",
        "cast: {a: {figure: a}, b: {figure: b}}\nstaging: [a looking_at b, b looking_at a]\n",
    ],
)
def test_the_library_refuses_the_first_fault_of_all(text: str) -> None:
    with pytest.raises(PanelSyntaxError) as raised:
        parse_panel(text)
    assert _messages(text)[0] in str(raised.value)
