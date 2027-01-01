"""Where in the source a value came from.

`yaml.safe_load` returns values and throws away everything about where they were
written, which is fine for compiling and useless for reporting. `yaml.compose` parses
the same text into a *node* tree instead, and every node carries `start_mark` and
`end_mark`. So the document is composed a second time, purely to answer "where is
`script.0.say.by`?".

**`ruamel.yaml` is the library usually reached for here**, and its `.lc` line/column
marks would do the same job. It was not used: PyYAML is already a dependency and this
needs one function, so adding a second YAML implementation to the runtime -- and to the
licence gate -- would buy nothing.

Marks are 0-based; SARIF is 1-based. The conversion happens once, here, at the boundary.
"""

import functools
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

import yaml
from yaml.scanner import ScannerError

from scenet.safe_json import JSON_LINE_END
from scenet.safe_json import compose as compose_json
from scenet.safe_yaml import is_json
from scenet.steps import KEY, at_the_key

__all__ = ["KEY", "Position", "Region", "locate", "whole_line"]


@dataclass(frozen=True, slots=True, order=True)
class Position:
    r"""A one-based line and column, as SARIF and every editor count them.

    Attributes:
        line: One-based line number.
        column: One-based column number.

    Example:
        >>> import scenet
        >>> from scenet import Limits, Position, SourceError
        >>> try:
        ...     scenet.compile(
        ...         "panel: {size: [800, 600]}\ncast: {a: {reference: alice}, b: {reference: bob}}",
        ...         limits=Limits(actors_per_panel=1),
        ...     )
        ... except SourceError as exc:
        ...     start = exc.findings[0].region.start
        >>> isinstance(start, Position), start.line
        (True, 2)

    See Also:
        :class:`Region <scenet.frontends.positions.Region>`, a span from one to another.
    """

    line: int
    column: int


@dataclass(frozen=True, slots=True, order=True)
class Region:
    r"""A span of source, from `start` up to `end`.

    Attributes:
        start: Where the value begins.
        end: Where it ends. SARIF treats the end column as exclusive, which is also how
            PyYAML's end marks behave, so the two agree without adjustment.

    Example:
        >>> import scenet
        >>> from scenet import Limits, Region, SourceError
        >>> try:
        ...     scenet.compile(
        ...         "panel: {size: [800, 600]}\ncast: {a: {reference: alice}, b: {reference: bob}}",
        ...         limits=Limits(actors_per_panel=1),
        ...     )
        ... except SourceError as exc:
        ...     region = exc.findings[0].region
        >>> isinstance(region, Region), region.start.line
        (True, 2)

    See Also:
        :class:`Diagnostic <scenet.diagnostics.Diagnostic>`, the finding it places.
    """

    start: Position
    end: Position


#: Where a diagnostic points when nothing better is known. SARIF requires a region on
#: every result, and refusing to emit one would lose the finding entirely.
DOCUMENT_START = Region(start=Position(line=1, column=1), end=Position(line=1, column=2))


#: How many texts are kept once composed, the longest unused let go first. Two, so that a document
#: is composed once however many of its panels name a wrong file: it, and the file whose fault is
#: being placed. And no more, since a text's node tree takes up to 250 times its memory: some
#: 2 GiB for the worst text of 8 MiB, the most a document may be.
TEXTS_KEPT = 2

#: What YAML ends a line at, as both of PyYAML's readers count one.
_YAML_LINE_END = re.compile("\r\n|[\n\r\x85\u2028\u2029]")


@functools.lru_cache(maxsize=TEXTS_KEPT)
def _document_end(text: str) -> Position:
    """The position just past a document's last character, on the empty line after a line end."""
    line, start = 1, 0
    for ended in _YAML_LINE_END.finditer(text):
        line, start = line + 1, ended.end()
    return Position(line=line, column=len(text) - start + 1)


def _mark_to_region(node: yaml.Node, text: str) -> Region:
    """Convert a node's PyYAML marks into a one-based region of `text`.

    PyYAML ends a block at the start of the line after it, and counts one even where the
    text ends with no line end: a line the file does not have. Such a block ends where the
    document does. One that a line end closes ends on the empty line there, as marked.
    """
    end = Position(line=node.end_mark.line + 1, column=node.end_mark.column + 1)
    return Region(
        start=Position(line=node.start_mark.line + 1, column=node.start_mark.column + 1),
        end=min(end, _document_end(text)),
    )


#: A node by the name it is written under, with the node of that name.
type _Named = dict[str, tuple[yaml.Node, yaml.Node]]


@dataclass(frozen=True, slots=True)
class _Tree:
    """A document's node tree, and what each node stepped into names.

    A node's names are read from its entries once, the first time a path steps into it, so
    a finding in every panel does not go through every panel for each. Kept by the node's
    `id`, which is its own for as long as the tree that holds it is.

    Threads share a tree, with no lock: names are kept only once all are read, by one
    assignment, and the nodes never change. Two threads that read one node at a time each
    keep the same names.
    """

    root: yaml.Node
    _named: dict[int, _Named] = field(default_factory=dict[int, _Named])

    def named(self, node: yaml.MappingNode | yaml.SequenceNode) -> _Named:
        """What a node holds, by name: a mapping's values, or a list form's items."""
        found = self._named.get(id(node))
        if found is None:
            found = _values(node) if isinstance(node, yaml.MappingNode) else _named_items(node)
            self._named[id(node)] = found
        return found


def _step(
    tree: _Tree, node: yaml.Node, step: str | int
) -> tuple[yaml.Node, yaml.Node | None] | None:
    """Take one step into a composed node tree.

    Args:
        tree: The tree the node is in.
        node: The node to step from.
        step: A mapping key, a sequence index, or the name an item of a list form gives
            itself.

    Returns:
        The child node and the node that names it -- its key, or the name the item gives
        itself, and `None` for a sequence index. `None` if this node cannot be stepped into
        that way, which happens routinely, because a pydantic `loc` path may name a field
        of a value that is not the shape the schema expected.
    """
    if isinstance(node, yaml.MappingNode):
        # Compared as text: YAML keys arrive as scalar nodes, and `1` written as a key is
        # the string "1" here whether the path step is an int or a str.
        return tree.named(node).get(str(step))

    if isinstance(node, yaml.SequenceNode):
        if isinstance(step, int):
            return (node.value[step], None) if 0 <= step < len(node.value) else None
        # A panel or an actor of a list form, `[{name: one, ...}]`, named as the mapping
        # form names it once the list is lowered (`scenet.compose.lowered`).
        return tree.named(node).get(step)

    return None


def _values(node: yaml.MappingNode) -> _Named:
    """Each value of a mapping under its key, the first of a key written twice."""
    named: _Named = {}
    for key, value in node.value:
        if isinstance(key, yaml.ScalarNode):
            named.setdefault(key.value, (value, key))
    return named


#: The key an item of a list form is named by: `scenet.compose.ID_KEY`.
_NAMING_KEYS = ("id",)


def _named_items(node: yaml.SequenceNode) -> _Named:
    """Each item of a list form under the name it gives itself, the first of two of a name."""
    named: _Named = {}
    for item in node.value:
        if not isinstance(item, yaml.MappingNode):
            continue
        for key, value in item.value:
            if (
                isinstance(key, yaml.ScalarNode)
                and key.value in _NAMING_KEYS
                and isinstance(value, yaml.ScalarNode)
            ):
                named.setdefault(value.value, (item, value))
    return named


def whole_line(lines: list[str], line: int) -> Region:
    """A whole line of a document, as the region of a finding that names only its line.

    The whole line: GitHub requires every bound, so "line N" cannot be said with
    `startLine` alone, and ending at column 2 would claim the first character.

    Args:
        lines: The document, split at each line break.
        line: One-based line number. One past the end is the empty line there.

    Example:
        >>> from scenet.frontends.positions import whole_line
        >>> whole_line(["PANEL 1", "ALICE"], 2)
        Region(start=Position(line=2, column=1), end=Position(line=2, column=6))
    """
    length = len(lines[line - 1]) if line <= len(lines) else 0
    return Region(start=Position(line=line, column=1), end=Position(line=line, column=length + 1))


def as_written(text: str, path: tuple[str | int, ...]) -> tuple[tuple[str | int, ...], int]:
    """A path that names an item of a list, by the index the document has it at.

    What the compiler decides it says of a panel, an actor or a mark by name. Written in a
    list, each is at an index there, as every fault validation finds in one says.

    Args:
        text: The YAML or JSON source.
        path: The path, in which a step into a list may be the name of an item: the `id` it
            gives itself, or the item, for a list of words.

    Returns:
        The path with an index for each such name, and how many of its steps the text holds.
        What follows them, such as a value a panel inherits, is as given.
    """
    tree = _composed(text)
    if tree is None:
        return path, 0
    node = tree.root
    written: list[str | int] = []
    for at, given in enumerate(path):
        step = given
        if isinstance(node, yaml.SequenceNode) and isinstance(given, str):
            step = next(
                (
                    index
                    for index, item in enumerate(node.value)
                    if (tree.named(node).get(given, (None,))[0] is item)
                    or (isinstance(item, yaml.ScalarNode) and item.value == given)
                ),
                given,
            )
        stepped = _step(tree, node, step)
        if stepped is None:
            return (*written, *path[at:]), at
        written.append(step)
        node = stepped[0]
    return tuple(written), len(path)


def has_path(document: object, path: tuple[str | int, ...]) -> bool:
    """Whether `path` names a value actually written in `document`."""
    node = document
    for step in path:
        match node, step:
            case dict(), _ if step in node:
                node = node[step]
            case list(), int() if 0 <= step < len(node):
                node = node[step]
            case _ if at_the_key(step):
                # The key the step before named, which was there to be stepped through.
                continue
            case _:
                return False
    return True


def _as_read(path: tuple[str | int, ...]) -> tuple[str | int, ...]:
    """The path itself, for a document that writes no collection as a list.

    A function of the module and no lambda, so that a document can be pickled.
    """
    return path


@dataclass(frozen=True, slots=True)
class Origins:
    """Which values of a document each panel writes, and which it takes from the top.

    What a scene writes beside `panels:`, or a script in its front matter, is merged under
    every panel before it is read, and a panel then no longer says which of its values were its
    own. This does, one value at a time: a member's `pose` may be the panel's and its
    `reference` the scene's.

    It is of the document as it was read. A panel changed by hand afterwards, under the name it
    had, is still looked up here, so a fault put in by that change may be placed at the top.

    Attributes:
        shared: What every panel takes when it does not write it.
        panels: Each panel whole but for that, with what it takes from the panels it is `over:`.
        written: Each panel as it is written, its `over:` the name of a panel here.
        as_written: A path in the document as read, made one in the document as written, whose
            collections may be lists.
    """

    shared: Mapping[str, Any] = field(default_factory=dict[str, Any])
    panels: Mapping[str, Mapping[str, Any]] = field(default_factory=dict[str, Mapping[str, Any]])
    written: Mapping[str, Mapping[str, Any]] = field(default_factory=dict[str, Mapping[str, Any]])
    as_written: Callable[[tuple[str | int, ...]], tuple[str | int, ...]] = _as_read
    #: What `writer` found, by path and panel, with how much of the path is written there: each
    #: panel of a chain asks about the panels below it, and is told once.
    _writers: dict[tuple[tuple[str | int, ...], bool], dict[str, tuple[str, int]]] = field(
        default_factory=dict[tuple[tuple[str | int, ...], bool], dict[str, tuple[str, int]]],
        init=False,
        repr=False,
        compare=False,
    )

    def where(
        self, panel: tuple[str | int, ...], path: tuple[str | int, ...]
    ) -> tuple[str | int, ...]:
        """Where the document writes the value at `path` in a panel.

        In the panel, which is at `panel`, `()` for a lone one; in the panel it is `over:` that
        writes it; or at the top, for a value only the top writes.

        Example:
            >>> from scenet.frontends.positions import Origins
            >>> member = {"cast": {"a": {"reference": "alice"}}}
            >>> origins = Origins(shared=member, panels={"one": {"cast": {"a": {"pose": "x"}}}})
            >>> origins.where(("panels", "one"), ("cast", "a", "reference"))
            ('cast', 'a', 'reference')
            >>> origins.where(("panels", "one"), ("cast", "a", "pose"))
            ('panels', 'one', 'cast', 'a', 'pose')
        """
        if not panel or not path:
            return self.as_written((*panel, *path))
        writer = self.writer(str(panel[-1]), path)
        return self.as_written(path if writer is None else (*panel[:-1], writer, *path))

    def writer(self, name: str, path: tuple[str | int, ...]) -> str | None:
        """The panel that writes the value the panel `name` has at `path`; `None` for the top.

        The nearest up its `over:` chain, itself first. For a value nobody writes, such as a key
        that is missing, the nearest that writes what it is missing from: the member, the line.

        Example:
            >>> from scenet.frontends.positions import Origins
            >>> panels = {"one": {"cast": {"a": {"pose": "x"}}}, "two": {"over": "one"}}
            >>> origins = Origins(written=panels)
            >>> origins.writer("two", ("cast", "a", "pose")), origins.writer("two", ("script",))
            ('one', 'two')
            >>> origins.writer("two", ("cast", "a", "reference"))
            'one'
        """
        if name in self.panels and from_the_top(path, self.shared, self.panels[name]):
            return None
        # Up the chain to a panel whose answer needs no other's, or is known; then back down it.
        # `over:` chains are read once they are known to end.
        # A path to a key is equal to the path to a value of a key called `[key]`.
        known = self._writers.setdefault((path, bool(path) and at_the_key(path[-1])), {})
        chain: list[tuple[str, int]] = []
        current: object = name
        best = (name, 0)
        while isinstance(current, str) and current in self.written:
            if current in known:
                best = known[current]
                break
            own = self.written[current]
            depth, whole = _written_down_to(own, path)
            chain.append((current, depth))
            if whole:
                break
            current = own.get("over")
        for panel, depth in reversed(chain):
            # A tie is the nearer panel's, which wrote over the other.
            if depth >= best[1]:
                best = (panel, depth)
            known[panel] = best
        return best[0]


def _written_down_to(own: Mapping[str, Any], path: tuple[str | int, ...]) -> tuple[int, bool]:
    """How many steps of `path` a panel writes, and whether nothing it is over has a say.

    That is so of a value it writes, and of a list, a `null` or a word above it: each is taken
    whole over the one inherited, where a mapping is merged.
    """
    node: Any = own
    whole = False
    for depth, step in enumerate(path):
        whole = whole or not isinstance(node, dict)
        match node, step:
            case dict(), _ if step in node:
                node = node[step]
            case _ if at_the_key(step):
                continue
            case _:
                # A list ends the walk too: the panel that writes one writes all of it, so
                # `whole` is true by then, and how far into it the path goes decides nothing.
                return depth, whole
    return len(path), True


def from_the_top(
    path: tuple[str | int, ...], shared: Mapping[str, Any], own: Mapping[str, Any]
) -> bool:
    """Whether the value at `path` in a panel is one the top writes and the panel does not."""
    return has_path(shared, path) and not has_path(own, path)


def locate(text: str, path: tuple[str | int, ...]) -> Region | None:
    r"""Find where `path` was written in `text`.

    Walks as far down the path as the document allows and reports the deepest node it
    reached, so a path naming a field of something malformed still points at the
    malformed thing rather than giving up and pointing at the document.

    Args:
        text: The YAML source.
        path: A pydantic-style location, as in `("script", 0, "say", "by")`. Ending in
            `"[key]"`, it names the key the step before it is written under, unless the
            value there has a key of that name.

    Returns:
        The region, or `None` if the text does not compose at all -- in which case the
        caller has a syntax error to report and no use for a path. So when one path is
        not found, no shorter path in the same text is either.

    Example:
        >>> from scenet.frontends.positions import locate
        >>> region = locate("cast:\n  alice: {reference: alice}\n", ("cast", "alice"))
        >>> region.start.line
        2
        >>> key = locate("cast: {alice: {}}\n", ("cast", "alice", "[key]"))
        >>> key.start.column, key.end.column
        (8, 13)
    """
    tree = _composed(text)
    if tree is None:
        return None

    deepest = tree.root
    key: yaml.Node | None = None
    above: yaml.Node | None = None
    for step in path:
        if key is not None and (
            at_the_key(step) or (step == KEY and _step(tree, deepest, step) is None)
        ):
            # The key itself rather than its value: an actor id or a panel name refused.
            return _mark_to_region(key, text)
        stepped = _step(tree, deepest, step)
        if stepped is None:
            break
        child, key = stepped
        # The name of an item is inside it, where the item already starts.
        above = key if isinstance(deepest, yaml.MappingNode) else None
        deepest = child

    region = _mark_to_region(deepest, text)
    # A block written beneath its key starts on the line after it, at whichever field
    # happens to come first -- which names nothing about the fault. The key does.
    is_block = isinstance(deepest, yaml.CollectionNode) and not deepest.flow_style
    if above is not None and is_block:
        return Region(start=_mark_to_region(above, text).start, end=region.end)
    return region


#: libyaml's loader when PyYAML was built with it, which composes a long document many
#: times faster than PyYAML's own: a line of a megabyte took most of a second.
_FAST_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)

#: What libyaml says of an escape for half a surrogate pair, which PyYAML's own reader takes:
#: a document that holds one has been read by that reader already, and compiled or checked.
_REFUSED_BY_LIBYAML = "found invalid Unicode character escape code"


def _compose_yaml(text: str) -> yaml.Node | None:
    """The node tree of a YAML document: libyaml's, but for what only libyaml refuses."""
    try:
        return yaml.compose(text, Loader=_FAST_LOADER)
    except ScannerError as exc:
        if exc.problem != _REFUSED_BY_LIBYAML:
            raise
    return yaml.compose(text, Loader=yaml.SafeLoader)


@functools.lru_cache(maxsize=TEXTS_KEPT)
def _composed(text: str) -> _Tree | None:
    """The document's node tree, composed once however many findings locate in it.

    Never changed by a caller: a node is read, not written. `None` for text that does not
    compose, or composes to nothing.
    """
    try:
        # A JSON document is composed into the same node tree, marked the same way (#354).
        node = compose_json(text) if is_json(text) else _compose_yaml(text)
    # PyYAML's own reader, which only an escape libyaml refuses brings here, has no bound on
    # how deep it goes, and asks `chr` for any eight digits.
    except (yaml.YAMLError, RecursionError, ValueError, OverflowError):
        return None
    return None if node is None else _Tree(node)


def syntax_error_region(exc: yaml.YAMLError) -> Region:
    """Where a YAML parse error happened.

    Args:
        exc: The error PyYAML raised.

    Returns:
        The problem mark as a region, or the start of the document when the error
        carries no mark -- which some do.
    """
    mark = getattr(exc, "problem_mark", None)
    if mark is None:
        return DOCUMENT_START
    start = Position(line=mark.line + 1, column=mark.column + 1)
    # An error found at the end of the input -- a bracket never closed -- is marked just
    # past the final newline, on a line the file does not have. It belongs at the end of
    # the last line, where an editor can show it.
    buffer = getattr(mark, "buffer", None)
    if isinstance(buffer, str):
        text = buffer.rstrip("\0")
        # Lines as the reader that made the mark counted them: JSON's are not YAML's.
        is_json_mark = getattr(mark, "name", None) == "<json>"
        lines = JSON_LINE_END.split(text) if is_json_mark else text.splitlines()
        if is_json_mark and lines and lines[-1] == "":
            lines.pop()
        if lines and start.line > len(lines):
            start = Position(line=len(lines), column=len(lines[-1]) + 1)
    return Region(start=start, end=Position(line=start.line, column=start.column + 1))
