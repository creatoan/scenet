"""No two findings of one document share a fingerprint, whatever the panels inherit (#366).

A fault in a scene's top-level `cast` or `staging`, or in a script's front matter, is found
by every panel that inherits it, and one in a file the document names is read by each too.
A page label or a loose cue can repeat. Each place a path is built is a place two findings of
one rule could be given one path, and a code-scanning alert is its fingerprint: two that
shared one would be one alert. A fault in another file is also one finding, however many
panels read that file.

The documents name a picture whose contract has a fault and a puppet file that is no puppet,
so that findings in other files are explored too, beside the panel-specific ones.
"""

from collections import Counter
from pathlib import Path

import pytest
from hypothesis import example, given, settings

from scenet.diagnostics import diagnose
from scenet.findings import Diagnostic
from tests.strategies import SHARED_FILES, shared_scenes, shared_scripts

# Two relations a panel drops -- one for a left-out member, one for a speaker heard from off
# panel -- once shared the path `("1", "staging", 0)` (#619).
DROPPED_TWICE = (
    "---\n"
    "cast: {ALICE: {reference: alice}, BOB: {reference: bob}, CAROL: {reference: alice}}\n"
    'staging: ["CAROL left_of BOB", "ALICE left_of BOB"]\n'
    "---\n"
    'PANEL 1\n@cast: {"CAROL": null}\nBOB\nHi.\n\nALICE (OP)\nHello.\n'
)


# A default picture whose contract has one fault, a figure it draws and a relation naming an
# actor nobody casts: each panel read the contract's one fault back at its own path.
ONE_FAULT_READ_BACK_TWICE = (
    "setting: {image: art/bad.png}\n"
    "cast: {a: {figure: ana}}\n"
    "staging: [a looking_at ghost]\n"
    "panels:\n  p1: {}\n  p2: {}\n"
)


@pytest.fixture(scope="module")
def folder(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A folder holding the files the documents name."""
    root = tmp_path_factory.mktemp("shared")
    for name, content in SHARED_FILES.items():
        (root / name).parent.mkdir(exist_ok=True)
        (root / name).write_bytes(content)
    return root


def _shared(found: list[Diagnostic]) -> list[tuple[str, tuple[str | int, ...], str]]:
    prints = Counter(item.fingerprint() for item in found)
    return [
        (item.rule, item.path, item.message[:90])
        for item in found
        if prints[item.fingerprint()] > 1
    ]


def _twice_in_another_file(
    found: list[Diagnostic], document: Path
) -> list[tuple[str, Path | None, str]]:
    """What a file the document names has wrong, said more than once: one fault is one finding."""
    said = Counter(
        (item.rule, item.source, item.message) for item in found if item.source != document
    )
    return [key for key, count in said.items() if count > 1]


@settings(max_examples=150)
@given(shared_scenes())
@example(ONE_FAULT_READ_BACK_TWICE)
def test_no_two_findings_of_a_scene_share_a_fingerprint(folder: Path, text: str):
    for deep in (False, True):
        found = diagnose(
            text, syntax="yaml", source=folder / "x.scene.yaml", base=folder, deep=deep
        )
        assert _shared(found) == [], text
        assert _twice_in_another_file(found, folder / "x.scene.yaml") == [], text


@settings(max_examples=150)
@given(shared_scripts())
@example(DROPPED_TWICE)
def test_no_two_findings_of_a_script_share_a_fingerprint(folder: Path, text: str):
    for deep in (False, True):
        found = diagnose(text, syntax="script", source=folder / "x.script", base=folder, deep=deep)
        assert _shared(found) == [], text
        assert _twice_in_another_file(found, folder / "x.script") == [], text
