"""`check` cuts what is at fault and reads the rest, and speaks only of what is written.

A line cut leaves a stand-in, which no finding may be about; and a cast is counted as it is
written, whoever was cut from it.
"""

import io
from pathlib import Path

import pytest
from fontTools import subset
from fontTools.ttLib import TTFont

import scenet
from scenet.diagnostics import Diagnostic, diagnose
from scenet.limits import LIMITS, past

CAST = "cast: {a: {reference: alice}, b: {reference: bob}}\n"
#: No `x` in it, the letter of the caption that stands in for a line.
LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwyz ."
LONG = "word " * (LIMITS.characters_per_text // 4)
Path_ = tuple[str | int, ...]


def _face() -> bytes:
    """A shipped face with no `x`."""
    face = TTFont(next(iter(sorted((Path(scenet.__file__).parent / "fonts").rglob("*.*tf")))))
    cutter = subset.Subsetter(subset.Options(notdef_outline=True))
    cutter.populate(text=LETTERS)
    cutter.subset(face)
    written = io.BytesIO()
    face.save(written)
    return written.getvalue()


def _said(found: list[Diagnostic]) -> set[tuple[str, Path_]]:
    return {(item.rule, item.path) for item in found}


def _yaml(line: str) -> str:
    return f"{CAST}lettering: {{font: mine.ttf}}\nscript: [{line}]\n"


def _script(body: str) -> str:
    head = "---\ncast: {A: {reference: alice}}\nlettering: {font: mine.ttf}\n---\nPANEL 1\n"
    return head + body


class TestALineCutIsNotSaidToBeAnotherOne:
    @pytest.mark.parametrize(
        ("line", "said"),
        [
            ("{say: {by: zed, text: Hi}}", ("unknown-actor", "say", "by")),
            ("{sfx: {from: zed, text: Hi}}", ("unknown-actor", "sfx", "from")),
            (f"{{say: {{by: a, text: {LONG}}}}}", ("limit", "say", "text")),
            (f"{{caption: {{text: {LONG}}}}}", ("limit", "caption", "text")),
            ("{say: {by: a}}", ("missing-field", "say", "text")),
        ],
        ids=["nobody-speaks", "nobody-sounds", "a-long-line", "a-long-caption", "no-text"],
    )
    @pytest.mark.parametrize("scene", [False, True], ids=["panel", "scene"])
    def test_in_yaml(self, line: str, said: tuple[str, str, str], *, scene: bool):
        rule, verb, key = said
        text = _yaml(line)
        prefix: Path_ = ()
        if scene:
            text = text.replace("script:", "panels:\n  one:\n    script:")
            prefix = ("panels", "one")
        found = diagnose(text, syntax="yaml", base={"mine.ttf": _face()})
        assert _said(found) == {(rule, (*prefix, "script", 0, verb, key))}

    @pytest.mark.parametrize(
        ("body", "said"),
        [
            (f"A\n{LONG}\n", {("limit", ("say", "text"))}),
            ("@cast: {A: null}\nA\nHi.\n", {("unknown-actor", ("say", "by"))}),
        ],
        ids=["a-long-line", "nobody-speaks"],
    )
    def test_in_a_comic_script(self, body: str, said: set[tuple[str, Path_]]):
        found = diagnose(_script(body), syntax="script", base={"mine.ttf": _face()})
        assert _said(found) == {(rule, ("panels", "1", "script", 0, *at)) for rule, at in said}

    def test_a_letter_that_is_written_is_still_said(self):
        text = _yaml("{say: {by: zed, text: Hi}}, {say: {by: a, text: axe}}")
        found = diagnose(text, syntax="yaml", base={"mine.ttf": _face()})
        assert _said(found) == {
            ("unknown-actor", ("script", 0, "say", "by")),
            ("missing-glyph", ("script", 1, "say", "text")),
        }


def test_a_key_cut_from_a_member_hides_nothing_of_the_others():
    found = diagnose("cast: {a: {reference: nobody, posse: 1}}\n", syntax="yaml")
    assert _said(found) == {
        ("unknown-key", ("cast", "a", "posse")),
        ("unknown-puppet", ("cast", "a", "reference")),
    }


class TestACastPastItsLimitIsSaidBesideAMemberAtFault:
    """With how many are written, whoever was cut and whatever stands in for them."""

    FAULTS = (
        ("{reference: alice, figure: ana}", "conflicting-cast", "reference"),
        ("{reference: [1]}", "invalid-field", "reference"),
        ("{reference: alice, posse: 1}", "unknown-key", "posse"),
    )

    def _members(self, count: int, fault: str) -> str:
        kept = ", ".join(f"m{index}: {{reference: alice}}" for index in range(count - 1))
        return f"cast: {{{kept}, bad: {fault}}}\n"

    @pytest.mark.parametrize(("fault", "rule", "key"), FAULTS, ids=[rule for _, rule, _ in FAULTS])
    @pytest.mark.parametrize("over", [1, 2, 5])
    def test_in_a_panel(self, fault: str, rule: str, key: str, over: int):
        count = LIMITS.actors_per_panel + over
        found = diagnose(self._members(count, fault), syntax="yaml")
        assert _said(found) >= {("limit", ("cast",))}
        (limit,) = [item for item in found if item.rule == "limit"]
        assert limit.message == past("actors_per_panel", count, LIMITS.actors_per_panel)
        if rule == "conflicting-cast":
            assert (rule, ("cast", "bad", key)) in _said(found)

    def test_figures_are_counted_as_written_too(self):
        count = LIMITS.actors_per_panel + 1
        kept = ", ".join(f"m{index}: {{figure: f{index}}}" for index in range(count - 1))
        text = (
            f"cast: {{{kept}, bad: {{reference: alice, figure: ana}}}}\nsetting: {{image: p.png}}\n"
        )
        assert {("limit", ("cast",)), ("conflicting-cast", ("cast", "bad", "reference"))} <= _said(
            diagnose(text, syntax="yaml")
        )

    @pytest.mark.parametrize("fault", [fault for fault, _, _ in FAULTS])
    def test_a_cast_at_its_limit_is_not_said(self, fault: str):
        found = diagnose(self._members(LIMITS.actors_per_panel, fault), syntax="yaml")
        assert "limit" not in {item.rule for item in found}

    def test_another_limit_does_not_stand_for_it(self):
        members = self._members(LIMITS.actors_per_panel + 1, "{reference: alice, figure: ana}")
        found = diagnose(f"{members}script: [{{caption: {{text: {LONG}}}}}]\n", syntax="yaml")
        assert _said(found) >= {("limit", ("cast",)), ("limit", ("script", 0, "caption", "text"))}

    def test_a_scene_s_default_is_said_once_at_the_default(self):
        members = self._members(LIMITS.actors_per_panel + 1, "{reference: alice, figure: ana}")
        found = diagnose(members + "panels: {one: {}, two: {}}\n", syntax="yaml")
        assert [item.path for item in found if item.rule == "limit"] == [("cast",)]

    def test_a_comic_script_s_panel_is_counted_too(self):
        """Its cast is who its own `@cast:` adds, with whoever speaks in it."""
        members = self._members(LIMITS.actors_per_panel + 1, "{reference: alice, figure: ana}")
        found = diagnose(f"PANEL 1\n@{members}CAPTION: Hi.\n", syntax="script")
        assert _said(found) == {
            ("limit", ("panels", "1", "cast")),
            ("conflicting-cast", ("panels", "1", "cast", "bad", "reference")),
        }
        (limit,) = [item for item in found if item.rule == "limit"]
        assert limit.message.startswith("line 2: in PANEL 1, at cast: a panel casts at most ")
