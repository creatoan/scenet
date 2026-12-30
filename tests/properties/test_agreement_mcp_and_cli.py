"""The MCP `validate` tool and `scenet check` report the same findings (#383, item 6).

A model repairing a document over MCP and a person running `scenet check` on the same
file must be told the same things: the same rules, at the same lines and columns, at the
same level, in the same panel, with the same message, in the same order -- and the same
verdict. #133 was a rule the two serialised differently, and crashed one of them.

Both are called as a user calls them: `scenet check` through :func:`scenet.cli.main` on a
file, its report written with `-o`, and the tool through its Python function on the
file's text. With `deep` and `--deep` too, the compile included.

**Two differences, named and bounded.** With `deep`, both end with the compiler's notes --
a camera that stepped back, a tail that bent -- panel by panel, in order. `check` puts each
at the line that names its panel, or at none for a panel written alone, which it does not
name; `validate` puts each at the start, and calls a lone panel `panel`.

And a document sent as text has no folder. So where it names a file -- a picture, a font,
a puppet -- `validate` says that there is no folder to read it from, and `check`, which has
the file's, says what it found there: nothing of that name, a folder, a path outside the
root. Only the message differs, and only for a path the document holds: each side must say
exactly what reading that path says, without a folder and in the file's.
"""

import re
import tempfile
from collections.abc import Iterator
from contextlib import suppress
from pathlib import Path

import pytest
from hypothesis import currently_in_test_context, event, example, given
from hypothesis import strategies as st

import scenet
from scenet.cli import main
from scenet.errors import PanelSyntaxError, ScenetError
from scenet.mcp import Finding, validate
from scenet.paths import read_relative
from scenet.safe_yaml import as_written, load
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

#: What comes before `note:` in a line of `check`: a line and a column, or nothing.
NOTE_PLACE = re.compile(r"^(\d+:\d+:)? ")

#: Each kind of file a document names, by the rule its faults are reported under.
FILE_RULES = {"image-file": "image", "font-file": "font", "puppet-file": "puppet"}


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
            for note in result.notes
        ]
    return []


def _texts(value: object) -> Iterator[str]:
    """Every value of a document that may be read as a path, as the text it was written as.

    A number and a flag too: `image: 1.50` names the file `1.50`.
    """
    written = as_written(value)
    if isinstance(written, str):
        yield written
    elif isinstance(value, dict):
        for held in value.values():
            yield from _texts(held)
    elif isinstance(value, list):
        for held in value:
            yield from _texts(held)


def _refusal(path: str, base: Path | None, rule: str) -> str | None:
    """What reading a path a document names is refused with, or `None` when it is read."""
    try:
        read_relative(path, base, what=FILE_RULES[rule], rule=rule)
    except PanelSyntaxError as exc:
        return str(exc)
    return None


def _for_want_of_a_folder(text: str, name: str, syntax: str) -> dict[str, list[tuple[str, str]]]:
    """By rule, what each path of the document is refused with: as text, then as a file.

    Only where the two differ, which is where the text has no folder: a path that is wrong
    in itself -- absolute, say -- is refused in the same words. None for a comic script: the
    ones drawn here name no file, so nothing about them may differ.
    """
    paths: set[str] = set()
    if syntax == "yaml":
        with suppress(ScenetError):
            paths.update(_texts(load(text)))
    refused: dict[str, list[tuple[str, str]]] = {rule: [] for rule in FILE_RULES}
    with tempfile.TemporaryDirectory() as folder:
        # The folder `check` reads from: the document alone.
        (Path(folder) / name).write_text(text, encoding="utf-8", newline="")
        for rule, pairs in refused.items():
            for path in sorted(paths):
                as_text = _refusal(path, None, rule)
                as_file = _refusal(path, Path(folder), rule)
                if as_text is not None and as_file is not None and as_text != as_file:
                    pairs.append((as_text, as_file))
    return refused


def _is_a_scene(text: str) -> bool:
    written = load(text)
    return isinstance(written, dict) and "panels" in written


def _assert_agree(text: str, name: str, syntax: str, *, deep: bool) -> None:
    status, checked, prefix = _checked(text, name, deep=deep)
    report = validate(text, syntax=syntax, deep=deep)  # pyright: ignore[reportArgumentType] -- a syntax's name
    # The first difference: a file named by text that has no folder to read it from.
    refused = _for_want_of_a_folder(text, name, syntax)
    told: list[str] = []
    for item in report.findings:
        written = _as_check_writes(item)
        for as_text, as_file in refused.get(item.rule.removeprefix(NAMESPACE), ()):
            if as_text in written:
                _event("a file is named by text with no folder")
                written = written.replace(as_text, as_file)
        told.append(written)
    _event(f"deep={deep}: {'valid' if report.valid else 'invalid'}")
    # The second: where each puts the compiler's notes.
    notes = _compile_notes(text, syntax) if deep and report.valid else []
    said = told[: len(told) - len(notes)]
    assert told[len(said) :] == notes
    if notes:
        _event("both end with the compiler's notes")
    before = "".join(f"{prefix}{item}\n" for item in said)
    assert checked.startswith(before)
    after = checked.removeprefix(before).splitlines()
    assert all(line.startswith(prefix) for line in after)
    lone = bool(notes) and syntax == "yaml" and not _is_a_scene(text)
    assert [NOTE_PLACE.sub("", line.removeprefix(prefix)) for line in after] == [
        note.removeprefix("1:1: ").replace("[panel panel] ", "" if lone else "[panel panel] ")
        for note in notes
    ]
    # Only a note on the whole of a panel written alone has no place in the text.
    about = [note.path for note in scenet.compile_panel(text).notes] if lone else []
    assert [line.removeprefix(prefix)[0].isdigit() for line in after] == (
        [bool(path) for path in about] if lone else [True] * len(notes)
    )
    assert status == (0 if report.valid else 1)


#: What exploring found: a mutation wrote a picture into a document that named no file.
A_PICTURE_ADDED = Mutant(
    {
        "panel": {"size": [360, 360]},
        "camera": {"shot": "big_close_up", "angle": "low"},
        "cast": {name: {"reference": "alice"} for name in ("on", "no", "yes")},
        "staging": ["no left_of yes"],
        "setting": {"place": "alley", "time": "dawn", "weather": "clear", "image": "words"},
    },
    ("add to a dict",),
)


#: What exploring found next: a picture whose name reads as a number, `image: 1000`.
A_NUMBER_AS_A_PICTURE = Mutant(
    {
        "panel": {},
        "camera": {"shot": "long_shot", "angle": "low"},
        "cast": {"on": {"reference": "alice"}},
        "setting": {"place": "alley", "time": "dawn", "weather": "clear", "image": "1000"},
        "script": [{"say": {"by": "no", "text": "No", "off_panel": True}}],
    },
    ("remove from a dict", "add to a dict"),
)


@given(mutants(), st.booleans())
@example(mutant=A_PICTURE_ADDED, deep=False)
@example(mutant=A_PICTURE_ADDED, deep=True)
@example(mutant=A_NUMBER_AS_A_PICTURE, deep=False)
@example(mutant=A_NUMBER_AS_A_PICTURE, deep=True)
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


#: A document that names a file of each kind, and where: the line, the column and the rule.
NAMES_A_FILE = {
    "image": (
        "cast: {alice: {reference: alice}}\nsetting: {image: words}\n",
        "2:18: image-file",
        "words",
    ),
    "font": (
        "cast: {alice: {reference: alice}}\nlettering: {font: words.ttf}\n",
        "2:19: font-file",
        "words.ttf",
    ),
    "puppet": (
        "cast: {alice: {reference: words.puppet.yaml}}\n",
        "1:27: puppet-file",
        "words.puppet.yaml",
    ),
}


@pytest.mark.parametrize("deep", [False, True], ids=["cheap", "deep"])
@pytest.mark.parametrize("what", NAMES_A_FILE)
def test_a_file_named_by_text_that_has_no_folder(what: str, deep: bool):
    """The words each says, and that nothing else differs."""
    text, place, path = NAMES_A_FILE[what]
    status, checked, prefix = _checked(text, "agreement.panel.yaml", deep=deep)
    not_found = f"{place}: {what} file '{path}' was not found beside the document"
    assert (status, checked) == (1, f"{prefix}{not_found}\n")
    (told,) = validate(text, deep=deep).findings
    assert _as_check_writes(told) == (
        f"{place}: the {what} '{path}' is read from beside the document, and this document "
        "has no folder: it was compiled from text, not from a file"
    )
    # Sent with a file beside it, though another, it has a folder, and nothing differs.
    (told,) = validate(text, deep=deep, files={"other.png": "eA=="}).findings
    assert _as_check_writes(told) == not_found
    _assert_agree(text, "agreement.panel.yaml", "yaml", deep=deep)


#: Where a value stands for a file, or for a puppet by its name, and what `check` says of it.
NAMED = {
    "image": (
        "cast: {alice: {reference: alice}}\nsetting: {image: SPELLED}\n",
        "image file 'SPELLED' was not found",
    ),
    "font": (
        "cast: {alice: {reference: alice}}\nlettering: {font: {regular: SPELLED}}\n",
        "font file 'SPELLED' was not found",
    ),
    "one font": (
        "cast: {alice: {reference: alice}}\nlettering: {font: SPELLED}\n",
        "font file 'SPELLED' was not found",
    ),
    "puppet": ("cast: {alice: {reference: SPELLED}}\n", "unknown character 'SPELLED'"),
}


@pytest.mark.parametrize("deep", [False, True], ids=["cheap", "deep"])
@pytest.mark.parametrize(
    "spelled",
    ["1000", "-0", "1.50", "1e3", "true", "1_000", "0x10", "017", "2026-12-30", "yes"],
)
@pytest.mark.parametrize("what", NAMED)
def test_a_name_that_reads_as_something_else(what: str, spelled: str, deep: bool):
    """A number or a flag where a name goes is the text it was written as, to both.

    The first five load as a number or a flag, and the others as text already.
    """
    document, said = NAMED[what]
    text = document.replace("SPELLED", spelled)
    _, checked, _ = _checked(text, "agreement.panel.yaml", deep=deep)
    assert said.replace("SPELLED", spelled) in checked
    _assert_agree(text, "agreement.panel.yaml", "yaml", deep=deep)


@pytest.mark.parametrize("deep", [False, True], ids=["cheap", "deep"])
@pytest.mark.parametrize(
    "path",
    ["a/words", "../words", ".", "w" * 300, "/words", "a\\words", " "],
    ids=["below", "outside", "folder", "too-long", "absolute", "backslash", "empty"],
)
def test_every_kind_of_file_at_once_in_a_scene(path: str, deep: bool):
    """Whatever `check` finds at the path, and in each panel that names it."""
    text = (
        f"cast: {{alice: {{reference: '{path}.puppet.yaml'}}, bob: {{reference: nobody}}}}\n"
        f"setting: {{image: '{path}'}}\n"
        f"panels:\n  a: {{lettering: {{font: '{path}'}}}}\n"
        f"  b: {{lettering: {{font: {{regular: '{path}'}}}}}}\n"
    )
    _assert_agree(text, "agreement.scene.yaml", "yaml", deep=deep)
