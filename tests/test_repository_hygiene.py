"""The pre-commit configuration (#400): optional, and held to what CI runs.

It is for a contributor who wants the formatter and the linter to run before a commit, and is
not a gate. These tests keep it from drifting from the two commands CI runs, and from
bringing a tool of its own.
"""

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
PRE_COMMIT = ROOT / ".pre-commit-config.yaml"
CI = ROOT / ".github" / "workflows" / "ci.yml"
CONTRIBUTING = ROOT / "CONTRIBUTING.md"


@pytest.fixture(scope="module")
def hooks() -> list[dict[str, Any]]:
    configuration = yaml.safe_load(PRE_COMMIT.read_text(encoding="utf-8"))
    return [hook for repo in configuration["repos"] for hook in repo["hooks"]]


class TestPreCommit:
    def test_every_hook_is_local(self):
        """No hook repository: no tool, and no version of one, beyond what `uv.lock` pins."""
        configuration = yaml.safe_load(PRE_COMMIT.read_text(encoding="utf-8"))
        assert [repo["repo"] for repo in configuration["repos"]] == ["local"]

    def test_every_hook_runs_the_locked_tool_through_uv(self, hooks: list[dict[str, Any]]):
        assert hooks
        for hook in hooks:
            assert hook["language"] == "system"
            assert hook["entry"].startswith("uv run --frozen ruff "), hook["id"]

    def test_the_hooks_run_on_the_whole_tree_as_ci_does(self, hooks: list[dict[str, Any]]):
        for hook in hooks:
            assert hook["pass_filenames"] is False, hook["id"]
            assert hook["entry"].endswith(" ."), hook["id"]

    def test_the_formatter_and_the_linter_are_the_two_ci_runs(self, hooks: list[dict[str, Any]]):
        steps = CI.read_text(encoding="utf-8")
        ci_formats = "uv run ruff format --check ." in steps
        ci_lints = "uv run ruff check --output-format=github ." in steps
        assert ci_formats
        assert ci_lints
        entries = {hook["id"]: hook["entry"] for hook in hooks}
        # What a hook rewrites passes what CI checks: the same subcommand, the same target.
        assert entries["ruff-format"] == "uv run --frozen ruff format ."
        assert entries["ruff-check"] == "uv run --frozen ruff check --fix ."

    def test_it_is_documented_as_optional(self):
        text = CONTRIBUTING.read_text(encoding="utf-8")
        assert ".pre-commit-config.yaml" in text
        assert re.search(r"optional", text, re.IGNORECASE)
