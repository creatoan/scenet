"""`scenet build` prints every note `scenet check --deep` prints of the same file (#449).

A scriptwriter who builds a panel of too many words is told so, as one who checks it is: the
same lines, in the same order, on the same stream. And the two agree on which document there
is something to build of.

Both are called as a user calls them, on a file. Built beside the document, no picture is
copied, so what `build` says of the files it writes, which `check` has nothing to say of, is
never among the notes here.
"""

import contextlib
import io
import tempfile
from pathlib import Path

import pytest
from hypothesis import event, given
from hypothesis import strategies as st

from scenet.cli import main
from tests.strategies import DrawnScript, Mutant, mutants, scenes, scripts

CROWD = (
    "camera: {shot: close_up}, panel: {size: [900, 800]}, "
    "cast: {a: {reference: alice}, b: {reference: bob}}, staging: [a left_of b]"
)
LONG = " ".join(["on"] * 30)

#: A document of each form, by the name of its file, and the rules of the notes it gives: one
#: of the check's and one of the compiler's in each.
NOTED = {
    "x.panel.yaml": (
        f"{{{CROWD}, script: [{{say: {{by: a, text: {LONG}}}}}]}}\n",
        ["word-limit", "camera-retreated"],
    ),
    "x.scene.yaml": (
        f"panels:\n  one: {{{CROWD}}}\n"
        f"  two: {{{CROWD}, script: [{{caption: {{text: {LONG}}}}}]}}\n",
        ["word-limit", "camera-retreated", "camera-retreated"],
    ),
    "page.scene.yaml": (
        f"pages: [{{tiers: [{{panels: [one, two]}}]}}]\npanels:\n  one: {{{CROWD}}}\n"
        f"  two: {{script: [{{caption: {{text: {LONG}}}}}]}}\n",
        ["word-limit", "camera-retreated"],
    ),
    "x.script": (
        "---\ncast: {ALICE: {reference: alice}, BOB: {reference: bob}}\n---\n"
        "PAGE ONE (two panels)\nPANEL 1\n@camera: {shot: close_up}\n"
        "@staging: [ALICE left_of BOB]\nALICE\nHello.\n\nBOB\nHi.\n",
        ["panel-count", "camera-retreated"],
    ),
}


def _said(*command: str) -> tuple[int, list[str]]:
    """A command's exit status, and what it wrote on stderr, line by line."""
    err = io.StringIO()
    with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
        status = main(list(command))
    return status, err.getvalue().splitlines()


def _assert_agree(text: str, name: str) -> list[str]:
    """The notes of the document, once both commands are held to the same ones."""
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / name
        source.write_text(text, encoding="utf-8", newline="")
        checked, findings = _said("check", "--deep", str(source))
        built, notes = _said("build", str(source))
    assert built == checked
    if built:
        return []
    assert notes == findings
    return notes


@pytest.mark.parametrize("name", NOTED)
def test_a_document_of_each_form(name: str):
    text, rules = NOTED[name]
    notes = _assert_agree(text, name)
    for rule in set(rules):
        # At least: a note Scenet learns to give later may be about these documents too.
        assert sum(f": note: {rule}: " in note for note in notes) >= rules.count(rule), notes


def _event(notes: list[str]) -> None:
    event("with notes" if notes else "with none")


@given(mutants())
def test_a_panel(mutant: Mutant):
    _event(_assert_agree(mutant.text, "x.panel.yaml"))


@given(mutants(scenes()))
def test_a_scene_and_its_pages(mutant: Mutant):
    _event(_assert_agree(mutant.text, "x.scene.yaml"))


@given(scripts(), st.data())
def test_a_script(drawn: DrawnScript, data: st.DataObject):
    """As written, or with one line cut, which leaves a cue with nothing said under it."""
    lines = drawn.text.splitlines(keepends=True)
    if data.draw(st.booleans(), label="cut a line"):
        del lines[data.draw(st.integers(0, len(lines) - 1), label="line cut")]
    _event(_assert_agree("".join(lines), "x.script"))
