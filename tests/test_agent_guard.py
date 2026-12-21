"""The guard that keeps agents' sessions from public and irreversible actions.

`.claude/hooks/guard_public_actions.py` is a `PreToolUse` hook for `Bash`. It acts only in a
session's worktree (`.claude/worktrees/`), so a maintainer's own checkout is never refused.
"""

import importlib.util
import itertools
import json
import os
import shutil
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
    # Shell reserved words come before the command.
    ("for n in 1 2; do gh pr comment $n -b x; done", "comment"),
    ("if true; then gh pr merge 1; fi", "merge"),
    ("until gh pr merge 1; do sleep 1; done", "merge"),
    ("while true; do git push origin main; done", "main"),
    ("! git push origin main", "main"),
    ("false || { gh pr merge 1; }", "merge"),
    # More wrappers, and shells fed text.
    ("timeout 60 gh pr merge 1", "merge"),
    ("stdbuf -o0 gh pr merge 1", "merge"),
    ("watch gh pr merge 1", "merge"),
    ("sudo -u bob gh pr merge 1", "merge"),
    ("env -S 'gh pr merge 1'", "merge"),
    ("bash -c -- 'gh pr merge 1'", "merge"),
    ("find . -exec gh pr merge 1 \\;", "merge"),
    ("bash <<'X'\ngh pr merge 1\nX", "merge"),
    ("bash -s <<< 'gh pr merge 1'", "merge"),
    ("echo 'gh pr merge 1' | bash", "merge"),
    ("printf 'git push origin main' | sh", "main"),
    # Other ways to push everything, or to change what a push does.
    ("git push --branches origin", "all"),
    ("git -c remote.origin.mirror=true push origin", "push"),
    ("git -c push.default=matching push", "push"),
    ("git -cAlias.p=push p", "alias"),
    ("git --config-env=alias.p=E p", "alias"),
    ("git config --global alias.p 'push origin main'", "push"),
    ("git config remote.origin.mirror true", "push"),
    ("git send-pack origin main", "send-pack"),
    ("git subtree push --prefix=x origin main", "subtree"),
    # More of what is public, destructive or runs code.
    ("gh gist create f.txt --public", "gist"),
    ("gh workflow disable ci.yml", "workflow"),
    ("gh workflow enable ci.yml", "workflow"),
    ("gh pr reopen 1", "reopen"),
    ("gh pr lock 1", "lock"),
    ("gh issue pin 1", "issue"),
    ("gh issue develop 1", "issue"),
    ("gh repo fork", "repository"),
    ("gh cache delete --all", "cache"),
    ("gh extension install x/y", "extension"),
    ("gh codespace delete", "codespace"),
    ('gh api graphql -f query="$(cat m.graphql)"', "graphql"),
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
    # Redirections are not refspecs.
    "git push -u origin HEAD 2>&1 | tail -3",
    "git push --force-with-lease origin HEAD > push.log",
    "git push origin claude/task-1a2b3c 2>/dev/null",
    "git push origin HEAD </dev/null",
    "git push -u origin HEAD 2>&1 && gh pr create --title t --body b",
    "git push origin HEAD &> out.log",
    "git push origin HEAD >> out.log 2>&1",
    "git push origin HEAD 2> err.txt",
    'echo ">" && git push origin HEAD',
    # Shell words that are not commands, wrappers that run safe ones.
    "for f in a b; do echo $f; done",
    "if git diff --quiet; then echo clean; fi",
    "timeout 600 git push origin HEAD",
    "find . -name '*.py' -exec ls {} \\;",
    "echo 'gh pr merge 1' | cat",
    "bash script.sh",
    "git config user.name x",
    "git config --get remote.origin.url",
    "gh gist list",
    "gh workflow list",
    "gh workflow view ci.yml",
    "gh pr merge --help",
    "gh pr comment --help",
    (
        'gh api graphql -f query=\'query { search(query: "is:pr mutation", type: ISSUE, '
        "first: 5) { issueCount } }'"
    ),
    "gh api graphql -f query='# a mutation would be refused\nquery { viewer { login } }'",
    "gh api https://api.github.com/graphql -f query='query{viewer{login}}'",
    # Words inside quotes and heredocs are text, not commands.
    'git commit -m "git push origin main is refused here"',
    (
        "git commit -m \"$(cat <<'EOF'\nGuard\n\ngit push origin main is refused\n"
        'gh pr merge too\nEOF\n)"'
    ),
    'gh pr create --title t --body "Summary\ngh pr merge is not used here"',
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

    def test_refusing_to_cancel_a_run_says_dispatching_one_is_allowed(self, guard: ModuleType):
        why = guard.decide("gh run cancel 1", WORKTREE, own_branch)
        assert why is not None
        assert "`gh run cancel`" in why
        assert "`gh workflow run` on your own branch is allowed" in why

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

    def test_the_orchestrator_may_merge_while_naming_a_worktree(self, guard: ModuleType):
        """The check is of the directory a command runs in, not of words in the line."""
        for command in (
            "git worktree remove .claude/worktrees/x && gh pr merge 563 --squash --auto",
            'gh pr comment 5 -b "left in .claude/worktrees/x"',
            "git -C .claude/worktrees/x log -1 && git tag v1.0.0",
            "ls .claude/worktrees/ && gh pr merge 1",
        ):
            assert guard.decide(command, CHECKOUT, own_branch) is None, command

    def test_a_command_that_runs_in_a_worktree_is_guarded_from_the_checkout(
        self, guard: ModuleType
    ):
        assert guard.decide(f"git -C {WORKTREE} tag v1", CHECKOUT, own_branch) is not None
        assert guard.decide("cd .claude/worktrees/x && gh pr merge 1", CHECKOUT, own_branch)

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


def find_bash() -> "Path | None":
    """The `bash` Claude Code runs hooks with: Git Bash on Windows, never WSL's `bash.exe`."""
    if sys.platform != "win32":
        found = shutil.which("bash")
        return Path(found) if found else None
    git = shutil.which("git")
    if git is None:
        return None
    # <Git>\cmd\git.exe, or <Git>\mingw64\bin\git.exe: bash is in <Git>\bin.
    for parent in Path(git).resolve().parents:
        candidate = parent / "bin" / "bash.exe"
        if candidate.is_file():
            return candidate
    return None


@pytest.mark.skipif(find_bash() is None, reason="no bash to run the registered command with")
class TestTheLauncher:
    """The registered command, as the shell Claude Code uses runs it.

    On Windows this is Git Bash, with `CLAUDE_PROJECT_DIR` a Windows path, so that is what the
    required Windows job exercises. A `python3` that exits 9009 stands for the Microsoft
    Store's stub, which is on `PATH` and does not run.
    """

    def command(self) -> str:
        settings = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
        return settings["hooks"]["PreToolUse"][0]["hooks"][0]["command"]

    @pytest.mark.parametrize("broken_python3", [False, True], ids=["python3", "store-stub"])
    def test_it_refuses_in_a_worktree(self, tmp_path: Path, broken_python3: bool):
        done, ran = self.run(tmp_path, "git tag --annotate x", broken_python3=broken_python3)
        assert done.returncode == 0, done.stderr
        output = json.loads(done.stdout)["hookSpecificOutput"]
        assert output["permissionDecision"] == "deny"
        assert "tag" in output["permissionDecisionReason"]
        assert ran == (["python3", "python"] if broken_python3 else ["python3"])

    @pytest.mark.parametrize("broken_python3", [False, True], ids=["python3", "store-stub"])
    def test_it_lets_a_harmless_command_through(self, tmp_path: Path, broken_python3: bool):
        done, ran = self.run(tmp_path, "git tag -l", broken_python3=broken_python3)
        assert (done.returncode, done.stdout, done.stderr) == (0, "", "")
        assert ran == (["python3", "python"] if broken_python3 else ["python3"])

    def run(
        self, tmp_path: Path, command: str, *, broken_python3: bool
    ) -> "tuple[subprocess.CompletedProcess[str], list[str]]":
        """Run the registered command; also say which Pythons it tried, in order.

        Each stand-in appends its name to a marker file, so a `python3` that never ran (bash
        skipping an extensionless script and falling through to a real Python) fails the
        assertions instead of passing vacuously.
        """
        bash = find_bash()
        assert bash is not None
        project = tmp_path / ".claude" / "worktrees" / "task-1a2b3c"
        hooks = project / ".claude" / "hooks"
        hooks.mkdir(parents=True)
        shutil.copyfile(HOOK, hooks / HOOK.name)
        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        marker = tmp_path / "ran.txt"
        python = Path(sys.executable).as_posix()
        for name, exit_code in (("python", None), ("python3", 9009 if broken_python3 else None)):
            note = f'echo {name} >> "{marker.as_posix()}"\n'
            body = f"exit {exit_code}\n" if exit_code else f'exec "{python}" "$@"\n'
            script = bin_dir / name
            script.write_text(f"#!/bin/sh\n{note}{body}", encoding="utf-8", newline="\n")
            script.chmod(0o755)
        event = {"tool_name": "Bash", "cwd": str(project), "tool_input": {"command": command}}
        # Only what a shell needs: nothing of the caller's, such as BASH_ENV, may speak.
        env = {"PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"}
        for name in ("SYSTEMROOT", "TEMP", "TMP"):
            if name in os.environ:
                env[name] = os.environ[name]
        env["CLAUDE_PROJECT_DIR"] = str(project)
        done = subprocess.run(  # noqa: S603 -- bash, running the registered command
            [str(bash), "-c", self.command()],
            input=json.dumps(event),
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )
        lines = marker.read_text(encoding="utf-8").split() if marker.exists() else []
        return done, [name for name, _ in itertools.groupby(lines)]


class TestRegistered:
    @pytest.mark.parametrize("name", ["scenet-reviewer", "scenet-architect", "scenet-performance"])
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
        assert all("for p in python3 python;" in command for command in commands)
