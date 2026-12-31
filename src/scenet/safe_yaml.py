"""Scenet YAML: reading a document so that ordinary dialogue is never mistyped.

PyYAML reads YAML 1.1, in which `No` is false, `1984` a number, `12:30` the sexagesimal
750, `2024-05-01` a date and `01750` the octal 1000. For a language whose values are
mostly lines of dialogue, that refused `text: No` and silently drew a panel 1000 units
tall. And it reads features no panel needs -- tags that build any object they name,
anchors and aliases that expand without bound, merge keys -- which are a confusion and an
attack surface.

So every panel, scene, script front matter and puppet is read through :func:`load`, by a
loader built from PyYAML's own parts with three of them replaced. The profile they
implement is stated, normatively, in `docs/reference/language/yaml_profile.md`:

- **The resolver** (:class:`ProfileResolver`) types a plain scalar as the YAML 1.2 JSON
  schema does: `true`, `false`, `null` (or nothing at all), and integers and floats as
  JSON spells them. Every other plain scalar is text, exactly as written.
- **The scanner** refuses a tag, an anchor or an alias where it is written, and a tab
  where a token would start, in words an author recognises.
- **The composer and the constructor** refuse a merge key, a key that is not a scalar and
  a key written twice; every key is text, exactly as written, so `cast: {on: ..., no: ...}`
  names two actors. A number keeps its source (:class:`WrittenInt`, :class:`WrittenFloat`),
  so where the language expects text, :func:`as_written` gives back what was typed:
  `text: 1984` letters 1984 and `text: 1.50` letters 1.50.

Each refusal is a :class:`ProfileError`, which is a `yaml.YAMLError` -- so anything that
already handles malformed YAML handles it -- and carries the rule it breaks and the span
it covers, for a finding at exactly the text at fault.

`ruamel.yaml` reads YAML 1.2 and refuses a repeated key by default, but a second YAML
implementation in the runtime, and in the licence gate, would buy little: every rule here
is a few lines on top of PyYAML's machinery, and the same trade was declined for source
positions (`frontends/positions.py`).
"""

import importlib
import math
import re
import unicodedata
from collections.abc import Callable, Hashable, Iterable
from typing import IO, Any, ClassVar

import yaml
from yaml.composer import Composer, ComposerError
from yaml.constructor import SafeConstructor
from yaml.emitter import Emitter
from yaml.error import Mark
from yaml.nodes import MappingNode, Node, ScalarNode
from yaml.parser import Parser, ParserError
from yaml.reader import Reader, ReaderError
from yaml.representer import SafeRepresenter
from yaml.resolver import BaseResolver
from yaml.scanner import Scanner, ScannerError
from yaml.serializer import Serializer
from yaml.tokens import AliasToken, AnchorToken, TagToken

__all__ = [
    "ALIAS_HINT",
    "JSON_SUFFIX",
    "DuplicateKeyError",
    "NestingError",
    "ProfileError",
    "ProfileResolver",
    "WrittenFloat",
    "WrittenInt",
    "as_written",
    "carrier",
    "describe",
    "dump",
    "is_json",
    "is_json_file",
    "load",
    "mistyped",
]

#: The tags the profile's plain scalars resolve to, besides text.
BOOL_TAG = "tag:yaml.org,2002:bool"
NULL_TAG = "tag:yaml.org,2002:null"
INT_TAG = "tag:yaml.org,2002:int"
FLOAT_TAG = "tag:yaml.org,2002:float"
STR_TAG = "tag:yaml.org,2002:str"

#: An integer as JSON writes it: no sign but a minus, no leading zero, no underscore.
INTEGER = re.compile(r"-?(?:0|[1-9][0-9]*)")

#: A float as the YAML 1.2 JSON schema writes it. An integer matches too, which is why
#: the integer resolver is registered first: the first that matches wins.
FLOAT = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]*)?(?:[eE][-+]?[0-9]+)?")

#: What every refusal of a feature says it is instead, so the message is one sentence.
_WITHOUT = "Scenet YAML has no"


class ProfileError(yaml.MarkedYAMLError):
    """Something the profile refuses, at the span of source it covers.

    Attributes:
        rule: The rule it breaks, a key into :data:`RULES <scenet.diagnostics.RULES>`.
        summary: One line saying what is wrong and what to write instead, without
            PyYAML's position block, for a diagnostic that carries the position separately.
        line: One-based line where the span starts.
        column: One-based column where it starts.
        end_line: One-based line where it ends.
        end_column: One-based column just past its last character.
    """

    def __init__(self, rule: str, summary: str, start: Mark, end: Mark) -> None:
        """Build the error from what it says and the marks around the text at fault.

        Args:
            rule: The rule it breaks.
            summary: What is wrong, in an author's words.
            start: PyYAML's mark at the first character of the span.
            end: Its mark just past the last.
        """
        self.rule = rule
        self.summary = summary
        self.line = start.line + 1
        self.column = start.column + 1
        self.end_line = end.line + 1
        self.end_column = end.column + 1
        super().__init__(problem=summary, problem_mark=start)


class DuplicateKeyError(ProfileError):
    """A key written twice in one mapping.

    The YAML specification requires every key in a mapping to be unique, so a document
    that repeats one is not valid YAML. PyYAML builds it anyway: the dictionary keeps the
    **last** value, and the first disappears without a word (yaml/pyyaml#41, still open).
    A strict language that rejects every unknown key would otherwise lose a whole known
    one -- a panel, a character, a pose -- and compile whatever was left.

    Attributes:
        key: The repeated key, as written.
        first_line: One-based line of the first occurrence. `line` and `column` are the
            second's, which is where the fault is.
    """

    def __init__(self, key: str, first: Node, second: Node, *, reader: str = "YAML") -> None:
        """Build the error from the two key nodes.

        Args:
            key: The repeated key, as written.
            first: The node of its first occurrence.
            second: The node of the one that repeats it.
            reader: What would have kept only the last, for the message.
        """
        self.key = key
        self.first_line = first.start_mark.line + 1
        line = second.start_mark.line + 1
        shown = echo_quoted(key)
        summary = (
            f"key {shown} appears twice in one mapping, first on line {self.first_line} and "
            f"again on line {line}; {reader} would keep only the last"
        )
        super().__init__("duplicate-key", summary, second.start_mark, second.end_mark)


class NestingError(yaml.YAMLError):
    """The document is nested more deeply than the parser can follow.

    PyYAML parses and builds a document recursively, so nesting a few hundred levels
    deep reaches Python's recursion limit. `RecursionError` is not a YAML error, and it
    escaped every handler that catches one -- `scenet check` and `build` both ended in a
    traceback. No panel is nested more than a handful of levels, so a document this deep
    is a mistake or an attack, and is reported as one.
    """

    def __init__(self) -> None:
        """Say what went wrong in the words the diagnostic will show."""
        super().__init__("the document is nested too deeply to read")


class WrittenInt(int):
    """An integer, and the text it was written as.

    It is the integer everywhere a number is expected, and its `source` where text is:
    see :func:`as_written`. JSON writes it as the integer it is.

    Example:
        >>> from scenet.safe_yaml import WrittenInt
        >>> number = WrittenInt(1984, "1984")
        >>> number + 1, number.source
        (1985, '1984')
    """

    source: str

    def __new__(cls, value: int, source: str) -> "WrittenInt":
        """Make the integer, remembering how it was written."""
        made = super().__new__(cls, value)
        made.source = source
        return made

    def __reduce__(self) -> tuple[type["WrittenInt"], tuple[int, str]]:
        """What `copy` and `pickle` rebuild it from: the value and the source."""
        return WrittenInt, (int(self), self.source)


class WrittenFloat(float):
    """A float, and the text it was written as: `1.50` is 1.5, and letters 1.50.

    Example:
        >>> from scenet.safe_yaml import WrittenFloat
        >>> number = WrittenFloat(1.5, "1.50")
        >>> number * 2, number.source
        (3.0, '1.50')
    """

    source: str

    def __new__(cls, value: float, source: str) -> "WrittenFloat":
        """Make the float, remembering how it was written."""
        made = super().__new__(cls, value)
        made.source = source
        return made

    def __reduce__(self) -> tuple[type["WrittenFloat"], tuple[float, str]]:
        """What `copy` and `pickle` rebuild it from: the value and the source."""
        return WrittenFloat, (float(self), self.source)


def as_written(value: object) -> object:
    """A scalar as the text it was written as, for a field that expects text.

    `true` and `false` are the only spellings of a boolean, so they are their own text. A
    number read from YAML remembers its source; one built in Python is written as Python
    writes it. `null` is never text -- it means no value -- and anything else is passed
    through, for validation to accept or refuse.

    Example:
        >>> from scenet.safe_yaml import as_written, load
        >>> line = load("text: 1.50")["text"]
        >>> line, as_written(line), as_written(True), as_written(None)
        (1.5, '1.50', 'true', None)
    """
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, WrittenInt | WrittenFloat):
        return value.source
    if isinstance(value, int | float):
        return str(value)
    return value


class ProfileResolver(BaseResolver):
    """Types a plain scalar as the YAML 1.2 JSON schema does, and every other one as text.

    PyYAML's own resolver implements YAML 1.1. This one starts from `BaseResolver`, which
    resolves nothing, and registers four patterns: so `yes`, `True`, `~`, `0x400`, `01750`,
    `1_0`, `.inf`, `12:30` and `2024-05-01` are all text, and a quoted scalar always is.

    Example:
        >>> from scenet.safe_yaml import load
        >>> load("[true, True, null, ~, 1984, 01750, 1.5, .5]")
        [True, 'True', None, '~', 1984, '01750', 1.5, '.5']
    """


ProfileResolver.add_implicit_resolver(BOOL_TAG, re.compile(r"^(?:true|false)$"), list("tf"))
ProfileResolver.add_implicit_resolver(NULL_TAG, re.compile(r"^(?:null|)$"), ["n", ""])
ProfileResolver.add_implicit_resolver(
    INT_TAG, re.compile(f"^{INTEGER.pattern}$"), list("-0123456789")
)
ProfileResolver.add_implicit_resolver(
    FLOAT_TAG, re.compile(f"^{FLOAT.pattern}$"), list("-0123456789")
)


#: YAML 1.1's spellings of a yes and a no, any case, and the 1.2 core schema's capitalised
#: `True` and `False`: all text in Scenet YAML, and each meant one of the two.
_YES = frozenset({"y", "yes", "on", "true"})
_NO = frozenset({"n", "no", "off", "false"})

#: Numbers as YAML 1.1 or another reader would read them, and Scenet YAML does not: a
#: base prefix, a leading zero, an underscore, a sign or a point with no digit before it.
_BASED = re.compile(r"(?P<sign>[-+]?)0(?P<base>[xob])(?P<digits>[0-9a-f_]+)", re.IGNORECASE)
_DECIMAL = re.compile(
    r"(?P<sign>[-+]?)(?P<whole>[0-9_]*)(?P<rest>(?:\.[0-9_]*)?(?:e[-+]?[0-9]+)?)", re.I
)
_NOT_FINITE = re.compile(r"[-+]?\.(?:inf|nan)", re.IGNORECASE)
_BASES = {"x": 16, "o": 8, "b": 2}


def mistyped(written: str, expected: str) -> str | None:
    """What to write instead of text that a yes-or-no or a number field was given.

    Scenet YAML reads `yes`, `On` and `True` as text, and `0x400`, `01750` and `1_0` too --
    YAML 1.1 read them as a boolean or a number, so they are what an author used to write,
    and what a model trained on YAML 1.1 still writes. Each says what it is now, and what
    it would be written as.

    Args:
        written: The text the field was given.
        expected: `"bool"` for a yes-or-no field, `"number"` for a number.

    Returns:
        The message, or `None` for text that spells neither.

    Example:
        >>> from scenet.safe_yaml import mistyped
        >>> mistyped("yes", "bool").endswith("only true and false as a yes or a no: write true")
        True
        >>> mistyped("0x400", "number").endswith("only as JSON writes it, in decimal: write 1024")
        True
        >>> mistyped("hello", "number") is None
        True
    """
    if expected == "bool":
        return _mistyped_flag(written)
    if _NOT_FINITE.fullmatch(written):
        return f"'{written}' is text in Scenet YAML, and a number here is finite: write one"
    decimal, octal = _as_decimal(written)
    if decimal is None:
        return None
    if decimal == written:
        return f"'{written}' is quoted, so it is text: write {written}, without the quotes"
    message = (
        f"'{written}' is text in Scenet YAML, which reads a number only as JSON writes it, in "
        f"decimal: write {decimal}"
    )
    if octal is not None:
        message += f" (YAML 1.1 read it as the octal {octal})"
    return message


def _mistyped_flag(written: str) -> str | None:
    """`mistyped` for a yes-or-no field."""
    word = written.lower()
    if word not in _YES | _NO:
        return None
    if written in {"true", "false"}:
        return f"'{written}' is quoted, so it is text: write {written}, without the quotes"
    return (
        f"'{written}' is text in Scenet YAML, which reads only true and false as a yes or a no: "
        f"write {'true' if word in _YES else 'false'}"
    )


def _as_decimal(written: str) -> tuple[str | None, int | None]:
    """The decimal a number-like text spells, and what YAML 1.1 read it as when that differs.

    `(None, None)` for text that is no number at all, or that is longer than a message would
    show: nobody meant a number that long, and Python writes out no integer past 4,300 digits.
    """
    if len(written) > _ECHO_LIMIT:
        return None, None
    based = _BASED.fullmatch(written)
    if based is not None:
        digits = based["digits"].replace("_", "")
        try:
            value = int(digits, _BASES[based["base"].lower()])
        except ValueError:
            return None, None
        return f"{'-' if based['sign'] == '-' else ''}{value}", None
    found = _DECIMAL.fullmatch(written)
    if found is None or not any(char.isdigit() for char in written):
        return None, None
    whole = found["whole"].replace("_", "")
    rest = found["rest"].replace("_", "")
    if not whole and not (rest.startswith(".") and rest[1:2].isdigit()):
        return None, None
    decimal = f"{'-' if found['sign'] == '-' else ''}{whole.lstrip('0') or '0'}{rest}"
    octal = None
    if not rest and whole.startswith("0") and set(whole) <= set("01234567"):
        # YAML 1.1 read a leading zero as octal: say so where that was another number.
        value = int(whole, 8)
        octal = value if value != int(whole) else None
    return decimal, octal


#: What an author who wrote `*told*` meant, said in their terms rather than YAML's.
ALIAS_HINT = (
    "a value that starts with '*' is read by YAML as an alias to an anchor, so quote the "
    "whole value. To stress a word, write it between underscores instead: _told_"
)


class _ProfileScanner(Reader, Scanner):
    """PyYAML's scanner, refusing tags, anchors and aliases, and a tab before a token."""

    def scan_anchor(self, TokenClass: type[AnchorToken | AliasToken]) -> AnchorToken | AliasToken:  # noqa: N803 -- PyYAML's name
        """Read an anchor or an alias, then refuse it where it is written."""
        token = super().scan_anchor(TokenClass)
        if TokenClass is AliasToken:
            summary = (
                f"'*{echo(token.value)}' is a YAML alias, and {_WITHOUT} anchors or aliases: "
                f"{ALIAS_HINT}"
            )
        else:
            summary = (
                f"'&{echo(token.value)}' is a YAML anchor, and {_WITHOUT} anchors or aliases: "
                "write the value out where it is used, or inherit it with `over:` or a scene's "
                "defaults"
            )
        raise ProfileError("yaml-anchor", summary, token.start_mark, token.end_mark)

    def scan_tag(self) -> TagToken:
        """Read a tag, then refuse it where it is written."""
        token = super().scan_tag()
        handle, suffix = token.value
        shown = echo((handle or "") + suffix)
        summary = (
            f"'{shown}' is a YAML tag, and {_WITHOUT} tags: a value means what "
            "it says. Delete the tag, and quote the value if it is text"
        )
        raise ProfileError("yaml-tag", summary, token.start_mark, token.end_mark)

    def scan_flow_scalar_non_spaces(self, double: bool, start_mark: Mark) -> list[str]:
        """Read a run of a quoted scalar, refusing an escape past the last character.

        PyYAML asks `chr` for whatever eight hexadecimal digits say, without looking.
        """
        try:
            return super().scan_flow_scalar_non_spaces(double, start_mark)
        # Python 3.12 says `OverflowError` for one past a C `int`, from `\U80000000` up.
        except (ValueError, OverflowError) as exc:
            raise ScannerError(
                "while scanning a double-quoted scalar",
                start_mark,
                "found an escape past U+10FFFF, which names no character",
                self.get_mark(),
            ) from exc

    def scan_to_next_token(self) -> None:
        """Skip to the next token, and refuse a tab found where one would start.

        PyYAML refuses it too, as "found character that cannot start any token", which
        tells nobody that the fix is to press space instead.
        """
        super().scan_to_next_token()
        if self.peek() != "\t":
            return
        start = self.get_mark()
        length = 1
        while self.peek(length) == "\t":
            length += 1
        before = self.buffer[self.pointer - self.column : self.pointer]
        if before.strip(" "):
            summary = (
                f"line {start.line + 1} has a tab at column {start.column + 1}, and outside "
                "quotes YAML separates with spaces only: replace the tab with spaces"
            )
        else:
            summary = (
                f"line {start.line + 1} is indented with a tab, and YAML indents with spaces "
                "only: replace the tab with spaces"
            )
        self.forward(length)
        raise ProfileError("syntax", summary, start, self.get_mark())


class _ProfileComposer(Composer):
    """PyYAML's composer, refusing a merge key and a key that is not a scalar."""

    def compose_node(self, parent: Node | None, index: Node | int | None) -> Node:
        """Compose a node; if it is a mapping's key, refuse one the profile does not allow.

        A key is composed with no index, which is how it is told from a value: the index is
        a list item's number, the key's node for a mapping's value, and `None` for a key or
        the document.
        """
        node = super().compose_node(parent, index)
        if not isinstance(parent, MappingNode) or index is not None:
            return node
        if not isinstance(node, ScalarNode):
            raise ProfileError(
                "syntax",
                "a key is a name, and this one is a list or a mapping: write a name, quoted "
                "if need be",
                node.start_mark,
                node.end_mark,
            )
        if node.value == "<<" and node.style is None:
            raise ProfileError(
                "yaml-merge-key",
                f"'<<' is a YAML merge key, and {_WITHOUT} merge keys: write the keys out, or "
                "inherit them with `over:` or a scene's defaults",
                node.start_mark,
                node.end_mark,
            )
        return node


class _ProfileConstructor(SafeConstructor):
    """Builds what the profile's resolver typed, and nothing else.

    Its table of constructors starts empty: a tag is refused before anything is built,
    and the resolver yields only these seven, so PyYAML's timestamps, sets and binaries
    cannot be reached even by mistake.
    """

    yaml_constructors: ClassVar[dict[str | None, Any]]

    def construct_mapping(self, node: MappingNode, deep: bool = False) -> dict[Hashable, Any]:
        """A mapping, every key the text it was written as, none of them twice."""
        mapping: dict[Hashable, Any] = {}
        seen: dict[str, Node] = {}
        for key_node, value_node in node.value:
            # The profile's composer refused every key that is not a scalar, and a merge
            # key; libyaml's did not, so the fast reader hands the document back for them.
            if not isinstance(key_node, ScalarNode) or (
                key_node.value == "<<" and not key_node.style
            ):
                raise _NotFast
            key = str(key_node.value)
            first = seen.setdefault(key, key_node)
            if first is not key_node:
                raise DuplicateKeyError(key, first, key_node)
            mapping[key] = self.construct_object(value_node, deep=deep)
        return mapping

    def construct_written_int(self, node: ScalarNode) -> WrittenInt:
        """An integer, remembering how it was written."""
        try:
            value = int(node.value)
        except ValueError as exc:
            # Python reads no integer of more than 4300 digits.
            raise ProfileError(
                "syntax",
                f"the number on line {node.start_mark.line + 1} has more digits than a "
                "number can have: quote it if it is text",
                node.start_mark,
                node.end_mark,
            ) from exc
        return WrittenInt(value, node.value)

    def construct_written_float(self, node: ScalarNode) -> WrittenFloat:
        """A float, remembering how it was written."""
        return WrittenFloat(float(node.value), node.value)


# The whole table, written out: `add_constructor`'s stubs accept only PyYAML's own loaders.
_ProfileConstructor.yaml_constructors = {
    "tag:yaml.org,2002:str": SafeConstructor.construct_yaml_str,
    "tag:yaml.org,2002:seq": SafeConstructor.construct_yaml_seq,
    "tag:yaml.org,2002:map": SafeConstructor.construct_yaml_map,
    NULL_TAG: SafeConstructor.construct_yaml_null,
    BOOL_TAG: SafeConstructor.construct_yaml_bool,
    INT_TAG: _ProfileConstructor.construct_written_int,
    FLOAT_TAG: _ProfileConstructor.construct_written_float,
}


class _ProfileLoader(
    _ProfileScanner, Parser, _ProfileComposer, _ProfileConstructor, ProfileResolver
):
    """PyYAML's loader, assembled from the profile's parts as `SafeLoader` is from its own."""

    def __init__(self, stream: str) -> None:
        """Set up every stage on one stream, as PyYAML's own loaders do."""
        Reader.__init__(self, stream)
        Scanner.__init__(self)
        Parser.__init__(self)
        Composer.__init__(self)
        SafeConstructor.__init__(self)
        BaseResolver.__init__(self)


#: How a document that is JSON opens: an object with a quoted key, past white space and a
#: byte order mark. A YAML flow mapping, `{cast: ...}`, quotes no key, so is still YAML.
OPENS_AS_JSON = re.compile('\ufeff?[ \t\n\r]*\\{[ \t\n\r]*["}]')


def is_json(text: str) -> bool:
    r"""Whether a document's text is JSON: an object opened with a quoted key, or empty.

    Example:
        >>> from scenet.safe_yaml import is_json
        >>> is_json('{"cast": {}}'), is_json('\t{\n\t"cast": {}}'), is_json("{}")
        (True, True, True)
        >>> is_json("{cast: {}}"), is_json("cast: {}")
        (False, False)
    """
    return OPENS_AS_JSON.match(text) is not None


#: The extension of a document, or a file one names, that is JSON whatever it opens with.
JSON_SUFFIX = ".json"


def is_json_file(path: object) -> bool:
    """Whether a document's file, or a path it writes, ends in `.json`.

    Example:
        >>> from pathlib import Path
        >>> from scenet.safe_yaml import is_json_file
        >>> is_json_file(Path("a.panel.json")), is_json_file("pip.puppet.JSON"), is_json_file(None)
        (True, True, False)
    """
    return path is not None and str(path).lower().endswith(JSON_SUFFIX)


def carrier(text: str, *, as_json: bool = False) -> str:
    """Which syntax a document is read in, `JSON` or `YAML`, for a message.

    Example:
        >>> from scenet.safe_yaml import carrier
        >>> carrier('{"cast": {}}'), carrier("cast: {}"), carrier("cast: {}", as_json=True)
        ('JSON', 'YAML', 'JSON')
    """
    return "JSON" if as_json or is_json(text) else "YAML"


class _NotFast(yaml.YAMLError):
    """Something libyaml read that the profile refuses: read it again, the profile's way."""


def _fast_loader() -> Any:  # noqa: ANN401 -- a class built from libyaml's, untyped
    """The parser and composer of libyaml, with the profile's resolver and constructor.

    PyYAML's own scanner reads a character at a time, in Python: a line of a megabyte, or a
    scene of ten thousand panels, took a second to read before anything checked it.
    libyaml reads the same YAML; the profile's types are still the resolver's, and its
    values the constructor's. `None` when PyYAML was built without libyaml.
    """
    try:
        parser: Any = importlib.import_module("yaml._yaml").CParser
    except (ImportError, AttributeError):  # pragma: no cover -- PyYAML built without libyaml
        return None

    def set_up(self: Any, stream: str) -> None:  # noqa: ANN401 -- the class built here
        parser.__init__(self, stream)
        SafeConstructor.__init__(self)
        BaseResolver.__init__(self)

    return type("_FastLoader", (parser, _ProfileConstructor, ProfileResolver), {"__init__": set_up})


#: The fast loader's class, or `None` without libyaml.
_FastLoader: Any = _fast_loader()


#: How deep the fast reader reads; a document nested deeper, which no panel is, is read the
#: profile's way, which refuses one nested past what it can follow.
_FAST_DEPTH = 64


def _deeper_than(node: Node, depth: int) -> bool:
    """Whether a node tree is nested more than `depth` levels deep, walked without recursion."""
    stack = [(node, 0)]
    while stack:
        current, level = stack.pop()
        if level > depth:
            return True
        if isinstance(current, MappingNode):
            stack.extend((value, level + 1) for _, value in current.value)
        elif isinstance(current, yaml.SequenceNode):
            stack.extend((item, level + 1) for item in current.value)
    return False


def _load_fast(text: str) -> tuple[bool, object]:
    """The document, read by libyaml, and whether it could be: the profile refuses nothing.

    A tab, a tag, an anchor, an alias, a merge key, a key that is not a scalar, a key
    written twice, or anything libyaml cannot read: each goes back to the profile's own
    reader, which refuses it in its own words, where it is written.
    """
    if _FastLoader is None or "\t" in text:
        return False, None
    try:
        for event in yaml.parse(text, Loader=_FastLoader):
            if isinstance(event, yaml.AliasEvent) or getattr(event, "anchor", None) is not None:
                return False, None
            if getattr(event, "tag", None) is not None:
                return False, None
        loader = _FastLoader(text)
        try:
            node = loader.get_single_node()
            # The profile's reader refuses a document nested past what it can follow, and
            # libyaml's would read it: so a deep one is read the profile's way.
            if node is None or _deeper_than(node, _FAST_DEPTH):
                return False, None
            return True, loader.construct_document(node)
        finally:
            loader.dispose()
    except (yaml.YAMLError, RecursionError):
        return False, None


#: Half of a surrogate pair: a Python `str` holds it, no UTF-8 does, and PyYAML's C loader,
#: which encodes the text, raised `UnicodeEncodeError` over it.
_HALF_A_PAIR = re.compile(r"[\ud800-\udfff]")


def _refuse_half_a_pair(text: str, *, as_json: bool) -> None:
    """Refuse a surrogate written in the text itself, where it is written.

    Raises:
        ProfileError: Rule `syntax`, at the first one.
    """
    found = _HALF_A_PAIR.search(text)
    if found is None:
        return
    index = found.start()
    # Lines as the reader of each counts them: JSON ends one at fewer characters than YAML.
    ends = r"\r\n|\r|\n" if as_json else r"\r\n|[\r\n\x85\u2028\u2029]"
    before = re.split(ends, text[:index])
    line, column = len(before) - 1, len(before[-1])
    raise ProfileError(
        "syntax",
        f"the text holds U+{ord(found.group()):04X}, half of a surrogate pair, which no "
        "UTF-8 file can hold; delete it",
        yaml.Mark("<unicode string>", index, line, column, None, index),
        yaml.Mark("<unicode string>", index + 1, line, column + 1, None, index + 1),
    )


def load(text: str, *, as_json: bool = False) -> object:
    r"""Parse a Scenet YAML document, or a Scenet JSON one.

    A document whose text opens a JSON object, or that `as_json` says is JSON -- a file
    that ends in `.json` -- is read by `scenet.safe_json.load`, into the same data
    model.

    Args:
        text: The YAML source.
        as_json: Read it as JSON whatever it opens with.

    Returns:
        The parsed document, or `None` for an empty one. Typed as `object`, which is what
        an untrusted document is: every caller checks its shape before using it.

    Raises:
        ProfileError: Half of a surrogate pair, a tag, an anchor, an alias, a merge key, a key
            that is not a scalar, or a tab where a token would start; or, as a
            :class:`DuplicateKeyError`, a key written twice in one mapping.
        NestingError: The document is nested too deeply to parse.
        yaml.YAMLError: The text is not valid YAML for any other reason.

    Example:
        >>> from scenet.safe_yaml import DuplicateKeyError, load
        >>> load("cast: {no: {reference: alice}}\nscript: [{say: {by: no, text: No}}]")
        {'cast': {'no': {'reference': 'alice'}}, 'script': [{'say': {'by': 'no', 'text': 'No'}}]}
        >>> try:
        ...     load("cast:\n  alice: {}\n  alice: {}\n")
        ... except DuplicateKeyError as exc:
        ...     print(exc.key, exc.first_line, exc.line)
        alice 2 3
    """
    as_json = as_json or is_json(text)
    _refuse_half_a_pair(text, as_json=as_json)
    if as_json:
        from scenet.safe_json import load as load_json  # noqa: PLC0415 -- it imports this

        return load_json(text)
    fast, data = _load_fast(text)
    if fast:
        return data
    loader = _ProfileLoader(text)
    try:
        return loader.get_single_data()
    except RecursionError as exc:
        raise NestingError from exc
    finally:
        loader.dispose()


class _AsWritten(Emitter, Serializer, SafeRepresenter, ProfileResolver):
    """PyYAML's safe dumper, deciding what to quote by the profile's own resolver."""

    def __init__(self, stream: IO[str], **options: Any) -> None:  # noqa: ANN401 -- PyYAML's
        """Set up every stage on one stream, as PyYAML's own dumpers do."""
        Emitter.__init__(self, stream, allow_unicode=True, width=options.get("width"))
        Serializer.__init__(self)
        SafeRepresenter.__init__(self, default_flow_style=False, sort_keys=False)
        ProfileResolver.__init__(self)


def _text(dumper: SafeRepresenter, data: str) -> ScalarNode:
    """Text, unquoted wherever Scenet YAML reads it back as text: `No`, but `'1984'`.

    The dumper resolves as the profile does, so what would read back as a number, a flag
    or no value -- `1984`, `true`, `null` -- is quoted, and the rest is not.
    """
    return dumper.represent_scalar(STR_TAG, data)


def _source(dumper: SafeRepresenter, data: "WrittenInt | WrittenFloat") -> ScalarNode:
    """A number read from a document, written back as it was written: `1.50`, not `1.5`."""
    return dumper.represent_scalar(INT_TAG if isinstance(data, int) else FLOAT_TAG, data.source)


_AsWritten.add_representer(str, _text)
_AsWritten.add_representer(WrittenInt, _source)
_AsWritten.add_representer(WrittenFloat, _source)


def dump(document: object) -> str:
    r"""A document as Scenet YAML, in block style, in the order it was written.

    What `scenet convert --to yaml` writes. Text is quoted only where it would otherwise be
    read as something else, and a number is written as it was read.

    Example:
        >>> from scenet.safe_yaml import WrittenFloat, dump, load
        >>> print(
        ...     dump({"cast": {"no": {"reference": "alice"}}, "text": WrittenFloat(1.5, "1.50")}),
        ...     end="",
        ... )
        cast:
          no:
            reference: alice
        text: 1.50
        >>> load(dump({"by": "null", "text": "No"}))
        {'by': 'null', 'text': 'No'}
    """
    return yaml.dump(document, Dumper=_AsWritten, width=100)


def describe(error: yaml.YAMLError) -> str:
    """What a syntax error is, in Scenet's words, and for the common ones what to write.

    PyYAML's own text is about scanners and flow nodes, repeats the position the finding
    already carries, and names a `<unicode string>` that is no file. So a syntax error is
    said afresh from what the parser found: a `:` inside unquoted dialogue (the likeliest
    mistake, `text: Wait: what?`), a bracket or a quote never closed, a line indented to
    line up with nothing, a `*` that opened an alias. Where the parser's complaint is one
    this does not know, the message still says that the text is not valid and what to
    check, and never quotes the parser.

    An error that is not the parser's -- a repeated key, a JSON error -- is already worded
    and comes back as it is.

    Args:
        error: What the parser raised.

    Returns:
        A message for the author. It does not repeat the line and column, which the finding
        carries, except to point at an earlier line (where a bracket was opened).

    Example:
        >>> import yaml
        >>> from scenet.safe_yaml import describe, load
        >>> try:
        ...     load("text: Wait: what?")
        ... except yaml.YAMLError as exc:
        ...     'text: "Wait: what?"' in describe(exc)
        True
    """
    if not isinstance(error, (ScannerError, ParserError, ComposerError)):
        return _not_the_parsers(error)
    return _parser_message(error)


def _not_the_parsers(error: yaml.YAMLError) -> str:
    """What is not a scanner's or a parser's complaint: a refusal, a bad character, JSON's."""
    if isinstance(error, ProfileError):
        return error.summary
    if isinstance(error, ReaderError):
        if isinstance(error.character, int):
            return f"the text holds a character a document may not hold (U+{error.character:04X})"
        return "the text holds a character a document may not hold"
    # JSON's own error: what it found, without the dump of the line and a caret that
    # `str` adds, because the finding carries the place.
    problem = getattr(error, "problem", None)
    return problem if isinstance(problem, str) and problem else str(error)


def _parser_message(error: yaml.YAMLError) -> str:
    """A scanner's or a parser's complaint, said by what the characters at its mark prove."""
    context = str(getattr(error, "context", "") or "")
    problem = str(getattr(error, "problem", "") or "")
    mark: Mark | None = getattr(error, "problem_mark", None)
    opened: Mark | None = getattr(error, "context_mark", None)
    found = _found(problem)
    # Each branch says what it says only where the characters at the mark prove it; where
    # they do not, the answer is the generic sentence, which claims nothing (#368).
    if "scanning an alias" in context:
        return ALIAS_HINT
    if problem.startswith("expected <block end>"):
        return _indentation_hint(error) or _block_end_hint(found, mark)
    if "mapping values are not allowed" in problem or (
        found == ":" and problem.startswith("expected ','")
    ):
        return _colon_hint(mark) or _generic(context, opened)
    if "quoted scalar" in context:
        return _quote_hint(problem, context, opened)
    return _other_hint(problem, context, found, mark, opened)


def _other_hint(
    problem: str, context: str, found: str, mark: Mark | None, opened: Mark | None
) -> str:
    """The complaints about a flow collection, a missing value, or anything else."""
    if problem.startswith("expected ','"):
        return _flow_hint(context, found, mark, opened)
    if problem.startswith("expected the node content"):
        return _missing_hint(context, found, mark)
    return _problem_hint(problem, context, opened)


def _found(problem: str) -> str:
    """The token the parser says it found, as `]`, `<scalar>` or `<stream end>`; else `""`."""
    match = re.search(r"(?:found|got) '(.+)'$", problem)
    return match.group(1) if match else ""


#: What the parser counts as the end of a line: so does every place that finds a mark's line.
_LINE_END = re.compile("\r\n|[\r\n\x85\u2028\u2029]")

#: The characters that end a line, one at a time: what may come right before a token that
#: starts a line.
_BREAKS = ("\n", "\r", "\x85", "\u2028", "\u2029")


def _lines(text: str) -> list[str]:
    r"""The lines of a document as the parser counts them, without their line ends.

    A document written on Windows ends its lines with `\r\n`, and a mark's line is the
    parser's count: splitting on `\n` alone leaves a `\r` at the end of each line, which is
    neither text nor a space to the checks that read the end of a line.
    """
    return _LINE_END.split(text)


def _document(mark: Mark | None) -> str | None:
    """The document a mark points into, without the sentinel the reader appends."""
    buffer = getattr(mark, "buffer", None)
    return buffer.rstrip("\0") if isinstance(buffer, str) else None


def _previous(mark: Mark | None) -> str:
    """The last character that is not a space before the mark on its own line, or `""`."""
    text = _document(mark)
    if mark is None or text is None:
        return ""
    lines = _lines(text)
    if mark.line >= len(lines):
        return ""
    return lines[mark.line][: mark.column].rstrip()[-1:]


def _block_end_hint(found: str, mark: Mark | None) -> str:
    """A block that ends at a token that does not belong: said only for what the token is."""
    if found == "<scalar>":
        return _after(mark, flow=False) or _GENERIC
    if found in ("]", "}"):
        return _never_opened(found)
    if found == "-":
        return _LIST_AFTER_KEYS
    if found == "?":
        return _KEY_AFTER_LIST
    return _GENERIC


_QUOTED_VALUE = {
    "'": re.compile(r"'(?:[^']|'')*'"),
    '"': re.compile(r'"(?:[^"\\]|\\.)*"'),
}

#: A `word:` that starts a pair, and a run of text with no space and none of one quote.
_PAIR_KEY = re.compile(r"[^\s,:{}\[\]'\"]+:(?=\s|$)")
_RUN = {"'": re.compile(r"[^\s']+"), '"': re.compile(r'[^\s"]+')}


def _quoted_value_end(text: str, start: int, quote: str) -> int | None:
    """Where the quoted value that starts at `start` ends, or `None` if it is not one.

    It is one only if it closes, and what follows is a space, a `,`, a closer or the end.
    """
    found = _QUOTED_VALUE[quote].match(text, start)
    if found is None or (found.end() < len(text) and text[found.end()] not in " \t,]}"):
        return None
    return found.end()


def _stray_quote(rest: str, quote: str) -> bool:
    """Whether the text after a closing quote holds another quote that is not a value's own.

    A quote that opens a value after `word: ` and closes it again before a space, a `,` or a
    closer is the next pair's. One anywhere else is part of the text the first quote cut
    short -- `l'homme: 'oui''` -- so the first quote was the stray. A ` #` after the pairs
    starts a comment, which holds what it likes -- unless the line ends with the quote, when
    the ` #` is as likely text (`'l'homme: le #1'`).
    """
    comments = not rest.rstrip().rstrip("]}, ").endswith(quote)
    run = _RUN[quote]
    pos, end, value_start = 0, len(rest), False
    while pos < end:
        char = rest[pos]
        if char in " \t":
            pos += 1
            if comments and rest[pos : pos + 1] == "#":
                return False
        elif char == quote:
            closed = _quoted_value_end(rest, pos, quote) if value_start else None
            if closed is None:
                return True
            pos, value_start = closed, False
        else:
            pair = _PAIR_KEY.match(rest, pos)
            if pair is not None:
                pos, value_start = pair.end(), True
            else:
                found = run.match(rest, pos)
                pos = found.end() if found is not None else pos + 1
                value_start = False
    return False


_KEY_AHEAD = re.compile(r"[^\s,:{}\[\]'\"]+:(\s|$|[,}\]])")


def _after(mark: Mark | None, *, flow: bool) -> str | None:
    """What stray text means by the character just before it: a quote, or a finished bracket.

    Text that opens with `word:` after a quote that closed properly is not a quote to double:
    in a flow mapping a `,` is missing before it, or all of it is one piece of text.
    """
    previous = _previous(mark)
    rest = _rest(mark)
    key = _KEY_AHEAD.match(rest)
    # What follows is either more of the text that a stray quote cut short -- an apostrophe, or
    # a quote inside the text, which is the case for doubling it -- or the next pair, which
    # has its own line or lost its comma. A quote that is a quoted value of its own, after
    # a `word:`, belongs to the pair; any other is one more stray (`_stray_quote`).
    if previous in ("'", '"') and key is not None and not _stray_quote(rest, previous):
        word = echo(key.group(0).rstrip(",}] \t").rstrip(":"))
        if flow:
            return (
                f"a `,` may be missing before `{word}:`, or all of it is one piece of text: "
                "add the comma, or put the whole value in one pair of quotes"
            )
        line = echo(rest.rstrip())
        return (
            f"more text follows the closing quote: put `{line}` on a line of its own, or put "
            "the whole value in one pair of quotes"
        )
    item = _QUOTED_VALUE.get(previous)
    if (
        flow
        and item is not None
        and key is None
        and _quoted_value_end(rest, 0, previous) is not None
    ):
        # `['x' 'y']`: a second quoted item, with no comma before it.
        first = item.match(rest)
        shown = echo(first.group()) if first is not None else ""
        return (
            f"a `,` may be missing before `{shown}`, or all of it is one piece of text: add "
            "the comma, or put the whole value in one pair of quotes"
        )
    if previous in ("'", '"'):
        return _QUOTE_CLOSED
    if previous in ("]", "}"):
        return (
            f"more text follows the `{previous}` that ends a value. Separate items with a "
            "comma, or if it is all one piece of text put the whole value in quotes"
        )
    return None


#: How much of the document a message repeats; a longer piece is cut and ends in `...`.
_ECHO_LIMIT = 80


def echo(text: str) -> str:
    r"""Document text for a message, cut to `_ECHO_LIMIT` characters (not bytes).

    The one cut every message that repeats what an author wrote goes through: a YAML error, an
    unknown key, an entry of `Diagnostic.allowed` over MCP and SARIF.

    A control character, a line or paragraph separator, a bidirectional control and half of a
    surrogate pair are written out (`\n`, `\x1b`, `\u2028`, `\u202e`, `\ud800`), so that what
    an author wrote can never end a line of a message, forge the line of another finding, move
    a terminal's cursor or reorder how a line reads, and always prints. Other format characters,
    such as the joiner of an emoji, are left as they are. What is written out counts for its
    length, and the cut never falls inside it.

    The cut never falls inside a character that is written as several: it backs up past a
    combining mark, a joiner or a modifier, so `e` and its accent, or a family emoji, are
    shown whole or not at all.
    """
    return _cut(text)


def echo_quoted(value: object, quote: Callable[[object], str] = repr) -> str:
    r"""A value of the document's in quotes, as `echo` shows text: cut at the same length.

    The cut never falls inside an escape the quoting wrote, so `\x1b` is shown whole or not
    at all. The quoting comes first, because `echo` writes a control character out itself, and
    quoting what it wrote would escape it twice.

    Args:
        value: What the document holds.
        quote: How it is quoted: as Python writes it, or `json.dumps`.

    Example:
        >>> from scenet.safe_yaml import echo_quoted
        >>> echo_quoted("old man")
        "'old man'"
    """
    return _cut(found.group() for found in _ESCAPED.finditer(quote(value)))


#: The characters of a quoted text, each escape as one: a pair of surrogates, which JSON
#: writes a character past U+FFFF as, a code point, or a backslash and what it escapes.
_ESCAPED = re.compile(
    r"\\u[dD][89abAB][0-9a-fA-F]{2}\\u[dD][c-fC-F][0-9a-fA-F]{2}"
    r"|\\x[0-9a-fA-F]{2}|\\u[0-9a-fA-F]{4}|\\U[0-9a-fA-F]{8}|\\.|.",
    re.DOTALL,
)


def _cut(pieces: Iterable[str]) -> str:
    """The pieces of a text, written out and cut as `echo` says, none of them cut inside."""
    units: list[str] = []
    starts: set[int] = set()
    length = 0
    for piece in pieces:
        starts.add(length)
        unit = piece if len(piece) > 1 else _written_out(piece)
        units.append(unit)
        length += len(unit)
        if length > _ECHO_LIMIT:
            break
    else:
        return "".join(units)
    shown = "".join(units)
    # The last place to cut at, or none. From a range, so that no slip in it can loop for ever.
    ends = range(_ECHO_LIMIT, 0, -1)
    cut = next((at for at in ends if at in starts and not _continues(shown, at)), 0)
    # A run of nothing but marks has no place to cut cleanly: cut it where it is.
    return shown[: cut or max(start for start in starts if start <= _ECHO_LIMIT)] + "..."


#: How many names a message lists, and how many characters of them: a list longer in either
#: ends in how many more there are.
_NAMED_LIMIT = 20
_LIST_LIMIT = 5 * _ECHO_LIMIT


def echo_few(names: Iterable[str], cut: Callable[[str], str] = echo) -> list[str]:
    """Names of the document's for a message to join: a few, then how many more.

    Twenty at most, and no more than 400 characters of them, each cut as `echo` cuts it: so a
    message is no longer for a document's having more panels or actors, or longer names.
    `cut` is how each is cut, `echo_quoted` for one to show in quotes.

    Example:
        >>> from scenet.safe_yaml import echo_few
        >>> ", ".join(echo_few(["one", "two"]))
        'one, two'
        >>> echo_few(str(number) for number in range(1000))[-2:]
        ['19', 'and 980 more']
    """
    every = list(names)
    shown: list[str] = []
    length = 0
    for name in every[:_NAMED_LIMIT]:
        said = cut(name)
        length += len(said)
        if length > _LIST_LIMIT:
            break
        shown.append(said)
    left = len(every) - len(shown)
    return [*shown, f"and {left} more"] if left else shown


def echo_names(names: Iterable[str]) -> str:
    """The names a document could have written, sorted, as a message says them.

    Example:
        >>> from scenet.safe_yaml import echo_names
        >>> echo_names({"bob", "alice"})
        "['alice', 'bob']"
    """
    return f"[{', '.join(echo_few(sorted(names), echo_quoted))}]"


#: The bidirectional controls, which reorder how a line of text reads.
_BIDI = frozenset("\u200e\u200f\u061c\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")


def _written_out(char: str) -> str:
    """The character, or the escape that writes it out if it is not safe to print."""
    if char in _BIDI or unicodedata.category(char) in {"Cc", "Cs", "Zl", "Zp"}:
        return char.encode("unicode_escape").decode("ascii")
    return char


def _continues(text: str, index: int) -> bool:
    """Whether the character at `index` belongs to the one before it.

    A combining mark, a joiner or what a joiner joins, a modifier, the second half of a flag
    (two regional indicators), a tag character of a flag of a region, and a Hangul jamo that
    follows the one that starts its syllable.
    """
    char = text[index]
    code = ord(char)
    if (
        unicodedata.combining(char) != 0
        or unicodedata.category(char) in ("Mn", "Me", "Mc")
        or char in _JOINERS
        or 0x1F3FB <= code <= 0x1F3FF  # skin tone
        or 0xE0020 <= code <= 0xE007F  # tags
        or 0x1160 <= code <= 0x11FF  # Hangul medial and trailing jamo
        or text[index - 1] == _ZWJ
    ):
        return True
    if 0x1F1E6 <= code <= 0x1F1FF:
        run = 0
        while index - run > 0 and 0x1F1E6 <= ord(text[index - run - 1]) <= 0x1F1FF:
            run += 1
        return run % 2 == 1
    return False


_ZWJ = "\u200d"
_JOINERS = (_ZWJ, "\u200c")


def _rest(mark: Mark | None) -> str:
    """The text from the mark to the end of its line."""
    text = _document(mark)
    if mark is None or text is None:
        return ""
    lines = _lines(text)
    return lines[mark.line][mark.column :] if mark.line < len(lines) else ""


def _never_opened(closer: str) -> str:
    return (
        f"this `{closer}` closes a bracket that was never opened: remove it, or put the "
        "whole value in quotes if it is text"
    )


def _flow_hint(context: str, found: str, mark: Mark | None, opened: Mark | None) -> str:
    """A bracket that stops at a token that is neither a `,` nor its own closer."""
    brace, closer = ("[", "]") if "sequence" in context else ("{", "}")
    if found == "<stream end>":
        return f"the `{brace}` opened{_at(opened)} is never closed: add the matching `{closer}`"
    if found in ("]", "}") and found != closer:
        return _wrong_closer(found, brace, opened)
    if found == "<scalar>":
        return _after(mark, flow=True) or _generic(context, opened)
    return _generic(context, opened)


def _wrong_closer(found: str, brace: str, opened: Mark | None) -> str:
    closer = "]" if brace == "[" else "}"
    return (
        f"this `{found}` does not match the `{brace}` opened{_at(opened)}: "
        f"a `{brace}` is closed with `{closer}`"
    )


def _missing_hint(context: str, found: str, mark: Mark | None) -> str:
    """A value the parser expected and did not find: the text ended, or a token cannot be one."""
    flow = "flow" in context
    if flow and found == "<stream end>":
        return "the text ends inside a `[` or `{` that is never closed: add the matching `]` or `}`"
    if flow and found == ",":
        return (
            "a value is missing before this `,`: two commas in a row, or one straight after "
            "`[` or `{`"
        )
    if found in ("]", "}"):
        return _closer_hint(found, flow, mark)
    if flow and len(found) == 1:
        return (
            f"a value is expected here, but `{found}` cannot start one: write the value, or "
            "put the text in quotes"
        )
    return _GENERIC


def _closer_hint(found: str, flow: bool, mark: Mark | None) -> str:
    """A closer where a value should be: with nothing open, or the wrong kind for what is."""
    if not flow:
        return _never_opened(found)
    opener = _open_bracket(mark)
    if opener is not None and opener[0] != ("[" if found == "]" else "{"):
        return _wrong_closer(found, opener[0], opener[1])
    return (
        f"this `{found}` does not match the bracket that is open: a `[` is closed with "
        "`]` and a `{` with `}`"
    )


def _open_bracket(mark: Mark | None) -> tuple[str, Mark] | None:
    """The innermost flow bracket still open at a mark, found by reading the text before it.

    Quotes and comments are skipped, and a bracket counts only where a flow collection may
    start -- after a `:`, a `-`, a `,`, another bracket or the start of a line -- so a bracket
    inside a plain line of dialogue is not one. `None` when nothing proves one.
    """
    text = _document(mark)
    if mark is None or text is None:
        return None
    stack: list[int] = []
    quote = ""
    index = 0
    last = ""  # the last character that is not a space or a tab, kept as the loop goes
    end = min(mark.index, len(text))
    while index < end:
        char = text[index]
        before = last
        last = last if char in " \t" else char
        adjacent = text[index - 1 : index] if index else ""
        if quote:
            if char == "\\" and quote == '"':
                index += 1
            elif char == quote:
                if quote == "'" and text[index + 1 : index + 2] == "'":
                    index += 1
                else:
                    quote = ""
        elif char in "'\"" and adjacent in ("", " ", "\t", *_BREAKS, "[", "{", ","):
            quote = char
        elif char == "#" and adjacent in ("", " ", "\t", *_BREAKS):
            newline = _LINE_END.search(text, index)
            index = len(text) if newline is None else newline.start()
        elif char in "[{" and before in ("", *_BREAKS, ":", "-", ",", "[", "{", "?"):
            stack.append(index)
        elif char in "]}" and stack:
            stack.pop()
        index += 1
    if not stack:
        return None
    start = stack[-1]
    # The line and column are the parser's, which counts every kind of line end.
    ends = [match.end() for match in _LINE_END.finditer(text, 0, start)]
    line, column = len(ends), start - (ends[-1] if ends else 0)
    return text[start], Mark(mark.name, start, line, column, mark.buffer, mark.pointer)


def _quote_hint(problem: str, context: str, opened: Mark | None) -> str:
    """A quoted value that never ends, or an escape that is none."""
    if "escape" in problem:
        return _ESCAPE
    quote = _character(opened)
    if quote and "end of stream" in problem:
        return (
            f"the {_QUOTES[quote]} opened{_at(opened)} is never closed: "
            f"end the value with another {quote}"
        )
    return _generic(context, opened)


def _problem_hint(problem: str, context: str, opened: Mark | None) -> str:
    """What the rest of the parser's complaints come to, and never its words."""
    found = re.match(r"found character '(.)' that cannot start any token", problem)
    if found is not None:
        char = found.group(1)
        shown = '"`"' if char == "`" else f"`{char}`"
        return f"{shown} cannot start unquoted text. Put the whole value in quotes"
    if problem.startswith("could not find expected ':'") and opened is not None:
        if _character(opened):
            return (
                f"line {opened.line + 1} starts with a `{_character(opened)}`, which starts a "
                "quoted key, and no `:` follows it: the quote was never closed, or does not "
                'belong there. Remove it, or write `"key": value`; quote the whole text if '
                "it is a value"
            )
        return (
            f"line {opened.line + 1} has text with no `:` after it. Every line is a "
            "`key: value` pair, or a `- ` list item; quote any text that holds a `:`"
        )
    for start, said in _PROBLEMS:
        if problem.startswith(start):
            return said
    return _generic(context, opened)


def _generic(context: str, opened: Mark | None) -> str:
    """The sentence that claims nothing, with the one fact the parser gave when it gave one."""
    if opened is not None and "flow" in context:
        brace, closer = ("[", "]") if "sequence" in context else ("{", "}")
        return (
            f"this is not valid YAML inside the `{brace}` opened{_at(opened)}, which is still "
            f"open here: check that items are separated by commas, that the `{closer}` comes "
            "where it should, and quote any text that holds a `:` or a `,`"
        )
    return _GENERIC


#: What the common parser complaints come to, by how they begin.
_PROBLEMS = (
    (
        "could not find expected ':'",
        "a key needs a `:` after it. Write `key: value`, and quote any text that holds a `:`",
    ),
    (
        "did not find expected key",
        "this line is not a `key: value` pair, or starts further in or out than the lines "
        "around it: check where it starts, and quote any earlier value that holds a `:`",
    ),
    (
        "did not find expected '-' indicator",
        "a list item starts with `- `: line this up with the items above it",
    ),
    (
        "did not find expected whitespace or line break",
        "a quoted value must be followed by a space, a comma or the end of the line",
    ),
)

_GENERIC = (
    "this is not valid YAML: check that every quote and bracket is closed, that each line "
    "starts where the lines it belongs with start, and quote any text that holds a `:`"
)

_QUOTE_CLOSED = (
    "a quoted value ends at its closing quote, and more text follows it here. To keep a quote "
    "inside the text, double it (`'It''s'` in single quotes) or wrap the value in the other "
    'kind of quote (`"It\'s"`)'
)

_LIST_AFTER_KEYS = (
    "a `- ` list item follows `key: value` lines that start at the same place, and a list "
    "cannot sit among keys. Start it further in to put it under the key it belongs to, or "
    "write the key before it"
)

_KEY_AFTER_LIST = (
    "a `key: value` line follows `- ` list items that start at the same place, and a key "
    "cannot sit among list items. Start it further in to put it inside the last item, or "
    "further out to leave the list"
)

_ESCAPE = (
    "a backslash inside a double-quoted value starts an escape, and this one is not a valid "
    "one. Write `\\\\` for a backslash, or put the value in single quotes"
)

_QUOTES = {'"': "double quote", "'": "single quote"}


def _at(mark: Mark | None) -> str:
    """` at line N, column M`, or nothing where the parser gave no mark."""
    return "" if mark is None else f" at line {mark.line + 1}, column {mark.column + 1}"


def _character(mark: Mark | None) -> str:
    """The quote a mark points at, or `""` when it points at anything else."""
    text = _document(mark)
    if mark is None or text is None:
        return ""
    char = text[mark.index : mark.index + 1]
    return char if char in _QUOTES else ""


def _colon_hint(mark: Mark | None) -> str | None:
    """A `: ` inside unquoted text, said with the line rewritten as it should be written.

    `text: Wait: what?` is a key `text` whose value is `Wait`, followed by a second `:`
    that YAML cannot place. The fix is to quote everything after the first colon. The
    rewrite is shown only if the document, with it applied, reads at least past that line:
    otherwise the colon was not the whole trouble and the answer is `None`.
    """
    parts = _colon_parts(mark)
    text = _document(mark)
    if parts is None or mark is None or text is None:
        return None
    key, first, start, value, flow = parts
    quoted = "'" + value.replace("'", "''") + "'" if '"' in value else f'"{value}"'
    lines = _lines(text)
    line = lines[mark.line]
    lines[mark.line] = line[:start] + quoted + line[start + len(value) :]
    # Rebuilt from lines that have lost their ends, so it is joined with one kind, and the
    # parser counts the same lines in it.
    if not _reads_past("\n".join(lines), mark.line):
        return None
    # A rewrite too long to show whole is not shown; what is quoted is still said.
    example = f": {key}: {quoted}" if len(key) + len(quoted) <= _ECHO_LIMIT else ""
    if flow and len(first.split()) > 1:
        # `{reference: bob pose: x}`: a `,` missing before `pose:` reads just as well.
        return (
            f"a `,` may be missing before `{echo(first.split()[-1])}:`, or the text holds a "
            f"colon and needs quotes. Add the comma, or put the whole value in quotes{example}"
        )
    other = ""
    if not flow and re.search(r",\s+[^\s:,]+:(\s|$)", value):
        # `title: Staging, spelled: out` may be one text, or text and a key that lost its line.
        other = ". If what follows the comma is another key, put it on a line of its own"
    return (
        "a `:` followed by a space ends a key, so it cannot be part of unquoted text. "
        f"Put the whole value in quotes{example}{other}"
    )


def _colon_parts(mark: Mark | None) -> tuple[str, str, int, str, bool] | None:
    """The key, the text before the stray colon, where the value starts, the value, if in flow.

    In a flow collection the value starts after the nearest `key: ` before the colon and runs
    to the next `,` or closer; in a block it is the rest of the line after the key. `None`
    when the line holds no plain `key: value` before the colon, or the value is itself a
    piece of a mapping that quoting would swallow.
    """
    text = _document(mark)
    if mark is None or text is None:
        return None
    lines = _lines(text)
    if mark.line >= len(lines):
        return None
    line = lines[mark.line]
    before = line[: mark.column]
    # Only inside a bracket is a `, ` or a `{` a separator; in a block it is text.
    inside = _open_bracket(mark) is not None
    cut = max(before.rfind(", "), before.rfind("{"), before.rfind("[")) if inside else -1
    head = before[cut + 1 :].lstrip() if cut >= 0 else before.lstrip()
    after = line[mark.column + 1 :]
    tail = re.split(r"[,}\]]", after, maxsplit=1)[0] if cut >= 0 else after
    tail = re.split(r"\s#", tail, maxsplit=1)[0].rstrip()
    key, separator, first = head.removeprefix("- ").lstrip().partition(": ")
    if not separator or not key or not first or first[:1] in "'\"[{&!|>#*":
        return None
    start = mark.column - len(first)
    value = line[start : mark.column + 1 + len(tail)]
    if _holds_a_mapping(value, flow=cut >= 0):
        return None
    return key, first, start, value, cut >= 0


def _holds_a_mapping(value: str, *, flow: bool) -> bool:
    """Whether a value reads as part of a mapping, not as text.

    A closer with no opener, or in a flow collection another `key:` after a comma: quoting
    that would swallow the structure around it. In a block a comma separates nothing, so
    `Staging, spelled: out` is text with a colon in it.
    """
    return (
        value.count("]") > value.count("[")
        or value.count("}") > value.count("{")
        or (flow and re.search(r",\s+[^\s:,]+:(\s|$)", value) is not None)
    )


def _reads_past(text: str, line: int) -> bool:
    """Whether a document reads without error, or fails only on a later line than `line`."""
    try:
        load(text)
    except yaml.YAMLError as error:
        mark = getattr(error, "problem_mark", None)
        return mark is not None and mark.line > line
    return True


def _indentation_hint(error: yaml.YAMLError) -> str | None:
    r"""Where a line belongs, when the parser stopped at it and no open block above matches.

    A line indented a space too far or too short is the syntax error people make most by
    hand -- deleting the `#` of a commented line and leaving its space, say -- and PyYAML
    calls it "expected <block end>". Walking up from that line, a line further out than
    every line after it is a block still open there: those are the only places the line
    could line up. If it lines up with none, say how far in it is, and how far in the
    nearest of them is, a list item preferring a list item and a key a key.

    Example:
        >>> import yaml
        >>> from scenet.safe_yaml import _indentation_hint, load
        >>> try:
        ...     load("cast:\n  a: {x: 1}\n   b: {x: 2}\n")
        ... except yaml.YAMLError as exc:
        ...     _indentation_hint(exc).endswith("if it goes with line 2, indent it 2 spaces")
        True
    """
    mark = getattr(error, "problem_mark", None)
    buffer = getattr(mark, "buffer", None)
    problem = str(getattr(error, "problem", "") or "")
    if (
        mark is None
        or not isinstance(buffer, str)
        or not problem.startswith("expected <block end>")
    ):
        return None
    lines = _lines(buffer.rstrip("\0"))
    if mark.line >= len(lines):
        return None
    here = lines[mark.line]
    indent = len(here) - len(here.lstrip(" "))
    if mark.column != indent:
        return None  # the fault is in the line, not at where it starts
    item = _is_item(here)
    # Each open block: how far in it is, whether it is a list item, and its line.
    levels: list[tuple[int, bool, int]] = []
    ceiling = math.inf
    for index in range(mark.line - 1, -1, -1):
        line = lines[index]
        written = line.strip()
        if not written or written.startswith("#"):
            continue
        start = len(line) - len(line.lstrip(" "))
        if start >= ceiling:
            continue
        if _is_item(line) and written[1:].strip():
            # What follows the dash is a block of its own, as far in as it starts.
            inside = start + 1 + len(written[1:]) - len(written[1:].lstrip())
            if inside < ceiling:
                levels.append((inside, False, index + 1))
        levels.append((start, _is_item(line), index + 1))
        ceiling = start
    if not levels or any(level == indent for level, _, _ in levels):
        return None
    alike = [entry for entry in levels if entry[1] == item] or levels
    # `min` keeps the first of equals, and the list runs from the nearest line up.
    level, _, number = min(alike, key=lambda entry: abs(entry[0] - indent))
    where = "do not indent it" if level == 0 else f"indent it {level} {_spaces(level)}"
    return (
        f"line {mark.line + 1} is indented {indent} {_spaces(indent)}, which matches none of the "
        "blocks that are still open above it. YAML reads what belongs with what from "
        f"indentation alone: if it goes with line {number}, {where}"
    )


def _is_item(line: str) -> bool:
    """Whether a line opens a list item: a dash, then a space or nothing."""
    written = line.strip()
    return written == "-" or written.startswith("- ")


def _spaces(count: int) -> str:
    return "space" if count == 1 else "spaces"
