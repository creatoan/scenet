"""The guard that keeps agents' sessions from public and irreversible actions.

`.claude/hooks/guard_public_actions.py` is a `PreToolUse` hook for `Bash`. It acts only in a
session's worktree (`.claude/worktrees/`), so a maintainer's own checkout is never refused.
"""

import importlib.util
import json
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / ".claude" / "hooks" / "guard_public_actions.py"
WORKTREE = "/work/scenet/.claude/worktrees/task-1a2b3c"
CHECKOUT = "/work/scenet"


@pytest.fixture(scope="module")
def guard() -> ModuleType:
    """Import the hook, which lives outside any package."""
    spec = importlib.util.spec_from_file_location("guard_public_actions", HOOK)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["guard_public_actions"] = module
    spec.loader.exec_module(module)
    return module


def own_branch(directory: str = "") -> str:
    """The branch the worktree has checked out, wherever `directory` points."""
    del directory
    return "claude/task-1a2b3c"


def fixed(branch: str) -> Callable[[str], str]:
    """A branch reader that finds `branch` wherever it looks."""
    return lambda _directory: branch


# What a session must be refused, and the reason's first words.
REFUSED = [
    ("gh pr comment 12 --body hi", "comment"),
    ("gh issue comment 12 -b hi", "comment"),
    ("gh --repo owner/name pr comment 12 -b hi", "comment"),
    ("cd /tmp && gh pr comment 12 -b hi", "comment"),
    ("gh pr review 12 --approve", "review"),
    ("gh pr close 12", "closing"),
    ("gh issue create --title x", "issue"),
    ("gh issue close 3", "issue"),
    ("gh release create v1.0.0", "release"),
    ("gh label create bug", "label"),
    ("git tag v1.0.0", "tag"),
    ("git tag -a v1.0.0 -m x", "tag"),
    ("git push origin v1.0.0 --tags", "tag"),
    ("git push --tags", "tag"),
    ("git push origin main", "main"),
    ("git push origin HEAD:main", "main"),
    ("git push origin HEAD:refs/heads/main", "main"),
    ("git push origin claude/task-1a2b3c:main", "main"),
    ("git push origin codex/someone-elses-work", "own"),
    ("git push --force origin claude/task-1a2b3c", "force"),
    ("git push -f origin claude/task-1a2b3c", "force"),
    ("gh api -X POST repos/o/r/issues/1/comments -f body=x", "API"),
    ("gh api repos/o/r/issues/1/comments --method POST --field body=x", "API"),
    ("gh api repos/o/r/issues/1/comments -f body=x", "API"),
    ("gh api graphql -f query='mutation { addComment(input: {}) { id } }'", "graphql"),
    ("gh pr merge 12 --auto --squash", "merge"),
    # Git's global options come before the subcommand.
    ("git -C /work/scenet push origin main", "main"),
    ("git -c core.x=y push origin HEAD:main", "main"),
    ("git --no-pager -C /x tag v1", "tag"),
    ("git -c alias.p=push p", "alias"),
    # Only the session's own branch, not any claude/* branch.
    ("git push --force-with-lease origin HEAD:claude/other-session", "own"),
    ("git push origin --delete claude/task-1a2b3c", "delet"),
    ("git push origin :claude/task-1a2b3c", "delet"),
    ("git push --mirror origin", "mirror"),
    ("git push --all origin", "all"),
    ("git push --follow-tags", "tag"),
    ("git push --prune origin", "prune"),
    ("git push origin +claude/task-1a2b3c", "force"),
    ("git push -uf origin claude/task-1a2b3c", "force"),
    ("git push --force-if-includes --force origin claude/task-1a2b3c", "force"),
    # Wrappers, groups and nested shells.
    ("env GH_TOKEN=x gh pr comment 1 -b hi", "comment"),
    ("env -u X FOO=1 gh pr merge 1", "merge"),
    ("command gh pr merge 1", "merge"),
    ("time gh pr merge 1", "merge"),
    ("nohup git push origin main", "main"),
    ("sudo gh pr merge 1", "merge"),
    ("/opt/homebrew/bin/gh pr merge 1", "merge"),
    ("(gh pr merge 1)", "merge"),
    ("{ gh pr merge 1; }", "merge"),
    ("true & gh pr merge 1", "merge"),
    ("echo $(gh pr merge 1)", "merge"),
    ("echo `gh pr merge 1`", "merge"),
    ('echo "$(gh pr merge 1)"', "merge"),
    ("bash -c 'gh pr merge 1'", "merge"),
    ('sh -c "git push origin main"', "main"),
    ("bash -lc 'cd x && gh pr comment 1 -b y'", "comment"),
    ("eval 'gh pr merge 1'", "merge"),
    ("xargs gh pr merge", "merge"),
    # `gh api` in attached-value forms, and queries that cannot be read.
    ("gh api -XDELETE repos/o/r/git/refs/heads/claude/y", "API"),
    ("gh api -XPOST repos/o/r/issues/1/comments", "API"),
    ("gh api repos/o/r/issues/1/comments -fbody=x", "API"),
    ("gh api repos/o/r/issues/1/comments -Fbody=x", "API"),
    ("gh api repos/o/r/issues/1/comments --input=body.json", "API"),
    ("gh api repos/o/r/issues/1/comments --input body.json", "API"),
    ("gh api --method=PATCH repos/o/r/issues/1 -f state=closed", "API"),
    ("gh api graphql -F query=@m.graphql", "graphql"),
    ("gh api graphql --input m.json", "graphql"),
    ("gh api /graphql -f query='mutation { x }'", "graphql"),
    ("gh api graphql -f query='\nmutation {\n  addComment(input:{}) { id }\n}'", "graphql"),
    # More of what is public or irreversible.
    ("gh repo delete o/r --yes", "repository"),
    ("gh repo edit --visibility public", "repository"),
    ("gh secret set X", "secret"),
    ("gh variable set X", "secret"),
    ("gh alias set m 'pr merge'", "alias"),
    ("gh run cancel 1", "run"),
    ("echo done; gh pr merge 12", "merge"),
]

# What a session may do.
ALLOWED = [
    "gh pr view 12 --json state",
    "gh pr create --title x --body y",
    "gh pr edit 12 --body y",
    "gh pr checks 12",
    "gh pr diff 12",
    "gh issue view 12",
    "gh issue list --label x",
    "gh release list",
    "gh label list",
    "git tag",
    "git tag --list 'v*'",
    "git tag -l",
    "git tag --contains HEAD",
    "git push -u origin HEAD",
    "git push --force-with-lease origin claude/task-1a2b3c",
    "git push --force-with-lease",
    "git push origin claude/task-1a2b3c",
    "git push origin HEAD:claude/task-1a2b3c",
    "git fetch origin && git rebase origin/main",
    "git log --oneline origin/main",
    "gh api repos/o/r/pulls/12/comments",
    "gh api repos/o/r/compare/main...abc --jq .behind_by",
    "gh api -X GET repos/o/r/issues -f state=open",
    'gh api graphql -f query=\'query { repository(owner: "o", name: "r") { id } }\'',
    "gh api user --jq .login",
    "git -C /work/scenet status",
    "git -C /work/scenet push origin claude/task-1a2b3c",
    "git -c core.pager=cat log -1",
    "git --no-pager log -1",
    "git push -o ci.skip origin claude/task-1a2b3c",
    "git push --push-option=ci.skip origin HEAD",
    "git push --force-if-includes --force-with-lease origin claude/task-1a2b3c",
    "git push --set-upstream origin claude/task-1a2b3c",
    "gh api /graphql -f query='query { viewer { login } }'",
    'gh api graphql -f query=\'\nquery {\n  repository(owner: "o", name: "r") { id }\n}\'',
    "gh api repos/o/r/pulls --paginate --jq '.[] | .number'",
    "gh workflow run windows.yml --ref claude/task-1a2b3c",
    "gh run view 1 --log",
    "gh run list --limit 3",
    "gh repo view",
    "gh alias list",
    "env FOO=1 git status",
    "bash -c 'git status'",
    "(cd /tmp && ls)",
    "{ git log -1; }",
    "echo gh pr comment is forbidden",
    # Words inside quotes and heredocs are text, not commands.
    'git commit -m "git push origin main is refused here"',
    (
        "git commit -m \"$(cat <<'EOF'\nGuard\n\ngit push origin main is refused\n"
        'gh pr merge too\nEOF\n)"'
    ),
    'gh pr create --title t --body "Summary\\ngh pr merge is not used here"',
    "gh pr create --title t --body '| a | b |\n|---|---|\n| gh pr merge | refused |'",
    "gh pr create --title t --body 'Rationale; git tag v1 | gh pr merge'",
    "cat <<EOF > notes.md\ngh pr comment 1\nEOF",
    "ls 2>&1 | head",
    "git log > out.txt 2>&1 && echo done",
    "echo hi # gh pr merge 1",
    "grep -rn 'gh pr merge' docs",
    "uv run python scripts/prepush.py",
]


class TestInAWorktree:
    @pytest.mark.parametrize(("command", "word"), REFUSED)
    def test_refuses(self, guard: ModuleType, command: str, word: str):
        why = guard.decide(command, WORKTREE, own_branch)
        assert why is not None, command
        assert word in why

    @pytest.mark.parametrize("command", ALLOWED)
    def test_allows(self, guard: ModuleType, command: str):
        assert guard.decide(command, WORKTREE, own_branch) is None, command

    def test_pushing_from_a_branch_that_is_not_ours_is_refused(self, guard: ModuleType):
        assert guard.decide("git push -u origin HEAD", WORKTREE, fixed("main")) is not None
        assert guard.decide("git push", WORKTREE, fixed("codex/x")) is not None
        assert guard.decide("git push origin codex/x", WORKTREE, fixed("codex/x")) is not None

    def test_a_branch_that_cannot_be_read_is_not_ours(self, guard: ModuleType):
        assert guard.decide("git push -u origin HEAD", WORKTREE, fixed("")) is not None
        assert guard.decide("git push origin claude/x", WORKTREE, fixed("")) is not None

    def test_only_the_branch_checked_out_is_ours(self, guard: ModuleType):
        def branch(directory: str) -> str:
            return "claude/other" if directory.endswith("/elsewhere") else "claude/mine"

        push = "git push origin claude/other"
        assert guard.decide(push, WORKTREE, branch) is not None
        assert guard.decide(f"git -C {WORKTREE}/elsewhere {push[4:]}", WORKTREE, branch) is None
        assert guard.decide(f"cd {WORKTREE}/elsewhere && {push}", WORKTREE, branch) is None

    def test_a_windows_working_directory_is_a_worktree(self, guard: ModuleType):
        windows = r"C:\work\scenet\.claude\worktrees\task"
        assert guard.decide("gh pr merge 1", windows, own_branch) is not None

    def test_quoted_text_is_never_a_command(self, guard: ModuleType):
        command = (
            "git commit -m 'x' && gh pr view 1 --json body --jq '.body | test(\"gh pr merge\")'"
        )
        assert guard.decide(command, WORKTREE, own_branch) is None

    def test_a_nested_command_is_not_too_deep_to_read(self, guard: ModuleType):
        command = 'bash -c "bash -c \'bash -c \\"gh pr merge 1\\"\'"'
        assert guard.decide(command, WORKTREE, own_branch) is not None


class TestInTheMaintainersCheckout:
    """Outside `.claude/worktrees/` the guard has no opinion: the maintainer decides."""

    @pytest.mark.parametrize(("command", "word"), REFUSED)
    def test_has_no_opinion(self, guard: ModuleType, command: str, word: str):
        del word
        assert guard.decide(command, CHECKOUT, own_branch) is None

    def test_always_guards_the_checkout_too(self, guard: ModuleType):
        """The read-only advisors run the guard with `--always`, from wherever they start."""
        assert guard.decide("gh pr comment 1 -b x", CHECKOUT, own_branch, always=True) is not None
        assert guard.decide("gh pr view 1", CHECKOUT, own_branch, always=True) is None

    def test_a_command_that_enters_a_worktree_is_a_worktree_command(self, guard: ModuleType):
        command = f"cd {WORKTREE} && gh pr merge 1 --auto"
        assert guard.decide(command, CHECKOUT, own_branch) is not None


class TestAsAHook:
    def run(self, event: dict[str, object]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(  # noqa: S603 -- this interpreter, the hook, literal arguments
            [sys.executable, str(HOOK)],
            input=json.dumps(event),
            capture_output=True,
            text=True,
            check=False,
        )

    def test_a_refusal_is_a_deny_decision(self):
        done = self.run(
            {
                "tool_name": "Bash",
                "cwd": WORKTREE,
                "tool_input": {"command": "gh pr comment 1 -b x"},
            }
        )
        assert done.returncode == 0
        output = json.loads(done.stdout)["hookSpecificOutput"]
        assert output["hookEventName"] == "PreToolUse"
        assert output["permissionDecision"] == "deny"
        assert "comment" in output["permissionDecisionReason"]
        assert "report" in output["permissionDecisionReason"]  # what to do instead

    def test_the_always_flag_is_read_from_the_command_line(self):
        event = {"tool_name": "Bash", "cwd": CHECKOUT, "tool_input": {"command": "gh pr merge 1"}}
        plain = subprocess.run(  # noqa: S603 -- this interpreter, the hook, literal arguments
            [sys.executable, str(HOOK)],
            input=json.dumps(event),
            capture_output=True,
            text=True,
            check=False,
        )
        always = subprocess.run(  # noqa: S603 -- this interpreter, the hook, literal arguments
            [sys.executable, str(HOOK), "--always"],
            input=json.dumps(event),
            capture_output=True,
            text=True,
            check=False,
        )
        assert plain.stdout == ""
        assert json.loads(always.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"

    def test_silence_means_no_opinion(self):
        done = self.run(
            {"tool_name": "Bash", "cwd": WORKTREE, "tool_input": {"command": "git status"}}
        )
        assert (done.returncode, done.stdout) == (0, "")

    def test_another_tool_is_not_its_business(self):
        done = self.run({"tool_name": "Read", "cwd": WORKTREE, "tool_input": {"file_path": "/x"}})
        assert (done.returncode, done.stdout) == (0, "")

    def test_unreadable_input_never_blocks_work(self):
        done = subprocess.run(  # noqa: S603 -- this interpreter, the hook, literal arguments
            [sys.executable, str(HOOK)],
            input="not json",
            capture_output=True,
            text=True,
            check=False,
        )
        assert (done.returncode, done.stdout) == (0, "")


class TestRegistered:
    @pytest.mark.parametrize("name", ["scenet-reviewer", "scenet-architect"])
    def test_the_advisors_run_the_guard_wherever_they_start(self, name: str):
        text = (ROOT / ".claude" / "agents" / f"{name}.md").read_text(encoding="utf-8")
        assert "guard_public_actions.py" in text
        assert text.count("--always") == 1

    def test_settings_register_the_hook_and_no_rule_overrides_a_maintainer(self):
        settings = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
        hooks = settings["hooks"]["PreToolUse"]
        commands = [h["command"] for entry in hooks for h in entry["hooks"]]
        assert any("guard_public_actions.py" in command for command in commands)
        assert all(entry["matcher"] == "Bash" for entry in hooks)
        # A project deny rule cannot be overridden from a lower scope, and the guard must not
        # refuse the maintainer's own tags and pushes: the hook is the only rule.
        assert "permissions" not in settings
        assert all("python" in command for command in commands)
