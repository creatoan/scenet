"""One opaque `Font`, and one `resources` mapping every renderer finds its files in (#437).

A compile hands back every file its Core names by digest -- an author's fonts, the font given
as `font=`, the pictures it was drawn over -- in `resources`; every renderer takes that one
mapping. These tests hold the new spelling to the bytes the old one wrote: the goldens were
built through the command line, so the same bytes from the library mean nothing moved.
"""

import dataclasses
import hashlib
import inspect
import json
from collections.abc import Mapping
from pathlib import Path

import pytest

import scenet
from scenet import (
    Font,
    MalformedAssetError,
    RenderError,
    lettering,
    render,
    render_page,
    render_pdf,
    render_strip,
)
from scenet.core import PanelCore
from scenet.emit.pdf import printed_panels
from scenet.ir import Face
from scenet.pipeline import Book
from scenet.solve.text import DEFAULT_FONT_PATH
from tests.cores import book_of

ROOT = Path(__file__).parent.parent
GALLERY = ROOT / "examples" / "gallery"
NEUE = GALLERY / "fonts" / "ComicNeue-Regular.ttf"
NEUE_ITALIC = GALLERY / "fonts" / "ComicNeue-Italic.ttf"
DIGESTS: dict[str, str] = json.loads(
    (ROOT / "tests" / "golden" / "digests.json").read_text(encoding="utf-8")
)
DOCUMENTS = sorted(
    path for path in GALLERY.iterdir() if path.is_file() and path.name != "manifest.yaml"
)
SAID = "cast: {a: {reference: alice}}\nscript: [{say: {by: a, text: In my own face.}}]"


def _digest(data: str | bytes) -> str:
    return hashlib.sha256(data.encode() if isinstance(data, str) else data).hexdigest()


def _pictures(cores: Mapping[str, PanelCore]) -> set[str]:
    return {
        core.backdrop.image.sha256
        for core in cores.values()
        if core.backdrop is not None and core.backdrop.image is not None
    }


def _without_pictures(book: Book) -> dict[str, bytes]:
    """Every resource of a book but its pictures: its fonts."""
    cores = {name: result.core for name, result in book.panels.items()}
    pictures = _pictures(cores)
    return {digest: data for digest, data in book.resources.items() if digest not in pictures}


class TestFont:
    def test_it_is_read_from_bytes_and_says_what_it_is(self):
        data = NEUE.read_bytes()
        font = Font.from_bytes(data)
        assert (font.family, font.style) == ("Comic Neue", "Regular")
        assert font.sha256 == _digest(data)

    def test_the_same_bytes_are_the_same_font(self):
        assert Font.from_bytes(NEUE.read_bytes()) == Font.from_bytes(NEUE.read_bytes())
        assert Font.from_bytes(NEUE.read_bytes()) != Font.from_bytes(NEUE_ITALIC.read_bytes())

    def test_it_is_a_keyword_only_dataclass(self):
        assert dataclasses.is_dataclass(Font)
        assert all(item.kw_only for item in dataclasses.fields(Font))

    def test_what_it_measures_with_is_no_argument(self):
        # Read only from bytes: a font built field by field cannot disagree with itself.
        assert "_metrics" not in inspect.signature(Font).parameters
        with pytest.raises(TypeError):
            Font(family="Comic Neue", style="Regular", sha256="0" * 64, _metrics=None)  # ty: ignore[unknown-argument]  # pyright: ignore[reportCallIssue] -- the point of the test

    def test_a_font_built_by_hand_is_refused_by_the_compile(self):
        font = Font(family="Comic Neue", style="Regular", sha256="0" * 64)
        with pytest.raises(MalformedAssetError, match=r"Font\.from_bytes") as caught:
            scenet.compile_panel(SAID, font=font)
        assert caught.value.rule == "font-file"

    def test_its_bytes_are_taken_positionally_only(self):
        parameter = inspect.signature(Font.from_bytes).parameters["data"]
        assert parameter.kind is inspect.Parameter.POSITIONAL_ONLY

    def test_it_is_frozen(self):
        font = Font.from_bytes(NEUE.read_bytes())
        with pytest.raises(dataclasses.FrozenInstanceError):
            font.family = "other"  # ty: ignore[invalid-assignment]  # pyright: ignore[reportAttributeAccessIssue]

    def test_bytes_that_are_no_font_are_refused_at_the_rule(self):
        with pytest.raises(MalformedAssetError) as caught:
            Font.from_bytes(b"not a font")
        assert caught.value.rule == "font-file"
        assert caught.value.source is None

    def test_its_repr_shows_what_it_is_and_nothing_inside(self):
        text = repr(Font.from_bytes(NEUE.read_bytes()))
        assert "Comic Neue" in text
        assert "FontMetrics" not in text


class TestTheFontAPanelIsCompiledIn:
    def test_font_replaces_the_regular_face(self):
        font = Font.from_bytes(NEUE.read_bytes())
        result = scenet.compile_panel(SAID, font=font)
        assert result.core.fonts[Face.REGULAR].sha256 == font.sha256
        assert result.core.balloons[0] != scenet.compile_panel(SAID).core.balloons[0]

    def test_its_bytes_come_back_in_resources(self):
        data = NEUE.read_bytes()
        result = scenet.compile_panel(SAID, font=Font.from_bytes(data))
        assert result.resources[_digest(data)] == data

    def test_the_book_gathers_them(self):
        data = NEUE.read_bytes()
        book = scenet.compile(SAID, font=Font.from_bytes(data))
        assert book.resources == {_digest(data): data}

    def test_compile_ir_takes_it_too(self):
        panel = scenet.parse_panel(SAID)
        font = Font.from_bytes(NEUE.read_bytes())
        assert scenet.compile_ir(panel, font=font).core.fonts[Face.REGULAR].sha256 == font.sha256

    def test_it_renders_from_resources_alone(self):
        result = scenet.compile_panel(SAID, font=Font.from_bytes(NEUE.read_bytes()))
        svg = render(result.core, resources=result.resources)
        assert svg == render(result.core, resources=dict(result.resources))

    def test_the_shipped_bytes_as_a_font_draw_what_the_shipped_face_draws(self):
        font = Font.from_bytes(DEFAULT_FONT_PATH.read_bytes())
        result = scenet.compile_panel(SAID, font=font)
        plain = scenet.compile_panel(SAID)
        assert result.core.to_json() == plain.core.to_json()
        assert render(result.core, resources=result.resources) == render(plain.core)


class TestNoSolverClassIsPublic:
    @pytest.mark.parametrize(
        "function",
        [
            scenet.compile,
            scenet.compile_panel,
            scenet.compile_ir,
            render,
            render_page,
            scenet.render_pages,
            render_strip,
            render_pdf,
        ],
    )
    def test_no_renderer_or_compile_takes_metrics_fonts_embed_or_images(self, function):
        parameters = inspect.signature(function).parameters
        assert not {"metrics", "fonts", "embed", "images"} & set(parameters)

    @pytest.mark.parametrize(
        "function", [render, render_page, scenet.render_pages, render_strip, render_pdf]
    )
    def test_every_renderer_takes_resources(self, function):
        assert "resources" in inspect.signature(function).parameters

    @pytest.mark.parametrize("function", [render, render_page, scenet.render_pages, render_strip])
    def test_every_svg_renderer_embeds_pictures_when_asked(self, function):
        parameter = inspect.signature(function).parameters["embed_images"]
        assert parameter.default is False

    @pytest.mark.parametrize("function", [scenet.compile, scenet.compile_panel, scenet.compile_ir])
    def test_every_compile_takes_one_font(self, function):
        assert "font" in inspect.signature(function).parameters

    def test_results_hold_resources_and_no_fonts_or_images(self):
        result = scenet.compile_panel(SAID)
        book = scenet.compile(SAID)
        for value in (result, book):
            assert not hasattr(value, "fonts")
            assert not hasattr(value, "images")
            assert value.resources == {}


class TestPictures:
    def test_an_svg_links_its_picture_unless_asked_to_embed_it(self):
        result = scenet.compile(GALLERY / "52-a-jpeg.panel.yaml").panels["panel"]
        linked = render(result.core, resources=result.resources)
        embedded = render(result.core, resources=result.resources, embed_images=True)
        assert "data:image/jpeg;base64," not in linked
        assert "data:image/jpeg;base64," in embedded

    def test_a_picture_to_embed_and_not_handed_over_is_refused_naming_resources(self):
        result = scenet.compile(GALLERY / "52-a-jpeg.panel.yaml").panels["panel"]
        with pytest.raises(RenderError, match="resources=") as caught:
            render(result.core, embed_images=True)
        assert caught.value.rule == "render-input"


class TestAMissingDigest:
    def test_a_font_not_handed_over_is_a_render_input_error_naming_resources(self):
        result = scenet.compile_panel(SAID, font=Font.from_bytes(NEUE.read_bytes()))
        with pytest.raises(RenderError) as caught:
            render(result.core)
        assert caught.value.rule == "render-input"
        assert "resources=" in str(caught.value)
        assert "regular" in str(caught.value)
        assert result.core.fonts[Face.REGULAR].sha256[:12] in str(caught.value)

    def test_bytes_under_another_digest_are_refused(self):
        result = scenet.compile_panel(SAID, font=Font.from_bytes(NEUE.read_bytes()))
        digest = result.core.fonts[Face.REGULAR].sha256
        wrong = {digest: NEUE_ITALIC.read_bytes()}
        with pytest.raises(RenderError) as caught:
            render(result.core, resources=wrong)
        assert "resources=" in str(caught.value)

    def test_bytes_under_another_digest_are_refused_when_the_font_was_read_already(self):
        # The cache saves a parse, never a check: with the right font read and kept, the
        # wrong bytes under its digest are refused all the same.
        result = scenet.compile_panel(SAID, font=Font.from_bytes(NEUE.read_bytes()))
        digest = result.core.fonts[Face.REGULAR].sha256
        render(result.core, resources=result.resources)
        assert digest in lettering._BY_CONTENT
        with pytest.raises(RenderError) as caught:
            render(result.core, resources={digest: NEUE_ITALIC.read_bytes()})
        assert caught.value.rule == "render-input"
        assert "resources=" in str(caught.value)

    @pytest.mark.parametrize("renderer", ["svg", "pdf"])
    def test_bytes_that_are_no_font_under_their_own_digest_are_a_render_input_error(
        self, renderer: str
    ):
        # A Core edited by hand to name a face by the digest of a file that is no font.
        junk = b"this is forty-four bytes and it is no font.."
        assert len(junk) == 44
        book = scenet.compile(
            "cast: {a: {reference: alice}}\npanels: {one: {script: [{say: {by: a, text: Hi.}}]}}\n"
            "pages: [{tiers: [{panels: [one]}]}]",
            font=Font.from_bytes(NEUE.read_bytes()),
        )
        compiled = book.panels["one"].core
        face = compiled.fonts[Face.REGULAR].model_copy(update={"sha256": _digest(junk)})
        core = compiled.model_copy(update={"fonts": {Face.REGULAR: face}})
        given = {_digest(junk): junk}
        renderers = {
            "svg": lambda: render(core, resources=given),
            "pdf": lambda: render_pdf(book_of(book.pages, {"one": core}), resources=given),
        }
        with pytest.raises(RenderError) as caught:
            renderers[renderer]()
        assert caught.value.rule == "render-input"
        assert "resources=" in str(caught.value)

    @pytest.mark.parametrize("renderer", ["page", "strip", "pdf"])
    def test_every_renderer_says_the_same(self, renderer: str):
        book = scenet.compile(
            "cast: {a: {reference: alice}}\npanels: {one: {script: [{say: {by: a, text: Hi.}}]}}\n"
            "pages: [{tiers: [{panels: [one]}]}]",
            font=Font.from_bytes(NEUE.read_bytes()),
        )
        cores = {name: result.core for name, result in book.panels.items()}
        renderers = {
            "page": lambda: render_page(book_of((book.pages[0],), cores), 0),
            "strip": lambda: render_strip(list(cores.items())),
            "pdf": lambda: render_pdf(book_of(book.pages, cores)),
        }
        with pytest.raises(RenderError, match="resources="):
            renderers[renderer]()

    def test_a_picture_print_was_not_handed_is_refused_naming_resources(self):
        book = scenet.compile(GALLERY / "34-supplied-art.scene.yaml")
        cores = {name: result.core for name, result in book.panels.items()}
        assert _pictures(cores)
        with pytest.raises(RenderError, match="resources=") as caught:
            render_pdf(book_of(book.pages, cores), resources=_without_pictures(book))
        assert caught.value.rule == "render-input"


class TestOrderChangesNothing:
    def test_a_reversed_mapping_draws_the_same(self):
        book = scenet.compile(GALLERY / "42-your-own-font.scene.yaml")
        cores = {name: result.core for name, result in book.panels.items()}
        assert len(book.resources) > 1
        reverse = dict(reversed(list(book.resources.items())))
        for core in cores.values():
            assert render(core, resources=book.resources) == render(core, resources=reverse)
        assert render_strip(list(cores.items()), resources=book.resources) == render_strip(
            list(cores.items()), resources=reverse
        )
        assert render_pdf(book_of(book.pages, cores), resources=book.resources, live_text=True) == (
            render_pdf(book_of(book.pages, cores), resources=reverse, live_text=True)
        )


class TestAFontIsParsedOnce:
    def test_rendering_again_reads_no_font_again(self, monkeypatch: pytest.MonkeyPatch):
        book = scenet.compile(GALLERY / "42-your-own-font.scene.yaml")
        core = next(iter(book.panels.values())).core
        render(core, resources=book.resources)
        made: list[object] = []

        class Counted(lettering.FontMetrics):
            def __init__(self, *args: object, **kwargs: object) -> None:
                made.append(args)
                super().__init__(*args, **kwargs)  # ty: ignore[invalid-argument-type]  # pyright: ignore[reportArgumentType]

        monkeypatch.setattr(lettering, "FontMetrics", Counted)
        render(core, resources=book.resources)
        assert made == []


def _stem(document: Path) -> str:
    return document.name.split(".")[0]


@pytest.mark.parametrize("document", DOCUMENTS, ids=lambda path: path.name)
def test_the_gallery_renders_from_resources_to_its_goldens(document: Path):
    """Every SVG and PDF `scenet build` writes for the gallery, written through `resources=`.

    The goldens were built through the command line; the library, handed what the compile
    handed back, writes the same bytes: the panels, the strip, the pages and the print PDF, and
    for an example lettered over a picture, the SVGs with the picture written in
    (`embed_images=True`, as `--embed-images` builds them).
    """
    book = scenet.compile(document)
    stem = _stem(document)
    cores = {name: result.core for name, result in book.panels.items()}
    single = len(book.panels) == 1 and "panel" in book.panels
    resources = book.resources
    embedded = bool(_pictures(cores))
    for name, core in cores.items():
        file = f"{stem}.svg" if single else f"{stem}.{name}.svg"
        assert _digest(render(core, resources=resources)) == DIGESTS[file], file
        if embedded:
            drawn = render(core, resources=resources, embed_images=True)
            assert _digest(drawn) == DIGESTS[f"embedded/{file}"], file
    if len(cores) > 1:
        strip = render_strip(list(cores.items()), resources=resources)
        assert _digest(strip) == DIGESTS[f"{stem}.strip.svg"]
        if embedded:
            drawn = render_strip(list(cores.items()), resources=resources, embed_images=True)
            assert _digest(drawn) == DIGESTS[f"embedded/{stem}.strip.svg"]
    for number, page in enumerate(book.pages, start=1):
        drawn = render_page(book_of((page,), cores), 0, resources=resources)
        assert _digest(drawn) == DIGESTS[f"{stem}.page-{number}.svg"], number
    pdf = render_pdf(book_of(book.pages, printed_panels(book.pages, cores)), resources=resources)
    assert _digest(pdf) == DIGESTS[f"{stem}.pdf"]
