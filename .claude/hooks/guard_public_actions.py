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


class Simple:
    """One simple command: its words, the text fed to it, and whether a pipe feeds it.

    Attributes:
        words: The command's words, quotes resolved, redirections left out.
        feed: What a heredoc or here-string gives its standard input ("" if none), in a list so
            that a heredoc body, read after the line, can still be put in.
        piped: Whether the command follows a `|`.
    """

    def __init__(self, words: "list[str]", feed: "list[str]", *, piped: bool) -> None:
        """Keep the words, the feed and the pipe flag."""
        self.words = words
        self.feed = feed
        self.piped = piped


class _Scanner:
    """Read a command line as a shell would, to the simple commands in it.

    Quotes and escapes make words, redirections are left out, heredoc bodies are kept for the
    command they feed, and a command substitution (`$(...)` or backticks) is read as commands of
    its own, in place.
    """

    def __init__(self, text: str) -> None:
        self.text = text
        self.pos = 0
        self.segments: list[Simple] = []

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
        feed = [""]
        piped = False
        word = ""
        in_word = False
        quoted = False
        skip_next = False  # the word after a bare redirection operator is its file
        here_string = False  # the word after `<<<` is text fed to the command
        pending: list[tuple[str, bool, list[str]]] = []

        def end_word() -> None:
            nonlocal word, in_word, quoted, skip_next, here_string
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
                    segment.append(word)
            word, in_word, quoted = "", False, False

        def end_segment(*, pipe: bool = False) -> None:
            nonlocal segment, feed, piped
            end_word()
            if segment:
                self.segments.append(Simple(segment, feed, piped=piped))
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
                word, in_word, quoted = word + self._double_quoted(), True, True
                continue
            elif char == "$" and self._peek(1) == "(":
                self.pos += 2
                self._run(closing=True)
                in_word = quoted = True
                continue
            elif char == "`":
                self._backticks()
                in_word = quoted = True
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
                word, in_word = word + char, True
            self.pos += 1
        end_segment()


def commands(text: str) -> "list[Simple]":
    """The simple commands of a command line."""
    return _Scanner(text).commands()


def _env_words(words: "list[str]") -> "list[str]":
    """The words after `env` and its options and assignments; `-S` splits its string."""
    words = words[1:]
    while words and (words[0].startswith("-") or "=" in words[0]):
        option = words[0]
        if option in ("-S", "--split-string") and len(words) > 1:
            split = commands(words[1])
            return (split[0].words if split else []) + words[2:]
        if option.startswith("--split-string="):
            split = commands(option.split("=", 1)[1])
            return (split[0].words if split else []) + words[1:]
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


def unwrap(words: "list[str]") -> "list[str]":
    """The command itself, without assignments, shell keywords, `env`, `sudo` and the like."""
    words = list(words)
    while words:
        name = re.split(r"[\\/]", words[0])[-1]
        if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", words[0]) or words[0] in KEYWORDS:
            words = words[1:]
        elif name == "env":
            words = _env_words(words)
        elif name in WRAPPERS:
            words = _wrapped_words(name, words)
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
        if "query=" in words:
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


def git_parts(words: "list[str]") -> "tuple[str, list[str], str, str | None]":
    """Split `git [options] <subcommand> <args>`.

    Returns the subcommand, its arguments, the `-C` directory, and a reason to refuse.
    """
    directory = ""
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
            option, value = "-C", option[2:]
        if option == "-C":
            directory = value
        if option == "-c" and (refusal := _config_problem(value.split("=", 1)[0])):
            return "", [], directory, refusal
        index += step
    if index >= len(words):
        return "", [], directory, None
    return words[index], words[index + 1 :], directory, None


def config_problem(args: "list[str]") -> "str | None":
    """Why a `git config` with these arguments is refused: it sets what a push does."""
    if any(arg in ("--get", "--get-all", "--list", "-l", "--get-regexp") for arg in args):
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


def in_worktree(directory: str) -> bool:
    """Whether a directory is inside a session's worktree."""
    return WORKTREES in directory.replace("\\", "/").rstrip("/") + "/"


class _Context:
    """What `check` carries through a command line: where it runs, and how it is guarded.

    Attributes:
        cwd: The directory the next command runs in; `cd` moves it.
        branch: Reads the branch checked out in a directory.
        session: Whether the whole session is guarded: it started in a worktree, or is an advisor.
    """

    def __init__(self, cwd: str, branch: "Callable[[str], str]", *, session: bool) -> None:
        self.cwd = cwd
        self.branch = branch
        self.session = session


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


def problem(  # noqa: PLR0911, PLR0912 -- one reason each
    words: "list[str]", context: _Context, depth: int
) -> "str | None":
    """Why one simple command is refused, or None."""
    words = unwrap(words)
    if not words:
        return None
    name = words[0]
    if depth > MAX_DEPTH:
        return "a command nested too deeply to read"
    if name in SHELLS or name == "eval":
        for text in _nested_shell_text(words):
            reason = check(text, context, depth + 1)
            if reason is not None:
                return reason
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
        subcommand, args, directory, refusal = git_parts(words)
        where = (
            posixpath.normpath(posixpath.join(context.cwd, directory)) if directory else context.cwd
        )
        if not (context.session or in_worktree(where)):
            return None
        if refusal is not None:
            return refusal
        if subcommand == "push":
            return push_problem(args, context.branch(where))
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


def check(command: str, context: _Context, depth: int = 0) -> "str | None":
    """The reason a command is refused, or None. Follows `cd` through the line."""
    found = commands(command)
    for index, simple in enumerate(found):
        reason = problem(simple.words, context, depth)
        if reason is not None:
            return reason
        plain = unwrap(simple.words)
        if plain[:1] and plain[0] in SHELLS and _runs_scripts_from_input(plain):
            text = simple.feed[0]
            before = found[index - 1] if index and simple.piped else None
            if (
                not text
                and before is not None
                and unwrap(before.words)[:1] in (["echo"], ["printf"])
            ):
                text = " ".join(unwrap(before.words)[1:])
            reason = check(text, context, depth + 1) if text else None
            if reason is not None:
                return reason
        if plain[:1] == ["cd"] and len(plain) > 1 and not plain[1].startswith(("-", "~", "$")):
            context.cwd = posixpath.normpath(posixpath.join(context.cwd, plain[1]))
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
    cwd = cwd.replace("\\", "/")
    context = _Context(cwd, current_branch, session=always or in_worktree(cwd))
    return check(command, context)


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
