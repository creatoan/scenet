"""The MCP `validate` tool and `scenet check` report the same findings (#383, item 6).

A model repairing a document over MCP and a person running `scenet check` on the same
file must be told the same things: the same rules, at the same lines and columns, at the
same level, in the same panel, with the same message, in the same order -- and the same
verdict. #133 was a rule the two serialised differently, and crashed one of them.

Both are called as a user calls them: `scenet check` through :func:`scenet.cli.main` on a
file, its report written with `-o`, and the tool through its Python function on the
file's text. With `deep` and `--deep` too, the compile included.

**The one difference, named and bounded.** `validate` with `deep` also reports the
compiler's notes -- a camera that stepped back, a tail that bent -- because over MCP there
is no `build` run to print them (`docs/reference/mcp.md`, `deep`), while `check --deep`
leaves them to `scenet build` (`docs/reference/cli.md`, `--deep`). So past everything
`check --deep` reports, `validate` may add those notes and nothing else: exactly the
notes compiling the document gives, panel by panel, in order.
"""

import tempfile
from contextlib import suppress
from pathlib import Path

from hypothesis import currently_in_test_context, event, given
from hypothesis import strategies as st

import scenet
from scenet.cli import main
from scenet.errors import ScenetError
from scenet.mcp import Finding, validate
from tests.strategies import DrawnScript, Mutant, mutants, scenes, scripts

#: #369, fixed by #599, which this property found: with `deep`, `check` compiled every panel
#: that passed its own cheap checks even when the document had an error elsewhere, and
#: `validate` compiled nothing once the cheap check found any.
SEAM_369 = (
    "panels:\n"
    "  a:\n"
    "    camera: {shot: extreme_close_up}\n"
    "    panel: {size: [300, 300]}\n"
    "    cast: {alice: {reference: alice}}\n"
    '    script: [{say: {by: alice, text: "There is no room anywhere in this panel for a line '
    'this long."}}]\n'
    "pages: [{}]\n"
)

#: The rules' namespace in a finding over MCP, which `check`'s text report leaves off.
NAMESPACE = "scenet/"


def _event(value: str) -> None:
    """`hypothesis.event`, or nothing in a plain test, where Hypothesis refuses one."""
    if currently_in_test_context():
        event(value)


def _as_check_writes(found: Finding) -> str:
    """A finding the tool returned, as `scenet check` writes one, less the file's name."""
    assert found.rule.startswith(NAMESPACE), found.rule
    level = "note: " if found.level == "note" else ""
    panel = f"[panel {found.panel}] " if found.panel is not None else ""
    return (
        f"{found.line}:{found.column}: {level}{found.rule.removeprefix(NAMESPACE)}: "
        f"{panel}{found.message}"
    )


def _checked(text: str, name: str, *, deep: bool) -> tuple[int, str, str]:
    """`scenet check` on a file holding `text`: its exit status, its report, and what each
    of the report's findings starts with, the file's name.

    The report is compared whole, never line by line: a message may run over several
    lines -- a YAML syntax error quotes the line it is on -- and is still one finding.
    """
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / name
        source.write_text(text, encoding="utf-8", newline="")
        report = Path(folder) / "report.txt"
        status = main(
            ["check", "--quiet", "-o", str(report), *(["--deep"] if deep else []), str(source)]
        )
        return status, report.read_text(encoding="utf-8"), f"{source}:"


def _compile_notes(text: str, syntax: str) -> list[str]:
    """The notes compiling the document gives, as `validate` writes them; none if it fails."""
    with suppress(ScenetError):
        book = scenet.compile(text, syntax=syntax)
        return [
            f"1:1: note: {note.rule}: [panel {panel}] {note.message}"
            for panel, result in book.panels.items()
            for note in result.compile_notes
        ]
    return []


def _assert_agree(text: str, name: str, syntax: str, *, deep: bool) -> None:
    status, checked, prefix = _checked(text, name, deep=deep)
    report = validate(text, syntax=syntax, deep=deep)  # pyright: ignore[reportArgumentType] -- a syntax's name
    told = [_as_check_writes(item) for item in report.findings]
    _event(f"deep={deep}: {'valid' if report.valid else 'invalid'}")
    # The one difference: past what `check --deep` says, the compiler's notes.
    notes = _compile_notes(text, syntax) if deep and report.valid else []
    said = told[: len(told) - len(notes)]
    assert told[len(said) :] == notes
    if notes:
        _event("validate adds the compiler's notes")
    assert "".join(f"{prefix}{item}\n" for item in said) == checked
    assert status == (0 if report.valid else 1)


@given(mutants(), st.booleans())
def test_mcp_and_cli_agree_about_a_panel(mutant: Mutant, deep: bool):
    _assert_agree(mutant.text, "agreement.panel.yaml", "yaml", deep=deep)


@given(mutants(scenes()), st.booleans())
def test_mcp_and_cli_agree_about_a_scene(mutant: Mutant, deep: bool):
    _assert_agree(mutant.text, "agreement.scene.yaml", "yaml", deep=deep)


@given(scripts(), st.booleans(), st.data())
def test_mcp_and_cli_agree_about_a_script(drawn: DrawnScript, deep: bool, data: st.DataObject):
    """As written, or with one line cut, which leaves a cue with nothing said under it --
    a note -- as often as it breaks anything."""
    lines = drawn.text.splitlines(keepends=True)
    if data.draw(st.booleans(), label="cut a line"):
        del lines[data.draw(st.integers(0, len(lines) - 1), label="line cut")]
    _assert_agree("".join(lines), "agreement.script", "script", deep=deep)


def test_a_panel_the_solver_cannot_fit_beside_a_broken_page():
    """Reported by both, or by neither: the case #599 fixed."""
    _assert_agree(SEAM_369, "agreement.scene.yaml", "yaml", deep=True)
