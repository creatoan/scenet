"""The AI-generation disclosure must appear on every published surface.

This project is deliberately almost entirely AI-generated, and says so. That statement
is a requirement rather than a courtesy: anyone who finds this package on PyPI, installs
the extension, or opens the playground is entitled to know what they are looking at
before they decide to rely on it.

It is tested rather than trusted because it is exactly the kind of thing that quietly
disappears -- somebody rewrites a description, trims a README, restructures a page, and
the disclosure goes with it. Nobody notices, because nothing was watching.

Each surface below is a place a stranger can encounter this project without having read
anything else. They all say it in the same words: `NOTICE` where there is room for it, and its
first sentence, `HEADLINE`, where the surface is one line.
"""

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent

#: The statement, in one line.
HEADLINE = "This project is deliberately AI-generated."

#: The notice, word for word, wherever there is room for it.
NOTICE = (
    f"{HEADLINE} "
    "Its architecture, code, tests and documentation are almost entirely written by AI, under "
    "human direction, checked by automated tests and AI review. "
    "It is a personal training ground for learning to work with AI coding tools, "
    "so treat it accordingly."
)

#: Every file that carries the whole notice, and what it becomes.
SURFACES = {
    "README.md": "the PyPI project page (readme = README.md) and the GitHub landing page",
    "docs/index.md": "the documentation site home page",
    "playground/index.html": "the browser playground",
    "editor/README.md": "the VS Code extension description, shown before installing",
    "playground/README.md": "anyone reading the playground source",
    "skills/scenet/SKILL.md": "the Agent Skill, loaded into a coding agent's context",
    "skills/scenet/references/core.md": "the agent core, as the Agent Skill carries it",
    "src/scenet/scenet-spec.md": "the spec pack, handed to chat models and served over MCP",
    "docs/reference/agent_core.md": "the agent core, served alone as scenet-core.md to models",
}

#: The surfaces of one line, which carry the notice's first sentence.
ONE_LINE_SURFACES = {
    "editor/package.json": "the VS Code marketplace listing",
    "scripts/site_versions.py": "the page left where an old version's playground was",
    "scripts/build_spec.py": "llms.txt, the index a retrieval system reads",
}


def _text(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def _said(relative: str) -> str:
    """A surface's words, without its quoting, its markup or its line breaks."""
    text = re.sub(r"(?m)^> ?", "", _text(relative))
    text = re.sub(r"</?[a-z][^>]*>", "", text).replace("**", "")
    return " ".join(text.split())


@pytest.mark.parametrize(("path", "surface"), SURFACES.items(), ids=list(SURFACES))
def test_surface_carries_the_notice_word_for_word(path: str, surface: str):
    assert NOTICE in _said(path), f"{path} becomes {surface}, and must disclose"


@pytest.mark.parametrize(
    ("path", "surface"), ONE_LINE_SURFACES.items(), ids=list(ONE_LINE_SURFACES)
)
def test_one_line_surface_carries_its_first_sentence(path: str, surface: str):
    assert HEADLINE in _said(path), f"{path} becomes {surface}, and must disclose"


@pytest.mark.parametrize("path", [*SURFACES, *ONE_LINE_SURFACES])
def test_no_surface_claims_human_review_or_the_old_words(path: str):
    said = _said(path)
    assert "direction and review" not in said
    assert "experiment first" not in said
    assert "usable tool" not in said


def test_the_notice_is_three_sentences_at_most():
    assert len(re.findall(r"\.(?: |$)", NOTICE)) <= 3


class TestPyPI:
    """The package page is the one a stranger is most likely to land on first."""

    def test_the_readme_is_the_long_description(self):
        """If this stops being true, the disclosure stops reaching PyPI."""
        assert 'readme = "README.md"' in _text("pyproject.toml")

    def test_the_disclosure_is_under_the_hero(self):
        """Buried at the bottom of a long README, it may as well not be there.

        It follows the hero -- the tour's picture, what Scenet does and the buttons -- and comes
        before the first section, so it is on the first screen.
        """
        lines = _text("README.md").splitlines()
        position = next(index for index, line in enumerate(lines) if HEADLINE in line)
        first_section = next(index for index, line in enumerate(lines) if line.startswith("## "))
        assert position < first_section, "the disclosure belongs above the first section"

    def test_it_is_said_in_full_and_bold(self):
        """A compact line, but the whole statement, its claim in bold, not a footnote."""
        text = " ".join(_text("README.md").split())
        assert f"**{HEADLINE}**" in text
        assert NOTICE in _said("README.md")


class TestVSCodeExtension:
    """The marketplace description is shown before anyone reads the README."""

    def test_the_manifest_description_discloses(self):
        manifest = json.loads(_text("editor/package.json"))
        assert HEADLINE in manifest["description"]


class TestPlayground:
    """A page anyone can reach with one click, and use without reading anything."""

    def test_the_disclosure_is_visible_without_scrolling(self):
        """In the header, not only the footer. A page this tall hides its footer."""
        markup = _text("playground/index.html")
        header = markup[markup.index("<header") : markup.index("</header>")]
        assert HEADLINE in header
