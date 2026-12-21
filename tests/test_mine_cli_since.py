"""`scripts/mine_cli_since.py` reads the command line's options the way the parser makes them.

The release file it writes drifted once because `scenet schema` adds its flags in a loop over a
constant, which the miner did not follow: the seven options dropped from the file on a rewrite.
"""

import argparse
import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

from scenet.cli import build_parser

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("mine_cli_since", ROOT / "scripts/mine_cli_since.py")
assert _spec is not None
assert _spec.loader is not None
miner = importlib.util.module_from_spec(_spec)
sys.modules["mine_cli_since"] = miner
_spec.loader.exec_module(miner)


def _parser_options() -> tuple[set[str], dict[str, set[str]]]:
    """The commands, and each one's options by long form, as the real parser has them."""
    parser = build_parser()
    options: dict[str, set[str]] = {"": set()}
    commands: set[str] = set()
    for action in parser._actions:
        if action.option_strings and not isinstance(action, argparse._HelpAction):
            options[""].add(max(action.option_strings, key=len))
        if isinstance(action, argparse._SubParsersAction):
            for name, sub in action.choices.items():
                commands.add(name)
                options[name] = {
                    max(a.option_strings, key=len)
                    for a in sub._actions
                    if a.option_strings and not isinstance(a, argparse._HelpAction)
                }
    return commands, options


class TestTheMinerSeesEveryOption:
    def test_it_finds_what_the_parser_has(self):
        commands, options = miner.interface((ROOT / miner.CLI).read_text(encoding="utf-8"))
        expected_commands, expected = _parser_options()
        assert commands == expected_commands
        assert {k: v for k, v in options.items() if v} == {k: v for k, v in expected.items() if v}

    def test_flags_added_in_a_loop_over_a_constant_are_found(self):
        source = (
            "KINDS = (('--a', 'x'), ('--b', 'y'))\n"
            "parser = make()\n"
            "sub = parser.add_subparsers().add_parser('cmd')\n"
            "group = sub.add_mutually_exclusive_group()\n"
            "for flag, said in KINDS:\n"
            "    group.add_argument(flag, action='store_true', help=said)\n"
        )
        _, options = miner.interface(source)
        assert options == {"cmd": {"--a", "--b"}}


@pytest.mark.skipif(
    not subprocess.run(
        ["git", "tag", "--list", "v0.1.0"],  # noqa: S607
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip(),
    reason="the release tags are not fetched (a shallow CI checkout)",
)
def test_the_release_file_is_current():
    """Needs the tags: a checkout without them skips, and the maintainer's machine runs it."""
    assert miner.mine() == miner.SINCE.read_text(encoding="utf-8")
