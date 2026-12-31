"""A finding names its panel, in every rule the deep check can raise (#370).

Each rule's corpus document is put third in a scene, after two clean panels, and checked
deep: the finding's path must start with that panel and its place must lie inside it. A
rule with no document, and no reason to have none, fails here, so a new rule cannot join
the catalogue without being held to this.
"""

import json
import re
from pathlib import Path
from typing import Any

import pytest

import scenet.cli
import scenet.diagnostics
from scenet.cli import main
from scenet.diagnostics import RULES, Diagnostic, diagnose, diagnose_source
from scenet.errors import (
    PanelSyntaxError,
    ScenetError,
    UnknownPoseError,
    UnknownPuppetError,
)
from scenet.frontends.positions import locate
from scenet.frontends.yaml_front import parse_scene

CORPUS = Path(__file__).resolve().parent / "rule_corpus"
GALLERY = Path(__file__).resolve().parents[1] / "examples" / "gallery"

#: Rules a finding cannot be panel-located for, each with the reason.
_DOCUMENT = "a fault of the whole document: its path is empty or starts at the document"
_NO_PANEL = "raised outside checking a document, so there is no panel to name"
_YAML = "a fault of the YAML text, found before panels exist and placed by its region alone"
NOT_PANEL_LOCATED: dict[str, str] = {
    "syntax": _YAML,
    "duplicate-key": _YAML,
    "yaml-tag": _YAML,
    "yaml-anchor": _YAML,
    "yaml-merge-key": _YAML,
    "not-a-mapping": _DOCUMENT,
    "language-version": _DOCUMENT,
    "not-yet": _DOCUMENT,
    "document-kind": _DOCUMENT,
    "page-layout": "about the pages, which lie outside every panel",
    "duplicate-panel": "a comic script's: its fixture is a script, not a panel",
    "panel-count": "a comic script's: its fixture is a script, not a panel",
    "looks-like-dialogue": "a comic script's: its fixture is a script, not a panel",
    "looks-like-directive": "a comic script's: its fixture is a script, not a panel",
    "looks-like-heading": "a comic script's: its fixture is a script, not a panel",
    "pages-as-one-page": "a comic script's: its fixture is a script, not a panel",
    "looks-like-emphasis": "a comic script's: its fixture is a script, not a panel",
    "unread-parenthetical": "a comic script's: its fixture is a script, not a panel",
    "dropped-relation": "a comic script's: its fixture is a script, not a panel",
    "layout": "no valid document is known to reach it (docs/reference/diagnostics.md, `layout`)",
    "server-options": "raised when a server starts, before any document is read",
    "file-read": _NO_PANEL,
    "core-document": _NO_PANEL,
    "render-input": _NO_PANEL,
    "host-limits": _NO_PANEL,
    "internal": _NO_PANEL,
}

CLEAN = "{cast: {alice: {reference: alice}}}"

#: Rules whose fault is a scene's, so their documents are a scene's panel written here
#: instead of a corpus file: the faulty panel's body, the scene's own keys beside `panels:`.
SCENE_FAULTS: dict[str, tuple[str, str]] = {
    "composition": ("", "over: ghost"),
    "panel-direction": ("direction: rtl\n", "direction: ltr"),
}

#: Where the faulty panel stands among three, and whether the scene is laid out in pages.
LAYOUTS = {
    "last": (["one", "two", "faulty"], False),
    "middle": (["one", "faulty", "three"], False),
    "paged": (["one", "two", "faulty"], True),
}


def _scene(rule: str, order: list[str], paged: bool) -> str:
    """A scene of three panels, the faulty one named `faulty`."""
    if rule in SCENE_FAULTS:
        head, body = SCENE_FAULTS[rule]
        faulty = f"    {body}\n"
    else:
        head = ""
        text = (CORPUS / f"{rule}.panel.yaml").read_text(encoding="utf-8")
        faulty = "".join(f"    {line}" if line.strip() else line for line in text.splitlines(True))
    panels = "".join(
        f"  faulty:\n{faulty}" if name == "faulty" else f"  {name}: {CLEAN}\n" for name in order
    )
    pages = f"pages: [{{tiers: [{{panels: [{', '.join(order)}]}}]}}]\n" if paged else ""
    return f"{head}panels:\n{panels}{pages}"


_LAST = LAYOUTS["last"]


def _documented() -> list[str]:
    return [
        rule for rule in RULES if rule in SCENE_FAULTS or (CORPUS / f"{rule}.panel.yaml").is_file()
    ]


def test_every_rule_has_a_document_or_a_reason():
    missing = [
        rule for rule in RULES if rule not in NOT_PANEL_LOCATED and rule not in _documented()
    ]
    assert missing == [], "add tests/rule_corpus/<rule>.panel.yaml, or say why it cannot be here"


def test_no_reason_is_for_a_rule_that_is_gone():
    assert sorted(set(NOT_PANEL_LOCATED) - set(RULES)) == []


@pytest.mark.parametrize("layout", LAYOUTS)
@pytest.mark.parametrize("rule", _documented())
def test_a_fault_in_a_panel_is_found_there(rule: str, layout: str):
    if rule in NOT_PANEL_LOCATED:
        pytest.skip(NOT_PANEL_LOCATED[rule])
    order, paged = LAYOUTS[layout]
    text = _scene(rule, order, paged)
    panel = locate(text, ("panels", "faulty"))
    assert panel is not None
    found = [item for item in diagnose_source(text, deep=True, base=GALLERY) if item.rule == rule]
    assert found, f"the scene does not give {rule}"
    for item in found:
        assert item.path[:2] == ("panels", "faulty"), item
        assert item.region is not None
        start = (item.region.start.line, item.region.start.column)
        end = (item.region.end.line, item.region.end.column)
        assert (panel.start.line, panel.start.column) <= start, item
        assert end <= (panel.end.line, panel.end.column), item


def test_a_scene_panel_error_keeps_its_rule_and_names_its_panel():
    """What `scenet build` reports, as `check` does: the rule broken, in which panel."""
    with pytest.raises(PanelSyntaxError) as caught:
        parse_scene("panels:\n  one: {cast: {a: {reference: alice}}, castt: 1}\n")
    assert (caught.value.rule, caught.value.panel) == ("unknown-key", "one")


INHERITED_PLACE = """\
setting: {place: street}
panels:
  one: {cast: {a: {reference: alice}}}
  two: {cast: {a: {reference: alice}}}
  three:
    cast: {a: {reference: alice}}
    setting:
      masses:
        - {kind: ground}
"""


class TestAPlaceInheritedBeneathMasses:
    """The panel that writes masses is where the fault is, not the scene's default place."""

    @pytest.mark.parametrize("deep", [False, True], ids=["checked", "deep"])
    def test_it_is_found_at_the_panels_own_key(self, deep: bool):
        (item,) = diagnose_source(INHERITED_PLACE, deep=deep)
        assert item.rule == "conflicting-setting"
        assert item.path == ("panels", "three", "setting", "masses")
        assert item.region is not None
        line = INHERITED_PLACE.splitlines()[item.region.start.line - 1]
        assert line.strip().startswith("masses:")

    def test_it_says_how_to_clear_what_is_inherited(self):
        (item,) = diagnose_source(INHERITED_PLACE)
        assert "write it as `null`" in item.message

    def test_the_hint_does_not_name_a_key_the_panel_may_have_written(self):
        """Masses in the defaults and a place in the panel: `place: null` would be wrong."""
        scene = (
            "setting: {masses: [{kind: ground}]}\n"
            "panels:\n  one: {cast: {a: {reference: alice}}, setting: {place: street}}\n"
        )
        (item,) = diagnose_source(scene)
        assert item.path == ("panels", "one", "setting", "place")
        assert "`place: null`" not in item.message

    def test_a_panel_over_the_one_that_wrote_masses_adds_no_finding(self):
        """Panel two writes no setting: the masses are one's, and so is the one finding."""
        scene = (
            "setting: {place: street}\n"
            "panels:\n"
            "  one: {cast: {a: {reference: alice}}, setting: {masses: [{kind: ground}]}}\n"
            "  two: {over: one}\n"
        )
        (item,) = diagnose_source(scene)
        assert item.path == ("panels", "one", "setting", "masses")

    def test_each_panel_that_writes_masses_is_found_at_its_own(self):
        panel = "cast: {a: {reference: alice}}, setting: {masses: [{kind: ground}]}"
        scene = f"setting: {{place: street}}\npanels:\n  one: {{{panel}}}\n  two: {{{panel}}}\n"
        found = diagnose_source(scene)
        assert [item.path for item in found] == [
            ("panels", "one", "setting", "masses"),
            ("panels", "two", "setting", "masses"),
        ]


class TestSarifPlacesAFindingWhereTheTextDoes:
    """`scenet check` prints a place and SARIF carries one; they are the same place.

    JSON parity waits on #372: `scenet check --format json` does not exist yet.
    """

    def _both(self, path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        main(["check", "--deep", str(path)])
        text = capsys.readouterr().err
        main(["check", "--deep", "--format", "sarif", str(path)])
        results = json.loads(capsys.readouterr().out)["runs"][0]["results"]
        printed = [
            (
                Path(match["file"]).name,
                int(match["line"]),
                int(match["column"]),
                match["rule"],
                match["panel"],
            )
            for match in re.finditer(
                r"^(?P<file>.*?):(?P<line>\d+):(?P<column>\d+): (?:note: )?(?P<rule>[a-z-]+): "
                r"(?:\[panel (?P<panel>[^\]]+)\] )?",
                text,
                re.MULTILINE,
            )
        ]
        carried = [
            (
                Path(result["locations"][0]["physicalLocation"]["artifactLocation"]["uri"]).name,
                result["locations"][0]["physicalLocation"]["region"]["startLine"],
                result["locations"][0]["physicalLocation"]["region"]["startColumn"],
                result["ruleId"].rsplit("/", 1)[-1],
                next(
                    (place["name"] for place in result["locations"][0].get("logicalLocations", [])),
                    None,
                ),
            )
            for result in results
        ]
        assert printed == carried
        assert printed, "the document gives nothing to compare"

    def test_a_scene(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]):
        path = tmp_path / "a.scene.yaml"
        path.write_text(INHERITED_PLACE, encoding="utf-8")
        self._both(path, capsys)

    @pytest.mark.parametrize(
        "rule", [rule for rule in RULES if (CORPUS / f"{rule}.panel.yaml").is_file()]
    )
    def test_each_rules_document(self, rule: str, capsys: pytest.CaptureFixture[str]):
        self._both(CORPUS / f"{rule}.panel.yaml", capsys)

    @pytest.mark.parametrize(
        "rule", [rule for rule in _documented() if rule not in NOT_PANEL_LOCATED]
    )
    def test_a_fault_inside_a_scenes_panel(
        self, rule: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ):
        path = tmp_path / "a.scene.yaml"
        path.write_text(_scene(rule, *_LAST), encoding="utf-8")
        self._both(path, capsys)


class TestThePanelIsNamedOutsideTheMessage:
    """A finding in a scene says its panel apart from its message, so nothing keyed on the
    message moves: fingerprints and goldens stay put (#370)."""

    def _scene_file(self, tmp_path: Path) -> Path:
        path = tmp_path / "a.scene.yaml"
        path.write_text(INHERITED_PLACE, encoding="utf-8")
        return path

    def test_a_finding_knows_its_panel(self):
        (item,) = diagnose_source(INHERITED_PLACE)
        assert item.panel == "three"
        assert "three" not in item.message
        assert diagnose_source("panel: {size: [0, 10]}")[0].panel is None

    def test_check_prints_it_after_the_rule(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ):
        assert main(["check", str(self._scene_file(tmp_path))]) == 1
        (line,) = capsys.readouterr().err.splitlines()
        assert ": conflicting-setting: [panel three] 'setting' names a place" in line

    def test_sarif_carries_it_as_a_logical_location(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ):
        main(["check", "--format", "sarif", str(self._scene_file(tmp_path))])
        (result,) = json.loads(capsys.readouterr().out)["runs"][0]["results"]
        (location,) = result["locations"]
        assert location["logicalLocations"] == [
            {"name": "three", "fullyQualifiedName": "panels.three", "kind": "object"}
        ]
        assert "three" not in result["message"]["text"]

    def test_build_says_a_conflicting_setting_as_check_does(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ):
        path = self._scene_file(tmp_path)
        main(["check", str(path)])
        (checked,) = capsys.readouterr().err.splitlines()
        assert main(["build", str(path), "-o", f"{tmp_path}/out/"]) == 1
        (built,) = capsys.readouterr().err.splitlines()
        assert built == f"scenet: {checked}"


class TestAFailureWithNoLineIsLookedUp:
    """`build` says a fault the compile has no line for as the check finds it (#372)."""

    DOCUMENT = Path("a.panel.yaml")

    def _said(self, exc: ScenetError, text: str = "{}\n", root: Path | None = None) -> str:
        return scenet.cli._compile_failure(exc, self.DOCUMENT, root, scenet.cli._Read(text, "yaml"))

    @pytest.mark.parametrize(
        "exc",
        [
            ScenetError("it will not fit", rule="layout"),
            UnknownPoseError("puppet 'a' has no pose 'b'"),
        ],
        ids=["plain", "a-key-error-is-not-quoted"],
    )
    def test_one_the_check_does_not_find_keeps_its_own_words(self, exc: ScenetError):
        assert self._said(exc) == exc.args[0]

    def test_one_of_another_rule_is_not_taken_for_it(self):
        exc = ScenetError("it will not fit", rule="layout")
        assert self._said(exc, "cast: {a: {reference: nobody}}\n") == "it will not fit"

    def test_one_of_its_rule_elsewhere_in_other_words_is_not_taken_for_it(self):
        exc = UnknownPuppetError("unknown character 'b'", loc=("cast", "b", "reference"))
        assert self._said(exc, "cast: {a: {reference: nobody}}\n") == "unknown character 'b'"

    def test_a_check_that_cannot_be_made_leaves_its_own_words(self, tmp_path: Path):
        """The document is outside the root, which the check refuses before it reads."""
        exc = ScenetError("it will not fit", rule="layout")
        assert self._said(exc, root=tmp_path) == "it will not fit"

    def test_of_two_in_the_same_words_the_one_at_its_path_is_said(self):
        text = "cast:\n  a: {reference: nobody}\n  b: {reference: nobody}\n"
        words = diagnose_source(text)[0].message
        for line, name in enumerate("ab", start=2):
            exc = UnknownPuppetError(words, loc=("cast", name, "reference"))
            assert self._said(exc, text) == f"a.panel.yaml:{line}:18: unknown-puppet: {words}"

    def test_the_document_is_compiled_again_only_when_the_cheap_check_finds_nothing(
        self, monkeypatch: pytest.MonkeyPatch
    ):
        asked: list[bool] = []

        def noted(text: str, *, deep: bool, **kwargs: Any) -> list[Diagnostic]:
            asked.append(deep)
            return diagnose(text, deep=deep, **kwargs)

        monkeypatch.setattr(scenet.diagnostics, "diagnose", noted)
        text = "cast: {a: {reference: nobody}}\n"
        self._said(UnknownPuppetError(diagnose_source(text)[0].message), text)
        assert asked == [False]
        self._said(ScenetError("it will not fit", rule="layout"))
        assert asked == [False, False, True]
