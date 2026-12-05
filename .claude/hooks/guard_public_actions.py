#!/usr/bin/env python3
"""PreToolUse hook for Bash: refuse the public or irreversible actions an agent may not take.

Reads the hook's JSON on stdin. Prints a deny decision, or nothing, which means no opinion: the
normal permission rules apply. Standard library only, so it costs no model tokens and needs no
environment.

It acts only inside a session's worktree (`.claude/worktrees/` in the working directory, or
named in the command), unless started with `--always`, as the read-only advisors are. Anywhere
else it has no opinion, so a maintainer's own checkout is never refused by it.

In a worktree it refuses:

- comments, reviews, closing a pull request, changing issues, labels, releases, the repository,
  its secrets or variables, a `gh` alias, or cancelling a run;
- tags, and pushing tags;
- pushing to anything but the branch the worktree has checked out (which must be `claude/*`):
  `main`, another session's branch, `--all`, `--mirror`, `--prune`, deleting a branch, and any
  force push but `--force-with-lease`;
- `gh api` calls that write, and GraphQL it cannot read (a query is a read, a mutation is not);
- `gh pr merge`: only a maintainer, or an orchestrator in the main checkout, merges.

It reads the command the way a shell does: quotes and heredocs are text, and a command is seen
through `env`, `time`, `sudo`, a subshell, `$(...)`, backticks and `bash -c '...'`. It is a
guardrail against mistakes, not a sandbox: a command assembled where it cannot read it, such as
`bash -c "$(...)"` or a script it runs, passes. It fails open: input it cannot parse blocks
nothing. Anyone changing this file changes what runs on every agent's machine, so a reviewer
reads it line by line.
"""

import json
import posixpath
import re
import subprocess
import sys
from collections.abc import Callable

WORKTREES = ".claude/worktrees/"
OWN_BRANCH_PREFIX = "claude/"
PROTECTED = ("main", "master")
MAX_DEPTH = 5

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
    **{
        ("repo", verb): "repository change"
        for verb in ("delete", "edit", "archive", "unarchive", "rename", "create", "deploy-key")
    },
    **{("secret", verb): "secret or variable change" for verb in ("set", "delete", "remove")},
    **{("variable", verb): "secret or variable change" for verb in ("set", "delete")},
    **{("alias", verb): "alias (it can hide a forbidden command)" for verb in ("set", "import")},
    **{("run", verb): "workflow run change" for verb in ("cancel", "delete")},
}

#: `gh` options that take a value, so the value is not a word of the command.
GH_VALUE_OPTIONS = {"-R", "--repo", "--hostname"}
#: `gh api` options that take a value in the next word.
API_VALUE_OPTIONS = {
    "-X", "--method", "-H", "--header", "-f", "-F", "--field", "--raw-field", "--input",
    "--jq", "-q", "--template", "-t", "--cache", "-p", "--preview", "--hostname",
}  # fmt: skip
WRITE_METHODS = {"POST", "PATCH", "PUT", "DELETE"}
#: `git` options before the subcommand that take a value in the next word.
GIT_VALUE_OPTIONS = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--super-prefix"}
#: `git push` options that take a value in the next word.
PUSH_VALUE_OPTIONS = {"-o", "--push-option", "--repo", "--receive-pack", "--exec"}
#: Words that run the command after them.
WRAPPERS = {"command", "builtin", "time", "nohup", "sudo", "exec", "nice", "xargs", "doas"}
SHELLS = {"bash", "sh", "zsh", "dash", "ksh"}
LISTING_TAG_OPTIONS = {
    "-l", "--list", "--contains", "--no-contains", "--merged", "--no-merged", "--points-at", "-n",
}  # fmt: skip


class _Scanner:
    """Read a command line as a shell would, to the simple commands in it.

    Quotes and escapes make words, heredoc bodies are skipped, and a command substitution
    (`$(...)` or backticks) is read as commands of its own, in place.
    """

    def __init__(self, text: str) -> None:
        self.text = text
        self.pos = 0
        self.segments: list[list[str]] = []

    def commands(self) -> "list[list[str]]":
        """Every simple command in the text, nested ones included."""
        self._run(closing=False)
        return self.segments

    def _peek(self, offset: int = 0) -> str:
        index = self.pos + offset
        return self.text[index] if index < len(self.text) else ""

    def _skip_heredoc_bodies(self, pending: "list[tuple[str, bool]]") -> None:
        for delimiter, strip_tabs in pending:
            while self.pos < len(self.text):
                end = self.text.find("\n", self.pos)
                line = self.text[self.pos : len(self.text) if end < 0 else end]
                self.pos = len(self.text) if end < 0 else end + 1
                if (line.lstrip("\t") if strip_tabs else line) == delimiter:
                    break
        pending.clear()

    def _read_delimiter(self) -> str:
        while self._peek() in (" ", "\t"):
            self.pos += 1
        delimiter = ""
        quote = ""
        while self.pos < len(self.text):
            char = self._peek()
            if quote:
                if char == quote:
                    quote = ""
                else:
                    delimiter += char
            elif char in ("'", '"'):
                quote = char
            elif char in " \t\n;|&()<>":
                break
            elif char == "\\":
                pass
            else:
                delimiter += char
            self.pos += 1
        return delimiter

    def _double_quoted(self) -> str:
        """The text inside `"..."`; a command substitution in it is read as commands."""
        self.pos += 1
        out = ""
        while self.pos < len(self.text):
            char = self._peek()
            if char == '"':
                self.pos += 1
                break
            if char == "\\" and self._peek(1):
                out += self._peek(1)
                self.pos += 2
            elif char == "$" and self._peek(1) == "(":
                self.pos += 2
                self._run(closing=True)
            elif char == "`":
                self._backticks()
            else:
                out += char
                self.pos += 1
        return out

    def _backticks(self) -> None:
        end = self.text.find("`", self.pos + 1)
        stop = len(self.text) if end < 0 else end
        self.segments.extend(_Scanner(self.text[self.pos + 1 : stop]).commands())
        self.pos = stop + 1

    def _run(self, *, closing: bool) -> None:  # noqa: PLR0912, PLR0915 -- a lexer
        segment: list[str] = []
        word = ""
        in_word = False
        pending: list[tuple[str, bool]] = []

        def end_word() -> None:
            nonlocal word, in_word
            if in_word:
                segment.append(word)
            word, in_word = "", False

        def end_segment() -> None:
            nonlocal segment
            end_word()
            if segment:
                self.segments.append(segment)
            segment = []

        while self.pos < len(self.text):
            char = self._peek()
            if char in " \t":
                end_word()
            elif char == "\n":
                end_segment()
                self.pos += 1
                self._skip_heredoc_bodies(pending)
                continue
            elif char == "#" and not in_word:
                end = self.text.find("\n", self.pos)
                self.pos = len(self.text) if end < 0 else end
                continue
            elif char in ";|":
                end_segment()
            elif char == "&" and (
                self.text[self.pos - 1 : self.pos] in ("<", ">") or self._peek(1) == ">"
            ):
                word, in_word = word + char, True  # a redirection such as `2>&1`, not a separator
            elif char in {"&", "("}:
                end_segment()
            elif char == ")":
                end_segment()
                if closing:
                    self.pos += 1
                    return
            elif char in "{}" and not in_word and self._peek(1) in (" ", "\t", "\n", ";", ""):
                end_segment()  # a command group's braces
            elif char == "\\":
                if self._peek(1) != "\n":
                    word, in_word = word + self._peek(1), True
                self.pos += 2
                continue
            elif char == "'":
                end = self.text.find("'", self.pos + 1)
                stop = len(self.text) if end < 0 else end
                word, in_word = word + self.text[self.pos + 1 : stop], True
                self.pos = stop + 1
                continue
            elif char == '"':
                word, in_word = word + self._double_quoted(), True
                continue
            elif char == "$" and self._peek(1) == "(":
                self.pos += 2
                self._run(closing=True)
                in_word = True
                continue
            elif char == "`":
                self._backticks()
                in_word = True
                continue
            elif char == "<" and self.text.startswith("<<", self.pos) and self._peek(2) != "<":
                self.pos += 2
                strip_tabs = self._peek() == "-"
                self.pos += strip_tabs
                pending.append((self._read_delimiter(), strip_tabs))
                continue
            else:
                word, in_word = word + char, True
            self.pos += 1
        end_segment()


def commands(text: str) -> "list[list[str]]":
    """The simple commands of a command line, each as its words."""
    return _Scanner(text).commands()


def unwrap(words: "list[str]") -> "list[str]":
    """The command itself: without assignments, and without `env`, `time`, `sudo` and the like."""
    words = list(words)
    while words:
        if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", words[0]):
            words = words[1:]
            continue
        name = re.split(r"[\\/]", words[0])[-1]
        if name == "env":
            words = words[1:]
            while words and (words[0].startswith("-") or "=" in words[0]):
                skipped = 2 if words[0] in ("-u", "-C", "-S") else 1
                words = words[skipped:]
        elif name in WRAPPERS:
            words = words[1:]
            while words and words[0].startswith("-"):
                words = words[2:] if name == "nice" and words[0] == "-n" else words[1:]
        else:
            return [name, *words[1:]]
    return []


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


def api_method(words: "list[str]") -> str:
    """The HTTP method a `gh api` call names, upper-cased, or an empty string."""
    for index, word in enumerate(words):
        if word in ("-X", "--method") and index + 1 < len(words):
            return words[index + 1].upper()
        if word.startswith("--method="):
            return word.split("=", 1)[1].upper()
        if word.startswith("-X") and len(word) > 2:
            return word[2:].upper()
    return ""


def api_has_body(words: "list[str]") -> bool:
    """Whether a `gh api` call carries fields or an input file, which make it a POST."""
    for word in words:
        if word in ("-f", "-F", "--field", "--raw-field", "--input"):
            return True
        if word.startswith(("--field=", "--raw-field=", "--input=")):
            return True
        if re.match(r"-[fF]\S", word):
            return True
    return False


def api_endpoint(words: "list[str]") -> str:
    """The endpoint of a `gh api` call: its first word that is not an option or a value."""
    skip = False
    for word in words[1:]:
        if skip:
            skip = False
        elif word in API_VALUE_OPTIONS:
            skip = True
        elif not word.startswith("-"):
            return word
    return ""


def api_problem(words: "list[str]") -> "str | None":  # noqa: PLR0911 -- one reason each
    """Why a `gh api` call is refused, or None if it only reads."""
    method = api_method(words)
    if method in WRITE_METHODS:
        return "GitHub API write"
    if api_endpoint(words).strip("/") == "graphql":
        # `-f query=...` is how every GraphQL call is made, a read included.
        if "--input" in words or any(word.startswith("--input=") for word in words):
            return (
                "graphql query read from a file (it cannot be checked, so it is a GitHub API write)"
            )
        if any(re.search(r"\w=@", word) for word in words):
            return (
                "graphql query read from a file (it cannot be checked, so it is a GitHub API write)"
            )
        if any(re.search(r"\bmutation\b", word, re.IGNORECASE) for word in words):
            return "graphql mutation (a GitHub API write)"
        return None
    if method == "GET":
        return None
    if api_has_body(words):
        return "GitHub API write (a body implies POST)"
    return None


def git_parts(words: "list[str]") -> "tuple[str, list[str], str, str | None]":
    """Split `git [options] <subcommand> <args>`.

    Returns the subcommand, its arguments, the `-C` directory, and a reason to refuse.
    """
    directory = ""
    index = 1
    while index < len(words) and words[index].startswith("-"):
        option = words[index]
        if option in GIT_VALUE_OPTIONS and index + 1 < len(words):
            value = words[index + 1]
            if option == "-C":
                directory = value
            if option == "-c" and value.lower().startswith("alias."):
                return "", [], directory, "git alias (it can hide a forbidden command)"
            index += 2
        else:
            index += 1
    if index >= len(words):
        return "", [], directory, None
    return words[index], words[index + 1 :], directory, None


def push_problem(args: "list[str]", branch: str) -> "str | None":  # noqa: PLR0911, PLR0912
    """Why a `git push` with these arguments is refused, or None (`branch` is checked out)."""
    positional: list[str] = []
    skip = False
    for arg in args:
        if skip:
            skip = False
        elif arg in PUSH_VALUE_OPTIONS:
            skip = True
        elif arg in ("--tags", "--follow-tags"):
            return "pushing tags"
        elif arg == "--all":
            return "push --all"
        elif arg == "--mirror":
            return "push --mirror (it deletes remote branches)"
        elif arg == "--prune":
            return "push --prune (it deletes remote branches)"
        elif arg in ("--delete", "-d"):
            return "deleting a remote branch"
        elif arg == "--force":
            return "plain force push (use --force-with-lease)"
        elif arg.startswith("--"):
            continue
        elif arg.startswith("-"):
            if "f" in arg[1:] and not arg.startswith("-o"):
                return "plain force push (use --force-with-lease)"
            if "d" in arg[1:] and not arg.startswith("-o"):
                return "deleting a remote branch"
        else:
            positional.append(arg)
    refspecs = positional[1:] or ["HEAD"]
    for refspec in refspecs:
        if refspec.startswith("+"):
            return "plain force push (a + refspec; use --force-with-lease)"
        source, _, destination = refspec.partition(":")
        if ":" in refspec:
            if not source:
                return "deleting a remote branch"
        else:
            destination = source
        destination = destination.removeprefix("refs/heads/")
        if destination == "HEAD":
            destination = branch
        if destination in PROTECTED or branch in PROTECTED:
            return "push to main"
        if not branch.startswith(OWN_BRANCH_PREFIX) or destination != branch:
            return "push to a branch that is not the session's own (the one checked out, claude/*)"
    return None


def tag_problem(args: "list[str]") -> "str | None":
    """Why a `git tag` with these arguments is refused: anything but listing."""
    if any(arg in LISTING_TAG_OPTIONS for arg in args):
        return None
    if any(not arg.startswith("-") for arg in args) or any(
        arg in ("-d", "-a", "-s", "-f") for arg in args
    ):
        return "tag (the maintainer's call)"
    return None


def problem(  # noqa: PLR0911 -- one reason each
    words: "list[str]", cwd: str, current_branch: "Callable[[str], str]", depth: int
) -> "str | None":
    """Why one simple command is refused, or None."""
    words = unwrap(words)
    if not words:
        return None
    name = words[0]
    if depth > MAX_DEPTH:
        return "a command nested too deeply to read"
    if name in SHELLS or name == "eval":
        nested = [
            words[i + 1]
            for i, w in enumerate(words[:-1])
            if name != "eval" and re.fullmatch(r"-[a-z]*c[a-z]*", w)
        ]
        if name == "eval":
            nested = [" ".join(words[1:])]
        return next(
            (r for text in nested if (r := check(text, cwd, current_branch, depth + 1))), None
        )
    if name == "gh":
        plain = gh_words(words)
        if plain[:1] == ["api"]:
            return api_problem(words[words.index("api") :])
        return GH_VERBS.get((plain[0], plain[1])) if len(plain) > 1 else None
    if name == "git":
        subcommand, args, directory, refusal = git_parts(words)
        if refusal is not None:
            return refusal
        where = posixpath.normpath(posixpath.join(cwd, directory)) if directory else cwd
        if subcommand == "push":
            return push_problem(args, current_branch(where))
        if subcommand == "tag":
            return tag_problem(args)
    return None


def check(
    command: str, cwd: str, current_branch: "Callable[[str], str]", depth: int = 0
) -> "str | None":
    """The reason a command is refused, or None. Follows `cd` through the line."""
    for words in commands(command):
        reason = problem(words, cwd, current_branch, depth)
        if reason is not None:
            return reason
        plain = unwrap(words)
        if plain[:1] == ["cd"] and len(plain) > 1 and not plain[1].startswith(("-", "~", "$")):
            cwd = posixpath.normpath(posixpath.join(cwd, plain[1]))
    return None


def decide(
    command: str, cwd: str, current_branch: "Callable[[str], str]", *, always: bool = False
) -> "str | None":
    """The reason the command is refused, or None for no opinion.

    `always` guards outside a worktree too: the read-only advisors run it, wherever they are
    spawned from.
    """
    cwd = cwd.replace("\\", "/")
    if not always and WORKTREES not in cwd and WORKTREES not in command.replace("\\", "/"):
        return None
    return check(command, cwd, current_branch)


def git_branch(directory: str) -> str:
    """The branch checked out in `directory`, or an empty string when it cannot be read."""
    try:
        done = subprocess.run(
            ["git", "branch", "--show-current"],  # noqa: S607 -- git, found on PATH
            cwd=directory or None,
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
    except (ValueError, KeyError, TypeError, AttributeError):
        return 0  # unreadable input never blocks work
    if tool != "Bash":
        return 0
    reason = decide(command, cwd, git_branch, always="--always" in sys.argv[1:])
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
