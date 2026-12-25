"""A finding can carry the values that would have been taken, and the nearest (#368).

Nothing sets them yet, so nothing a user sees moves: they are carried, and said in SARIF
and over MCP, only when set.
"""

import ast
import dataclasses
from pathlib import Path

from scenet.diagnostics import Diagnostic, to_sarif
from scenet.findings import MAX_ALLOWED
from scenet.frontends.positions import Position, Region
from scenet.mcp import _finding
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
        assert to_sarif([_plain()])["runs"][0]["results"][0] == {
            "ruleId": "scenet/unknown-key",
            "ruleIndex": 0,
            "level": "error",
            "message": {"text": "no 'cmaera'"},
            "locations": [
                {
                    "physicalLocation": {
                        "artifactLocation": {"uri": "%3Cstring%3E"},
                        "region": {
                            "startLine": 2,
                            "startColumn": 3,
                            "endLine": 2,
                            "endColumn": 8,
                        },
                    },
                    "logicalLocations": [
                        {"name": "a", "fullyQualifiedName": "panels.a", "kind": "object"}
                    ],
                }
            ],
            "partialFingerprints": {"scenetDiagnostic/v2": "9a684af7a3a239441c42ccf1f1b50579"},
        }

    def test_the_same_finding_with_them_adds_only_properties(self):
        plain = to_sarif([_plain()])["runs"][0]["results"][0]
        told = to_sarif([_told()])["runs"][0]["results"][0]
        assert {key: value for key, value in told.items() if key != "properties"} == plain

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


#: What a finding is built from, by naming its fields, and that is not a finding.
NOT_FINDINGS = frozenset({"fault", "note", "exc", "error"})


def _copies(code: str) -> list[int]:
    """The lines of `code` where a finding is built from another, by naming its fields.

    A copy names the same object for its `rule=` and its `message=`, whatever it is called:
    `Diagnostic(rule=x.rule, message=x.message, ...)`. One built from something that is not a
    finding -- a form's `fault`, a script's `note`, an error -- is not one.
    """
    lines: list[int] = []
    for node in ast.walk(ast.parse(code)):
        if not (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "Diagnostic"
        ):
            continue
        read = {
            keyword.arg: (keyword.value.value.id, keyword.value.attr)
            for keyword in node.keywords
            if isinstance(keyword.value, ast.Attribute)
            and isinstance(keyword.value.value, ast.Name)
        }
        rule, message = read.get("rule"), read.get("message")
        if (
            rule
            and message
            and rule == (message[0], "rule")
            and message[1] == "message"
            and rule[0] not in NOT_FINDINGS
        ):
            lines.append(node.lineno)
    return lines


def test_the_guard_finds_a_copy_under_any_name():
    assert _copies("Diagnostic(rule=entry.rule, message=entry.message, path=())") == [1]
    assert _copies("Diagnostic(rule=fault.rule, message=fault.message)") == []
    assert _copies("Diagnostic(rule=a.rule, message=b.message)") == []


@reads_the_source
def test_no_finding_is_rebuilt_field_by_field():
    """A finding copied by naming its fields drops the ones added since: use `replace`."""
    copies = [
        f"{path.name}:{line}"
        for path in sorted(SOURCE.rglob("*.py"))
        for line in _copies(path.read_text(encoding="utf-8"))
    ]
    assert copies == []
