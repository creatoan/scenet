"""The guard that keeps agents' sessions from public and irreversible actions.

`.claude/hooks/guard_public_actions.py` is a `PreToolUse` hook for `Bash` and `PowerShell`. It acts
only in a session's worktree (`.claude/worktrees/`), so a maintainer's own checkout is never
refused.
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


# Windows paths are read the same on every platform: the session's `cwd` says which it is.
WIN_CHECKOUT = "D:/work/scenet"
WIN_WORKTREE = f"{WIN_CHECKOUT}/.claude/worktrees/task-1a2b3c"
#: The same worktree, as a command may write it.
SPELLINGS = [
    "D:/work/scenet/.claude/worktrees/task-1a2b3c",
    "d:/work/scenet/.claude/worktrees/task-1a2b3c",
    r"'D:\work\scenet\.claude\worktrees\task-1a2b3c'",
    r'"D:\work\scenet\.claude\worktrees\task-1a2b3c"',
    r"D:\\work\\scenet\\.claude\\worktrees\\task-1a2b3c",
    '"D:/work/scenet/.claude/worktrees/task-1a2b3c"',
    "/d/work/scenet/.claude/worktrees/task-1a2b3c",
    "'/D/work/scenet/.claude/worktrees/task-1a2b3c'",
    r"'\\?\D:\work\scenet\.claude\worktrees\task-1a2b3c'",
]


def branch_in(folder: str) -> Callable[[str], str]:
    """A branch reader that knows the session's branch in `folder` and below, and nowhere else."""

    def read(directory: str) -> str:
        inside = (directory.casefold() + "/").startswith(folder.casefold() + "/")
        return "claude/task-1a2b3c" if inside else ""

    return read


class TestWindowsPaths:
    @pytest.mark.parametrize("path", SPELLINGS)
    @pytest.mark.parametrize(
        "command",
        [
            "cd {} && git push",
            "cd {} && cd docs && git push",
            "cd {} && cd ../task-1a2b3c && git push",
            "git -C {} push",
            "git -C {} -C docs push",
            "pushd {} && git push",
            "cd -- {} && git push",
            "cd -P {} && git push",
        ],
    )
    def test_the_branch_is_read_in_the_folder_named(
        self, guard: ModuleType, command: str, path: str
    ):
        text = command.format(path)
        assert guard.decide(text, WIN_WORKTREE, branch_in(WIN_WORKTREE)) is None, text

    @pytest.mark.parametrize("path", SPELLINGS)
    @pytest.mark.parametrize("command", ["cd {} && gh pr merge 1", "git -C {} tag v1"])
    def test_a_command_in_a_worktree_is_guarded_from_the_checkout(
        self, guard: ModuleType, command: str, path: str
    ):
        text = command.format(path)
        assert guard.decide(text, WIN_CHECKOUT, own_branch) is not None, text

    @pytest.mark.parametrize(
        "outside",
        [
            "D:/work/scenet",
            r"'D:\work\scenet'",
            "d:/work/scenet",
            "/d/work/scenet",
            '"C:/Users/someone"',
            "/c/Users/someone",
            "../../..",
            r"'..\..\..'",
            "//server/share/scenet",
        ],
    )
    def test_a_command_that_leaves_for_another_folder_is_judged_there(
        self, guard: ModuleType, outside: str
    ):
        command = f"cd {WIN_WORKTREE} && git log -1 && cd {outside} && gh pr merge 1"
        assert guard.decide(command, WIN_CHECKOUT, own_branch) is None, command

    def test_leaving_for_a_folder_of_the_same_drive_changes_the_branch_read(
        self, guard: ModuleType
    ):
        command = f"cd {WIN_CHECKOUT} && git push"
        assert guard.decide(command, WIN_WORKTREE, branch_in(WIN_WORKTREE)) is not None

    @pytest.mark.parametrize(
        "command",
        [
            # The same folder to a file system that ignores case, and to Win32 trailing dots.
            "cd D:/work/scenet/.CLAUDE/Worktrees/x && gh pr merge 1",
            "git -C D:/work/scenet/.claude./worktrees./x tag v1",
            r"cd 'D:\work\scenet\.claude\y\..\worktrees\x' && gh pr merge 1",
            r"cd '.claude\.\worktrees\x' && gh pr merge 1",
            "cd /d/work/scenet && cd .claude/worktrees/x && gh pr merge 1",
            # Ways into a folder other than a plain `cd`.
            "pushd .claude/worktrees/x && gh pr merge 1",
            "cd -P .claude/worktrees/x && gh pr merge 1",
            "cd -- .claude/worktrees/x && gh pr merge 1",
            "builtin cd .claude/worktrees/x && gh pr merge 1",
            "env -C .claude/worktrees/x gh pr merge 1",
            "env --chdir=.claude/worktrees/x gh pr merge 1",
            "env -C .claude/worktrees/x bash -c 'gh pr merge 1'",
            "env -C .claude/worktrees/x bash <<'X'\ngh pr merge 1\nX",
            "git -C .claude/worktrees/x -C . tag v1",
            "git -C .claude -C worktrees/x tag v1",
        ],
    )
    def test_no_spelling_of_a_worktree_is_outside_it(self, guard: ModuleType, command: str):
        assert guard.decide(command, WIN_CHECKOUT, own_branch) is not None, command

    @pytest.mark.parametrize(
        "program",
        [
            "gh.exe",
            "GH",
            "Gh.EXE",
            "'C:\\Program Files\\GitHub CLI\\gh.exe'",
            '"/c/Program Files/GitHub CLI/gh.exe"',
        ],
    )
    def test_a_program_named_as_windows_allows_is_still_that_program(
        self, guard: ModuleType, program: str
    ):
        assert guard.decide(f"{program} pr merge 1", WIN_WORKTREE, own_branch) is not None

    @pytest.mark.parametrize(
        "command",
        [
            "git.exe push origin main",
            "Git push origin main",
            "GIT.EXE tag v1",
            "bash.exe -c 'gh pr merge 1'",
            "env.exe gh pr merge 1",
            "Timeout.exe 60 gh pr merge 1",
            "find.exe . -exec gh.exe pr merge 1 \\;",
        ],
    )
    def test_git_shells_and_wrappers_too(self, guard: ModuleType, command: str):
        assert guard.decide(command, WIN_WORKTREE, own_branch) is not None, command

    @pytest.mark.parametrize(
        ("checkout", "short", "worktree"),
        [
            (CHECKOUT, "/work/scenet/link/x", WORKTREE),
            pytest.param(
                WIN_CHECKOUT,
                "D:/work/scenet/CLAUDE~1/WORKTR~1/x",
                WIN_WORKTREE,
                marks=pytest.mark.skipif(os.name != "nt", reason="D:/ is absolute on Windows only"),
            ),
        ],
    )
    def test_a_path_the_file_system_resolves_into_a_worktree_is_inside_one(
        self,
        guard: ModuleType,
        monkeypatch: pytest.MonkeyPatch,
        checkout: str,
        short: str,
        worktree: str,
    ):
        """An 8.3 name, a junction or a link: the file system knows, the letters do not."""

        def resolved(path: str) -> str:
            return worktree if path == short else path

        monkeypatch.setattr(guard.os.path, "realpath", resolved)
        command = f"cd {short} && gh pr merge 1"
        assert guard.decide(command, checkout, own_branch) is not None

    def test_a_file_system_that_cannot_answer_leaves_the_letters(
        self, guard: ModuleType, monkeypatch: pytest.MonkeyPatch
    ):
        def fail(path: str) -> str:
            raise OSError(path)

        monkeypatch.setattr(guard.os.path, "realpath", fail)
        assert guard.decide("gh pr merge 1", WIN_WORKTREE, own_branch) is not None
        assert guard.decide("gh pr merge 1", WIN_CHECKOUT, own_branch) is None

    def test_in_double_quotes_a_backslash_escapes_only_what_bash_says(self, guard: ModuleType):
        joined = 'gh pr "me\\\nrge" 1'
        assert guard.decide(joined, WIN_WORKTREE, own_branch) is not None
        nested = 'bash -c "cd \\$WT && gh pr merge 1"'
        assert guard.decide(nested, WIN_CHECKOUT, own_branch) is not None

    def test_a_posix_path_that_looks_like_a_drive_stays_a_posix_path(self, guard: ModuleType):
        command = "git -C /d/work push"
        assert guard.decide(command, WORKTREE, branch_in("/d/work")) is None
        assert guard.decide(command, WORKTREE, branch_in("D:/work")) is not None


class TestAFolderTheGuardCannotName:
    """A target the shell rewrites before it moves there is judged as inside a worktree."""

    @pytest.mark.parametrize(
        "command",
        [
            "cd $WT && gh pr merge 1",
            'cd "$WT" && gh pr merge 1',
            "cd ${WT}/docs && gh pr merge 1",
            "cd $(cat where) && gh pr merge 1",
            'cd "$(cat where)" && gh pr merge 1',
            "cd `cat where` && gh pr merge 1",
            "cd ~/work/scenet/.claude/worktrees/x && gh pr merge 1",
            "cd .claude/work*/x && gh pr merge 1",
            "cd .claude/worktre?s/x && gh pr merge 1",
            "cd .claude/work{trees,x}/y && gh pr merge 1",
            "cd - && gh pr merge 1",
            "popd && gh pr merge 1",
            "pushd && gh pr merge 1",
            "pushd +1 && gh pr merge 1",
            'git -C "$WT" tag v1',
            "git -C$WT tag v1",
            'env -C "$WT" gh pr merge 1',
            'env --chdir="$WT" gh pr merge 1',
            "cd $WT && cd docs && gh pr merge 1",
            'bash -c "cd $WT && gh pr merge 1"',
            'bash -c "cd $(cat where) && gh pr merge 1"',
            'bash -c "cd `cat where` && gh pr merge 1"',
            'eval "cd $(cat where)" && gh pr merge 1',
            "eval cd $(cat where) && gh pr merge 1",
        ],
    )
    @pytest.mark.parametrize("checkout", [CHECKOUT, WIN_CHECKOUT], ids=["posix", "windows"])
    def test_refuses_from_the_checkout(self, guard: ModuleType, command: str, checkout: str):
        assert guard.decide(command, checkout, own_branch) is not None, command

    def test_a_drive_relative_path_is_not_a_folder_it_can_name(self, guard: ModuleType):
        command = "cd C:elsewhere && gh pr merge 1"
        assert guard.decide(command, WIN_CHECKOUT, own_branch) is not None

    @pytest.mark.parametrize("command", ["cd $WT && git push", 'git -C "$WT" push'])
    def test_no_branch_is_read_there(self, guard: ModuleType, command: str):
        def read(directory: str) -> str:
            pytest.fail(f"read a branch in {directory!r}")

        assert guard.decide(command, WORKTREE, read) is not None

    def test_a_push_from_there_says_what_to_do_instead(self, guard: ModuleType):
        command = 'cd "$(git rev-parse --show-toplevel)" && git push'
        reason = guard.decide(command, WORKTREE, own_branch)
        assert reason is not None
        assert "folder" in reason
        assert "plain `git push`" in reason
        assert guard.decide("cd $WT && git push origin main", WORKTREE, own_branch) == (
            "push to main"
        )

    @pytest.mark.parametrize(
        "command",
        [
            "cd $WT && cd /work/scenet && gh pr merge 1",
            "cd $WT && git status",
            "cd '$literal' && gh pr merge 1",
            "cd 'a*b' && gh pr merge 1",
            "cd && gh pr merge 1",
        ],
    )
    def test_only_what_the_shell_would_rewrite_is_unnamed(self, guard: ModuleType, command: str):
        assert guard.decide(command, CHECKOUT, own_branch) is None, command


class TestAChangeOfFolderThatEndsWithItsShell:
    """`cd` in a subshell, a pipeline or another shell does not move the line that called it."""

    @pytest.mark.parametrize(
        "command",
        [
            "cd {wt} && (cd {co}) && gh pr merge 1",
            "cd {wt} && (true; (cd {co}); gh pr merge 1)",
            "cd {wt} && echo $(cd {co}) && gh pr merge 1",
            "cd {wt} && echo `cd {co}` && gh pr merge 1",
            "cd {wt} && cd {co} | cat; gh pr merge 1",
            "cd {wt} && true | cd {co}; gh pr merge 1",
            "cd {wt} && cd {co} & gh pr merge 1",
            "cd {wt} && bash -c 'cd {co}' && gh pr merge 1",
            "cd {wt} && bash <<'X'\ncd {co}\nX\ngh pr merge 1",
            "cd {wt} && echo 'cd {co}' | sh; gh pr merge 1",
        ],
    )
    @pytest.mark.parametrize(
        ("checkout", "worktree"),
        [(CHECKOUT, WORKTREE), (WIN_CHECKOUT, WIN_WORKTREE)],
        ids=["posix", "windows"],
    )
    def test_leaving_a_worktree_there_is_not_leaving_it(
        self, guard: ModuleType, command: str, checkout: str, worktree: str
    ):
        text = command.format(wt=worktree, co=checkout)
        assert guard.decide(text, checkout, own_branch) is not None, text

    @pytest.mark.parametrize(
        "command",
        [
            "cd .claude && (cd ..) && cd worktrees/x && gh pr merge 1",
            "cd .claude && (cd /tmp) && cd worktrees/x && gh pr merge 1",
            'cd .claude && bash -c "cd .." && cd worktrees/x && gh pr merge 1',
        ],
    )
    @pytest.mark.parametrize("checkout", [CHECKOUT, WIN_CHECKOUT], ids=["posix", "windows"])
    def test_a_move_outside_every_worktree_is_undone_too(
        self, guard: ModuleType, command: str, checkout: str
    ):
        assert guard.decide(command, checkout, own_branch) is not None, command

    def test_many_subshells_do_not_lengthen_the_path(
        self, guard: ModuleType, monkeypatch: pytest.MonkeyPatch
    ):
        """Each one that did made the file system resolve a longer path: seconds for a line."""
        asked: list[str] = []

        def resolved(path: str) -> str:
            asked.append(path)
            return path

        monkeypatch.setattr(guard.os.path, "realpath", resolved)
        assert guard.decide("(cd docs && ls); " * 100, CHECKOUT, own_branch) is None
        assert max(path.count("docs") for path in asked) == 1

    def test_nor_does_it_change_the_branch_read(self, guard: ModuleType):
        def read(directory: str) -> str:
            return "claude/other" if directory.endswith("/other") else "claude/task-1a2b3c"

        command = "(cd ../other && ls) && git push origin claude/other"
        assert guard.decide(command, WIN_WORKTREE, read) is not None
        assert guard.decide(command, WORKTREE, read) is not None

    def test_inside_the_subshell_the_folder_holds(self, guard: ModuleType):
        command = f"(cd {WIN_WORKTREE} && gh pr merge 1)"
        assert guard.decide(command, WIN_CHECKOUT, own_branch) is not None

    def test_the_folder_of_a_wrapper_ends_with_it(self, guard: ModuleType):
        for command in (
            "env -C .claude/worktrees/x true && gh pr merge 1",
            "env -C .claude/worktrees/x bash <<'X'\ntrue\nX\ngh pr merge 1",
        ):
            assert guard.decide(command, CHECKOUT, own_branch) is None, command

    def test_a_substitution_is_read_to_its_own_parenthesis(self, guard: ModuleType):
        command = 'echo "$( (true); gh pr merge 1)"'
        assert guard.decide(command, WORKTREE, own_branch) is not None

    @pytest.mark.parametrize(
        "command",
        [
            'echo "$(echo ${x%(*})"; gh pr merge 1',
            'echo "$(echo ${x// (/})"; gh pr merge 1',
            'echo "$([[ a =~ (a) ]] && echo)"; gh pr merge 1',
            'echo "$(echo ${x%;(*})"; gh pr merge 1',
            'echo "$(echo ${x%|(*})"; gh pr merge 1',
            'echo "$(echo ${x%&(*})"; gh pr merge 1',
            'echo "$(echo ${x%%;(*})" && git push origin main',
            'echo "$(echo "${x:-";("}")"; gh pr merge 1',
        ],
    )
    def test_a_parenthesis_that_opens_no_subshell_swallows_nothing(
        self, guard: ModuleType, command: str
    ):
        assert guard.decide(command, WORKTREE, own_branch) is not None, command

    def test_eval_moves_the_line_that_calls_it(self, guard: ModuleType):
        command = f"eval 'cd {WIN_WORKTREE}' && gh pr merge 1"
        assert guard.decide(command, WIN_CHECKOUT, own_branch) is not None


#: The places of a word the guard matches where a substitution may be glued to it.
GLUED_TO = {
    "the program": "{s}gh pr merge 1",
    "git as the program": "{s}git push origin main",
    "before a verb": "gh pr {s}merge 1",
    "after a verb": "gh pr merge{s} 1",
    "a git subcommand": "git {s}tag v1",
    "a push option": "git push {s}--tags",
    "the value of an option": "gh api -X {s}POST repos/o/r/issues",
}
#: A line, and the ways it is handed to another shell as text.
HANDED_ON = ["{}", "bash -c '{}'", 'bash -c "{}"', "eval '{}'", "bash <<< '{}'", "echo '{}' | sh"]


class TestASubstitutionGluedToAWord:
    """A substitution may print nothing: the word it is glued to is still that word."""

    @pytest.mark.parametrize("shell", HANDED_ON)
    @pytest.mark.parametrize("substitution", ["$(true)", "`true`"])
    @pytest.mark.parametrize("where", GLUED_TO)
    def test_hides_nothing(self, guard: ModuleType, where: str, substitution: str, shell: str):
        command = shell.format(GLUED_TO[where].format(s=substitution))
        assert guard.decide(command, WORKTREE, own_branch) is not None, command

    @pytest.mark.parametrize(
        "command",
        [
            "$(true) gh pr merge 1",
            "`true` gh pr merge 1",
            "env $(true) gh pr merge 1",
            "gh $(true) pr merge 1",
            "git $(true) push origin main",
        ],
    )
    def test_alone_it_is_no_word(self, guard: ModuleType, command: str):
        assert guard.decide(command, WORKTREE, own_branch) is not None, command

    @pytest.mark.parametrize(
        "command",
        [
            "git -C $(pwd) tag v1",
            "git -C$(pwd) tag v1",
            'git -C"$(pwd)" tag v1',
            "env -C$(pwd) gh pr merge 1",
            "env --chdir=$(pwd) gh pr merge 1",
        ],
    )
    def test_a_folder_glued_to_its_option_stays_unnamed(self, guard: ModuleType, command: str):
        assert guard.decide(command, CHECKOUT, own_branch) is not None, command

    def test_a_branch_that_cannot_be_read_says_so(self, guard: ModuleType):
        reason = guard.decide("git push", WORKTREE, fixed(""))
        assert reason is not None
        assert "could not be read" in reason
        assert "try again" in reason

    def test_the_file_system_is_asked_once_about_a_folder(
        self, guard: ModuleType, monkeypatch: pytest.MonkeyPatch
    ):
        asked: list[str] = []

        def resolved(path: str) -> str:
            asked.append(path)
            return path

        monkeypatch.setattr(guard.os.path, "realpath", resolved)
        assert guard.decide("(" * 30 + "ls" + ")" * 30, CHECKOUT, own_branch) is None
        assert len(asked) == len(set(asked))


# What PowerShell must be refused in a worktree: a command typed there.
POWERSHELL_TYPED = [
    "gh pr merge 1",
    "gh.exe pr merge 1",
    "GH pr comment 1 -b hi",
    "& gh pr merge 1",
    "& 'C:\\Program Files\\GitHub CLI\\gh.exe' pr merge 1",
    '& "$env:ProgramFiles\\GitHub CLI\\gh.exe" pr merge 1',
    ". gh pr merge 1",
    "& \u2018gh\u2019 pr merge 1",
    "g`h pr merge 1",
    "gh `\n  pr `\r\n  merge 1",
    "$x = gh pr merge 1",
    "$null=gh pr merge 1",
    "[string]$x = & gh pr merge 1",
    "git status; gh pr merge 1",
    "git status && gh pr merge 1",
    "git status || gh pr merge 1",
    "gh pr view 1 | Out-Null\ngit push origin main",
    "& { gh pr merge 1 }",
    "1..2 | ForEach-Object { gh pr merge $_ }",
    "if ($true) { gh pr merge 1 }",
    "if($true){gh pr merge 1}",
    "(gh pr merge 1)",
    "Write-Output $(gh pr merge 1)",
    'Write-Output "$(gh pr merge 1)"',
    'Write-Output @"\n$(gh pr merge 1)\n"@',
    "@(gh pr merge 1)",
    "@{ a = gh pr merge 1 }",
    "return gh pr merge 1",
    "function f { gh pr merge 1 }; f",
    "gh pr merge 1 2>&1",
    "gh pr merge 1 > log.txt",
    "git push origin main",
    "git.exe push --tags",
    "git push --force",
    "git tag v1",
    "git -c alias.p=push p",
    "gh api -X POST repos/o/r/issues",
    "gh release create v1",
    "<# note #> gh pr merge 1",
    # Syntax where no `;` separates the command from what comes before it.
    "foreach ($x in gh pr merge 1) { $x }",
    "if ($true) {} gh pr merge 1",
    "if($true){}else{} gh pr merge 1",
    "function f { param($a) gh pr merge 1 }; f",
    "@'  \nit's\n'@\ngh pr merge 1",
    "$x[ 0 ] = & 'C:\\Program Files\\GitHub CLI\\gh.exe' pr merge 1",
    "do { } while ($false) gh pr merge 1",
    "$x = (1)#don't\ngh pr merge 1",
    "Write-Output 'a'#'\ngh pr merge 1\n#'",
]

# What PowerShell fills in may not decide what a command does.
POWERSHELL_FILLED_IN = [
    "gh pr $verb 1",
    "gh pr $()merge 1",
    "gh pr mer$()ge 1",
    "gh $() pr merge 1",
    "git push $()--tags",
    "gh $command",
    "gh @args",
    "gh @('pr', 'merge', '1')",
    "gh (Get-Verb) merge",
    "git $subcommand",
    "git @args",
    "git push $remote",
    "git push @args",
    "git push origin $branch",
    "git push origin (git branch --show-current)",
    "git config $key value",
    "gh api -X $method repos/o/r/issues",
    "gh api graphql -f query=$query",
    "gh api $arguments",
    "gh --% pr view 1",
    "git --% push",
]

# A command run indirectly, or written to be run.
POWERSHELL_INDIRECT = [
    "iex 'gh pr merge 1'",
    'Invoke-Expression "git push origin main"',
    "$c = 'gh pr merge 1'; iex $c",
    "'gh pr merge 1' | Invoke-Expression",
    "& $gh pr merge 1",
    "$g = 'git'; & $g push origin main",
    "&('g' + 'h') pr merge 1; Write-Output gh",
    "Start-Process gh -ArgumentList 'pr merge 1'",
    "saps git 'push origin main'",
    "pwsh -c 'gh pr merge 1'",
    'powershell -NoProfile -Command "git push origin main"',
    "cmd /c gh pr merge 1",
    "bash -c 'gh pr merge 1'",
    "'gh pr merge 1' | pwsh -",
    "Set-Alias g gh; g pr merge 1",
    "New-Alias -Name p -Value git; p push origin main",
    "Set-Content x.ps1 'gh pr merge 1'; ./x.ps1",
    "'git push origin main' | Out-File x.ps1",
    "[ScriptBlock]::Create('gh pr merge 1').Invoke()",
    "$ExecutionContext.InvokeCommand.InvokeScript('gh pr merge 1')",
    "[Diagnostics.Process]::Start('gh', 'pr merge 1')",
    "& (Get-Command gh) pr merge 1",
    "pwsh -EncodedCommand ZwBoAA==",
    "powershell -enc ZwBoAA==",
    "pwsh -e ZwBoAA==",
    "pwsh -EncodedCommand:ZwBoAA==",
    "cmd /c powershell -enc ZwBoAA==",
    'cmd /c "powershell.exe -e ZwBoAA=="',
    "Start-Process pwsh '-enc ZwBoAA=='",
    "Start-Process -FilePath pwsh -ArgumentList '-NoProfile', '-ec', 'ZwBoAA=='",
]

# Everyday lines that must still pass in a worktree.
POWERSHELL_ALLOWED = [
    "Get-ChildItem -Recurse -Filter *.py",
    "Get-ChildItem | Where-Object { $_.Length -gt 0 } | Select-Object -First 3 Name, Length",
    "gh pr view 727",
    "gh pr view 727 --json state,title | ConvertFrom-Json",
    "$pr = gh pr view $number --json state | ConvertFrom-Json; $pr.state",
    "gh pr checks 727",
    "gh run view --log-failed 2>&1 | Select-String FAILED",
    "gh api repos/o/r/pulls/1 --jq '.state'",
    'gh api "repos/$repo/pulls"',
    "gh pr merge --help",
    "git status",
    "git log --oneline -5 > log.txt",
    "git log '@{u}..'",
    "git diff origin/main...HEAD",
    "git -C $folder status",
    "git config --get $key",
    "git tag --list 'v*'",
    "git push",
    "git push -u origin HEAD",
    "git push --force-with-lease origin claude/task-1a2b3c 2>&1",
    "git commit -m 'Say why gh pr merge and git push to main are refused'",
    "git commit -m @'\nGuard\n\ngh pr merge 1 is refused\n'@",
    "Get-Content docs\\maintainer\\agents.md | Select-String 'gh pr merge'",
    "rg 'git push' docs",
    "Write-Output 'git push origin main'",
    "Write-Output @'\n$(gh pr merge 1)\n'@",
    "# gh pr merge 1",
    "<# git push origin main #> git status",
    "Test-Path .git; Get-Command gh",
    "uv run pytest tests/test_agent_guard.py",
    "git status; uv run pytest",
    "gh pr view 1; npm test",
    "$env:NO_COLOR = '1'; git status",
    "pwsh -ExecutionPolicy Bypass -File build.ps1",
    "Set-Location docs; Get-ChildItem",
    "foreach ($pr in gh pr list --json number) { $pr }",
    "if($LASTEXITCODE){ Write-Output 'failed' }else{ git status }",
    "if (!(Test-Path docs)) { git status }",
    "try { gh pr view 1 } catch [System.Exception] { Write-Warning $_ }",
    "git stash list; Get-Date",
    # An option like `-e` where no PowerShell is started, or one that is not it where it is.
    "python -E -s build.py",
    "docker run -e SHELL=pwsh image",
    "rg -e 'pwsh -enc' docs",
    "git commit -m 'Refuse pwsh -enc behind cmd'",
    "pwsh -File build.ps1 -Encoding utf8",
    "Start-Process pwsh -ArgumentList '-ExecutionPolicy', 'Bypass', '-File', 'x.ps1'",
]


class TestPowerShell:
    @pytest.mark.parametrize(
        "command", POWERSHELL_TYPED + POWERSHELL_FILLED_IN + POWERSHELL_INDIRECT
    )
    def test_refused_in_a_worktree(self, guard: ModuleType, command: str):
        assert guard.decide_powershell(command, WORKTREE, own_branch) is not None, command
        assert guard.decide_powershell(command, WIN_WORKTREE, own_branch) is not None, command

    @pytest.mark.parametrize("command", POWERSHELL_ALLOWED)
    def test_allowed_in_a_worktree(self, guard: ModuleType, command: str):
        assert guard.decide_powershell(command, WORKTREE, own_branch) is None, command
        assert guard.decide_powershell(command, WIN_WORKTREE, own_branch) is None, command

    @pytest.mark.parametrize("command", POWERSHELL_TYPED + POWERSHELL_INDIRECT)
    def test_the_checkout_is_not_guarded(self, guard: ModuleType, command: str):
        assert guard.decide_powershell(command, WIN_CHECKOUT, fixed("main")) is None, command

    def test_always_guards_the_checkout_too(self, guard: ModuleType):
        refused = guard.decide_powershell("gh pr merge 1", CHECKOUT, own_branch, always=True)
        assert refused is not None

    @pytest.mark.parametrize(
        "command",
        [
            "Set-Location .claude\\worktrees\\x; gh pr merge 1",
            "cd 'D:\\work\\scenet\\.claude\\worktrees\\x'; gh pr merge 1",
            "Push-Location -Path D:/work/scenet/.claude/worktrees/x && git push origin main",
            "sl $worktree; gh pr merge 1",
            "chdir .claude\\work*; gh pr merge 1",
            "pushd .claude/worktrees/x; popd; gh pr merge 1",
            "cd..; gh pr merge 1",
            "cd .claude/worktrees/x; cd D:/work/scenet; gh pr merge 1",
            "cd .claude/worktrees/x; iex 'gh pr merge 1'",
            "git -C .claude/worktrees/x tag v1",
            "git -C $worktree tag v1",
        ],
    )
    def test_a_command_in_a_worktree_is_guarded_from_the_checkout(
        self, guard: ModuleType, command: str
    ):
        assert guard.decide_powershell(command, WIN_CHECKOUT, own_branch) is not None, command

    @pytest.mark.parametrize(
        "command", ["cd docs; gh pr merge 1", "Get-ChildItem .claude/worktrees; gh pr merge 1"]
    )
    def test_naming_a_worktree_is_not_running_there(self, guard: ModuleType, command: str):
        assert guard.decide_powershell(command, WIN_CHECKOUT, fixed("main")) is None, command

    def test_the_branch_is_read_in_the_folder_named(self, guard: ModuleType):
        other = "D:/work/scenet/.claude/worktrees/other"
        push = "git push origin claude/task-1a2b3c"
        branch = branch_in(other)
        assert guard.decide_powershell(f"cd '{other}'; {push}", WIN_WORKTREE, branch) is None
        assert guard.decide_powershell(push, WIN_WORKTREE, branch) is not None

    def test_a_refusal_is_a_deny_decision(self):
        call = {"command": "gh pr merge 1"}
        done = TestAsAHook().run({"tool_name": "PowerShell", "cwd": WORKTREE, "tool_input": call})
        assert json.loads(done.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"


class TestAsAHook:
    def run(self, event: dict[str, object]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(  # noqa: S603 -- this interpreter, the hook, literal arguments
            [sys.executable, str(HOOK)],
            input=json.dumps(event),
            capture_output=True,
            text=True,
            check=False,
        )

    def run_bytes(self, stdin: bytes) -> "subprocess.CompletedProcess[bytes]":
        """The hook fed bytes, on a machine whose own code page is not UTF-8."""
        env = {**os.environ, "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"}
        return subprocess.run(  # noqa: S603 -- this interpreter, the hook, literal arguments
            [sys.executable, str(HOOK)], input=stdin, capture_output=True, check=False, env=env
        )

    @pytest.mark.parametrize(
        "command",
        [
            "& \u2018gh\u2019 pr merge 1",
            "git commit -m \u201cIt's done\u201d; git push origin main",
        ],
        ids=["a quoted program", "a quoted message"],
    )
    def test_the_event_is_read_as_utf_8(self, command: str):
        call = {"tool_name": "PowerShell", "cwd": WORKTREE, "tool_input": {"command": command}}
        done = self.run_bytes(json.dumps(call, ensure_ascii=False).encode("utf-8"))
        assert done.returncode == 0, done.stderr
        assert json.loads(done.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"

    def test_a_byte_that_is_not_utf_8_does_not_switch_the_guard_off(self):
        call = {"tool_name": "Bash", "cwd": WORKTREE, "tool_input": {"command": "gh pr merge 1 #?"}}
        done = self.run_bytes(json.dumps(call).encode("utf-8").replace(b"#?", b"#\xe9"))
        assert done.returncode == 0, done.stderr
        assert json.loads(done.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"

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

    @pytest.mark.parametrize(
        "command",
        ["cd a\0b && git push origin main", "echo " + "$(" * 2000 + ")" * 2000],
        ids=["a NUL in a folder", "too deeply nested"],
    )
    def test_a_command_that_breaks_the_guard_is_refused_in_a_worktree(self, command: str):
        done = self.run({"tool_name": "Bash", "cwd": WORKTREE, "tool_input": {"command": command}})
        assert done.returncode == 0, done.stderr
        assert json.loads(done.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"

    def test_what_breaks_it_in_the_checkout_is_left_alone(self):
        command = "echo " + "$(" * 2000 + ")" * 2000
        done = self.run({"tool_name": "Bash", "cwd": CHECKOUT, "tool_input": {"command": command}})
        assert (done.returncode, done.stdout) == (0, ""), done.stderr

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
        assert all(entry["matcher"] == "Bash|PowerShell" for entry in hooks)
        # A project deny rule cannot be overridden from a lower scope, and the guard must not
        # refuse the maintainer's own tags and pushes: the hook is the only rule.
        assert "permissions" not in settings
        assert all("for p in python3 python;" in command for command in commands)
