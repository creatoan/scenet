"""A character the face lacks is a located error, never a letter dropped in silence (#457).

The balloon was measured as if the character were there and drawn without it: measurement and
rendering disagreed, and `check` said "ok". Now every lettered text -- a balloon, a caption,
a sound effect, in whichever face letters each of its characters -- is checked against that
face before anything is solved, and a character with no glyph is one `missing-glyph` finding
at the text, naming it, its code point and the face.
"""

import re
import string
import unicodedata
from collections.abc import Iterator
from pathlib import Path

import pytest
from fontTools import subset
from fontTools.ttLib import TTFont
from hypothesis import given, settings
from hypothesis import strategies as st

import scenet
import scenet.cli
from scenet import PanelSyntaxError, ScriptSyntaxError
from scenet.core import PanelCore
from scenet.diagnostics import RULES, diagnose, diagnose_file
from scenet.frontends.registry import frontend_for
from scenet.ir import CaptionEvent, Face, SayEvent, SfxEvent
from scenet.lettering import MISSING_GLYPH_RULE, missing_glyphs
from scenet.solve.text import FontMetrics, Typeface, ignorable, lettered, load_metrics

ROOT = Path(__file__).parent.parent
NEUE = ROOT / "examples" / "gallery" / "fonts" / "ComicNeue-Regular.ttf"
KANJI = "Kanji 漢 here"
CAST = "cast: {alice: {reference: alice}}\n"


def _say(text: str, *, lettering: str = "") -> str:
    return f"{CAST}{lettering}script:\n  - say: {{by: alice, text: {text!r}}}\n"


def _missing(text: str, *, beside: Path | None = None) -> list[str]:
    """What `check` says of a document's missing letters; written beside a font if given."""
    if beside is None:
        found = diagnose(text, syntax="yaml")
    else:
        document = beside.parent / "letters.panel.yaml"
        document.write_text(text, encoding="utf-8")
        found = diagnose_file(document)
    return [item.message for item in found if item.rule == "missing-glyph"]


@pytest.fixture(scope="module")
def ascii_font(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Comic Neue cut down to printable ASCII: no curly quotes, no accents, no joiners."""
    font = TTFont(NEUE)
    options = subset.Options()
    options.notdef_outline = True
    cutter = subset.Subsetter(options)
    cutter.populate(text=string.printable)
    cutter.subset(font)
    path = tmp_path_factory.mktemp("fonts") / "ascii.ttf"
    font.save(path)
    return path


def _in(font: Path) -> str:
    return f"lettering: {{font: {font.name}}}\n"


class TestTheReproducer:
    def test_check_says_the_character_its_code_point_and_the_face(self):
        found = diagnose(_say(KANJI), syntax="yaml")
        assert [item.rule for item in found] == ["missing-glyph"]
        (finding,) = found
        assert finding.level == "error"
        assert "漢" in finding.message
        assert "U+6F22" in finding.message
        assert "Source Sans Pro Regular" in finding.message
        assert finding.path == ("script", 0, "say", "text")
        assert finding.region is not None
        assert finding.region.start.line == 3

    def test_an_emoji_is_the_same(self):
        (message,) = _missing(_say("Smile 😀 now"))
        assert "😀" in message
        assert "U+1F600" in message

    def test_the_compile_refuses_it_before_solving(self):
        with pytest.raises(PanelSyntaxError) as caught:
            scenet.compile_panel(_say(KANJI))
        assert caught.value.rule == "missing-glyph"
        assert caught.value.loc == ("script", 0, "say", "text")
        assert "U+6F22" in str(caught.value)

    def test_every_missing_character_of_a_text_is_named_once_in_one_finding(self):
        (message,) = _missing(_say("漢 and 漢 and 字"))
        assert message.count("U+6F22") == 1
        assert "U+5B57" in message

    def test_a_comic_script_raises_a_script_error(self):
        script = (
            "---\ncast: {ALICE: {reference: alice}}\n---\n"
            "Panel 1. A corner.\n\nALICE:\nKanji 漢 here.\n"
        )
        with pytest.raises(ScriptSyntaxError) as caught:
            scenet.compile(script, syntax="script")
        assert caught.value.rule == "missing-glyph"
        found = [item for item in diagnose(script, syntax="script") if item.rule == "missing-glyph"]
        assert len(found) == 1
        assert found[0].region is not None
        # At the cue, as every finding about what a speech says is.
        assert found[0].region.start.line == 6

    def test_the_rule_is_an_error_in_the_catalogue(self):
        assert MISSING_GLYPH_RULE == "missing-glyph"
        assert RULES["missing-glyph"].level == "error"


class TestEveryFace:
    def test_a_caption_in_italic(self):
        text = f"{CAST}script:\n  - caption: {{text: 'Kyoto, 漢'}}\n"
        (message,) = _missing(text)
        assert "Source Sans Pro Italic" in message
        assert "italic" in message

    def test_a_stressed_word_in_bold_italic(self):
        (message,) = _missing(_say("I _漢_ you"))
        assert "Source Sans Pro Bold Italic" in message

    def test_a_sound_effect_in_the_display_face(self):
        text = "script:\n  - sfx: {text: 'BLAM 漢'}\n"
        (message,) = _missing(text)
        assert "Bangers" in message
        assert "sound effect" in message

    def test_a_face_standing_in_is_the_one_checked(self, ascii_font: Path):
        # No italic named: the regular face letters the caption, and lacks the letter.
        text = f"{CAST}{_in(ascii_font)}script:\n  - caption: {{text: 'Caf\u00e9'}}\n"
        (message,) = _missing(text, beside=ascii_font)
        assert "U+00E9" in message

    def test_the_font_given_in_python_is_the_one_checked(self, ascii_font: Path):
        font = scenet.Font.from_bytes(ascii_font.read_bytes())
        with pytest.raises(PanelSyntaxError, match=re.escape("U+00E9")):
            scenet.compile_panel(_say("Caf\u00e9"), font=font)


class TestWhatCountsAsPresent:
    def test_a_quotation_mark_scenet_adds_is_said_to_be_scenets(self, ascii_font: Path):
        text = f"{CAST}{_in(ascii_font)}script:\n  - caption: {{text: Run, kind: spoken}}\n"
        (message,) = _missing(text, beside=ascii_font)
        assert "U+201C" in message
        assert "U+201D" in message
        assert "quotation mark" in message
        assert "Scenet" in message

    def test_a_combining_mark_is_a_character_of_its_own(self, ascii_font: Path):
        (message,) = _missing(_say("Cafe\u0301", lettering=_in(ascii_font)), beside=ascii_font)
        assert "U+0301" in message
        assert "U+0065" not in message

    def test_the_help_says_to_write_the_precomposed_letter(self):
        assert "precomposed" in RULES["missing-glyph"].help

    def test_a_default_ignorable_the_face_lacks_is_no_finding_and_no_width(self, ascii_font: Path):
        metrics = FontMetrics(ascii_font)
        for character in ("‍", "️", "­", "\U000e0101"):
            assert not metrics.has(character)
            assert ignorable(character)
            assert metrics.step(character, None) == 0
        text = _say("a\u200db\ufe0f", lettering=_in(ascii_font))
        assert _missing(text, beside=ascii_font) == []

    def test_a_visible_format_character_is_not_ignorable(self):
        # Category Cf, and drawn: the Arabic number sign and its kin are not exempt.
        for character in ("؀", "۝", "܏", "࣢"):
            assert unicodedata.category(character) == "Cf"
            assert not ignorable(character)

    def test_a_glyph_is_present_when_it_is_not_notdef(self, ascii_font: Path):
        metrics = FontMetrics(ascii_font)
        assert metrics.has("A")
        assert metrics.has(" ")
        assert not metrics.has("漢")
        assert metrics.glyph_id("漢") is None
        assert metrics.outline("漢") == ""
        assert metrics.glyph_pdf_path("漢") == ""


class TestTheBuild:
    def test_build_fails_with_the_finding_live_text_or_not(self, tmp_path: Path):
        document = tmp_path / "kanji.panel.yaml"
        document.write_text(_say(KANJI), encoding="utf-8")
        for flags in ([], ["--live-text"]):
            out = tmp_path / ("live" if flags else "outlines")
            code = scenet.cli.main(["build", str(document), "-o", str(out), *flags])
            assert code != 0
            assert not any(out.glob("*.svg")) if out.exists() else True


def _documents() -> Iterator[Path]:
    for folder in (ROOT / "examples" / "gallery", ROOT / "tests" / "rule_corpus"):
        for path in sorted(folder.iterdir()):
            if (
                path.is_file()
                and path.suffix in {".yaml", ".script"}
                and path.name != "manifest.yaml"
            ):
                yield path


def _drawn(core: PanelCore) -> set[tuple[Face, str]]:
    """Every (face, character) a Core letters, spaces aside."""
    pairs: set[tuple[Face, str]] = set()
    for item in (*core.balloons, *core.captions):
        face = Face.ITALIC if getattr(item, "italic", False) else Face.REGULAR
        if item.runs:
            pairs |= {(run.face, c) for line in item.runs for run in line for c in run.text}
        else:
            pairs |= {(face, c) for line in item.lines for c in line}
    pairs |= {(Face.DISPLAY, glyph.char) for sfx in core.sfx for glyph in sfx.glyphs}
    return {(face, c) for face, c in pairs if not c.isspace()}


def _checked(events: tuple[SayEvent | CaptionEvent | SfxEvent, ...]) -> set[tuple[Face, str]]:
    pairs: set[tuple[Face, str]] = set()
    for index in range(len(events)):
        text = lettered(events, index)
        pairs |= set(zip(text.faces, text.text, strict=True))
    return {(face, c) for face, c in pairs if not c.isspace()}


@pytest.mark.parametrize("document", list(_documents()), ids=lambda path: path.name)
def test_what_the_check_reads_is_what_the_core_letters(document: Path):
    """One function says which face letters which character, for the solver and the check."""
    try:
        book = scenet.compile(document)
    except scenet.ScenetError:
        pytest.skip("does not compile: a corpus case of another rule")
    parsed = frontend_for(document).parse(document.read_text(encoding="utf-8"), source=document)
    for name, result in book.panels.items():
        assert _checked(parsed.panels[name].script) == _drawn(result.core), name


ALPHABET = st.sampled_from(["a", "B", "7", " ", ",", "漢", "😀", "‍", "️", "é", "́"])


@settings(max_examples=60, deadline=None)
@given(text=st.text(ALPHABET, min_size=1, max_size=12).filter(lambda t: t.strip()))
def test_every_character_is_drawn_or_named(text: str):
    """Never fewer outlines than characters without a finding that names each one missing."""
    event = SayEvent(by="alice", text=text)
    family = Typeface()
    found = missing_glyphs((event,), family)
    named = "".join(message for _, message in found)
    regular = load_metrics(None)
    for character in set(text):
        exempt = character.isspace() or ignorable(character)
        if regular.has(character) or exempt:
            continue
        assert f"U+{ord(character):04X}" in named
    if not found:
        drawn = [c for c in text if not (c.isspace() or ignorable(c))]
        assert all(regular.outline(c) for c in drawn)
