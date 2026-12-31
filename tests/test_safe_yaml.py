"""Reading YAML without losing a repeated key (#83).

PyYAML keeps the last of two equal keys in a mapping and drops the first without a
word, although the YAML specification makes a repeated key an error. Upstream has long
been asked not to (yaml/pyyaml#41, still open). For a language that rejects every unknown key,
silently losing a known one -- a whole panel, a cast member -- is the worst failure.
"""

import re
from collections.abc import Callable
from pathlib import Path

import pytest
import yaml

import scenet
from scenet.assets.contract import load_puppet
from scenet.errors import AssetError, PanelSyntaxError, ScriptSyntaxError
from scenet.frontends.positions import Position, Region
from scenet.safe_yaml import (
    _ECHO_LIMIT,
    DuplicateKeyError,
    ProfileError,
    describe,
    echo,
    load,
)
from tests.linear_time import assert_equal_work

ROOT = Path(__file__).resolve().parents[1]


class TestRepeatedKeys:
    def test_a_repeated_top_level_key_is_refused(self):
        with pytest.raises(DuplicateKeyError) as caught:
            load("camera: {shot: close_up}\ncamera: {shot: long_shot}\n")
        assert caught.value.key == "camera"
        assert (caught.value.first_line, caught.value.line) == (1, 2)

    def test_a_repeated_cast_member_is_refused(self):
        """The case that lost a character: both compiled, one survived."""
        with pytest.raises(DuplicateKeyError) as caught:
            load("cast:\n  alice: {reference: alice}\n  alice: {reference: bob}\n")
        assert caught.value.key == "alice"
        assert (caught.value.first_line, caught.value.line) == (2, 3)

    def test_a_repeated_panel_is_refused(self):
        with pytest.raises(DuplicateKeyError) as caught:
            load("panels:\n  one: {}\n  two: {}\n  one: {}\n")
        assert (caught.value.key, caught.value.line) == ("one", 4)

    def test_a_repeat_inside_a_flow_mapping_is_refused(self):
        with pytest.raises(DuplicateKeyError) as caught:
            load("setting: {place: docks, place: street}\n")
        assert caught.value.key == "place"

    def test_a_key_quoted_and_unquoted_is_a_repeat(self):
        """Keys are compared as the text they are: `no` and `'no'` are one key."""
        with pytest.raises(DuplicateKeyError) as caught:
            load("cast: {no: {}, 'no': {}}\n")
        assert caught.value.key == "no"

    def test_it_spans_the_second_key(self):
        with pytest.raises(DuplicateKeyError) as caught:
            load("cast:\n  alice: {}\n  alice: {}\n")
        error = caught.value
        assert (error.line, error.column, error.end_line, error.end_column) == (3, 3, 3, 8)
        assert error.rule == "duplicate-key"

    def test_the_message_says_where_both_are(self):
        with pytest.raises(DuplicateKeyError, match="line 2") as caught:
            load("cast:\n  alice: {}\n  alice: {}\n")
        assert "alice" in str(caught.value)

    def test_it_is_still_a_yaml_error(self):
        """Every caller already handles `yaml.YAMLError`; a repeated key is one."""
        with pytest.raises(yaml.YAMLError):
            load("a: 1\na: 2\n")


class TestPuppetFiles:
    def test_a_repeated_pose_is_refused_with_the_file_named(self, tmp_path: Path):
        """A puppet is YAML too, and a second `pointing:` silently replaced the first."""
        text = (ROOT / "src/scenet/assets/library/alice.puppet.yaml").read_text(encoding="utf-8")
        doubled = text.replace("poses:\n", "poses:\n  pointing: {}\n", 1)
        assert doubled != text
        path = tmp_path / "alice.puppet.yaml"
        path.write_text(doubled, encoding="utf-8")

        with pytest.raises(AssetError, match="pointing") as caught:
            load_puppet(path)
        assert "alice.puppet.yaml" in str(caught.value)


class TestWhatIsStillAllowed:
    def test_the_same_key_in_different_mappings(self):
        source = "cast:\n  alice: {reference: alice}\nstaging: []\nscript: [{say: {by: alice}}]\n"
        assert load(source) == yaml.safe_load(source)

    def test_an_empty_document(self):
        assert load("") is None

    @pytest.mark.parametrize(
        "path",
        sorted(
            [
                *ROOT.glob("examples/*.yaml"),
                *ROOT.glob("examples/gallery/*.yaml"),
                *ROOT.glob("examples/gallery/puppets/*.yaml"),
                *ROOT.glob("src/scenet/assets/library/*.yaml"),
            ]
        ),
        ids=lambda path: path.name,
    )
    def test_every_shipped_document_loads_exactly_as_before(self, path: Path):
        text = path.read_text(encoding="utf-8")
        assert load(text) == yaml.safe_load(text)

    def test_it_is_safe(self):
        """No tag constructs an arbitrary Python object: every tag is refused (#352)."""
        with pytest.raises(yaml.YAMLError):
            load("!!python/object/apply:os.system ['echo hi']\n")


class TestNestingTooDeep:
    """Python's recursion limit is not a YAML error, so a deeply nested document escaped
    every handler that catches one: `scenet check`, `build` and the comic-script front
    matter all ended in a `RecursionError` traceback. Found while planning #92."""

    DEEP_SEQUENCE = "a: " + "[" * 5000 + "]" * 5000 + "\n"
    DEEP_MAPPING = "".join("  " * level + f"k{level}:\n" for level in range(3000))

    @pytest.mark.parametrize("text", [DEEP_SEQUENCE, DEEP_MAPPING], ids=["flow", "block"])
    def test_it_is_a_yaml_error(self, text: str):
        with pytest.raises(yaml.YAMLError, match="nested too deeply"):
            load(text)

    def test_ordinary_nesting_is_untouched(self):
        expected: list[object] = []
        for _ in range(49):
            expected = [expected]
        assert load("a: " + "[" * 50 + "]" * 50) == {"a": expected}


#: What a YAML syntax error must never say: the parser's own words, a Python repr (#368).
_PARSER_WORDS = (
    "<unicode string>",
    "while parsing",
    "while scanning",
    "Extra inputs",
    "expected <",
    "but found",
    "but got",
    "mapping values are not allowed",
    "'<",
    "ScannerError",
    "ParserError",
)

_HEAD = "panel: {size: [420, 560]}\ncast:\n  alice: {reference: alice}\n"

#: name -> (text, what the message must say, case-folded)
_BROKEN: dict[str, tuple[str, tuple[str, ...]]] = {
    "colon-in-block-text": (
        _HEAD + "script:\n  - say:\n      by: alice\n      text: Wait: what?\n",
        ('text: "wait: what?"', "quote"),
    ),
    "colon-in-flow-text": (
        _HEAD + "script:\n  - say: {by: alice, text: Wait: what?}\n",
        ('text: "wait: what?"', "quote"),
    ),
    "unclosed-brace": (
        _HEAD + "script:\n  - say: {by: alice, text: Hi\n",
        ("{", "line 5", "never closed", "}"),
    ),
    "unclosed-bracket": (
        "panel: {size: [420, 560]}\nstaging: [alice left_of bob\n",
        ("[", "line 2", "never closed", "]"),
    ),
    "unclosed-quote": (
        _HEAD + 'script:\n  - say: {by: alice, text: "Hi}\n',
        ("quote", "line 5", "never closed"),
    ),
    "bad-indentation": (
        "cast:\n  a: {x: 1}\n   b: {x: 2}\n",
        ("indent it 2 spaces",),
    ),
    "alias": (_HEAD + "script:\n  - say: {by: alice, text: *told* you}\n", ("quote",)),
    "stray-character": ("panel: {size: [1, 1]}\ncast: @alice\n", ("@", "quote")),
    "a-tab": ("panel:\n\tsize: [1, 1]\n", ("tab", "spaces")),
}


_QUOTE = "closing quote"
_GENERIC = "not valid YAML"
_CLOSED_EARLY = ("matches none of the", "list item", "never opened", "Separate items")
_NOT_A_QUOTE = ("closing quote",)

#: text -> what its message must say, and must not say. Each branch of the mapping has its own
#: rows, and so do the inputs next to it that look alike but are another mistake (#368).
_COMPLAINTS: list[tuple[str, tuple[str, ...], tuple[str, ...]]] = [
    # A quote that closed early: the character before the stray text is a quote.
    ("text: 'It's fine'\n", (_QUOTE, "''"), _CLOSED_EARLY),
    ('text: "He said "no" twice"\n', (_QUOTE,), _CLOSED_EARLY),
    ("script:\n  - say: {by: alice, text: 'It's fine'}\n", (_QUOTE, "''"), _CLOSED_EARLY),
    ('script:\n  - say: {by: alice, text: "He said "no" twice"}\n', (_QUOTE,), _CLOSED_EARLY),
    ("a: 'x' y\n", (_QUOTE,), _CLOSED_EARLY),
    ('a: "x" y\n', (_QUOTE,), _CLOSED_EARLY),
    ("a: 'x' 'y'\n", (_QUOTE,), _CLOSED_EARLY),
    ("a: 'x'y\n", (_QUOTE,), _CLOSED_EARLY),
    ("a: 'it''s' x\n", (_QUOTE,), _CLOSED_EARLY),
    ("a: [a, 'b' c]\n", (_QUOTE,), _CLOSED_EARLY),
    ('a: [a, "b" c]\n', (_QUOTE,), _CLOSED_EARLY),
    ("a: {b: 'c' d}\n", (_QUOTE,), _CLOSED_EARLY),
    # Text after a finished bracket: no quote is anywhere, so no quote is blamed.
    ("staging: [a, b] extra\n", ("more text follows the `]`",), _NOT_A_QUOTE),
    ("a: [b c] d\n", ("more text follows the `]`",), _NOT_A_QUOTE),
    ("a: {b: 1} c\n", ("more text follows the `}`",), _NOT_A_QUOTE),
    ("a: {b: 1} c: 2\n", ("more text follows the `}`",), _NOT_A_QUOTE),
    ("a: [[1] 2]\n", ("more text follows the `]`",), _NOT_A_QUOTE),
    ("a: [{b: 1} 2]\n", ("more text follows the `}`",), _NOT_A_QUOTE),
    ("a: {b: [1] d}\n", ("more text follows the `]`",), _NOT_A_QUOTE),
    # Text after something that is not a quote or a bracket: the generic sentence.
    ("a: 1\n|\n", (_GENERIC,), (*_NOT_A_QUOTE, "more text follows")),
    # A closer with nothing open.
    ("a: [1]]\n", ("never opened",), ("list items", "`key: value`")),
    ("staging: [a, b, ]]\n", ("never opened",), ("list items", "`key: value`")),
    ("text: x\n]\n", ("never opened",), ("list items", "`key: value`")),
    ("a: {}}\n", ("`}`", "never opened"), ("list items",)),
    ("a: }\n", ("`}`", "never opened"), ("list items",)),
    ("text: ]\n", ("`]`", "never opened"), ("never closed",)),
    # Two kinds of block at one line-up.
    ("- a\n- b\nc: d\n", ("`key: value` line follows",), ("never opened", "closing quote")),
    ("script:\n  - a\n  b: 1\n", ("`key: value` line follows",), ("never opened",)),
    ("a:\n  - b\n  c: d\n", ("`key: value` line follows",), ("never opened",)),
    ("a: b\n- c\n", ("`- ` list item follows",), ("never opened",)),
    ("a: 1\n- b\n", ("`- ` list item follows",), ("never opened",)),
    ("- a: 1\n  - b\n", ("`- ` list item follows",), ("never opened",)),
    ("a: b\n: c\n", (_GENERIC,), ("list item", "never opened")),
    # The wrong closer for the bracket that is open.
    ("a: [1, 2}\n", ("`}`", "`[`", "line 1, column 4", "`]`"), ("never opened",)),
    ("a: {b: [1}\n", ("`}`", "`[`", "line 1, column 8"), ("never opened",)),
    ("a: {b: [1, 2}}\n", ("`}`", "`[`", "line 1, column 8"), ("never opened",)),
    ("a: [b, }\n", ("`}`", "`[`", "`]`", "line 1, column 4"), ("never opened",)),
    ("a: {b: ]}\n", ("`]`", "`{`", "`}`", "line 1, column 4"), ("never opened",)),
    ("a: {b: [c, d}]\n", ("`}`", "`[`"), ("never opened",)),
    # A value missing, and a bracket never closed.
    ("staging: [a, , b]\n", ("two commas",), ("never closed", "cut short")),
    ("a: {b: 1,, c: 2}\n", ("two commas",), ("never closed",)),
    ("a: [,]\n", ("two commas",), ("never closed",)),
    ("a: {,}\n", ("two commas",), ("never closed",)),
    ("a: [b, :]\n", ("a value is expected", "`:`"), ("two commas", "never closed")),
    ("a: {: 1}\n", ("a value is expected", "`:`"), ("two commas",)),
    ("a: [- b]\n", ("a value is expected", "`-`"), ("two commas",)),
    ("a: [\n", ("never closed",), ("opened at",)),
    ("a: {\n", ("never closed",), ()),
    ("cast: {ALICE: [\n", ("never closed",), ()),
    ("a: [b\n", ("`[`", "line 1, column 4", "never closed"), ()),
    ("a: {b\n", ("`{`", "line 1, column 4", "never closed"), ()),
    ("a: [1, 2\nb: 3\n", ("`[`", "line 1, column 4"), ("Put the whole value",)),
    ("a: {b: 1\nc: 2\n", ("`{`", "line 1, column 4"), ("Put the whole value",)),
    # A colon inside text, with a rewrite that parses.
    ("text: Wait: what?\n", ('text: "Wait: what?"',), ("never closed",)),
    ("a: {b: c: d}\n", ('b: "c: d"',), ()),
    ("a: [a: b: c]\n", ('a: "b: c"',), ()),
    # A colon that no rewrite would mend: the generic sentence.
    ("a: b\n  c: d\n", (_GENERIC,), ("Put the whole value",)),
    ("a:\n  - b\n    c: d\n", (_GENERIC,), ("Put the whole value",)),
    # Quotes, escapes, stray characters.
    ("a: 'x\n", ("single quote", "never closed", "line 1, column 4"), ()),
    ('a: "x\n', ("double quote", "never closed"), ()),
    ('a: "\\q"\n', ("backslash",), ()),
    ("cast: `a`\n", ('"`"', "quotes"), ("```",)),
    ("cast: @a\n", ("`@`",), ()),
    ("a: b\n@c\n", ("`@`",), ()),
    ("a: %b\n", ("`%`",), ()),
    # The first child of a nested block starts its line: no indentation is blamed.
    ("cast:\n  alice: 'It's'\n", (_QUOTE,), ("indented", *_CLOSED_EARLY)),
    (
        "script:\n  - say:\n      text: 'It's fine'\n      by: alice\n",
        (_QUOTE,),
        ("indented", *_CLOSED_EARLY),
    ),
    ("cast:\n  alice: [a, b] extra\n", ("more text follows the `]`",), ("indented",)),
    ("panel:\n  size: [1, 2]]\n", ("never opened",), ("indented", "list items")),
    ("cast:\n  alice: {x: 1}}\n", ("never opened",), ("indented", "list items")),
    # A line that does start further in or out than the blocks that are still open.
    ("a:\n  b: 1\n  c: 2\n d: 3\n", ("line 4 is indented 1 space", "none of the blocks"), ()),
    # A deleted opener: the whole mapping is not a value to quote.
    ("script:\n  - say: by: bob, text: hi}\n", (_GENERIC,), ("Put the whole value",)),
    ("a: b: c, d: e]\n", (_GENERIC,), ("Put the whole value",)),
    # A word, then `key:` inside braces: a missing comma or a colon in text; both are said.
    (
        "a: {reference: bob pose: x}\n",
        ("`,` may be missing before `pose:`", "needs quotes", 'reference: "bob pose: x"'),
        ("never closed",),
    ),
    (
        'a: {text: "Hi." prefer: top}\n',
        ("`,` may be missing before `prefer:`",),
        ("double it", "''", "closing quote"),
    ),
    ('text: "Hi." prefer: top\n', ("`prefer: top`",), ("double it", "''")),
    # `word:` after a quote that is an apostrophe or an inner quote, not one that closed well.
    ('text: "Read "Chapter: One" now"\n', (_QUOTE, "other kind of quote"), ("own line", "`,`")),
    ("text: 'l'homme: oui'\n", (_QUOTE, "''"), ("own line", "`,`")),
    ('a: {text: "Read "Chapter: One" now"}\n', (_QUOTE,), ("own line", "may be missing")),
    ("a: {text: 'l'homme: oui'}\n", (_QUOTE, "''"), ("own line", "may be missing")),
    # A missing comma, or a line of its own, between two QUOTED values: the quote is fine.
    (
        'a: {by: "1984" text: "Big Brother is watching."}\n',
        ("`,` may be missing before `text:`",),
        ("double it", "''"),
    ),
    ('text: "Hi." prefer: "top"\n', ("line of its own",), ("double it", "''")),
    ('text: "Hi." tone: "loud"\n', ("line of its own",), ("double it", "''")),
    ("text: 'Hi.' prefer: top  # don't\n", ("line of its own",), ("double it", "''")),
    ("text: 'It's: fine'\n", (_QUOTE, "''"), ("line of its own",)),
    # A value that holds ` #` is not a comment: the quote still closed early (#368).
    ("text: 'l'homme: le #1'\n", (_QUOTE, "''"), ("own line", "`,`")),
    ("text: 'It's: number #1'\n", (_QUOTE, "''"), ("own line", "`,`")),
    ("a: {text: 'l'homme: le #1'}\n", (_QUOTE, "''"), ("own line", "may be missing")),
    ('text: "Say "Next: now" #1"\n', (_QUOTE,), ("own line", "`,`")),
    ("text: 'Hi.' prefer: top  # it's\n", ("line of its own",), ("double it", "''")),
    ("text: 'Hi.' prefer: top # 'a' #\n", ("line of its own",), ("double it", "''")),
    ("text: 'a'b: c #d'\n", (_QUOTE,), ("own line",)),
    ("a: 'x'y: 1 # 'z\n", ("line of its own",), ("double it",)),
    ("a: {b: 'x' c: 'y'} # n\n", ("`,` may be missing",), ("double it",)),
    # Quotes inside a value that holds a `word: `: still the quote that is wrong.
    ("text: 'l'homme: 'oui''\n", (_QUOTE, "''"), ("own line", "`,`")),
    ("text: 'It's: 'quoted' fine'\n", (_QUOTE, "''"), ("own line", "`,`")),
    ('text: "Say "Next: "now"" ok"\n', (_QUOTE,), ("own line", "`,`")),
    ("a: {text: 'l'homme: 'oui''}\n", (_QUOTE, "''"), ("own line", "may be missing")),
    ("text: 'a'b: 'c' d'\n", (_QUOTE, "''"), ("own line",)),
    # But a quoted value of its own after a quote that did close well is still fine.
    ("text: 'Hi.' prefer: 'top'\n", ("line of its own",), ("double it", "''")),
    ("text: 'Hi.' prefer: 'top' # n\n", ("line of its own",), ("double it", "''")),
    ('text: "Hi." prefer: "top" # n\n', ("line of its own",), ("double it", "''")),
    ("a: {by: 'x' text: 'y'}\n", ("`,` may be missing",), ("double it", "''")),
    # A colon in text beside a comma: the value is text, and the message says so.
    ("title: Staging, spelled: out\n", ('title: "Staging, spelled: out"', "quotes"), (_GENERIC,)),
    (
        "a:\n  b: One, two: three\n",
        ('b: "One, two: three"', "line of its own"),
        (_GENERIC,),
    ),
    ("title: Hi, there: you, now: go\n", ('"Hi, there: you, now: go"',), (_GENERIC,)),
    ("a: {b: c, d: e: f}\n", ('d: "e: f"',), ()),
    # A line that starts with a quote and has no key: the quote is blamed, not a `:`.
    ('a: b\n"c d"\n', ("line 2", 'starts with a `"`', "no `:` follows"), ("no `:` after it",)),
    ("a: b\n'c' d\n", ("line 2", "starts with a `'`"), ("no `:` after it",)),
    ('a:\n  - x\n  "y"\n', ("line 3", 'starts with a `"`'), ("no `:` after it",)),
    ('a: b\n"Hi" he said\nc: 1\n', ("line 2", "does not belong"), ("no `:` after it",)),
    ("a: b\n'x' 'y'\n", ("line 2", "starts with a `'`"), ("no `:` after it",)),
    # No quote there: the older message stands.
    ("a: b\nc d\n", ("line 2", "no `:` after it"), ("starts with",)),
    # A line with no key.
    ("a: b\nc\n", ("`key: value`", "line 2"), ()),
    ("a: b\nc d\n", ("`key: value`", "line 2"), ()),
]


def _said(text: str) -> str:
    with pytest.raises(yaml.YAMLError) as caught:
        load(text)
    return describe(caught.value)


class TestSyntaxErrorsInScenetsWords:
    @pytest.mark.parametrize("name", list(_BROKEN))
    def test_it_says_what_to_write(self, name: str) -> None:
        text, says = _BROKEN[name]
        message = _said(text).casefold()
        for word in says:
            assert word in message, (word, message)

    @pytest.mark.parametrize("name", list(_BROKEN))
    def test_it_carries_no_parser_wording(self, name: str) -> None:
        message = _said(_BROKEN[name][0])
        assert [word for word in _PARSER_WORDS if word in message] == []

    @pytest.mark.parametrize(
        ("text", "says", "never"),
        [(row[0], row[1], row[2]) for row in _COMPLAINTS],
        ids=[
            f"{n:02}-{re.sub(r'\W+', '-', row[0]).strip('-')}" for n, row in enumerate(_COMPLAINTS)
        ],
    )
    def test_every_other_parser_complaint_says_what_it_is(
        self, text: str, says: tuple[str, ...], never: tuple[str, ...]
    ) -> None:
        message = _said(text)
        assert [word for word in _PARSER_WORDS if word in message] == [], message
        for word in says:
            assert word in message, (word, message)
        for word in never:
            assert word not in message, (word, message)

    @pytest.mark.parametrize(
        ("text", "says", "never"),
        [(row[0], row[1], row[2]) for row in _COMPLAINTS],
        ids=[f"{n:02}" for n, _ in enumerate(_COMPLAINTS)],
    )
    def test_every_complaint_is_the_same_with_windows_line_ends(
        self, text: str, says: tuple[str, ...], never: tuple[str, ...]
    ) -> None:
        message = _said(text.replace("\n", "\r\n"))
        assert "\r" not in message, repr(message)
        for word in says:
            if not re.fullmatch(r"line \d+, column \d+", word):
                assert word in message, (word, message)
        for word in never:
            assert word not in message, (word, message)

    def test_a_trailing_comment_stays_out_of_the_quotes(self) -> None:
        assert 'text: "Wait: what?"' in _said("text: Wait: what? # note\n")
        assert "note" not in _said("text: Wait: what? # note\n")


class TestTimeOnUntrustedText:
    """A message is made in time linear in the document, which may be 8 MiB of anything.

    The two sizes are far apart: a linear scan takes 32 times as long on 32 times the text, a
    quadratic one 1,024 times. `tests/linear_time.py` says how they are timed.
    """

    @staticmethod
    def _refused(kind: str, size: int) -> yaml.YAMLError:
        line = '  k{}: {{by: alice, text: "Hello there", prefer: top_left}}\n'
        count = size // len(line.format(0))
        text = "cast:\n" + "".join(line.format(index) for index in range(count)) + kind
        with pytest.raises(yaml.YAMLError) as caught:
            load(text)
        return caught.value

    @pytest.mark.parametrize("tail", ["z: [b, }\n", "z: [1]]\n", "text: Wait: what?\n"])
    def test_describing_scales_linearly(self, tail: str) -> None:
        small, large = self._refused(tail, 32_000), self._refused(tail, 1_024_000)
        assert_equal_work(describe, small, large, 32)


# What a quote followed by `word:` is, said three ways: a stray quote inside the text (double
# it), a quoted value followed by a pair that has its own line (block), or by one that lost
# its comma (flow). Guessing which from one line was adjusted three times in review of
# #628 and #629, each fix breaking a nearby family: so every input any review produced is a
# row, and a change to the guess must keep them all.
_STRAY = (("double it", "''"), ("line of its own", "may be missing"))
_OWN_LINE = (("line of its own",), ("double it", "''", "may be missing"))
_COMMA = (("`,` may be missing",), ("double it", "''", "line of its own"))

_MUST_KEEP: list[tuple[str, tuple[tuple[str, ...], tuple[str, ...]]]] = [
    # A ` #` inside the text is text, not a comment.
    ("text: 'l'homme: le #1'\n", _STRAY),
    ("text: 'It's: number #1'\n", _STRAY),
    ("a: {text: 'l'homme: le #1'}\n", _STRAY),
    ("a: [ 'l'homme: le #1' ]\n", _STRAY),
    ('text: "Say "Next: now" #1"\n', _STRAY),
    ("text: 'l'homme: le #1' \n", _STRAY),
    ("text: 'l'homme: le #1',\n", _STRAY),
    # A comment is a comment, whatever apostrophe it holds.
    ("text: 'Hi.' prefer: top  # don't\n", _OWN_LINE),
    ("text: 'Hi.' prefer: 'top' # c\n", _OWN_LINE),
    ("a: {b: 'x' c: 'y'} # n\n", _COMMA),
    # Quotes nested inside the text, with a value-looking `word: 'x'` in it.
    ("text: 'l'homme: 'oui''\n", _STRAY),
    ("text: 'It's: 'quoted' fine'\n", _STRAY),
    ('text: "Say "Next: "now"" ok"\n', _STRAY),
    ("a: {text: 'l'homme: 'oui''}\n", _STRAY),
    ("text: 'a'b: 'c' d'\n", _STRAY),
    ("text: 'l'homme: 'oui'' # c\n", _STRAY),
    # An apostrophe, then a colon.
    ("text: 'It's: fine'\n", _STRAY),
    ("text: 'It's: fine' # note\n", _STRAY),
    ('text: "Read "Chapter: One" now"\n', _STRAY),
    ("text: 'l'homme: oui'\n", _STRAY),
    ("a: {text: 'l'homme: oui'}\n", _STRAY),
    # A quoted value, then a pair with its own line (block).
    ("text: 'Hi.' prefer: 'top'\n", _OWN_LINE),
    ("text: 'Hi.' prefer: 'top',\n", _OWN_LINE),
    ("text: 'Hi' prefer: 'top' extra\n", _OWN_LINE),
    ("text: 'Hi.' prefer: 'it''s'\n", (("line of its own",), ("double it", "may be missing"))),
    ('text: "Hi." prefer: "a\\"b"\n', _OWN_LINE),
    ('text: "Hi." prefer: "top" kind: "x"\n', _OWN_LINE),
    ('text: "Hi." prefer: "top"\n', _OWN_LINE),
    ('text: "Hi." tone: "loud"\n', _OWN_LINE),
    ('text: "Hi." prefer: top\n', _OWN_LINE),
    # A quoted value, then a pair that lost its comma (flow), once and more than once.
    ('a: {by: "1984" text: "Big Brother is watching."}\n', _COMMA),
    ('a: {by: "alice" text: "Hi" prefer: "top"}\n', _COMMA),
    ('a: {reference: "alice" at: "center" facing: "left"}\n', _COMMA),
    ('a: {by: "alice", text: "Hi" prefer: "top" kind: "x"}\n', _COMMA),
    ('a: {by: "alice" text: "Hi", prefer: "top"}\n', _COMMA),
    ("a: {b: 'x' c: 'y' d: 1}\n", _COMMA),
    ("a: {b: 'x' c: 'y', d: 1}\n", _COMMA),
    ('a: {text: "Hi" by: alice, note: "x"}\n', _COMMA),
    ("a: {text: 'Hi' by: alice, kind: 'x'}\n", _COMMA),
    ('a: {text: "Hi." prefer: top}\n', _COMMA),
    ("a: {reference: bob pose: x}\n", (("`,` may be missing",), ("double it",))),
    # No space after the closing quote, an empty value, a later comma, a comment ending in a quote.
    ("text: 'Hi.'prefer: top\n", _OWN_LINE),
    ("text: 'a'b: 'c'\n", _OWN_LINE),
    ("text: 'x' y: ''\n", (("line of its own",), ("double it", "may be missing"))),
    ("a: {text: 'Hi.' prefer: 'top', by: bob}\n", _COMMA),
    ('text: "Hi." prefer: "top" #"\n', _STRAY),
    ("year: '1984' is: good # '\n", _STRAY),
    ("text: 'Hi' x: 1 #'\n", _STRAY),
    ("text: 'a' b: 'c' # 'd'\n", _STRAY),
    # Quoted items with no comma between them in a list.
    ("a: ['x' 'y' 'z']\n", _COMMA),
    ("a: [ 'x' 'y' ]\n", _COMMA),
    ('a: ["x" "y"]\n', _COMMA),
]

#: Known limits, recorded so a change to them is a decision: a comment that ends in the quote
#: the text opened with, and a quoted key with no colon.
_KNOWN_LIMITS: list[tuple[str, tuple[tuple[str, ...], tuple[str, ...]]]] = [
    ("text: 'Hi.' prefer: top # say 'x'\n", _STRAY),
    ("text: 'It's: number #1' # note\n", _OWN_LINE),
    ('a: {"b" c}\n', (("double it",), ())),
]


class TestAQuoteThenAWordColon:
    @pytest.mark.parametrize("newline", ["\n", "\r\n", "\r"], ids=["lf", "crlf", "cr"])
    @pytest.mark.parametrize(("text", "expected"), _MUST_KEEP + _KNOWN_LIMITS)
    def test_each_input_that_a_review_produced_keeps_its_advice(
        self, text: str, expected: tuple[tuple[str, ...], tuple[str, ...]], newline: str
    ) -> None:
        """Windows checks files out with CRLF: a line end is never part of the advice."""
        says, never = expected
        message = _said(text.replace("\n", newline))
        assert "\r" not in message, repr(message)
        assert "\n" not in message, repr(message)
        assert [word for word in _PARSER_WORDS if word in message] == [], message
        for word in says:
            assert word in message, (text, word, message)
        for word in never:
            assert word not in message, (text, word, message)


_ENDINGS = {
    "crlf": "\r\n",
    "cr": "\r",
    "nel": "\x85",
    "ls": "\u2028",
    "ps": "\u2029",
}


def _with_line_ends(text: str, ending: str) -> str:
    return text.replace("\n", ending)


def _mixed(text: str) -> str:
    """Every second line end is a `\\r\\n`: a file edited on two systems."""
    parts = text.split("\n")
    return (
        "".join(part + ("\r\n" if index % 2 else "\n") for index, part in enumerate(parts[:-1]))
        + parts[-1]
    )


def _gallery_with_a_mistake() -> list[tuple[str, str]]:
    """The smallest gallery files, each with one comma, bracket or quote broken."""
    files = sorted(
        (ROOT / "examples" / "gallery").glob("*.panel.yaml"),
        # By size with line ends normalised, so a checkout that converts them picks the same.
        key=lambda p: (len(p.read_bytes().replace(b"\r\n", b"\n")), p.name),
    )
    cases: list[tuple[str, str]] = []
    for path in files[:3]:
        text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
        lines = text.split("\n")
        flow = [n for n, line in enumerate(lines) if "{" in line and ", " in line]
        for n in flow[:3]:
            broken = [*lines]
            broken[n] = lines[n].replace(", ", " ", 1)
            cases.append((f"{path.stem}: comma, line {n + 1}", "\n".join(broken)))
        if "]" in text:
            cases.append((f"{path.stem}: closer", text.replace("]", "", 1)))
        if '"' in text:
            first = text.index('"')
            cases.append((f"{path.stem}: quote", text[: first + 2] + '"' + text[first + 2 :]))
        cases.append((f"{path.stem}: colon", text.replace("text: ", "text: Wait: ", 1)))
    return [case for case in cases if _does_not_parse(case[1])]


def _does_not_parse(text: str) -> bool:
    try:
        load(text)
    except yaml.YAMLError:
        return True
    return False


#: Documents with a comment, a line-initial bracket, or a closer error after line 1: the places
#: where a line end is read for something other than the end of the line.
_LINE_END_ROWS = [
    "x: 1\na: [1, }\n",
    "# c\na: {reference: bob pose: x}\n",
    "# one\n# two\n\ncast:\n  a: {b: c, d: e f: g}\n",
    'a: "x\ny"\nb: [1, }\n',
    "a: 1\n[b, }\n",
    "a: 1\n  # a comment\n  b: {c: 1,, d: 2}\n",
    "a: 1\nb:\n  - [x, y\n  - z\n",
    "a: {b: 1,\n  c: 2 d: 3}\n",
    "a: [1,\n  # note\n  2}\n",
    "a: b\n# c\ntext: Wait: what?\n",
    "a: b\n# c\ntext: 'It's: fine'\n",
    "a: b\n# c\ntext: 'Hi.' prefer: 'top'\n",
    "a: b\n# c\nc: {text: 'Hi.' prefer: 'top'}\n",
    "a:\n  b: 1\n  c: 2\n d: 3\n",
]


class TestEveryLineEndReadsTheSame:
    """A document says the same wherever its lines end, and points at the same place.

    PyYAML counts `\\n`, `\\r\\n`, `\\r`, NEL, LS and PS as line ends, so a check that finds
    a line from the text must too. Every table of this file is rendered with each of them.
    """

    @pytest.mark.parametrize("ending", [*_ENDINGS, "mixed"])
    @pytest.mark.parametrize(
        "text",
        [
            *[row[0] for row in _COMPLAINTS],
            *[row[0] for row in _MUST_KEEP],
            *_LINE_END_ROWS,
            *[case[1] for case in _gallery_with_a_mistake()],
        ],
    )
    def test_the_message_and_the_place_do_not_depend_on_it(self, text: str, ending: str) -> None:
        with pytest.raises(yaml.YAMLError) as plain:
            load(text)
        rendered = _mixed(text) if ending == "mixed" else _with_line_ends(text, _ENDINGS[ending])
        with pytest.raises(yaml.YAMLError) as other:
            load(rendered)
        mark, same = (
            getattr(plain.value, "problem_mark", None),
            getattr(other.value, "problem_mark", None),
        )
        if (
            mark is not None
            and same is not None
            and (mark.line, mark.column) != (same.line, same.column)
        ):
            pytest.skip("the line end changed what the parser reads, not only where it ends")
        assert describe(other.value) == describe(plain.value)

    def test_no_check_finds_a_line_by_the_kind_of_end_it_expects(self) -> None:
        """A new `split("\\n")`, `count("\\n")` or `splitlines()` in the module fails here.

        The place to find a line is `_lines` or `_LINE_END`; the table above then shows the
        check reads every kind of end the same, which the parser counts.
        """
        source = (ROOT / "src" / "scenet" / "safe_yaml.py").read_text(encoding="utf-8")
        found = re.findall(
            r"\.(?:split|rsplit|count|find|rfind|index|rindex|partition|rpartition)\(\s*[\"']\\n"
            r"|\.splitlines\(",
            source,
        )
        assert found == [], found

    @pytest.mark.parametrize(
        ("text", "says"),
        [
            ("x: 1\ra: [1, }\r", "line 2, column 4"),
            ("x: 1\x85a: [1, }\x85", "line 2, column 4"),
            ('a: "x\u2028y"\nb: [1, }\n', "line 3, column 4"),
            ('a: "x\u2029y"\nb: [1, }\n', "line 3, column 4"),
            ("# c\ra: {reference: bob pose: x}\r", "`,` may be missing before `pose:`"),
            ("# c\ra: [1, }\r", "line 2, column 4"),
        ],
    )
    def test_the_place_is_the_parsers(self, text: str, says: str) -> None:
        assert says in _said(text)


class TestAMessageEchoesLittle:
    @pytest.mark.parametrize(
        ("text", "cut"),
        [
            ("a: {text: " + "x" * 2_000_000 + ": y}\n", False),
            ("text: " + "x" * 2_000_000 + ": y\n", False),
            ('text: "Hi." prefer: ' + "t" * 2_000_000 + "\n", True),
            ('text: "Hi." ' + "p" * 2_000_000 + ": top\n", True),
            ('a: {text: "ok" ' + "k" * 2_000_000 + ": top}\n", True),
            ('text: "Hi." ' + "é" * 2_000_000 + ": top\n", True),
            ("a: {reference: " + "bob " * 500_000 + "pose: x}\n", False),
        ],
    )
    def test_a_long_value_is_not_repeated_in_full(self, text: str, cut: bool) -> None:
        message = _said(text)
        assert len(message) < 800, len(message)
        message.encode("utf-8")
        assert ("..." in message) is cut, message


class TestTheCutNeverSplitsACharacter:
    """`echo` cuts at a limit of characters, and never between a letter and its accent."""

    @pytest.mark.parametrize(
        "unit",
        [
            "e\u0301",  # e + combining acute
            "\U0001f468\u200d\U0001f469\u200d\U0001f467",  # a joined family emoji
            "\U0001f44b\U0001f3fd",  # a hand and its skin tone
            "\u2764\ufe0f",  # a heart and its emoji selector
            "\U0001f1eb\U0001f1f7",  # a flag: two regional indicators
            "\U0001f3f4\U000e0067\U000e0062\U000e0065\U000e006e\U000e0067\U000e007f",  # a tag flag
            "\u1112\u1161\u11ab",  # a Hangul syllable written as jamo
        ],
    )
    @pytest.mark.parametrize("pad", range(_ECHO_LIMIT - 6, _ECHO_LIMIT + 1))
    def test_a_cluster_is_whole_or_gone(self, unit: str, pad: int) -> None:
        shown = echo("x" * pad + unit * 8)
        assert shown.endswith("...")
        body = shown.removesuffix("...")
        assert body.removeprefix("x" * pad) in {unit * count for count in range(9)}, repr(body)

    def test_text_that_fits_is_not_touched(self) -> None:
        assert echo("e\u0301" * 10) == "e\u0301" * 10

    def test_a_run_of_marks_is_still_cut(self) -> None:
        shown = echo("a" + "\u0301" * 500)
        assert len(shown) < 200

    @pytest.mark.parametrize("pad", range(_ECHO_LIMIT - 7, _ECHO_LIMIT + 1))
    @pytest.mark.parametrize("written", ["\x1b", "\n", "\u2028", "\u202e"])
    def test_an_escape_is_whole_or_gone(self, written: str, pad: int) -> None:
        shown = echo("a" * pad + written * 3 + "tail")
        body = shown.removesuffix("...").removeprefix("a" * pad)
        escaped = written.encode("unicode_escape").decode("ascii")
        whole = {escaped * count + "tail"[:more] for count in range(4) for more in range(5)}
        assert body in whole, repr(shown)

    def test_a_cut_just_inside_an_escape_backs_up_to_its_start(self) -> None:
        assert echo("a" * 79 + "\x1b..") == "a" * 79 + "..."

    @pytest.mark.parametrize(
        "char",
        [*"\u200e\u200f\u061c\u202a\u202b\u202c\u202d\u202e", *"\u2066\u2067\u2068\u2069"],
    )
    def test_a_bidirectional_control_is_written_out(self, char: str) -> None:
        assert echo(f"a{char}b") == "a" + char.encode("unicode_escape").decode("ascii") + "b"

    def test_a_right_to_left_override_cannot_reorder_a_line(self) -> None:
        assert echo("fake\u202eevil") == "fake\\u202eevil"

    @pytest.mark.parametrize("kept", ["\u200d", "\u200c", "\ufe0f", "\U0001f468\u200d\U0001f469"])
    def test_other_format_characters_are_left_alone(self, kept: str) -> None:
        assert echo(f"a{kept}b") == f"a{kept}b"


class TestEveryMessageThatEchoesTextIsCapped:
    """A key, a tag or an anchor of 2 MB is not repeated whole (#368)."""

    @pytest.mark.parametrize(
        "text",
        [
            # A simple key is at most 1,024 characters; a `?` key has no limit.
            "a: 1\n" + "k" * 1_000 + ": 1\n" + "k" * 1_000 + ": 2\n",
            "? " + "k" * 2_000_000 + "\n: 1\n? " + "k" * 2_000_000 + "\n: 2\n",
            "a: !" + "t" * 2_000_000 + " x\n",
            "a: !<" + "t" * 2_000_000 + "> x\n",
            "a: &" + "n" * 2_000_000 + " x\n",
            "a: *" + "n" * 2_000_000 + "\n",
        ],
        ids=["repeated-key", "repeated-explicit-key", "tag", "verbatim-tag", "anchor", "alias"],
    )
    def test_the_message_is_short(self, text: str) -> None:
        with pytest.raises(yaml.YAMLError) as caught:
            load(text)
        message = describe(caught.value)
        assert len(message) < 800, len(message)
        assert len(str(caught.value)) < 800
        assert "..." in message, message
        if isinstance(caught.value, ProfileError):
            assert len(caught.value.summary) < 800

    def test_a_short_key_is_whole(self) -> None:
        with pytest.raises(DuplicateKeyError) as caught:
            load("alice: 1\nalice: 2\n")
        assert "key 'alice' appears twice" in caught.value.summary


@pytest.mark.usefixtures("reader_that_ends")
class TestAJsonErrorIsOneSentence:
    """A JSON syntax error says what it found, and not where: the finding carries the place."""

    @pytest.mark.parametrize(
        "text",
        ['{"name": "kid" "x": 1}', "{'name': 1}", '{"a": [1, 2}', '{"a": 1,}', '{"a": 1\n"b": 2}'],
    )
    def test_there_is_no_dump_of_the_line(self, text: str) -> None:
        with pytest.raises(yaml.YAMLError) as caught:
            load(text, as_json=True)
        message = describe(caught.value)
        for never in ("<json>", 'in "', "\n", "^"):
            assert never not in message, message
        assert message.startswith("expected"), message


#: Half of a surrogate pair: a Python `str` holds it, and no UTF-8 does.
LONE = "\ud800"


class TestALoneSurrogate:
    """PyYAML's C loader encodes the text, so half a pair was a `UnicodeEncodeError` (#348)."""

    @pytest.mark.parametrize(
        ("text", "line", "column"),
        [
            (f"cast: {{a: {{reference: '{LONE}'}}}}", 1, 24),
            (f"cast:\n  a: {{reference: x{LONE}}}", 2, 19),
            (f"a: 1\r\nb: 2\rc: {LONE}", 3, 4),
            (f'{{"cast": {{"a": {{"reference": "{LONE}"}}}}}}', 1, 31),
            (f'{{"a": 1,\n "b": "{LONE}"}}', 2, 8),
            (f"a: 1\u2028b: {LONE}", 2, 4),
            (f'{{"a": "\u2028{LONE}"}}', 1, 9),
        ],
    )
    def test_it_is_refused_where_it_is_written(self, text: str, line: int, column: int):
        with pytest.raises(ProfileError) as caught:
            load(text)
        assert (caught.value.rule, caught.value.line, caught.value.column) == (
            "syntax",
            line,
            column,
        )
        assert "U+D800" in caught.value.summary
        str(caught.value).encode("utf-8")

    @pytest.mark.parametrize(
        "read",
        [
            scenet.compile,
            scenet.compile_panel,
            scenet.parse_panel,
            scenet.parse_scene,
            scenet.parse_scene_document,
        ],
    )
    def test_every_door_refuses_it_as_a_syntax_error(self, read: Callable[[str], object]):
        with pytest.raises(PanelSyntaxError) as caught:
            read(f"cast: {{a: {{reference: '{LONE}'}}}}")
        assert caught.value.rule == "syntax"
        str(caught.value).encode("utf-8")

    def test_check_reports_it(self):
        (finding,) = scenet.check(f"cast: {{a: {{reference: '{LONE}'}}}}")
        assert finding.rule == "syntax"
        finding.message.encode("utf-8")

    def test_an_escaped_one_is_written_out_in_a_message(self):
        """A JSON escape makes one too, and a message that repeats it must still be printable."""
        assert echo(f"a{LONE}b") == "a\\ud800b"
        (finding,) = scenet.check('{"cast": {"a": {"reference": "\\ud800"}}}')
        assert finding.rule == "unknown-puppet"
        finding.message.encode("utf-8")


@pytest.mark.parametrize("digits", ["00110000", "FFFFFFFF"])
def test_an_escape_past_the_last_character_is_a_syntax_error_where_it_is(digits: str):
    """PyYAML asks `chr` for it without looking, and that was a `ValueError` (#348)."""
    document = f'cast: {{a: {{reference: alice}}}}\ndescription: "x \\U{digits}"\n'
    [found] = scenet.check(document)
    assert (found.rule, found.region) == ("syntax", Region(Position(2, 19), Position(2, 20)))
    assert "starts an escape, and this one is not a valid one" in found.message
    with pytest.raises(yaml.MarkedYAMLError) as raised:
        load(document)
    assert raised.value.problem == "found an escape past U+10FFFF, which names no character"
    with pytest.raises(PanelSyntaxError):
        scenet.compile(document)
    with pytest.raises(ScriptSyntaxError):
        scenet.parse_script(f"---\n{document}---\nPANEL 1\nA\n")
