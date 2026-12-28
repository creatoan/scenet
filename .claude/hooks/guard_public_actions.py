#!/usr/bin/env python3
"""PreToolUse hook for Bash and PowerShell: refuse public or irreversible actions of an agent.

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
`bash -c "$(...)"` or a script it runs, passes. It fails open on input that is not a hook event;
a command it fails to read is refused where the session is guarded. Anyone changing this file
changes what runs on every agent's machine, so a reviewer reads it line by line.

It follows `cd`, `pushd`, `env -C` and `git -C` to the folder a command runs in. In a session
whose directory is a Windows one, `D:/x`, `d:/x`, the same with backslashes and Git Bash's `/d/x`
are one folder. A folder it cannot name, because the shell rewrites the word first (`$X`,
`$(...)`, `~`, a glob), is judged as inside a worktree, and leaving a worktree in a subshell, a
pipeline or a nested shell does not count once that shell is over.

A PowerShell command has a reader of its own, which refuses what it cannot follow:
see `decide_powershell`.

Not covered:

- a `cd` that did not run (after `||`, in a branch not taken, in a function's body, to a folder
  that is not there) is followed as if it had;
- a `cd` inside a group that is in a pipeline or in the background is followed;
- `CDPATH=... cd x`;
- a command hidden in double quotes behind `<(`, `a=(` or `case`, which would take real tracking
  of parentheses.
"""

import functools
import itertools
import json
import os
import posixpath
import re
import subprocess
import sys
from collections.abc import Callable, Iterator
from pathlib import PurePath

#: A session's worktree in a path, in any letter case; Win32 drops a name's trailing dots.
WORKTREES = re.compile(r"\.claude\.*/worktrees\.*/", re.IGNORECASE)
DRIVE = re.compile(r"[A-Za-z]:")
#: Git Bash's spelling of a drive: `/d/x` is `D:/x`.
MSYS_DRIVE = re.compile(r"/([A-Za-z])(?:/+|$)")
#: The `?` and `.` device prefixes of a Win32 path, with forward slashes.
DEVICE_PREFIX = re.compile(r"//[?.]/(UNC/)?", re.IGNORECASE)
#: Unquoted, these make the shell rewrite a word (a leading `~` too).
EXPANDING = "$*?[{"
#: The builtins that change folder; bash knows them in this letter case only.
FOLDER_BUILTINS = ("cd", "pushd", "popd")
OWN_BRANCH_PREFIX = "claude/"
PROTECTED = ("main", "master")
MAX_DEPTH = 5
NOT_OWN = "push to a branch that is not the session's own (the one checked out, claude/*)"
UNREAD_BRANCH = (
    "a push where the branch of this folder could not be read (git did not answer in time, or no "
    "branch is checked out); try again"
)
UNREAD_FOLDER = (
    "a push from a folder the guard cannot read (`cd` to it by name, or run a plain `git push` "
    "with no `cd` before it)"
)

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
    **{
        ("run", verb): f"`gh run {verb}` (dispatching a run with `gh workflow run` on your own "
        "branch is allowed)"
        for verb in ("cancel", "delete")
    },
    **{("workflow", verb): "workflow change (enable or disable)" for verb in ("enable", "disable")},
    **{("pr", verb): f"pull request {verb}" for verb in ("reopen", "lock", "unlock")},
    **{("issue", verb): "issue change" for verb in ("pin", "unpin", "develop")},
    ("gist", "create"): "gist (public text)",
    ("gist", "edit"): "gist (public text)",
    ("gist", "delete"): "gist (public text)",
    ("repo", "fork"): "repository change (a fork)",
    ("cache", "delete"): "cache deletion",
    **{
        ("extension", verb): "extension (it runs code)" for verb in ("install", "upgrade", "remove")
    },
    **{("codespace", verb): "codespace change" for verb in ("create", "delete", "stop", "rebuild")},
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
GIT_VALUE_OPTIONS = {
    "-C", "-c", "--git-dir", "--work-tree", "--namespace", "--super-prefix", "--config-env",
}  # fmt: skip
#: `git push` options that take a value in the next word.
PUSH_VALUE_OPTIONS = {"-o", "--push-option", "--repo", "--receive-pack", "--exec"}
#: Words that run the command after them.
WRAPPERS = {
    "command", "builtin", "time", "nohup", "sudo", "exec", "nice", "xargs", "doas",
    "timeout", "stdbuf", "watch",
}  # fmt: skip
#: Wrappers' options that take a value in the next word.
WRAPPER_VALUE_OPTIONS = {
    "sudo": {"-u", "-g", "-h", "-p", "-C", "-D", "-R", "-T", "-U"},
    "nice": {"-n"},
    "timeout": {"-s", "-k"},
    "xargs": {"-n", "-L", "-P", "-s", "-E", "-I", "-d"},
}
#: Words that begin a command without being one.
KEYWORDS = {"if", "then", "else", "elif", "while", "until", "do", "!", "{", "}", "time"}
#: Wrappers whose first word is a plain argument, not a command: `timeout 60 cmd`.
WRAPPERS_WITH_ARGUMENT = {"timeout"}
SHELLS = {"bash", "sh", "zsh", "dash", "ksh"}
#: What `git config` or `git -c` may not set: it changes what a push does, or hides a command.
CONFIG_REFUSED = re.compile(r"^(push\.|remote\.[^=]*\.(push|mirror))", re.IGNORECASE)
REDIRECTION = re.compile(r"^[0-9]*(?:>>?|<<?<?|>&|<&|&>>?)(.*)$", re.DOTALL)
LISTING_TAG_OPTIONS = {
    "-l", "--list", "--contains", "--no-contains", "--merged", "--no-merged", "--points-at", "-n",
}  # fmt: skip
#: PowerShell reads typographic quotes and dashes as the plain ones.
POWERSHELL_TWINS = {
    **dict.fromkeys(range(0x2018, 0x201C), "'"),
    **dict.fromkeys(range(0x201C, 0x201F), '"'),
    **dict.fromkeys(range(0x2013, 0x2016), "-"),
}
#: PowerShell's commands that only find, print or shape: a name in their words is data.
POWERSHELL_INERT = {
    "get-childitem", "gci", "ls", "dir", "get-content", "gc", "cat", "type", "get-item", "gi",
    "select-string", "sls", "findstr", "grep", "rg", "get-command", "gcm", "get-help",
    "test-path", "resolve-path", "join-path", "split-path", "get-location", "gl", "pwd",
    "get-date", "write-output", "write", "echo", "write-host", "write-warning", "write-error",
    "write-verbose", "out-string", "out-null", "out-host", "select-object", "select",
    "where-object", "where", "?", "foreach-object", "foreach", "%", "sort-object", "sort",
    "group-object", "group", "measure-object", "measure", "format-table", "ft", "format-list",
    "fl", "format-wide", "fw", "convertfrom-json", "convertto-json",
}  # fmt: skip
POWERSHELL_FOLDERS = {
    "set-location", "sl", "cd", "chdir", "push-location", "pushd", "pop-location", "popd",
}  # fmt: skip
#: Words that begin a statement without being its command.
POWERSHELL_KEYWORDS = {
    "if", "elseif", "else", "switch", "while", "for", "foreach", "do", "until", "try", "catch",
    "finally", "function", "filter", "param", "begin", "process", "end", "return", "throw",
    "exit", "trap", "data",
}  # fmt: skip
#: `git config` with one of these only reads.
CONFIG_READS = {"--get", "--get-all", "--list", "-l", "--get-regexp"}
#: The start of a here-string: `@'` or `@"`, alone at the end of its line.
HERE_STRING = re.compile(r"""@['"][^\S\n]*\n""")
#: A word that is one of the two programs, wherever it stands.
PUBLIC_PROGRAMS = {"gh", "git"}
#: `gh`, or `git` with something that pushes or tags, named anywhere in a text.
NAMES_GH = re.compile(r"(?<![\w-])gh(?![\w-])", re.IGNORECASE)
NAMES_GIT = re.compile(r"(?<![\w-])git(?![\w-])", re.IGNORECASE)
NAMES_PUSH = re.compile(r"(?<![\w-])(?:push|tag|send-pack)(?![\w-])", re.IGNORECASE)


class Expanded(str):
    """A word the shell rewrites before the command sees it: `$X`, `$(...)`, `~`, a glob."""

    __slots__ = ()


def _like(word: str, part: str) -> str:
    """`part`, cut from `word`: still expanded if `word` was."""
    return Expanded(part) if isinstance(word, Expanded) else part


class Simple:
    """One simple command: its words, the text fed to it, and the shell it runs in.

    Attributes:
        words: The command's words, quotes resolved, redirections left out.
        feed: What a heredoc or here-string gives its standard input ("" if none), in a list so
            that a heredoc body, read after the line, can still be put in.
        piped: Whether the command follows a `|`.
        scope: The subshells and substitutions it is in, outermost first.
        isolated: Whether it has a shell of its own: part of a pipeline, or put in the background.
    """

    def __init__(
        self,
        words: "list[str]",
        feed: "list[str]",
        *,
        piped: bool,
        scope: "tuple[int, ...]",
        isolated: bool,
    ) -> None:
        """Keep the words, the feed, the pipe flag and the shell."""
        self.words = words
        self.feed = feed
        self.piped = piped
        self.scope = scope
        self.isolated = isolated


class _Scanner:
    """Read a command line as a shell would, to the simple commands in it.

    Quotes and escapes make words, redirections are left out, heredoc bodies are kept for the
    command they feed, and a command substitution (`$(...)` or backticks) is read as commands of
    its own, in place.
    """

    def __init__(
        self,
        text: str,
        scope: "tuple[int, ...]" = (),
        ids: "Iterator[int] | None" = None,
        *,
        parens: bool = True,
        marked: bool = True,
    ) -> None:
        self.parens = parens  # whether a `(` may open a subshell
        self.marked = marked  # whether a substitution leaves `$()` behind, or nothing
        self.text = text
        self.pos = 0
        self.segments: list[Simple] = []
        self.scope: tuple[int, ...] = scope
        self.ids: Iterator[int] = itertools.count() if ids is None else ids

    def commands(self) -> "list[Simple]":
        """Every simple command in the text, nested ones included."""
        self._run(closing=False)
        return self.segments

    def _peek(self, offset: int = 0) -> str:
        index = self.pos + offset
        return self.text[index] if index < len(self.text) else ""

    def _skip_heredoc_bodies(self, pending: "list[tuple[str, bool, list[str]]]") -> None:
        for delimiter, strip_tabs, feed in pending:
            body: list[str] = []
            while self.pos < len(self.text):
                end = self.text.find("\n", self.pos)
                line = self.text[self.pos : len(self.text) if end < 0 else end]
                self.pos = len(self.text) if end < 0 else end + 1
                if (line.lstrip("\t") if strip_tabs else line) == delimiter:
                    break
                body.append(line)
            feed[0] = "\n".join(body)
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

    def _double_quoted(self) -> "tuple[str, bool]":
        """The text inside `"..."`, and whether the shell rewrites it.

        A command substitution in it is read as commands, and leaves its mark in the text.
        """
        self.pos += 1
        out = ""
        expanded = False
        while self.pos < len(self.text):
            char = self._peek()
            if char == '"':
                self.pos += 1
                break
            if char == "\\" and self._peek(1) and self._peek(1) in '$`"\\\n':
                out += self._peek(1).strip("\n")  # a backslash at the end of a line joins it
                self.pos += 2
            elif char == "$" and self._peek(1) == "(":
                self.pos += 2
                self._run(closing=True)
                out += self._mark()
                expanded = True
            elif char == "`":
                self._backticks()
                out += self._mark()
                expanded = True
            else:
                out += char
                self.pos += 1
                expanded = expanded or char == "$"
        return out, expanded

    def _mark(self) -> str:
        """What a substitution leaves where it stood.

        `$()` keeps a shell given the text from finding a bare `cd` where a folder was to be worked
        out; nothing keeps a word it is glued to whole, as one that prints nothing does.
        """
        return "$()" if self.marked else ""

    def _backticks(self) -> None:
        end = self.text.find("`", self.pos + 1)
        stop = len(self.text) if end < 0 else end
        inner = _Scanner(
            self.text[self.pos + 1 : stop],
            (*self.scope, next(self.ids)),
            self.ids,
            parens=self.parens,
            marked=self.marked,
        )
        self.segments.extend(inner.commands())
        self.pos = stop + 1

    def _run(self, *, closing: bool) -> None:  # noqa: PLR0912, PLR0915 -- a lexer
        segment: list[str] = []
        feed = [""]
        piped = False
        word = ""
        in_word = False
        quoted = False
        expanded = False
        opened = 0  # `(` not yet closed
        outer = self.scope
        if closing:  # a substitution is a shell of its own
            self.scope = (*outer, next(self.ids))
        skip_next = False  # the word after a bare redirection operator is its file
        here_string = False  # the word after `<<<` is text fed to the command
        pending: list[tuple[str, bool, list[str]]] = []

        def end_word() -> None:
            nonlocal word, in_word, quoted, expanded, skip_next, here_string
            if in_word:
                redirection = None if quoted else REDIRECTION.match(word)
                if skip_next:
                    skip_next = False
                elif here_string:
                    feed[0] = word
                    here_string = False
                elif redirection is not None:
                    skip_next = not redirection.group(1)
                    here_string = word.endswith("<<<") and skip_next
                    skip_next = skip_next and not here_string
                else:
                    segment.append(Expanded(word) if expanded else word)
            word, in_word, quoted, expanded = "", False, False, False

        def end_segment(*, pipe: bool = False, background: bool = False) -> None:
            nonlocal segment, feed, piped
            end_word()
            if segment:
                alone = piped or pipe or background
                self.segments.append(
                    Simple(segment, feed, piped=piped, scope=self.scope, isolated=alone)
                )
                feed = [""]
            segment = []
            piped = pipe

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
            elif char == "|":
                if self._peek(1) == "|":
                    end_segment()
                    self.pos += 1
                else:
                    end_segment(pipe=True)
                    self.pos += self._peek(1) == "&"
            elif char == ";":
                end_segment()
            elif char == "&" and (
                self.text[self.pos - 1 : self.pos] in ("<", ">") or self._peek(1) == ">"
            ):
                word, in_word = word + char, True  # a redirection such as `2>&1`, not a separator
            elif char == "&":
                both = self._peek(1) == "&"
                end_segment(background=not both)
                self.pos += both
            elif char == "(":
                # A subshell begins where a command may. A `(` elsewhere, as in `${x%(*}`,
                # has no `)` of its own, and counting it would swallow what follows.
                subshell = self.parens and not in_word
                subshell = subshell and all(before in KEYWORDS for before in segment)
                end_segment()
                if subshell:
                    self.scope = (*self.scope, next(self.ids))
                    opened += 1
            elif char == ")":
                end_segment()
                if opened:
                    self.scope = self.scope[:-1]
                    opened -= 1
                elif closing:
                    self.pos += 1
                    self.scope = outer
                    return
            elif char in "{}" and not in_word and self._peek(1) in (" ", "\t", "\n", ";", ""):
                end_segment()  # a command group's braces
            elif char == "\\":
                if self._peek(1) != "\n":
                    word, in_word, quoted = word + self._peek(1), True, True
                self.pos += 2
                continue
            elif char == "'":
                end = self.text.find("'", self.pos + 1)
                stop = len(self.text) if end < 0 else end
                word, in_word, quoted = word + self.text[self.pos + 1 : stop], True, True
                self.pos = stop + 1
                continue
            elif char == '"':
                text, rewritten = self._double_quoted()
                word, in_word, quoted = word + text, True, True
                expanded = expanded or rewritten
                continue
            elif char == "`" or (char == "$" and self._peek(1) == "("):
                if char == "`":
                    self._backticks()
                else:
                    self.pos += 2
                    self._run(closing=True)
                expanded = True
                if self.marked:  # else, alone, it is no word at all, as in the shell
                    word, in_word, quoted = word + self._mark(), True, True
                continue
            elif (
                char == "<"
                and self.text.startswith("<<", self.pos)
                and self._peek(2) != "<"
                and self.text[self.pos - 1 : self.pos] != "<"
            ):
                self.pos += 2
                strip_tabs = self._peek() == "-"
                self.pos += strip_tabs
                pending.append((self._read_delimiter(), strip_tabs, feed))
                continue
            else:
                expanded = expanded or char in EXPANDING or (char == "~" and not in_word)
                word, in_word = word + char, True
            self.pos += 1
        end_segment()
        self.scope = outer


def commands(text: str, *, parens: bool = True, marked: bool = True) -> "list[Simple]":
    """The simple commands of a command line.

    `parens`: whether a `(` opens a subshell. `marked`: whether a substitution leaves `$()`.
    """
    return _Scanner(text, parens=parens, marked=marked).commands()


def _env_words(words: "list[str]", moves: "list[str]") -> "list[str]":
    """The words after `env` and its options and assignments; `-S` splits its string.

    The folders its `-C` moves to are added to `moves`.
    """
    words = words[1:]
    while words and (words[0].startswith("-") or "=" in words[0]):
        option = words[0]
        if option in ("-S", "--split-string") and len(words) > 1:
            split = commands(words[1])
            return (split[0].words if split else []) + words[2:]
        if option.startswith("--split-string="):
            split = commands(option.split("=", 1)[1])
            return (split[0].words if split else []) + words[1:]
        if option in ("-C", "--chdir") and len(words) > 1:
            moves.append(words[1])
        elif option.startswith("--chdir="):
            moves.append(_like(option, option.split("=", 1)[1]))
        elif re.match(r"-C.", option):
            moves.append(_like(option, option[2:]))
        words = words[2:] if option in ("-u", "-C", "--unset", "--chdir") else words[1:]
    return words


def _wrapped_words(name: str, words: "list[str]") -> "list[str]":
    """The words after a wrapper such as `sudo` or `timeout`, and its options."""
    words = words[1:]
    valued = WRAPPER_VALUE_OPTIONS.get(name, set())
    while words and words[0].startswith("-") and words[0] != "--":
        words = words[2:] if words[0] in valued else words[1:]
    if words and words[0] == "--":
        words = words[1:]
    if name in WRAPPERS_WITH_ARGUMENT and words:
        words = words[1:]  # `timeout 60 cmd`: the duration
    return words


def unwrap(words: "list[str]", moves: "list[str] | None" = None) -> "list[str]":
    """The command itself, without assignments, shell keywords, `env`, `sudo` and the like.

    A program is named as Windows finds it, in lower case and without `.exe`. The folders a
    wrapper moves to are added to `moves`.
    """
    words = list(words)
    moves = [] if moves is None else moves
    while words:
        name = re.split(r"[\\/]", words[0])[-1]
        program = name.casefold().removesuffix(".exe")
        if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", words[0]) or words[0] in KEYWORDS:
            words = words[1:]
        elif program == "env":
            words = _env_words(words, moves)
        elif program in WRAPPERS:
            words = _wrapped_words(program, words)
        else:
            return [name if program in FOLDER_BUILTINS else program, *words[1:]]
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


def _mutates(query: str) -> bool:
    """Whether a GraphQL document holds a mutation: the word, outside strings and comments."""
    bare = re.sub(r'"(?:[^"\\\\]|\\\\.)*"', '""', query)
    bare = re.sub(r"#[^\n]*", "", bare)
    return re.search(r"\bmutation\b", bare, re.IGNORECASE) is not None


def api_problem(words: "list[str]") -> "str | None":  # noqa: PLR0911 -- one reason each
    """Why a `gh api` call is refused, or None if it only reads."""
    method = api_method(words)
    if method in WRITE_METHODS:
        return "GitHub API write"
    endpoint = api_endpoint(words).rstrip("/")
    if endpoint == "graphql" or endpoint.endswith("/graphql"):
        # `-f query=...` is how every GraphQL call is made, a read included.
        unreadable = "(it cannot be checked, so it is a GitHub API write)"
        if "--input" in words or any(word.startswith("--input=") for word in words):
            return f"graphql query read from a file {unreadable}"
        if any(re.search(r"\w=@", word) for word in words):
            return f"graphql query read from a file {unreadable}"
        if any(w.startswith("query=") and not w[6:].replace("$()", "") for w in words):
            return f"graphql query built by a substitution {unreadable}"
        if any(_mutates(word.split("=", 1)[1]) for word in words if word.startswith("query=")):
            return "graphql mutation (a GitHub API write)"
        return None
    if method == "GET":
        return None
    if api_has_body(words):
        return "GitHub API write (a body implies POST)"
    return None


def _config_problem(key: str) -> "str | None":
    """Why setting this git configuration key is refused, or None."""
    if key.lower().startswith("alias."):
        return "git alias (it can hide a push or a merge)"
    if CONFIG_REFUSED.match(key):
        return "git config that changes what a push does"
    return None


def git_parts(words: "list[str]") -> "tuple[str, list[str], list[str], str | None]":
    """Split `git [options] <subcommand> <args>`.

    Returns the subcommand, its arguments, the `-C` directories in order, and a reason to
    refuse.
    """
    directories: list[str] = []
    index = 1
    while index < len(words) and words[index].startswith("-"):
        option = words[index]
        value = ""
        step = 1
        if option in GIT_VALUE_OPTIONS and index + 1 < len(words):
            value, step = words[index + 1], 2
            option = option if option != "--config-env" else "-c"
        elif option.startswith("--config-env="):
            option, value = "-c", option.split("=", 1)[1]
        elif re.match(r"-c.", option):
            option, value = "-c", option[2:]
        elif re.match(r"-C.", option):
            option, value = "-C", _like(option, option[2:])
        if option == "-C":
            directories.append(value)
        if option == "-c" and (refusal := _config_problem(value.split("=", 1)[0])):
            return "", [], directories, refusal
        index += step
    if index >= len(words):
        return "", [], directories, None
    return words[index], words[index + 1 :], directories, None


def config_problem(args: "list[str]") -> "str | None":
    """Why a `git config` with these arguments is refused: it sets what a push does."""
    if not CONFIG_READS.isdisjoint(args):
        return None
    keys = [arg for arg in args if not arg.startswith("-")]
    return _config_problem(keys[0]) if keys else None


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
        elif arg in ("--all", "--branches"):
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
            return NOT_OWN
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


def _names_worktree(path: str) -> bool:
    return WORKTREES.search(path.replace("\\", "/").rstrip("/") + "/") is not None


@functools.cache
def _realpath(directory: str) -> str:
    """`os.path.realpath`, asked once in a run: nested subshells ask about one folder often."""
    return os.path.realpath(directory)


def in_worktree(directory: "str | None") -> bool:
    """Whether a directory is inside a session's worktree; one that cannot be named is.

    The letters say so, or the file system does: it knows an 8.3 name, a junction or a link.
    """
    if directory is None or _names_worktree(directory):
        return True
    if not (directory.startswith("/") or PurePath(directory).is_absolute()):
        return False
    try:
        return _names_worktree(_realpath(directory))
    except (OSError, ValueError):
        return False


def _normalized(path: str) -> str:
    """`path` without `.`, `..` and doubled slashes; a drive stays a drive."""
    if DRIVE.match(path):
        return path[:2] + posixpath.normpath(path[2:] or "/")
    return posixpath.normpath(path)


def resolve(folder: "str | None", target: str, *, windows: bool) -> "str | None":
    """The folder `target` names from `folder`, or None when the guard cannot say."""
    if isinstance(target, Expanded):
        return None
    if windows:
        target = target.replace("\\", "/")
        if device := DEVICE_PREFIX.match(target):
            target = ("//" if device[1] else "") + target[device.end() :]
        if drive := MSYS_DRIVE.match(target):
            target = f"{drive[1]}:/{target[drive.end() :]}"
        if DRIVE.match(target):
            # `C:x` is relative to a folder the shell remembers for that drive.
            return _normalized(target) if target[2:3] in ("", "/") else None
    if not target.startswith("/"):
        if folder is None:
            return None
        target = posixpath.join(folder, target)
    return _normalized(target)


class _Context:
    """What `check` carries through a command line: where it runs, and how it is guarded.

    Attributes:
        cwd: The directory the next command runs in; `cd` moves it. None: it cannot be named.
        branch: Reads the branch checked out in a directory.
        session: Whether the whole session is guarded: it started in a worktree, or is an advisor.
        windows: Whether the session's directory is a Windows one.
    """

    def __init__(
        self, cwd: str, branch: "Callable[[str], str]", *, session: bool, windows: bool
    ) -> None:
        self.cwd: str | None = cwd
        self.branch = functools.cache(branch)  # a line may be read more than once
        self.session = session
        self.windows = windows

    def folder(self, start: "str | None", target: str) -> "str | None":
        """The folder `target` names from `start`."""
        return resolve(start, target, windows=self.windows)

    def enter(self, targets: "list[str]") -> None:
        """Move to each folder in turn."""
        for target in targets:
            self.cwd = self.folder(self.cwd, target)

    def leave(self, before: "str | None") -> None:
        """A shell of its own is over, and its `cd` with it.

        But a way into a worktree stays, which refuses more.
        """
        if in_worktree(before) or not in_worktree(self.cwd):
            self.cwd = before

    def follow(self, words: "list[str]") -> None:
        """Change folder as `cd`, `pushd` or `popd` does."""
        if not words or words[0] not in FOLDER_BUILTINS:
            return
        name, args = words[0], words[1:]
        while args and re.fullmatch(r"-[LPe@]+", args[0]):
            args = args[1:]
        if args[:1] == ["--"]:
            args = args[1:]
        elif args and args[0].startswith(("-", "+")):
            name = "popd"  # `cd -`, `pushd +1`: only the shell remembers where that is
        if name == "popd" or (name == "pushd" and not args):
            self.cwd = None
        elif args:
            self.cwd = self.folder(self.cwd, args[0])


def _nested_shell_text(words: "list[str]") -> "list[str]":
    """The command strings a shell or `eval` is given in its own arguments."""
    if words[0] == "eval":
        return [" ".join(words[1:])]
    for index, word in enumerate(words[:-1]):
        if re.fullmatch(r"-[a-z]*c[a-z]*", word):
            rest = words[index + 1 :]
            return [rest[1] if rest[0] == "--" and len(rest) > 1 else rest[0]]
    return []


def _runs_scripts_from_input(words: "list[str]") -> bool:
    """Whether a shell reads its commands from standard input: no `-c`, no script file."""
    return not _nested_shell_text(words) and not any(not word.startswith("-") for word in words[1:])


def problem(words: "list[str]", context: _Context, depth: int) -> "str | None":
    """Why one simple command is refused, or None."""
    moves: list[str] = []
    words = unwrap(words, moves)
    if not words:
        return None
    if not moves:
        return _command_problem(words, context, depth)
    before = context.cwd
    context.enter(moves)
    reason = _command_problem(words, context, depth)
    context.cwd = before
    return reason


def _command_problem(  # noqa: PLR0911, PLR0912 -- one reason each
    words: "list[str]", context: _Context, depth: int
) -> "str | None":
    """Why this command, its wrappers removed, is refused where the context is."""
    name = words[0]
    if depth > MAX_DEPTH:
        return "a command nested too deeply to read"
    if name in SHELLS or name == "eval":
        before = context.cwd
        for text in _nested_shell_text(words):
            reason = check(text, context, depth + 1)
            if reason is not None:
                return reason
        if name in SHELLS:
            context.leave(before)
        return None
    if name == "find":
        for index, word in enumerate(words):
            if word in ("-exec", "-execdir", "-ok", "-okdir"):
                inner = words[index + 1 :]
                end = next((i for i, w in enumerate(inner) if w in (";", "+")), len(inner))
                reason = problem(inner[:end], context, depth + 1)
                if reason is not None:
                    return reason
        return None
    if name == "gh":
        if "--help" in words or "-h" in words:
            return None
        plain = gh_words(words)
        where = context.cwd
    elif name == "git":
        subcommand, args, directories, refusal = git_parts(words)
        where = context.cwd
        for directory in directories:
            where = context.folder(where, directory)
        if not (context.session or in_worktree(where)):
            return None
        if refusal is not None:
            return refusal
        if subcommand == "push":
            if where is not None:
                branch = context.branch(where)
                reason = push_problem(args, branch)
                return UNREAD_BRANCH if reason == NOT_OWN and not branch else reason
            reason = push_problem(args, "")
            return UNREAD_FOLDER if reason == NOT_OWN else reason
        if subcommand == "tag":
            return tag_problem(args)
        if subcommand == "config":
            return config_problem(args)
        if subcommand == "send-pack":
            return "git send-pack (a push that skips the guard)"
        if subcommand == "subtree" and "push" in args:
            return "git subtree push (a push that skips the guard)"
        return None
    else:
        return None
    if not (context.session or in_worktree(where)):
        return None
    if plain[:1] == ["api"]:
        return api_problem(words[words.index("api") :])
    return GH_VERBS.get((plain[0], plain[1])) if len(plain) > 1 else None


def _reading(found: "list[Simple]") -> "list[tuple[list[str], str, bool, bool]]":
    return [(simple.words, simple.feed[0], simple.piped, simple.isolated) for simple in found]


def check(command: str, context: _Context, depth: int = 0) -> "str | None":
    """The reason a command is refused, or None. Follows `cd` through the line.

    A line is read in each way it may be meant, and what any reading refuses is refused:

    - a substitution may print nothing, and the word it is glued to (`$(true)gh`) is then whole;
    - a `(` that `${...}` or a quote hides would make the scanner lose the `)` that ends a
      substitution, and the rest of the line with it, so no `(` opens a subshell in one reading.
      (A subshell's `cd` then counts for the line, so `$((...))` in quotes can refuse a push.)
    """
    found = commands(command)
    seen = [_reading(found)]
    before = context.cwd
    for parens, marked in ((False, True), (True, False), (False, False)):
        other = commands(command, parens=parens, marked=marked)
        if _reading(other) not in seen:
            seen.append(_reading(other))
            reason = _check(other, context, depth)
            if reason is not None:
                return reason
            context.cwd = before
    return _check(found, context, depth)


def _check(found: "list[Simple]", context: _Context, depth: int) -> "str | None":
    """`check` for one reading of a line."""
    entered: list[tuple[int, str | None]] = []  # each open subshell, and the folder before it
    for index, simple in enumerate(found):
        ids = [scope for scope, _ in entered]
        kept = len(ids)
        while ids[:kept] != list(simple.scope[:kept]):
            kept -= 1
        while len(entered) > kept:  # the shells this command is not in are over
            context.leave(entered.pop()[1])
        entered.extend((scope, context.cwd) for scope in simple.scope[kept:])
        before = context.cwd
        reason = problem(simple.words, context, depth)
        if reason is not None:
            return reason
        moves: list[str] = []
        plain = unwrap(simple.words, moves)
        if plain[:1] and plain[0] in SHELLS and _runs_scripts_from_input(plain):
            text = simple.feed[0]
            previous = found[index - 1] if index and simple.piped else None
            if (
                not text
                and previous is not None
                and unwrap(previous.words)[:1] in (["echo"], ["printf"])
            ):
                text = " ".join(unwrap(previous.words)[1:])
            outside = context.cwd
            context.enter(moves)
            reason = check(text, context, depth + 1) if text else None
            if reason is not None:
                return reason
            if moves:
                context.cwd = outside
            else:
                context.leave(outside)
        context.follow(plain)
        if simple.isolated:
            context.leave(before)
    while entered:
        context.leave(entered.pop()[1])
    return None


def decide(
    command: str, cwd: str, current_branch: "Callable[[str], str]", *, always: bool = False
) -> "str | None":
    """The reason the command is refused, or None for no opinion.

    A session that starts in a worktree is guarded throughout. One that starts elsewhere, the
    orchestrator in the main checkout, is guarded only for a command that runs in a worktree
    (`cd` or `git -C` into it), not for one that merely names the path. `always` guards every
    command: the read-only advisors run it, wherever they are spawned from.
    """
    _realpath.cache_clear()
    cwd = cwd.replace("\\", "/")
    windows = DRIVE.match(cwd) is not None or cwd.startswith("//")
    session = always or in_worktree(cwd)
    context = _Context(cwd, current_branch, session=session, windows=windows)
    return check(command, context)


class Statement:
    """One PowerShell statement.

    Attributes:
        words: Its words, quotes resolved, redirections left out.
        quoted: Whether its first word is in quotes: a value, unless the statement calls it.
        called: Whether it follows the `&` or `.` operator.
        method: Whether it calls a method, which may run anything.
    """

    def __init__(self) -> None:
        """Start an empty statement."""
        self.words: list[str] = []
        self.quoted = False
        self.called = False
        self.method = False


class _PowerShell:
    """Read a PowerShell command to its statements.

    It is not the shell reader with other escapes: the backtick escapes, a subexpression, a
    script block and a hashtable are read as statements of their own, and whatever PowerShell
    fills in (a variable, a splat, one of those) is an expanded word.
    """

    def __init__(self, text: str, *, eager: bool = False) -> None:
        self.eager = eager  # whether `#` right after a closer or a variable begins a comment
        self.text = text.translate(POWERSHELL_TWINS).replace("\r\n", "\n").replace("\r", "\n")
        self.pos = 0
        self.statements: list[Statement] = []

    def _peek(self, offset: int = 0) -> str:
        index = self.pos + offset
        return self.text[index] if index < len(self.text) else ""

    def _escaped(self) -> "tuple[str, bool]":
        """The character after a backtick, and whether it stands for another (`` `u{..} ``)."""
        char = self._peek(1)
        self.pos += 2
        return char, char == "u" and self._peek() == "{"

    def _single_quoted(self) -> str:
        out = ""
        self.pos += 1
        while self.pos < len(self.text):
            if self._peek() == "'":
                self.pos += 1
                if self._peek() != "'":
                    break
            out += self._peek()
            self.pos += 1
        return out

    def _double_quoted(self) -> "tuple[str, bool]":
        """The text inside `"..."`, and whether PowerShell fills in part of it."""
        out = ""
        expanded = False
        self.pos += 1
        while self.pos < len(self.text):
            char = self._peek()
            if char == '"':
                self.pos += 1
                if self._peek() != '"':
                    break
            if char == "`":
                escaped, rewritten = self._escaped()
                out += escaped
                expanded = expanded or rewritten
            elif char == "$" and self._peek(1) == "(":
                self.pos += 2
                self.read(")")
                out += "$()"
                expanded = True
            else:
                out += char
                self.pos += 1
                expanded = expanded or char == "$"
        return out, expanded

    def _here_string(self) -> "tuple[str, bool]":
        """A `@'...'@` or `@"..."@` block; the subexpressions of the second are read."""
        quote = self._peek(1)
        start = self.text.find("\n", self.pos) + 1
        end = self.text.find(f"\n{quote}@", start - 1)
        stop = len(self.text) if end < 0 else end
        body = self.text[start:stop]
        self.pos = len(self.text) if end < 0 else end + 3
        if quote == "'":
            return body, False
        for opening in re.finditer(r"\$\(", body):
            inner = _PowerShell(body[opening.end() :], eager=self.eager)
            inner.read(")")
            self.statements.extend(inner.statements)
        return body, "$" in body

    def read(self, closer: str = "", *, table: bool = False) -> None:  # noqa: PLR0912, PLR0915
        """Read statements up to `closer`, or to the end; `table`: the keys of a hashtable."""
        statement = Statement()
        word = ""
        started = expanded = quoted = skip = False

        def end_word() -> None:
            nonlocal word, started, expanded, quoted, skip
            if started:
                if skip:
                    skip = False  # the file of a redirection
                else:
                    if not statement.words:
                        statement.quoted = quoted
                    statement.words.append(Expanded(word) if expanded else word)
            word = ""
            started = expanded = quoted = False

        def end_statement() -> None:
            nonlocal statement, skip
            end_word()
            if statement.words or statement.called:
                self.statements.append(statement)
            statement = Statement()
            skip = False

        def add(text: str, *, rewritten: bool = False) -> None:
            nonlocal word, started, expanded
            word += text
            started = True
            expanded = expanded or rewritten

        while self.pos < len(self.text):
            char, after = self._peek(), self._peek(1)
            first = not statement.words and not started
            if char == closer:
                self.pos += 1
                break
            ended = not started or (
                self.eager and (word.startswith("$") or self.text[self.pos - 1] in ")}]\"'")
            )
            if char == "#" and ended:
                end = self.text.find("\n", self.pos)
                self.pos = len(self.text) if end < 0 else end
            elif char == "<" and after == "#" and ended:
                end = self.text.find("#>", self.pos)
                self.pos = len(self.text) if end < 0 else end + 2
            elif char == "`" and after == "\n":
                end_word()
                self.pos += 2
            elif char == "`":
                escaped, rewritten = self._escaped()
                add(escaped, rewritten=rewritten)
            elif char in "'\"":
                quoted = quoted or not started
                if char == "'":
                    add(self._single_quoted())
                else:
                    text, rewritten = self._double_quoted()
                    add(text, rewritten=rewritten)
            elif HERE_STRING.match(self.text, self.pos):
                quoted = quoted or not started
                text, rewritten = self._here_string()
                add(text, rewritten=rewritten)
            elif char in "$@" and after == "(":
                self.pos += 2
                self.read(")")
                add("()", rewritten=True)
            elif char == "@" and after == "{":
                self.pos += 2
                self.read("}", table=True)
                add("{}", rewritten=True)
            elif char == "$" and after == "{":
                end = self.text.find("}", self.pos)
                stop = len(self.text) if end < 0 else end + 1
                add(self.text[self.pos : stop], rewritten=True)
                self.pos = stop
            elif char in "({":
                if word.casefold() in POWERSHELL_KEYWORDS:
                    end_word()  # `if(` and `else{`
                # `$x.Invoke(` or `[Type]::Run(`: a method, and no space before its `(`.
                statement.method |= char == "(" and bool(re.search(r"(\.|::)\w+$", word))
                self.pos += 1
                self.read(")" if char == "(" else "}")
                add("()" if char == "(" else "{}", rewritten=True)
                keyword = statement.words[0].casefold() if statement.words else ""
                if keyword in POWERSHELL_KEYWORDS and (char == "{" or keyword == "param"):
                    end_statement()  # `if (...) {...} gh ...`: what follows runs
            elif char == ">":
                if re.fullmatch(r"\*|[1-6]", word):
                    word, started = "", False  # the stream's number
                else:
                    end_word()
                self.pos += 2 if after == ">" else 1
                if self._peek() == "&":
                    self.pos += 2  # `2>&1` names no file
                else:
                    skip = True
            elif (char == "&" and after != "&" and first) or (
                char == "." and first and after in (" ", "\t", "'", '"', "$", "(", "{")
            ):
                statement.called = True
                self.pos += 1
            elif char in "\n;|&)}":
                end_statement()
                self.pos += 2 if char == after == "&" else 1
            elif char == "=" and table:
                statement, word, started, expanded = Statement(), "", False, False  # a key
                self.pos += 1
            elif (
                char == "="
                and (words := [*statement.words, *([word] if started else [])])
                and all(part.startswith(("$", "[")) for part in words)
            ):
                end_statement()  # `$x = gh ...`: what follows runs
                self.pos += 1
            elif char == "," or char.isspace():
                end_word()
                self.pos += 1
            else:
                add(char, rewritten=char == "$" or (not started and char in "@~"))
                self.pos += 1
        end_statement()


def _program_name(word: str) -> str:
    """A program as Windows finds it: the file's name, in lower case, without `.exe`."""
    name = re.split(r"[\\/]", word)[-1].rstrip(" .").casefold()
    return re.sub(r"\.(exe|cmd|bat)$", "", name)


def _powershell_command(statement: Statement) -> "tuple[str, list[str]]":
    """The command a statement runs, or "" if it is only a value, and the command's words.

    The command is named by `_program_name`.
    """
    words = list(statement.words)
    while words and words[0].casefold() in POWERSHELL_KEYWORDS:
        keyword = words.pop(0).casefold()
        if keyword in ("function", "filter"):
            words = words[1:]
        while words and words[0].startswith("-"):
            words = words[1:]
    if len(words) > 1 and words[0].startswith("$") and words[1].casefold() == "in":
        words = words[2:]  # `foreach ($x in gh ...)`: what follows `in` runs
    if not words:
        return "", []
    first = words[0]
    value = statement.quoted or first.startswith(("$", "[", "-", "!", "{}", "()"))
    if not statement.called and (value or first[:1].isdigit()):
        return "", words
    name = _program_name(first)
    return name, [name, *words[1:]]


def _powershell_folder(name: str, args: "list[str]", context: _Context) -> "str | None":
    """The folder `Set-Location`, `Push-Location` or an alias moves to; None if unnamed."""
    args = [arg for arg in args if not arg.startswith("-")]  # `-Path`, `-PassThru`
    if name in ("pop-location", "popd") or len(args) != 1 or re.search(r"[*?\[]|^\+$", args[0]):
        return None
    return context.folder(context.cwd, args[0])


def _powershell_unreadable(words: "list[str]") -> bool:
    """Whether what PowerShell fills in decides what a `git` or `gh` command does."""
    if words[0] == "gh":
        plain = gh_words(words)
        if plain[:1] != ["api"]:
            return any(isinstance(word, Expanded) for word in plain[:2])
        args = words[words.index("api") :]
        endpoint = api_endpoint(args)  # may be filled in, unless it is nothing but a variable
        return any(
            isinstance(word, Expanded)
            and (word is not endpoint or word.startswith(("$", "@", "(")))
            for word in args
        )
    subcommand, args, directories, _ = git_parts(words)
    options = words[1 : len(words) - len(args) - 1]
    if isinstance(subcommand, Expanded) or any(
        isinstance(word, Expanded) and word not in directories for word in options
    ):
        return True
    if subcommand == "config" and not CONFIG_READS.isdisjoint(args):
        return False
    return subcommand in ("push", "config", "send-pack", "subtree") and any(
        isinstance(arg, Expanded) for arg in args
    )


def _powershell_program(words: "list[str]", context: _Context) -> "str | None":
    """Why a `git` or `gh` command typed in PowerShell is refused, or None."""
    reason = _command_problem(words, context, 0)
    if reason is not None:
        return reason
    where = context.cwd
    if words[0] == "git":
        for directory in git_parts(words)[2]:
            where = context.folder(where, directory)
    if not (context.session or in_worktree(where)):
        return None
    if "--%" in words:
        return "a command after `--%` (the guard does not read it)"
    if _powershell_unreadable(words):
        return "a git or gh command the guard cannot read (PowerShell fills in part of it)"
    return None


def _is_encoded(words: "list[str]") -> bool:
    """Whether a statement gives `pwsh` or `powershell` an `-EncodedCommand`, in any shortening.

    Itself, or through a command that starts it (`cmd /c`, `Start-Process`): the program and the
    option are looked for anywhere in the words, quoted text included.
    """
    tokens = [token for word in words for token in re.split(r"""[\s,'"]+""", word) if token]
    if not any(_program_name(token) in ("pwsh", "powershell") for token in tokens):
        return False
    options = (token[1:].split(":")[0].casefold() for token in tokens if token[0] in "-/")
    return any(o and ("encodedcommand".startswith(o) or o == "ec") for o in options)


def _names_a_public_command(words: "list[str]") -> bool:
    text = " ".join(words)
    return bool(NAMES_GH.search(text) or (NAMES_GIT.search(text) and NAMES_PUSH.search(text)))


def decide_powershell(
    command: str, cwd: str, current_branch: "Callable[[str], str]", *, always: bool = False
) -> "str | None":
    """`decide` for the PowerShell tool.

    A `git` or `gh` command is judged as under Bash, and refused when PowerShell fills in the
    part that says what it does. Any other command that is not known to only find or print may
    run what it is given (`iex`, an alias, `pwsh -c`, a script just written), so a line that has
    one and names `gh`, or `git` with `push` or `tag`, is refused. A move into a worktree, or to
    a folder the guard cannot name, guards the rest of the line.

    Whether a `#` begins a comment right after a closer or a variable is not certain here, and
    a quote in a comment would hide what follows, so such a line is read both ways.
    """
    _realpath.cache_clear()
    cwd = cwd.replace("\\", "/")
    windows = DRIVE.match(cwd) is not None or cwd.startswith("//")
    session = always or in_worktree(cwd)
    for eager in (False, True) if re.search(r"\S<?#", command) else (False,):
        context = _Context(cwd, current_branch, session=session, windows=windows)
        reader = _PowerShell(command, eager=eager)
        reader.read()
        reason = _powershell_problem(reader.statements, context)
        if reason is not None:
            return reason
    return None


def _powershell_problem(statements: "list[Statement]", context: _Context) -> "str | None":
    """`decide_powershell` for one reading of a command."""
    data: list[str] = []
    indirect = False
    for statement in statements:
        name, words = _powershell_command(statement)
        indirect = indirect or statement.method
        if name in ("git", "gh"):
            reason = _powershell_program(words, context)
            if reason is not None:
                return reason
            continue
        data.extend(statement.words)
        if not name:  # a value: syntax this reader does not know may still run it
            indirect = indirect or any(_program_name(word) in PUBLIC_PROGRAMS for word in words)
        elif name in POWERSHELL_FOLDERS:
            context.cwd = _powershell_folder(name, words[1:], context)
            context.session = context.session or in_worktree(context.cwd)
        elif context.session and name not in POWERSHELL_INERT and _is_encoded(words):
            return "an encoded PowerShell command (it cannot be read)"
        else:
            indirect = indirect or name not in POWERSHELL_INERT | {"{}"}
    if context.session and indirect and _names_a_public_command(data):
        return (
            "naming `gh`, or `git push` or `git tag`, on a line with a command that could run it "
            "(run the `git` or `gh` command on a line of its own)"
        )
    return None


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
    except (OSError, ValueError, subprocess.SubprocessError):
        return ""
    return done.stdout.strip()


def main() -> int:
    """Read the hook event on stdin; print a deny decision, or nothing for no opinion."""
    try:
        # Claude Code writes UTF-8; Windows would read the pipe in its own code page. A bad
        # byte is replaced, so that it does not switch the guard off.
        event = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace"))
        command = str(event["tool_input"]["command"])
        cwd = str(event.get("cwd", ""))
        tool = str(event["tool_name"])
    except (ValueError, KeyError, TypeError, AttributeError):
        return 0  # unreadable input never blocks work
    decider = {"Bash": decide, "PowerShell": decide_powershell}.get(tool)
    if decider is None:
        return 0
    always = "--always" in sys.argv[1:]
    try:
        reason = decider(command, cwd, git_branch, always=always)
    except Exception:  # whatever stops the guard must not allow the command
        guarded = always or in_worktree(cwd)
        reason = "a command the guard failed to read" if guarded else None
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
