"""`done_check.py`: decide from facts whether a pull request is really done.

The parsing and the verdicts are tested on fixtures; nothing here reaches GitHub.
"""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / ".claude" / "skills" / "scenet-done-check" / "done_check.py"


@pytest.fixture(scope="module")
def dc() -> ModuleType:
    """Import the script, which lives outside any package."""
    spec = importlib.util.spec_from_file_location("done_check", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["done_check"] = module
    spec.loader.exec_module(module)
    return module


def diff_of(**files: list[str]) -> str:
    """A unified diff in which each file (name with `__` for `/`) has these +/- lines."""
    out: list[str] = []
    for name, lines in files.items():
        path = name.replace("__", "/").replace("_md", ".md").replace("_py", ".py")
        out += [f"diff --git a/{path} b/{path}", f"--- a/{path}", f"+++ b/{path}", "@@ -1 +1 @@"]
        out += lines
    return "\n".join(out) + "\n"


def facts(dc: ModuleType, **over: object) -> Any:
    """Facts for a tidy, green, open pull request, with what a test changes."""
    base: dict[str, object] = {
        "state": "OPEN",
        "mergeable": "MERGEABLE",
        "is_draft": False,
        "author": "someone",
        "body": "Ran prepush.py; the Windows step was not run (no file code).",
        "files": ["src/scenet/cli.py", "tests/test_cli.py", "CHANGELOG.md"],
        "checks": [dc.Check("Lint", "COMPLETED", "SUCCESS")],
        "diff": diff_of(CHANGELOG_md=["+- One entry."]),
        "behind": 0,
        "branch": "claude/task-1a2b3c",
        "comments": None,
    }
    base.update(over)
    return dc.Facts(**base)


def rows(dc: ModuleType, f: Any, **options: Any) -> dict[str, Any]:
    chosen: dict[str, Any] = {
        "files": ["src/scenet/cli.py"],
        "expect_goldens": 0,
        "no_changelog": False,
    }
    chosen.update(options)
    result = dc.evaluate(f, dc.Options(**chosen))
    return {row.check: row for row in result}


class TestParsing:
    def test_a_check_run_and_a_status_context_are_both_read(self, dc: ModuleType):
        rollup = [
            {"name": "Lint", "status": "COMPLETED", "conclusion": "FAILURE"},
            {"context": "legacy", "state": "PENDING"},
            {"name": "Docs", "status": "IN_PROGRESS", "conclusion": ""},
        ]
        checks = dc.parse_checks(rollup)
        assert [(c.name, c.outcome) for c in checks] == [
            ("Lint", "red"),
            ("legacy", "running"),
            ("Docs", "running"),
        ]

    def test_skipped_and_neutral_are_not_red(self, dc: ModuleType):
        rollup = [
            {"name": "a", "status": "COMPLETED", "conclusion": "SKIPPED"},
            {"name": "b", "status": "COMPLETED", "conclusion": "NEUTRAL"},
            {"name": "c", "status": "COMPLETED", "conclusion": "SUCCESS"},
        ]
        assert {c.outcome for c in dc.parse_checks(rollup)} == {"green"}

    @pytest.mark.parametrize("conclusion", ["FAILURE", "CANCELLED", "TIMED_OUT", "ERROR"])
    def test_every_failing_conclusion_is_red(self, dc: ModuleType, conclusion: str):
        rollup = [{"name": "a", "status": "COMPLETED", "conclusion": conclusion}]
        assert dc.parse_checks(rollup)[0].outcome == "red"

    def test_a_line_that_looks_like_a_header_is_kept_inside_a_hunk(self, dc: ModuleType):
        diff = diff_of(src__a_py=["+++ not a header", "--- nor this", "+--x"])
        assert dc.lines_by_file(diff)["src/a.py"] == ["+++ not a header", "--- nor this", "+--x"]

    def test_a_diff_is_split_by_file_with_signs_kept(self, dc: ModuleType):
        diff = diff_of(src__a_py=["+new", "-old", " same"], CHANGELOG_md=["+- entry"])
        assert dc.lines_by_file(diff) == {
            "src/a.py": ["+new", "-old"],
            "CHANGELOG.md": ["+- entry"],
        }

    def test_glob_matching_is_case_sensitive_everywhere(self, dc: ModuleType):
        assert not dc.matches("Tests/test_a.py", ["tests/*"])

    def test_glob_matching_crosses_folders(self, dc: ModuleType):
        assert dc.matches("src/scenet/solve/deep/x.py", ["src/scenet/solve/**"])
        assert dc.matches("tests/test_a.py", ["tests/*"])
        assert not dc.matches("src/scenet/cli.py", ["src/scenet/solve/**"])


class TestVerdicts:
    def test_a_tidy_pull_request_is_done(self, dc: ModuleType):
        result = rows(dc, facts(dc))
        assert {r.verdict for r in result.values()} <= {"OK"}
        assert dc.verdict(list(result.values())) == "DONE"

    def test_a_red_check_blocks(self, dc: ModuleType):
        f = facts(dc, checks=[dc.Check("Lint", "COMPLETED", "FAILURE")])
        assert rows(dc, f)["checks"].verdict == "BLOCK"
        assert "Lint" in rows(dc, f)["checks"].detail

    def test_a_running_check_waits(self, dc: ModuleType):
        f = facts(dc, checks=[dc.Check("Lint", "IN_PROGRESS", "")])
        result = rows(dc, f)
        assert result["checks"].verdict == "WAIT"
        assert dc.verdict(list(result.values())) == "WAITING"

    def test_a_mergeable_state_still_being_computed_waits(self, dc: ModuleType):
        row = rows(dc, facts(dc, mergeable="UNKNOWN"))["mergeable"]
        assert row.verdict == "WAIT"
        assert dc.verdict([row]) == "WAITING"

    def test_a_conflict_blocks(self, dc: ModuleType):
        assert rows(dc, facts(dc, mergeable="CONFLICTING"))["mergeable"].verdict == "BLOCK"

    def test_behind_main_is_only_flagged(self, dc: ModuleType):
        assert rows(dc, facts(dc, behind=3))["rebased"].verdict == "FLAG"

    def test_a_file_outside_the_declared_ones_blocks(self, dc: ModuleType):
        f = facts(dc, files=["src/scenet/cli.py", "src/scenet/pipeline.py", "CHANGELOG.md"])
        row = rows(dc, f)["declared files"]
        assert row.verdict == "BLOCK"
        assert "src/scenet/pipeline.py" in row.detail

    def test_tests_docs_and_the_changelog_are_always_allowed(self, dc: ModuleType):
        f = facts(dc, files=["tests/a.py", "docs/x/y.md", "CHANGELOG.md"])
        assert rows(dc, f)["declared files"].verdict == "OK"

    def test_no_declared_files_flags_instead_of_guessing(self, dc: ModuleType):
        assert rows(dc, facts(dc), files=None)["declared files"].verdict == "FLAG"

    def test_more_goldens_than_expected_are_flagged(self, dc: ModuleType):
        f = facts(dc, files=["tests/golden/core/a.json", "tests/golden/digests.json"])
        assert rows(dc, f)["goldens"].verdict == "FLAG"
        assert rows(dc, f, expect_goldens=2)["goldens"].verdict == "OK"

    def test_the_changelog_needs_exactly_one_new_entry(self, dc: ModuleType):
        none = facts(dc, diff="")
        two = facts(dc, diff=diff_of(CHANGELOG_md=["+- one", "+- two"]))
        assert rows(dc, none)["changelog"].verdict == "BLOCK"
        assert rows(dc, two)["changelog"].verdict == "BLOCK"
        assert rows(dc, none, no_changelog=True)["changelog"].verdict == "OK"

    def test_a_dependency_bot_needs_no_changelog_line(self, dc: ModuleType):
        assert rows(dc, facts(dc, diff="", author="dependabot[bot]"))["changelog"].verdict == "OK"

    def test_a_body_that_never_mentions_prepush_blocks(self, dc: ModuleType):
        assert rows(dc, facts(dc, body="Fixes it."))["prepush"].verdict == "BLOCK"

    def test_a_replay_by_another_name_counts(self, dc: ModuleType):
        body = "The fast replay passed; the Windows step did not run."
        assert rows(dc, facts(dc, body=body))["prepush"].verdict == "OK"

    def test_prepush_without_its_skipped_steps_named_is_flagged(self, dc: ModuleType):
        assert rows(dc, facts(dc, body="prepush.py passed."))["prepush"].verdict == "FLAG"

    def test_a_risky_area_goes_to_the_reviewer(self, dc: ModuleType):
        f = facts(dc, files=["src/scenet/solve/lines.py", "CHANGELOG.md"])
        row = rows(dc, f, files=["src/scenet/solve/**"])["risky area"]
        assert row.verdict == "FLAG"
        assert "solve/lines.py" in row.detail

    @pytest.mark.parametrize(
        "line",
        [
            "+    fail_under = 90",
            "+@pytest.mark.skip",
            "+x = 1  # type: ignore",
            "+import a  # noqa: F401",
            "+    # pitfall-ok: rule",
            "+    continue-on-error: true",
        ],
    )
    def test_a_line_that_weakens_a_gate_is_flagged(self, dc: ModuleType, line: str):
        diff = diff_of(CHANGELOG_md=["+- entry"], src__scenet__cli_py=[line])
        assert rows(dc, facts(dc, diff=diff))["gate touched"].verdict == "FLAG"

    def test_a_workflow_file_is_a_gate(self, dc: ModuleType):
        f = facts(dc, files=[".github/workflows/ci.yml", "CHANGELOG.md"])
        assert rows(dc, f, files=[".github/**"])["gate touched"].verdict == "FLAG"

    def test_the_agents_own_guard_is_a_gate(self, dc: ModuleType):
        f = facts(dc, files=[".claude/hooks/guard_public_actions.py", "CHANGELOG.md"])
        assert rows(dc, f, files=[".claude/hooks/*"])["gate touched"].verdict == "FLAG"

    def test_documentation_may_mention_a_gate(self, dc: ModuleType):
        diff = diff_of(CHANGELOG_md=["+- entry"], docs__x_md=["+Use `# type: ignore` never."])
        assert rows(dc, facts(dc, diff=diff))["gate touched"].verdict == "OK"

    def test_a_comment_posted_by_the_account_blocks(self, dc: ModuleType):
        f = facts(dc, comments=["https://github.com/o/r/pull/1#issuecomment-1"])
        assert rows(dc, f)["public comments"].verdict == "BLOCK"
        assert rows(dc, facts(dc, comments=[]))["public comments"].verdict == "OK"
        assert "public comments" not in rows(dc, facts(dc, comments=None))

    def test_a_comment_the_maintainer_vouches_for_does_not_block(self, dc: ModuleType):
        url = "https://github.com/o/r/pull/1#issuecomment-1"
        result = rows(dc, facts(dc, comments=[url]), allowed_comments=[url])
        assert result["public comments"].verdict == "OK"

    def test_a_branch_that_is_not_ours_is_an_external_contribution(self, dc: ModuleType):
        row = rows(dc, facts(dc, branch="codex/some-fix"))["origin"]
        assert row.verdict == "FLAG"
        assert "read the diff" in row.detail
        assert rows(dc, facts(dc))["origin"].verdict == "OK"

    def test_a_draft_is_flagged(self, dc: ModuleType):
        assert rows(dc, facts(dc, is_draft=True))["draft"].verdict == "FLAG"

    def test_a_merged_pull_request_is_a_dry_run(self, dc: ModuleType):
        row = rows(dc, facts(dc, state="MERGED", mergeable="UNKNOWN"))["mergeable"]
        assert row.verdict == "OK"

    def test_the_worst_row_decides(self, dc: ModuleType):
        ok, flag, block = (dc.Row(v, "x", "") for v in ("OK", "FLAG", "BLOCK"))
        assert dc.verdict([ok]) == "DONE"
        assert dc.verdict([ok, flag]) == "DONE, needs review or a decision"
        assert dc.verdict([ok, flag, block]) == "NOT DONE"


class TestGitHubFailures:
    def test_a_failing_gh_is_not_a_block(self, dc: ModuleType, monkeypatch: pytest.MonkeyPatch):
        def broken(*args: str) -> str:
            raise dc.GhError(f"gh {' '.join(args)} failed: no network")

        monkeypatch.setattr(dc, "gh", broken)
        assert dc.main(["1"]) == dc.EXIT_GH_FAILED
        assert dc.EXIT_GH_FAILED not in (0, 1)

    def test_pages_of_lines_are_read_as_one_list(self, dc: ModuleType):
        assert dc.nonempty_lines("a\n\nb\n") == ["a", "b"]


def test_the_table_aligns_its_columns(dc: ModuleType):
    table = dc.table([dc.Row("OK", "a", "x"), dc.Row("BLOCK", "longer", "y")])
    assert table.splitlines() == ["OK     a       x", "BLOCK  longer  y"]
