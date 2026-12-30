"""Checking a document costs what it holds, however many of its panels have a fault.

Two things were done once a fault over the whole document: going through every panel to find
where one is written, and comparing a finding with every one before it. Both are held here
by counts, which a busy machine does not change, as a clock's reading does. And what is kept
to do each once is little: a text's node tree takes up to 250 times the memory of the text.
"""

from collections.abc import Callable, Iterator
from typing import Any

import pytest
import yaml

from scenet.assets import artwork
from scenet.diagnostics import Diagnostic, diagnose_script, diagnose_source
from scenet.frontends import positions
from scenet.frontends.positions import locate
from tests.images import png

POSE = "reference: alice, pose: nope"
#: Refused by validation, where a pose is refused by the puppet.
PLACE = "reference: alice, at: nowhere"


def _list(count: int, member: str) -> str:
    return "panels:\n" + "".join(
        f"- {{id: p{n}, cast: [{{id: a, {member}}}]}}\n" for n in range(count)
    )


def _mapping(count: int, member: str) -> str:
    return "panels:\n" + "".join(f"  p{n}: {{cast: {{a: {{{member}}}}}}}\n" for n in range(count))


def _script(count: int, member: str) -> str:
    return "---\ncast: {A: {reference: alice}}\n---\n" + "".join(
        f"PANEL {n + 1}\n@cast: {{A: {{{member}}}}}\nA: Hi.\n\n" for n in range(count)
    )


#: Each form with each fault; those whose findings are placed in a composed tree, first. A
#: script's own faults are placed by their line, and only its cast looks in its front matter.
PLACED_IN_A_TREE = [
    pytest.param(diagnose_source, _list, POSE, id="list-pose"),
    pytest.param(diagnose_source, _list, PLACE, id="list-place"),
    pytest.param(diagnose_source, _mapping, POSE, id="mapping-pose"),
    pytest.param(diagnose_source, _mapping, PLACE, id="mapping-place"),
    pytest.param(diagnose_script, _script, POSE, id="script-pose"),
]
EVERY = [*PLACED_IN_A_TREE, pytest.param(diagnose_script, _script, PLACE, id="script-place")]

type Check = Callable[[str], list[Diagnostic]]
type Written = Callable[[int, str], str]


class _CountedEntries(list[Any]):
    """A node's entries, counting each one read by going through them."""

    read = 0

    def __iter__(self) -> Iterator[Any]:
        for entry in super().__iter__():
            type(self).read += 1
            yield entry


def _counted(node: yaml.Node) -> int:
    """Count the entries read in a node and beneath it from now on; how many there are."""
    if not isinstance(node, yaml.CollectionNode):
        return 0
    inside = [
        child for entry in node.value for child in (entry if isinstance(entry, tuple) else (entry,))
    ]
    node.value = _CountedEntries(node.value)
    return len(node.value) + sum(map(_counted, inside))


@pytest.fixture
def entries(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """How many entries each tree composed to place findings in holds."""
    held: list[int] = []
    compose = yaml.compose

    def counting(*args: Any, **kwargs: Any) -> yaml.Node | None:
        tree = compose(*args, **kwargs)
        if tree is not None:
            held.append(_counted(tree))
        return tree

    positions._composed.cache_clear()
    monkeypatch.setattr(_CountedEntries, "read", 0)
    monkeypatch.setattr(positions.yaml, "compose", counting)
    return held


@pytest.fixture
def compared(monkeypatch: pytest.MonkeyPatch) -> list[Diagnostic]:
    """Each finding compared with another."""
    seen: list[Diagnostic] = []
    equal = Diagnostic.__eq__

    def counting(self: Diagnostic, other: object) -> bool:
        seen.append(self)
        return equal(self, other)

    monkeypatch.setattr(Diagnostic, "__eq__", counting)
    return seen


class TestAFaultInEveryPanel:
    COUNT = 40

    @pytest.mark.parametrize(("check", "written", "fault"), PLACED_IN_A_TREE)
    def test_no_entry_is_read_once_a_finding_to_place_them(
        self, check: Check, written: Written, fault: str, entries: list[int]
    ):
        found = check(written(self.COUNT, fault))
        assert len(found) == self.COUNT
        # Twice at most: an item of a list is read for its `id`, then for what it holds.
        assert 0 < _CountedEntries.read <= 2 * sum(entries)

    @pytest.mark.parametrize(("check", "written", "fault"), EVERY)
    def test_a_finding_is_not_compared_with_every_other(
        self, check: Check, written: Written, fault: str, compared: list[Diagnostic]
    ):
        found = check(written(self.COUNT, fault))
        assert len(found) == self.COUNT
        assert len(compared) <= self.COUNT


def _files(count: int, name: str) -> dict[str, bytes]:
    """As many files, each wrong at a key of its own."""
    return {name.format(n): f"name: x{n}\nzz: {n}\n".encode() for n in range(count)}


class TestHowManyTextsAreKept:
    """The document, and the file it names whose fault is being placed: two, and no more."""

    @pytest.fixture(autouse=True)
    def _nothing_kept(self) -> None:
        positions._composed.cache_clear()
        positions._document_end.cache_clear()
        # A contract's fault is placed when it is checked, and then remembered.
        artwork._remembered.clear()

    def test_no_more_than_two_are_kept(self):
        for n in range(5):
            assert locate(f"a: {n}\n", ("a",)) is not None
        assert positions._composed.cache_info().currsize == 2
        assert positions._document_end.cache_info().currsize == 2

    def test_a_document_with_a_wrong_puppet_in_every_panel_is_composed_once(self):
        document = "panels:\n" + "".join(
            f"  p{n}: {{cast: {{a: {{reference: k{n}.puppet.yaml}}}}}}\n" for n in range(9)
        )
        found = diagnose_source(document, base=_files(9, "k{}.puppet.yaml"))
        assert [finding.rule for finding in found] == ["puppet-file"] * 9
        assert positions._composed.cache_info().misses == 1 + 9
        assert positions._document_end.cache_info().misses <= 1 + 9

    def test_a_document_with_a_wrong_contract_in_every_panel_is_composed_once(self):
        document = "cast: {a: {figure: a}}\npanels:\n" + "".join(
            f"  p{n}: {{setting: {{image: a{n}.png}}, script: [{{say: {{by: a, text: Hi}}}}]}}\n"
            for n in range(9)
        )
        pictures = {f"a{n}.png": png(9, 9) for n in range(9)}
        found = diagnose_source(document, base=pictures | _files(9, "a{}.art.yaml"))
        assert [finding.rule for finding in found] == ["artwork-contract"] * 9
        assert positions._composed.cache_info().misses == 1 + 9
        assert positions._document_end.cache_info().misses <= 1 + 9


class TestWhatAPathNames:
    """The first of two of a name, which is the one a path has always led to."""

    @pytest.mark.parametrize(
        ("text", "path", "column"),
        [
            pytest.param("{a: 1, a: 2}", ("a",), 5, id="a key written twice"),
            pytest.param("{1: x}", (1,), 5, id="a key that is a number"),
            pytest.param("[{id: a, n: 1}, {id: a, n: 2}]", ("a", "n"), 13, id="an id twice"),
            pytest.param("[3, {id: a, n: 1}]", ("a", "n"), 16, id="after no mapping"),
            pytest.param("[{id: [a]}, {id: a, n: 1}]", ("a", "n"), 24, id="after an id no text"),
            pytest.param("[{id: b, id: a, n: 1}]", ("a", "n"), 20, id="by its second id"),
            pytest.param("{[a]: 1, a: 2}", ("a",), 13, id="after a key that is a list"),
        ],
    )
    def test_the_value_is_at(self, text: str, path: tuple[str | int, ...], column: int):
        region = locate(text, path)
        assert region is not None
        assert region.start.column == column

    def test_one_tree_is_never_read_by_another_s_names(self):
        """Two documents of one shape: the names are the tree's own."""
        assert locate("{a: {n: 1}}", ("a", "n")) == locate("{b: {n: 1}}", ("b", "n"))
        assert locate("{a: {n: 1}}", ("b",)) == locate("{a: {n: 1}}", ())


class _Interrupted(list[Any]):
    """A node's entries, whose first reader is overtaken by another after one entry."""

    def __init__(self, entries: list[Any], other: Callable[[], object]) -> None:
        super().__init__(entries)
        self.other = other
        self.overtaken: list[object] = []

    def __iter__(self) -> Iterator[Any]:
        first, *rest = super().__iter__()
        yield first
        if not self.overtaken:
            self.overtaken.append(None)
            self.overtaken[0] = self.other()
        yield from rest


class TestThreadsShareATree:
    """What a second thread finds while the first is still reading a node's names.

    Played in one thread, at the moment that matters, so that it happens on every run.
    """

    @pytest.mark.parametrize(
        ("text", "column"),
        [
            pytest.param("{a: 1, b: 2, c: 3}", 17, id="mapping"),
            pytest.param("[{id: a}, {id: b}, {id: c}]", 20, id="list"),
        ],
    )
    def test_neither_sees_names_half_read(self, text: str, column: int):
        positions._composed.cache_clear()
        tree = positions._composed(text)
        assert tree is not None
        entries = _Interrupted(tree.root.value, lambda: locate(text, ("c",)))
        tree.root.value = entries

        found = locate(text, ("c",))
        positions._composed.cache_clear()

        assert found is not None
        assert found.start.column == column
        assert entries.overtaken == [found]
