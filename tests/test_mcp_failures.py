"""MCP failures as data, a schema for render, and no silently ignored argument (#445).

`validate` returned findings a model could act on, and `render` and `compile` the same
findings as prose; a misspelt argument was dropped without a word; and a fix written for the
command line sent a model to run a command it does not have. Here every refusal is the same
`findings` structure, every argument is honoured or named as refused, `render` says what it
returned in a schema, and "clean" means the same in `validate` as in `render`.
"""

import json
import re
from pathlib import Path
from typing import Any

import anyio
import pytest
from mcp import Client
from mcp.types import CallToolResult, EmbeddedResource, TextContent, TextResourceContents

from scenet.diagnostics import COMPILE_NOTES, RULES, diagnose
from scenet.mcp import INSTRUCTIONS, Mode, build_server, fix_for
from tests.images import tiny_png

ROOT = Path(__file__).resolve().parent.parent
CORPUS = ROOT / "tests" / "rule_corpus"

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

UNKNOWN_ACTOR = """\
panel: {size: [420, 560]}
cast:
  alice: {reference: alice}
script:
  - say: {by: bpb, text: Hello}
"""

#: Passes every cheap check, and fails only once the solver runs.
UNPLACEABLE = (
    "camera: {shot: extreme_close_up}\npanel: {size: [300, 300]}\n"
    "cast: {alice: {reference: alice}}\n"
    'script: [{say: {by: alice, text: "There is no room anywhere in this panel for a line '
    'this long."}}]\n'
)

#: Valid, and the compiler steps the camera back so the two fit.
CROWDED = (
    "{panel: {size: [600.0, 400.0]}, camera: {shot: close_up},"
    " cast: {a: {reference: alice}, b: {reference: bob}}, staging: [a left_of b]}"
)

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


def call(
    tool: str,
    arguments: dict[str, Any] | None = None,
    **server: Any,
) -> CallToolResult:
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


def svgs(result: CallToolResult) -> list[TextResourceContents]:
    found = []
    for block in result.content:
        if isinstance(block, EmbeddedResource):
            assert isinstance(block.resource, TextResourceContents)
            found.append(block.resource)
    return found


def findings(result: CallToolResult) -> list[dict[str, Any]]:
    assert result.is_error, texts(result)
    assert result.structured_content is not None
    return result.structured_content["findings"]


class TestFailuresAsData:
    """1. A failed `render` or `compile` returns the findings `validate` returns."""

    @pytest.mark.parametrize("tool", ["render", "compile"])
    def test_a_document_that_does_not_compile(self, tool: str):
        (finding,) = findings(call(tool, {"source": UNKNOWN_ACTOR}))
        validated = call("validate", {"source": UNKNOWN_ACTOR, "deep": True})
        assert validated.structured_content is not None
        assert [finding] == validated.structured_content["findings"]
        assert finding["rule"] == "scenet/unknown-actor"
        assert (finding["line"], finding["column"]) == (5, 15)

    @pytest.mark.parametrize("tool", ["render", "compile"])
    def test_a_solver_failure(self, tool: str):
        (finding,) = findings(call(tool, {"source": UNPLACEABLE}))
        assert finding["rule"] == "scenet/balloon-placement"

    def test_the_text_is_the_same_findings_for_a_host_that_shows_only_text(self):
        result = call("render", {"source": UNKNOWN_ACTOR})
        (text,) = texts(result)
        assert json.loads(text) == result.structured_content

    def test_a_finding_has_the_shape_of_372(self):
        (finding,) = findings(call("render", {"source": UNKNOWN_ACTOR}))
        assert {"panel", "allowed", "suggestion", "argument"} <= set(finding)

    def test_a_finding_in_a_panel_of_a_scene_names_it(self):
        broken = SCENE.replace("by: alice", "by: bpb")
        # `second` is drawn over `first`, and says what it says: one fault, where it is written.
        (finding,) = findings(call("render", {"source": broken}))
        assert finding["panel"] == "first"

    def test_a_server_bounded_in_time_returns_them_too(self):
        result = call("compile", {"source": UNKNOWN_ACTOR}, timeout=60)
        (finding,) = findings(result)
        assert finding["rule"] == "scenet/unknown-actor"

    @pytest.mark.parametrize("tool", ["validate", "compile"])
    def test_a_fault_in_a_contract_on_disk_says_no_key_of_it(self, tmp_path: Path, tool: str):
        (tmp_path / "p.png").write_bytes(tiny_png(30, 20))
        (tmp_path / "p.art.yaml").write_text("size: [30, 20]\nSECRETX: 1\n", encoding="utf-8")
        source = "cast: {ANA: {figure: ana}}\nsetting: {image: p.png}\n"
        result = call(tool, {"source": source, "folder": "."}, root=tmp_path)
        said = f"{texts(result)} {json.dumps(result.structured_content)}"
        assert "p.art.yaml" in said
        assert "SECRETX" not in said

    def test_a_build_in_the_way_is_one(self, tmp_path: Path):
        (tmp_path / "umbrella.svg").write_text("another\n", encoding="utf-8")
        result = call("build", {"source": VALID, "name": "umbrella"}, output=tmp_path)
        (finding,) = findings(result)
        assert finding["rule"] == "scenet/output-exists"
        assert "umbrella.svg" in finding["message"]
        assert "`name`" in finding["fix"]

    def test_folder_without_a_root_is_one(self):
        (finding,) = findings(call("validate", {"source": VALID, "folder": "art"}))
        assert finding["rule"] == "scenet/unknown-argument"
        assert finding["argument"] == "folder"
        assert "`files`" in finding["fix"]
        assert "--root" in finding["message"]


class TestRenderSchema:
    """2. `render` declares what it returns, and returns it as structured content."""

    @pytest.fixture(scope="class")
    def schema(self) -> dict[str, Any]:
        async def go() -> Any:
            async with Client(build_server()) as client:
                return await client.list_tools()

        (render,) = [tool for tool in anyio.run(go).tools if tool.name == "render"]
        assert render.output_schema is not None
        return render.output_schema

    def test_it_declares_panels_pages_exports_and_notes(self, schema: dict[str, Any]):
        assert set(schema["properties"]) == {"panels", "pages", "exports", "notes"}

    def test_each_panel_says_its_uri_size_and_what_a_screen_reader_reads(self):
        result = call("render", {"source": VALID})
        assert result.structured_content is not None
        (panel,) = result.structured_content["panels"]
        (svg,) = svgs(result)
        assert panel["name"] == "panel"
        assert panel["uri"] == svg.uri == "scenet://panels/panel.svg"
        assert panel["size"] == len(svg.text.encode("utf-8"))
        title = re.search(r"<title>(.*?)</title>", svg.text)
        assert title is not None
        assert panel["description"] == title.group(1).replace("&quot;", '"')

    def test_a_page_says_which_panels_it_holds(self):
        paged = SCENE + "pages: [{tiers: [{panels: [first, second]}]}]\n"
        result = call("render", {"source": paged})
        assert result.structured_content is not None
        (page,) = result.structured_content["pages"]
        assert page["number"] == 1
        assert page["uri"] == "scenet://pages/1.svg"
        assert page["panels"] == ["first", "second"]

    def test_notes_name_their_rule_and_panel(self):
        result = call("render", {"source": CROWDED})
        assert result.structured_content is not None
        notes = result.structured_content["notes"]
        (retreated,) = [note for note in notes if note["rule"] == "scenet/camera-retreated"]
        assert retreated["level"] == "note"
        assert retreated["panel"] == "panel"

    def test_each_export_is_listed(self):
        result = call("render", {"source": VALID, "conditioning": True})
        assert result.structured_content is not None
        exports = result.structured_content["exports"]
        assert [item["uri"] for item in exports] == [svg.uri for svg in svgs(result)][1:]
        assert {item["panel"] for item in exports} == {"panel"}


class TestNoArgumentIgnored:
    """3. An argument a tool does not take is refused, by name."""

    def test_a_misspelt_argument(self):
        (finding,) = findings(call("validate", {"source": VALID, "sytnax": "script"}))
        assert finding["rule"] == "scenet/unknown-argument"
        assert finding["argument"] == "sytnax"
        assert finding["suggestion"] == "syntax"
        assert "syntax" in finding["allowed"]
        assert "sytnax" in finding["message"]
        assert "pydantic" not in json.dumps(finding)

    def test_every_one_is_named(self):
        result = call("get_spec", {"sction": "language", "hedaing": "x"})
        assert sorted(item["argument"] for item in findings(result)) == ["hedaing", "sction"]

    def test_a_value_out_of_its_set_names_the_values_there_are(self):
        (finding,) = findings(call("validate", {"source": VALID, "syntax": "xml"}))
        assert finding["rule"] == "scenet/bad-argument"
        assert finding["argument"] == "syntax"
        assert finding["allowed"] == ["yaml", "json", "script"]

    def test_a_value_of_the_wrong_type(self):
        (finding,) = findings(call("validate", {"source": VALID, "deep": "very"}))
        assert finding["rule"] == "scenet/bad-argument"
        assert finding["argument"] == "deep"

    def test_a_missing_argument(self):
        (finding,) = findings(call("validate", {}))
        assert finding["argument"] == "source"

    def test_every_input_schema_is_closed(self, tmp_path: Path):
        async def go() -> Any:
            async with Client(build_server(root=tmp_path, output=tmp_path)) as client:
                return await client.list_tools()

        for tool in anyio.run(go).tools:
            assert tool.input_schema.get("additionalProperties") is False, tool.name


class TestCleanMeansTheSame:
    """4. `validate` with `deep` reports the compiler's notes, as `render` does."""

    def test_deep_reports_the_notes(self):
        result = call("validate", {"source": CROWDED, "deep": True})
        assert result.structured_content is not None
        rules = [item["rule"] for item in result.structured_content["findings"]]
        assert "scenet/camera-retreated" in rules
        assert result.structured_content["valid"] is True

    def test_the_cheap_check_does_not_compile(self):
        result = call("validate", {"source": CROWDED})
        assert result.structured_content == {"valid": True, "findings": []}

    def test_the_instructions_say_so(self):
        assert "deep: true" in INSTRUCTIONS

    @pytest.mark.parametrize(
        "path",
        sorted(path for path in CORPUS.iterdir() if path.is_file()),
        ids=lambda path: path.name,
    )
    def test_validate_deep_and_render_say_the_same_of_any_document(self, path: Path):
        """The agreement property (#383), over a document that gives each rule."""
        arguments = {
            "source": path.read_text(encoding="utf-8"),
            "syntax": "script" if path.suffix == ".script" else "yaml",
        }

        async def go() -> tuple[CallToolResult, CallToolResult]:
            async with Client(build_server()) as client:
                return (
                    await client.call_tool("validate", {**arguments, "deep": True}),
                    await client.call_tool("render", arguments),
                )

        validated, rendered = anyio.run(go)
        assert validated.structured_content is not None
        assert rendered.structured_content is not None
        said = validated.structured_content["findings"]
        if rendered.is_error:
            assert rendered.structured_content["findings"] == said
            assert validated.structured_content["valid"] is False
        else:
            assert rendered.structured_content["notes"] == said
            assert validated.structured_content["valid"] is True

    def test_validate_deep_says_what_check_deep_says_beside_a_cheap_fault(self):
        """A panel that is fine on its own is compiled even when the document is not (#383).

        `scenet check --deep` compiles each panel that passes its own checks, so a fault in
        `pages:` does not hide a balloon that cannot be placed. `validate` with `deep` once
        stopped at the cheap fault and said one finding where the command line said two.
        """
        source = (
            "panels:\n"
            "  a:\n"
            "    camera: {shot: extreme_close_up}\n"
            "    panel: {size: [300, 300]}\n"
            "    cast: {alice: {reference: alice}}\n"
            '    script: [{say: {by: alice, text: "There is no room anywhere in this panel'
            ' for a line this long."}}]\n'
            "pages: [{}]\n"
        )
        checked = diagnose(source, syntax="yaml", deep=True)

        async def go() -> tuple[CallToolResult, CallToolResult]:
            async with Client(build_server()) as client:
                return (
                    await client.call_tool(
                        "validate", {"source": source, "syntax": "yaml", "deep": True}
                    ),
                    await client.call_tool("render", {"source": source, "syntax": "yaml"}),
                )

        validated, rendered = anyio.run(go)
        assert validated.structured_content is not None
        assert rendered.structured_content is not None
        said = validated.structured_content["findings"]
        assert [item["rule"] for item in said] == [f"scenet/{item.rule}" for item in checked]
        assert {"balloon-placement", "missing-field"} <= {item.rule for item in checked}
        assert rendered.structured_content["findings"] == said


#: A command the server's client cannot run: `scenet build`, `--debug`.
COMMAND = re.compile(r"`?\bscenet [a-z]|(?<![\w-])--[a-z]")
#: A pronoun that gives an actor a sex the document never stated.
PRONOUN = re.compile(r"\b(he|she|him|her|his|hers|himself|herself)\b", re.IGNORECASE)


class TestFixesForThisTransport:
    """5. No fix over MCP names a command, a folder a text document has not, or a sex."""

    @pytest.mark.parametrize("rule", sorted(RULES))
    @pytest.mark.parametrize("mode", ["text", "files", "root"])
    def test_every_rule(self, rule: str, mode: Mode):
        fix = fix_for(rule, mode)
        assert fix
        assert not COMMAND.search(fix), fix
        assert not PRONOUN.search(fix), fix
        if mode != "root":
            assert "folder" not in fix, fix

    @pytest.mark.parametrize("rule", sorted(COMPILE_NOTES))
    def test_every_compile_note(self, rule: str):
        fix = fix_for(rule, "text")
        assert not COMMAND.search(fix), fix
        assert not PRONOUN.search(fix), fix
        assert "folder" not in fix, fix

    def test_the_rule_corpus_over_mcp(self):
        for path in sorted(CORPUS.iterdir()):
            if not path.is_file():
                continue
            result = call(
                "validate",
                {
                    "source": path.read_text(encoding="utf-8"),
                    "syntax": "script" if path.suffix == ".script" else "yaml",
                    "deep": True,
                },
            )
            assert result.structured_content is not None
            for finding in result.structured_content["findings"]:
                assert not COMMAND.search(finding["fix"]), (path.name, finding["fix"])
                assert not PRONOUN.search(finding["fix"]), (path.name, finding["fix"])
                assert "folder" not in finding["fix"], (path.name, finding["fix"])
