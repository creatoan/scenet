"""A finding names its panel, in every rule the deep check can raise (#370).

Each rule's corpus document is put third in a scene, after two clean panels, and checked
deep: the finding's path must start with that panel and its place must lie inside it. A
rule with no document, and no reason to have none, fails here, so a new rule cannot join
the catalogue without being held to this.
"""

import json
import re
from pathlib import Path

import pytest

from scenet.cli import main
from scenet.diagnostics import RULES, diagnose_source
from scenet.frontends.positions import locate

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
    "composition": "its fixture is a whole scene with an `over:` chain, not a panel",
    "panel-direction": "its fixture is a scene: the fault is a panel's, written in the scene",
    "duplicate-panel": "a comic script's: its fixture is a script, not a panel",
    "panel-count": "a comic script's: its fixture is a script, not a panel",
    "looks-like-dialogue": "a comic script's: its fixture is a script, not a panel",
    "dropped-relation": "a comic script's: its fixture is a script, not a panel",
    "layout": _NO_PANEL,
    "file-read": _NO_PANEL,
    "core-document": _NO_PANEL,
    "render-input": _NO_PANEL,
    "host-limits": _NO_PANEL,
    "internal": _NO_PANEL,
}

CLEAN = "{cast: {alice: {reference: alice}}}"


def _scene(rule: str) -> str:
    body = (CORPUS / f"{rule}.panel.yaml").read_text(encoding="utf-8")
    indented = "".join(f"    {line}" if line.strip() else line for line in body.splitlines(True))
    return f"panels:\n  one: {CLEAN}\n  two: {CLEAN}\n  three:\n{indented}"


def test_every_rule_has_a_document_or_a_reason():
    missing = [
        rule
        for rule in RULES
        if rule not in NOT_PANEL_LOCATED and not (CORPUS / f"{rule}.panel.yaml").is_file()
    ]
    assert missing == [], "add tests/rule_corpus/<rule>.panel.yaml, or say why it cannot be here"


@pytest.mark.parametrize(
    "rule",
    [rule for rule in RULES if (CORPUS / f"{rule}.panel.yaml").is_file()],
)
def test_a_fault_in_the_third_panel_is_found_there(rule: str):
    if rule in NOT_PANEL_LOCATED:
        pytest.skip(NOT_PANEL_LOCATED[rule])
    text = _scene(rule)
    third = locate(text, ("panels", "three"))
    assert third is not None
    found = [item for item in diagnose_source(text, deep=True, base=GALLERY) if item.rule == rule]
    assert found, f"the scene does not give {rule}"
    for item in found:
        assert item.path[:2] == ("panels", "three"), item
        assert item.region is not None
        start = (item.region.start.line, item.region.start.column)
        assert (third.start.line, third.start.column) <= start, item
        assert start <= (third.end.line, third.end.column), item


INHERITED_PLACE = """\
setting: {place: street}
panels:
  one: {cast: {a: {reference: alice}}}
  two: {cast: {a: {reference: alice}}}
  three:
    cast: {a: {reference: alice}}
    setting:
      masses:
        - {kind: ground, top: 0.6}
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

    def test_it_says_how_to_clear_the_place(self):
        (item,) = diagnose_source(INHERITED_PLACE)
        assert "write `place: null`" in item.message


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
            (int(match["line"]), int(match["column"]), match["rule"])
            for match in re.finditer(
                r"^.*?:(?P<line>\d+):(?P<column>\d+): (?:note: )?(?P<rule>[a-z-]+):",
                text,
                re.MULTILINE,
            )
        ]
        carried = [
            (
                result["locations"][0]["physicalLocation"]["region"]["startLine"],
                result["locations"][0]["physicalLocation"]["region"]["startColumn"],
                result["ruleId"].rsplit("/", 1)[-1],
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
