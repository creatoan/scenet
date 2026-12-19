"""The small standard files a visitor looks for: CODEOWNERS and a pre-commit configuration (#400).

Neither is a gate. CODEOWNERS documents who owns the tree and feeds OpenSSF Scorecard; the
pre-commit configuration is for a contributor who wants the formatter and the linter to run
before a commit, and is held to what CI runs, so that the two cannot drift apart.
"""

import re
import tomllib
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
CODEOWNERS = ROOT / ".github" / "CODEOWNERS"
PRE_COMMIT = ROOT / ".pre-commit-config.yaml"
CI = ROOT / ".github" / "workflows" / "ci.yml"
CONTRIBUTING = ROOT / "CONTRIBUTING.md"


def _rules() -> list[tuple[str, list[str]]]:
    """Each rule of CODEOWNERS: its pattern, and the owners it names."""
    rules: list[tuple[str, list[str]]] = []
    for line in CODEOWNERS.read_text(encoding="utf-8").splitlines():
        text = line.split("#", 1)[0].strip()
        if text:
            pattern, *owners = text.split()
            rules.append((pattern, owners))
    return rules


def _repository_owner() -> str:
    """The account the package's own metadata names as the repository's."""
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    match = re.fullmatch(
        r"https://github\.com/([^/]+)/[^/]+", pyproject["project"]["urls"]["Repository"]
    )
    assert match is not None
    return match.group(1)


class TestCodeowners:
    def test_it_is_where_github_reads_it(self):
        assert CODEOWNERS.is_file()
        assert not (ROOT / "CODEOWNERS").exists(), "one file, so that none is shadowed"
        assert not (ROOT / "docs" / "CODEOWNERS").exists(), "one file, so that none is shadowed"

    def test_the_maintainer_owns_everything(self):
        assert _rules()[0] == ("*", [f"@{_repository_owner()}"])

    def test_every_owner_is_the_repository_s_own_account(self):
        owners = {owner for _, names in _rules() for owner in names}
        assert owners == {f"@{_repository_owner()}"}

    def test_it_names_no_email_address(self):
        assert "@" not in re.sub(r"@[\w-]+\b", "", CODEOWNERS.read_text(encoding="utf-8"))

    def test_it_says_what_it_is_for(self):
        assert CODEOWNERS.read_text(encoding="utf-8").lstrip().startswith("#")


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
