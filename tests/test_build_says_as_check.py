"""`scenet build` says a fault in the document as `scenet check` says it.

A fault pydantic found in a YAML or JSON document came out of `build` as
`scenet: <file>: invalid panel:` and a path, with no line, no column and no rule, while
`check` gave the same fault as `file:line:column: rule: message`.
"""

from pathlib import Path

import pytest

from scenet.cli import main

DOCUMENTS = {
    "an-unknown-key": ("a.panel.yaml", "bogus: 1\n"),
    "a-bad-value": ("a.panel.yaml", "panel: {size: [0, 10]}\n"),
    "in-a-scene-panel": ("a.scene.yaml", "panels:\n  one: {bogus: 1}\n"),
    "in-a-list-form-panel": ("a.scene.yaml", "panels:\n  - {id: one, bogus: 1}\n"),
    "in-the-pages": ("a.scene.yaml", "panels: {a: {}}\npages: [{}]\n"),
    "in-the-pages-beside-bad-panels": ("a.scene.yaml", "panels: null\npages: [{}]\n"),
    "in-a-default-every-panel-inherits": (
        "a.scene.yaml",
        "camera: {shot: bogus}\npanels: {one: {}, two: {}}\n",
    ),
    "in-json": ("a.json", '{"bogus": 1}\n'),
}


@pytest.mark.parametrize(("name", "text"), DOCUMENTS.values(), ids=DOCUMENTS.keys())
def test_build_says_the_fault_it_stops_on_as_check_says_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str, text: str
) -> None:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    assert main(["check", str(path)]) == 1
    checked = capsys.readouterr().err.splitlines()
    assert main(["build", str(path), "-o", f"{tmp_path}/out/"]) == 1
    built = capsys.readouterr().err.splitlines()
    assert len(built) == 1, built
    assert built[0].removeprefix("scenet: ") in checked
