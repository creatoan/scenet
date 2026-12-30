"""An author's key may be called `[key]`, as the step to a mapping's key is written.

A path to a key ends in `[key]`, `("cast", "old man", "[key]")`, as pydantic writes it. A
document with a key of that name ended `check` and `build` in an internal error, or was told
of another line. It is a key like any other: each finding here is the one that `[kez]`, a name
nothing gives a meaning to, gets in its place.
"""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

import scenet
from scenet import ScenetError
from scenet.cli import main
from scenet.compose import lowered
from scenet.diagnostics import Diagnostic, diagnose
from scenet.frontends.common import errors_of, pointed_at
from scenet.frontends.positions import has_path, locate
from scenet.ir import PanelIR
from scenet.steps import KEY, at_the_key

NAMED = '"[key]"'
OTHER = '"[kez]"'

#: The rule each is refused by, and the document with `[key]` alone on the last line it is on.
UNKNOWN = {
    "at-the-top": ("yaml", f"cast: {{}}\n{NAMED}: null\n"),
    "at-the-top-a-mapping": ("yaml", f"cast: {{}}\n{NAMED}:\n  pose: 1\n"),
    "in-a-member": ("yaml", f"cast:\n  a:\n    reference: alice\n    {NAMED}: 1\n"),
    "in-a-listed-member": ("yaml", f"cast:\n  - id: a\n    reference: alice\n    {NAMED}: 1\n"),
    "in-meta": ("yaml", f"meta:\n  title: T\n  {NAMED}: 1\n"),
    "in-a-camera": ("yaml", f"camera:\n  shot: close_up\n  {NAMED}: 1\n"),
    "in-a-line": ("yaml", f"script:\n  - caption:\n      text: Hi.\n      {NAMED}: 1\n"),
    "in-a-panel": ("yaml", f"panels:\n  one:\n    cast: {{}}\n    {NAMED}: 1\n"),
    "in-a-listed-panel": ("yaml", f"panels:\n  - id: one\n    {NAMED}: 1\n"),
    "in-a-panel-s-member": (
        "yaml",
        f"panels:\n  one:\n    cast:\n      a:\n        reference: alice\n        {NAMED}: 1\n",
    ),
    "beside-panels": ("yaml", f"panels: {{one: {{}}, two: {{}}}}\n{NAMED}: 1\n"),
    "in-a-default": (
        "yaml",
        f"cast:\n  a:\n    {NAMED}: 1\n    reference: alice\npanels: {{p: {{}}}}\n",
    ),
    "in-page": ("yaml", f"panels: {{one: {{}}}}\npage:\n  {NAMED}: 1\n"),
    "in-front-matter": ("script", f"---\ncast: {{}}\n{NAMED}: 1\n---\nPANEL 1\nCAPTION: Hi.\n"),
    "in-front-matter-meta": (
        "script",
        f"---\nmeta:\n  {NAMED}: 1\n---\nPANEL 1\nCAPTION: Hi.\n",
    ),
    "in-front-matter-cast": (
        "script",
        f"---\ncast:\n  A:\n    reference: alice\n    {NAMED}: 1\n---\nPANEL 1\nA\nHi.\n",
    ),
}
UNUSABLE = {
    "a-member": ("yaml", f"cast:\n  a: {{reference: alice}}\n  {NAMED}: {{reference: alice}}\n"),
    "a-member-no-mapping": ("yaml", f"cast:\n  a: {{reference: alice}}\n  {NAMED}: 5\n"),
    "a-listed-member": ("yaml", f"cast:\n  - reference: alice\n    id: {NAMED}\n"),
    "a-panel": ("yaml", f"panels:\n  one: {{}}\n  {NAMED}: {{}}\n"),
    "a-panel-no-mapping": ("yaml", f"panels:\n  one: {{}}\n  {NAMED}: 5\n"),
    "a-panel-s-member": (
        "yaml",
        f"panels:\n  one:\n    cast:\n      {NAMED}: {{reference: alice}}\n",
    ),
    "a-script-s-member": (
        "script",
        f"---\ncast:\n  {NAMED}: {{reference: alice}}\n---\nPANEL 1\nCAPTION: Hi.\n",
    ),
}
PLACES = {**UNKNOWN, **UNUSABLE}
ALLOWED = {
    "beneath-an-extension": ("yaml", f"x-tool:\n  {NAMED}: 1\n  deep: [{{{NAMED}: 1}}]\n"),
    "beneath-one-in-a-member": (
        "yaml",
        f"cast: {{a: {{reference: alice, x-tool: {{{NAMED}: 1}}}}}}\n",
    ),
    "beneath-one-in-meta": ("yaml", f"meta: {{title: T, x-tool: {{{NAMED}: 1}}}}\n"),
    "beneath-one-in-front-matter": (
        "script",
        f"---\nx-tool: {{{NAMED}: 1}}\n---\nPANEL 1\nCAPTION: Hi.\n",
    ),
}


def _as_other(value: object) -> str:
    return str(value).replace("[key]", "[kez]")


def _told(found: list[Diagnostic]) -> list[tuple[str, str, object, str]]:
    """Each finding, with the author's word and the step written alike."""
    return [
        (item.rule, _as_other(item.path), item.region, _as_other(item.message)) for item in found
    ]


@pytest.mark.parametrize(("syntax", "text"), PLACES.values(), ids=PLACES)
def test_it_is_told_of_as_any_other_key_is(syntax: str, text: str):
    found = diagnose(text, syntax=syntax)
    assert found
    assert _told(found) == _told(diagnose(text.replace(NAMED, OTHER), syntax=syntax))


@pytest.mark.parametrize(("syntax", "text"), PLACES.values(), ids=PLACES)
def test_build_says_the_same_of_it_as_of_any_other(syntax: str, text: str):
    with pytest.raises(ScenetError) as named:
        scenet.compile(text, syntax=syntax)
    with pytest.raises(ScenetError) as other:
        scenet.compile(text.replace(NAMED, OTHER), syntax=syntax)
    assert _as_other(named.value) == _as_other(other.value)
    assert _as_other(named.value.loc) == _as_other(other.value.loc)


@pytest.mark.parametrize(
    ("rule", "syntax", "text"),
    [
        *(("unknown-key", *place) for place in UNKNOWN.values() if place[0] == "yaml"),
        *(("invalid-identifier", *place) for place in UNUSABLE.values()),
    ],
    ids=[*(name for name, place in UNKNOWN.items() if place[0] == "yaml"), *UNUSABLE],
)
def test_it_is_refused_at_its_own_line(rule: str, syntax: str, text: str):
    line = next(at for at, line in enumerate(text.split("\n"), start=1) if NAMED in line)
    found = [item for item in diagnose(text, syntax=syntax) if item.rule == rule]
    assert [item.region.start.line for item in found if item.region] == [line]


@pytest.mark.parametrize(("syntax", "text"), ALLOWED.values(), ids=ALLOWED)
def test_where_any_name_may_be_written_it_may_be(syntax: str, text: str):
    assert diagnose(text, syntax=syntax) == []
    scenet.compile(text, syntax=syntax)


@pytest.mark.parametrize(("syntax", "text"), PLACES.values(), ids=PLACES)
def test_check_exits_one(tmp_path: Path, syntax: str, text: str):
    path = tmp_path / ("a.script" if syntax == "script" else "a.panel.yaml")
    path.write_text(text, encoding="utf-8")
    assert main(["check", "--quiet", str(path)]) == 1


class TestTheStep:
    def test_it_is_written_as_the_text_it_is_equal_to(self):
        assert json.dumps(["cast", KEY]) == '["cast", "[key]"]'
        assert (KEY, repr(KEY), f"{KEY}") == ("[key]", "'[key]'", "[key]")

    def test_an_unknown_key_of_that_name_is_pointed_at_as_a_key(self):
        assert pointed_at("unknown-key", ("[key]",)) == ("[key]", "[key]")
        assert pointed_at("unknown-key", ("cast", KEY)) == ("cast", KEY)

    def test_a_path_read_back_as_text_leads_to_the_key_as_before(self):
        """The path of a finding, out of JSON, holds the text alone."""
        text = "cast:\n  old man: {}\n"
        assert locate(text, ("cast", "old man", "[key]")) == locate(text, ("cast", "old man", KEY))

    def test_a_path_to_a_key_of_that_name_leads_to_it(self):
        text = 'cast: {}\n"[key]": 5\n'
        region = locate(text, ("[key]",))
        assert region is not None
        assert (region.start.line, region.start.column) == (2, 10)

    def test_only_the_step_is_there_when_no_such_key_is(self):
        assert has_path({"cast": {"a": {}}}, ("cast", "a", KEY))
        assert not has_path({"cast": {"a": {}}}, ("cast", "a", "[key]"))

    def test_a_listed_member_s_key_is_its_id_and_an_author_s_is_its_own(self):
        found = lowered({"cast": [{"id": "a", "[key]": 1}]})
        assert found.where(("cast", "a", KEY)) == ("cast", 0, "id")
        assert found.where(("cast", "a", "[key]")) == ("cast", 0, "[key]")

    def test_pydantic_s_is_told_from_an_author_s(self):
        with pytest.raises(ValidationError) as caught:
            PanelIR.model_validate({"cast": {"old man": {"reference": "alice", "[key]": 1}}})
        steps = {item["type"]: item["loc"][-1] for item in errors_of(caught.value)}
        assert not at_the_key(steps.pop("extra_forbidden"))
        (named,) = steps.values()
        assert at_the_key(named)
