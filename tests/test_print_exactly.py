"""What the print PDF writes and says at its edges, to the byte (#458).

A PDF is read by number: a picture whose mask is one object out draws another picture's, and a
step taken the wrong way moves every letter after it. A page of the gallery seldom has two of
what it takes to see it.
"""

from types import SimpleNamespace
from typing import Any, cast

import pytest

import scenet
from scenet.core import CoreImage
from scenet.emit import pdf
from scenet.emit.marks import Mark, Paint, Role
from scenet.emit.pdf import Faces, _Document, _embedded, _name, _shown, _text, print_notes
from scenet.emit.pdf_images import Embedded
from scenet.errors import RenderError
from scenet.solve.text import load_metrics


def test_a_name_keeps_what_a_pdf_name_may_hold():
    """From `!` to `~`, but for what would end it; every other byte by its number."""
    assert _name("!~a") == "!~a"
    assert _name(" \x7f/#é") == "#20#7F#2F#23#C3#A9"


class TestPicturesAndTheirMasks:
    def test_each_names_its_own_mask_and_the_profile_after_them_all(self):
        """Three pictures from object 10 on: two objects, one, two, and the profile, 15."""

        def picture(mask: bool) -> Embedded:
            alpha = ("/ColorSpace /DeviceGray", b"alpha")
            return Embedded("/ColorSpace /DeviceRGB", b"rgb", alpha if mask else None)

        document = _Document(pictures={"a": picture(True), "b": picture(False), "c": picture(True)})
        numbers, objects = document._shared(10)
        assert numbers == {"a": 10, "b": 12, "c": 13}
        assert len(objects) == 6
        heads = [each.split(b"\nstream\n")[0].decode() for each in objects]
        space = "/ColorSpace [/ICCBased 15 0 R]"
        assert heads[0] == f"<< {space} /SMask 11 0 R /Length 3 >>"
        assert heads[2] == f"<< {space} /Length 3 >>"
        assert heads[3] == f"<< {space} /SMask 14 0 R /Length 3 >>"
        assert heads[1] == heads[4] == "<< /ColorSpace /DeviceGray /Length 5 >>"


def test_a_letter_with_no_glyph_moves_the_next_one_on():
    """A mark its letter has taken is not written, and its step is added to the letter's."""
    metrics = load_metrics()
    placed: Any = SimpleNamespace(metrics=metrics, letters=("A", "", "B"), steps=(12.0, 3.0, 9.0))
    lettered: set[str] = set()
    width = metrics.advance("A") * 1000
    between = f"{width - 750:.6f}".rstrip("0").rstrip(".")
    codes = [f"<{cast('int', metrics.glyph_id(each)):04X}>" for each in "AB"]
    assert _shown(placed, lettered, 20.0) == f"{codes[0]} {between} {codes[1]}"
    assert lettered == {"A", "B"}


def test_a_line_is_put_where_it_is_said_to_be_to_the_millionth():
    """Its size, its left and its baseline, none of them rounded to a unit's hundredth."""
    placed: Any = SimpleNamespace(
        metrics=load_metrics(), letters=("A",), origins=(10.123456,), steps=(12.0,)
    )
    line: Any = SimpleNamespace(runs=(placed,), font_size=20.654321, baseline=30.246813)
    faces: Faces = {}
    lines = _text(Mark("line", line, fill=Paint("#000000", Role.INK, "#000000")), line, faces)
    (matrix,) = (each for each in lines if each.endswith(" Tm"))
    assert matrix == "20.654321 0 0 -20.654321 10.123456 30.246813 Tm"
    assert [letters for _, letters in faces.values()] == [{"A"}]


def test_a_step_is_less_the_width_written_in_the_file(
    monkeypatch: pytest.MonkeyPatch,
):
    """The width a reader adds is the one written in the file, to as many places."""

    def third(*_: object) -> float:
        return 1000 / 3

    monkeypatch.setattr(pdf, "advance_width", third)
    placed: Any = SimpleNamespace(metrics=load_metrics(), letters=("A", "B"), steps=(5.0, 5.0))
    assert _shown(placed, set(), 20.0).split()[1] == "83.333333"


class TestWhatIsSaid:
    def test_names_the_panel_a_colour_is_in(self):
        core = scenet.compile_panel('script: [{caption: {text: "Later."}}]').core
        (caption,) = core.captions
        odd = core.model_copy(
            update={"captions": [caption.model_copy(update={"colour": "#123456"})]}
        )
        (note,) = print_notes({"the attic": odd})
        assert note == (
            "the colour #123456 in panel 'the attic' is none of the palette's; "
            "print draws it in its grey"
        )

    def test_names_a_picture_by_twelve_digits(self):
        image = CoreImage.model_construct(href="art/a.png", sha256="0123456789abcdef" * 4)
        with pytest.raises(RenderError) as refused:
            _embedded(image, {})
        assert "'art/a.png' (sha256 0123456789ab...), and those bytes" in str(refused.value)
