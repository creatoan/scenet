"""A document's language, and what its `meta` says, reach the SVG and the PDF (#453).

A French comic was announced to a screen reader with no language, and a print PDF named
neither the work nor its makers. Now `language:` is on the root of every SVG and in the PDF's
catalogue, and the title, the makers and the rights are in a page's `<metadata>`, the PDF's
Info dictionary and its XMP packet, which agree. A document that says none of it is drawn as
it always was.
"""

import io
import json
import re
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

import pytest
from jsonschema import Draft202012Validator
from pypdf import PdfReader
from pypdf.generic import DictionaryObject, StreamObject

import scenet
from scenet import (
    BookCore,
    PanelCore,
    render,
    render_debug,
    render_page,
    render_pages,
    render_pdf,
    render_strip,
)
from scenet.diagnostics import diagnose_script, diagnose_source
from scenet.emit.metadata import Said, said_of
from scenet.emit.strip import placed_panel
from scenet.errors import CoreSyntaxError, PanelSyntaxError, ScriptSyntaxError
from scenet.namespace import LANGUAGE_CHARACTERS
from scenet.schema import book_core_schema, core_schema, panel_schema, scene_schema

CAST = "cast: {a: {reference: alice}}\n"
SCENE = CAST + "panels: {one: {}, two: {}}\n"
PAGES = SCENE + "pages: [{tiers: [{panels: [one]}]}, {tiers: [{panels: [two]}]}]\n"
META = (
    "meta:\n"
    "  title: L'été à (deux)\n"
    "  rights: © Ana, CC BY 4.0\n"
    "  identifier: urn:isbn:9780000000002\n"
    "  creators: [{name: Ana, role: writer}, {name: Bo & Co}, {name: Ana, role: artist}]\n"
    "  date: 2024-05\n"
)

SVG = "{http://www.w3.org/2000/svg}"
DC = "{http://purl.org/dc/elements/1.1/}"
RDF = "{http://www.w3.org/1999/02/22-rdf-syntax-ns#}"
XML_LANG = "{http://www.w3.org/XML/1998/namespace}lang"

#: Closes a text node and an attribute, opens a script, and closes a PDF string and dictionary.
HOSTILE = "\"'></title></metadata><script>alert(1)</script>&amp;) >> endobj \\"


def _root(svg: str) -> ElementTree.Element:
    return ElementTree.fromstring(svg)


def _spoken(element: ElementTree.Element) -> tuple[str | None, str | None]:
    return element.get("lang"), element.get(XML_LANG)


def _title(element: ElementTree.Element) -> ElementTree.Element:
    title = element.find(f"{SVG}title")
    assert title is not None
    return title


def _dublin(element: ElementTree.Element) -> dict[str, list[str | None]]:
    """Each Dublin Core property under an element, by name, as its values."""
    found = element.iter(f"{RDF}Description")
    return {
        item.tag.removeprefix(DC): [li.text for li in item.iter(f"{RDF}li")] or [item.text]
        for description in found
        for item in description
        if item.tag.startswith(DC)
    }


def _reader(book: BookCore) -> PdfReader:
    return PdfReader(io.BytesIO(render_pdf(book)))


def _catalog(reader: PdfReader) -> DictionaryObject:
    root = reader.trailer["/Root"]
    assert isinstance(root, DictionaryObject)
    return root


def _packet(reader: PdfReader) -> bytes:
    stream = _catalog(reader)["/Metadata"]
    assert isinstance(stream, StreamObject)
    assert (stream["/Type"], stream["/Subtype"]) == ("/Metadata", "/XML")
    return stream.get_data()


# --- The key --------------------------------------------------------------------------------

#: A tag the language takes, each as it is written in YAML.
TAGS = [
    "fr", "FR", "no", "yue", "zh-Hant", "pt-BR", "es-419", "zh-yue-Hant-HK", "sl-rozaj-biske",
    "de-CH-1901", "de-DE-u-co-phonebk", "en-a-bbb-x-a-ccc", "x-klingon", "X-a1",
]  # fmt: skip

#: What it refuses: words, a place written another way, and the parts out of their order.
NOT_TAGS = {
    "a name": "french",
    "four letters": "fren",
    "one letter": "f",
    "an underscore": "fr_FR",
    "nothing": "''",
    "a space after": "'fr '",
    "a line end after": '"fr\\n"',
    "a hyphen at the end": "fr-",
    "two hyphens": "fr--FR",
    "a region before a script": "zh-HK-Hant",
    "two regions": "fr-FR-BE",
    "an extension of nothing": "en-a",
    "an extension of one letter": "en-a-b",
    "a private part of nothing": "en-x",
    "a private part too long": "x-abcdefghi",
    "an irregular tag": "i-klingon",
    "a letter that is not ASCII": "fr\u00e9",
    "a digit that is not ASCII": "es-\u0664\u0661\u0669",
    "a number": "12",
    "a flag": "true",
    "a list": "[fr, en]",
}


class TestTheKey:
    @pytest.mark.parametrize("tag", TAGS)
    def test_a_tag_is_kept_as_it_was_written(self, tag: str):
        text = f"language: {tag}\n"
        script = f"---\n{text}cast: {{A: {{reference: alice}}}}\n---\nPANEL 1\nA\nHi.\n"
        for read in (
            scenet.compile(text + CAST),
            scenet.compile(text + SCENE),
            scenet.compile(
                json.dumps({"language": tag, "cast": {"a": {"reference": "alice"}}}), syntax="json"
            ),
            scenet.compile(script, syntax="script"),
        ):
            assert read.language == tag
            assert read.core.language == tag
            assert {panel.core.language for panel in read.core.panels} == {tag}
        assert diagnose_source(text + CAST) == []
        assert Draft202012Validator(panel_schema()["properties"]["language"]).is_valid(tag)

    @pytest.mark.parametrize("written", list(NOT_TAGS.values()), ids=list(NOT_TAGS))
    def test_what_is_not_a_tag_is_refused_at_the_key(self, written: str):
        text = f"language: {written}\n{CAST}"
        (found,) = diagnose_source(text)
        assert (found.rule, found.path) == ("invalid-field", ("language",))
        with pytest.raises(PanelSyntaxError):
            scenet.compile(text)
        script = f"---\nlanguage: {written}\n{CAST}---\nPANEL 1\nA room.\n"
        with pytest.raises(ScriptSyntaxError) as refused:
            scenet.compile(script, syntax="script")
        assert (refused.value.rule, refused.value.line) == ("invalid-field", 2)

    @pytest.mark.parametrize("value", ["french", True, 12, "x-" + "a-" * 50 + "a"])
    def test_every_schema_refuses_what_the_compiler_does(self, value: str | bool | int):
        for schema in (panel_schema(), scene_schema(), core_schema(), book_core_schema()):
            language = Draft202012Validator(schema["properties"]["language"])
            assert language.is_valid("fr")
            assert not language.is_valid(value)

    def test_a_tag_has_at_most_a_hundred_characters(self):
        longest = "x" + "-abcdefgh" * 11
        assert len(longest) == LANGUAGE_CHARACTERS == 100
        core = scenet.compile(f"language: {longest}\n" + CAST).core
        assert BookCore.from_json(core.to_json()).language == longest
        text = f"language: {longest}a\n{CAST}"
        assert diagnose_source(text)[0].rule == "limit"
        (found,) = diagnose_source(text)
        assert found.path == ("language",)
        assert (
            "a language tag has at most 100 characters, and this one 101: write the shortest that "
            "says it, `fr`, `pt-BR`"
        ) in found.message
        script = f"---\nlanguage: {longest}a\n{CAST}---\nPANEL 1\nA room.\n"
        with pytest.raises(ScriptSyntaxError) as refused:
            scenet.compile(script, syntax="script")
        assert (refused.value.rule, refused.value.line) == ("limit", 2)
        for model, kept in ((BookCore, core), (PanelCore, core.panels[0].core)):
            written = json.loads(kept.to_json())
            written["language"] = longest + "-a"
            with pytest.raises(CoreSyntaxError, match="language"):
                model.from_json(json.dumps(written))

    def test_it_says_what_to_write(self):
        (found,) = diagnose_source("language: french\n" + CAST)
        assert (
            "'french' is not a language tag: write the language's code of two or three letters, "
            "`fr`, and if it matters a script or a region after a hyphen, `zh-Hant`, `pt-BR`"
        ) in found.message

    def test_null_is_the_key_not_written(self):
        assert scenet.compile("language: null\n" + CAST).core.language is None

    def test_a_misspelled_key_is_told_of_it(self):
        (found,) = diagnose_source("langage: fr\n" + CAST)
        assert "language" in found.message

    @pytest.mark.parametrize("syntax", ["yaml", "json"])
    def test_a_panel_cannot_have_its_own(self, syntax: str):
        document: dict[str, Any] = {
            "cast": {"a": {"reference": "alice"}},
            "panels": {"one": {"language": "fr"}},
        }
        text = json.dumps(document)
        with pytest.raises(PanelSyntaxError, match="the whole document") as refused:
            scenet.compile(text, syntax=syntax)
        assert (refused.value.rule, refused.value.loc) == (
            "unknown-key",
            ("panels", "one", "language"),
        )
        (found,) = diagnose_source(text)
        assert (found.rule, found.path) == ("unknown-key", ("panels", "one", "language"))

    def test_a_panel_of_a_script_cannot_either(self):
        script = f"---\n{CAST}---\nPANEL 1\n@language: fr\nA room.\n"
        with pytest.raises(ScriptSyntaxError, match="in the front matter") as refused:
            scenet.compile(script, syntax="script")
        assert (refused.value.rule, refused.value.line) == ("unknown-key", 5)
        assert [item.rule for item in diagnose_script(script) if item.level == "error"] == [
            "unknown-key"
        ]

    def test_a_puppet_file_has_no_language(self):
        """Its words are Scenet's to read, and none is lettered."""
        from scenet.namespace import ASSET_KEYS  # noqa: PLC0415 -- the one test that reads it

        assert "language" not in ASSET_KEYS


# --- The Core -------------------------------------------------------------------------------


class TestTheCore:
    def test_meta_is_what_the_document_said_as_text(self):
        book = scenet.compile("meta: {title: 1984, rights: null, date: 2024}\n" + SCENE)
        assert dict(book.meta) == book.core.meta == {"title": "1984", "date": "2024"}

    def test_the_makers_keep_their_roles(self):
        assert scenet.compile(META + SCENE).core.meta["creators"] == [
            {"name": "Ana", "role": "writer"},
            {"name": "Bo & Co"},
            {"name": "Ana", "role": "artist"},
        ]

    def test_a_script_says_it_too(self):
        script = f"---\n{META}{CAST}---\nPANEL 1\nA room.\n"
        assert scenet.compile(script, syntax="script").core.meta == (
            scenet.compile(META + SCENE).core.meta
        )

    def test_a_document_that_says_nothing_writes_nothing(self):
        book = scenet.compile(PAGES).core
        written = json.loads(book.to_json())
        assert not {"language", "meta"} & set(written)
        assert all("language" not in panel["core"] for panel in written["panels"])

    def test_it_is_written_and_read_back(self):
        book = scenet.compile("language: fr\n" + META + PAGES).core
        read = BookCore.from_json(book.to_json())
        assert read == book
        assert render_page(read, 1) == render_page(book, 1)
        assert render_pdf(read) == render_pdf(book)
        Draft202012Validator(book_core_schema()).validate(json.loads(book.to_json()))

    def test_a_core_that_names_no_language_is_refused(self):
        """It is written into an attribute and a PDF string, so it is held to the pattern."""
        panel = scenet.compile_panel(CAST).core
        written = json.loads(panel.to_json())
        written["language"] = 'fr" onload="alert(1)'
        assert not Draft202012Validator(core_schema()).is_valid(written)
        with pytest.raises(CoreSyntaxError, match="language"):
            PanelCore.from_json(json.dumps(written))
        book = json.loads(scenet.compile(PAGES).core.to_json())
        book["language"] = "fr) /X (\n"
        with pytest.raises(CoreSyntaxError, match="language"):
            BookCore.from_json(json.dumps(book))

    @pytest.mark.parametrize("version", ["2.0", "2.1"])
    def test_a_meta_of_anything_still_reads_and_draws(self, version: str):
        """2.0 published it as any JSON, so what is not a document's key is passed over."""
        odd = {
            "title": ["not", "a", "title"],
            "rights": True,
            "identifier": "a\u0007",
            "creators": [{"name": ""}, {"role": "writer"}, "Ana", {"name": ["Ana"]}],
            "date": "yesterday",
            "series": {"n": 3},
        }
        book = json.loads(scenet.compile(PAGES).core.to_json())
        plain_page = render_page(BookCore.from_json(json.dumps(book)), 0)
        plain_pdf = render_pdf(BookCore.from_json(json.dumps(book)))
        written = json.dumps({**book, "meta": odd}).replace('"2.1"', f'"{version}"')
        read = BookCore.from_json(written)
        assert read.meta == odd
        assert said_of(read) == Said()
        assert render_page(read, 0) == plain_page
        assert render_pdf(read) == plain_pdf

    def test_one_odd_key_hides_no_other(self):
        book = scenet.compile(PAGES).core.model_copy(
            update={"meta": {"title": 3.5, "rights": "Ana", "creators": "Ana", "date": "2024"}}
        )
        assert said_of(book) == Said(title="3.5", rights="Ana", date="2024")

    def test_each_creator_is_read_by_their_name_alone(self):
        """Whatever else one holds: no one's name goes because of another's, or of a key."""
        creators = [
            {"name": "Ana", "email": "ana@example.org"},
            {"name": "\u0007"},
            {"name": "Bo", "role": 3.5},
            {"role": "artist"},
            {"name": "Cy", "role": ["odd"]},
            None,
        ]
        book = scenet.compile(PAGES).core.model_copy(update={"meta": {"creators": creators}})
        assert said_of(book) == Said(creators=("Ana", "Bo", "Cy"))
        assert _dublin(_root(render_page(book, 0))) == {"creator": ["Ana", "Bo", "Cy"]}

    def test_a_text_of_several_lines_is_one_line(self):
        meta = 'meta: {title: "The\\r\\n\\twait\\n", rights: "a\u00a0\u00a0b  c"}\n'
        said = said_of(scenet.compile(meta + SCENE).core)
        assert (said.title, said.rights) == ("The wait", "a\u00a0\u00a0b  c")


# --- The SVG --------------------------------------------------------------------------------


class TestTheSvg:
    def test_every_root_says_the_language_both_ways(self):
        book = scenet.compile("language: fr\n" + PAGES)
        cores = [(name, result.core) for name, result in book.panels.items()]
        for svg in (
            render(book.panels["one"].core),
            render(book.panels["one"].core, aria=False),
            render(book.panels["one"].core, mono=True),
            render_page(book.core, 0),
            render_page(book.core, 0, aria=False),
            render_pages(book.core),
            render_strip(cores),
        ):
            root = _root(svg)
            assert _spoken(root) == ("fr", "fr")
            # Once: a panel inside inherits it.
            assert sum(item.get("lang") == "fr" for item in root.iter()) == 1

    def test_an_overlay_says_none_of_it(self):
        said = scenet.compile("language: fr\n" + META + PAGES)
        unsaid = scenet.compile(PAGES)
        assert render_page(said.core, 0, debug=True) == render_page(unsaid.core, 0, debug=True)
        assert render_pages(said.core, debug=True) == render_pages(unsaid.core, debug=True)
        strips = [
            render_strip([(name, result.core) for name, result in book.panels.items()], debug=True)
            for book in (said, unsaid)
        ]
        assert strips[0] == strips[1]
        assert render_debug(said.panels["one"].core) == render_debug(unsaid.panels["one"].core)

    def test_a_strip_of_several_languages_says_each_where_it_is(self):
        french = scenet.compile_panel("language: fr\n" + CAST).core
        plain_core = scenet.compile_panel(CAST).core
        root = _root(render_strip([("a", french), ("b", plain_core)]))
        assert _spoken(root) == (None, None)
        assert _title(root).attrib == {}
        groups = {item.get("id"): _spoken(item) for item in root if item.tag == f"{SVG}g"}
        assert groups == {"panel-a": ("fr", "fr"), "panel-b": (None, None)}
        overlay = _root(render_strip([("a", french), ("b", plain_core)], debug=True))
        assert all(item.get("lang") is None for item in overlay.iter())

    def test_a_panel_placed_alone_says_its_own(self):
        core = scenet.compile_panel("language: fr\n" + CAST).core
        assert ' lang="fr" xml:lang="fr" role="img">' in placed_panel("a", core, 1, 0, 0)[0]

    def test_scenet_s_own_english_says_it_is_english(self):
        book = scenet.compile("language: fr\n" + PAGES)
        page = _title(_root(render_page(book.core, 0)))
        assert (page.text, *_spoken(page)) == ("A page of 1 panel.", "en", "en")
        spread = _root(render_pages(book.core))
        assert (_title(spread).text, *_spoken(_title(spread))) == ("2 pages.", "en", "en")
        sheet = spread.find(f"{SVG}g[@id='page-2']")
        assert sheet is not None
        assert (_title(sheet).text, *_spoken(_title(sheet))) == (
            "Page 2 of 2, 1 panel.",
            "en",
            "en",
        )
        strip = _root(render_strip([(name, item.core) for name, item in book.panels.items()]))
        assert (_title(strip).text, *_spoken(_title(strip))) == ("A strip of 2 panels.", "en", "en")

    def test_a_title_names_the_page_in_the_author_s_language(self):
        book = scenet.compile("language: fr\n" + META + PAGES).core
        for index, where in ((0, "1/2"), (1, "2/2")):
            title = _title(_root(render_page(book, index)))
            assert (title.text, title.attrib) == (f"L'été à (deux), {where}", {})
        spread = _root(render_pages(book))
        assert (_title(spread).text, _title(spread).attrib) == ("L'été à (deux)", {})

    def test_the_title_of_one_page_counts_nothing(self):
        one = CAST + "panels: {one: {}}\npages: [{tiers: [{panels: [one]}]}]\n"
        page = render_page(scenet.compile("meta: {title: Wait}\n" + one).core, 0)
        assert _title(_root(page)).text == "Wait"

    def test_a_page_holds_what_the_document_says_of_the_work(self):
        book = scenet.compile("language: fr\n" + META + PAGES).core
        for svg in (render_page(book, 0), render_page(book, 0, aria=False), render_pages(book)):
            root = _root(svg)
            held = root.findall(f"{SVG}metadata")
            assert len(held) == 1
            assert _dublin(held[0]) == {
                "title": ["L'été à (deux)"],
                "creator": ["Ana", "Bo & Co"],
                "rights": ["© Ana, CC BY 4.0"],
                "identifier": ["urn:isbn:9780000000002"],
                "date": ["2024-05"],
                "language": ["fr"],
            }

    @pytest.mark.parametrize(
        ("meta", "held"),
        [
            ("title: W", {"title": ["W"]}),
            ("rights: R", {"rights": ["R"]}),
            ("identifier: I", {"identifier": ["I"]}),
            ("creators: [{name: C}]", {"creator": ["C"]}),
            ("date: 2024", {"date": ["2024"]}),
        ],
    )
    def test_each_key_alone_is_enough(self, meta: str, held: dict[str, list[str]]):
        root = _root(render_page(scenet.compile(f"meta: {{{meta}}}\n" + PAGES).core, 0))
        assert _dublin(root) == held

    def test_a_language_alone_needs_no_metadata(self):
        assert "<metadata>" not in render_page(scenet.compile("language: fr\n" + PAGES).core, 0)

    def test_markup_in_a_title_or_a_name_stays_text(self):
        meta = {"title": HOSTILE, "rights": HOSTILE, "creators": [{"name": HOSTILE}]}
        book = scenet.compile(PAGES).core.model_copy(update={"meta": meta})
        for svg in (render_page(book, 0), render_pages(book)):
            root = _root(svg)
            assert not [item for item in root.iter() if item.tag.endswith("script")]
            assert _dublin(root) == {"title": [HOSTILE], "rights": [HOSTILE], "creator": [HOSTILE]}
        assert _title(_root(render_page(book, 0))).text == f"{HOSTILE}, 1/2"


# --- The PDF --------------------------------------------------------------------------------


class TestThePdf:
    def test_the_catalogue_says_the_language(self):
        data = render_pdf(scenet.compile("language: fr\n" + CAST).core)
        assert b" /Lang (fr) " in data
        assert _catalog(PdfReader(io.BytesIO(data)))["/Lang"] == "fr"

    def test_the_packet_agrees_with_the_info(self):
        reader = _reader(scenet.compile("language: fr\n" + META + CAST).core)
        info = reader.metadata
        assert info is not None
        assert dict(info) == {
            "/Title": "L'été à (deux)",
            "/Author": "Ana; Bo & Co",
            "/Producer": "Scenet",
            "/Trapped": "/False",
        }
        read = reader.xmp_metadata
        assert read is not None
        assert read.dc_title == {"x-default": info.title}
        assert read.dc_creator == ["Ana", "Bo & Co"]
        assert "; ".join(read.dc_creator or []) == info.author
        assert read.dc_rights == {"x-default": "© Ana, CC BY 4.0"}
        assert read.dc_identifier == "urn:isbn:9780000000002"
        assert read.dc_language == ["fr"]
        assert read.pdf_producer == info.producer

    def test_the_packet_is_one_packet_of_whole_xml(self):
        packet = _packet(_reader(scenet.compile(META + CAST).core)).decode()
        assert packet.startswith('<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>\n')
        assert packet.endswith('\n<?xpacket end="r"?>')
        root = _root(packet)
        assert root.tag == "{adobe:ns:meta/}xmpmeta"
        assert _dublin(root)["date"] == ["2024-05"]
        trapped = next(root.iter("{http://ns.adobe.com/pdf/1.3/}Trapped"))
        assert trapped.text == "False"

    def test_a_reader_shows_the_title(self):
        def preferences(text: str) -> object:
            return _catalog(_reader(scenet.compile(text).core)).get("/ViewerPreferences")

        title = "meta: {title: W}\n"
        assert preferences(title + CAST) == {"/DisplayDocTitle": True}
        assert preferences("direction: rtl\n" + title + CAST) == {
            "/Direction": "/R2L",
            "/DisplayDocTitle": True,
        }
        assert preferences("language: fr\nmeta: {rights: R}\n" + CAST) is None

    def test_no_file_date_is_written(self):
        """The work's date is not the file's, and the clock and the environment are not read."""
        data = render_pdf(scenet.compile(META + CAST).core)
        assert b"CreationDate" not in data
        assert b"ModDate" not in data
        assert b"CreateDate" not in data

    @pytest.mark.parametrize("meta", ["", "meta: {title: W}\n", META], ids=["none", "one", "date"])
    def test_two_builds_are_the_same_bytes(self, meta: str, monkeypatch: pytest.MonkeyPatch):
        text = "language: fr\n" + meta + PAGES
        first = scenet.compile(text).core
        monkeypatch.setenv("SOURCE_DATE_EPOCH", "1")
        second = scenet.compile(text).core
        assert render_pdf(first) == render_pdf(second)
        assert render_page(first, 0) == render_page(second, 0)

    def test_a_document_that_says_nothing_is_what_it_was(self):
        data = render_pdf(scenet.compile(PAGES).core)
        assert b"<< /Producer (Scenet) /Trapped /False >>" in data
        assert b"<< /Type /Catalog /Pages 2 0 R /OutputIntents [" in data
        assert b"/Metadata" not in data

    @pytest.mark.parametrize(
        "text",
        [HOSTILE, "(", ")", "\\", "\\)", "a\u00e9", "\U0001f600", "\u0634", "\u007f"],
        ids=["hostile", "open", "close", "slash", "both", "e", "emoji", "arabic", "delete"],
    )
    def test_any_text_is_read_back_as_it_was(self, text: str):
        meta = {"title": text, "creators": [{"name": text}], "rights": text}
        book = scenet.compile(CAST).core.model_copy(update={"meta": meta})
        reader = _reader(book)
        info = reader.metadata
        assert info is not None
        assert set(info) == {"/Title", "/Author", "/Producer", "/Trapped"}
        assert (info.title, info.author) == (text, text)
        assert _dublin(_root(_packet(reader).decode())) == {
            "title": [text],
            "creator": [text],
            "rights": [text],
        }

    def test_every_object_is_where_the_table_says(self):
        """The catalogue is written first and names the packet, written near the end."""
        data = render_pdf(scenet.compile("language: fr\n" + META + PAGES).core)
        offsets = [int(found) for found in re.findall(rb"(\d{10}) 00000 n", data)]
        for number, offset in enumerate(offsets, start=1):
            assert data[offset:].startswith(b"%d 0 obj\n" % number)


def test_a_built_file_says_it(tmp_path: Path):
    from scenet.cli import main  # noqa: PLC0415 -- the one test that builds

    source = tmp_path / "x.scene.yaml"
    source.write_text("language: fr\n" + META + PAGES, encoding="utf-8")
    assert main(["build", str(source), "--pdf", "--core"]) == 0
    written = {path.name: path for path in tmp_path.iterdir()}
    assert _spoken(_root(written["x.one.svg"].read_text(encoding="utf-8"))) == ("fr", "fr")
    assert _dublin(_root(written["x.page-2.svg"].read_text(encoding="utf-8")))["title"]
    assert _catalog(PdfReader(written["x.pdf"]))["/Lang"] == "fr"
    assert json.loads(written["x.book.core.json"].read_text(encoding="utf-8"))["language"] == "fr"
