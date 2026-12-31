"""A fault in a value a panel takes through `over:` is one fault, where that value is written.

A panel over another writes only what it changes. What it takes was reported in the panel that
takes it, which may write nothing there, and once for each such panel.
"""

from importlib.resources import files
from pathlib import Path
from typing import Any

import pytest

import scenet
from scenet import ScenetError
from scenet.cli import main
from scenet.findings import Diagnostic
from scenet.frontends.positions import Origins
from scenet.steps import KEY

ALICE = "{reference: alice, pose: pointing}"
WRONG = "cast: {a: {reference: alice, pose: nosuch}}"
#: A line, and a type size no balloon of it can be placed at.
SAYS = "cast: {x: {reference: alice}}, script: [{say: {by: x, text: hi}}]"
TOO_BIG = "lettering: {size: 900}"


def _errors(folder: Path, text: str, name: str = "a.scene.yaml") -> list[Diagnostic]:
    document = folder / name
    document.write_text(text, encoding="utf-8")
    return [item for item in scenet.check(document, deep=True) if item.level == "error"]


def _refused(folder: Path, text: str, name: str = "a.scene.yaml") -> ScenetError:
    """The compile's error, once held to be at the place of one of the check's findings."""
    found = _errors(folder, text, name)
    with pytest.raises(ScenetError) as caught:
        scenet.compile(folder / name)
    assert (caught.value.rule, caught.value.loc) in [(item.rule, item.path) for item in found]
    return caught.value


@pytest.mark.parametrize(
    "panels",
    [
        f"{{one: {{{WRONG}}}, two: {{over: one}}, three: {{over: two}}}}",
        f"{{three: {{over: two}}, two: {{over: one}}, one: {{{WRONG}}}}}",
    ],
    ids=["below", "above"],
)
def test_it_is_one_finding_however_many_panels_take_it(tmp_path: Path, panels: str):
    (found,) = _errors(tmp_path, f"panels: {panels}\n")
    assert (found.path, found.panel) == (("panels", "one", "cast", "a", "pose"), "one")
    assert found.message.startswith("puppet 'alice' has no pose")
    assert _refused(tmp_path, f"panels: {panels}\n").loc == found.path


def test_the_nearest_panel_up_the_chain_that_writes_it_has_it(tmp_path: Path):
    text = (
        f"panels:\n  one: {{cast: {{a: {ALICE}}}}}\n"
        "  two: {over: one, cast: {a: {pose: nosuch}}}\n  three: {over: two}\n"
    )
    (found,) = _errors(tmp_path, text)
    assert (found.path[1], found.panel) == ("two", "two")
    assert found.region is not None
    assert found.region.start.line == 3


@pytest.mark.parametrize("paged", [False, True])
@pytest.mark.parametrize("listed", [False, True])
def test_one_only_a_panel_over_it_has_says_which(tmp_path: Path, *, paged: bool, listed: bool):
    """The value may be right where it is written: the message says who meets the fault."""
    panels = (
        f"[{{id: one, {SAYS}}}, {{id: two, over: one, {TOO_BIG}}}]"
        if listed
        else f"{{one: {{{SAYS}}}, two: {{over: one, {TOO_BIG}}}}}"
    )
    page = "page: {size: [800, 800]}\npages: [{tiers: [{panels: [one, two]}]}]\n"
    text = f"{page if paged else ''}panels: {panels}\n"
    (found,) = _errors(tmp_path, text)
    assert found.path == ("panels", 0 if listed else "one", "script", 0)
    assert found.panel == "two"
    assert found.message.startswith("in panel two: no legal position")
    error = _refused(tmp_path, text)
    assert (error.loc, error.panel) == (found.path, "two")


def test_panels_that_do_not_agree_are_each_said(tmp_path: Path):
    text = (
        "panels:\n  one: {cast: {a: {reference: alice, pose: nosuch}}}\n"
        "  two: {over: one, cast: {a: {reference: bob}}}\n"
    )
    (found,) = _errors(tmp_path, text)
    assert (found.path[1], found.panel) == ("one", "one")
    assert "in panel one: puppet 'alice'" in found.message
    assert "in panel two: puppet 'bob'" in found.message


def test_a_key_that_is_missing_is_the_panel_s_own(tmp_path: Path):
    """One takes Alice away, and the next casts her anew: nothing is left of the first."""
    text = (
        f"panels:\n  one: {{cast: {{a: {ALICE}}}}}\n  two: {{over: one, cast: {{a: null}}}}\n"
        "  three: {over: two, cast: {a: {pose: pointing}}}\n"
    )
    (found,) = _errors(tmp_path, text)
    assert (found.rule, found.path[:2], found.panel) == (
        "missing-field",
        ("panels", "three"),
        "three",
    )


OVER_ONE = "over: one, cast: {b: null}"


@pytest.mark.parametrize(
    ("panels", "said"),
    [
        (f"two: {{{OVER_ONE}}}, three: {{{OVER_ONE}}}", "in panels two and three: script entry 0"),
        (
            ", ".join(f"p{n}: {{{OVER_ONE}}}" for n in range(1, 8)),
            "in panels p1, p2, p3, p4, p5 and 2 more: script entry 0",
        ),
        (
            f"two: {{{OVER_ONE}}}, three: {{over: one, cast: {{a: null, b: null}}}}",
            "in panel two: script entry 0",
        ),
    ],
    ids=["two", "seven", "two that differ"],
)
def test_every_panel_over_it_that_has_it_is_said(tmp_path: Path, panels: str, said: str):
    """The line is right in the panel that writes it: each of the others is to be put right."""
    cast = "{a: {reference: alice}, b: {reference: bob}}"
    one = f"{{cast: {cast}, script: [{{say: {{by: b, text: hi}}}}]}}"
    (found,) = _errors(tmp_path, f"panels: {{one: {one}, {panels}}}\n")
    assert found.path == ("panels", "one", "script", 0, "say", "by")
    assert found.message.startswith(said)
    assert ("; in panel three: " in found.message) == ("a: null" in panels)


def test_so_is_every_one_only_a_compile_finds_it_in(tmp_path: Path):
    borrowers = f"two: {{over: one, {TOO_BIG}}}, three: {{over: one, {TOO_BIG}}}"
    (found,) = _errors(tmp_path, f"panels: {{one: {{{SAYS}}}, {borrowers}}}\n")
    assert (found.path, found.panel) == (("panels", "one", "script", 0), "two")
    assert found.message.startswith("in panels two and three: no legal position")


def test_and_none_when_the_panel_that_writes_it_has_it(tmp_path: Path):
    """Put right there, it is right in the others."""
    (found,) = _errors(tmp_path, f"panels: {{one: {{{WRONG}}}, two: {{over: one}}}}\n")
    assert "in panel" not in found.message


@pytest.mark.parametrize(
    ("one", "path"),
    [
        ("cast: {a: {pose: pointing}}", ("cast", "a", "reference")),
        (
            "cast: {a: {reference: alice}}, script: [{say: {by: a}}]",
            ("script", 0, "say", "text"),
        ),
        ("setting: {masses: [{plane: sky}]}", ("setting", "masses", 0, "kind")),
    ],
    ids=["member", "line", "mass"],
)
def test_a_missing_key_is_where_what_it_is_missing_from_is_written(
    tmp_path: Path, one: str, path: tuple[str | int, ...]
):
    text = f"panels: {{one: {{{one}}}, two: {{over: one}}, three: {{over: two}}}}\n"
    missing = [item for item in _errors(tmp_path, text) if item.rule == "missing-field"]
    assert [(item.path, item.panel) for item in missing] == [(("panels", "one", *path), "one")]


def test_and_in_the_nearest_panel_that_writes_some_of_it(tmp_path: Path):
    text = (
        "panels:\n  one: {cast: {a: {pose: pointing}}}\n"
        "  two: {over: one, cast: {a: {at: left_third}}}\n  three: {over: two}\n"
    )
    assert [item.path[1] for item in _errors(tmp_path, text)] == ["one", "two"]


class TestWhoWritesAValue:
    def test_a_long_chain_is_walked_once_for_a_path(self):
        """Each panel asks of the one below it: from the top each time, it is their square."""
        looked: list[str] = []

        class Counted(dict[str, Any]):
            def get(self, key: object, default: object = None) -> Any:
                looked.append(str(key))
                return super().get(str(key), default)

        count = 400
        panels = {"p0": Counted(staging=["a left_of b"])}
        panels |= {f"p{n}": Counted(over=f"p{n - 1}") for n in range(1, count)}
        origins = Origins(written=panels)
        for path in (("staging", 0), ("staging", 1)):
            for name in panels:
                assert origins.writer(name, path) == "p0"
            assert origins.writer(f"p{count - 1}", path) == "p0"
        assert len(looked) <= 2 * count

    @pytest.mark.parametrize("asked", [("two", "three"), ("three", "two"), ("three",)])
    def test_whatever_was_asked_before(self, asked: tuple[str, ...]):
        origins = Origins(
            written={
                "one": {"cast": {"a": {"pose": "x"}}},
                "two": {"over": "one", "cast": {"a": {"at": "left"}}},
                "three": {"over": "two"},
            }
        )
        for name in asked:
            assert origins.writer(name, ("cast", "a", "reference")) == "two"
            assert origins.writer(name, ("cast", "a", "pose")) == "one"

    def test_a_key_and_a_value_of_a_key_named_key_are_two(self):
        origins = Origins(written={"one": {"cast": {"a": {KEY: 1}}}, "two": {"over": "one"}})
        two = Origins(
            written={**origins.written, "two": {"over": "one", "cast": {"a": {"at": "left"}}}}
        )
        assert two.writer("two", ("cast", "a", "[key]")) == "one"
        assert two.writer("two", ("cast", "a", KEY)) == "two"

    def test_a_list_a_panel_writes_holds_nothing_of_the_one_below(self):
        origins = Origins(
            written={
                "one": {"script": [{"say": {"text": "hi"}}]},
                "two": {"over": "one", "script": [{"say": {}}]},
            }
        )
        assert origins.writer("two", ("script", 0, "say", "text")) == "two"


def test_a_default_at_the_top_stays_there(tmp_path: Path):
    (found,) = _errors(tmp_path, f"{WRONG}\npanels: {{one: {{}}, two: {{over: one}}}}\n")
    assert (found.path, found.panel) == (("cast", "a", "pose"), None)


class TestInAScript:
    def _script(self, first: str, second: str) -> str:
        return f"PANEL 1\n{first}\nA\nHi.\n\nPANEL 2\n@over: 1\n{second}\nA\nHo.\n"

    @pytest.mark.parametrize(
        ("directive", "rule"),
        [
            ("@cast: {A: {reference: alice, pose: nosuch}}", "unknown-pose"),
            ("@cast: {A: {reference: alice, posse: 1}}", "unknown-key"),
        ],
        ids=["a name", "a panel that does not validate"],
    )
    def test_it_is_one_finding_at_the_directive(self, tmp_path: Path, directive: str, rule: str):
        text = self._script(directive, "@shot: close_up")
        (found,) = _errors(tmp_path, text, "a.script")
        assert (found.rule, found.path[:3], found.panel) == (rule, ("panels", "1", "cast"), "1")
        assert found.region is not None
        assert found.region.start.line == 2
        assert _refused(tmp_path, text, "a.script").loc == found.path

    def test_one_only_the_panel_over_it_has_says_which(self, tmp_path: Path):
        """The first panel's puppet has a pose, and Alice, whom the second casts, has not."""
        alice = files("scenet") / "assets" / "library" / "alice.puppet.yaml"
        other = alice.read_text(encoding="utf-8")
        assert "poses:\n" in other
        (tmp_path / "other.puppet.yaml").write_text(
            other.replace("poses:\n", "poses:\n  of_its_own: {elbow_l: -5}\n"), encoding="utf-8"
        )
        text = (
            "PANEL 1\n@cast: {A: {reference: other.puppet.yaml, pose: of_its_own}}\nA\nHi.\n\n"
            "PANEL 2\n@over: 1\n@cast: {A: {reference: alice}}\nA\nHo.\n"
        )
        (found,) = _errors(tmp_path, text, "a.script")
        assert (found.path, found.panel) == (("panels", "1", "cast", "A", "pose"), "2")
        assert found.region is not None
        assert found.region.start.line == 2
        assert found.message.startswith("in panel 2: ")
        error = _refused(tmp_path, text, "a.script")
        assert (error.loc, error.panel) == (found.path, "2")


def test_the_text_of_a_check_names_the_panel_once(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    document = tmp_path / "a.scene.yaml"
    document.write_text(f"panels: {{one: {{{SAYS}}}, two: {{over: one, {TOO_BIG}}}}}\n", "utf-8")
    assert main(["check", "--deep", str(document)]) == 1
    printed = "".join(capsys.readouterr())
    assert "balloon-placement: in panel two: no legal position" in printed
    assert "[panel two]" not in printed


def test_a_script_says_every_panel_too_and_never_that_the_line_is_in_another(tmp_path: Path):
    """The puppet is written in panel 1, and two panels each add a figure to it."""
    script = "PANEL 1\n@cast: {A: {reference: alice}}\nA\nHi.\n"
    over = "\nPANEL %s\n@over: 1\n@cast: {A: {figure: ana}}\nA\nHi.\n"
    (found,) = _errors(tmp_path, script + over % 2, "a.script")
    assert (found.path[:4], found.panel) == (("panels", "1", "cast", "A"), "2")
    assert found.message.startswith("line 2: once in PANEL 2: cast member 'A' names a puppet")
    assert str(_refused(tmp_path, script + over % 2, "a.script")).endswith(found.message)
    (found,) = _errors(tmp_path, script + over % 2 + over % 3, "a.script")
    assert found.message.startswith("in panels 2 and 3: cast member 'A' names a puppet")
    assert found.region is not None
    assert found.region.start.line == 2
