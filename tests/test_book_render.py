"""Drawing a book: the renderers take a Book Core, and a build writes one (#436).

`render_page`, `render_pages` and `render_pdf` take the whole document as one Book Core,
which is what `scenet build --core` writes as `stem.book.core.json`. So a book written by a
build and read back draws exactly what the build drew -- the pages as SVG and the print PDF,
byte for byte -- with nothing else to hand over but the files it names.
"""

import importlib.util
import io
import json
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest
from pypdf import PdfReader

import scenet
from scenet import BookCore, RenderError, render_page, render_pages, render_pdf
from scenet.cli import main
from scenet.schema import book_core_schema

ROOT = Path(__file__).resolve().parent.parent
GALLERY = ROOT / "examples" / "gallery"

#: Every gallery document of more than one panel, or with pages: those a build writes a
#: book for.
BOOKS = sorted(path for path in GALLERY.iterdir() if path.name.endswith((".scene.yaml", ".script")))
#: Those with pages, whose pages a build draws: as the goldens say, so nothing is compiled to
#: collect the tests.
PAGED = [
    path
    for path in BOOKS
    if (ROOT / "tests" / "golden" / "core" / f"{path.name.split('.')[0]}.page-1.core.json").exists()
]

SCENE = (
    "cast: {a: {reference: alice}}\n"
    "panels: {one: {}, two: {}, three: {}}\n"
    "pages: [{tiers: [{panels: [one, two]}]}, {tiers: [{panels: [three]}]}]\n"
)


def _stem(path: Path) -> str:
    for suffix in (".scene.yaml", ".script"):
        if path.name.endswith(suffix):
            return path.name.removesuffix(suffix)
    raise AssertionError(path)


# How a build may draw, each as its flags and what a renderer is passed for them.
DRAWN: dict[str, tuple[tuple[str, ...], dict[str, bool]]] = {
    "plain": ((), {}),
    "mono": (("--mono",), {"mono": True}),
    "live-text": (("--live-text",), {"live_text": True}),
}


@pytest.fixture(scope="session")
def built(tmp_path_factory: pytest.TempPathFactory) -> "Callable[..., Path]":
    """`scenet build --core --pdf` of a gallery document, once per document and flags in a run.

    The folders are the session's, so the cache that names them is its too: held by a module,
    it outlived the session when mutmut ran pytest again in the same process, and named
    folders pytest had deleted since.
    """
    builds: dict[tuple[Path, tuple[str, ...]], Path] = {}

    def build(path: Path, flags: tuple[str, ...] = ()) -> Path:
        if (path, flags) not in builds:
            folder = tmp_path_factory.mktemp(path.name.split(".")[0])
            argv = ["build", str(path), "-o", f"{folder}/", "--core", "--pdf", "--quiet", *flags]
            assert main(argv) == 0
            builds[path, flags] = folder
        return builds[path, flags]

    return build


class TestTheBuildWritesTheBook:
    @pytest.mark.parametrize("path", BOOKS, ids=lambda path: path.name)
    def test_a_scene_or_a_script_writes_its_book_beside_its_cores(
        self, path: Path, built: "Callable[..., Path]"
    ):
        folder = built(path)
        written = (folder / f"{_stem(path)}.book.core.json").read_text(encoding="utf-8")
        assert written == scenet.compile(path).core.to_json()
        assert BookCore.from_json(written).to_json() == written

    def test_a_panel_writes_no_book(self, tmp_path: Path):
        path = GALLERY / "01-two-characters.panel.yaml"
        assert main(["build", str(path), "-o", f"{tmp_path}/", "--core", "--quiet"]) == 0
        assert not list(tmp_path.glob("*.book.core.json"))

    def test_without_core_no_book_is_written(self, tmp_path: Path):
        path = GALLERY / "24-page.scene.yaml"
        assert main(["build", str(path), "-o", f"{tmp_path}/", "--quiet"]) == 0
        assert not list(tmp_path.glob("*.core.json"))

    def test_a_lone_panel_on_a_page_writes_its_book(self, tmp_path: Path):
        """Its one panel is named `panel`, as a panel document's is; it has a page all the same."""
        source = tmp_path / "story.scene.yaml"
        source.write_text(
            "cast: {a: {reference: alice}}\npanels: {panel: {}}\n"
            "pages: [{tiers: [{panels: [panel]}]}]\n"
        )
        assert main(["build", str(source), "--core", "--quiet"]) == 0
        assert sorted(path.name for path in tmp_path.iterdir()) == [
            "story.book.core.json",
            "story.core.json",
            "story.page-1.core.json",
            "story.page-1.svg",
            "story.scene.yaml",
            "story.svg",
        ]
        book = BookCore.from_json((tmp_path / "story.book.core.json").read_text(encoding="utf-8"))
        drawn = (tmp_path / "story.page-1.svg").read_text(encoding="utf-8")
        assert render_page(book, 0) == drawn

    def test_a_lone_panel_on_no_page_writes_what_a_panel_does(self, tmp_path: Path):
        source = tmp_path / "story.scene.yaml"
        source.write_text("cast: {a: {reference: alice}}\npanels: {panel: {}}\n")
        assert main(["build", str(source), "--core", "--quiet"]) == 0
        assert sorted(path.name for path in tmp_path.iterdir()) == [
            "story.core.json",
            "story.scene.yaml",
            "story.svg",
        ]

    def test_a_panel_named_book_is_a_clash_with_core(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ):
        source = tmp_path / "story.scene.yaml"
        source.write_text("cast: {a: {reference: alice}}\npanels: {one: {}, book: {}}\n")
        assert main(["build", str(source), "--core"]) == 2
        assert "story.book.core.json" in capsys.readouterr().err
        assert sorted(path.name for path in tmp_path.iterdir()) == ["story.scene.yaml"]

    def test_a_panel_named_book_is_fine_without_core(self, tmp_path: Path):
        source = tmp_path / "story.scene.yaml"
        source.write_text("cast: {a: {reference: alice}}\npanels: {one: {}, book: {}}\n")
        assert main(["build", str(source), "--quiet"]) == 0


class TestTheBookFileDrawsWhatTheBuildDrew:
    @pytest.mark.parametrize("drawn", list(DRAWN))
    @pytest.mark.parametrize("path", PAGED, ids=lambda path: path.name)
    def test_each_page_and_the_pdf_byte_for_byte(
        self, path: Path, drawn: str, built: "Callable[..., Path]"
    ):
        flags, given = DRAWN[drawn]
        folder = built(path, flags)
        stem = _stem(path)
        book = BookCore.from_json((folder / f"{stem}.book.core.json").read_text(encoding="utf-8"))
        resources = scenet.compile(path).resources
        assert set(resources) <= set(book.digests())
        for index in range(len(book.pages)):
            page = (folder / f"{stem}.page-{index + 1}.svg").read_text(encoding="utf-8")
            assert render_page(book, index, resources=resources, **given) == page, index
        printed = (folder / f"{stem}.pdf").read_bytes()
        assert render_pdf(book, resources=resources, **given) == printed


class TestTheRenderersTakeABook:
    def test_render_pages_draws_every_page_of_it(self):
        book = scenet.compile(SCENE)
        svg = render_pages(book.core)
        assert 'id="page-1"' in svg
        assert 'id="page-2"' in svg

    def test_render_page_draws_the_page_its_index_names(self):
        book = scenet.compile(SCENE)
        first, second = (render_page(book.core, index) for index in (0, 1))
        assert first != second
        assert "A page of 2 panels." in first
        assert "A page of 1 panel." in second

    @pytest.mark.parametrize("index", [2, -1, 99])
    def test_an_index_with_no_page_is_refused_saying_how_many_there_are(self, index: int):
        with pytest.raises(RenderError) as caught:
            render_page(scenet.compile(SCENE).core, index)
        assert str(caught.value) == (
            f"this book has 2 pages, numbered from 0, so there is no page {index}"
        )

    def test_a_book_of_no_pages_has_no_page_to_draw(self):
        book = scenet.compile("cast: {a: {reference: alice}}\npanels: {one: {}}")
        with pytest.raises(RenderError):
            render_page(book.core, 0)
        with pytest.raises(RenderError):
            render_pages(book.core)

    def test_render_pdf_of_a_book_with_no_pages_prints_each_panel(self):
        book = scenet.compile("cast: {a: {reference: alice}}\npanels: {one: {}, two: {}}")
        assert len(PdfReader(io.BytesIO(render_pdf(book.core))).pages) == 2

    def test_a_panel_on_no_page_is_not_printed(self):
        book = scenet.compile(
            "cast: {a: {reference: alice}}\npanels: {one: {}, two: {}}\n"
            "pages: [{tiers: [{panels: [one]}]}]"
        )
        assert len(PdfReader(io.BytesIO(render_pdf(book.core))).pages) == 1

    def test_a_page_placing_a_panel_the_book_does_not_hold_is_refused(self):
        whole = scenet.compile(SCENE).core
        book = BookCore(panels=whole.panels[:2], pages=whole.pages)
        said = "the page places panel 'three', which this book does not hold"
        with pytest.raises(RenderError, match=f"^{said}$"):
            render_page(book, 1)
        with pytest.raises(RenderError, match=f"^{said}$"):
            render_pdf(book)

    def test_each_panel_by_its_id(self):
        core = scenet.compile(SCENE).core
        assert list(core.cores()) == ["one", "two", "three"]
        assert core.cores()["two"] == core.panels[1].core


def _load(name: str) -> ModuleType:
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class TestTheGoldensHoldNoBook:
    """A book is the panel and page Cores the goldens hold already, in one file: the
    goldens keep those, and this file holds the book to them instead."""

    def test_the_updater_keeps_no_book_core_and_digests_none(self):
        update_golden = _load("update_golden")
        written = {
            "24-page.book.core.json": b"{}",
            "24-page.page-1.core.json": b"{}",
            "24-page.page-1.svg": b"<svg/>",
        }
        cores, digests = update_golden.goldens(written)
        assert sorted(cores) == ["24-page.page-1.core.json"]
        assert sorted(digests) == ["24-page.page-1.svg"]

    def test_no_book_is_in_the_goldens(self):
        assert not list((ROOT / "tests" / "golden" / "core").glob("*.book.core.json"))
        digests = json.loads((ROOT / "tests" / "golden" / "digests.json").read_text())
        assert not [name for name in digests if ".book." in name]


class TestTheSchema:
    def test_the_command_writes_it(self, tmp_path: Path):
        target = tmp_path / "book.json"
        assert main(["schema", "--book-core", "-o", str(target)]) == 0
        expected = json.dumps(book_core_schema(), indent=2, sort_keys=True) + "\n"
        assert target.read_text(encoding="utf-8") == expected

    def test_the_editor_ships_it(self):
        shipped = ROOT / "editor" / "schemas" / "book-core.schema.json"
        expected = json.dumps(book_core_schema(), indent=2, sort_keys=True) + "\n"
        assert shipped.read_text(encoding="utf-8") == expected

    def test_the_site_serves_it_at_the_address_a_book_names(self, tmp_path: Path):
        for needed in ("site_versions", "build_spec"):
            _load(needed)
        build_site = _load("build_site")
        build_site.publish_schemas(tmp_path, "https://creatoan.github.io/scenet/dev")
        served = tmp_path / "schemas" / "core" / "2.1" / "book.schema.json"
        assert json.loads(served.read_text(encoding="utf-8"))["title"] == "Scenet Book Core"


#: A test module asking for `built`, as the tests above do; run in two sessions by the test below.
_ASKS_FOR_A_BUILD = """
from pathlib import Path

from tests.test_book_render import GALLERY, built  # noqa: F401


def test_a_build_is_there(built):
    folder = built(GALLERY / "01-two-characters.panel.yaml")
    assert (folder / "01-two-characters.svg").is_file()
"""

#: What mutmut does, and nothing else does: one process, one pytest session after another,
#: each with a basetemp of its own, and the earlier one deleted by then.
_TWO_SESSIONS = """
import shutil
import sys
from pathlib import Path

import pytest

root, work = Path(sys.argv[1]), Path(sys.argv[2])
sys.path.insert(0, str(root))
codes = []
for number in (1, 2):
    basetemp = work / f"basetemp-{number}"
    codes.append(
        int(
            pytest.main(
                [str(work / "test_asks_for_a_build.py"), "-q", "-o", "addopts=",
                 "-p", "no:cacheprovider", "--rootdir", str(work), "--basetemp", str(basetemp)]
            )
        )
    )
    shutil.rmtree(basetemp, ignore_errors=True)
print(codes)
sys.exit(max(codes))
"""


class TestTheBuildsLiveAsLongAsTheSessionThatMadeThem:
    def test_a_second_session_in_the_same_process_builds_its_own(self, tmp_path: Path):
        """mutmut runs pytest in one process for its stats, its clean run and its mutants.

        Another run's pytest then deletes the numbered temporary folders of those sessions
        that ended, so a cache outliving its session handed a later one a folder that was
        gone: `FileNotFoundError` in mutation shard 3's clean run, which passed alone.
        """
        (tmp_path / "test_asks_for_a_build.py").write_text(_ASKS_FOR_A_BUILD, encoding="utf-8")
        driver = tmp_path / "two_sessions.py"
        driver.write_text(_TWO_SESSIONS, encoding="utf-8")
        run = subprocess.run(  # noqa: S603 -- this interpreter, running a literal script
            [sys.executable, str(driver), str(ROOT), str(tmp_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert run.returncode == 0, run.stdout + run.stderr
        assert run.stdout.strip().endswith("[0, 0]")
