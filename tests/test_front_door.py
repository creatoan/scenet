"""The front door: the README, the landing page, and what they promise.

The README is also the package's page on PyPI, where a relative link leads nowhere, so every
link in it is absolute and the page stays short. It and `docs/index.md` open the same way: the
two lines of the pitch, a comic page from the gallery, the three strong uses, buttons to the
playground, the gallery and the install guide, the AI-generated notice word for word, and a
door for each reader. PyPI's summary and the playground's header say the same two lines.

One umbrella panel, the gallery's `01`, is the example shown everywhere: any panel that has
Alice and Bob trade its two lines is that document, or that document with a setting added.

What Scenet does today is a feature matrix whose every "since" is checked against the
releases mined from the tags (`docs/reference/**/since.toml`) and against the CHANGELOG,
with unreleased work marked as such.
"""

import re
import runpy
import tomllib
from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.doc_examples import document_blocks, fences
from tests.myst import headings, sections
from tests.test_disclosure import NOTICE as DISCLOSURE

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
README = ROOT / "README.md"
HOME = DOCS / "index.md"
GALLERY = ROOT / "examples" / "gallery"
UMBRELLA = GALLERY / "01-two-characters.panel.yaml"
STATUS = DOCS / "explanation" / "status.md"
CHANGELOG = ROOT / "CHANGELOG.md"
SITE = "https://creatoan.github.io/scenet/"
PLAYGROUND = f"{SITE}playground/"
RAW = "https://raw.githubusercontent.com/creatoan/scenet/main/"

#: The notice, as `_flat` leaves it.
NOTICE = DISCLOSURE

#: The pitch: two lines, the same wherever a visitor first meets Scenet.
HEADING = "The comic compiler. Script in, lettered pages out."
SUBLINE = "Write what is in a comic panel. Scenet works out where everything goes, and draws it."
PITCH = f"{HEADING} {SUBLINE}"

#: The first picture on both pages: a page of the gallery that Scenet draws entirely by itself.
HERO = "80-umbrella-for-two.page-1.svg"

#: The three strong uses, in order, by how each begins.
USES = ("Comics from text", "Lettering for art you already have", "Storyboards from scripts")

#: The three uses and their closing line, word for word as the maintainer approved them.
APPROVED_USES = (
    "- Comics from text, for developers and models: describe a panel, a sequence or a page in "
    "YAML or JSON, and Scenet lays it out and letters it, the same way every time. "
    "- Lettering for art you already have: say where the faces and mouths are, and Scenet adds "
    "balloons in reading order, left to right or right to left, with a PDF for print and "
    "output a screen reader can read. "
    "- Storyboards from scripts: give it a comic script and say who is who, and it draws the "
    "panels and pages with the dialogue lettered. "
    "No image model is involved; Scenet can export each panel for one, and runs none."
)

#: The readers the front door has a door for, in order.
DOORS = ("Discover", "Write comics", "Build with Python", "Drive from a model", "Contribute")

#: What the three uses name between them: everything Scenet does beyond the single panel.
TODAY = (
    "sequence",
    "page",
    "comic script",
    "PDF",
    "screen reader",
    "art you already have",
    "right to left",
    "image model",
)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _flat(text: str) -> str:
    """Prose with its Markdown emphasis and line breaks taken out."""
    return re.sub(r"\s+", " ", re.sub(r"[*_]", "", text)).strip()


def _uses(text: str) -> str:
    """The three strong uses, and the line under them about image models."""
    match = re.search(rf"^- \*\*{USES[0]}\*\*.*?runs none\.$", text, re.MULTILINE | re.DOTALL)
    assert match, f"the page lists its uses from '{USES[0]}' to '... runs none.'"
    return _flat(match.group(0))


def _umbrella() -> dict[str, Any]:
    return yaml.safe_load(_read(UMBRELLA))


def _umbrella_source() -> str:
    """The gallery document, without the comment that introduces it there."""
    lines = _read(UMBRELLA).splitlines(keepends=True)
    while lines and (lines[0].startswith("#") or not lines[0].strip()):
        lines.pop(0)
    return "".join(lines)


# ---------------------------------------------------------------- the README


#: Markdown links and images, inline and by reference, and HTML attributes.
_TARGETS = (
    re.compile(r"\]\(\s*<?([^)\s>]+)"),
    re.compile(r"^\s*\[[^\]]+\]:\s*<?(\S+?)>?\s*$", re.MULTILINE),
    re.compile(r"""\b(?:href|src)\s*=\s*["']([^"']+)"""),
)


def _link_targets(text: str) -> list[str]:
    outside_code = re.sub(r"```.*?```", "", text, flags=re.DOTALL)
    return [target for pattern in _TARGETS for target in pattern.findall(outside_code)]


class TestTheReadme:
    """It is the PyPI page too: short, and every link absolute."""

    def test_it_has_links(self):
        assert len(_link_targets(_read(README))) > 10

    def test_every_link_is_absolute(self):
        relative = [
            target
            for target in _link_targets(_read(README))
            if not target.startswith(("https://", "mailto:"))
        ]
        assert relative == [], "pypi.org cannot follow these"

    def test_the_finder_sees_every_kind_of_link(self):
        sample = '[a](b.md) ![c](d.svg) <img src="e.png"> <a href="f">g</a>\n[h]: i.md\n'
        assert _link_targets(sample) == ["b.md", "d.svg", "i.md", "e.png", "f"]

    def test_it_is_short(self):
        """What it does, how to start, and a door for each reader; the site has the rest."""
        assert len(_read(README).splitlines()) <= 120

    def test_it_keeps_the_mcp_registry_marker(self):
        """The MCP registry verifies the package by this line of its PyPI description."""
        assert "<!-- mcp-name: io.github.creatoan/scenet -->" in _read(README)

    def test_its_pictures_are_on_main(self):
        pictures = re.findall(r"!\[[^\]]*\]\(([^)]+)\)", _read(README))
        assert pictures
        for picture in pictures:
            if picture.startswith(RAW):
                assert (ROOT / picture.removeprefix(RAW)).is_file(), picture

    def test_its_site_links_name_pages_that_exist(self):
        for target in _link_targets(_read(README)):
            if not target.startswith(SITE) or target.startswith(PLAYGROUND):
                continue
            page = target.removeprefix(SITE).partition("#")[0] or "index.html"
            if page in ("scenet-spec.md", "llms.txt"):
                continue
            source = DOCS / page.removesuffix(".html")
            assert source.with_suffix(".md").is_file(), target


# ---------------------------------------------------------------- the opening


@pytest.mark.parametrize("page", [README, HOME], ids=["README", "index"])
class TestTheOpening:
    """The hero, the notice and the doors, the same on both pages."""

    def test_it_opens_on_the_pitch(self, page: Path):
        flat = _flat(_read(page))
        assert PITCH in flat
        assert flat.index(PITCH) < flat.index(HERO)

    def test_the_heading_and_the_subline_are_two_lines(self, page: Path):
        lines = [_flat(line) for line in _read(page).splitlines()]
        assert HEADING in lines
        assert SUBLINE in lines
        assert lines.index(HEADING) < lines.index(SUBLINE)

    def test_it_leads_with_the_page_and_three_uses(self, page: Path):
        text = _read(page)
        uses = _uses(text)
        positions = [uses.index(use) for use in USES]
        assert positions == sorted(positions)
        assert text.index(HERO) < text.index(USES[0]) < text.index("\n## ")

    def test_the_uses_are_word_for_word(self, page: Path):
        assert _uses(_read(page)) == APPROVED_USES

    def test_the_uses_say_what_it_does_today(self, page: Path):
        uses = _uses(_read(page))
        for feature in TODAY:
            assert feature in uses, feature

    def test_the_uses_are_the_same_on_both(self, page: Path):
        assert _uses(_read(page)) == _uses(_read(README))

    def test_print_is_marked_until_it_is_released(self, page: Path):
        """`pip install scenet` gives the last release; the uses must not promise more."""
        released = _latest_release()
        since = _version(_since_of_option("build --pdf"))
        uses = _uses(_read(page))
        if since > released:
            assert f"from {_name(since)}" in uses
        else:
            assert f"from {_name(since)}" not in uses

    def test_the_buttons_come_before_the_notice(self, page: Path):
        text = _read(page)
        notice = _flat(text).index(NOTICE)
        flat = _flat(text)
        for target in ("playground/", "gallery", "install"):
            assert re.search(rf"{re.escape(SITE)}[\w/]*{target}|\b{target}", flat[:notice]), target

    def test_the_notice_is_word_for_word(self, page: Path):
        assert NOTICE in _flat(_read(page))

    def test_the_notice_follows_the_uses(self, page: Path):
        flat = _flat(_read(page))
        assert flat.index(_uses(_read(page))) < flat.index(NOTICE)

    def test_no_warning_box(self, page: Path):
        text = _read(page)
        assert "⚠️" not in text
        assert ":class: warning" not in text
        assert "narrowed to" not in text

    def test_a_door_for_each_reader(self, page: Path):
        flat = _flat(_read(page))
        positions = [flat.index(door) for door in DOORS]
        assert positions == sorted(positions)
        assert positions[0] > flat.index(NOTICE)


class TestTheOtherPitches:
    """PyPI's summary is one line, so the two lines follow each other on it."""

    def test_the_pypi_summary(self):
        project = tomllib.loads(_read(ROOT / "pyproject.toml"))["project"]
        assert project["description"] == PITCH

    def test_the_playground_header(self):
        page = _read(ROOT / "playground" / "index.html")
        header = page[page.index("<header") : page.index("</header>")]
        assert PITCH in _flat(re.sub(r"</?[a-z][^>]*>", "", header))


#: Words of music, which no text of Scenet has a use for; `orchestrator` is not one of them.
_MUSIC = re.compile(
    r"\b(music\w*|symphon\w*|melod\w*|orchestras?|orchestral|performers?|concertos?"
    # "Score" compares Scenet with music only in these; a leg's score, or a cost's, is a number.
    r"|scores? for (?:a )?comics?|has a score|is (?:not )?a score|transpos\w+ a score"
    r"|score metaphor|score[- ]and[- ]performer)\b",
    re.IGNORECASE,
)

#: The page that states the rule has to name what it forbids.
_THE_RULE = "Never compare Scenet with music."


def _texts() -> list[Path]:
    """Every page, what the package ships as text or code, and the other front doors."""
    return [
        *_published(),
        *(p for p in (ROOT / "src").rglob("*") if p.suffix in {".py", ".md", ".json", ".yaml"}),
        *ROOT.glob("skills/**/*.md"),
        *ROOT.glob("changelog.d/*.md"),
        ROOT / "playground" / "index.html",
        ROOT / "pyproject.toml",
        CHANGELOG,
    ]


class TestNothingIsComparedWithMusic:
    """Scenet draws comics, and every text says so directly."""

    def test_no_text_does(self):
        found = [
            (path.relative_to(ROOT).as_posix(), match.group(0))
            for path in _texts()
            for match in _MUSIC.finditer(_flat(_read(path)).replace(_THE_RULE, ""))
        ]
        assert found == []

    @pytest.mark.parametrize(
        "text",
        [
            "A score for comics",
            "Music has a score",
            "the score-and-performer thesis",
            "Retire the score metaphor",
            "like transposing a score",
            "The document is a score, and the renderer its performer",
        ],
    )
    def test_the_comparison_is_found(self, text: str):
        assert _MUSIC.search(text)

    @pytest.mark.parametrize(
        "text",
        [
            "A leg fails when its score falls below its threshold",
            "splitting scores marginally better",
            "`score < best_score`",
            "the orchestrator's ledger",
        ],
    )
    def test_the_ordinary_words_are_not(self, text: str):
        assert not _MUSIC.search(text)


# ---------------------------------------------------------------- its pictures


#: The pages that present Scenet, which a visitor reads before any other.
PRESENTATION = (
    README,
    HOME,
    DOCS / "explanation" / "why.md",
    DOCS / "tutorial" / "index.md",
    DOCS / "howto" / "index.md",
)

#: A Markdown picture, with or without a title, and an HTML one.
_PICTURES = (
    re.compile(r"!\[[^\]]*\]\(\s*<?([^)\s>]+)"),
    re.compile(r"""<img\b[^>]*?\bsrc\s*=\s*["']([^"']+)""", re.IGNORECASE),
    re.compile(r"^:*`*\{(?:image|figure)\}\s*(\S+)", re.MULTILINE),
)

#: What brings pixels into an SVG file: an `<image>`, or raster data written anywhere in it.
_RASTER = re.compile(r"<(?:\w+:)?(?:image|feImage)\b|data:image/(?!svg)", re.IGNORECASE)

#: The status badges, which other sites draw. Each one is an SVG file.
_BADGES = ("https://img.shields.io/", "https://github.com/creatoan/scenet/actions/")


def _pictures(text: str) -> list[str]:
    return [target for pattern in _PICTURES for target in pattern.findall(text)]


def _raster_pictures(page: Path, text: str) -> list[str]:
    """The pictures in the text of this page that are pixels, or that contain some."""
    found: list[str] = []
    for picture in _pictures(text):
        if picture.startswith(_BADGES):
            continue
        path = (
            ROOT / picture.removeprefix(RAW) if picture.startswith(RAW) else page.parent / picture
        )
        if path.suffix != ".svg" or _RASTER.search(_read(path)):
            found.append(picture)
    return found


class TestItsPicturesAreSharp:
    """Scenet draws every picture on these pages itself, so each one is sharp at any size.

    GitHub also refuses to show a picture that is embedded in an SVG file opened by itself.
    """

    @pytest.mark.parametrize(
        "page", PRESENTATION, ids=lambda page: page.relative_to(ROOT).as_posix()
    )
    def test_no_picture_has_pixels(self, page: Path):
        assert _raster_pictures(page, _read(page)) == []

    @pytest.mark.parametrize("page", [README, HOME], ids=["README", "index"])
    def test_the_pictures_are_found(self, page: Path):
        assert any(HERO in picture for picture in _pictures(_read(page)))

    @pytest.mark.parametrize(
        "text",
        [
            "![A page](images/gallery/34-supplied-art.strip.svg)",
            f"![A page]({RAW}docs/images/gallery/34-supplied-art.strip.svg)",
            '<img alt="A page" src="images/gallery/34-supplied-art.strip.svg">',
            "```{image} images/gallery/34-supplied-art.strip.svg",
            "![A painting](../examples/gallery/art/street.png)",
        ],
    )
    def test_pixels_are_found(self, text: str):
        assert len(_raster_pictures(HOME, text)) == 1


# ---------------------------------------------------------------- the umbrella panel


def _is_umbrella(document: object) -> bool:
    """Alice and Bob, and nobody else, trading the umbrella panel's two lines."""
    if not isinstance(document, dict) or "panels" in document or "pages" in document:
        return False
    lines = [
        event.get("say", {}).get("text")
        for event in document.get("script") or []
        if isinstance(event, dict)
    ]
    cast = document.get("cast")
    return (
        lines == ["You forgot your umbrella!", "I know."]
        and isinstance(cast, dict)
        and set(cast) == {"alice", "bob"}
    )


def _umbrella_blocks() -> list[tuple[str, dict[str, Any]]]:
    found: list[tuple[str, dict[str, Any]]] = []
    for block in document_blocks():
        if block.kind != "panel":
            continue
        try:
            document = yaml.safe_load(block.fence.text)
        except yaml.YAMLError:
            continue  # a document broken on purpose, to show its diagnostic
        if _is_umbrella(document):
            found.append((block.fence.where, document))
    for fence in fences(ROOT / "skills" / "scenet" / "SKILL.md"):
        if fence.language == "yaml" and _is_umbrella(yaml.safe_load(fence.text)):
            found.append((fence.where, yaml.safe_load(fence.text)))
    for path in sorted(ROOT.glob("examples/**/*.yaml")):
        document = yaml.safe_load(_read(path))
        if _is_umbrella(document):
            found.append((path.relative_to(ROOT).as_posix(), document))
    return found


UMBRELLAS = _umbrella_blocks()


class TestOneUmbrellaPanel:
    """The gallery's `01`, and only it, wherever the panel is shown."""

    def test_it_is_found(self):
        places = {where.split(":")[0] for where, _ in UMBRELLAS}
        assert {"README.md", "docs/index.md", "examples/gallery/01-two-characters.panel.yaml"} <= (
            places
        )

    @pytest.mark.parametrize(("where", "document"), UMBRELLAS, ids=[w for w, _ in UMBRELLAS])
    def test_it_is_the_gallerys_first(self, where: str, document: dict[str, Any]):
        """Exactly `01`, or `01` with a setting added (the language's complete example)."""
        assert {key: value for key, value in document.items() if key != "setting"} == (_umbrella())

    def test_the_complete_example_adds_only_a_setting(self):
        complete = yaml.safe_load(_read(GALLERY / "71-a-complete-panel.panel.yaml"))
        assert set(complete) - set(_umbrella()) == {"setting"}

    def test_the_readme_shows_it_drawn_and_opens_it(self):
        text = _read(README)
        block = re.search(r"```yaml\n(.*?)```", text, re.DOTALL)
        assert block
        assert block.group(1) == _umbrella_source()
        after = text[block.end() :]
        assert after.index(f"]({RAW}docs/images/gallery/01-two-characters.svg)") < 400
        assert f"{PLAYGROUND}#example=two-characters" in after

    def test_no_page_calls_it_the_panel_from_the_readme(self):
        places = [
            *ROOT.glob("docs/**/*.md"),
            *ROOT.glob("examples/**/*.yaml"),
            *ROOT.glob("skills/**/*.md"),
            *ROOT.glob("skills/**/*.yaml"),
            ROOT / "src" / "scenet" / "scenet-spec.md",
            *ROOT.glob("tests/*.py"),
        ]
        for path in places:
            if path.is_file() and path.name != Path(__file__).name:
                assert "panel from the README" not in _read(path), path

    def test_the_examples_folder_is_the_gallery(self):
        """One set of examples: the top-level files were folded into the gallery."""
        assert sorted(path.name for path in (ROOT / "examples").iterdir()) == ["gallery"]


# ---------------------------------------------------------------- what Scenet does today


def _version(text: str) -> tuple[int, int]:
    major, minor = text.split(".")[:2]
    return int(major), int(minor)


def _name(version: tuple[int, int]) -> str:
    return f"{version[0]}.{version[1]}"


def _releases() -> list[tuple[int, int]]:
    return [_version(v) for v in re.findall(r"^## \[(\d+\.\d+)\.\d+\]", _read(CHANGELOG), re.M)]


def _latest_release() -> tuple[int, int]:
    return max(_releases())


def _unreleased() -> tuple[int, int]:
    """The release what is on `main` ships in: the next minor, or a candidate's own."""
    version = tomllib.loads(_read(ROOT / "pyproject.toml"))["project"]["version"]
    latest = _latest_release()
    return (
        max(_version(version), (latest[0], latest[1] + 1))
        if "rc" in version
        else (
            latest[0],
            latest[1] + 1,
        )
    )


def _toml(path: str) -> dict[str, Any]:
    return tomllib.loads(_read(DOCS / path))


def _since_of_option(option: str) -> str:
    return _toml("reference/cli.since.toml")["options"][option]


def _since_of(evidence: str) -> str:
    """The release a name appeared in, read from the files mined from the tags."""
    cli = _toml("reference/cli.since.toml")
    language = _toml("reference/language/since.toml")
    api = _toml("reference/api/since.toml")["since"]
    if evidence.startswith("scenet "):
        command = evidence.removeprefix("scenet ")
        return cli["options"][command] if " " in command else cli["commands"][command]
    if evidence.endswith("()"):
        return api[evidence.removesuffix("()")]
    if evidence in api:
        return api[evidence]
    if ": " in evidence:
        key, _, value = evidence.partition(": ")
        return language["values"].get(f"{key}={value}") or language["keys"][key]
    return language["keys"][evidence]


#: The matrix's parts, in order; the roadmap follows them.
AREAS = ("Frontends", "Layout", "Lettering", "Outputs", "Tools")


def _rows() -> list[tuple[str, str, list[str], str]]:
    rows: list[tuple[str, str, list[str], str]] = []
    for section in sections(_read(STATUS)):
        if section.heading.text not in AREAS:
            continue
        for line in section.text.splitlines():
            cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
            if not line.startswith("|") or len(cells) != 3 or set(cells[2]) <= set("-"):
                continue
            if cells == ["Feature", "Written as", "Since"]:
                continue
            rows.append(
                (section.heading.text, cells[0], re.findall(r"`([^`]+)`", cells[1]), cells[2])
            )
    return rows


ROWS = _rows()


class TestWhatScenetDoesToday:
    def test_its_title(self):
        assert headings(_read(STATUS))[0].text == "What Scenet does today"

    def test_its_parts_then_the_roadmap(self):
        titles = [heading.text for heading in headings(_read(STATUS)) if heading.level == 2]
        assert titles == [*AREAS, "Roadmap"]

    def test_it_is_no_longer_a_log_of_phases(self):
        text = _read(STATUS)
        assert "Phase" not in text
        assert "phase" not in text
        assert "Single panels compile end to end" not in text

    def test_every_part_has_rows(self):
        assert {area for area, *_ in ROWS} == set(AREAS)

    @pytest.mark.parametrize(
        ("area", "feature", "evidence", "since"), ROWS, ids=[row[1] for row in ROWS]
    )
    def test_each_since_is_true(self, area: str, feature: str, evidence: list[str], since: str):
        """The earliest release of what it is written as, and a release the CHANGELOG has."""
        match = re.fullmatch(r"(\d+\.\d+)(, not yet released)?", since)
        assert match, f"{feature}: {since!r} is 'X.Y' or 'X.Y, not yet released'"
        version = _version(match.group(1))
        if evidence:
            assert version == min(_version(_since_of(name)) for name in evidence)
        if version > _latest_release():
            assert match.group(2), f"{feature} is not in {_name(_latest_release())}: say so"
            assert version == _unreleased()
        else:
            assert not match.group(2)
            assert version in _releases(), f"the CHANGELOG has no {_name(version)}"

    def test_unreleased_work_is_in_the_changelog(self):
        """A row marked not yet released has its entry under Unreleased or in `changelog.d/`.

        Right after a release nothing is marked, and both may be empty.
        """
        unreleased = _read(CHANGELOG).split("## [Unreleased]", 1)[1].split("\n## [", 1)[0]
        files = [p for p in (ROOT / "changelog.d").glob("*.md") if p.name != "README.md"]
        if any(since.endswith(", not yet released") for *_, since in ROWS):
            assert unreleased.strip() or files

    def test_the_specification_disclaimer_is_gone(self):
        for path in [
            *DOCS.rglob("*.md"),
            *ROOT.glob("skills/**/*.md"),
            ROOT / "src" / "scenet" / "scenet-spec.md",
        ]:
            if "_build" not in path.parts:
                assert "not a report of what is implemented" not in _read(path), path


# ---------------------------------------------------------------- the site's story


class TestTheStory:
    def test_why_scenet_answers_why(self):
        text = _read(DOCS / "explanation" / "why.md")
        assert headings(text)[0].text == "Why Scenet"
        for performer in ("SVG", "PDF", "artist", "image model"):
            assert performer in text, performer

    def test_the_style_layer_is_defined_or_gone(self):
        """ "Style layer" or "interpretation layer" is said only where it is defined."""
        for path in [*DOCS.rglob("*.md"), README]:
            if "_build" in path.parts:
                continue
            text = _read(path)
            for phrase in ("style layer", "interpretation layer"):
                if phrase in text.lower():
                    assert path == DOCS / "explanation" / "why.md", (path, phrase)
                    assert f"**{phrase}**" in text.lower(), "define it where it is said"

    def test_whats_new_is_the_changelog(self):
        text = _read(DOCS / "explanation" / "whats_new.md")
        assert headings(text)[0].text == "What's new"
        assert re.search(r"```\{include\} \.\./\.\./CHANGELOG\.md", text)

    def test_about_leads_to_each(self):
        text = _read(DOCS / "explanation" / "index.md")
        for page in (
            "why",
            "status",
            "whats_new",
            "design_decisions",
            "prior_art",
            "design_notes/index",
        ):
            assert f"]({page}.md)" in text, page

    def test_the_spike_is_a_superseded_design_note(self):
        assert not (DOCS / "explanation" / "pdf_print_spike.md").exists()
        text = _read(DOCS / "explanation" / "design_notes" / "pdf_print_spike.md")
        assert "Superseded" in text.split("\n## ", 1)[0]

    def test_design_decisions_is_named_so_and_grouped(self):
        text = _read(DOCS / "explanation" / "design_decisions.md")
        found = headings(text)
        assert found[0].text == "Design decisions"
        themes = [index for index, heading in enumerate(found) if heading.level == 2]
        assert len(themes) >= 5
        assert found[1].level == 2, "every decision is under a theme"
        for index in themes:
            assert found[index + 1].level == 3, f"{found[index].text} holds its decisions"


# ---------------------------------------------------------------- said once


#: Statements each said on one page, which every other page links instead of repeating.
SAID_ONCE = {
    "Anyone may write another program that reads these files": "explanation/why.md",
    "No wall-clock time, no unseeded randomness": "reference/language/index.md",
    "the exact wheel `uv build` produces": "howto/use_the_playground.md",
}


def _published() -> list[Path]:
    pages = [path for path in DOCS.rglob("*.md") if "_build" not in path.parts]
    return [*pages, README, ROOT / "playground" / "README.md", ROOT / "editor" / "README.md"]


@pytest.mark.parametrize(("statement", "home"), sorted(SAID_ONCE.items()))
def test_said_once(statement: str, home: str):
    saying = [path for path in _published() if statement.lower() in _flat(_read(path)).lower()]
    assert saying == [DOCS / home]


# ---------------------------------------------------------------- issue numbers


#: Pages a reader reads to learn or decide; the contributor's pages keep their history.
_HISTORY = {DOCS / "maintainer"}
#: `#71`, but not a colour, `#111111`.
_ISSUE = re.compile(r"(?<![\w/&\[])#\d{1,4}(?!\w)|\[#\d+\]")


def _reader_pages() -> list[Path]:
    return [
        path
        for path in DOCS.rglob("*.md")
        if "_build" not in path.parts and not any(folder in path.parents for folder in _HISTORY)
    ]


@pytest.mark.parametrize("page", _reader_pages(), ids=lambda p: p.relative_to(DOCS).as_posix())
def test_no_issue_numbers(page: Path):
    """Say what the thing does; an issue number means nothing to a reader."""
    text = re.sub(r"coated #1 sheetfed", "", _read(page))
    assert _ISSUE.findall(text) == []


# ---------------------------------------------------------------- navigation


#: The navbar, as the landing page's table of contents gives it.
NAVBAR = (
    ("Learn", "tutorial/index"),
    ("Guides", "howto/index"),
    ("Language", "reference/index"),
    ("Python API", "reference/api/index"),
    ("Gallery", "gallery"),
    ("Playground", PLAYGROUND),
    ("About", "explanation/index"),
)

#: The how-to guides, by what the reader is doing.
GUIDE_GROUPS = ("Writing", "Art and characters", "Output", "Tooling", "Integration")


def _toctrees(text: str) -> list[list[str]]:
    blocks = re.findall(r"```\{toctree\}\n(.*?)```", text, re.DOTALL)
    return [
        [line.strip() for line in block.splitlines() if line.strip() and not line.startswith(":")]
        for block in blocks
    ]


class TestTheNavbar:
    def test_it_reads_by_reader(self):
        entries = [entry for tree in _toctrees(_read(HOME)) for entry in tree]
        assert entries == [f"{title} <{target}>" for title, target in NAVBAR]

    def test_it_fits_without_a_dropdown(self):
        options = runpy.run_path(str(DOCS / "conf.py"))["html_theme_options"]
        assert options["header_links_before_dropdown"] >= len(NAVBAR)

    def test_contribute_is_in_the_footer(self):
        options = runpy.run_path(str(DOCS / "conf.py"))["html_theme_options"]
        assert "contribute-link" in options["footer_end"]
        template = _read(DOCS / "_templates" / "contribute-link.html")
        assert "pathto('maintainer/index')" in template
        assert ">Contribute<" in re.sub(r"\s+", "", template)

    def test_the_maintainer_guide_is_left_out_of_the_navbar(self):
        assert _read(DOCS / "maintainer" / "index.md").startswith("---\norphan: true\n---\n")

    def test_the_python_api_is_not_also_under_language(self):
        trees = _toctrees(_read(DOCS / "reference" / "index.md"))
        assert all("api/index" not in tree for tree in trees)


def _guides() -> list[Path]:
    return sorted(path for path in (DOCS / "howto").glob("*.md") if path.stem != "index")


class TestTheGuides:
    """Every guide advertised, under what the reader is doing, with a line each."""

    def test_grouped(self):
        titles = [h.text for h in headings(_read(DOCS / "howto" / "index.md")) if h.level == 2]
        assert titles == list(GUIDE_GROUPS)

    def test_every_guide_once_with_a_line(self):
        listed: list[str] = []
        for section in sections(_read(DOCS / "howto" / "index.md")):
            items = re.split(r"\n(?=- )|\n\n", section.text)
            for line in (" ".join(item.split()) for item in items):
                if match := re.match(r"- \*\*\[[^\]]+\]\(([\w-]+)\.md\)\*\* — (.+)", line):
                    assert match.group(2).endswith("."), line
                    listed.append(match.group(1))
        assert sorted(listed) == [guide.stem for guide in _guides()]

    def test_every_guide_in_the_toctree(self):
        trees = _toctrees(_read(DOCS / "howto" / "index.md"))
        assert sorted(entry for tree in trees for entry in tree) == [g.stem for g in _guides()]

    def test_the_playground_has_its_guide(self):
        text = _read(DOCS / "howto" / "use_the_playground.md")
        assert headings(text)[0].text == "Use the playground"
        assert "Puppet…" in text
        readme = _read(ROOT / "playground" / "README.md")
        assert "## Building" in readme
        assert f"{SITE}howto/use_the_playground.html" in readme

    def test_the_playground_guide_names_every_button(self):
        """Each button the toolbar has: a new one fails here until the guide says what it does."""
        page = _read(ROOT / "playground" / "index.html")
        guide = _read(DOCS / "howto" / "use_the_playground.md")
        names: list[str] = []
        for button in re.finditer(
            r"<button(?P<attributes>[^>]*)>(?P<body>.*?)</button>", page, re.S
        ):
            if 'id="' not in button["attributes"]:
                continue  # an item of the Download menu, which the guide names as a list
            label = re.search(r'aria-label="([^"]+)"', button["attributes"])
            names.append(
                label[1] if label else " ".join(re.sub(r"<[^>]+>", " ", button["body"]).split())
            )
        assert len(names) > 20
        for name in names:
            assert name.removesuffix(" PDF") in guide, name
