"""A finding says the same whether or not `check` left something out before it.

`scenet check` reports a fault, leaves out what holds it, and goes on with the rest, so that
one run reports everything. What it leaves out moved the script entries after it: a finding
about the fourth said `script entry 2`, at the right line. So here a document is checked
twice, with one line of its script right and then wrong, and with a fault on a later line.
The later finding must be the same, message, path and region, and the first line's own
findings must be the only difference: in Python, in SARIF and over MCP, in a panel, in a
scene's panel and in a comic script.
"""

import io
import json
from typing import Any

import pytest
from fontTools.subset import Subsetter
from fontTools.ttLib import TTFont
from hypothesis import given
from hypothesis import strategies as st

import scenet.diagnostics as diagnostics_module
from scenet.diagnostics import Diagnostic, diagnose, to_sarif
from scenet.limits import LIMITS
from scenet.mcp import Finding, validate
from scenet.solve.text import DEFAULT_FONT_PATH
from tests.strategies import Drawn, DrawnScript, contract, panels, png, scripts

TOO_LONG = "x " * LIMITS.characters_per_text

#: Entries that `check` leaves out whole, `ACTOR` being somebody the panel casts: what reading
#: refuses, what validation does, and what only the panel's names show.
CUT: dict[str, Any] = {
    "not a mapping": 5,
    "two keys": {"say": {"by": "ACTOR", "text": "Hi"}, "caption": {"text": "Hi"}},
    "unknown verb": {"shout": {"by": "ACTOR", "text": "Hi"}},
    "no payload": {"say": "Hi"},
    "nothing said": {"say": {"by": "ACTOR", "text": ""}},
    "no text": {"caption": {}},
    "too long": {"sfx": {"text": TOO_LONG}},
    "unknown speaker": {"say": {"by": "nobody-here", "text": "Hi"}},
}

#: The faults of a later entry, in every message that says which entry it is, and one more
#: whose message does not.
LATER: dict[str, Any] = {
    **CUT,
    "unknown source": {"sfx": {"text": "BAM", "from": "nobody-here"}},
    "drawn and off panel": {"say": {"by": "ACTOR", "text": "Hi", "off_panel": True}},
    "no glyph": {"caption": {"text": "\u4e2d"}},
}


def _entry(fault: Any, actor: str) -> str:
    return json.dumps(fault).replace("ACTOR", actor)


def _as_yaml(document: dict[str, Any], entries: list[str], *, scene: bool) -> tuple[str, int]:
    """The document, a line to a key and to a script entry, and the line of `entries[0]`."""
    lines = [f"{key}: {json.dumps(value)}" for key, value in document.items() if key != "script"]
    before = [json.dumps(entry) for entry in document.get("script", ())]
    lines += ["script:", *(f"  - {entry}" for entry in (*before, *entries))]
    if scene:
        lines = ["panels:", "  only:", *(f"    {line}" for line in lines)]
    return "\n".join(lines) + "\n", len(lines) - len(entries) + 1


def _from_line(found: list[Diagnostic], line: int) -> list[Diagnostic]:
    return [item for item in found if item.region is not None and item.region.start.line == line]


def _assert_only_its_own(right: str, wrong: str, line: int, syntax: str) -> list[Diagnostic]:
    """That `wrong`, which differs from `right` at `line`, adds that line's findings alone.

    Returns what both say.
    """
    expected = diagnose(right, syntax=syntax)
    found = diagnose(wrong, syntax=syntax)
    own = _from_line(found, line)
    assert own, "the line was to be wrong"
    assert not _from_line(expected, line), "the line was to be right"
    rest = [item for item in found if item not in own]
    assert rest == expected
    assert to_sarif(rest)["runs"][0]["results"] == to_sarif(expected)["runs"][0]["results"]

    def told(text: str) -> list[Finding]:
        report = validate(text, syntax=syntax)  # pyright: ignore[reportArgumentType] -- a syntax's name
        return [item for item in report.findings if item.line != line]

    assert told(wrong) == told(right)
    return expected


@given(
    panels(images=False),
    st.sampled_from(sorted(CUT)),
    st.lists(st.sampled_from(sorted(LATER)), min_size=1, max_size=3),
    st.booleans(),
)
def test_a_later_entry_of_a_panels_script(drawn: Drawn, cut: str, later: list[str], scene: bool):
    actor = next(iter(drawn.document["cast"]))
    rest = [_entry(LATER[name], actor) for name in later]
    right, line = _as_yaml(drawn.document, ['{"caption": {"text": "Hi"}}', *rest], scene=scene)
    wrong, _ = _as_yaml(drawn.document, [_entry(CUT[cut], actor), *rest], scene=scene)
    assert _assert_only_its_own(right, wrong, line, "yaml")


@given(scripts(), st.sampled_from(["CAPTION", "SFX"]), st.integers(1, 3))
def test_a_later_cue_of_a_comic_script(drawn: DrawnScript, cut: str, later: int):
    """After the last panel's own cues, one too long to letter, then sounds from nobody."""
    before = drawn.text.rstrip("\n") + "\n\n"
    after = "\n\nSFX (NOBODY): BAM" * later + "\n"
    line = before.count("\n") + 1
    expected = _assert_only_its_own(
        f"{before}{cut}: Hi{after}", f"{before}{cut}: {TOO_LONG}{after}", line, "script"
    )
    assert sum("unknown actor 'NOBODY'" in item.message for item in expected) == later


@pytest.mark.parametrize("cut", ["unknown verb", "nothing said"])
def test_a_figure_a_picture_does_not_draw(cut: str):
    """The one message that says which entry it is and needs a file to be read."""
    files = {
        "a.png": png(300, 200),
        "a.art.yaml": contract((300, 200), {"ana": {"face": {"center": [50, 50], "radius": 20}}}),
    }
    head = "setting: {image: a.png}\ncast: {x: {figure: ana}, y: {figure: zoe}}\nscript:\n"
    later = '  - {"say": {"by": "y", "text": "Hi"}}\n'
    (_, found) = diagnose(f"{head}  - {_entry(CUT[cut], 'x')}\n{later}", syntax="yaml", base=files)
    assert found.rule == "unknown-figure"
    assert found.path == ("script", 1, "say", "by")
    assert "'y' speaks in script entry 1, as figure 'zoe'" in found.message


@pytest.mark.parametrize("cut", ["unknown verb", "nothing said"])
def test_a_script_too_long_says_so_with_an_entry_left_out(cut: str):
    """An entry left out still counts: the panel is as long as it was written."""
    most = LIMITS.events_per_panel
    entries = [_entry(CUT[cut], "a"), *['{"caption": {"text": "Hi"}}'] * most]
    text, _ = _as_yaml({"cast": {"a": {"reference": "alice"}}}, entries, scene=False)
    found = {(item.rule, item.path[:2]): item.message for item in diagnose(text, syntax="yaml")}
    assert set(found) == {("limit", ("script",)), ("invalid-field", ("script", 0))}
    assert f"this one {most + 1}" in found["limit", ("script",)]


@pytest.mark.parametrize("scene", [False, True], ids=["panel", "scene"])
@pytest.mark.parametrize("cut", sorted(CUT))
def test_an_entry_left_out_is_the_only_finding_and_nothing_is_compiled(
    cut: str, scene: bool, monkeypatch: pytest.MonkeyPatch
):
    """What stands where it was says nothing of its own, is not counted as words, and is
    never compiled: a panel with something left out has an error, and stops there."""
    refuse = _never(cut)
    for name in ("compile_ir", "compile_text", "_over_the_word_limits"):
        monkeypatch.setattr(diagnostics_module, name, refuse)
    cast = {"cast": {"a": {"reference": "alice"}}}
    text, line = _as_yaml(cast, [_entry(CUT[cut], "a")], scene=scene)
    found = diagnose(text, syntax="yaml", deep=True)
    assert [item.region.start.line for item in found if item.region] == [line] * len(found)
    assert len(found) == 1


def test_a_cue_left_out_is_the_only_finding_and_nothing_is_compiled(
    monkeypatch: pytest.MonkeyPatch,
):
    for name in ("compile_ir", "compile_text", "_over_the_word_limits"):
        monkeypatch.setattr(diagnostics_module, name, _never(name))
    text = f"PAGE 1\n\nPANEL 1\n\nCAPTION: {TOO_LONG}\n"
    (found,) = diagnose(text, syntax="script", deep=True)
    assert (found.rule, found.path) == ("limit", ("panels", "1", "script", 0, "caption", "text"))


def _never(what: str) -> Any:
    def called(*_: object, **__: object) -> None:
        raise AssertionError(f"{what}: called on a panel with an entry left out")

    return called


def _without_a_closing_quote() -> bytes:
    """A shipped face that draws an opening quote and letters, and no closing quote."""
    face = TTFont(DEFAULT_FONT_PATH)
    subsetter = Subsetter()
    subsetter.populate(unicodes=[*range(0x20, 0x7F), 0x201C])
    subsetter.subset(face)
    out = io.BytesIO()
    face.save(out)
    return out.getvalue()


def test_a_run_of_captions_is_still_one_run():
    """A run of one speaker's captions closes its quote on the last alone, and the one left
    out was in the run: the caption before it still has no closing quote to letter."""
    files = {"f.ttf": _without_a_closing_quote()}

    def spoken(text: str) -> str:
        return json.dumps({"caption": {"text": text, "kind": "spoken", "by": "maya"}})

    head: dict[str, Any] = {"lettering": {"font": "f.ttf"}}
    last = json.dumps({"caption": {"text": "\u4e2d"}})

    def at(text: str) -> list[tuple[object, ...]]:
        entries = [spoken("One"), spoken(text), last]
        written, _ = _as_yaml(head, entries, scene=False)
        found = diagnose(written, syntax="yaml", base=files)
        return [(item.rule, item.path[:2]) for item in found if item.path[1:2] != (1,)]

    assert at("Two") == at("") == [("missing-glyph", ("script", 2))]
