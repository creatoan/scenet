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
import sys
import urllib.request
import zlib
from pathlib import Path
from types import ModuleType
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

    @pytest.mark.parametrize(
        ("new", "stale"),
        [
            ([DICT, LIST, TUPLE], False),  # added: nothing built links it yet
            (["list py:class 1 library/stdtypes.html#$ list()", DICT], False),
            ([DICT], True),  # removed
            ([DICT, "list py:class 1 builtins.html#$ -"], True),  # moved
        ],
        ids=["added", "relabelled", "removed", "moved"],
    )
    def test_only_a_link_that_would_break_is_stale(
        self, ri: ModuleType, new: list[str], stale: bool
    ):
        changes = ri.compare(ri.entries(inventory(DICT, LIST)), ri.entries(inventory(*new)))
        assert changes.breaks_links is stale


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
    return ri.run(sources, sites, check=check, out=out), out.getvalue()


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
        [([DICT, LIST], 0), ([DICT, LIST, TUPLE], 0), ([DICT], 1)],
        ids=["same", "added", "removed"],
    )
    def test_it_fails_on_a_stale_inventory_and_writes_nothing(
        self, ri: ModuleType, committed: Any, lines: list[str], expected: int
    ):
        before = committed.path.read_bytes()
        code, _ = run(ri, [committed], Sites(example=answering(*lines)), check=True)
        assert code == expected
        assert committed.path.read_bytes() == before

    def test_it_names_what_is_gone_and_how_to_refresh(self, ri: ModuleType, committed: Any):
        _, said = run(ri, [committed], Sites(example=answering(DICT)), check=True)
        assert "py:class list" in said
        assert "uv run python scripts/refresh_inventories.py" in said

    def test_a_name_cannot_start_a_workflow_command(self, ri: ModuleType, committed: Any):
        """The names are another site's: none may begin a line of the runner's log."""
        committed.path.write_bytes(inventory(DICT, "::error::x py:class 1 a.html -"))
        _, said = run(ri, [committed], Sites(example=answering(DICT)), check=True)
        assert "::error::x" in said
        assert not any(line.lstrip().startswith("::") for line in said.splitlines())

    def test_a_missing_file_is_stale(self, ri: ModuleType, tmp_path: Path):
        source = ri.Source("example", BASE, tmp_path / "example.inv")
        code, _ = run(ri, [source], Sites(example=answering(DICT)), check=True)
        assert code == 1
        assert not source.path.exists()

    def test_a_site_that_moved_is_stale(self, ri: ModuleType, committed: Any):
        moved = answering(DICT, LIST, url="https://example.org/docs/3/objects.inv")
        code, _ = run(ri, [committed], Sites(example=moved), check=True)
        assert code == 1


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
