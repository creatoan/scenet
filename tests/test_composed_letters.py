"""A letter and the mark typed after it are lettered as the one letter they make (#389).

macOS writes file names that way, and so do some keyboards and editors: `é` as `e` and
U+0301. Each was set on its own, so the mark landed beside its letter, on top of a capital,
or in a finding that said the face had no such character while it had the letter.

The composed letter is used when the face has it. Measuring, drawing and checking ask the
one question, :meth:`FontMetrics.letters`, and what a reader is given stays as written.
"""

import re
import string
import unicodedata
from pathlib import Path

import pytest
from fontTools import subset
from fontTools.ttLib import TTFont
from hypothesis import given
from hypothesis import strategies as st

import scenet
from scenet.core import PanelCore
from scenet.emit.pdf import render_pdf
from scenet.ir import CaptionEvent, Face, SayEvent, SfxEvent
from scenet.lettering import missing_glyphs
from scenet.solve.text import (
    FORMER_FACES,
    FontMetrics,
    Styled,
    Typeface,
    layout_text,
    load_metrics,
)

ROOT = Path(__file__).parent.parent
NEUE = ROOT / "examples" / "gallery" / "fonts" / "ComicNeue-Regular.ttf"
#: A face with the letters and with the marks they are made of.
MARKED = FORMER_FACES[Face.REGULAR]
GRAVE, ACUTE, CIRCUMFLEX, TILDE = "\u0300", "\u0301", "\u0302", "\u0303"
DIAERESIS, DOT_BELOW, OGONEK, JOINER = "\u0308", "\u0323", "\u0328", "\u034f"


def _cut(folder: Path, letters: str, *, marks: str) -> FontMetrics:
    """A face cut down to ASCII, and the letters and marks given."""
    font = TTFont(MARKED)
    options = subset.Options()
    options.notdef_outline = True
    cutter = subset.Subsetter(options)
    cutter.populate(text=string.printable + letters + marks)
    cutter.subset(font)
    path = folder / "cut.ttf"
    font.save(path)
    return FontMetrics(path)


def _composed(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def _apart(text: str) -> str:
    return unicodedata.normalize("NFD", text)


class _Has(FontMetrics):
    """A face that has the characters it is told it has, to ask about composition alone."""

    def __init__(self, characters: str) -> None:
        super().__init__(NEUE)
        self._only = frozenset(characters)

    def has(self, character: str) -> bool:
        return character in self._only


class TestTheLetterDrawn:
    def test_a_letter_and_its_mark_are_the_one_letter(self):
        assert load_metrics().letters(f"Cafe{ACUTE}!") == ("C", "a", "f", "é", "", "!")

    def test_a_capital_too(self):
        assert load_metrics().letters(f"E{ACUTE}A{CIRCUMFLEX}") == ("É", "", "Â", "")

    def test_a_letter_composed_already_is_left_alone(self):
        assert load_metrics().letters("été") == ("é", "t", "é")

    @pytest.mark.parametrize("marks", [CIRCUMFLEX + DOT_BELOW, DOT_BELOW + CIRCUMFLEX])
    def test_two_marks_make_one_letter_in_either_order(self, marks: str):
        assert _Has("aâạậ").letters("a" + marks) == ("ậ", "", "")

    @pytest.mark.parametrize("marks", [CIRCUMFLEX + DOT_BELOW, DOT_BELOW + CIRCUMFLEX])
    def test_two_marks_do_not_need_the_letter_with_one(self, marks: str):
        assert _Has("aậ").letters("a" + marks) == ("ậ", "", "")

    def test_a_mark_joins_a_letter_that_has_one_already(self):
        assert _Has("âấ").letters(f"â{ACUTE}") == ("ấ", "")

    def test_two_marks_on_one_side_keep_their_order(self):
        """An acute over a circumflex is `ấ`; a circumflex over an acute is no letter."""
        face = _Has("aáâấ")
        assert face.letters("a" + CIRCUMFLEX + ACUTE) == ("ấ", "", "")
        assert face.letters("a" + ACUTE + CIRCUMFLEX) == ("á", "", CIRCUMFLEX)

    def test_a_mark_does_not_jump_over_one_on_the_same_side(self):
        """`x` and a tilde make no letter, and the acute after it is not the first mark."""
        assert _Has("aá").letters("a" + TILDE + ACUTE) == ("a", TILDE, ACUTE)

    def test_a_face_without_the_composed_letter_sets_what_was_written(self):
        assert _Has("e" + ACUTE).letters("e" + ACUTE) == ("e", ACUTE)

    @pytest.mark.parametrize("marks", [CIRCUMFLEX + DOT_BELOW, DOT_BELOW + CIRCUMFLEX])
    def test_a_face_with_half_the_letter_composes_that_half(self, marks: str):
        letters = _Has("aâ" + DOT_BELOW).letters("a" + marks)
        assert letters == ("â", *("" if mark == CIRCUMFLEX else mark for mark in marks))

    def test_a_mark_alone_or_after_a_space_stays_a_mark(self):
        assert load_metrics().letters(ACUTE) == (ACUTE,)
        assert load_metrics().letters(f"a {ACUTE}") == ("a", " ", ACUTE)

    def test_a_joiner_keeps_them_apart(self):
        """U+034F between a letter and a mark is how a writer asks for exactly that."""
        text = f"e{JOINER}{ACUTE}"
        assert load_metrics().letters(text) == tuple(text)

    def test_letters_unicode_composes_since_2003_are_left_apart(self):
        """What is drawn does not follow the Unicode tables of the Python that runs it."""
        newer = "\U00011131\U00011127"
        assert _Has("\U0001112e").letters(newer) == tuple(newer)

    def test_a_long_run_of_marks_is_read_once(self):
        text = "a" + (ACUTE + DOT_BELOW) * 50_000
        letters = _Has("aáạ").letters(text)
        assert len(letters) == len(text)
        assert letters[0] == "ạ"

    @given(st.text(st.sampled_from("aeoxAE đ" + GRAVE + ACUTE + CIRCUMFLEX + DOT_BELOW + OGONEK)))
    def test_what_is_drawn_reads_as_what_was_written(self, text: str):
        for face in (load_metrics(), _Has("aeoxAE đáâạậéêẹệ")):
            letters = face.letters(text)
            assert len(letters) == len(text)
            assert _composed("".join(letters)) == _composed(text)


class TestMeasuredAsDrawn:
    WORDS = ("Été à l'île", "ÀÉÎÕÜ", "Vẫn ậm ừ", "Tävling, Åre.")

    @pytest.mark.parametrize("words", WORDS)
    @pytest.mark.parametrize("face", list(Face))
    def test_it_is_as_wide_as_the_composed_text(self, words: str, face: Face):
        metrics = Typeface().face(face)
        words = "".join(each for each in words if metrics.has(each))
        assert metrics.measure(_apart(words), 30) == metrics.measure(words, 30)

    @pytest.mark.parametrize("words", WORDS)
    def test_a_line_kerns_across_the_mark(self, words: str):
        metrics = load_metrics()
        words = "".join(each for each in words if metrics.has(each))
        outlines = [pair for pair in metrics.glyph_outlines(_apart(words)) if pair != ("", 0.0)]
        assert outlines == metrics.glyph_outlines(words)

    def test_a_text_breaks_where_the_composed_one_does(self):
        text = "Voilà l'été où tout a commencé, là-bas, à côté de l'île."
        composed = layout_text(text, font_size=30)
        apart = layout_text(_apart(text), font_size=30)
        assert apart.lines == tuple(map(_apart, composed.lines))
        assert apart.line_widths == composed.line_widths
        assert (apart.width, apart.height) == (composed.width, composed.height)

    def test_a_mark_in_another_face_is_not_the_letters(self):
        text = Styled.of("e") + Styled.of(ACUTE, Face.ITALIC)
        assert Typeface().letters(text) == ("e", ACUTE)


SCRIPT = """\
cast: {alice: {reference: alice}}
script:
  - say: {by: alice, text: "%s"}
  - caption: {text: "%s"}
  - sfx: {text: "%s", arc: 30}
"""


type Both = tuple[scenet.Book, scenet.Book]


def _panel(*texts: str, apart: bool) -> scenet.Book:
    written = tuple(map(_apart if apart else _composed, texts))
    return scenet.compile(SCRIPT % written, syntax="yaml")


def _svg(book: scenet.Book, *, live_text: bool = False) -> str:
    return scenet.render(_core(book), resources=book.resources, live_text=live_text)


def _core(book: scenet.Book) -> PanelCore:
    (panel,) = book.panels.values()
    return panel.core


@pytest.fixture(scope="module")
def both() -> Both:
    """One panel, written with its letters composed, and with every mark apart."""
    texts = ("_Écoute_, l'été à côté !", "Forêt, tôt.", "CRÂÀC")
    return _panel(*texts, apart=False), _panel(*texts, apart=True)


def _paths(svg: str) -> list[str]:
    return re.findall(r"<path [^>]*>", svg)


class TestAPanel:
    def test_every_letter_is_drawn_where_the_composed_one_is(self, both: Both):
        composed, apart = both
        assert _paths(_svg(apart)) == _paths(_svg(composed))
        assert len(_paths(_svg(composed))) > 30

    def test_the_core_and_the_reader_get_what_was_written(self, both: Both):
        _, apart = both
        core = _core(apart)
        assert "".join(core.balloons[0].lines).replace(" ", "") == _apart("Écoute,l'étéàcôté!")
        assert " ".join(core.captions[0].lines) == _apart("Forêt, tôt.")
        assert core.sfx[0].text == _apart("CRÂÀC")
        assert _apart("l'été à côté") in _svg(apart, live_text=True)

    def test_a_mark_drawn_with_its_letter_is_set_where_the_letter_ends(self, both: Both):
        _, apart = both
        (caption,) = _core(apart).captions
        (line,) = caption.setting
        (offsets,) = line.offsets
        (text,) = caption.lines
        for index, character in enumerate(text[:-1]):
            if unicodedata.combining(character):
                assert offsets[index] == offsets[index + 1]

    def test_a_sound_effect_has_a_glyph_for_each_letter_drawn(self, both: Both):
        composed, apart = both
        (whole,), (marked,) = _core(composed).sfx, _core(apart).sfx
        assert "".join(glyph.char for glyph in marked.glyphs) == "CRÂÀC"
        assert marked.glyphs == whole.glyphs
        assert marked.zone == whole.zone

    def test_a_core_read_back_draws_the_same(self, both: Both):
        _, apart = both
        read = PanelCore.model_validate_json(_core(apart).model_dump_json())
        assert scenet.render(read, resources=apart.resources) == _svg(apart)

    @pytest.mark.parametrize("live_text", [False, True])
    def test_print_letters_it_the_same(self, both: Both, live_text: bool):
        composed, apart = both
        whole, marked = (
            render_pdf(book.core, resources=book.resources, live_text=live_text)
            for book in (composed, apart)
        )
        assert marked == whole


class TestWhatIsMissing:
    """The check asks the same question, so it names what would not be drawn, and no more."""

    def test_a_mark_the_face_lacks_is_not_missing_when_it_has_the_letter(self, tmp_path: Path):
        face = _cut(tmp_path, "éÉ", marks="")
        said = (SayEvent(by="a", text=f"Cafe{ACUTE} E{ACUTE}"),)
        assert not face.has(ACUTE)
        assert missing_glyphs(said, Typeface(regular=face)) == []

    def test_it_is_when_it_has_not(self, tmp_path: Path):
        face = _cut(tmp_path, "É", marks="")
        said = (SayEvent(by="a", text=f"Cafe{ACUTE} E{ACUTE}"),)
        ((_, message),) = missing_glyphs(said, Typeface(regular=face))
        assert "U+0301" in message
        assert "U+0065" not in message

    def test_a_face_without_the_letter_measures_and_draws_the_two(self, tmp_path: Path):
        face = _cut(tmp_path, "", marks=ACUTE)
        text = f"e{ACUTE}t"
        assert not face.has("é")
        assert face.measure(text, 1) == pytest.approx(sum(map(face.step, text)))
        assert [path for path, _ in face.glyph_outlines(text)] == [*map(face.outline, text)]
        assert missing_glyphs((SayEvent(by="a", text=text),), Typeface(regular=face)) == []

    def test_a_caption_and_a_sound_effect_are_read_the_same_way(self, tmp_path: Path):
        face = _cut(tmp_path, "é", marks="")
        script = (CaptionEvent(text=f"e{ACUTE}"), SfxEvent(text=f"e{ACUTE}"))
        assert missing_glyphs(script, Typeface(italic=face, display=face)) == []
