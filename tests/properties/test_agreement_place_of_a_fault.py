"""A compile and `check --deep` put a fault at the same place, whoever wrote the value (#372).

A panel takes what it does not write from the panel it is `over:`, and from what the scene
writes beside `panels:` or the script in its front matter. A fault is where its value is
written, decided for each value: one member's `pose` may be the panel's own and its `reference`
the scene's. The check always said so. The compile named the panel for every fault it found
once the panels were read: a font, a picture, a puppet, a pose.

When a document here fails to compile, what the error says of itself must be one of the
check's own findings: the same rule, path, message and file, and the same line when it knows one.
"""

import json
import tempfile
from pathlib import Path
from typing import Any

import pytest
from hypothesis import event, given
from hypothesis import strategies as st

import scenet
from scenet.errors import ScenetError
from scenet.solve.text import DEFAULT_FONT_PATH
from tests.images import png
from tests.strategies import (
    MISTAKES,
    SHARED_FILES,
    DrawnScript,
    Mutant,
    mistakes,
    mutants,
    scenes,
    scripts,
    shared_scenes,
    shared_scripts,
)

FILES = {
    **SHARED_FILES,
    "bare.png": png(30, 20),
    "good.ttf": DEFAULT_FONT_PATH.read_bytes(),
}


def _agreed(text: str, name: str, files: dict[str, bytes] | None = None) -> ScenetError | None:
    """The error the document gives, once the check is held to say the same; `None` for none."""
    with tempfile.TemporaryDirectory() as folder:
        document = Path(folder) / name
        document.write_text(text, encoding="utf-8", newline="")
        for file, content in (FILES if files is None else files).items():
            (document.parent / file).parent.mkdir(parents=True, exist_ok=True)
            (document.parent / file).write_bytes(content)
        try:
            scenet.compile(document)
        except ScenetError as exc:
            error = exc
        else:
            return None
        found = [item for item in scenet.check(document, deep=True) if item.level == "error"]
    assert len(found) == len(set(found)), "one fault, said twice"
    said = error.findings[0]
    if any(item.rule == said.rule and item.source != document for item in found):
        # In a puppet file or a contract, which the check opens and a compile's error only
        # names: what it says of itself is still where the document names the file.
        assert said.source == document
        return error
    places = [(item.rule, item.path, item.source) for item in found]
    assert (said.rule, said.path, said.source) in places
    if said.source == error.source:
        assert error.loc == said.path
    if said.region is not None:
        # A script's error knows its line, and no more of it.
        starts = [item.region.start for item in found if item.region and item.path == said.path]
        assert said.region.start in starts
    return error


#: Each thing only compiling finds, as a panel's keys: `(what the panel needs, the fault)`.
#: The two are merged, so that a fault may be written apart from the rest of its member.
A_MEMBER = {"cast": {"A": {"reference": "alice"}}}
FAULTS: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {
    "font": (A_MEMBER, {"lettering": {"font": {"regular": "no.ttf"}}}),
    "italic": (A_MEMBER, {"lettering": {"font": {"regular": "good.ttf", "italic": "no.ttf"}}}),
    "picture": (A_MEMBER, {"setting": {"image": "no.png"}}),
    "contract": ({"cast": {"A": {"figure": "ana"}}}, {"setting": {"image": "bare.png"}}),
    "figure": ({}, {"cast": {"A": {"figure": "ana"}}}),
    "reference": ({}, {"cast": {"A": {"reference": "nobody"}}}),
    "puppet-file": ({}, {"cast": {"A": {"reference": "no.puppet.yaml"}}}),
    "pose": (A_MEMBER, {"cast": {"A": {"pose": "nosuchpose"}}}),
    "expression": (A_MEMBER, {"cast": {"A": {"expression": "nosuchface"}}}),
}
LEVELS = ("top", "under", "own")


def _merged(first: dict[str, Any], second: dict[str, Any]) -> dict[str, Any]:
    result = dict(first)
    for key, value in second.items():
        here = result.get(key)
        if isinstance(here, dict) and isinstance(value, dict):
            result[key] = _merged(here, value)
        else:
            result[key] = value
    return result


def _as_list(level: dict[str, Any]) -> dict[str, Any]:
    if "cast" not in level:
        return level
    return {**level, "cast": [{"id": name, **member} for name, member in level["cast"].items()]}


def _scene(levels: dict[str, dict[str, Any]], *, listed: bool) -> str:
    """Three panels, each over the one before: the top's, one level down, and two."""
    if listed:
        levels = {name: _as_list(level) for name, level in levels.items()}
    said = {"script": [{"caption": {"text": "Hi."}}]}
    panels = {
        "one": {**said},
        "two": {"over": "one", **levels["under"], **said},
        "three": {"over": "two", **levels["own"], **said},
    }
    written: object = panels
    if listed:
        written = [{"id": name, **panel} for name, panel in panels.items()]
    return json.dumps({**levels["top"], "panels": written})


def _script(levels: dict[str, dict[str, Any]]) -> str:
    """The same three panels as a script, each drawing the cast by its cue."""
    lines = ["---", json.dumps(levels["top"]), "---"]
    for number, level in enumerate(({}, levels["under"], levels["own"]), start=1):
        lines.append(f"PANEL {number}")
        if number > 1:
            lines.append(f"@over: {number - 1}")
        lines += [f"@{key}: {json.dumps(value)}" for key, value in level.items()]
        lines += ["CAPTION: Hi." if "A" not in _cast_of(levels) else "A\nHi.", ""]
    return "\n".join(lines)


def _cast_of(levels: dict[str, dict[str, Any]]) -> dict[str, Any]:
    return levels["top"].get("cast", {})


@pytest.mark.parametrize("form", ["scene", "listed", "script"])
@pytest.mark.parametrize("fault", FAULTS)
@pytest.mark.parametrize("needed_at", LEVELS)
@pytest.mark.parametrize("fault_at", LEVELS)
def test_a_fault_is_where_its_value_is_written(
    fault: str, needed_at: str, fault_at: str, form: str
):
    needed, wrong = FAULTS[fault]
    levels: dict[str, dict[str, Any]] = {level: {} for level in LEVELS}
    levels[needed_at] = needed
    levels[fault_at] = _merged(levels[fault_at], wrong)
    if form == "script":
        text, name = _script(levels), "a.script"
    else:
        text, name = _scene(levels, listed=form == "listed"), "a.scene.json"
    error = _agreed(text, name)
    if needed_at == "top" and fault_at == "top":
        # It was the panel's: now it is the top's, and the error still says which panel met it.
        assert error is not None
        assert error.panel in {"one", "1"}
        assert error.loc[0] != "panels"
    assert error is not None or LEVELS.index(needed_at) > LEVELS.index(fault_at)


def _event(error: ScenetError | None) -> None:
    event(f"compile: {error.rule if error is not None else 'succeeds'}")


@given(shared_scenes())
def test_a_scene_that_shares_faults(text: str):
    _event(_agreed(text, "a.scene.yaml"))


@given(shared_scripts())
def test_a_script_that_shares_faults(text: str):
    _event(_agreed(text, "a.script"))


@given(mutants(scenes()))
def test_a_broken_scene(mutant: Mutant):
    _event(_agreed(mutant.text, "a.scene.yaml"))


@given(mutants())
def test_a_broken_panel(mutant: Mutant):
    _event(_agreed(mutant.text, "a.panel.yaml"))


@given(scripts(), st.data())
def test_a_script_that_lost_a_line(drawn: DrawnScript, data: st.DataObject):
    lines = drawn.text.splitlines(keepends=True)
    del lines[data.draw(st.integers(0, len(lines) - 1), label="line cut")]
    _event(_agreed("".join(lines), "a.script"))


@pytest.mark.parametrize("kind", sorted(MISTAKES))
@given(data=st.data())
def test_every_mistake(kind: str, data: st.DataObject):
    mistake = data.draw(mistakes(kind))
    name = "a.script" if mistake.text.startswith("---") else "a.panel.yaml"
    error = _agreed(mistake.text, name, mistake.files)
    event(error.rule if error is not None else "succeeds")
