"""The documentation shows the gallery: every example's picture, exactly as it compiles (#243).

Each gallery example has its pictures under `docs/images/gallery/`: the document drawn whole,
as `scenet build` writes it -- its pages, or else its strip, or else its one panel. They are
golden outputs, rewritten with the others by `scripts/update_golden.py`, so here each is held
to the digest of the build it is a copy of: a picture in the documentation cannot drift from
what the compiler draws.

An example lettered over a picture of its own is shown as the build with `--embed-images`
writes it. A picture an SVG only links is missing from it wherever it is shown as an image --
on a page of the documentation, in the README -- since an SVG loaded that way may load nothing
from outside itself.
"""

import hashlib
import html
import importlib.util
import json
import re
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import yaml
from markdown_it import MarkdownIt

from tests import myst

ROOT = Path(__file__).resolve().parents[1]
GALLERY = ROOT / "examples" / "gallery"
DIGESTS: dict[str, str] = json.loads(
    (ROOT / "tests" / "golden" / "digests.json").read_text(encoding="utf-8")
)
MANIFEST: dict[str, Any] = yaml.safe_load((GALLERY / "manifest.yaml").read_text(encoding="utf-8"))
ENTRIES: list[dict[str, Any]] = MANIFEST["examples"]
DOCS = ROOT / "docs"
PAGE = DOCS / "gallery.md"
EXAMPLES = DOCS / "gallery"
PLAYGROUND = "https://creatoan.github.io/scenet/playground/"


def _load(name: str) -> ModuleType:
    """Import a script from `scripts/`, which is not a package."""
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


update_golden = _load("update_golden")
PICTURES: dict[Path, str] = update_golden.pictures(DIGESTS)
FOLDER: Path = update_golden.GALLERY_PICTURES
SHOWN = sorted(picture for picture in PICTURES if picture.parent == FOLDER)


def _stem(file: str) -> str:
    return file.split(".", maxsplit=1)[0]


def _pictures_of(entry: dict[str, Any]) -> list[Path]:
    return [picture for picture in SHOWN if _stem(picture.name) == _stem(entry["file"])]


class TestEveryPictureIsAGolden:
    @pytest.mark.parametrize(
        ("picture", "golden"),
        sorted(PICTURES.items()),
        ids=[picture.relative_to(ROOT).as_posix() for picture in sorted(PICTURES)],
    )
    def test_it_is_the_build_it_is_named_after(self, picture: Path, golden: str):
        assert picture.is_file(), f"{picture.name} is missing; run `{update_golden.COMMAND}`"
        digest = hashlib.sha256(picture.read_bytes()).hexdigest()
        assert digest == DIGESTS[golden], f"{picture.name} is stale; run `{update_golden.COMMAND}`"

    def test_every_example_has_its_pictures(self):
        assert [entry["file"] for entry in ENTRIES if not _pictures_of(entry)] == []

    def test_the_folder_holds_nothing_else(self):
        assert sorted(FOLDER.iterdir()) == SHOWN

    @pytest.mark.parametrize(
        "entry",
        [entry for entry in ENTRIES if update_golden.lettered_over_a_picture(entry)],
        ids=lambda entry: entry["file"],
    )
    def test_a_picture_it_is_lettered_over_is_written_in(self, entry: dict[str, Any]):
        for picture in _pictures_of(entry):
            svg = picture.read_text(encoding="utf-8")
            assert 'xlink:href="data:image/' in svg, picture.name
            assert 'xlink:href="art/' not in svg, picture.name

    def test_the_others_are_the_build_without_embedding(self):
        """Embedding changes nothing in a document with no picture of its own, so only the
        examples that have one are built a second time."""
        for entry in ENTRIES:
            embedded = update_golden.lettered_over_a_picture(entry)
            for picture in _pictures_of(entry):
                assert PICTURES[picture].startswith(update_golden.EMBEDDED) == embedded


class TestWhatShowsADocument:
    """A document is shown whole: by its pages, or else its strip, or else its one panel."""

    def test_one_panel_is_its_svg_without_the_overlays(self):
        names = ["a.svg", "a.debug.svg", "a.depth.svg", "a.mask.svg", "a.core.json"]
        assert update_golden.shown("a", names) == ["a.svg"]

    def test_several_panels_are_their_strip(self):
        assert update_golden.shown("a", ["a.x.svg", "a.y.svg", "a.strip.svg"]) == ["a.strip.svg"]

    def test_pages_come_before_the_strip_in_order(self):
        names = ["a.page-10.svg", "a.page-2.svg", "a.page-1.svg", "a.strip.svg", "a.x.svg"]
        assert update_golden.shown("a", names) == ["a.page-1.svg", "a.page-2.svg", "a.page-10.svg"]

    def test_another_document_is_not_this_one(self):
        assert update_golden.shown("a", ["ab.svg", "a.x.svg", "b/a.y.svg"]) == ["a.x.svg"]

    @pytest.mark.parametrize("names", [[], ["a.x.svg", "a.y.svg"]])
    def test_nothing_to_show_is_refused(self, names: list[str]):
        with pytest.raises(ValueError, match="'a'"):
            update_golden.shown("a", names)


def _display_order() -> list[tuple[str, list[dict[str, Any]]]]:
    """The playground's menu (`grouped()` in playground/src/gallery.ts): by group, in the
    order `groups:` names them, each in the manifest's order with the opening example first."""
    order = []
    for group in MANIFEST["groups"]:
        members = [entry for entry in ENTRIES if entry["group"] == group]
        start = [entry for entry in members if entry["id"] == MANIFEST["start"]]
        order.append((group, start + [entry for entry in members if entry not in start]))
    return order


def _entries_on_the_page() -> dict[str, str]:
    """The text under each `###` heading of the page, by the heading."""
    sections = myst.sections(PAGE.read_text(encoding="utf-8"))
    return {
        section.heading.text: section.text for section in sections if section.heading.level == 3
    }


def _accessible_text(picture: Path) -> str:
    """What the SVG says to a screen reader: its titles, in order."""
    titles = re.findall(r"<title>(.*?)</title>", picture.read_text(encoding="utf-8"), re.DOTALL)
    return " ".join(html.unescape(title) for title in titles)


def _images(markdown: str) -> list[tuple[str, str]]:
    """Every image the Markdown shows, as CommonMark reads it: its source and its alt text.

    Read from the parse rather than the rendered HTML, whose alt text markdown-it-py writes
    without the characters a backslash escapes.
    """
    return [
        (str(child.attrs["src"]), "".join(text.content for text in child.children or []))
        for token in MarkdownIt("commonmark").parse(markdown)
        if token.type == "inline"
        for child in token.children or []
        if child.type == "image"
    ]


def _card_of(entry: dict[str, Any]) -> str:
    """The text under an example's `###` heading on the Gallery page: its card."""
    return _entries_on_the_page()[entry["title"]]


def _example_page(entry: dict[str, Any]) -> Path:
    """An example's own page, named by its stable id, never by its position or its file."""
    return EXAMPLES / f"{entry['id']}.md"


class TestTheGalleryPage:
    """`docs/gallery.md`, generated from the manifest by `scripts/build_spec.py`: a grid of
    cards, a chapter at a time, each in the order the playground's menu offers them. A card is
    a thumbnail -- the example's first picture -- and its summary, and opens the example's own
    page (#394)."""

    def test_it_holds_every_example_once_in_the_menus_order(self):
        expected = [
            heading
            for group, members in _display_order()
            for heading in [(2, group), *((3, entry["title"]) for entry in members)]
        ]
        headings = myst.headings(PAGE.read_text(encoding="utf-8"))
        found = [(heading.level, heading.text) for heading in headings if heading.level > 1]
        assert found == expected

    def test_every_heading_has_an_anchor_of_its_own(self):
        slugs = [heading.anchor for heading in myst.headings(PAGE.read_text(encoding="utf-8"))]
        assert len(slugs) == len(set(slugs))

    @pytest.mark.parametrize("entry", ENTRIES, ids=[entry["file"] for entry in ENTRIES])
    def test_a_card_is_a_thumbnail_of_the_first_picture_that_opens_the_example(
        self, entry: dict[str, Any]
    ):
        card = _card_of(entry)
        first = _pictures_of(entry)[0]
        assert _images(card) == [
            (first.relative_to(DOCS).as_posix(), _accessible_text(first)),
        ]
        assert f"]({_example_page(entry).relative_to(DOCS).as_posix()})" in card
        assert entry["summary"] in card

    @pytest.mark.parametrize("entry", ENTRIES, ids=[entry["file"] for entry in ENTRIES])
    def test_a_card_carries_no_source(self, entry: dict[str, Any]):
        tokens = MarkdownIt("commonmark").parse(_card_of(entry))
        assert [token for token in tokens if token.type == "fence"] == []

    def test_every_picture_has_alt_text(self):
        assert [
            src for src, alt in _images(PAGE.read_text(encoding="utf-8")) if not alt.strip()
        ] == []

    def test_its_introduction_is_two_sentences_for_authors(self):
        text = PAGE.read_text(encoding="utf-8")
        intro = text.split("# Gallery\n", 1)[1].split("\n## ", 1)[0].strip()
        assert len(re.findall(r"[.!?](?:\s|$)", intro)) == 2
        assert "digest" not in intro.lower()
        assert "golden" not in intro.lower()

    def test_it_is_in_the_documentations_contents(self):
        home = (DOCS / "index.md").read_text(encoding="utf-8")
        toctree = re.search(r"```\{toctree\}(.*?)```", home, re.DOTALL)
        assert toctree
        assert "Gallery <gallery>" in toctree.group(1).splitlines()


class TestEveryExampleHasItsOwnPage:
    """`docs/gallery/<id>.md`: the whole picture, its source beside it, the link that opens it
    in the playground and the page that explains it."""

    def test_there_is_one_page_per_example_and_no_other(self):
        assert sorted(path.name for path in EXAMPLES.glob("*.md")) == sorted(
            f"{entry['id']}.md" for entry in ENTRIES
        )

    @pytest.mark.parametrize("entry", ENTRIES, ids=[entry["id"] for entry in ENTRIES])
    def test_it_shows_its_title_summary_and_every_picture(self, entry: dict[str, Any]):
        text = _example_page(entry).read_text(encoding="utf-8")
        headings = myst.headings(text)
        assert (1, entry["title"]) == (headings[0].level, headings[0].text)
        assert entry["summary"] in text
        assert _images(text) == [
            (f"../{picture.relative_to(DOCS).as_posix()}", _accessible_text(picture))
            for picture in _pictures_of(entry)
        ]

    @pytest.mark.parametrize("entry", ENTRIES, ids=[entry["id"] for entry in ENTRIES])
    def test_it_opens_in_the_playground_and_says_where_to_read(self, entry: dict[str, Any]):
        """Written in full, as GitHub needs it; `docs/conf.py` makes the playground link
        relative in each version of the site, so it opens that version's playground."""
        text = _example_page(entry).read_text(encoding="utf-8")
        assert f"[Open in the playground]({PLAYGROUND}#example={entry['id']})" in text
        assert f"[Read about it](../{entry['doc']})" in text

    @pytest.mark.parametrize("entry", ENTRIES, ids=[entry["id"] for entry in ENTRIES])
    def test_it_links_back_to_its_card(self, entry: dict[str, Any]):
        text = _example_page(entry).read_text(encoding="utf-8")
        assert f"(../gallery.md#{myst.slug(entry['title'])})" in text

    @pytest.mark.parametrize("entry", ENTRIES, ids=[entry["id"] for entry in ENTRIES])
    def test_it_shows_its_source(self, entry: dict[str, Any]):
        text = _example_page(entry).read_text(encoding="utf-8")
        source = (GALLERY / entry["file"]).read_text(encoding="utf-8")
        tokens = MarkdownIt("commonmark").parse(text.split("---\n", 2)[2])
        assert [token.content for token in tokens if token.type == "fence"] == [source]

    @pytest.mark.parametrize("entry", ENTRIES, ids=[entry["id"] for entry in ENTRIES])
    def test_it_is_not_in_a_table_of_contents_but_is_reached_from_the_grid(
        self, entry: dict[str, Any]
    ):
        assert _example_page(entry).read_text(encoding="utf-8").startswith("---\norphan: true\n---")


class TestTheMaintainersHaveTheDigestExplanation:
    """What the gallery page once said to every visitor -- each picture is a golden output,
    held to its digest -- is for the maintainers, whose guide now carries it (#394)."""

    PAGE = DOCS / "maintainer" / "gallery_pictures.md"

    def test_the_page_explains_the_digests(self):
        text = self.PAGE.read_text(encoding="utf-8")
        assert "digest" in text
        assert update_golden.COMMAND in text

    def test_it_is_in_the_maintainer_contents(self):
        index = (DOCS / "maintainer" / "index.md").read_text(encoding="utf-8")
        assert "gallery_pictures" in index.splitlines()


#: The gallery's copy of the language reference's complete example (#243).
COMPLETE = GALLERY / "71-a-complete-panel.panel.yaml"


def _without_its_comment(path: Path) -> str:
    """A gallery document less the comment that introduces it there."""
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    while lines and (lines[0].startswith("#") or not lines[0].strip()):
        lines.pop(0)
    return "".join(lines)


class TestTheReferenceIsInTheGallery:
    """What the language reference shows as a whole is a gallery example, so it has a picture,
    and the test suite compiles it."""

    def test_its_complete_example_is_the_gallerys(self):
        overview = (LANGUAGE / "index.md").read_text(encoding="utf-8")
        block = re.search(r"## A complete example\n\n```yaml\n(.*?)```", overview, re.DOTALL)
        assert block, "the reference shows a complete example"
        assert block.group(1) == _without_its_comment(COMPLETE)

    def test_the_example_points_back_at_it(self):
        (entry,) = [entry for entry in ENTRIES if entry["file"] == COMPLETE.name]
        assert entry["doc"] == "reference/language/index.md#a-complete-example"

    def test_one_example_sets_every_horizon_in_one_place(self):
        """`horizon` has an example of its own: the same place under each horizon."""
        (entry,) = [
            entry
            for entry in ENTRIES
            if entry["doc"] == "reference/language/setting.md#settinghorizon"
        ]
        document = yaml.safe_load((GALLERY / entry["file"]).read_text(encoding="utf-8"))
        settings = [panel["setting"] for panel in document["panels"].values()]
        assert sorted(setting["horizon"] for setting in settings) == ["high", "low", "mid"]
        assert len({setting["place"] for setting in settings}) == 1


#: The language reference: a page per block, and an overview.
LANGUAGE = DOCS / "reference" / "language"

#: A link from the language reference to an example on the Gallery page.
GALLERY_LINK = re.compile(r"\[([^\]]+)\]\(\.\./\.\./gallery\.md#([\w-]+)\)")

#: Pages of the language reference that show no gallery picture, and why.
UNPICTURED = {
    "keys": "the A-Z index: a table, whose cards show the pictures",
    "puppet": "a file a cast names: its example casts the gallery's puppet, compiled",
    "artwork": "a file beside a picture: its example letters the gallery's, compiled",
    "yaml_profile": "how every document is read, not a block: its examples compile in place",
    "identifiers": "what an id may be, not a block: its examples compile in place",
    "document": "what a document says of itself, which draws nothing: its examples compile",
    "json": "the second carrier, which draws nothing YAML does not: its example is the syntax",
    "limits": "the bounds of every value, which draw nothing: a table of them",
}


def _examples_on(page: str) -> list[dict[str, Any]]:
    """The examples whose `doc:` names a heading of this page, as the menu orders them."""
    prefix = f"reference/language/{page}.md"
    return [
        entry
        for _, members in _display_order()
        for entry in members
        if entry["doc"] == prefix or entry["doc"].startswith(f"{prefix}#")
    ]


class TestEveryPageIsShown:
    """Each page of the language reference shows its block as the gallery draws it (#243): a
    picture of an example whose `doc:` names the page. A card names its own examples in its
    facts (`scripts/build_language_pages.py`), and ends on a document of its own, compiled."""

    @pytest.mark.parametrize(
        "page", sorted(path.stem for path in LANGUAGE.glob("*.md") if path.stem not in UNPICTURED)
    )
    def test_it_shows_a_picture_of_its_examples(self, page: str):
        examples = _examples_on(page)
        theirs = {
            f"../../{picture.relative_to(DOCS).as_posix()}"
            for entry in examples
            for picture in _pictures_of(entry)
        }
        text = (LANGUAGE / f"{page}.md").read_text(encoding="utf-8")
        shown = [source for source, alt in _images(text) if alt.strip()]
        assert set(shown) & theirs, f"no picture of {[entry['file'] for entry in examples]}"
        assert set(shown) <= theirs, "a picture of an example whose doc: names another page"

    def test_every_excuse_is_current(self):
        pages = {path.stem for path in LANGUAGE.glob("*.md")}
        assert sorted(UNPICTURED.keys() - pages) == []

    def test_a_link_names_an_example_on_the_gallery_page(self):
        """Its anchor is the example's title, so a link cannot name an example that is not
        there, or name it by another title."""
        titles = {myst.slug(entry["title"]): entry["title"] for entry in ENTRIES}
        links = [
            link
            for page in sorted(LANGUAGE.glob("*.md"))
            for link in GALLERY_LINK.findall(page.read_text(encoding="utf-8"))
        ]
        assert links, "the reference links the gallery"
        assert [(title, anchor) for title, anchor in links if titles.get(anchor) != title] == []


README = ROOT / "README.md"

#: Where the README's pictures are fetched from: the README is PyPI's project page too, where
#: a path in the repository leads nowhere, and GitHub serves an SVG there as an image.
RAW = "https://raw.githubusercontent.com/creatoan/scenet/main/"

#: The Gallery page on the site, at the root, which serves the latest release.
GALLERY_PAGE = "https://creatoan.github.io/scenet/gallery.html"


class TestTheReadme:
    """The README shows one page of the gallery first, and links the Gallery page. The umbrella
    panel follows, drawn (`tests/test_front_door.py`)."""

    #: The example it shows, which Scenet draws with no picture file.
    FIRST = "umbrella-for-two"

    def test_it_shows_the_examples_pictures(self):
        (first,) = [entry for entry in ENTRIES if entry["id"] == self.FIRST]
        shown = [source for source, _ in _images(README.read_text(encoding="utf-8"))]
        expected = [
            f"{RAW}{picture.relative_to(ROOT).as_posix()}" for picture in _pictures_of(first)
        ]
        assert expected
        drawn = [source for source in shown if source.startswith(RAW)]
        assert drawn[: len(expected)] == expected

    def test_its_pictures_say_what_they_show(self):
        assert all(alt.strip() for _, alt in _images(README.read_text(encoding="utf-8")))

    def test_it_links_the_gallery(self):
        readme = README.read_text(encoding="utf-8")
        assert f"]({GALLERY_PAGE})" in readme

    def test_it_opens_the_example_in_the_playground(self):
        readme = README.read_text(encoding="utf-8")
        assert f"]({PLAYGROUND}#example={self.FIRST})" in readme
