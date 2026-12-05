"""The guard that keeps agents' sessions from public and irreversible actions.

`.claude/hooks/guard_public_actions.py` is a `PreToolUse` hook for `Bash`. It acts only in a
session's worktree (`.claude/worktrees/`), so a maintainer's own checkout is never refused.
"""

import importlib.util
import json
import subprocess
import sys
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


def own_branch() -> str:
    return "claude/task-1a2b3c"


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
    "echo gh pr comment is forbidden",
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
        assert guard.decide("git push -u origin HEAD", WORKTREE, lambda: "main") is not None
        assert guard.decide("git push", WORKTREE, lambda: "codex/x") is not None

    def test_a_branch_that_cannot_be_read_is_not_ours(self, guard: ModuleType):
        assert guard.decide("git push -u origin HEAD", WORKTREE, lambda: "") is not None


class TestInTheMaintainersCheckout:
    """Outside `.claude/worktrees/` the guard has no opinion: the maintainer decides."""

    @pytest.mark.parametrize(("command", "word"), REFUSED)
    def test_has_no_opinion(self, guard: ModuleType, command: str, word: str):
        del word
        assert guard.decide(command, CHECKOUT, own_branch) is None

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
    def test_settings_register_the_hook_and_deny_the_plain_forms(self):
        settings = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
        hooks = settings["hooks"]["PreToolUse"]
        commands = [h["command"] for entry in hooks for h in entry["hooks"]]
        assert any("guard_public_actions.py" in command for command in commands)
        assert all(entry["matcher"] == "Bash" for entry in hooks)
        assert "Bash(git push --force:*)" in settings["permissions"]["deny"]
