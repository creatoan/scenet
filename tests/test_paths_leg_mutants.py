"""What the `paths` mutation leg let through: `lettering.py` and `paths.py` (#579).

A face's refusal names the face and the key that named it, only what a panel says is counted
against a face, and a file that cannot be read says the system's reason.
"""

from collections.abc import Sequence
from pathlib import Path

import pytest
from fontTools.pens.ttGlyphPen import TTGlyphPen

import scenet.lettering
import scenet.paths
from scenet import CaptionEvent, Font, PanelSyntaxError, SayEvent, SfxEvent, compile_panel
from scenet.assets.artwork import ContractError
from scenet.assets.contract import PuppetFileError, load_puppet_file
from scenet.core import PanelCore
from scenet.errors import MalformedAssetError, RenderError
from scenet.ir import Face, FontSpec, ScriptEvent
from scenet.lettering import draw_lettering, missing_glyphs, typeface_of
from scenet.paths import marker_fault, read_relative
from scenet.solve import text
from scenet.solve.text import FontMetrics, Typeface
from tests.puppets import KID, KID_PATH
from tests.test_glyph_bounds import PROBED, _builder, _composites, _outline, _saved

#: Points of a light glyph, and of a heavy one, which counts its points and their square
#: over 256: 651 where the light one counts 10.
LIGHT, HEAVY = 10, 300

#: What a face may add up to, so that one light letter fits and nothing beside it.
ONE_LETTER = LIGHT


def _face(points: dict[str, int]) -> FontMetrics:
    """A face with these characters, each its own glyph of so many points."""
    names = [f"g{index}" for index in range(len(points))]
    cmap = {ord(character): name for character, name in zip(points, names, strict=True)}
    builder = _builder([".notdef", *names], cmap, truetype=True)
    glyphs = {".notdef": TTGlyphPen(None).glyph()}
    glyphs.update(
        {name: _outline(count) for name, count in zip(names, points.values(), strict=True)}
    )
    builder.setupGlyf(glyphs, calcGlyphBounds=False)
    return FontMetrics(Path("a.ttf"), data=_saved(builder))


BALLOON = SayEvent(by="a", text="a")
BOTH = FontSpec(regular="a.ttf", italic="b.ttf")


class TestOnlyWhatAPanelSaysIsCountedAgainstAFace:
    """`draw_lettering` adds up the glyphs of a panel's letters, against the face's budget."""

    def _drawn(self, said: str, budget: int, monkeypatch: pytest.MonkeyPatch) -> None:
        family = Typeface(regular=_face({"a": LIGHT, "b": LIGHT, "X": HEAVY, " ": LIGHT}))
        monkeypatch.setattr(text, "MAX_FACE_WORK", budget)
        draw_lettering((SayEvent(by="a", text=said),), family, BOTH)

    def test_a_letter_it_never_says_is_not(self, monkeypatch: pytest.MonkeyPatch):
        self._drawn("ab", 2 * LIGHT, monkeypatch)

    def test_the_space_between_two_words_is(self, monkeypatch: pytest.MonkeyPatch):
        with pytest.raises(PanelSyntaxError, match="its letters add up to more than"):
            self._drawn("a a", ONE_LETTER, monkeypatch)

    def test_what_follows_a_space_that_is_not_drawn_is(self, monkeypatch: pytest.MonkeyPatch):
        with pytest.raises(PanelSyntaxError, match="its letters add up to more than"):
            self._drawn("a\u00a0b", ONE_LETTER, monkeypatch)


class TestWhichFaceARefusalNames:
    def test_each_file_is_asked_for_its_own_letters(self, monkeypatch: pytest.MonkeyPatch):
        family = Typeface(regular=_face({"a": LIGHT}), italic=_face({"a": LIGHT, "b": HEAVY}))
        monkeypatch.setattr(text, "MAX_GLYPH_WORK", 100)
        script = (BALLOON, CaptionEvent(text="b"))
        with pytest.raises(PanelSyntaxError) as caught:
            draw_lettering(script, family, BOTH)
        assert caught.value.loc == ("lettering", "font", "italic")

    @pytest.mark.parametrize(
        ("script", "key"),
        [
            ((BALLOON, CaptionEvent(text="b")), "italic"),
            ((SayEvent(by="a", text="b"),), "regular"),
        ],
        ids=["in the caption", "in the balloon"],
    )
    def test_one_file_under_two_keys_is_named_by_the_one_that_set_the_letter(
        self, script: Sequence[ScriptEvent], key: str, monkeypatch: pytest.MonkeyPatch
    ):
        face = _face({"a": LIGHT, "b": HEAVY})
        monkeypatch.setattr(text, "MAX_GLYPH_WORK", 100)
        with pytest.raises(PanelSyntaxError) as caught:
            draw_lettering(script, Typeface(regular=face, italic=face), BOTH)
        assert caught.value.loc == ("lettering", "font", key)
        assert "U+0062" in str(caught.value)

    def test_a_face_the_caller_gave_is_named_by_no_key(self, monkeypatch: pytest.MonkeyPatch):
        family = Typeface(regular=_face({"a": HEAVY}))
        monkeypatch.setattr(text, "MAX_GLYPH_WORK", 100)
        with pytest.raises(MalformedAssetError, match=r"^this font is too large") as caught:
            draw_lettering((BALLOON,), family, BOTH, given=True)
        assert not isinstance(caught.value, PanelSyntaxError)


#: Twenty-one characters no shipped face has.
MISSING = "".join(chr(0x4E00 + index) for index in range(21))


class TestWhatIsSaidOfAMissingGlyph:
    def test_a_sound_effect_is_called_one(self):
        ((_, said),) = missing_glyphs((SfxEvent(text=MISSING[0]),), Typeface())
        assert "face this sound effect is lettered in" in said

    def test_twenty_characters_are_each_named(self):
        ((_, said),) = missing_glyphs((SayEvent(by="a", text=MISSING[:20]),), Typeface())
        assert said.count("(U+") == 20
        assert " more" not in said

    def test_past_twenty_the_rest_are_counted(self):
        ((_, said),) = missing_glyphs((SayEvent(by="a", text=MISSING),), Typeface())
        assert said.count("(U+") == 20
        assert " and 1 more have no glyph" in said


def _emphatic() -> PanelCore:
    said = 'cast: {a: {reference: alice}}\nscript: [{say: {by: a, text: "I _do_."}}]'
    return compile_panel(said).core


def _naming(digest: str) -> PanelCore:
    """A Core edited to name these bytes as its bold italic face."""
    core = _emphatic()
    face = core.fonts[Face.BOLD_ITALIC].model_copy(update={"sha256": digest})
    return core.model_copy(update={"fonts": {Face.BOLD_ITALIC: face}})


class TestARenderSaysWhichFaceAndWhichFile:
    """Every refusal names the face in words and its file by twelve characters of digest."""

    def test_bytes_that_are_another_file(self):
        digest = _emphatic().fonts[Face.BOLD_ITALIC].sha256
        with pytest.raises(RenderError) as caught:
            typeface_of(_emphatic(), {digest: b"another file"})
        said = str(caught.value)
        assert said.startswith("this panel's bold italic face was lettered in ")
        assert f"(sha256 {digest[:12]}), and the bytes given" in said

    @pytest.mark.parametrize(
        ("data", "why"),
        [
            (_composites(PROBED), "is too large to letter with"),
            (b"not a font", "are not a font that can be measured"),
        ],
        ids=["too large", "no font"],
    )
    def test_bytes_no_one_can_letter_with(self, data: bytes, why: str):
        digest = FontMetrics.digest(data)
        with pytest.raises(RenderError, match=why) as caught:
            typeface_of(_naming(digest), {digest: data})
        said = str(caught.value)
        assert said.startswith(f"this panel's bold italic face names sha256 {digest[:12]}, and")

    def test_the_shipped_faces_are_read_once_a_call(self, monkeypatch: pytest.MonkeyPatch):
        core, read = _emphatic(), []
        shipped = scenet.lettering.shipped_by_digest
        monkeypatch.setattr(
            scenet.lettering, "shipped_by_digest", lambda: read.append(1) or shipped()
        )
        assert len(core.fonts) > 1
        typeface_of(core)
        assert read == [1]

    def test_bytes_that_are_no_font_go_by_no_path(self):
        """A traceback shows the cause: it names the bytes `font`, never a file."""
        with pytest.raises(MalformedAssetError) as caught:
            Font.from_bytes(b"not a font")
        assert str(getattr(caught.value.__cause__, "source", None)) == "font"


class TestAFileThatCannotBeRead:
    @pytest.mark.parametrize(
        ("error", "reason"),
        [
            (PermissionError(13, "Permission denied"), "Permission denied"),
            (OSError("no number and no words"), "OSError"),
            (ValueError("embedded null byte"), "ValueError"),
        ],
        ids=["the system's words", "none of them", "not the system's"],
    )
    def test_it_says_why(
        self, error: Exception, reason: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        def fails(path: Path, limit: int) -> bytes:
            raise error

        monkeypatch.setattr(scenet.paths, "read_bounded", fails)
        with pytest.raises(PanelSyntaxError) as caught:
            read_relative("a.ttf", tmp_path, what="font", rule="font-file")
        assert str(caught.value) == f"font file 'a.ttf' cannot be read: {reason}"


class TestAProjectMarkerThatIsNotToml:
    def test_what_it_quotes_is_quoted_once(self, tmp_path: Path):
        marker = tmp_path / "scenet.toml"
        marker.write_bytes(b"[a]\n[a]\n")
        fault = marker_fault(marker)
        assert fault is not None
        assert "Cannot declare ('a',) twice" in fault.reason


@pytest.mark.parametrize("kind", [ContractError, PuppetFileError])
def test_a_fault_in_a_named_file_is_under_its_own_rule(
    kind: type[ContractError] | type[PuppetFileError],
):
    assert kind("wrong", file="a.yaml", folder=None).rule == kind.RULE


def test_what_a_field_s_validator_says_is_said_without_pydantic_s_prefix():
    data = ("meta: {title: true}\n" + KID).encode()
    with pytest.raises(PuppetFileError) as caught:
        load_puppet_file(KID_PATH, {KID_PATH: data}, loc=("cast",))
    assert str(caught.value) == (
        f"puppet file '{KID_PATH}', line 1: meta.title: "
        "'true' is a flag, not text: quote it, or leave the key out"
    )
