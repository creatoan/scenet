"""A panel written in a list is named by its `id`, as the compiler names it (#370).

A finding's path keeps the place the document writes, `panels[1]`, and so cannot say which
panel that is: the name is held apart, and every report reads it from there.
"""

from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

import scenet
from scenet import diagnostics
from scenet.cli import main
from scenet.compose import Loc, Lowered, lowered
from scenet.diagnostics import Diagnostic, diagnose_source, to_sarif
from scenet.errors import ScenetError

pytest.importorskip("mcp")

from scenet import mcp

GOOD = "cast: [{id: a, reference: alice}]"
BAD = "cast: [{id: a, reference: alice, pose: nope}]"
#: The fault is in the second panel, `two`, at `panels[1]`.
SECOND = f"panels: [{{id: one, {GOOD}}}, {{id: two, {BAD}}}]\n"
PLACE = ("panels", 1, "cast", 0, "pose")


class TestEveryReportNamesIt:
    def test_the_finding(self):
        (item,) = diagnose_source(SECOND)
        assert (item.path, item.panel) == (PLACE, "two")

    def test_the_text(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ):
        monkeypatch.chdir(tmp_path)
        Path("a.scene.yaml").write_text(SECOND, encoding="utf-8")
        assert main(["check", "a.scene.yaml"]) == 1
        assert ": unknown-pose: [panel two] " in capsys.readouterr().err

    def test_sarif(self):
        (result,) = to_sarif(diagnose_source(SECOND))["runs"][0]["results"]
        assert result["locations"][0]["logicalLocations"] == [
            {"name": "two", "fullyQualifiedName": "panels.two", "kind": "object"}
        ]

    def test_mcp(self):
        (item,) = mcp.validate(SECOND).findings
        assert (item.where, item.panel) == ("panels.1.cast.0.pose", "two")

    def test_the_error_a_compile_raises(self):
        with pytest.raises(ScenetError) as caught:
            scenet.compile(SECOND)
        assert caught.value.panel == "two"
        assert [item.panel for item in caught.value.findings] == ["two"]


def _panels(text: str) -> list[tuple[str, str | None]]:
    return [(item.rule, item.panel) for item in diagnose_source(text)]


class TestWhichPanel:
    def test_a_fault_reading_the_list_of_a_panel_s_own_cast(self):
        """Found before the lists are read as mappings, so at an index from the start."""
        text = f"panels: [{{id: one, {GOOD}}}, {{id: two, cast: [{{reference: alice}}]}}]\n"
        (item,) = diagnose_source(text)
        assert (item.path, item.panel) == (("panels", 1, "cast", 0), "two")
        with pytest.raises(ScenetError) as caught:
            scenet.compile(text)
        assert [found.panel for found in caught.value.findings] == ["two"]

    @pytest.mark.parametrize(
        ("second", "rule"),
        [
            pytest.param(f"{{{BAD}}}", "missing-field", id="no id"),
            pytest.param(f"{{id: 2, {BAD}}}", "invalid-identifier", id="an id that is no text"),
            pytest.param(f"{{id: one, {BAD}}}", "duplicate-key", id="the id of another panel"),
            pytest.param("3", "invalid-field", id="not a panel"),
        ],
    )
    def test_an_item_with_no_name_of_its_own_names_no_panel(self, second: str, rule: str):
        """Its index is not a name: `[panel 1]` would be read as the panel called `1`."""
        text = f"panels: [{{id: one, {GOOD}}}, {second}]\n"
        assert _panels(text) == [(rule, None)]
        with pytest.raises(ScenetError) as caught:
            scenet.compile(text)
        assert [item.panel for item in caught.value.findings] == [None]

    @pytest.mark.parametrize(
        "written",
        [
            pytest.param("''", id="empty"),
            pytest.param("a b", id="a space"),
            pytest.param("../two", id="reserved characters"),
            pytest.param("sfx", id="a reserved word"),
        ],
    )
    def test_an_id_that_is_no_identifier_names_no_panel(self, written: str):
        """Nothing compiles under it: `[panel ]` would name a panel there cannot be.

        Neither for the `id` itself, nor for what the item holds: a value, or a list form.
        """
        for cast, rule in ((BAD, "unknown-pose"), ("cast: [{reference: alice}]", "missing-field")):
            text = f"panels: [{{id: one, {GOOD}}}, {{id: {written}, {cast}}}]\n"
            assert _panels(text) == [("invalid-identifier", None), (rule, None)]
            with pytest.raises(ScenetError) as caught:
                scenet.compile(text)
            assert [item.panel for item in caught.value.findings] == [None]

    @pytest.mark.parametrize(
        "written",
        [
            pytest.param("''", id="empty"),
            pytest.param("a b", id="a space"),
            pytest.param("../two", id="reserved characters"),
            pytest.param("sfx", id="a reserved word"),
        ],
    )
    def test_a_key_that_is_no_identifier_names_no_panel_either(self, written: str):
        """One rule for both forms, though this one's path holds what was written (#617)."""
        text = f"panels: {{one: {{{GOOD}}}, {written}: {{{BAD}}}}}\n"
        assert _panels(text) == [("invalid-identifier", None), ("unknown-pose", None)]
        with pytest.raises(ScenetError) as caught:
            scenet.compile(text)
        assert [item.panel for item in caught.value.findings] == [None]

    def test_a_default_is_no_panel_s(self):
        text = f"{BAD}\npanels: [{{id: one}}, {{id: two}}]\n"
        assert _panels(text) == [("unknown-pose", None)]

    def test_a_default_that_fails_validation_is_no_panel_s_in_the_error_either(self):
        text = f"{GOOD}\ncamera: {{shot: nope}}\npanels: [{{id: one}}, {{id: two}}]\n"
        with pytest.raises(ScenetError) as caught:
            scenet.compile(text)
        assert [(item.path, item.panel) for item in caught.value.findings] == [
            (("camera", "shot"), None)
        ]
        assert _panels(text) == [("invalid-field", None)]

    def test_a_fault_taken_from_another_panel_is_that_panel_s(self):
        """`two` is laid over `one`, which writes the masses that conflict."""
        masses = "setting: {masses: [{kind: ground}]}"
        text = (
            f"{GOOD}\nsetting: {{place: street}}\n"
            f"panels: [{{id: two, over: one}}, {{id: one, {masses}}}]\n"
        )
        assert {
            (item.path, item.panel)
            for item in diagnose_source(text)
            if item.rule == "conflicting-setting"
        } == {(("panels", 1, "setting", "masses"), "one")}

    def test_a_lone_panel_has_no_name(self):
        assert _panels(BAD + "\n") == [("unknown-pose", None)]


class _Counted(dict[Loc, Loc]):
    """Where each member was written, counting each one read by going through them."""

    read = 0

    def _each(self, entries: Iterator[Any]) -> Iterator[Any]:
        for entry in entries:
            self.read += 1
            yield entry

    def __iter__(self) -> Iterator[Loc]:
        return self._each(super().__iter__())

    def items(self) -> Any:
        return self._each(iter(super().items()))


class TestWhatItCosts:
    def test_the_list_is_gone_through_once_whatever_the_number_of_faults(
        self, monkeypatch: pytest.MonkeyPatch
    ):
        """Once a fault, a document of 60,000 items took minutes. Counted, not timed.

        Whether the fault is found reading the lists or checking a panel, whose finding is then
        given its place in the list.
        """
        seen: list[_Counted] = []

        def counting(document: dict[str, Any]) -> Lowered:
            found = lowered(document)
            seen.append(_Counted(found.written))
            return Lowered(found.document, found.faults, seen[-1])

        monkeypatch.setattr(diagnostics, "lowered", counting)
        faults = {"missing-field": "cast: [{reference: alice}]", "unknown-pose": BAD}
        kinds = list(faults) * 10
        faulty = ", ".join(f"{{id: p{n}, {faults[kind]}}}" for n, kind in enumerate(kinds))
        found = diagnose_source(f"panels: [{faulty}]\n")
        assert [(item.rule, item.panel) for item in found if item.rule in faults] == [
            (kind, f"p{n}") for n, kind in enumerate(kinds)
        ]
        (written,) = seen
        assert written.read == len(written)


class TestTheField:
    def test_it_is_no_part_of_what_a_finding_is_equal_by_or_of_its_fingerprint(self):
        plain = Diagnostic(rule="unknown-pose", message="m", path=PLACE)
        named = Diagnostic(rule="unknown-pose", message="m", path=PLACE, panel="two")
        assert plain == named
        assert plain.fingerprint() == named.fingerprint()

    def test_it_is_read_from_a_path_that_holds_the_name(self):
        path = ("panels", "two", "cast")
        assert Diagnostic(rule="unknown-pose", message="m", path=path).panel == "two"
        assert Diagnostic(rule="unknown-pose", message="m", path=PLACE).panel is None
        assert Diagnostic(rule="unknown-pose", message="m", path=("panels", "a b")).panel is None

    def test_one_given_another_path_keeps_its_panel_until_told_otherwise(self):
        """As the field says: `replace` cannot tell a name given from one read off the path."""
        item = Diagnostic(rule="unknown-pose", message="m", path=("panels", "two", "cast"))
        moved = ("panels", "one", "cast")
        assert replace(item, path=moved).panel == "two"
        assert replace(item, path=moved, panel=None).panel == "one"
        assert replace(item, path=("cast",), panel=None).panel is None
