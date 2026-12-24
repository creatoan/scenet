"""A syntax error in JSON is placed by one rule for line ends, whatever the file uses.

JSON ends a line with LF, CRLF or CR -- what an editor counts. NEL, LS and PS are characters
inside a string, not line ends, and the region of an error must never point past the last line.
"""

import pytest

from scenet.frontends.positions import Region, syntax_error_region
from scenet.safe_json import JsonSyntaxError, load

# The quickest tests of the reader: a mutant that goes back fails here (tests/conftest.py).
pytestmark = pytest.mark.usefixtures("reader_that_ends")

_ENDS = {"lf": "\n", "crlf": "\r\n", "cr": "\r"}
_RAW = {"nel": "\x85", "ls": "\u2028", "ps": "\u2029"}

_BROKEN = [
    '{"a": "x{raw}y",{nl}',
    '{"a": "x{raw}y",{nl}"b": [1,{nl}',
    '{"a":{nl}1,{nl}"b" 2{nl}}{nl}',
    '{{nl}"a": "{raw}",{nl}"b": tru{nl}}',
    '{"a": [{nl}1,{nl}2{nl}',
]


def _region(text: str) -> Region:
    with pytest.raises(JsonSyntaxError) as raised:
        load(text)
    return syntax_error_region(raised.value)


def _render(template: str, nl: str, raw: str = "x") -> str:
    return template.replace("{nl}", nl).replace("{raw}", raw)


def _json_lines(text: str) -> list[str]:
    return text.replace("\r\n", "\n").replace("\r", "\n").split("\n")


@pytest.mark.parametrize("raw", ["nel", "ls", "ps"])
def test_a_raw_line_separator_in_a_string_is_a_character(raw: str) -> None:
    text = _render('{"a": "x{raw}y",{nl}', "\n", _RAW[raw])
    region = _region(text)
    assert region.start.line == 1
    assert region.start.column == len('{"a": "x?y",') + 1


@pytest.mark.parametrize("nl", ["lf", "crlf", "cr"])
def test_every_line_end_gives_the_same_region(nl: str) -> None:
    for template in _BROKEN:
        for raw in _RAW.values():
            assert _region(_render(template, _ENDS[nl], raw)) == _region(
                _render(template, "\n", raw)
            )


def test_a_cr_only_file_is_on_several_lines() -> None:
    assert _region('{"a":\r1,\r').start.line == 2


@pytest.mark.parametrize("nl", ["lf", "crlf", "cr"])
@pytest.mark.parametrize("raw", ["nel", "ls", "ps"])
@pytest.mark.parametrize("template", _BROKEN)
def test_the_region_never_points_past_the_last_line(template: str, raw: str, nl: str) -> None:
    text = _render(template, _ENDS[nl], _RAW[raw])
    lines = _json_lines(text)
    start = _region(text).start
    assert 1 <= start.line <= len(lines)
    assert 1 <= start.column <= len(lines[start.line - 1]) + 1
