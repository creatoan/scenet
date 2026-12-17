"""Reading YAML without losing a repeated key (#83).

PyYAML keeps the last of two equal keys in a mapping and drops the first without a
word, although the YAML specification makes a repeated key an error. Upstream has long
been asked not to (yaml/pyyaml#41, still open). For a language that rejects every unknown key,
silently losing a known one -- a whole panel, a cast member -- is the worst failure.
"""

from pathlib import Path

import pytest
import yaml

from scenet.assets.contract import load_puppet
from scenet.errors import AssetError
from scenet.safe_yaml import DuplicateKeyError, describe, load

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
        [
            ("text: 'It's fine'\n", ("closing quote", "''"), ("lines up with nothing",)),
            ('text: "He said "no" twice"\n', ("closing quote",), ("lines up with nothing",)),
            ("script:\n  - a\n  b: 1\n", ("`key: value`", "`- `"), ("lines up with nothing",)),
            ("- a\nb: 1\n", ("`key: value`", "`- `"), ("lines up with nothing",)),
            ("a: 1\n- b\n", ("`key: value`", "`- `"), ("lines up with nothing",)),
            ("staging: [a, , b]\n", ("two commas",), ("never closed", "cut short")),
            ("a: {b: 1,, c: 2}\n", ("two commas",), ("never closed", "cut short")),
            ("text: ]\n", ("`]`", "never opened"), ("never closed", "cut short")),
            ("cast: {ALICE: [\n", ("never closed",), ()),
            ("a: 'x\n", ("single quote", "never closed"), ()),
            ('a: "\\q"\n', ("backslash",), ()),
            ("a: [1, 2}\n", ("`,`", "`]`"), ()),
            ("cast: `a`\n", ('"`"', "quotes"), ("```",)),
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

    def test_a_trailing_comment_stays_out_of_the_quotes(self) -> None:
        assert 'text: "Wait: what?"' in _said("text: Wait: what? # note\n")
        assert "note" not in _said("text: Wait: what? # note\n")
