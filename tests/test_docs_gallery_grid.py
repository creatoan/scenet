"""The Gallery page is a grid of thumbnails, and a picture is never recoloured (#394, #393).

The page is plain Markdown, so GitHub renders it as a list; the documentation's stylesheet
lays the same Markdown out as a grid, and these tests hold it to what a visitor was promised.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS = re.sub(
    r"/\*.*?\*/",
    "",
    (ROOT / "docs" / "_static" / "scenet.css").read_text(encoding="utf-8"),
    flags=re.DOTALL,
)
CONF = (ROOT / "docs" / "conf.py").read_text(encoding="utf-8")


def _rules(selector: str) -> list[str]:
    """The declaration blocks of every rule whose selector mentions this text."""
    return [body for head, body in re.findall(r"([^{}]+)\{([^{}]*)\}", CSS) if selector in head]


class TestTheGrid:
    def test_the_gallerys_cards_are_laid_out_in_a_grid(self):
        assert any("display: grid" in body for body in _rules("#gallery"))

    def test_the_grid_fills_the_width_with_as_many_columns_as_fit(self):
        bodies = " ".join(_rules("#gallery"))
        assert re.search(r"repeat\(auto-fill,\s*minmax\(", bodies)

    def test_a_thumbnail_is_the_svg_sized_by_css(self):
        bodies = " ".join(_rules("#gallery") + _rules("scenet-thumb"))
        assert "object-fit: contain" in bodies

    def test_a_card_that_has_focus_is_visible(self):
        heads = [head for head, _ in re.findall(r"([^{}]+)\{([^{}]*)\}", CSS)]
        assert any("#gallery" in head and "focus" in head for head in heads)

    def test_the_page_has_no_sidebar_to_leave_empty(self):
        assert re.search(r'html_sidebars\s*=\s*\{[^}]*"gallery"\s*:\s*\[\]', CONF, re.S)
        assert '"gallery/*"' in CONF


class TestPicturesAreNeverRecoloured:
    """Dark mode changes the page, not the drawing: a picture has its own colours."""

    def test_no_rule_inverts_or_filters_a_picture(self):
        assert not re.search(r"\b(?:backdrop-filter|mix-blend-mode)\s*:", CSS)
        assert not re.search(r"\bfilter\s*:\s*(?!none)\S", CSS)

    def test_no_rule_dims_a_picture_in_dark_mode(self):
        dark = re.findall(r"html\[data-theme=['\"]?dark['\"]?\][^{]*\{([^{}]*)\}", CSS)
        assert not any(
            "opacity" in body or re.search(r"filter:\s*(?!none)\S", body) for body in dark
        )
