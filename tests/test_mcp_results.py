"""MCP results sized for a model's context (#443).

A model pays for every character a tool returns. These tests hold each result to that: a
document with pages returns its pages unless panels are asked for, `compile` summarises
unless the whole Core is asked for, a long part of the spec answers with its contents, to
be read by heading or by search, nothing comes
back twice, and a result over the server's cap is a finding that says how to narrow it --
never megabytes of text.
"""

import json
import re
from pathlib import Path
from typing import Any, cast

import anyio
import pytest
from mcp import Client
from mcp.types import CallToolResult, EmbeddedResource, TextContent, TextResourceContents

import scenet
from scenet import mcp as scenet_mcp
from scenet.mcp import MAX_RESULT_CHARACTERS, SEARCH_MATCHES, Section, build_server, get_spec
from scenet.spec_pack import SPEC_PARTS, part

ROOT = Path(__file__).resolve().parent.parent
GALLERY = ROOT / "examples" / "gallery"

#: What one call may cost a model, in characters, for any example of the gallery: `render`
#: with its default arguments, and `compile` at its default, the summary.
RENDER_BUDGET = MAX_RESULT_CHARACTERS
COMPILE_BUDGET = 12_000

VALID = """\
panel: {size: [420, 560]}
cast:
  alice: {reference: alice, at: left_third}
  bob:   {reference: bob,   at: right_third, facing: left}
staging:
  - alice left_of bob
script:
  - say: {by: alice, text: "Hello there."}
"""

SCENE = """\
panel: {size: [420, 560]}
cast:
  alice: {reference: alice}
panels:
  first:
    script:
      - say: {by: alice, text: "One."}
  second:
    over: first
    camera: {shot: close_up}
"""

PAGED = SCENE + "pages: [{tiers: [{panels: [first, second]}]}]\n"


def call(
    tool: str,
    arguments: dict[str, Any] | None = None,
    **server: Any,
) -> CallToolResult:
    """One tool call through a real MCP client session, in process."""

    served = build_server(**server)

    async def go() -> CallToolResult:
        async with Client(served) as client:
            return await client.call_tool(tool, arguments or {})

    try:
        return anyio.run(go)
    finally:
        # A server bounded in time has worker processes: stopped here, not left running.
        served.close()


def texts(result: CallToolResult) -> list[str]:
    return [block.text for block in result.content if isinstance(block, TextContent)]


def resources(result: CallToolResult) -> list[TextResourceContents]:
    found = []
    for block in result.content:
        if isinstance(block, EmbeddedResource):
            assert isinstance(block.resource, TextResourceContents)
            found.append(block.resource)
    return found


def cost(result: CallToolResult) -> int:
    """What a result costs a model: every character of text and of every resource."""
    return sum(len(text) for text in texts(result)) + sum(len(r.text) for r in resources(result))


def compact(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def findings(result: CallToolResult) -> list[dict[str, Any]]:
    assert result.is_error, texts(result)
    assert result.structured_content is not None
    return result.structured_content["findings"]


class TestNothingTwice:
    """A structured result's text is its compact JSON, once; a text result is its text, once."""

    @pytest.mark.parametrize(
        ("tool", "arguments"),
        [
            ("list_puppets", {}),
            ("validate", {"source": VALID}),
            ("validate", {"source": VALID, "deep": True}),
            ("compile", {"source": PAGED}),
            ("compile", {"source": PAGED, "detail": "full"}),
            ("render", {"source": PAGED, "panels": ["first", "second"]}),
            ("render", {"source": VALID, "conditioning": True}),
            ("compile", {"source": "cast: {a: {reference: alice}}\nscript: [{say: {by: b}}]\n"}),
            ("render", {"source": VALID, "sytnax": "yaml"}),
        ],
    )
    def test_a_structured_result_is_its_compact_json_in_one_text_block(
        self, tool: str, arguments: dict[str, Any]
    ):
        result = call(tool, arguments)
        assert result.structured_content is not None
        (text,) = texts(result)
        assert text == compact(result.structured_content)
        for resource in resources(result):
            assert resource.text not in text

    def test_so_is_builds(self, tmp_path: Path):
        result = call("build", {"source": VALID, "name": "umbrella"}, output=tmp_path)
        assert result.structured_content is not None
        # Less each file's `file://` URI, which would name the output folder (#524): each
        # link carries it.
        shown = json.loads(json.dumps(result.structured_content))
        for item in shown["files"]:
            del item["uri"]
        assert texts(result) == [compact(shown)]

    @pytest.mark.parametrize("arguments", [{}, {"section": "characters"}, {"search": "close_up"}])
    def test_the_spec_is_text_and_nothing_else(self, arguments: dict[str, Any]):
        """No `{"result": ...}` wrapper: the spec has no structure a schema could describe."""
        result = call("get_spec", arguments)
        assert result.structured_content is None
        assert len(result.content) == 1

    def test_the_spec_declares_no_output_schema(self):
        async def go() -> Any:
            async with Client(build_server()) as client:
                return await client.list_tools()

        (spec,) = [tool for tool in anyio.run(go).tools if tool.name == "get_spec"]
        assert spec.output_schema is None


class TestRenderSelection:
    def test_a_document_with_pages_returns_its_pages_only(self):
        result = call("render", {"source": PAGED})
        assert [svg.uri for svg in resources(result)] == ["scenet://pages/1.svg"]

    def test_a_document_without_pages_returns_every_panel(self):
        result = call("render", {"source": SCENE})
        assert [svg.uri for svg in resources(result)] == [
            "scenet://panels/first.svg",
            "scenet://panels/second.svg",
        ]

    def test_panels_asked_for_are_the_panels_returned(self):
        result = call("render", {"source": PAGED, "panels": ["second"]})
        assert [svg.uri for svg in resources(result)] == ["scenet://panels/second.svg"]

    def test_panels_and_pages_together(self):
        result = call("render", {"source": PAGED, "panels": ["first"], "pages": [1]})
        assert [svg.uri for svg in resources(result)] == [
            "scenet://panels/first.svg",
            "scenet://pages/1.svg",
        ]

    def test_a_panel_selected_is_the_one_a_whole_render_returns(self):
        (alone,) = resources(call("render", {"source": SCENE, "panels": ["second"]}))
        _, second = resources(call("render", {"source": SCENE}))
        assert alone.text == second.text

    def test_an_unknown_panel_is_a_finding_naming_the_panels_there_are(self):
        (finding,) = findings(call("render", {"source": PAGED, "panels": ["secnod"]}))
        assert finding["rule"] == "scenet/bad-argument"
        assert finding["argument"] == "panels"
        assert finding["allowed"] == ["first", "second"]
        assert finding["suggestion"] == "second"

    def test_a_page_the_document_does_not_have_is_a_finding(self):
        (finding,) = findings(call("render", {"source": PAGED, "pages": [2]}))
        assert finding["rule"] == "scenet/bad-argument"
        assert finding["argument"] == "pages"
        assert finding["allowed"] == ["1"]

    def test_pages_of_a_document_without_any_is_a_finding(self):
        (finding,) = findings(call("render", {"source": SCENE, "pages": [1]}))
        assert finding["argument"] == "pages"
        assert finding["allowed"] == []

    def test_conditioning_follows_the_panels_asked_for(self):
        result = call("render", {"source": SCENE, "panels": ["first"], "conditioning": True})
        assert [svg.uri for svg in resources(result)] == [
            "scenet://panels/first.svg",
            "scenet://panels/first.pose.json",
            "scenet://panels/first.boxes.json",
            "scenet://panels/first.depth.svg",
            "scenet://panels/first.mask.svg",
            "scenet://panels/first.semantics.json",
        ]

    def test_compile_takes_the_same_selection(self):
        result = call("compile", {"source": PAGED, "panels": ["second"], "pages": []})
        assert result.structured_content is not None
        assert [panel["name"] for panel in result.structured_content["panels"]] == ["second"]
        assert result.structured_content["pages"] == []


class TestTheCap:
    def test_a_result_over_the_cap_is_a_located_finding(self):
        result = call("render", {"source": SCENE}, max_result=4_000)
        (finding,) = findings(result)
        assert finding["rule"] == "scenet/result-too-large"
        assert finding["level"] == "error"
        # It states the size, the cap, and what made it that size.
        assert "4,000" in finding["message"]
        assert "scenet://panels/first.svg" in finding["message"]
        assert "scenet://panels/second.svg" in finding["message"]
        assert "`panels`" in finding["fix"]
        assert "live_text" in finding["fix"]
        assert "build" not in finding["fix"]
        assert cost(result) < 4_000

    def test_with_an_output_folder_it_says_to_build(self, tmp_path: Path):
        result = call("render", {"source": SCENE}, max_result=4_000, output=tmp_path)
        (finding,) = findings(result)
        assert "`build`" in finding["fix"]
        assert not list(tmp_path.iterdir()), "render never writes"

    def test_a_full_core_over_it_says_to_ask_for_the_summary(self):
        result = call("compile", {"source": SCENE, "detail": "full"}, max_result=4_000)
        (finding,) = findings(result)
        assert finding["rule"] == "scenet/result-too-large"
        assert "summary" in finding["fix"]

    def test_the_spec_over_it_says_to_read_by_heading_or_search(self):
        (finding,) = findings(call("get_spec", {"section": "language"}, max_result=1_000))
        assert "heading" in finding["fix"]
        assert "search" in finding["fix"]

    def test_the_cap_is_documented(self):
        reference = (ROOT / "docs" / "reference" / "mcp.md").read_text(encoding="utf-8")
        assert f"{MAX_RESULT_CHARACTERS:,}" in reference

    def test_a_server_bounded_in_time_holds_its_workers_to_it(self):
        result = call("render", {"source": SCENE}, max_result=4_000, timeout=60)
        (finding,) = findings(result)
        assert finding["rule"] == "scenet/result-too-large"


def _gallery() -> list[Path]:
    return sorted(
        path
        for path in GALLERY.iterdir()
        if path.is_file() and path.name.endswith((".panel.yaml", ".scene.yaml", ".script"))
    )


class TestTheGalleryWithinBudget:
    """Every worked example costs a model less than the stated budget, as it is asked for."""

    @pytest.mark.parametrize("path", _gallery(), ids=lambda path: path.name)
    def test_render_and_the_summary_compile(self, path: Path):
        arguments = {
            "source": path.read_text(encoding="utf-8"),
            "syntax": "script" if path.suffix == ".script" else "yaml",
        }

        async def go() -> tuple[CallToolResult, CallToolResult]:
            async with Client(build_server(root=GALLERY)) as client:
                return (
                    await client.call_tool("render", arguments),
                    await client.call_tool("compile", arguments),
                )

        rendered, compiled = anyio.run(go)
        assert not rendered.is_error, texts(rendered)
        assert not compiled.is_error, texts(compiled)
        assert cost(rendered) <= RENDER_BUDGET
        assert cost(compiled) <= COMPILE_BUDGET


class TestCompileSummary:
    def test_the_summary_is_the_default_and_carries_no_core(self):
        result = call("compile", {"source": VALID})
        assert result.structured_content is not None
        (panel,) = result.structured_content["panels"]
        assert panel["core"] is None
        assert (panel["width"], panel["height"]) == (420.0, 560.0)

    def test_it_has_every_actor_and_balloon_with_its_box(self):
        result = call("compile", {"source": VALID})
        assert result.structured_content is not None
        (panel,) = result.structured_content["panels"]
        core = scenet.compile_panel(VALID).core
        assert [actor["id"] for actor in panel["actors"]] == [a.id for a in core.actors]
        (balloon,) = panel["lettering"]
        assert balloon["kind"] == "speech"
        assert balloon["speaker"] == "alice"
        (placed,) = core.balloons
        assert balloon["box"] == {
            "x": placed.box.x,
            "y": placed.box.y,
            "width": placed.box.width,
            "height": placed.box.height,
        }
        for actor in panel["actors"]:
            assert set(actor["box"]) == {"x", "y", "width", "height"}

    def test_its_notes_name_their_rule(self):
        crowded = (
            "{panel: {size: [600.0, 400.0]}, camera: {shot: close_up},"
            " cast: {a: {reference: alice}, b: {reference: bob}}, staging: [a left_of b]}"
        )
        result = call("compile", {"source": crowded})
        assert result.structured_content is not None
        (panel,) = result.structured_content["panels"]
        assert "scenet/camera-retreated" in [note["rule"] for note in panel["notes"]]

    def test_a_page_has_each_frame(self):
        result = call("compile", {"source": PAGED})
        assert result.structured_content is not None
        (page,) = result.structured_content["pages"]
        assert page["core"] is None
        assert [frame["panel"] for frame in page["frames"]] == ["first", "second"]
        assert set(page["frames"][0]) == {"panel", "x", "y", "width", "height"}

    def test_the_whole_core_is_opt_in(self):
        result = call("compile", {"source": VALID, "detail": "full"})
        assert result.structured_content is not None
        (panel,) = result.structured_content["panels"]
        assert panel["core"] == json.loads(scenet.compile_panel(VALID).core.to_json())

    def test_the_summary_costs_a_fraction_of_the_core(self):
        summary = cost(call("compile", {"source": VALID}))
        full = cost(call("compile", {"source": VALID, "detail": "full"}))
        assert summary * 4 < full


class TestSpecByHeading:
    def test_one_heading_of_a_section(self):
        text = texts(call("get_spec", {"section": "language", "heading": "`camera`"}))[0]
        assert text.startswith("## `camera`\n")
        assert "\n## `setting`" not in text
        assert text in part("language")

    def test_a_heading_is_matched_without_its_marks_or_case(self):
        exact = call("get_spec", {"section": "language", "heading": "`camera`"})
        loose = call("get_spec", {"section": "language", "heading": "Camera"})
        assert texts(loose) == texts(exact)

    def test_a_sub_heading_stops_at_the_next_of_its_level_or_above(self):
        text = texts(call("get_spec", {"section": "shot-types", "heading": "Table"}))[0]
        assert text.startswith("## Table\n")
        assert "## A panel with nobody in it" not in text

    def test_without_a_section_every_part_is_looked_in(self):
        alone = call("get_spec", {"heading": "Table"})
        assert texts(alone) == texts(
            call("get_spec", {"section": "shot-types", "heading": "Table"})
        )

    def test_a_comment_in_an_example_is_no_heading(self):
        (finding,) = findings(
            call("get_spec", {"section": "gallery", "heading": "The umbrella panel"})
        )
        assert finding["rule"] == "scenet/bad-argument"

    def test_an_unknown_heading_is_a_finding_with_the_nearest(self):
        (finding,) = findings(call("get_spec", {"section": "language", "heading": "camra"}))
        assert finding["rule"] == "scenet/bad-argument"
        assert finding["argument"] == "heading"
        assert finding["suggestion"] == "`camera`"
        assert "`camera`" in finding["allowed"]

    @pytest.mark.parametrize(
        ("section", "wanted", "held"),
        [
            ("diagnostics", "balloons", "balloon"),
            ("diagnostics", "Balloon", "balloon"),
            ("language", "`puppets`", "puppet"),
            ("language", "identifier", "identifier"),
        ],
    )
    def test_a_word_that_headings_hold_offers_those_headings(
        self, section: str, wanted: str, held: str
    ):
        (finding,) = findings(call("get_spec", {"section": section, "heading": wanted + "  "}))
        assert finding["allowed"]
        assert all(held in heading.casefold() for heading in finding["allowed"])
        assert "hold that word" in finding["message"]
        for heading in finding["allowed"]:
            get_spec(section=cast("Section", section), heading=heading)

    def test_a_word_no_heading_holds_offers_the_headings_that_mention_it(self):
        (finding,) = findings(call("get_spec", {"section": "language", "heading": "balloons"}))
        assert 1 < len(finding["allowed"]) <= 10
        assert finding["allowed"][0] == "`script`"
        assert "mention it" in finding["message"]
        for heading in finding["allowed"]:
            assert "balloon" in get_spec(section="language", heading=heading).casefold()

    def test_a_word_is_looked_for_in_every_part_without_a_section(self):
        (finding,) = findings(call("get_spec", {"heading": "captionses"}))
        assert finding["allowed"]

    def test_a_word_no_heading_holds_offers_the_headings_there_are(self):
        (finding,) = findings(call("get_spec", {"section": "language", "heading": "zzzqqq"}))
        assert "`camera`" in finding["allowed"]

    def test_heading_and_search_together_are_refused(self):
        (finding,) = findings(call("get_spec", {"heading": "Table", "search": "close_up"}))
        assert finding["rule"] == "scenet/bad-argument"


#: How a `get_spec` answer begins when it is the contents of a section or heading, not its text.
CONTENTS = "**Contents only, not the text of "


def _listed(answer: str) -> list[str]:
    """The headings a contents answer offers, each as `heading` is to be given."""
    offered = answer.split("\nHeadings to ask for:\n\n")[1]
    return [line.split(": ", 1)[1] for line in offered.splitlines() if line.startswith("- ")]


def _opening(answer: str) -> str:
    """The text a contents answer carries itself: what comes before the first sub-heading."""
    return answer.split("\n---\n\n", 1)[1].split("\nHeadings to ask for:\n", maxsplit=1)[0]


def _read(section: Section, answer: str, leaves: list[str]) -> str:
    """All of `section` under an answer, following every heading each contents lists."""
    if not answer.startswith(CONTENTS):
        leaves.append(answer)
        return answer
    assert len(answer) <= scenet_mcp.SECTION_CHARACTERS
    below = [
        _read(section, get_spec(section=section, heading=heading), leaves)
        for heading in _listed(answer)
    ]
    return "\n".join([_opening(answer), *below])


def _words(text: str) -> list[str]:
    """The lines with something on them: the blank ones between two headings are not kept."""
    return [line for line in text.split("\n") if line.strip()]


class TestALongSectionAnswersWithItsContents:
    """A part of the pack grows with the language; one answer must not grow with it."""

    @pytest.mark.parametrize("section", list(SPEC_PARTS))
    def test_every_line_of_a_section_is_reached_through_short_answers(self, section: str):
        leaves: list[str] = []
        read = _read(cast("Section", section), get_spec(section=cast("Section", section)), leaves)
        assert _words(read) == _words(part(section))
        for leaf in leaves:
            if len(leaf) > scenet_mcp.SECTION_CHARACTERS:
                # Only what has no heading to divide it at, and never near the cap: a part
                # that comes near it fails here, not in a model's call.
                undivided = (
                    f"{leaf.splitlines()[0]!r} of `{section}` answers {len(leaf):,} characters "
                    "with no heading under it to divide it at: give it sub-headings in the "
                    "page it comes from, then run scripts/build_spec.py"
                )
                assert not re.search(r"(?m)^##+ ", leaf), undivided
                assert len(leaf) <= MAX_RESULT_CHARACTERS * 3 // 4, undivided

    def test_the_language_answers_with_its_contents(self):
        text = texts(call("get_spec", {"section": "language"}))[0]
        first, *_ = text.split("\n")
        assert first.startswith(CONTENTS)
        assert '`get_spec(section="language", heading="The layers")`' in first
        assert f"{len(part('language')):,} characters" in text
        assert "`camera`" in _listed(text)

    def test_the_call_it_shows_answers_with_that_heading(self):
        text = get_spec(section="language")
        shown = re.search(r'get_spec\(section="(.*?)", heading=(".*?")\)', text)
        assert shown is not None
        asked = get_spec(section="language", heading=json.loads(shown[2]))
        assert asked.startswith(f"## {_listed(text)[0]}\n")

    def test_a_long_heading_answers_with_its_contents_too(self):
        text = get_spec(heading="Errors")
        assert text.startswith(CONTENTS)
        assert 'get_spec(section="diagnostics", heading=' in text

    def test_a_long_text_with_no_heading_comes_whole(self):
        assert len(part("schema")) > scenet_mcp.SECTION_CHARACTERS
        assert get_spec(section="schema") == part("schema")

    def test_the_tool_says_where_to_begin(self):
        description = " ".join((get_spec.__doc__ or "").split())
        assert "To write a panel, call it with no argument first" in description
        assert "answered with its contents" in description

    def test_the_opening_words_are_those_of_a_contents_answer_alone(self):
        assert scenet_mcp.CONTENTS_OPENING == CONTENTS
        assert get_spec(section="language").startswith(CONTENTS)
        assert CONTENTS not in "".join(part(name) for name in SPEC_PARTS)
        assert not get_spec().startswith(CONTENTS)
        assert not get_spec(search="balloon").startswith(CONTENTS)

    def test_the_reference_says_what_is_promised(self):
        reference = (ROOT / "docs" / "reference" / "mcp.md").read_text(encoding="utf-8")
        section = reference.split("### Long parts answer with their contents\n")[1]
        promised = " ".join(section.split("\n### ")[0].split())
        for promise in (
            "What a client can rely on is the arguments",
            "these two kinds of answer",
            f"begins with the words `{CONTENTS.rstrip()}`",
            "and no other answer does",
            "are not part of that promise",
        ):
            assert promise in promised, promise


#: A part whose headings are hard to name: the same words twice, marks and code.
AWKWARD = """\
# Title

Opening.

## Twice

first
PADDING

## Twice

second

## Twice (2)

a heading that is already called so

## `a` > "b": c (1,000 characters) — d

third

## C

plain

## C#

sharp

## Deep

### Twice

under Deep
""".replace("PADDING", "long enough to outweigh a contents answer " * 40)


class TestEveryListedHeadingCanBeAskedFor:
    @pytest.fixture
    def awkward(self, monkeypatch: pytest.MonkeyPatch):
        def forget():
            scenet_mcp._headings.cache_clear()
            scenet_mcp._named_headings.cache_clear()

        forget()

        def awkward_part(_name: str) -> str:
            return AWKWARD

        monkeypatch.setattr(scenet_mcp, "part", awkward_part)
        monkeypatch.setattr(scenet_mcp, "SECTION_CHARACTERS", len(AWKWARD) - 1)
        yield
        forget()

    @pytest.mark.usefixtures("awkward")
    def test_each_name_answers_with_its_own_text(self):
        answer = get_spec(section="language")
        names = _listed(answer)
        assert len(set(names)) == len(names) == 7
        assert names[:3] == ["Twice", "Twice (3)", "Twice (2)"]
        leaves: list[str] = []
        assert _words(_read("language", answer, leaves)) == _words(AWKWARD)

    @pytest.mark.usefixtures("awkward")
    def test_a_search_names_a_heading_as_it_is_asked_for(self):
        assert "## Twice (3)\n> second" in get_spec(section="language", search="second")

    @pytest.mark.usefixtures("awkward")
    def test_a_name_listed_is_matched_without_its_marks_or_case(self):
        assert "third" in get_spec(section="language", heading='a > "B": C (1,000 CHARACTERS) — d')


class TestSpecSearch:
    def test_each_match_names_its_part_and_heading(self):
        text = texts(call("get_spec", {"search": "extreme_close_up"}))[0]
        assert "extreme_close_up" in text
        assert "shot-types" in text
        assert "## Table" in text

    def test_it_ignores_case(self):
        upper = texts(call("get_spec", {"search": "EXTREME_CLOSE_UP"}))[0]
        lower = texts(call("get_spec", {"search": "extreme_close_up"}))[0]
        assert upper.split("\n")[1:] == lower.split("\n")[1:]

    def test_a_section_narrows_it(self):
        text = texts(call("get_spec", {"section": "shot-types", "search": "extreme_close_up"}))[0]
        others = [name for name in SPEC_PARTS if name != "shot-types"]
        assert not any(f"`{name}`" in text for name in others)

    def test_too_many_matches_are_cut_and_it_says_so(self):
        text = texts(call("get_spec", {"search": "the"}))[0]
        assert f"first {SEARCH_MATCHES}" in text
        assert text.count("\n> ") == SEARCH_MATCHES

    def test_no_match_says_so(self):
        result = call("get_spec", {"search": "zzzqqq"})
        assert not result.is_error
        assert "No match" in texts(result)[0]

    def test_it_is_the_same_on_every_call(self):
        assert texts(call("get_spec", {"search": "pose"})) == texts(
            call("get_spec", {"search": "pose"})
        )
