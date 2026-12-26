"""A refusal Scenet wrote keeps its words, whichever kind of error carries it (#368, #462).

`errors_of` says in the language's words what pydantic found, and must leave alone what a
validator of Scenet said. It tells the two apart by the error's kind, so a custom kind that is
not named in `OUR_OWN_KINDS` would come out as "does not take this value", with nothing failing.
"""

import ast
from pathlib import Path
from typing import Any, get_args

import pytest
from pydantic_core import PydanticCustomError
from pydantic_core.core_schema import ErrorType

from scenet.assets.contract import PuppetFileError, load_puppet_file
from scenet.frontends.common import _NEEDS_THE_PANEL, OUR_OWN_KINDS, _in_our_words
from tests.puppets import KID, KID_PATH
from tests.under_mutmut import reads_the_source

SRC = Path(__file__).resolve().parents[1] / "src" / "scenet"
HEAD = "  - {at: head, radius: 50}\n"
PYDANTICS = frozenset(get_args(ErrorType))


def _custom_kinds() -> dict[str, str]:
    """Every kind of error the package makes, and the module that makes it.

    A kind that is not written out where it is made cannot be read here, so it is a failure.
    """
    found: dict[str, str] = {}
    for path in sorted(SRC.rglob("*.py")):
        module = path.relative_to(SRC).as_posix()
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue
            kinds = [word.value for word in node.keywords if word.arg == "custom_error_type"]
            if isinstance(node.func, ast.Name) and node.func.id == PydanticCustomError.__name__:
                kinds.append(node.args[0])
            for kind in kinds:
                assert isinstance(kind, ast.Constant), f"{module}:{kind.lineno}: write the kind"
                found[str(kind.value)] = module
    return found


@reads_the_source
def test_every_kind_the_package_makes_is_one_of_ours_or_pydantics():
    """One of pydantic's own, as the MCP server's `literal_error` is, is worded as pydantic's."""
    made = _custom_kinds()
    assert {"part_kind", "puppet_value", "literal_error"} <= set(made)
    assert set(made) - PYDANTICS - OUR_OWN_KINDS == set()


@reads_the_source
def test_the_set_names_no_kind_nothing_makes():
    assert set(_custom_kinds()) >= OUR_OWN_KINDS - PYDANTICS


@pytest.mark.parametrize("kind", sorted(OUR_OWN_KINDS))
@pytest.mark.parametrize("authored", [True, False])
def test_a_refusal_of_ours_is_kept_as_it_is(kind: str, authored: bool):
    error: Any = {"type": kind, "loc": ("parts", 0), "msg": "as Scenet says it", "input": 3}
    assert _in_our_words([error], authored=authored) == [error]


def test_a_rule_of_ours_may_need_the_rest_of_the_panel():
    """What a validator says may be over several keys, whatever kind of error it says it with."""
    assert OUR_OWN_KINDS | {"missing"} == _NEEDS_THE_PANEL


@pytest.mark.parametrize(
    ("part", "said"),
    [
        (
            "{at: head, radius: 9, points: [[0, 0], [9, 0], [0, 9]]}",
            "a part is a bone, with `from`, `to` and `width`; a blob, with `at` and `radius`; or "
            "a shape, with `at` and `points`; this one is not exactly one of the three",
        ),
        (
            "{at: head, radius: 9, fill: ink, hue: red}",
            "`fill: ink` takes no hue; the fills that do are figure, light, mid and dark",
        ),
    ],
    ids=["part-kind", "puppet-value"],
)
class TestInAPuppetFile:
    def _text(self, part: str) -> str:
        assert HEAD in KID
        return KID.replace(HEAD, f"{HEAD}  - {part}\n")

    def test_the_author_reads_scenets_words(self, part: str, said: str):
        with pytest.raises(PuppetFileError) as caught:
            load_puppet_file(KID_PATH, {KID_PATH: self._text(part).encode()}, loc=("cast",))
        assert str(caught.value).endswith(f": {said}")

    def test_a_file_read_from_disk_is_still_not_quoted(self, part: str, said: str, tmp_path: Path):
        """Whose words they are decides what is said of a file sent, never of one on disk."""
        (tmp_path / "x.puppet.yaml").write_text(self._text(part), encoding="utf-8")
        with pytest.raises(PuppetFileError) as caught:
            load_puppet_file("x.puppet.yaml", tmp_path, loc=("cast",))
        assert said not in str(caught.value)
        assert str(caught.value).endswith(": a value it does not allow here")
