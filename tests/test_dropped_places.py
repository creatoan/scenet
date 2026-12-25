"""A staging fault is at its own entry, whatever relations the panel dropped before it.

A panel that leaves somebody out drops every relation naming them, and what was left was
counted from nought: a fault in the second relation was said at the first, at its line and
its path, by `scenet check` and by `scenet build`. A relation is dropped where a `null`
takes a member out, where one speaks from off panel, and where a comic script's panel does
not draw one its front matter casts.
"""

import re
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

import scenet
from scenet.diagnostics import Diagnostic, diagnose
from scenet.errors import ScenetError
from scenet.mcp import validate

DROPPED = ["A left_of B", "B behind A", "{subject: B, predicate: left_of, object: C}"]
HELD = ["A left_of C", "C ground_shared_with A", "{subject: A, predicate: in_front_of, object: C}"]
#: One fault in one relation, by its rule: found reading it, validating it, and by the names.
FAULTS = {
    "A beside C": "invalid-field",
    "A left_of A": "reflexive-relation",
    "{subject: A, predicate: beside, object: C}": "invalid-field",
    "{subject: A, predicate: left_of, object: C, zzz: 1}": "unknown-key",
    "A left_of GHOST": "unknown-actor",
    "C left_of A": "ordering-cycle",
}

CAST = "cast:\n  A: {reference: alice}\n  B: {reference: bob}\n  C: {reference: alice}\n"


def _staging(relations: list[str], indent: str = "") -> str:
    return "".join([f"{indent}staging:\n", *(f"{indent}  - {item}\n" for item in relations)])


def _member_null(relations: list[str]) -> str:
    return CAST.replace("B: {reference: bob}", "B: null") + _staging(relations)


def _scene_default(relations: list[str]) -> str:
    return f"{CAST}{_staging(relations)}panels:\n  p:\n    cast: {{B: null}}\n"


def _scene_own(relations: list[str]) -> str:
    return f"{CAST}panels:\n  p:\n    cast: {{B: null}}\n{_staging(relations, '    ')}"


def _script(relations: list[str], panel: str, *, own: bool = False) -> str:
    front, staged = ("", _staging(relations)) if not own else (_inline(relations), "")
    return f"---\n{CAST}{staged}---\nPANEL 1\n{front}{panel}\nA: Hi.\n\nC: Hi.\n"


def _inline(relations: list[str]) -> str:
    return f"@staging: [{', '.join(relations)}]\n"


YAML = {"lone panel": _member_null, "scene's default": _scene_default, "scene's panel": _scene_own}
SCRIPT: dict[str, dict[str, Any]] = {
    "not drawn": {"panel": ""},
    "off panel": {"panel": "\nB (OP): Hi.\n"},
    "null": {"panel": "@cast: {B: null}\n"},
    "own staging, off panel": {"panel": "\nB (OP): Hi.\n", "own": True},
    "own staging, null": {"panel": "@cast: {B: null}\n", "own": True},
}


@st.composite
def _staged(draw: st.DrawFn) -> tuple[list[str], int, str]:
    """Relations that hold and that are dropped, in any order, one fault among them."""
    # First, so that a cycle is closed by the fault: of two relations, the later is at fault.
    held = ["A left_of C", *draw(st.lists(st.sampled_from(HELD), max_size=2))]
    before = draw(st.permutations([*held, *draw(st.lists(st.sampled_from(DROPPED), max_size=3))]))
    after = draw(st.lists(st.sampled_from([*HELD, *DROPPED]), max_size=2))
    fault = draw(st.sampled_from(sorted(FAULTS)))
    return [*before, fault, *after], len(before), fault


def _the_fault(text: str, syntax: str) -> Diagnostic:
    (found,) = [item for item in diagnose(text, syntax=syntax) if item.level == "error"]
    return found


def _staging_index(path: tuple[str | int, ...]) -> object:
    return path[path.index("staging") + 1]


@given(st.sampled_from(sorted(YAML)), _staged())
def test_in_yaml(form: str, staged: tuple[list[str], int, str]):
    relations, index, fault = staged
    text = YAML[form](relations)
    line = text.split("\n").index("staging:" if form != "scene's panel" else "    staging:") + 1
    found = _the_fault(text, "yaml")
    assert found.region is not None
    where = (found.rule, _staging_index(found.path), found.region.start.line)
    if fault == "C left_of A":
        # Which relation closes the cycle is the search's to say: either is written.
        assert found.rule == "ordering-cycle"
        assert relations[int(str(where[1]))] in {"A left_of C", "C left_of A"}
        assert where[2] == line + int(str(where[1])) + 1
    else:
        assert where == (FAULTS[fault], index, line + index + 1)
    # `build` and MCP say the same place.
    with pytest.raises(ScenetError) as raised:
        scenet.compile(text, syntax="yaml")
    assert raised.value.loc == found.path
    said = re.findall(r"at staging\.(\d+)", str(raised.value))
    assert set(said) <= {str(where[1])}
    (told,) = [item for item in validate(text).findings if item.level == "error"]
    assert (told.where, told.line) == (".".join(map(str, found.path)), where[2])


@given(st.sampled_from(sorted(SCRIPT)), _staged())
def test_in_a_comic_script(form: str, staged: tuple[list[str], int, str]):
    relations, index, fault = staged
    text = _script(relations, **SCRIPT[form])
    found = _the_fault(text, "script")
    at = _staging_index(found.path)
    assert found.rule == FAULTS[fault]
    if fault == "C left_of A":
        assert relations[int(str(at))] in {"A left_of C", "C left_of A"}
    else:
        assert at == index
    # The message says the place too, and `build` says the same message.
    assert set(re.findall(r"staging\.(\d+)", found.message)) <= {str(at)}
    with pytest.raises(ScenetError) as raised:
        scenet.compile(text, syntax="script")
    assert str(raised.value) == found.message


def test_one_fault_of_a_default_is_one_finding():
    """One panel drops the relation before it and one does not: it is the same relation."""
    text = f"{CAST}{_staging(['A left_of B', 'A left_of GHOST'])}panels:\n"
    found = [
        item
        for item in diagnose(f"{text}  p: {{cast: {{B: null}}}}\n  q: {{}}\n", syntax="yaml")
        if item.level == "error"
    ]
    assert [item.path for item in found] == [("staging", 1)]


def test_a_note_names_the_relation_written_not_its_place_among_those_kept():
    """A relation dropped after one about somebody the panel never drew, which is no note."""
    text = _script(["A left_of B", "A left_of C"], "").replace("C: Hi.", "C (OP): Hi.")
    assert [(item.rule, item.path) for item in diagnose(text, syntax="script")] == [
        ("dropped-relation", ("panels", "1", "staging", 1))
    ]


def test_a_default_no_panel_reads_is_at_its_own_entry():
    fault = "{subject: A, predicate: beside, object: C}"
    text = (
        CAST.replace("B: {reference: bob}", "B: null")
        + _staging(["A left_of B", fault])
        + "panels:\n  p: {staging: []}\n"
    )
    found = _the_fault(text, "yaml")
    assert found.path == ("staging", 1, "predicate")
    with pytest.raises(ScenetError) as raised:
        scenet.compile(text, syntax="yaml")
    assert raised.value.loc == found.path


@pytest.mark.parametrize("form", sorted(YAML))
def test_a_relation_dropped_then_one_left_out_for_its_fault(form: str):
    """Two shifts at once: the first relation goes with `B`, the second for its own fault."""
    text = YAML[form](["A left_of B", "A beside C", "B behind C", "A left_of GHOST", "C left_of C"])
    lines = [item.strip() for item in text.split("\n")]
    found = [item for item in diagnose(text, syntax="yaml") if item.level == "error"]
    said = {
        (item.rule, _staging_index(item.path), item.region and item.region.start.line)
        for item in found
    }
    first = lines.index("- A left_of B") + 1
    assert said == {
        ("invalid-field", 1, first + 1),
        ("unknown-actor", 3, first + 3),
        ("reflexive-relation", 4, first + 4),
    }


def test_a_comic_scripts_relation_dropped_then_one_left_out_for_its_fault():
    text = _script(["A left_of B", "A beside C", "A left_of GHOST"], "")
    found = [item for item in diagnose(text, syntax="script") if item.level == "error"]
    assert {(item.rule, item.path) for item in found} == {
        ("invalid-field", ("staging", 1)),
        ("unknown-actor", ("staging", 2)),
    }


@pytest.mark.parametrize("form", sorted(YAML))
def test_an_unknown_key_after_a_dropped_relation_is_at_the_key(form: str):
    """At the key, as anywhere else, and not at its value."""
    fault = "{subject: A, predicate: left_of, object: C, zzz: 1}"
    text = YAML[form](["A left_of B", fault])
    found = _the_fault(text, "yaml")
    assert found.region is not None
    line = text.split("\n")[found.region.start.line - 1]
    assert line[found.region.start.column - 1 :].startswith("zzz: 1")


def test_an_unknown_key_after_an_entry_left_out_is_at_the_key():
    text = "script: [{caption: null}, {sfx: {at: nowhere}}]\n"
    (found,) = [item for item in diagnose(text, syntax="yaml") if item.rule == "unknown-key"]
    assert found.path == ("script", 1, "sfx", "at")
    assert found.region is not None
    assert text[found.region.start.column - 1 :].startswith("at: nowhere")
