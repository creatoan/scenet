"""A Book Core: every panel and page of a document, in one Core document (#436).

The third kind of Core under format 2, beside the Panel Core and the Page Core: a header of
its own, the panels in reading order, each a whole Panel Core under its id, and the Page Cores.
Each document in it is written exactly as its own file is, so a book is the files it stands
for, value for value; and reading one back holds them together -- every frame names a panel
the book holds, every id is one panel's, every document is of the book's version.
"""

import copy
import json
import warnings
from functools import cache
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator
from jsonschema.protocols import Validator
from pydantic import ValidationError

import scenet
from scenet import Book, BookCore, BookPanel, PageCore, PanelCore
from scenet.core import BOOK_CORE_SCHEMA, CORE_FORMAT_VERSION, DEEPEST, PANEL_ID_PATTERN
from scenet.errors import CoreSyntaxError
from scenet.ir import Face
from scenet.lettering import shipped_by_digest
from scenet.schema import book_core_schema, core_schema, page_core_schema

ROOT = Path(__file__).resolve().parent.parent
GALLERY = ROOT / "examples" / "gallery"
CORES = ROOT / "tests" / "golden" / "core"

#: Every gallery document, as `scenet build` reads them for the goldens.
DOCUMENTS = sorted(
    path
    for path in GALLERY.iterdir()
    if path.name.endswith((".panel.yaml", ".scene.yaml", ".script"))
)

SCENE = (
    "cast: {a: {reference: alice}}\n"
    "panels: {one: {}, two: {}, three: {}}\n"
    "pages: [{tiers: [{panels: [one, two]}]}, {tiers: [{panels: [three]}]}]\n"
)
INSETS = (ROOT / "examples" / "gallery" / "26-insets.scene.yaml").read_text(encoding="utf-8")


@cache
def _book(path: Path) -> Book:
    return scenet.compile(path)


@cache
def _scene() -> Book:
    return scenet.compile(SCENE)


def _payload(book: Book | None = None) -> dict[str, Any]:
    return json.loads((book or _scene()).core.to_json())


def _stem(path: Path) -> str:
    for suffix in (".panel.yaml", ".scene.yaml", ".script"):
        if path.name.endswith(suffix):
            return path.name.removesuffix(suffix)
    raise AssertionError(path)


def _refused(payload: object) -> str:
    with pytest.raises(CoreSyntaxError) as caught:
        BookCore.from_json(json.dumps(payload))
    return str(caught.value)


class TestTheGalleryAsBooks:
    @pytest.mark.parametrize("path", DOCUMENTS, ids=lambda path: path.name)
    def test_a_book_reads_back_as_itself_and_writes_the_same_bytes(self, path: Path):
        core = _book(path).core
        written = core.to_json()
        assert BookCore.from_json(written) == core
        assert BookCore.from_json(written).to_json() == written
        assert core.to_json() == written

    @pytest.mark.parametrize("path", DOCUMENTS, ids=lambda path: path.name)
    def test_each_document_in_it_is_its_own_file_value_for_value(self, path: Path):
        """A panel's entry is its golden `.core.json`, and a page its page's."""
        book = _book(path)
        payload = json.loads(book.core.to_json())
        assert [entry["id"] for entry in payload["panels"]] == list(book.panels)
        single = list(book.panels) == ["panel"]
        stem = _stem(path)
        for entry in payload["panels"]:
            name = f"{stem}.core.json" if single else f"{stem}.{entry['id']}.core.json"
            assert entry["core"] == json.loads((CORES / name).read_text(encoding="utf-8")), name
        assert len(payload["pages"]) == len(book.pages)
        for number, page in enumerate(payload["pages"], start=1):
            name = f"{stem}.page-{number}.core.json"
            assert page == json.loads((CORES / name).read_text(encoding="utf-8")), name

    @pytest.mark.parametrize("path", DOCUMENTS, ids=lambda path: path.name)
    def test_the_book_schema_accepts_it(self, path: Path):
        document = json.loads(_book(path).core.to_json())
        errors = [
            f"{'/'.join(map(str, error.absolute_path))}: {error.message[:120]}"
            for error in _validator().iter_errors(document)
        ]
        assert not errors


@cache
def _validator() -> Validator:
    return Draft202012Validator(book_core_schema())


class TestTheDocument:
    def test_its_header_is_a_book_of_this_version(self):
        payload = _payload()
        assert payload["format"] == "scenet.book"
        assert payload["format_version"] == CORE_FORMAT_VERSION
        assert payload["$schema"] == BOOK_CORE_SCHEMA
        assert BOOK_CORE_SCHEMA.endswith(f"/core/{CORE_FORMAT_VERSION}/book.schema.json")
        assert payload["units"] == "0.1mm"

    def test_its_panels_are_in_reading_order_and_its_pages_in_order(self):
        core = _scene().core
        assert [panel.id for panel in core.panels] == ["one", "two", "three"]
        assert [len(page.frames) for page in core.pages] == [2, 1]
        assert all(isinstance(panel, BookPanel) for panel in core.panels)
        assert all(isinstance(page, PageCore) for page in core.pages)

    def test_the_book_is_built_from_the_panels_and_pages_so_it_cannot_drift(self):
        book = _scene()
        assert [panel.core for panel in book.core.panels] == [
            result.core for result in book.panels.values()
        ]
        assert book.core.pages == book.pages
        assert book.core == book.core

    def test_a_scene_with_no_pages_still_writes_its_pages(self):
        payload = _payload(scenet.compile("cast: {a: {reference: alice}}\npanels: {one: {}}"))
        assert payload["pages"] == []
        assert "meta" not in payload

    def test_meta_is_written_when_it_holds_something_and_reads_back(self):
        core = _scene().core.model_copy(update={"meta": {"title": "Night", "n": [1, 2]}})
        payload = json.loads(core.to_json())
        assert payload["meta"] == {"n": [1, 2], "title": "Night"}
        assert BookCore.from_json(core.to_json()).meta == {"title": "Night", "n": [1, 2]}

    def test_its_digests_are_every_file_it_names_once_in_order(self):
        book = _book(GALLERY / "39-warm-caption.panel.yaml")
        digests = book.core.digests()
        assert len(digests) == len(set(digests))
        named = [
            *(font.sha256 for font in book.core.panels[0].core.fonts.values()),
        ]
        assert set(digests) == set(named)
        shipped = shipped_by_digest()
        assert all(digest in book.resources or digest in shipped for digest in digests)

    def test_its_digests_are_in_the_order_face_lists_the_faces_compiled_or_read_back(self):
        """A panel read back holds its fonts in the order its file wrote them -- by name --
        and a compiled one in the order it was lettered: the digests are in neither, but in
        the order :class:`Face` lists the faces, so the same book lists them the same."""
        core = _book(GALLERY / "28-emphasis.panel.yaml").core
        fonts = core.panels[0].core.fonts
        expected = tuple(fonts[face].sha256 for face in Face if face in fonts)
        assert len(set(expected)) == len(expected) >= 3
        read = BookCore.from_json(core.to_json())
        assert [face.value for face in read.panels[0].core.fonts] == sorted(
            face.value for face in fonts
        )
        assert (
            tuple(read.panels[0].core.fonts[face].sha256 for face in read.panels[0].core.fonts)
            != expected
        )
        assert core.digests() == expected
        assert read.digests() == expected

    def test_its_digests_include_the_picture_a_panel_is_drawn_over(self):
        paths = [path for path in DOCUMENTS if _book(path).resources]
        assert paths
        for path in paths:
            book = _book(path)
            assert set(book.resources) <= set(book.core.digests()), path.name

    def test_a_digest_two_panels_name_is_listed_once(self):
        book = _book(GALLERY / "13-comic-script.script")
        assert len(book.panels) > 1
        digests = book.core.digests()
        assert digests
        assert len(digests) == len(set(digests))
        assert list(digests) == list(dict.fromkeys(digests))


class TestQualifiedIds:
    """A panel's id is an id, or ids joined by `/`: `chapter/panel` (#432)."""

    @pytest.mark.parametrize("name", ["a", "a/b", "chapter-1/page/3", "1"])
    def test_an_id_or_ids_joined_by_a_slash_is_read(self, name: str):
        payload = _payload()
        old = payload["panels"][0]["id"]
        payload["panels"][0]["id"] = name
        for page in payload["pages"]:
            for frame in page["frames"]:
                if frame["panel"] == old:
                    frame["panel"] = name
        assert BookCore.from_json(json.dumps(payload)).panels[0].id == name
        assert _validator().is_valid(payload)

    @pytest.mark.parametrize(
        "name",
        ["a//b", "/a", "a/", "", "/", "a b", "left_of", "a/left_of", "a.b", "x-a/b", "a/x-b"],
    )
    def test_anything_else_is_refused_where_it_is(self, name: str):
        payload = _payload()
        payload["panels"][2]["id"] = name
        payload["pages"][1]["frames"][0]["panel"] = name
        message = _refused(payload)
        assert message.startswith("invalid Book Core:\n  at panels.2.id:"), message
        assert not _validator().is_valid(payload)

    @pytest.mark.parametrize("name", ["a" * 64, "a" * 64 + "/" + "b" * 64])
    def test_each_part_is_as_long_as_an_id_may_be(self, name: str):
        payload = _payload()
        payload["panels"][2]["id"] = name
        payload["pages"][1]["frames"][0]["panel"] = name
        assert BookCore.from_json(json.dumps(payload)).panels[2].id == name
        assert _validator().is_valid(payload)
        payload["panels"][2]["id"] = payload["pages"][1]["frames"][0]["panel"] = name + "c"
        assert "at panels.2.id" in _refused(payload)
        assert not _validator().is_valid(payload)


class TestWhatHoldsABookTogether:
    def test_a_frame_naming_a_panel_the_book_does_not_hold_is_refused(self):
        payload = _payload()
        payload["pages"][1]["frames"][0]["panel"] = "four"
        assert "at pages.1.frames.0.panel:" in _refused(payload)

    def test_an_inset_set_into_a_panel_the_book_does_not_hold_is_refused(self):
        payload = _payload(scenet.compile(INSETS, path=GALLERY / "26-insets.scene.yaml"))
        page = payload["pages"][0]
        index = next(i for i, frame in enumerate(page["frames"]) if "inset_of" in frame)
        page["frames"][index]["inset_of"] = "elsewhere"
        assert f"at pages.0.frames.{index}.inset_of:" in _refused(payload)

    def test_two_panels_of_one_id_are_refused_at_the_second(self):
        payload = _payload()
        payload["panels"][2]["id"] = "one"
        assert "at panels.2.id:" in _refused(payload)

    def test_two_panels_of_one_id_built_in_python_are_refused_in_the_readers_words(self):
        """Not only read back: `cores()` would keep the last, and a panel would go unprinted."""
        panels = _scene().core.panels
        twice = BookPanel(id=panels[0].id, core=panels[1].core)
        with pytest.raises(ValidationError) as caught:
            BookCore(panels=(panels[0], twice), pages=())
        assert (
            'at panels.1.id: "one" is the id of panels.0 already, and each panel in a book has '
            "its own"
        ) in str(caught.value)

    def test_a_panel_on_no_page_is_held(self):
        payload = _payload()
        payload["pages"] = payload["pages"][:1]
        assert [p.id for p in BookCore.from_json(json.dumps(payload)).panels][2] == "three"

    @pytest.mark.parametrize(
        ("where", "key"),
        [
            (("panels", 1, "core"), "format_version"),
            (("panels", 1, "core"), "format"),
            (("pages", 1), "format_version"),
            (("pages", 1), "format"),
        ],
    )
    def test_a_document_in_it_that_does_not_name_its_header_is_refused(
        self, where: tuple[str | int, ...], key: str
    ):
        payload = _payload()
        node: Any = payload
        for part in where:
            node = node[part]
        del node[key]
        at = ".".join(map(str, (*where, key)))
        assert f"at {at}:" in _refused(payload)

    @pytest.mark.parametrize("where", [("panels", 0, "core"), ("pages", 0)])
    def test_a_document_in_it_of_another_version_is_refused(self, where: tuple[str | int, ...]):
        payload = _payload()
        node: Any = payload
        for part in where:
            node = node[part]
        node["format_version"] = "2.1"
        at = ".".join(map(str, (*where, "format_version")))
        assert f"at {at}:" in _refused(payload)

    def test_a_page_where_a_panel_is_is_refused(self):
        payload = _payload()
        payload["panels"][0]["core"] = payload["pages"][0]
        assert "at panels.0.core.format:" in _refused(payload)

    def test_a_panel_where_a_page_is_is_refused(self):
        payload = _payload()
        payload["pages"][0] = payload["panels"][0]["core"]
        assert "at pages.0.format:" in _refused(payload)

    def test_a_value_of_the_wrong_type_inside_a_panel_is_refused_where_it_is(self):
        payload = _payload()
        payload["panels"][1]["core"]["width"] = "wide"
        assert _refused(payload) == (
            'invalid Book Core:\n  at panels.1.core.width: "wide" is a string, and the format '
            "has a number here"
        )

    def test_a_value_of_the_wrong_type_inside_a_page_is_refused_where_it_is(self):
        payload = _payload()
        payload["pages"][0]["frames"][0]["x"] = True
        assert _refused(payload) == (
            "invalid Book Core:\n  at pages.0.frames.0.x: true is a boolean, and the format "
            "has a number here"
        )

    def test_a_value_of_the_wrong_type_is_said_before_a_header_in_it_is(self):
        """The types are read first, as in any Core: a header is checked in a book whose
        types are what the format says."""
        payload = _payload()
        payload["panels"][2]["core"]["height"] = [1]
        payload["pages"][0]["format_version"] = "2.1"
        assert _refused(payload) == (
            "invalid Book Core:\n  at panels.2.core.height: [1] is an array, and the format "
            "has a number here"
        )

    def test_a_panel_entry_without_its_core_is_refused_where_it_is(self):
        payload = _payload()
        payload["panels"].append({"id": "four"})
        assert (
            _refused(payload)
            == "invalid Book Core:\n  at panels.3.core: an item of 'panels' needs 'core'"
        )

    def test_a_book_of_nothing_is_read(self):
        """No panels and no pages: a book of nothing, which reads, as a page of no frames does."""
        payload = _payload()
        payload["panels"] = []
        payload["pages"] = []
        core = BookCore.from_json(json.dumps(payload))
        assert core.panels == ()
        assert core.pages == ()
        assert core.digests() == ()

    @pytest.mark.parametrize("where", [(), ("panels", 1, "core"), ("pages", 1)])
    def test_an_extension_it_requires_and_this_does_not_implement_is_refused(
        self, where: tuple[str | int, ...]
    ):
        payload = _payload()
        node: Any = payload
        for part in where:
            node = node[part]
        node["extensions_required"] = ["org.example.glow"]
        node["extensions"] = {"org.example.glow": 1}
        message = _refused(payload)
        assert '"org.example.glow"' in message
        if where:
            assert ".".join(map(str, where)) in message

    def test_a_book_without_a_header_is_refused_not_upgraded(self):
        payload = _payload()
        for key in ("$schema", "format", "format_version", "units"):
            del payload[key]
        assert _refused(payload) == (
            'this Book Core has no header: a book is of format 2, and names its "format", '
            '"scenet.book", and its "format_version", "2.0". Format 1 had no books, so there '
            "is none to upgrade."
        )

    def test_a_panel_core_is_not_a_book_nor_a_book_a_panel_core(self):
        panel = scenet.compile_panel("cast: {a: {reference: alice}}").core.to_json()
        with pytest.raises(CoreSyntaxError):
            BookCore.from_json(panel)
        with pytest.raises(CoreSyntaxError):
            PanelCore.from_json(_scene().core.to_json())
        with pytest.raises(CoreSyntaxError):
            PageCore.from_json(_scene().core.to_json())


class TestANewerMinor:
    def test_a_key_a_newer_minor_wrote_inside_a_panel_is_said_once_and_left_out(self):
        payload = _payload()
        payload["format_version"] = "2.3"
        for entry in payload["panels"]:
            entry["core"]["format_version"] = "2.3"
        for page in payload["pages"]:
            page["format_version"] = "2.3"
        payload["panels"][1]["core"]["flair"] = 1
        payload["panels"][2]["core"]["flair"] = 2
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            core = BookCore.from_json(json.dumps(payload))
        assert len(caught) == 1
        assert "PanelCore.flair" in str(caught[0].message)
        assert core == _scene().core

    def test_under_this_version_the_same_key_is_refused(self):
        payload = _payload()
        payload["panels"][1]["core"]["flair"] = 1
        assert "flair" in _refused(payload)


class TestTheSchema:
    def test_it_is_a_valid_schema_that_says_what_it_describes(self):
        schema = book_core_schema()
        Draft202012Validator.check_schema(schema)
        assert schema["title"] == "Scenet Book Core"
        assert schema["$id"] == BOOK_CORE_SCHEMA

    def test_every_document_in_it_names_its_header(self):
        payload = _payload()
        assert _validator().is_valid(payload)
        for where in (payload["panels"][0]["core"], payload["pages"][0]):
            broken = copy.deepcopy(payload)
            for document in (broken["panels"][0]["core"], broken["pages"][0]):
                if document == where:
                    del document["format_version"]
            assert not _validator().is_valid(broken)

    def test_the_panel_and_page_schemas_are_the_ones_they_were(self):
        """The book adds a schema; the panel's and the page's are not touched by it."""
        for make, name in ((core_schema, "core"), (page_core_schema, "page-core")):
            shipped = ROOT / "editor" / "schemas" / f"{name}.schema.json"
            written = json.dumps(make(), indent=2, sort_keys=True) + "\n"
            assert shipped.read_text(encoding="utf-8") == written

    def test_a_panel_id_pattern_is_written_once(self):
        text = json.dumps(book_core_schema())
        assert text.count(json.dumps(PANEL_ID_PATTERN)) == 1


def _nest(levels: int) -> object:
    """A value that nests `levels` deep, counting itself."""
    value: object = []
    for _ in range(levels - 1):
        value = [value]
    return value


class TestHowDeepABookNests:
    """Each document in a book nests as deep as its own file may, and no deeper: the levels
    the book puts it under are the book's, not the document's."""

    @staticmethod
    def _depth_of_extras(document: dict[str, Any], deepest: int) -> dict[str, Any]:
        """The document with an `extras` value that makes it nest `deepest` deep in all."""
        return {**document, "extras": {"deep": _nest(deepest - 2)}}

    def test_a_panel_at_the_deepest_its_file_may_be_reads_alone_and_in_a_book(self):
        payload = _payload()
        panel = self._depth_of_extras(payload["panels"][0]["core"], DEEPEST)
        PanelCore.from_json(json.dumps(panel))
        payload["panels"][0]["core"] = panel
        assert BookCore.from_json(json.dumps(payload)).panels[0].core.extras == panel["extras"]

    def test_a_page_at_the_deepest_its_file_may_be_reads_alone_and_in_a_book(self):
        payload = _payload()
        page = self._depth_of_extras(payload["pages"][0], DEEPEST)
        PageCore.from_json(json.dumps(page))
        payload["pages"][0] = page
        assert BookCore.from_json(json.dumps(payload)).pages[0].extras == page["extras"]

    @pytest.mark.parametrize("where", [("panels", 1, "core"), ("pages", 1)])
    def test_a_document_in_it_one_deeper_is_refused_where_it_is(self, where: tuple[str | int, ...]):
        payload = _payload()
        parent: Any = payload
        for part in where[:-1]:
            parent = parent[part]
        parent[where[-1]] = self._depth_of_extras(parent[where[-1]], DEEPEST + 1)
        assert _refused(payload) == (
            f"invalid Book Core:\n  at {'.'.join(map(str, where))}: it nests more than "
            f"{DEEPEST} deep, which no document does"
        )

    def test_the_book_itself_nests_as_deep_as_a_document_may(self):
        payload = _payload()
        payload["meta"] = {"deep": _nest(DEEPEST - 2)}
        assert BookCore.from_json(json.dumps(payload)).meta == payload["meta"]
        payload["meta"] = {"deep": _nest(DEEPEST - 1)}
        assert _refused(payload) == (
            f"not JSON a Core can hold: it nests more than {DEEPEST} deep, which no document does"
        )
