"""A character the face lacks is a located error, never a letter dropped in silence (#457).

The balloon was measured as if the character were there and drawn without it: measurement and
rendering disagreed, and `check` said "ok". Now every lettered text -- a balloon, a caption,
a sound effect, in whichever face letters each of its characters -- is checked against that
face before anything is solved, and a character with no glyph is one `missing-glyph` finding
at the text, naming it, its code point and the face.
"""

import json
import re
import string
import unicodedata
from collections.abc import Iterator
from pathlib import Path

import pytest
from fontTools import subset
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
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
from scenet.solve.text import (
    FontMetrics,
    Typeface,
    ignorable,
    is_space,
    lettered,
    load_metrics,
)

ROOT = Path(__file__).parent.parent
NEUE = ROOT / "examples" / "gallery" / "fonts" / "ComicNeue-Regular.ttf"
KANJI = "Kanji 漢 here"
CAST = "cast: {alice: {reference: alice}}\n"


def _say(text: str, *, lettering: str = "") -> str:
    """A balloon saying `text`, written as a YAML double-quoted string: every character
    itself, where Python's `repr` would write an invisible one as a backslash escape."""
    said = json.dumps(text, ensure_ascii=False)
    return f"{CAST}{lettering}script:\n  - say: {{by: alice, text: {said}}}\n"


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
        assert "Comic Neue Regular" in finding.message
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
        assert "Comic Neue Italic" in message
        assert "italic" in message

    def test_a_stressed_word_in_bold_italic(self):
        (message,) = _missing(_say("I _漢_ you"))
        assert "Comic Neue Bold Italic" in message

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

    def test_the_help_does_not_send_the_author_to_the_precomposed_letter(self):
        """A letter and its mark are lettered as that letter already."""
        assert "does not help" in RULES["missing-glyph"].help

    def test_a_default_ignorable_the_face_lacks_is_no_finding_and_no_width(self, ascii_font: Path):
        metrics = FontMetrics(ascii_font)
        for character in ("‍", "️", "­", "\U000e0101"):
            assert not metrics.has(character)
            assert ignorable(character)
            assert metrics.step(character, None) == 0
        text = _say("a\u200db\ufe0f", lettering=_in(ascii_font))
        assert _missing(text, beside=ascii_font) == []

    def test_a_space_the_face_lacks_takes_the_word_space(self, ascii_font: Path):
        # A thin space and an ideographic one: spaces, and not in the cut-down face.
        metrics = FontMetrics(ascii_font)
        word = metrics.step(" ", None)
        for character in ("\u2009", "\u3000", "\u00a0"):
            assert not metrics.has(character)
            assert is_space(character)
            assert metrics.step(character, None) == word
        assert _missing(_say("a\u2009b\u3000c", lettering=_in(ascii_font)), beside=ascii_font) == []

    def test_the_ogham_space_mark_is_drawn_and_so_can_be_missing(self):
        # White space to Unicode, and a visible stroke: not exempt.
        assert not is_space("\u1680")
        (message,) = _missing(f'{CAST}script:\n  - say: {{by: alice, text: "a\\u1680b"}}\n')
        assert "U+1680" in message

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


def _one_glyph_for_many(path: Path, characters: str, *, notdef: str = "") -> Path:
    """A font whose character map sends each of `characters` to one glyph, `notdef` to glyph 0."""
    builder = FontBuilder(1000, isTTF=True)
    builder.setupGlyphOrder([".notdef", "mark"])
    builder.setupCharacterMap(
        {ord(character): "mark" for character in characters}
        | {ord(character): ".notdef" for character in notdef}
    )
    builder.setupGlyf({name: TTGlyphPen(None).glyph() for name in (".notdef", "mark")})
    builder.setupHorizontalMetrics({".notdef": (500, 0), "mark": (600, 0)})
    builder.setupHorizontalHeader(ascent=800, descent=-200)
    builder.save(str(path))
    return path


class TestWhatPresenceKeeps:
    """What a face remembers of the characters it was asked about: one answer per glyph.

    A face is kept across documents (in watch mode, in the MCP server), and every character
    of every document is asked about. A character map can send all of Unicode's 1.1 million
    code points to one glyph in a file of a few kilobytes, so an answer kept per character
    grew with every document read.
    """

    def test_a_character_the_face_lacks_is_answered_and_not_kept(self, ascii_font: Path):
        metrics = FontMetrics(ascii_font)
        absent = [chr(code) for code in range(0x4E00, 0x4E00 + 5000)]
        assert not any(metrics.has(character) for character in absent)
        assert metrics._present == {}

    def test_characters_drawn_with_one_glyph_keep_one_answer(self, tmp_path: Path):
        many = "".join(chr(code) for code in range(0x4E00, 0x4E00 + 5000))
        metrics = FontMetrics(_one_glyph_for_many(tmp_path / "many.ttf", many))
        assert all(metrics.has(character) for character in many)
        assert len(metrics._present) == 1

    def test_the_answer_kept_for_a_glyph_is_the_one_given(
        self, ascii_font: Path, monkeypatch: pytest.MonkeyPatch
    ):
        metrics = FontMetrics(ascii_font)
        assert metrics.has("A")
        monkeypatch.setattr(metrics._font, "getReverseGlyphMap", lambda: pytest.fail("asked again"))
        assert metrics.has("A")

    def test_a_character_mapped_to_glyph_zero_is_not_present(self, tmp_path: Path):
        metrics = FontMetrics(_one_glyph_for_many(tmp_path / "zero.ttf", "AB", notdef="CD"))
        assert [metrics.has(character) for character in "ABCDE"] == [
            True,
            True,
            False,
            False,
            False,
        ]
        assert [metrics.has(character) for character in "ABCDE"] == [
            True,
            True,
            False,
            False,
            False,
        ]
        # A code point sent to glyph 0 is one the character map does not list: nothing kept.
        assert list(metrics._present.values()) == [True]


class TestTheBuild:
    def test_build_fails_with_the_finding_live_text_or_not(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ):
        document = tmp_path / "kanji.panel.yaml"
        document.write_text(_say(KANJI), encoding="utf-8")
        for flags in ([], ["--live-text"]):
            out = tmp_path / ("live" if flags else "outlines")
            code = scenet.cli.main(["build", str(document), "-o", str(out), *flags])
            said = capsys.readouterr().err
            assert code != 0
            assert not any(out.glob("*.svg")) if out.exists() else True
            # Placed as `check` places it: the file, the line and the rule.
            assert f"{document}:3:" in said
            assert "missing-glyph" in said
            assert "U+6F22" in said

    def test_check_and_build_agree_when_the_cast_is_wrong_too(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ):
        # Build refuses the letters before it resolves the cast, so check reports them
        # beside the unknown puppet rather than stopping at it.
        document = tmp_path / "both.panel.yaml"
        document.write_text(
            "cast: {alice: {reference: nobody}}\nscript:\n  - say: {by: alice, text: Kanji 漢}\n",
            encoding="utf-8",
        )
        rules = [item.rule for item in diagnose_file(document)]
        assert rules == ["unknown-puppet", "missing-glyph"]
        code = scenet.cli.main(["build", str(document), "-o", str(tmp_path / "out")])
        said = capsys.readouterr().err
        assert code != 0
        assert f"{document}:3:" in said
        assert "missing-glyph" in said

    def test_a_script_checks_its_letters_whatever_else_is_wrong(self):
        script = (
            "---\ncast: {ALICE: {reference: nobody}}\n---\n"
            "Panel 1. A corner.\n\nALICE:\nKanji 漢 here.\n"
        )
        rules = [item.rule for item in diagnose(script, syntax="script")]
        assert "missing-glyph" in rules
        assert "unknown-puppet" in rules


class TestTheMessage:
    def test_three_letters_across_two_faces_of_a_caption(self, ascii_font: Path):
        # No italic named: the regular file letters the caption's italic and its stress.
        text = (
            f"{CAST}{_in(ascii_font)}script:\n"
            "  - caption: {text: 'Caf\u00e9 _\u00fc\u00f1\u00e7_'}\n"
        )
        (message,) = _missing(text, beside=ascii_font)
        assert message == (
            "'\u00e9' (U+00E9) has no glyph in Comic Neue Regular, the italic face this "
            "caption is lettered in, so it would not be drawn; '\u00fc' (U+00FC), '\u00f1' "
            "(U+00F1) and '\u00e7' (U+00E7) have no glyph in Comic Neue Regular, the bold "
            "italic face this caption is lettered in, so they would not be drawn"
        )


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
    return {(face, c) for face, c in pairs if not is_space(c)}


def _checked(events: tuple[SayEvent | CaptionEvent | SfxEvent, ...]) -> set[tuple[Face, str]]:
    pairs: set[tuple[Face, str]] = set()
    for index in range(len(events)):
        text = lettered(events, index)
        pairs |= set(zip(text.faces, text.text, strict=True))
    return {(face, c) for face, c in pairs if not is_space(c)}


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
        exempt = is_space(character) or ignorable(character)
        if regular.has(character) or exempt:
            continue
        assert f"U+{ord(character):04X}" in named
    if not found:
        drawn = [c for c in text if not (is_space(c) or ignorable(c))]
        assert all(regular.outline(c) for c in drawn)
