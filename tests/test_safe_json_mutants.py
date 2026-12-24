"""The JSON reader's place-keeping, and that it reads each member once (#579).

A mark counts line breaks from where the last one was, so what a mark says depends on where
the one before it was put: between the two characters of a CRLF, say.
"""

import pytest

from scenet.safe_json import _Reader, compose  # pyright: ignore[reportPrivateUsage]


@pytest.mark.usefixtures("reader_that_ends")
@pytest.mark.parametrize("text", ["[1,2]", '{"a":1,"b":2}'], ids=["a-list", "an-object"])
def test_each_member_after_a_comma_is_read_once(text: str) -> None:
    assert len(compose(text).value) == 2


def _marks(text: str, *places: int) -> list[tuple[int, int]]:
    """The line and column of each place, marked one after the other by one reader."""
    reader = _Reader(text)
    marks = [reader.mark(place) for place in places]
    return [(mark.line, mark.column) for mark in marks]


class TestAMarkBetweenTheTwoCharactersOfACrlf:
    """The CR ends the line; the LF after it is not a second end."""

    def test_the_lf_is_not_counted_again(self) -> None:
        assert _marks("a\r\nb", 2, 3) == [(1, 0), (1, 0)]

    def test_nor_when_the_cr_opens_the_text(self) -> None:
        assert _marks("\r\nb", 1, 2) == [(1, 0), (1, 0)]

    def test_a_first_lf_is_counted_whatever_the_text_ends_with(self) -> None:
        assert _marks("\na\r", 0, 1) == [(0, 0), (1, 0)]

    def test_only_an_lf_where_the_last_mark_was_is_passed_over(self) -> None:
        assert _marks("\na\rbc", 3, 4) == [(2, 0), (2, 1)]
