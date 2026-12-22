"""The small decisions of `safe_yaml.py` that the gallery of messages does not reach (#579).

What an error is made of when nothing but a mark is known of it, which digits a number
spelt in YAML 1.1 reads as, how a document is written back. Each states one behaviour.
"""

import re
from types import SimpleNamespace
from typing import cast

import pytest
import yaml
from yaml.parser import ParserError
from yaml.scanner import ScannerError

from scenet.safe_yaml import (
    NestingError,
    ProfileError,
    _as_decimal,
    _at,
    _character,
    _continues,
    _document,
    _not_the_parsers,
    _open_bracket,
    _previous,
    _rest,
    _written_out,
    describe,
    dump,
    echo,
    load,
    mistyped,
)


class TestAProfileErrorKeepsItsMark:
    def test_the_mark_is_the_start_of_the_span(self) -> None:
        mark = yaml.Mark("n", 5, 2, 3, "abcdef", 5)
        end = yaml.Mark("n", 8, 2, 6, "abcdef", 8)
        error = ProfileError("duplicate-key", "said", mark, end)
        assert error.problem_mark is mark
        assert error.problem == "said"
        assert (error.line, error.column, error.end_line, error.end_column) == (3, 4, 3, 7)

    def test_a_repeated_key_is_marked_at_its_second_write(self) -> None:
        with pytest.raises(ProfileError) as caught:
            load("a: 1\na: 2\n")
        assert caught.value.problem_mark is not None
        assert caught.value.problem_mark.line == 1


class TestNestingIsSaidInWords:
    def test_it_says_the_document_is_too_deep(self) -> None:
        assert str(NestingError()) == "the document is nested too deeply to read"
        assert describe(NestingError()) == "the document is nested too deeply to read"


class TestWhatANumberSpeltInYaml11Reads:
    @pytest.mark.parametrize(
        ("written", "decimal"),
        [
            ("0x1_0", "16"),
            ("-0b1_01", "-5"),
            ("0o1_7", "15"),
            ("1_0.5_0", "10.50"),
            ("1_000", "1000"),
            ("-007.5", "-7.5"),
            ("00", "0"),
            ("0_1", "1"),
            (".5", "0.5"),
        ],
    )
    def test_the_decimal_it_is_written_as(self, written: str, decimal: str) -> None:
        assert _as_decimal(written)[0] == decimal

    @pytest.mark.parametrize(
        ("written", "octal"),
        [("0755", 493), ("010", 8), ("01234567", 342391), ("0_17", 15)],
    )
    def test_a_leading_zero_was_octal(self, written: str, octal: int) -> None:
        assert _as_decimal(written)[1] == octal

    @pytest.mark.parametrize("written", ["08", "019", "0", "00", "1.5", "0.5", "0x1f", "7"])
    def test_a_number_that_was_not_octal_says_nothing_of_octal(self, written: str) -> None:
        assert _as_decimal(written)[1] is None

    def test_the_message_says_what_it_was_read_as(self) -> None:
        said = mistyped("01234567", "number")
        assert said is not None
        assert said.endswith("write 1234567 (YAML 1.1 read it as the octal 342391)")


class TestAnErrorThatIsNoParsers:
    def test_a_message_with_no_problem_is_the_error_as_text(self) -> None:
        class Empty(yaml.YAMLError):
            problem = ""

        assert _not_the_parsers(Empty("said whole")) == "said whole"

    def test_a_problem_that_is_not_text_is_not_returned(self) -> None:
        class Odd(yaml.YAMLError):
            problem = 5

        assert _not_the_parsers(Odd("said whole")) == "said whole"

    def test_a_problem_that_is_text_is_the_message(self) -> None:
        class Plain(yaml.YAMLError):
            problem = "Expecting value"

        assert _not_the_parsers(Plain("Expecting value: line 1 column 1 (char 0)")) == (
            "Expecting value"
        )


class TestAParserErrorThatSaysLittle:
    @pytest.mark.parametrize("kind", [ParserError, ScannerError])
    def test_one_with_none_of_its_parts_is_still_said(self, kind: type[yaml.YAMLError]) -> None:
        error = kind()
        for part in ("context", "problem", "problem_mark", "context_mark"):
            delattr(error, part)
        said = describe(error)
        assert "not valid YAML" in said

    def test_one_with_no_mark_is_said_without_reading_the_text(self) -> None:
        error = ParserError("while parsing", None, "expected <block end>, but found '-'", None)
        assert "not valid YAML" in describe(error) or "list item" in describe(error)


class TestADocumentIsWrittenBackInItsOrder:
    def test_keys_stay_where_they_were_written(self) -> None:
        text = "zebra: 1\nalpha: 2\nmiddle: 3\n"
        assert dump(load(text)) == text

    def test_a_decimal_is_written_as_it_was(self) -> None:
        assert dump(load("x: 1.50\ny: 007\n")) == "x: 1.50\ny: 007\n"

    def test_a_float_keeps_its_tag(self) -> None:
        assert dump({"x": load("1.50")}) == "x: 1.50\n"
        assert dump({"x": load("15")}) == "x: 15\n"


def _mark(text: str, at: int | None = None, *, pointer: int = 7) -> yaml.Mark:
    """A mark in `text` at `at`, where the parser marks it: `at` counted in lines and columns."""
    index = len(text) if at is None else at
    before = text[:index]
    line = len(_LINE_END.findall(before))
    ends = [match.end() for match in _LINE_END.finditer(before)]
    column = index - (ends[-1] if ends else 0)
    return yaml.Mark("n", index, line, column, text + "\0", pointer)


_LINE_END = re.compile("\r\n|[\r\n\x85\u2028\u2029]")


class TestTheBracketStillOpen:
    @pytest.mark.parametrize(
        ("text", "index"),
        [
            ("[", 0),
            ("a: [1, 2", 3),
            ("{a: [1", 4),
            ("- [x", 2),
            ("? [x", 2),
            ("[[x", 1),
            ("{[x", 1),
            ("[1, [x", 4),
            ("[[1], 2", 0),
            ("{a: {b: 1}, c: ", 0),
        ],
    )
    def test_a_bracket_where_a_collection_may_start(self, text: str, index: int) -> None:
        found = _open_bracket(_mark(text))
        assert found is not None
        assert (found[0], found[1].index) == (text[index], index)

    @pytest.mark.parametrize("text", ["a [b", "x\t[y", "a#[b", "a: b [c"])
    def test_a_bracket_inside_text_is_none(self, text: str) -> None:
        assert _open_bracket(_mark(text)) is None

    @pytest.mark.parametrize(
        ("text", "index"),
        [
            ('["x, [y"', 0),
            ('{"x, [y"', 0),
            ('[1,"x, [y"', 0),
            ('["a\\"b, [c"', 0),
            ("['it''s, [x'", 0),
            ("['a\\', [b", 7),
            ('["a"\', [b', 7),
            ("[1, # x, [y\n2", 0),
            ("[1, # c", 0),
            ("[a#, [b", 5),
            ("[a, 'b', [c", 9),
        ],
    )
    def test_quotes_and_comments_hold_no_bracket(self, text: str, index: int) -> None:
        found = _open_bracket(_mark(text))
        assert found is not None
        assert found[1].index == index

    @pytest.mark.parametrize(
        "text",
        ['"x, [y"', 'a: "x, [y"', 'a:\t"x, [y"', "# x, [y", "a: # x, [y", "a:\t# x, [y", "[1]"],
    )
    def test_a_quote_or_comment_that_hides_the_only_bracket_leaves_none(self, text: str) -> None:
        assert _open_bracket(_mark(text)) is None

    def test_the_mark_it_gives_is_the_brackets_with_the_rest_of_the_documents(self) -> None:
        mark = _mark("a: b\r\nc: [", pointer=42)
        found = _open_bracket(mark)
        assert found is not None
        opened = found[1]
        assert (opened.name, opened.index, opened.line, opened.column) == ("n", 9, 1, 3)
        assert (opened.buffer, opened.pointer) == (mark.buffer, 42)

    def test_a_bracket_on_the_second_line_is_on_it(self) -> None:
        found = _open_bracket(_mark("\n["))
        assert found is not None
        assert (found[1].line, found[1].column) == (1, 0)

    def test_only_the_text_before_the_mark_is_read(self) -> None:
        assert _open_bracket(_mark("[x] [", 3)) is None
        found = _open_bracket(_mark("a: [1, 2", 4))
        assert found is not None
        assert found[1].index == 3

    def test_a_mark_that_holds_no_text_finds_nothing(self) -> None:
        assert _open_bracket(None) is None
        assert _open_bracket(yaml.Mark("n", 0, 0, 0, None, 0)) is None


def _after_a(char: str) -> bool:
    """Whether `char`, written after a plain letter, belongs to the character before it."""
    return _continues("a" + char, 1)


class TestWhatBelongsToTheCharacterBefore:
    @pytest.mark.parametrize(
        "char",
        [
            "\u0301",  # a combining accent
            "\u20dd",  # an enclosing mark, which has no combining class
            "\u0903",  # a spacing mark
            "\u0e31",  # a nonspacing mark with no combining class
            "\u200d",
            "\u200c",
            "\U0001f3fb",
            "\U0001f3ff",
            "\U000e0020",
            "\U000e007f",
            "\u1160",
            "\u11ff",
        ],
    )
    def test_a_mark_a_joiner_a_modifier_a_tag_or_a_jamo_does(self, char: str) -> None:
        assert _after_a(char)

    @pytest.mark.parametrize(
        "char",
        ["b", " ", "\U0001f3fa", "\U0001f400", "\U000e001f", "\U000e0080", "\u115f", "\u1200"],
    )
    def test_the_characters_next_to_those_ranges_do_not(self, char: str) -> None:
        assert not _after_a(char)

    def test_what_follows_a_joiner_is_joined_to_it(self) -> None:
        assert _continues("a\u200db", 2)
        assert not _continues("ab", 1)

    def test_a_flag_is_two_regional_indicators(self) -> None:
        first, second = "\U0001f1e6", "\U0001f1ff"
        assert not _continues(first, 0)
        assert not _continues("a" + first, 1)
        assert _continues(first + second, 1)
        assert _continues(second + first, 1)
        assert not _continues(first + second + first, 2)
        assert _continues(first + second + first + second, 3)

    def test_the_edges_of_the_regional_indicators_are_the_edges(self) -> None:
        first, last, past = "\U0001f1e6", "\U0001f1ff", "\U0001f200"
        before = "\U0001f1e5"
        assert not _continues(past + first, 1)
        assert not _continues(first + past, 1)
        assert not _continues(before + first, 1)
        assert not _continues(first + before, 1)
        assert _continues(last + first, 1)
        assert _continues(first + last, 1)

    def test_one_alone_in_the_text_does_not_look_past_the_start(self) -> None:
        assert not _continues("\U0001f1e6", 0)
        assert _continues("\U0001f1e6\U0001f1e7", 1)


class TestWhereTheTextAroundAMarkIs:
    def test_the_document_has_no_sentinel(self) -> None:
        assert _document(_mark("ab")) == "ab"
        assert _document(yaml.Mark("n", 0, 0, 0, "ab\0\0", 0)) == "ab"

    def test_no_document_where_the_mark_holds_none(self) -> None:
        assert _document(None) is None
        assert _document(yaml.Mark("n", 0, 0, 0, None, 0)) is None
        assert _document(cast("yaml.Mark", SimpleNamespace())) is None

    def test_the_last_character_before_the_mark_that_is_no_space(self) -> None:
        assert _previous(_mark("a: 'x'  ", 8)) == "'"
        assert _previous(_mark("a\nb: ]", 6)) == "]"
        assert _previous(_mark("a: b", 0)) == ""

    def test_nothing_before_a_mark_on_a_line_the_text_does_not_have(self) -> None:
        assert _previous(yaml.Mark("n", 3, 2, 0, "a\nb\0", 3)) == ""
        assert _previous(None) == ""
        assert _previous(yaml.Mark("n", 0, 0, 0, None, 0)) == ""

    def test_the_rest_of_the_line_from_the_mark(self) -> None:
        assert _rest(_mark("a: 'x' y\nz", 6)) == " y"
        assert _rest(_mark("a\nb", 2)) == "b"

    def test_nothing_of_a_line_the_text_does_not_have(self) -> None:
        assert _rest(yaml.Mark("n", 3, 2, 0, "a\nb\0", 3)) == ""
        assert _rest(None) == ""
        assert _rest(yaml.Mark("n", 0, 0, 0, None, 0)) == ""

    def test_a_place_is_one_based(self) -> None:
        assert _at(yaml.Mark("n", 0, 1, 2, "", 0)) == " at line 2, column 3"
        assert _at(None) == ""

    def test_the_quote_a_mark_points_at(self) -> None:
        assert _character(_mark("a: 'x'", 3)) == "'"
        assert _character(_mark('a: "x"', 3)) == '"'
        assert _character(_mark("a: x", 3)) == ""
        assert _character(None) == ""
        assert _character(yaml.Mark("n", 0, 0, 0, None, 0)) == ""


class TestWhatIsWrittenOut:
    @pytest.mark.parametrize(
        ("char", "written"),
        [("\u2028", "\\u2028"), ("\u2029", "\\u2029"), ("\n", "\\n"), ("\x1b", "\\x1b")],
    )
    def test_a_line_end_or_a_control_is_escaped(self, char: str, written: str) -> None:
        assert _written_out(char) == written

    def test_a_character_that_is_safe_is_kept(self) -> None:
        assert _written_out("a") == "a"
        assert _written_out("\u00e9") == "\u00e9"

    def test_a_run_of_marks_is_cut_where_it_is(self) -> None:
        assert echo("\u0301" * 100) == "\u0301" * 80 + "..."


class TestATabIsRefusedWhereItIs:
    @pytest.mark.parametrize(
        ("text", "span", "said"),
        [
            (
                "a: 1\nb:\t\tc\n",
                (2, 3, 2, 5),
                "line 2 has a tab at column 3, and outside quotes YAML separates with spaces "
                "only: replace the tab with spaces",
            ),
            (
                "a:\n\t\tb: 1\n",
                (2, 1, 2, 3),
                "line 2 is indented with a tab, and YAML indents with spaces only: replace the "
                "tab with spaces",
            ),
            (
                "a:\n  \tb: 1\n",
                (2, 3, 2, 4),
                "line 2 is indented with a tab, and YAML indents with spaces only: replace the "
                "tab with spaces",
            ),
        ],
    )
    def test_the_line_the_column_and_the_whole_run_of_tabs(
        self, text: str, span: tuple[int, int, int, int], said: str
    ) -> None:
        with pytest.raises(ProfileError) as caught:
            load(text)
        error = caught.value
        assert (error.line, error.column, error.end_line, error.end_column) == span
        assert error.summary == said
        assert error.rule == "syntax"


class TestWhatTheProfileRefusesSaysSoWhole:
    def test_a_tag_with_no_handle_is_named_by_what_follows_the_bang(self) -> None:
        with pytest.raises(ProfileError) as caught:
            load("a: !<x> b\n")
        assert caught.value.summary.startswith("'x' is a YAML tag, and ")

    def test_a_tag_with_a_handle_is_named_with_it(self) -> None:
        with pytest.raises(ProfileError) as caught:
            load("a: !!str b\n")
        assert caught.value.summary.startswith("'!!str' is a YAML tag, and ")

    @pytest.mark.parametrize("text", ["? [a, b]\n: 1\n", "? {a: b}\n: 1\n"])
    def test_a_key_that_is_a_collection_is_not_a_name(self, text: str) -> None:
        with pytest.raises(ProfileError) as caught:
            load(text)
        assert caught.value.summary == (
            "a key is a name, and this one is a list or a mapping: write a name, quoted if need be"
        )
