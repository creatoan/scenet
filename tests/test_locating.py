"""How far down a path `locate` walks before it stops, at the edges of the document (#345).

A finding's path is pydantic's, and may name a field of a value that is not the shape the
schema expected, or an index a list does not have. `locate` then stops at the deepest node it
reached. Each test kills a mutant the mutation run left alive in `positions.py`.
"""

import json
from typing import Any

import pytest
import yaml

import scenet
from scenet.cli import main
from scenet.frontends.positions import Position, Region, locate, whole_line


def test_an_index_into_text_stops_at_the_text():
    """A scalar has no items, whatever the index: the region is the scalar's."""
    assert locate("a: hello\n", ("a", 0)) == Region(Position(1, 4), Position(1, 9))


def test_an_index_one_past_the_end_stops_at_the_list():
    assert locate("a: [x, y]\n", ("a", 2)) == Region(Position(1, 4), Position(1, 10))


def test_the_last_index_is_reached():
    assert locate("a: [x, y]\n", ("a", 1)) == Region(Position(1, 8), Position(1, 9))


def test_a_line_one_past_the_end_is_the_empty_line_there():
    """A finding on the line after the last one, which a file ending in a newline has."""
    assert whole_line(["PANEL 1"], 2) == Region(Position(2, 1), Position(2, 1))


#: Every line end YAML has.
LINE_ENDS = {
    "lf": "\n",
    "cr": "\r",
    "crlf": "\r\n",
    "nel": "\x85",
    "line-separator": "\u2028",
    "paragraph-separator": "\u2029",
}


class TestAFileWithNoFinalLineEnd:
    """PyYAML marks the end of a block that ends the text on a line the file does not have."""

    @pytest.mark.parametrize("line_end", LINE_ENDS.values(), ids=LINE_ENDS)
    @pytest.mark.parametrize(
        ("text", "path", "start", "end"),
        [
            ("-", (), (1, 1), (1, 2)),
            ("- ", (), (1, 1), (1, 3)),
            ("script:\n- sya: {by: a}", ("script", 0), (2, 3), (2, 15)),
            ("cast:\n- reference: bob", ("cast",), (1, 1), (2, 17)),
            # Columns count code points, so a character outside the BMP is one.
            ("a:\n- \U0001f600", ("a",), (1, 1), (2, 4)),
            ("a: 1\n# a comment", (), (1, 1), (2, 12)),
        ],
        ids=["dash", "dash-space", "verb", "item", "emoji", "comment"],
    )
    def test_a_block_ends_where_the_document_does(
        self,
        text: str,
        path: tuple[str | int, ...],
        start: tuple[int, int],
        end: tuple[int, int],
        line_end: str,
    ):
        written = text.replace("\n", line_end)
        assert locate(written, path) == Region(Position(*start), Position(*end))

    @pytest.mark.parametrize("line_end", LINE_ENDS.values(), ids=LINE_ENDS)
    def test_a_final_line_end_leaves_the_region_as_marked(self, line_end: str):
        """The empty line after it is one the file has."""
        written = f"a:{line_end}- b{line_end}"
        assert locate(written, ("a",)) == Region(Position(1, 1), Position(3, 1))

    @pytest.mark.parametrize("text", ["", "\n", "# nothing"], ids=["empty", "line-end", "comment"])
    def test_an_empty_document_has_nowhere(self, text: str):
        assert locate(text, ("a",)) is None

    def test_check_names_no_line_past_the_last(self, tmp_path, capsys):
        for text in ("-", "script:\n- sya: {by: a}", "cast:\n- reference: bob"):
            path = tmp_path / "a.panel.yaml"
            path.write_text(text, encoding="utf-8")
            assert main(["check", "--format", "sarif", str(path)]) == 1
            (run,) = json.loads(capsys.readouterr().out)["runs"]
            assert run["results"]
            for result in run["results"]:
                region = result["locations"][0]["physicalLocation"]["region"]
                assert region["endLine"] <= text.count("\n") + 1


class TestAnEscapeLibyamlRefuses:
    """libyaml refuses an escape for half a surrogate pair, which PyYAML's own reader takes:
    every place in the document that held one was lost, the other faults' with it (#348)."""

    def test_every_fault_is_placed(self):
        document = 'cast: {a: {reference: alice}}\ndescription: "x \\ud800"\nwrong: 1\n'
        assert [(found.path, found.region) for found in scenet.check(document)] == [
            (("description",), Region(Position(2, 14), Position(2, 24))),
            (("wrong",), Region(Position(3, 1), Position(3, 6))),
        ]

    @pytest.fixture
    def loaders(self, monkeypatch: pytest.MonkeyPatch) -> list[object]:
        """The loaders `positions` composes with, in turn."""
        used: list[object] = []
        compose = yaml.compose

        def spy(stream: str, **how: Any) -> object:
            used.append(how["Loader"])
            return compose(stream, **how)

        monkeypatch.setattr(yaml, "compose", spy)
        return used

    def test_it_is_read_again_by_pyyamls_own_loader(self, loaders: list[object]):
        assert locate('read_again: "\\ud800"\n', ("read_again",)) is not None
        assert loaders == [getattr(yaml, "CSafeLoader", yaml.SafeLoader), yaml.SafeLoader]

    def test_no_other_refusal_is(self, loaders: list[object]):
        assert locate("once: [\n", ("once",)) is None
        assert loaders == [getattr(yaml, "CSafeLoader", yaml.SafeLoader)]

    @pytest.mark.parametrize(
        "rest",
        [
            'b: "\\U00110000"\n',
            # Past what Python 3.12's `chr` takes as a number: an `OverflowError` there.
            'b: "\\UFFFFFFFF"\n',
            "b: " + "[" * 100_000 + "]" * 100_000 + "\n",
        ],
        ids=["past-the-last-character", "past-a-c-int", "nested-past-the-stack"],
    )
    def test_what_the_second_reader_cannot_compose_either_has_no_places(self, rest: str):
        assert locate('a: "\\ud800"\n' + rest, ("a",)) is None
