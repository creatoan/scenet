"""Behaviour in the corners of the `paths` mutation leg that no test noticed changing (#579)."""

import io
from pathlib import Path
from typing import ClassVar

import pytest

from scenet.errors import MalformedAssetError
from scenet.ir import Face
from scenet.lettering import Font, _lacking, measured
from scenet.paths import NamedFileError, _read_up_to
from scenet.solve.text import CLOSING_QUOTE, OPENING_QUOTE

NEUE = Path(__file__).parent.parent / "examples" / "gallery" / "fonts" / "ComicNeue-Regular.ttf"


class _Spy(io.BytesIO):
    """A file that remembers how much each read asked for."""

    def __init__(self, data: bytes) -> None:
        super().__init__(data)
        self.asked: list[int] = []

    def read(self, size: int | None = -1) -> bytes:
        self.asked.append(-1 if size is None else size)
        return super().read(size)


class TestReadUpTo:
    def test_a_file_of_the_size_it_said_is_read_in_one_ask_of_one_byte_more(self):
        file = _Spy(bytes(10))
        assert _read_up_to(file, 100, 10) == bytes(10)
        assert file.asked == [11]

    def test_a_file_that_grew_is_read_on_by_chunks_and_never_asked_for_nothing(self):
        file = _Spy(bytes(20))
        assert _read_up_to(file, 12, 5) == bytes(12)
        assert file.asked == [6, 6]

    def test_a_file_one_byte_over_what_it_said_is_read_on(self):
        file = _Spy(bytes(6))
        assert _read_up_to(file, 100, 5) == bytes(6)
        assert file.asked == [6, 94]


class _KindError(NamedFileError):
    KIND: ClassVar[str] = "thing"
    RULE: ClassVar[str] = "thing-rule"


def test_a_named_file_fault_is_reported_under_the_rule_of_its_kind():
    error = _KindError("wrong", file="a.txt")
    assert error.rule == "thing-rule"
    assert str(error).startswith("thing 'a.txt': wrong")


class TestFontFromBytes:
    def test_the_same_bytes_are_parsed_once(self):
        data = NEUE.read_bytes()
        assert measured(Font.from_bytes(data)) is measured(Font.from_bytes(data))

    def test_bytes_handed_over_are_named_by_their_face_not_a_path(self):
        # Trailing bytes give it a digest no other test has parsed under a document's path.
        metrics = measured(Font.from_bytes(NEUE.read_bytes() + b"\0paths-mutants"))
        assert metrics.path == Path(f"{metrics.family} {metrics.style}")

    def test_bytes_that_are_no_font_are_said_so_in_full(self):
        with pytest.raises(MalformedAssetError) as raised:
            Font.from_bytes(b"not a font")
        assert raised.value.rule == "font-file"
        assert "these bytes are not a font that can be measured: a TrueType or OpenType " in str(
            raised.value
        )
        assert "file with a Unicode character map is needed" in str(raised.value)

    def test_a_font_built_by_hand_cannot_be_measured_and_says_why(self):
        by_hand = Font(family="X", style="Y", sha256="0" * 64)
        with pytest.raises(MalformedAssetError) as raised:
            measured(by_hand)
        assert raised.value.rule == "font-file"
        assert str(raised.value).endswith(
            "this Font was built field by field, and has no font file behind it to measure "
            "with: read one from the file's bytes, with Font.from_bytes"
        )


@pytest.fixture(scope="module")
def metrics():
    return measured(Font.from_bytes(NEUE.read_bytes()))


class TestLacking:
    NOTE = ", a quotation mark Scenet adds to a spoken caption"

    def test_a_quote_scenet_added_is_named_as_such(self, metrics):
        said = _lacking([OPENING_QUOTE], metrics, Face.REGULAR, "caption", "hello")
        assert f"{OPENING_QUOTE!r} (U+201C){self.NOTE} has no glyph" in said

    def test_a_quote_the_author_wrote_is_not(self, metrics):
        said = _lacking([OPENING_QUOTE], metrics, Face.REGULAR, "caption", f"{OPENING_QUOTE}hi")
        assert self.NOTE not in said

    def test_a_quote_is_not_noted_when_there_is_no_spoken_caption(self, metrics):
        assert self.NOTE not in _lacking([OPENING_QUOTE], metrics, Face.REGULAR, "balloon", None)

    def test_a_letter_is_never_noted_as_a_quote(self, metrics):
        # Not a quote, and not in `quoted` either: only a quote that Scenet added is noted.
        assert self.NOTE not in _lacking(["\u00e9"], metrics, Face.REGULAR, "caption", "hello")
        assert self.NOTE not in _lacking(["\u00e9"], metrics, Face.REGULAR, "caption", "")

    def test_an_empty_quoted_text_still_names_the_quote_scenet_added(self, metrics):
        said = _lacking([CLOSING_QUOTE], metrics, Face.REGULAR, "caption", "")
        assert self.NOTE in said
