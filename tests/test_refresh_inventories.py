"""The documentation's links into other projects, read from committed inventories.

`sphinx.ext.intersphinx` fetches each project's `objects.inv` while building unless it is
given a file, so another site's outage turned the required Documentation check and the
Pages deploy red. The inventories are committed in `docs/_inventories/`, and
`scripts/refresh_inventories.py` downloads them again; `--check`, which the weekly link
check runs, says when a committed one has gone stale. Nothing here touches the network:
the script's download is replaced, and its `fetch` is tried against a fake `urlopen`.
"""

import ast
import importlib.util
import io
import re
import runpy
import sys
import urllib.request
import zlib
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
INVENTORIES = DOCS / "_inventories"
SCRIPT = ROOT / "scripts" / "refresh_inventories.py"

BASE = "https://docs.example.org/3"
URL = f"{BASE}/objects.inv"


@pytest.fixture(scope="module")
def ri() -> ModuleType:
    spec = importlib.util.spec_from_file_location("refresh_inventories", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["refresh_inventories"] = module
    spec.loader.exec_module(module)
    return module


def inventory(*lines: str, version: str = "1.0", level: int = 9) -> bytes:
    """A version 2 inventory of these lines: `name domain:role priority address display`."""
    header = (
        "# Sphinx inventory version 2\n# Project: Example\n"
        f"# Version: {version}\n# The remainder of this file is compressed using zlib.\n"
    )
    body = "".join(f"{line}\n" for line in lines)
    return header.encode() + zlib.compress(body.encode(), level)


DICT = "dict py:class 1 library/stdtypes.html#$ -"
LIST = "list py:class 1 library/stdtypes.html#$ -"
TUPLE = "tuple py:class 1 library/stdtypes.html#$ -"

#: What the documentation links: `DICT`'s address, and no other.
LINKED = {f"{BASE}/library/stdtypes.html#dict"}


class TestReadingAnInventory:
    def test_an_entry_is_its_role_and_name(self, ri: ModuleType):
        assert ri.entries(inventory(DICT)) == {
            ("py:class", "dict"): ("library/stdtypes.html#dict", "1", "-")
        }

    def test_a_name_with_spaces_is_read_whole(self, ri: ModuleType):
        found = ri.entries(inventory("the walrus std:label -1 whatsnew.html#walrus The walrus"))
        assert found == {("std:label", "the walrus"): ("whatsnew.html#walrus", "-1", "The walrus")}

    @pytest.mark.parametrize(
        "raw",
        [
            b"<html>Not found</html>",
            b"# Sphinx inventory version 1\n# Project: X\n# Version: 1\n",
            inventory(DICT)[:-6],
            inventory(),
        ],
        ids=["a-web-page", "version-1", "cut-short", "no-entry"],
    )
    def test_anything_else_is_refused(self, ri: ModuleType, raw: bytes):
        with pytest.raises(ri.BadInventoryError):
            ri.entries(raw)

    @pytest.mark.parametrize(
        "line",
        [
            "x py:class 1 //evil.example/x -",
            "x py:class 1 /elsewhere.html -",
            "//evil.example py:class 1 $ -",
        ],
        ids=["another-host", "the-host-root", "by-its-name"],
    )
    def test_an_address_that_leaves_the_site_is_refused(self, ri: ModuleType, line: str):
        """Joined to the base, an address starting with `/` replaces its path, or its host."""
        with pytest.raises(ri.BadInventoryError, match="starts with /"):
            ri.entries(inventory(DICT, line))

    def test_bytes_after_the_compressed_part_are_refused(self, ri: ModuleType):
        with pytest.raises(ri.BadInventoryError, match="after"):
            ri.entries(inventory(DICT) + b"more")

    @pytest.mark.parametrize("where", ["header", "body"])
    def test_what_is_not_utf_8_is_refused(self, ri: ModuleType, where: str):
        """Sphinx decodes strictly, so a build would refuse a file written here."""
        raw = inventory(DICT)
        head, mark, _ = raw.partition(b"compressed using zlib.\n")
        if where == "header":
            raw = raw.replace(b"Example", b"Ex\xffmple")
        else:
            raw = head + mark + zlib.compress(b"d\xffct py:class 1 a.html -\n")
        with pytest.raises(ri.BadInventoryError, match="UTF-8"):
            ri.entries(raw)

    def test_a_body_that_inflates_past_the_cap_is_refused(
        self, ri: ModuleType, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr(ri, "MAX_TEXT", 100)
        with pytest.raises(ri.BadInventoryError, match="more than 100"):
            ri.entries(inventory(*(f"n{i} py:class 1 a.html#$ -" for i in range(20))))


class TestWhatMoved:
    def test_the_same_entries_compressed_otherwise_are_no_change(self, ri: ModuleType):
        old = inventory(DICT, LIST, version="1.0", level=9)
        new = inventory(LIST, DICT, version="1.1", level=1)
        assert old != new
        assert not ri.compare(ri.entries(old), ri.entries(new))

    def test_each_kind_of_change_is_told_apart(self, ri: ModuleType):
        old = ri.entries(inventory(DICT, LIST, TUPLE))
        new = ri.entries(
            inventory(
                "dict py:class 1 builtins/dict.html#$ -",
                "list py:class 1 library/stdtypes.html#$ list()",
                "set py:class 1 library/stdtypes.html#$ -",
            )
        )
        changes = ri.compare(old, new)
        assert changes.added == [("py:class", "set")]
        assert changes.removed == [("py:class", "tuple")]
        assert changes.moved == [("py:class", "dict")]
        assert changes.relabelled == [("py:class", "list")]

    MOVED = "dict py:class 1 builtins/dict.html#$ -"

    @pytest.mark.parametrize(
        ("new", "broken"),
        [
            ([DICT, LIST, TUPLE], False),
            ([DICT], False),  # removed, and nothing links it
            ([DICT, "list py:class 1 builtins.html#$ -"], False),  # moved, unlinked
            (["dict py:class 1 library/stdtypes.html#$ dict()", LIST], False),
            ([LIST], True),  # the linked entry removed
            ([MOVED, LIST], True),  # the linked entry moved
            # Renamed, and its address still names something: the link still arrives.
            (["dict2 py:class 1 library/stdtypes.html#dict -", LIST], False),
        ],
        ids=["added", "removed", "moved", "relabelled", "linked-removed", "linked-moved", "kept"],
    )
    def test_only_a_linked_address_that_is_gone_is_broken(
        self, ri: ModuleType, new: list[str], broken: bool
    ):
        old = ri.entries(inventory(DICT, LIST))
        gone = ri.broken_links(old, ri.entries(inventory(*new)), LINKED, BASE)
        assert gone == (sorted(LINKED) if broken else [])


class Sites:
    """What each address answers, and the address it answered from."""

    def __init__(self, **answers: tuple[bytes, str] | OSError) -> None:
        self.answers = answers

    def __call__(self, url: str) -> tuple[bytes, str]:
        name = "other" if "other" in url else "example"
        answer = self.answers[name]
        if isinstance(answer, OSError):
            raise answer
        return answer


def answering(*lines: str, url: str = URL, **kwargs: Any) -> tuple[bytes, str]:
    return inventory(*lines, **kwargs), url


@pytest.fixture
def committed(ri: ModuleType, tmp_path: Path) -> Any:
    path = tmp_path / "example.inv"
    path.write_bytes(inventory(DICT, LIST))
    return ri.Source("example", BASE, path)


def run(ri: ModuleType, sources: list[Any], sites: Sites, *, check: bool) -> tuple[int, str]:
    out = io.StringIO()
    return ri.run(sources, sites, check=check, out=out, linked=LINKED), out.getvalue()


class TestRefreshing:
    def test_the_same_content_leaves_the_file_alone(self, ri: ModuleType, committed: Any):
        before = committed.path.read_bytes()
        code, said = run(
            ri,
            [committed],
            Sites(example=answering(LIST, DICT, version="9", level=1)),
            check=False,
        )
        assert code == 0
        assert committed.path.read_bytes() == before
        assert "unchanged" in said

    @pytest.mark.parametrize("lines", [[DICT, LIST, TUPLE], [DICT]], ids=["added", "removed"])
    def test_moved_content_is_written(self, ri: ModuleType, committed: Any, lines: list[str]):
        code, _ = run(ri, [committed], Sites(example=answering(*lines)), check=False)
        assert code == 0
        assert committed.path.read_bytes() == inventory(*lines)

    def test_a_new_project_is_written(self, ri: ModuleType, tmp_path: Path):
        source = ri.Source("example", BASE, tmp_path / "new" / "example.inv")
        code, _ = run(ri, [source], Sites(example=answering(DICT)), check=False)
        assert code == 0
        assert source.path.read_bytes() == inventory(DICT)

    def test_a_site_that_moved_is_not_written(self, ri: ModuleType, committed: Any):
        """Its links are built from the base `docs/conf.py` names, which has to move first."""
        before = committed.path.read_bytes()
        moved = answering(DICT, TUPLE, url="https://example.org/docs/3/objects.inv")
        code, said = run(ri, [committed], Sites(example=moved), check=False)
        assert code == 1
        assert committed.path.read_bytes() == before
        assert "https://example.org/docs/3" in said
        assert "docs/conf.py" in said

    def test_one_dead_site_does_not_hide_the_others(
        self, ri: ModuleType, committed: Any, tmp_path: Path
    ):
        dead = ri.Source("other", "https://other.example.org", tmp_path / "other.inv")
        sites = Sites(other=OSError("reset"), example=answering(TUPLE))
        code, said = run(ri, [dead, committed], sites, check=False)
        assert code == 2
        assert committed.path.read_bytes() == inventory(TUPLE)
        assert "reset" in said

    def test_a_page_that_is_no_inventory_is_not_written(self, ri: ModuleType, committed: Any):
        before = committed.path.read_bytes()
        code, _ = run(ri, [committed], Sites(example=(b"<html>", URL)), check=False)
        assert code == 2
        assert committed.path.read_bytes() == before


class TestChecking:
    @pytest.mark.parametrize(
        ("lines", "expected"),
        [([DICT, LIST], 0), ([DICT, LIST, TUPLE], 0), ([DICT], 0), ([LIST], 1)],
        ids=["same", "added", "unlinked-removed", "linked-removed"],
    )
    def test_it_fails_on_a_broken_link_and_writes_nothing(
        self, ri: ModuleType, committed: Any, lines: list[str], expected: int
    ):
        before = committed.path.read_bytes()
        code, _ = run(ri, [committed], Sites(example=answering(*lines)), check=True)
        assert code == expected
        assert committed.path.read_bytes() == before

    def test_it_counts_what_nothing_links(self, ri: ModuleType, committed: Any):
        code, said = run(ri, [committed], Sites(example=answering(DICT)), check=True)
        assert code == 0
        assert "1 removed" in said
        assert "py:class list" not in said
        assert "refresh_inventories.py" not in said

    def test_it_names_the_broken_link_and_how_to_refresh(self, ri: ModuleType, committed: Any):
        _, said = run(ri, [committed], Sites(example=answering(LIST)), check=True)
        assert f"{BASE}/library/stdtypes.html#dict" in said
        assert "uv run python scripts/refresh_inventories.py" in said

    def test_a_missing_file_is_stale(self, ri: ModuleType, tmp_path: Path):
        source = ri.Source("example", BASE, tmp_path / "example.inv")
        code, _ = run(ri, [source], Sites(example=answering(DICT)), check=True)
        assert code == 1
        assert not source.path.exists()

    def test_a_site_that_moved_is_stale(self, ri: ModuleType, committed: Any):
        moved = answering(DICT, LIST, url="https://example.org/docs/3/objects.inv")
        code, _ = run(ri, [committed], Sites(example=moved), check=True)
        assert code == 1


class TestWhatIsPrinted:
    """Other sites' words reach a runner's log, which reads commands in two forms."""

    def _assert_no_command(self, said: str) -> None:
        assert "##[" not in said
        assert not any(line.lstrip().startswith("::") for line in said.splitlines())

    def test_a_name_is_no_command(self, ri: ModuleType, committed: Any):
        hostile = ["::error::x py:class 1 a.html -", "##[error]y py:class 1 b.html -"]
        _, said = run(ri, [committed], Sites(example=answering(DICT, *hostile)), check=False)
        assert "::error::x" in said
        assert "[error]y" in said
        self._assert_no_command(said)

    def test_an_address_is_no_command(self, ri: ModuleType, committed: Any):
        moved = answering(DICT, url="https://example.org/##[error]x/objects.inv")
        _, said = run(ri, [committed], Sites(example=moved), check=True)
        self._assert_no_command(said)

    def test_an_error_is_no_command(self, ri: ModuleType, committed: Any):
        dead = OSError("##[error]x\n::error::y")
        _, said = run(ri, [committed], Sites(example=dead), check=True)
        self._assert_no_command(said)


class _Response(io.BytesIO):
    def __init__(self, body: bytes, url: str) -> None:
        super().__init__(body)
        self.url = url

    def geturl(self) -> str:
        return self.url


class TestDownloading:
    def _open(
        self, ri: ModuleType, monkeypatch: pytest.MonkeyPatch, *answers: Any
    ) -> list[urllib.request.Request]:
        asked: list[urllib.request.Request] = []
        remaining = list(answers)

        def urlopen(request: urllib.request.Request, timeout: float) -> _Response:
            asked.append(request)
            answer = remaining.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer

        monkeypatch.setattr(ri.urllib.request, "urlopen", urlopen)

        def no_wait(seconds: float) -> None:
            pass

        monkeypatch.setattr(ri.time, "sleep", no_wait)
        return asked

    def test_it_tries_again_after_a_reset_connection(
        self, ri: ModuleType, monkeypatch: pytest.MonkeyPatch
    ):
        asked = self._open(ri, monkeypatch, ConnectionResetError(), _Response(b"x", URL))
        assert ri.fetch(URL) == (b"x", URL)
        assert len(asked) == 2

    def test_it_gives_up_after_three_tries(self, ri: ModuleType, monkeypatch: pytest.MonkeyPatch):
        asked = self._open(ri, monkeypatch, *[ConnectionResetError()] * 3)
        with pytest.raises(ConnectionResetError):
            ri.fetch(URL)
        assert len(asked) == 3

    def test_it_names_no_one(self, ri: ModuleType, monkeypatch: pytest.MonkeyPatch):
        asked = self._open(ri, monkeypatch, _Response(b"x", URL))
        ri.fetch(URL)
        assert [r.get_header("User-agent") for r in asked] == ["scenet-inventory-refresh"]

    def test_it_refuses_a_redirect_away_from_https(
        self, ri: ModuleType, monkeypatch: pytest.MonkeyPatch
    ):
        self._open(ri, monkeypatch, _Response(b"x", "http://docs.example.org/objects.inv"))
        with pytest.raises(OSError, match="https"):
            ri.fetch(URL)

    def test_it_refuses_a_download_past_the_cap(
        self, ri: ModuleType, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr(ri, "MAX_BYTES", 4)
        self._open(ri, monkeypatch, _Response(b"12345", URL))
        with pytest.raises(OSError, match="more than 4"):
            ri.fetch(URL)


def _mapping() -> dict[str, tuple[str, str]]:
    tree = ast.parse((DOCS / "conf.py").read_text(encoding="utf-8"))
    (value,) = [
        node.value
        for node in tree.body
        if isinstance(node, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "intersphinx_mapping" for t in node.targets)
    ]
    return ast.literal_eval(value)


class TestTheCommittedInventories:
    def test_the_build_is_given_a_file_for_every_project(self, ri: ModuleType):
        """`None`, or an address, is a download on every build."""
        assert set(_mapping()) == {"python", "pydantic", "shapely", "numpy", "mcp"}
        for name, (base, location) in _mapping().items():
            assert base.startswith("https://"), name
            assert location == f"_inventories/{name}.inv"
        assert [s.path for s in ri.sources(DOCS / "conf.py")] == [
            INVENTORIES / f"{name}.inv" for name in _mapping()
        ]

    @pytest.mark.parametrize("name", sorted(_mapping()))
    def test_each_is_a_whole_inventory(self, ri: ModuleType, name: str):
        """A checkout that turned its line ends would have damaged the compressed part."""
        assert len(ri.entries((INVENTORIES / f"{name}.inv").read_bytes())) > 50

    def test_git_takes_them_as_binary(self):
        text = (INVENTORIES / ".gitattributes").read_text(encoding="utf-8")
        assert "*.inv binary" in text.splitlines()

    @pytest.mark.parametrize("name", sorted(_mapping()))
    def test_each_says_where_it_came_from_and_under_what_licence(self, name: str):
        notices = (INVENTORIES / "README.md").read_text(encoding="utf-8")
        row = f"| `{name}.inv` | <{_mapping()[name][0]}/objects.inv> |"
        assert any(line.startswith(row) for line in notices.splitlines()), row
        licences = (INVENTORIES / "LICENSES.txt").read_text(encoding="utf-8")
        assert re.search(rf"^=+ {name}\.inv\b", licences, re.M)
        third_party = (ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
        assert f"`{name}.inv`" in third_party
        assert "docs/_inventories/LICENSES.txt" in third_party


class TestTheListOfLinkedAddresses:
    """`docs/_inventories/linked.txt`: what the pages link, so the weekly check knows."""

    def test_it_is_sorted_and_names_addresses_the_inventories_have(self, ri: ModuleType):
        lines = [
            line
            for line in (INVENTORIES / "linked.txt").read_text(encoding="utf-8").splitlines()
            if line and not line.startswith("#")
        ]
        assert lines == sorted(set(lines))
        assert len(lines) > 20
        assert set(lines) <= ri.addresses(ri.sources(DOCS / "conf.py"))
        assert ri.linked_addresses(INVENTORIES / "linked.txt") == set(lines)


DICT_URL = "https://docs.python.org/3/builtins/stdtypes.html#dict"
LIST_URL = "https://docs.python.org/3/builtins/stdtypes.html#list"
REWRITE = "uv run python scripts/refresh_inventories.py --linked"


class TestTheBuildHoldsTheList:
    """The two handlers `docs/conf.py` connects, on a build of one page."""

    def _build(
        self,
        monkeypatch: pytest.MonkeyPatch,
        listed: set[str],
        links: list[str],
        *,
        pages: set[str] | None = None,
        mapping: bool = True,
        extension: bool = True,
        write_to: Path | None = None,
    ) -> list[str]:
        from docutils import nodes  # noqa: PLC0415
        from docutils.utils import new_document  # noqa: PLC0415

        if write_to is None:
            monkeypatch.delenv("SCENET_WRITE_LINKED_ADDRESSES", raising=False)
        else:
            monkeypatch.setenv("SCENET_WRITE_LINKED_ADDRESSES", str(write_to))
        conf = runpy.run_path(str(DOCS / "conf.py"))
        said: list[str] = []

        def warning(message: str, **_: object) -> None:
            said.append(message)

        logger = SimpleNamespace(warning=warning)
        hooks: dict[str, Any] = {}
        app = SimpleNamespace(
            builder=SimpleNamespace(format="html"),
            # Without the extension, Sphinx's config has no such value at all.
            config=SimpleNamespace(
                **({"intersphinx_mapping": {"python": ()} if mapping else {}} if extension else {})
            ),
            env=SimpleNamespace(found_docs=pages or {"index"}),
            connect=hooks.__setitem__,
        )
        connect = conf["_hold_linked_list"]
        monkeypatch.setitem(connect.__globals__, "_logger", logger)
        connect(app, listed)
        document = new_document("index")
        paragraph = nodes.paragraph()
        paragraph += [nodes.reference("", "a link", refuri=link) for link in links]
        document += paragraph
        hooks["doctree-resolved"](app, document, "index")
        hooks["build-finished"](app, None)
        return said

    def test_a_listed_link_says_nothing(self, monkeypatch: pytest.MonkeyPatch):
        assert self._build(monkeypatch, {DICT_URL}, [DICT_URL]) == []

    def test_a_link_that_is_not_listed_is_a_warning(self, monkeypatch: pytest.MonkeyPatch):
        (warning,) = self._build(monkeypatch, set(), [DICT_URL])
        assert DICT_URL in warning
        assert "linked.txt" in warning
        assert REWRITE in warning

    def test_a_link_to_no_inventory_is_left_alone(self, monkeypatch: pytest.MonkeyPatch):
        assert self._build(monkeypatch, set(), ["https://example.org/a.html"]) == []

    def test_a_listed_address_nothing_links_is_a_warning(self, monkeypatch: pytest.MonkeyPatch):
        (warning,) = self._build(monkeypatch, {DICT_URL}, [])
        assert DICT_URL in warning
        assert REWRITE in warning

    def test_a_partial_build_cannot_say_what_nothing_links(self, monkeypatch: pytest.MonkeyPatch):
        assert self._build(monkeypatch, {DICT_URL}, [], pages={"index", "other"}) == []

    def test_a_build_without_inventories_checks_nothing(self, monkeypatch: pytest.MonkeyPatch):
        assert self._build(monkeypatch, {DICT_URL}, [], mapping=False) == []

    def test_a_build_without_intersphinx_checks_nothing(self, monkeypatch: pytest.MonkeyPatch):
        """The site tests' small builds leave the extension out."""
        assert self._build(monkeypatch, {DICT_URL}, [DICT_URL], extension=False) == []

    def test_asked_to_it_writes_the_list_and_says_nothing(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ):
        into = tmp_path / "linked.txt"
        links = [LIST_URL, DICT_URL, LIST_URL]
        assert self._build(monkeypatch, {"https://gone.example"}, links, write_to=into) == []
        written = into.read_bytes().decode("utf-8")
        assert [line for line in written.splitlines() if not line.startswith("#")] == [
            DICT_URL,
            LIST_URL,
        ]
        assert "\r" not in written

    def test_a_partial_build_writes_no_list(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
        into = tmp_path / "linked.txt"
        self._build(monkeypatch, set(), [DICT_URL], pages={"index", "other"}, write_to=into)
        assert not into.exists()


class TestRewritingTheList:
    """`--linked`: build the documentation, and take the list from it."""

    def test_it_builds_the_documentation_and_asks_for_the_list(
        self, ri: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ):
        asked: list[tuple[list[str], dict[str, str]]] = []

        def run(command: list[str], *, env: dict[str, str], check: bool) -> SimpleNamespace:
            asked.append((command, env))
            Path(env["SCENET_WRITE_LINKED_ADDRESSES"]).write_text("x\n", encoding="utf-8")
            return SimpleNamespace(returncode=0)

        monkeypatch.setattr(ri.subprocess, "run", run)
        into = tmp_path / "linked.txt"
        assert ri.build_list(into, tmp_path)
        ((command, env),) = asked
        assert command[1:3] == ["-m", "sphinx"]
        assert "-E" in command
        assert str(DOCS) in command
        assert env["SCENET_WRITE_LINKED_ADDRESSES"] == str(into)

    @pytest.mark.parametrize("status", [0, 2], ids=["no-list", "failed"])
    def test_a_build_that_gave_no_list_says_so(
        self, ri: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, status: int
    ):
        def run(command: list[str], **_: object) -> SimpleNamespace:
            return SimpleNamespace(returncode=status)

        monkeypatch.setattr(ri.subprocess, "run", run)
        assert not ri.build_list(tmp_path / "linked.txt", tmp_path)

    def _relist(
        self,
        ri: ModuleType,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        built: list[str] | None,
        *,
        check: bool,
    ) -> tuple[int, str, Path]:
        listed = tmp_path / "linked.txt"
        ri.write_list(listed, [DICT_URL])

        def build_list(into: Path, folder: Path) -> bool:
            if built is not None:
                ri.write_list(into, built)
            return built is not None

        monkeypatch.setattr(ri, "build_list", build_list)
        monkeypatch.setattr(ri, "LINKED", listed)
        out = io.StringIO()
        return ri.relist(check=check, out=out), out.getvalue(), listed

    def test_it_rewrites_the_list_and_names_what_changed(
        self, ri: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ):
        code, said, listed = self._relist(ri, monkeypatch, tmp_path, [LIST_URL], check=False)
        assert code == 0
        assert ri.linked_addresses(listed) == {LIST_URL}
        assert f"+ {LIST_URL}" in said
        assert f"- {DICT_URL}" in said

    @pytest.mark.parametrize(("built", "expected"), [([DICT_URL], 0), ([LIST_URL], 1)])
    def test_checked_it_writes_nothing(
        self,
        ri: ModuleType,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        built: list[str],
        expected: int,
    ):
        code, _, listed = self._relist(ri, monkeypatch, tmp_path, built, check=True)
        assert code == expected
        assert ri.linked_addresses(listed) == {DICT_URL}

    def test_a_build_that_fails_changes_nothing(
        self, ri: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ):
        code, said, listed = self._relist(ri, monkeypatch, tmp_path, None, check=False)
        assert code == 2
        assert "uv sync --all-groups" in said
        assert ri.linked_addresses(listed) == {DICT_URL}

    def test_the_committed_list_is_as_it_would_be_written(self, ri: ModuleType, tmp_path: Path):
        committed = INVENTORIES / "linked.txt"
        ri.write_list(tmp_path / "linked.txt", ri.linked_addresses(committed))
        assert (tmp_path / "linked.txt").read_bytes() == committed.read_bytes()

    def test_the_contributor_guide_lists_the_command(self, ri: ModuleType):
        guide = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
        assert ri.REWRITE == REWRITE
        assert f"| `{REWRITE}` |" in guide


class TestTheWeeklyCheck:
    """A job of the link check: a failure there opens that workflow's issue."""

    @pytest.fixture(scope="class")
    @classmethod
    def job(cls) -> dict[Any, Any]:
        text = (ROOT / ".github" / "workflows" / "linkcheck.yml").read_text(encoding="utf-8")
        return yaml.safe_load(text)["jobs"]["inventories"]

    def test_it_only_reads(self, job: dict[Any, Any]):
        assert "permissions" not in job
        (checkout,) = [step for step in job["steps"] if "uses" in step]
        assert checkout["uses"].startswith("actions/checkout@")
        assert checkout["with"] == {"persist-credentials": False}

    def test_it_checks_and_writes_nothing(self, job: dict[Any, Any]):
        assert [step["run"] for step in job["steps"] if "run" in step] == [
            "python3 scripts/refresh_inventories.py --check"
        ]

    def test_it_is_reported_and_has_a_limit(self, job: dict[Any, Any]):
        assert job["timeout-minutes"] <= 10
        workflow = yaml.safe_load(
            (ROOT / ".github" / "workflows" / "linkcheck.yml").read_text(encoding="utf-8")
        )
        assert "inventories" in workflow["jobs"]["report"]["needs"]
