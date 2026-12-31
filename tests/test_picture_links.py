"""Every output picture opens at full size, and nothing recolours it (#393).

`docs/_ext/picture_links.py` wraps each SVG the build puts under `_images/` in a plain link to
itself -- no script -- and marks it so the stylesheet can set it on paper in either colour
scheme. These tests run it on HTML, then through a Sphinx build of a one-page project, and hold
the stylesheet and the configuration to what the issue promised.
"""

import importlib.util
import re
import shutil
import sys
from pathlib import Path
from types import ModuleType

import pytest
from sphinx.application import Sphinx

ROOT = Path(__file__).resolve().parents[1]
EXT = ROOT / "docs" / "_ext" / "picture_links.py"
CSS = re.sub(
    r"/\*.*?\*/",
    "",
    (ROOT / "docs" / "_static" / "scenet.css").read_text(encoding="utf-8"),
    flags=re.DOTALL,
)
CONF = (ROOT / "docs" / "conf.py").read_text(encoding="utf-8")


def _module() -> ModuleType:
    name = "picture_links"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, EXT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _link(html: str) -> str:
    wrapped: str = _module().link_pictures(html)
    return wrapped


PICTURE = '<img alt="Two people" src="../_images/a.svg" />'


class TestAPictureOpensAtFullSize:
    def test_it_is_wrapped_in_a_plain_link_to_itself(self):
        out = _link(f"<p>{PICTURE}</p>")
        assert '<a class="scenet-picture" href="../_images/a.svg">' in out
        assert out.count("<a ") == 1
        assert "onclick" not in out
        assert "<script" not in out

    def test_its_alt_text_is_kept(self):
        assert 'alt="Two people"' in _link(PICTURE)

    def test_the_stylesheet_can_find_it(self):
        assert re.search(r'<img [^>]*class="[^"]*\bscenet-output\b', _link(PICTURE))

    def test_a_class_it_already_has_is_kept(self):
        out = _link('<img alt="x" class="b" src="_images/a.svg" />')
        assert 'class="b scenet-output"' in out

    def test_a_strip_is_marked_so_it_scrolls(self):
        out = _link('<img alt="x" src="../_images/t.strip.svg" />')
        assert 'class="scenet-picture scenet-strip"' in out

    def test_a_picture_that_is_already_a_link_is_left_alone(self):
        html = f'<a href="gallery/tour.html">{PICTURE}</a>'
        assert _link(html) == html.replace("<img ", '<img class="scenet-output" ')

    def test_what_is_not_an_output_picture_is_left_alone(self):
        html = '<img alt="logo" src="../_static/logo.svg" /><img alt="p" src="../_images/a.png" />'
        assert _link(html) == html

    def test_wrapping_twice_changes_nothing_more(self):
        once = _link(PICTURE)
        assert _link(once) == once

    def test_a_picture_in_a_directive_s_folder_is_wrapped_too(self):
        out = _link('<img alt="x" src="../_images/examples/0123abcd.svg">')
        assert 'href="../_images/examples/0123abcd.svg"' in out


class TestTheExportsAreSaidToBeExact:
    @pytest.mark.parametrize("name", ["mask.svg", "depth.svg", "01-two-characters.mask.svg"])
    def test_a_mask_or_depth_map_says_it_is_unsmoothed(self, name: str):
        out = _link(f'<img alt="x" src="../_images/{name}" />')
        assert "scenet-caption" in out
        assert "unsmoothed" in out

    def test_a_panel_says_nothing(self):
        assert "scenet-caption" not in _link(PICTURE)


def test_a_build_links_every_output_picture(tmp_path: Path):
    """The hook is connected: a page built through Sphinx has no unlinked output picture."""
    source = tmp_path / "src"
    source.mkdir()
    (source / "conf.py").write_text(
        f"import sys\nsys.path.insert(0, {str(EXT.parent)!r})\n"
        'extensions = ["picture_links"]\nhtml_theme = "basic"\n',
        encoding="utf-8",
    )
    shutil.copy(ROOT / "docs" / "images" / "conditioning" / "panel.svg", source / "panel.svg")
    (source / "index.rst").write_text(
        "Title\n=====\n\n.. image:: panel.svg\n   :alt: A panel\n", encoding="utf-8"
    )
    out = tmp_path / "out"
    app = Sphinx(source, source, out, tmp_path / "doctrees", "html", status=None, warning=None)
    app.build()
    page = (out / "index.html").read_text(encoding="utf-8")
    images = re.findall(r"<img [^>]*_images/[^>]*\.svg[^>]*>", page)
    assert images
    for image in images:
        assert re.search(r'<a [^>]*href="_images/panel.svg"[^>]*>\s*' + re.escape(image), page)


def _blocks() -> list[tuple[str, str]]:
    return [(head.strip(), body) for head, body in re.findall(r"([^{}]+)\{([^{}]*)\}", CSS)]


class TestTheStylesheetNeverRecolours:
    def test_no_rule_filters_anything_but_to_remove_a_filter(self):
        filters = [body for _, body in _blocks() if re.search(r"\bfilter\s*:", body)]
        assert all(re.search(r"\bfilter\s*:\s*none\b", body) for body in filters)

    def test_the_themes_dark_mode_filter_is_removed_from_output_pictures(self):
        """The theme dims every image in dark mode: `html[data-theme=dark] img:not(...)`."""
        removed = [
            head
            for head, body in _blocks()
            if re.search(r"\bfilter\s*:\s*none\b", body)
            and "html[data-theme=dark]" in head
            and "scenet-output" in head
        ]
        assert removed

    def test_a_picture_sits_on_paper_with_a_thin_border_in_both_schemes(self):
        card = [body for head, body in _blocks() if head.endswith("img.scenet-output")]
        assert card
        assert "background: #fff" in card[0]
        assert re.search(r"border: 1px solid", card[0])
        assert not any(
            "scenet-output" in head and "data-theme" in head and "background" in body
            for head, body in _blocks()
        )

    def test_a_strip_scrolls_sideways_at_a_readable_height(self):
        scroller = [body for head, body in _blocks() if head.endswith(".scenet-strip")]
        assert scroller
        assert "overflow-x: auto" in scroller[0]
        strip = [body for head, body in _blocks() if head.endswith(".scenet-strip img")]
        height = re.search(r"height:\s*(\d+(?:\.\d+)?)rem", strip[0])
        assert height
        assert float(height.group(1)) >= 15  # 240 px

    def test_the_hero_takes_the_columns_width(self):
        hero = [body for head, body in _blocks() if "80-umbrella-for-two.page-1.svg" in head]
        assert hero
        assert "max-height" not in hero[0]
        assert "width: 100%" in hero[0]

    def test_the_article_column_is_wider(self):
        assert any(
            "bd-article-container" in head and re.search(r"max-width:\s*(?:[89]\d|\d{3})", body)
            for head, body in _blocks()
        )

    def test_a_caption_is_styled(self):
        assert any(head.endswith(".scenet-caption") for head, _ in _blocks())


def _split_media(css: str, query: str) -> tuple[str, str]:
    """The body of the `@media` block with this query, and the stylesheet without it."""
    start = css.index(query)
    open_at = css.index("{", start)
    depth = 0
    for index in range(open_at, len(css)):
        depth += {"{": 1, "}": -1}.get(css[index], 0)
        if depth == 0:
            return css[open_at + 1 : index], css[:start] + css[index + 1 :]
    raise AssertionError(query)


class TestSourceBesideItsPicture:
    """From 1,200 px a document and the picture it compiles to sit side by side (#393)."""

    WIDE = "@media (min-width: 1200px)"

    def test_a_wide_screen_lays_a_document_and_its_picture_in_two_columns(self):
        wide, _ = _split_media(CSS, self.WIDE)
        assert ".scenet-example:has(> .scenet-example-picture)" in wide
        assert "display: grid" in wide
        assert re.search(r"grid-template-columns:\s*minmax\(0, 1fr\) minmax\(0, 1fr\)", wide)

    def test_the_picture_gets_the_columns_width_not_a_narrow_cap(self):
        wide, _ = _split_media(CSS, self.WIDE)
        assert "max-width: none" in wide

    def test_a_narrow_screen_keeps_one_column(self):
        _, outside = _split_media(CSS, self.WIDE)
        assert "scenet-example:has" not in outside


class TestTheConfiguration:
    def test_the_extension_is_loaded(self):
        assert '"picture_links"' in CONF

    def test_the_version_switcher_is_in_the_drawer_on_small_screens(self):
        assert '"primary_sidebar_end": ["version-switcher"]' in CONF
        assert any(
            "version-switcher" in head and "display: none" in body for head, body in _blocks()
        )
