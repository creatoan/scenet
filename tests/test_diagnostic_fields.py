"""A finding can carry the values that would have been taken, and the nearest (#368).

Nothing sets them yet, so nothing a user sees moves: they are carried, and said in SARIF
and over MCP, only when set.
"""

import ast
import dataclasses
import json
from pathlib import Path

from scenet.diagnostics import Diagnostic, to_sarif
from scenet.findings import MAX_ALLOWED
from scenet.frontends.positions import Position, Region
from scenet.mcp import _finding  # pyright: ignore[reportPrivateUsage]
from tests.under_mutmut import reads_the_source

SOURCE = Path(__file__).resolve().parents[1] / "src" / "scenet"
REGION = Region(start=Position(line=2, column=3), end=Position(line=2, column=8))


def _plain() -> Diagnostic:
    return Diagnostic(
        rule="unknown-key", message="no 'cmaera'", path=("panels", "a", "cmaera"), region=REGION
    )


def _told() -> Diagnostic:
    return dataclasses.replace(_plain(), allowed=("camera", "cast"), suggestion="camera")


class TestWhatAFindingCarries:
    def test_both_are_unset_by_default(self):
        assert (_plain().allowed, _plain().suggestion) == (None, None)

    def test_neither_is_part_of_what_a_finding_is_equal_by(self):
        assert _told() == _plain()

    def test_neither_is_part_of_its_fingerprint(self):
        assert _told().fingerprint() == _plain().fingerprint()

    def test_an_empty_set_is_kept_as_one_that_takes_no_keys(self):
        assert dataclasses.replace(_plain(), allowed=()).allowed == ()

    def test_a_set_of_a_hundred_is_kept_and_a_longer_one_is_not_said(self):
        names = tuple(f"key{index}" for index in range(MAX_ALLOWED + 1))
        assert dataclasses.replace(_plain(), allowed=names[:MAX_ALLOWED]).allowed == names[:-1]
        assert dataclasses.replace(_plain(), allowed=names).allowed is None

    def test_replacing_a_field_keeps_them(self):
        moved = dataclasses.replace(_told(), path=("a", "cmaera"), source=Path("x.yaml"))
        assert (moved.allowed, moved.suggestion) == (("camera", "cast"), "camera")


class TestSarif:
    def test_a_result_without_them_has_no_properties(self):
        result = to_sarif([_plain()])["runs"][0]["results"][0]
        assert "properties" not in result

    def test_a_result_is_as_it_was_for_a_finding_without_them(self):
        assert (
            to_sarif([_told()])["runs"][0]["results"][0]
            != to_sarif([_plain()])["runs"][0]["results"][0]
        )
        plain = to_sarif([_plain()])
        assert json.dumps(plain, sort_keys=True) == json.dumps(
            to_sarif([dataclasses.replace(_told(), allowed=None, suggestion=None)]),
            sort_keys=True,
        )

    def test_both_are_said_when_set(self):
        result = to_sarif([_told()])["runs"][0]["results"][0]
        assert result["properties"] == {"allowed": ["camera", "cast"], "suggestion": "camera"}

    def test_an_empty_set_is_said(self):
        found = dataclasses.replace(_plain(), allowed=())
        assert to_sarif([found])["runs"][0]["results"][0]["properties"] == {"allowed": []}

    def test_the_fingerprint_is_the_same_with_them(self):
        both = [to_sarif([item])["runs"][0]["results"][0] for item in (_plain(), _told())]
        assert both[0]["partialFingerprints"] == both[1]["partialFingerprints"]


class TestMcp:
    def test_a_finding_without_them_says_none(self):
        said = _finding(_plain())
        assert (said.allowed, said.suggestion) == (None, None)

    def test_both_are_said_when_set(self):
        said = _finding(_told())
        assert (said.allowed, said.suggestion) == (["camera", "cast"], "camera")


@reads_the_source
def test_no_finding_is_rebuilt_field_by_field():
    """A finding copied by naming its fields drops the ones added since: use `replace`."""
    copies: list[str] = []
    for path in sorted(SOURCE.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "Diagnostic"
            ):
                continue
            for keyword in node.keywords:
                value = keyword.value
                if (
                    keyword.arg == "rule"
                    and isinstance(value, ast.Attribute)
                    and value.attr == "rule"
                    and isinstance(value.value, ast.Name)
                    and value.value.id in {"item", "finding", "found", "shared"}
                ):
                    copies.append(f"{path.name}:{node.lineno}")
    assert copies == []
