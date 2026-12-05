#!/usr/bin/env python3
"""PreToolUse hook for Bash: refuse the public or irreversible actions an agent may not take.

Reads the hook's JSON on stdin. Prints a deny decision, or nothing, which means no opinion: the
normal permission rules apply. Standard library only, so it costs no model tokens and needs no
environment.

It acts only inside a session's worktree (`.claude/worktrees/` in the working directory, or in
the command). In a maintainer's own checkout it has no opinion, so a maintainer can still comment,
tag, release and merge. In a worktree it refuses:

- comments, reviews, closing a pull request, changing issues or labels, releases;
- tags, and pushing tags;
- pushing to `main`, to a branch that is not the session's own (`claude/*`), or a plain force
  push (`--force-with-lease` is fine);
- GitHub API calls that write (`gh api` with a body or a method other than GET; a GraphQL query
  is a read, a GraphQL mutation is not);
- `gh pr merge`: only a maintainer, or the orchestrator in the main checkout, merges.

This is a guardrail against mistakes, not a sandbox: a command built out of a string the hook
cannot read (`bash -c "$(...)"`) passes. Anyone changing this file changes what runs on every
agent's machine, so a reviewer reads it line by line.
"""

import json
import re
import shlex
import subprocess
import sys
from collections.abc import Callable

WORKTREES = ".claude/worktrees/"
OWN_BRANCH_PREFIX = "claude/"
PROTECTED = ("main", "master")

#: `gh <group> <verb>` pairs that are public or irreversible, and what to call them.
GH_VERBS: dict[tuple[str, str], str] = {
    ("pr", "comment"): "public comment",
    ("issue", "comment"): "public comment",
    ("pr", "review"): "public review",
    ("pr", "close"): "closing a PR",
    ("pr", "merge"): "merge (only a maintainer, or the orchestrator, merges)",
    **{
        ("issue", verb): "issue change"
        for verb in ("create", "close", "reopen", "edit", "delete", "transfer", "lock", "unlock")
    },
    **{
        ("release", verb): "release"
        for verb in ("create", "edit", "delete", "upload", "delete-asset")
    },
    **{("label", verb): "label change" for verb in ("create", "edit", "delete", "clone")},
}

#: `gh` options that take a value, so the value is not a word of the command.
GH_VALUE_OPTIONS = {"-R", "--repo", "--hostname"}
WRITE_METHODS = {"POST", "PATCH", "PUT", "DELETE"}
BODY_OPTIONS = {"-f", "-F", "--field", "--raw-field", "--input"}
SEPARATORS = re.compile(r"&&|\|\||[;|\n]")


def segments(command: str) -> "list[list[str]]":
    """The simple commands of a command line, each as words, with `cd` and assignments left in."""
    found: list[list[str]] = []
    for piece in SEPARATORS.split(command):
        try:
            words = shlex.split(piece)
        except ValueError:
            words = piece.split()
        while words and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", words[0]):
            words = words[1:]
        if words:
            found.append(words)
    return found


def gh_words(words: "list[str]") -> "list[str]":
    """The words of a `gh` command that are not options or their values."""
    plain: list[str] = []
    skip = False
    for word in words[1:]:
        if skip:
            skip = False
        elif word in GH_VALUE_OPTIONS:
            skip = True
        elif not word.startswith("-"):
            plain.append(word)
    return plain


def option_value(words: "list[str]", names: "set[str]") -> "str | None":
    """The value of the first of `names` among `words`, as `-X POST` or `--method=POST`."""
    for index, word in enumerate(words):
        if word in names and index + 1 < len(words):
            return words[index + 1]
        for name in names:
            if name.startswith("--") and word.startswith(name + "="):
                return word.split("=", 1)[1]
    return None


def api_write(words: "list[str]") -> "str | None":
    """Why a `gh api` call writes, or None if it only reads."""
    method = (option_value(words, {"-X", "--method"}) or "").upper()
    if method in WRITE_METHODS:
        return "GitHub API write"
    if "graphql" in words:
        # `-f query=...` is how every GraphQL call is made, a read included.
        if any(re.search(r"\bmutation\b", word, re.IGNORECASE) for word in words):
            return "graphql mutation (a GitHub API write)"
        return None
    if method == "GET":
        return None
    if any(word in BODY_OPTIONS or word.startswith(("--field=", "--raw-field=")) for word in words):
        return "GitHub API write (a body implies POST)"
    return None


def push_problem(words: "list[str]", current_branch: "Callable[[], str]") -> "str | None":
    """Why a `git push` is refused, or None."""
    flags = [word for word in words[2:] if word.startswith("-")]
    positional = [word for word in words[2:] if not word.startswith("-")]
    if "--tags" in flags:
        return "pushing tags"
    if "-f" in flags or "--force" in flags:
        return "plain force push (use --force-with-lease)"
    refspecs = positional[1:]
    destinations: list[str] = []
    for refspec in refspecs:
        destination = refspec.split(":", 1)[1] if ":" in refspec else refspec
        if destination in ("", "HEAD"):
            destination = current_branch()
        destinations.append(destination.removeprefix("refs/heads/").removeprefix("+"))
    if not destinations:
        destinations = [current_branch()]
    for destination in destinations:
        if destination in PROTECTED:
            return "push to main"
        if not destination.startswith(OWN_BRANCH_PREFIX):
            return f"push to a branch that is not your own ({OWN_BRANCH_PREFIX}* only)"
    return None


def problem(words: "list[str]", current_branch: "Callable[[], str]") -> "str | None":
    """Why one simple command is refused, or None."""
    if words[0] == "gh":
        plain = gh_words(words)
        if plain[:1] == ["api"]:
            return api_write(words)
        reason = GH_VERBS.get((plain[0], plain[1])) if len(plain) > 1 else None
        if reason is not None and plain[:2] != ["release", "list"]:
            return reason
    if words[0] == "git" and len(words) > 1:
        if words[1] == "push":
            return push_problem(words, current_branch)
        if words[1] == "tag":
            rest = [word for word in words[2:] if not word.startswith("-")]
            listing = any(
                word in ("-l", "--list", "--contains", "--merged", "-n") for word in words
            )
            if rest and not listing:
                return "tag (the maintainer's call)"
            if any(word in ("-a", "-s", "-d", "-f", "--annotate", "--delete") for word in words):
                return "tag (the maintainer's call)"
    return None


def decide(command: str, cwd: str, current_branch: "Callable[[], str]") -> "str | None":
    """The reason the command is refused, or None for no opinion."""
    if WORKTREES not in cwd and WORKTREES not in command:
        return None
    for words in segments(command):
        reason = problem(words, current_branch)
        if reason is not None:
            return reason
    return None


def git_branch(cwd: str) -> str:
    """The checked-out branch, or an empty string when it cannot be read."""
    try:
        done = subprocess.run(
            ["git", "branch", "--show-current"],  # noqa: S607 -- git, found on PATH
            cwd=cwd or None,
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout.strip()


def main() -> int:
    """Read the hook event on stdin; print a deny decision, or nothing for no opinion."""
    try:
        event = json.load(sys.stdin)
        command = str(event["tool_input"]["command"])
        cwd = str(event.get("cwd", ""))
        tool = event["tool_name"]
    except (ValueError, KeyError, TypeError):
        return 0  # unreadable input never blocks work
    if tool != "Bash":
        return 0
    reason = decide(command, cwd, lambda: git_branch(cwd))
    if reason is not None:
        message = (
            f"Scenet guard: {reason} is not allowed in an agent's session. "
            "Put it in your report and let the maintainer or orchestrator decide."
        )
        output = {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": message,
            }
        }
        print(json.dumps(output))
    return 0


if __name__ == "__main__":
    sys.exit(main())
