"""`done_check.py`: decide from facts whether a pull request is really done.

The parsing and the verdicts are tested on fixtures; nothing here reaches GitHub.
"""

import importlib.util
import json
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
        path = path.replace("_d/", ".d/").replace("_fixed", ".fixed").replace("_added", ".added")
        path = path.replace("_upgrading", ".upgrading")
        out += [f"diff --git a/{path} b/{path}"]
        # An entry file is, unless a test says otherwise, one the pull request adds.
        if path.startswith("changelog.d/"):
            out += ["new file mode 100644"]
        out += [f"--- a/{path}", f"+++ b/{path}", "@@ -1 +1 @@"]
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

    @staticmethod
    def _run(
        name: str, started: str, conclusion: str, status: str = "COMPLETED"
    ) -> "dict[str, str]":
        done = "0001-01-01T00:00:00Z" if not conclusion else started
        return {
            "name": name,
            "status": status,
            "conclusion": conclusion,
            "startedAt": started,
            "completedAt": done,
        }

    def test_a_cancelled_run_of_an_old_head_is_superseded_by_a_green_one(self, dc: ModuleType):
        rollup = [
            self._run("Lint", "2026-12-06T21:00:00Z", "SUCCESS"),
            self._run("Lint", "2026-12-06T20:00:00Z", "CANCELLED"),
        ]
        assert [(c.name, c.outcome) for c in dc.parse_checks(rollup)] == [("Lint", "green")]

    def test_a_new_failure_supersedes_an_old_success(self, dc: ModuleType):
        rollup = [
            self._run("Lint", "2026-12-06T21:00:00Z", "FAILURE"),
            self._run("Lint", "2026-12-06T20:00:00Z", "SUCCESS"),
        ]
        assert [(c.name, c.outcome) for c in dc.parse_checks(rollup)] == [("Lint", "red")]

    def test_a_new_run_still_going_supersedes_an_old_failure(self, dc: ModuleType):
        rollup = [
            self._run("Lint", "2026-12-06T20:00:00Z", "FAILURE"),
            self._run("Lint", "2026-12-06T21:00:00Z", "", "IN_PROGRESS"),
        ]
        assert [(c.name, c.outcome) for c in dc.parse_checks(rollup)] == [("Lint", "running")]

    def test_distinct_names_are_all_kept(self, dc: ModuleType):
        rollup = [
            self._run("a", "2026-12-06T20:00:00Z", "FAILURE"),
            self._run("b", "2026-12-06T21:00:00Z", "SUCCESS"),
        ]
        assert [(c.name, c.outcome) for c in dc.parse_checks(rollup)] == [
            ("a", "red"),
            ("b", "green"),
        ]

    def test_without_timestamps_the_last_entry_of_a_name_wins(self, dc: ModuleType):
        rollup = [
            {"name": "Lint", "status": "COMPLETED", "conclusion": "FAILURE"},
            {"name": "Lint", "status": "COMPLETED", "conclusion": "SUCCESS"},
            {"context": "legacy", "state": "FAILURE"},
            {"context": "legacy", "state": "SUCCESS"},
        ]
        assert [(c.name, c.outcome) for c in dc.parse_checks(rollup)] == [
            ("Lint", "green"),
            ("legacy", "green"),
        ]

    def test_a_queued_run_with_the_zero_start_time_supersedes_an_old_success(self, dc: ModuleType):
        zero = "0001-01-01T00:00:00Z"
        rollup = [
            self._run("Lint", "2026-12-06T20:00:00Z", "SUCCESS"),
            {
                "name": "Lint",
                "status": "QUEUED",
                "conclusion": "",
                "startedAt": zero,
                "completedAt": zero,
            },
        ]
        assert [(c.name, c.outcome) for c in dc.parse_checks(rollup)] == [("Lint", "running")]

    def test_an_untimed_unfinished_entry_makes_the_name_running(self, dc: ModuleType):
        rollup = [
            {"name": "Lint", "status": "QUEUED", "conclusion": ""},
            self._run("Lint", "2026-12-06T20:00:00Z", "SUCCESS"),
        ]
        assert [(c.name, c.outcome) for c in dc.parse_checks(rollup)] == [("Lint", "running")]

    def test_the_same_job_name_in_two_workflows_is_judged_apart(self, dc: ModuleType):
        red = {**self._run("Report", "2026-12-06T20:00:00Z", "FAILURE"), "workflowName": "A"}
        green = {**self._run("Report", "2026-12-06T21:00:00Z", "SUCCESS"), "workflowName": "B"}
        checks = dc.parse_checks([red, green])
        assert [(c.name, c.outcome) for c in checks] == [("Report", "red"), ("Report", "green")]

    def test_a_status_context_is_ordered_by_its_start_time(self, dc: ModuleType):
        rollup = [
            {"context": "ci", "state": "SUCCESS", "startedAt": "2026-12-06T21:00:00Z"},
            {"context": "ci", "state": "FAILURE", "startedAt": "2026-12-06T20:00:00Z"},
        ]
        assert [(c.name, c.outcome) for c in dc.parse_checks(rollup)] == [("ci", "green")]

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

    def test_no_check_reported_yet_waits(self, dc: ModuleType):
        result = rows(dc, facts(dc, checks=[]))
        assert result["checks"].verdict == "WAIT"
        assert dc.verdict(list(result.values())) == "WAITING"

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

    @pytest.mark.parametrize(
        "line",
        [
            "Declared files: `src/scenet/cli.py`, `src/scenet/pipeline.py`",
            "**Declared files:** src/scenet/cli.py src/scenet/pipeline.py",
            "Declared files: src/scenet/*.py. Tests and docs are always allowed.",
        ],
    )
    def test_the_declared_files_are_read_from_the_body_when_not_given(
        self, dc: ModuleType, line: str
    ):
        files = ["src/scenet/cli.py", "src/scenet/pipeline.py", "CHANGELOG.md"]
        f = facts(dc, files=files, body=f"{line}\nGoldens: 0\n\nRan prepush.py; nothing skipped.")
        row = rows(dc, f, files=None)["declared files"]
        assert row.verdict == "OK"
        assert "body" in row.detail
        outside = facts(dc, files=[*files, "scripts/status.sh"], body=line)
        assert rows(dc, outside, files=None)["declared files"].verdict == "BLOCK"

    def test_given_files_win_over_the_body(self, dc: ModuleType):
        f = facts(
            dc, body="Declared files: src/scenet/pipeline.py", files=["src/scenet/pipeline.py"]
        )
        assert rows(dc, f, files=["src/scenet/cli.py"])["declared files"].verdict == "BLOCK"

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

    def test_a_file_in_changelog_d_is_an_entry(self, dc: ModuleType):
        one = facts(dc, diff=diff_of(changelog_d__x_fixed_md=["+- one", "+  more"]))
        assert rows(dc, one)["changelog"].verdict == "OK"

    @pytest.mark.parametrize(
        "added",
        [
            {"changelog_d__x_fixed_md": ["+- one"], "changelog_d__y_added_md": ["+- two"]},
            {"changelog_d__x_fixed_md": ["+- one"], "CHANGELOG_md": ["+- two"]},
        ],
    )
    def test_one_entry_in_all_whichever_way_it_is_written(
        self, dc: ModuleType, added: dict[str, list[str]]
    ):
        assert rows(dc, facts(dc, diff=diff_of(**added)))["changelog"].verdict == "BLOCK"

    @pytest.mark.parametrize(
        "header",
        [
            [],  # reworded
            ["deleted file mode 100644"],
            ["similarity index 90%", "rename from changelog.d/y.fixed.md", "rename to x"],
        ],
    )
    def test_somebody_elses_pending_entry_is_no_entry_and_is_flagged(
        self, dc: ModuleType, header: list[str]
    ):
        path = "changelog.d/y.fixed.md"
        lines = [f"diff --git a/{path} b/{path}", *header, "@@ -1 +1 @@", "-- old", "+- new"]
        touched = "\n".join(lines) + "\n"
        alone = rows(dc, facts(dc, diff=touched))
        assert alone["changelog"].verdict == "BLOCK"
        assert alone["pending entries"].verdict == "FLAG"
        assert path in alone["pending entries"].detail
        with_own = diff_of(changelog_d__x_fixed_md=["+- one"]) + touched
        assert rows(dc, facts(dc, diff=with_own))["changelog"].verdict == "OK"
        release = rows(dc, facts(dc, diff=touched), no_changelog=True)
        assert release["pending entries"].verdict == "FLAG"

    def test_no_pending_entry_row_when_none_is_touched(self, dc: ModuleType):
        own = diff_of(changelog_d__x_fixed_md=["+- one"])
        assert "pending entries" not in rows(dc, facts(dc, diff=own))

    def test_an_upgrading_note_alone_is_no_entry_however_it_is_written(self, dc: ModuleType):
        note = diff_of(changelog_d__x_upgrading_md=["+- Rename it."])
        assert rows(dc, facts(dc, diff=note))["changelog"].verdict == "BLOCK"

    def test_an_upgrading_note_with_bullets_beside_the_entry_is_fine(self, dc: ModuleType):
        both = diff_of(
            changelog_d__x_fixed_md=["+- one"], changelog_d__x_upgrading_md=["+- a", "+- b"]
        )
        assert rows(dc, facts(dc, diff=both))["changelog"].verdict == "OK"

    def test_the_folders_readme_is_no_entry(self, dc: ModuleType):
        readme = facts(dc, diff=diff_of(changelog_d__README_md=["+- an example"]))
        assert rows(dc, readme)["changelog"].verdict == "BLOCK"

    def test_an_upgrading_note_is_not_counted_as_the_entry(self, dc: ModuleType):
        note = diff_of(changelog_d__x_fixed_md=["+- one"], changelog_d__x_upgrading_md=["+Do."])
        assert rows(dc, facts(dc, diff=note))["changelog"].verdict == "OK"

    def test_an_entry_file_is_always_allowed(self, dc: ModuleType):
        f = facts(dc, files=["src/scenet/cli.py", "changelog.d/x.fixed.md"])
        assert rows(dc, f)["declared files"].verdict == "OK"

    @pytest.mark.parametrize("author", ["app/dependabot", "dependabot[bot]"])
    def test_a_dependency_bot_needs_no_changelog_line(self, dc: ModuleType, author: str):
        assert rows(dc, facts(dc, diff="", author=author))["changelog"].verdict == "OK"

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
            "+    threshold = 0.8",
            "+import a  # noqa",
            "+x = f()  # noqa: E501",
            "+x = f()  # type: ignore[arg-type]",
        ],
    )
    def test_a_line_that_weakens_a_gate_is_flagged(self, dc: ModuleType, line: str):
        diff = diff_of(CHANGELOG_md=["+- entry"], src__scenet__cli_py=[line])
        assert rows(dc, facts(dc, diff=diff))["gate touched"].verdict == "FLAG"

    @pytest.mark.parametrize(
        "line",
        [
            "+x = f()  # type: ignore[arg-type]  # stubs lag",
            "+x = f()  # pyright: ignore[reportPrivateUsage] -- the test reaches in",
            "+done = run(cmd)  # noqa: S603 -- jq from PATH",
            "+def f():  # noqa: PLR0911, PLR0912 -- one reason each",
        ],
    )
    def test_an_ignore_that_names_its_rule_and_gives_a_reason_is_not_a_gate(
        self, dc: ModuleType, line: str
    ):
        diff = diff_of(CHANGELOG_md=["+- entry"], src__scenet__cli_py=[line])
        assert rows(dc, facts(dc, diff=diff))["gate touched"].verdict == "OK"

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


TEMPLATE = ROOT / ".github" / "PULL_REQUEST_TEMPLATE.md"


def template_line() -> str:
    """The pull request template's line of agreement, unticked, as a contributor gets it."""
    text = TEMPLATE.read_text(encoding="utf-8")
    return next(line for line in text.splitlines() if "I agree to them" in line)


def ticked(mark: str = "x") -> str:
    return template_line().replace("- [ ]", f"- [{mark}]", 1)


class TestTheTermsOfAContribution:
    """An outside pull request without the ticked line of agreement cannot pass."""

    def terms(self, dc: ModuleType, body: str, **over: object) -> Any:
        over.setdefault("branch", "fix-a-typo")
        return rows(dc, facts(dc, body=body, **over))["terms"]

    @pytest.mark.parametrize("mark", ["x", "X"])
    def test_a_ticked_box_agrees(self, dc: ModuleType, mark: str):
        assert self.terms(dc, f"What it does.\n\n{ticked(mark)}\n").verdict == "OK"

    def test_a_description_edited_on_github_ends_its_lines_in_crlf(self, dc: ModuleType):
        assert self.terms(dc, f"What it does.\r\n{ticked()}\r\nMore.\r\n").verdict == "OK"

    def test_an_unticked_box_blocks(self, dc: ModuleType):
        row = self.terms(dc, template_line())
        assert row.verdict == "BLOCK"
        assert "not ticked" in row.detail

    def test_a_deleted_line_blocks(self, dc: ModuleType):
        row = self.terms(dc, "- [x] Tests were written before the implementation")
        assert row.verdict == "BLOCK"
        assert "missing" in row.detail

    @pytest.mark.parametrize("hidden", ["<!--\n{}\n-->", "```markdown\n{}\n```", "~~~\n{}\n~~~"])
    def test_a_line_github_does_not_show_as_a_box_is_not_ticked(self, dc: ModuleType, hidden: str):
        assert self.terms(dc, hidden.format(ticked())).verdict == "BLOCK"

    def test_a_link_to_other_terms_is_not_agreement_to_these(self, dc: ModuleType):
        other = ticked().replace("creatoan/scenet", "someone/else")
        assert self.terms(dc, other).verdict == "BLOCK"

    def test_our_own_branch_needs_no_box(self, dc: ModuleType):
        assert self.terms(dc, "", branch="claude/task-1a2b3c").verdict == "OK"

    @pytest.mark.parametrize("author", ["app/dependabot", "dependabot[bot]"])
    def test_dependabot_needs_no_box(self, dc: ModuleType, author: str):
        row = self.terms(dc, "", author=author, branch="dependabot/uv/ruff-1")
        assert row.verdict == "OK"

    def test_dependabot_is_known_by_its_author_not_its_branch(self, dc: ModuleType):
        assert self.terms(dc, "", branch="dependabot/uv/ruff-1").verdict == "BLOCK"

    def test_a_name_that_only_begins_like_dependabot_is_outside(self, dc: ModuleType):
        assert self.terms(dc, "", author="dependabot-fan").verdict == "BLOCK"

    def test_a_fork_is_outside_whatever_its_branch_is_called(self, dc: ModuleType):
        f = facts(dc, body="", branch="claude/x", fork=True)
        result = rows(dc, f)
        assert result["terms"].verdict == "BLOCK"
        assert result["origin"].verdict == "FLAG"
        assert "fork" in result["origin"].detail


class TestThePrepushReplayOfAnOutsideContribution:
    """CI runs the gates anyway: only our own sessions are held to saying what they replayed."""

    @pytest.mark.parametrize("over", [{"branch": "fix-a-typo"}, {"fork": True}])
    def test_saying_nothing_is_flagged_not_blocked(self, dc: ModuleType, over: dict[str, Any]):
        assert rows(dc, facts(dc, body="Fixes it.", **over))["prepush"].verdict == "FLAG"

    def test_our_own_branch_still_blocks(self, dc: ModuleType):
        assert rows(dc, facts(dc, body="Fixes it."))["prepush"].verdict == "BLOCK"

    @pytest.mark.parametrize(("branch", "verdict"), [("fix-a-typo", "FLAG"), ("claude/x", "BLOCK")])
    def test_the_templates_own_comments_do_not_say_it_ran(
        self, dc: ModuleType, branch: str, verdict: str
    ):
        unfilled = TEMPLATE.read_text(encoding="utf-8")
        assert rows(dc, facts(dc, body=unfilled, branch=branch))["prepush"].verdict == verdict

    def test_a_table_pasted_in_a_fence_still_counts(self, dc: ModuleType):
        body = "```\nprepush\nwindows  skipped\n```"
        assert rows(dc, facts(dc, body=body, branch="fix-a-typo"))["prepush"].verdict == "OK"


class TestAgentFilesAreGates:
    @pytest.mark.parametrize(
        "path", [".claude/agents/scenet-reviewer.md", ".claude/hooks/x.py", ".claude/settings.json"]
    )
    def test_the_files_that_carry_the_guard_are_gates(self, dc: ModuleType, path: str):
        f = facts(dc, files=[path, "CHANGELOG.md"])
        assert rows(dc, f, files=[".claude/*"])["gate touched"].verdict == "FLAG"


class TestALargeDiff:
    def test_a_diff_too_large_for_github_is_flagged_not_blocked(self, dc: ModuleType):
        f = facts(dc, diff=None)
        result = rows(dc, f)
        assert result["diff"].verdict == "FLAG"
        assert "by hand" in result["diff"].detail
        assert result["changelog"].verdict == "FLAG"
        assert dc.verdict(list(result.values())) == "DONE, needs review or a decision"


class TestFetching:
    """`fetch` with a stand-in for `gh`: what it asks for, and how it reads the answers."""

    def fake(
        self, dc: ModuleType, monkeypatch: pytest.MonkeyPatch, *, diff: Any = ""
    ) -> list[tuple[str, ...]]:
        calls: list[tuple[str, ...]] = []
        view = {
            "state": "OPEN", "mergeable": "MERGEABLE", "isDraft": False,
            "body": "prepush Closes #12",
            "headRefName": "claude/x", "headRefOid": "abc", "baseRefName": "main",
            "isCrossRepository": False,
            "author": {"login": "someone"}, "statusCheckRollup": [],
            "createdAt": "2026-12-05T09:00:00Z",
        }  # fmt: skip

        def gh(*args: str) -> str:  # noqa: PLR0911 -- a fake answering one call per branch
            calls.append(args)
            if args[:2] == ("pr", "view"):
                return json.dumps(view)
            if args[:2] == ("pr", "diff"):
                if isinstance(diff, Exception):
                    raise diff
                return diff
            if "compare" in args[1]:
                return json.dumps({"behind_by": 2})
            if args[1].endswith("/files"):
                return "a.py\nb.py\n"
            if args[1] == "user":
                return "me\n"
            if "comments" in args[1]:
                return (
                    "me\thttps://x/1\thttps://api/o/r/issues/7\n"
                    "you\thttps://x/2\thttps://api/o/r/issues/7\n"
                    "me\thttps://x/3\thttps://api/o/r/issues/9\n"  # 9 is not the PR's thread
                    "me\thttps://x/4\thttps://api/o/r/issues/12\n"  # 12 is referenced in the body
                )
            return ""

        monkeypatch.setattr(dc, "gh", gh)
        return calls

    def test_files_are_read_from_the_paginated_endpoint(
        self, dc: ModuleType, monkeypatch: pytest.MonkeyPatch
    ):
        calls = self.fake(dc, monkeypatch)
        got = dc.fetch(7, "o/r", None)
        assert got.files == ["a.py", "b.py"]
        files_call = next(c for c in calls if c[1].endswith("/pulls/7/files"))
        assert "--paginate" in files_call
        assert not any(
            "files" in str(c) and c[:2] == ("pr", "view") and "files," in str(c) for c in calls
        )
        assert got.behind == 2

    def test_without_since_comments_are_read_from_the_pull_requests_creation(
        self, dc: ModuleType, monkeypatch: pytest.MonkeyPatch
    ):
        calls = self.fake(dc, monkeypatch)
        got = dc.fetch(7, "o/r", None)
        assert got.comments == ["https://x/1", "https://x/4", "https://x/1", "https://x/4"]
        view = next(c for c in calls if c[:2] == ("pr", "view"))
        assert "createdAt" in view[-1]
        paged = [c for c in calls if "comments" in c[1]]
        assert all("since=2026-12-05T09:00:00Z" in c[1] for c in paged)

    def test_comments_are_read_page_after_page_and_only_mine_kept(
        self, dc: ModuleType, monkeypatch: pytest.MonkeyPatch
    ):
        calls = self.fake(dc, monkeypatch)
        got = dc.fetch(7, "o/r", "2026-12-05T10:00:00+01:00")
        assert got.comments == [
            "https://x/1",
            "https://x/4",
            "https://x/1",
            "https://x/4",
        ]  # both kinds of comment, mine only
        paged = [c for c in calls if "comments" in c[1]]
        assert len(paged) == 2
        assert all("--paginate" in c for c in paged)
        assert all("%2B01:00" in c[1] for c in paged)  # a + in a query string is a space

    def test_a_comment_on_an_unrelated_issue_is_not_the_pull_requests_doing(
        self, dc: ModuleType, monkeypatch: pytest.MonkeyPatch
    ):
        self.fake(dc, monkeypatch)
        got = dc.fetch(7, "o/r", None)
        assert "https://x/3" not in (got.comments or [])  # issue 9: neither the PR nor referenced
        assert "https://x/1" in (got.comments or [])  # the pull request itself
        assert "https://x/4" in (got.comments or [])  # an issue the body references

    @pytest.mark.parametrize("message", ["HTTP 406: diff exceeded", "the diff is too_large"])
    def test_a_diff_github_refuses_to_send_is_not_a_failure(
        self, dc: ModuleType, monkeypatch: pytest.MonkeyPatch, message: str
    ):
        self.fake(dc, monkeypatch, diff=dc.GhError(message))
        assert dc.fetch(7, "o/r", None).diff is None

    def test_another_failure_is_still_one(self, dc: ModuleType, monkeypatch: pytest.MonkeyPatch):
        self.fake(dc, monkeypatch, diff=dc.GhError("HTTP 500"))
        with pytest.raises(dc.GhError):
            dc.fetch(7, "o/r", None)

    def test_a_missing_gh_is_a_github_failure_not_a_block(
        self, dc: ModuleType, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setenv("PATH", "")
        with pytest.raises(dc.GhError):
            dc.gh("pr", "view")


class TestFetchingAFork:
    @pytest.mark.parametrize("cross", [False, True])
    def test_whether_the_head_is_in_a_fork_is_read(
        self, dc: ModuleType, monkeypatch: pytest.MonkeyPatch, cross: bool
    ):
        fake = TestFetching()
        calls = fake.fake(dc, monkeypatch)
        inner = dc.gh

        def gh(*args: str) -> str:
            answer = inner(*args)
            if args[:2] != ("pr", "view"):
                return answer
            return json.dumps({**json.loads(answer), "isCrossRepository": cross})

        monkeypatch.setattr(dc, "gh", gh)
        assert dc.fetch(7, "o/r", None).fork is cross
        (view,) = [call for call in calls if call[:2] == ("pr", "view")]
        assert "isCrossRepository" in view[-1]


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


# Shapes recorded from this repository's Actions API, trimmed to the fields that are read.
HEAD = "6f5b573b67f308fef386b75690f82e59764fbb42"
EARLIER = "ec9e05a1ba361524ce161ba4a688060330ac7ad5"
QUEUE_BRANCH = "gh-readonly-queue/main/pr-7-a80021c3be97bcb7ec1fdced0ec4d8c3db6372e0"
REQUIRED = ["Lint, types and tests (Python 3.13)", "Tests on Windows", "Package"]


def run(run_id: int, sha: str, conclusion: "str | None", **over: object) -> "dict[str, object]":
    base: dict[str, object] = {
        "id": run_id,
        "name": "CI",
        "event": "pull_request",
        "head_branch": "claude/x",
        "head_sha": sha,
        "run_attempt": 1,
        "conclusion": conclusion,
        "created_at": "2026-12-16T21:24:46Z",
        "head_repository": "o/r",
    }
    base.update(over)
    return base


def job(name: str, conclusion: "str | None", attempt: int = 1) -> "dict[str, object]":
    return {"name": name, "conclusion": conclusion, "run_attempt": attempt}


class TestRedHistory:
    def fake(
        self,
        dc: ModuleType,
        monkeypatch: pytest.MonkeyPatch,
        *,
        runs: "list[dict[str, object]]",
        jobs: "dict[int, list[dict[str, object]]] | None" = None,
        queue: "list[dict[str, object]] | None" = None,
        head: str = HEAD,
        state: str = "OPEN",
        queued: str = "false",
    ) -> "list[tuple[str, ...]]":
        calls: list[tuple[str, ...]] = []
        view = {
            "state": state, "mergeable": "MERGEABLE", "isDraft": False, "body": "prepush",
            "headRefName": "claude/x", "headRefOid": head, "baseRefName": "main",
            "isCrossRepository": False,
            "headRepository": {"nameWithOwner": "o/r"},
            "author": {"login": "someone"}, "statusCheckRollup": [],
            "createdAt": "2026-12-16T21:15:18Z",
            "closedAt": "2026-12-16T21:51:33Z" if state != "OPEN" else None,
        }  # fmt: skip

        def lines(items: "list[dict[str, object]]") -> str:
            return "".join(json.dumps(item) + "\n" for item in items)

        def gh(*args: str) -> str:  # noqa: PLR0911 -- a fake answering one call per branch
            calls.append(args)
            if args[:2] == ("pr", "view"):
                return json.dumps(view)
            if args[:2] == ("api", "graphql"):
                return queued + "\n"
            path = args[1] if len(args) > 1 else ""
            if "/rules/branches/main" in path:
                return "\n".join(REQUIRED) + "\n"
            if "/jobs?" in path:
                return lines((jobs or {})[int(path.split("/runs/")[1].split("/")[0])])
            if "event=merge_group" in path:
                wanted = path.split("status=")[1].split("&")[0]
                return lines([r for r in queue or [] if r["conclusion"] == wanted])
            if "/actions/runs?" in path:
                return lines(runs)
            if "compare" in path:
                return json.dumps({"behind_by": 0})
            return ""

        monkeypatch.setattr(dc, "gh", gh)
        return calls

    def history(self, dc: ModuleType, checks: "list[Any] | None" = None) -> Any:
        got = dc.fetch(7, "o/r", None)
        got.checks = checks or [dc.Check(name, "COMPLETED", "SUCCESS") for name in REQUIRED]
        return rows(dc, got)["red history"]

    def test_a_rerun_of_the_same_head_to_green_blocks(
        self, dc: ModuleType, monkeypatch: pytest.MonkeyPatch
    ):
        self.fake(
            dc,
            monkeypatch,
            runs=[run(49908566309, HEAD, "success", run_attempt=2)],
            jobs={49908566309: [job(REQUIRED[0], "failure"), job(REQUIRED[0], "success", 2)]},
        )
        row = self.history(dc)
        assert row.verdict == "BLOCK"
        assert "49908566309" in row.detail
        assert REQUIRED[0] in row.detail

    def test_a_rerun_still_going_blocks(self, dc: ModuleType, monkeypatch: pytest.MonkeyPatch):
        self.fake(
            dc,
            monkeypatch,
            runs=[run(1, HEAD, None, run_attempt=2)],
            jobs={1: [job("Package", "failure"), job("Package", None, 2)]},
        )
        assert self.history(dc, [dc.Check("Package", "IN_PROGRESS", "")]).verdict == "BLOCK"

    def test_a_red_on_a_force_pushed_head_is_flagged(
        self, dc: ModuleType, monkeypatch: pytest.MonkeyPatch
    ):
        # the branch's runs keep the old head's, which no commit list shows any more
        self.fake(
            dc,
            monkeypatch,
            runs=[run(2, HEAD, "success"), run(49608569809, EARLIER, "failure")],
            jobs={49608569809: [job("Package", "failure"), job("Tests on Windows", "success")]},
        )
        row = self.history(dc)
        assert row.verdict == "FLAG"
        assert "49608569809" in row.detail
        assert "ec9e05a" in row.detail
        assert "Tests on Windows" not in row.detail

    def test_a_cancelled_run_is_not_a_red(self, dc: ModuleType, monkeypatch: pytest.MonkeyPatch):
        self.fake(
            dc,
            monkeypatch,
            runs=[run(51432021144, EARLIER, "cancelled")],
            jobs={51432021144: [job("Tests on Windows", "cancelled"), job("Package", "skipped")]},
        )
        assert self.history(dc).verdict == "OK"

    def test_a_job_that_failed_before_its_run_was_cancelled_is_a_red(
        self, dc: ModuleType, monkeypatch: pytest.MonkeyPatch
    ):
        self.fake(
            dc,
            monkeypatch,
            runs=[run(3, EARLIER, "cancelled")],
            jobs={3: [job("Package", "failure"), job("Tests on Windows", "cancelled")]},
        )
        assert self.history(dc).verdict == "FLAG"

    def test_a_check_that_is_not_required_does_not_count(
        self, dc: ModuleType, monkeypatch: pytest.MonkeyPatch
    ):
        self.fake(
            dc,
            monkeypatch,
            runs=[run(4, HEAD, "failure")],
            jobs={4: [job("Gallery diagnostics", "failure")]},
        )
        assert self.history(dc).verdict == "OK"

    def test_a_red_that_is_still_red_is_the_checks_rows_business(
        self, dc: ModuleType, monkeypatch: pytest.MonkeyPatch
    ):
        self.fake(
            dc, monkeypatch, runs=[run(5, HEAD, "failure")], jobs={5: [job("Package", "failure")]}
        )
        assert self.history(dc, [dc.Check("Package", "COMPLETED", "FAILURE")]).verdict == "OK"

    def test_a_merge_queue_red_on_the_current_head_blocks(
        self, dc: ModuleType, monkeypatch: pytest.MonkeyPatch
    ):
        queue_run = run(
            50631922301,
            "c1fa0395a2ddea2512dd4c78070a5e8f910646c3",
            "failure",
            event="merge_group",
            head_branch=QUEUE_BRANCH,
            created_at="2026-12-16T21:40:00Z",
        )
        other = {**queue_run, "id": 9, "head_branch": QUEUE_BRANCH.replace("pr-7-", "pr-70-")}
        calls = self.fake(
            dc,
            monkeypatch,
            runs=[run(6, HEAD, "success")],
            queue=[queue_run, other],
            jobs={50631922301: [job("Package", "failure")]},
        )
        row = self.history(dc)
        assert row.verdict == "BLOCK"
        assert "merge queue" in row.detail
        assert not any("/runs/9/" in c[1] for c in calls)

    def test_a_merge_queue_red_before_a_new_push_is_flagged(
        self, dc: ModuleType, monkeypatch: pytest.MonkeyPatch
    ):
        queue_run = run(
            8,
            "c1fa039",
            "failure",
            event="merge_group",
            head_branch=QUEUE_BRANCH,
            created_at="2026-12-16T21:30:00Z",
        )
        self.fake(
            dc,
            monkeypatch,
            runs=[
                run(2, HEAD, "success", created_at="2026-12-16T21:45:00Z"),
                run(1, EARLIER, "success", created_at="2026-12-16T21:16:00Z"),
            ],
            queue=[queue_run],
            jobs={8: [job("Package", "failure")]},
        )
        row = self.history(dc)
        assert row.verdict == "FLAG"
        assert "ec9e05a" in row.detail

    def test_the_calls_are_few_and_paginated(self, dc: ModuleType, monkeypatch: pytest.MonkeyPatch):
        calls = self.fake(
            dc,
            monkeypatch,
            runs=[
                run(1, HEAD, "success"),
                run(2, EARLIER, "failure", head_repository="fork/r"),
            ],
            state="MERGED",
        )
        assert self.history(dc).verdict == "OK"  # a fork's branch of the same name is not this one
        listed = [c for c in calls if "/actions/runs" in c[1]]
        assert len(listed) == 4  # the branch, and three kinds of unhappy queue run
        assert all("--paginate" in c for c in listed)
        assert all("2026-12-16T21:15:18Z..2026-12-16T21:51:33Z" in c[1] for c in listed)

    def test_a_queued_or_auto_merging_pull_request_is_seen(
        self, dc: ModuleType, monkeypatch: pytest.MonkeyPatch
    ):
        self.fake(dc, monkeypatch, runs=[], queued="true")
        assert dc.fetch(7, "o/r", None).queued
        self.fake(dc, monkeypatch, runs=[])
        got = dc.fetch(7, "o/r", None)
        assert not got.queued
        assert got.head == HEAD


class TestReviewBeforeTheQueue:
    RISKY = "src/scenet/solve/lines.py"

    def queued(self, dc: ModuleType, **over: object) -> Any:
        base: dict[str, object] = {"files": [self.RISKY, "CHANGELOG.md"], "queued": True}
        base.update(over)
        return facts(dc, head=HEAD, **base)

    def test_auto_merge_before_the_verdict_blocks(self, dc: ModuleType):
        row = rows(dc, self.queued(dc), files=["src/**"])["review before queue"]
        assert row.verdict == "BLOCK"
        assert "--reviewed" in row.detail

    def test_the_reviewed_head_clears_it(self, dc: ModuleType):
        result = rows(dc, self.queued(dc), files=["src/**"], reviewed=HEAD[:10])
        assert result["review before queue"].verdict == "OK"

    @pytest.mark.parametrize("sha", [EARLIER, HEAD[:3], ""])
    def test_a_push_after_the_reviewed_head_brings_it_back(self, dc: ModuleType, sha: str):
        result = rows(dc, self.queued(dc), files=["src/**"], reviewed=sha)
        assert result["review before queue"].verdict == "BLOCK"

    @pytest.mark.parametrize(
        "over",
        [{"branch": "codex/x", "files": ["CHANGELOG.md"]}, {"files": ["tests/golden/a.json"]}],
    )
    def test_an_outside_branch_and_extra_goldens_ask_too(
        self, dc: ModuleType, over: "dict[str, object]"
    ):
        result = rows(dc, self.queued(dc, **over), files=["tests/*"])
        assert result["review before queue"].verdict == "BLOCK"

    def test_nothing_to_say_without_auto_merge_or_without_a_reviewer(self, dc: ModuleType):
        assert "review before queue" not in rows(dc, self.queued(dc, queued=False))
        assert "review before queue" not in rows(dc, self.queued(dc, files=["CHANGELOG.md"]))
