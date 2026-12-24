#!/usr/bin/env python3
"""Decide from facts whether a Scenet pull request is really done.

    python3 done_check.py 559
    python3 done_check.py 563 --files 'src/scenet/cli.py' 'src/scenet/pipeline.py' \
        --expect-goldens 0 --since 2026-12-05T09:00:00Z

Standard library and the `gh` command, nothing else, so it runs from any folder. It prints one
table and a verdict, and exits 1 if any row is BLOCK. A FLAG row is not a failure: it routes the
pull request to a reviewer or to the maintainer (see the `scenet-done-check` skill). A WAIT row
means checks are still running.

`red history` reads every run of every head (a force-push hides none, and the merge queue's runs
count): a required check that failed and then passed by a rerun or a requeue of the same head is a
BLOCK, one that passed on a later head a FLAG. `review before queue` blocks a pull request that
asks for a reviewer and already has auto-merge, unless `--reviewed` names the head that was read.

It reads GitHub and writes nothing. Exit codes: 0 done or only flagged, 1 a BLOCK, 2 GitHub could
not be read (which says nothing about the pull request).
"""

import argparse
import fnmatch
import json
import re
import subprocess
import sys
import urllib.parse
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

DEFAULT_REPO = "creatoan/scenet"

#: Always allowed beside the declared files: a task writes tests, docs and its changelog entry.
ALWAYS_ALLOWED = ("tests/*", "docs/*", "CHANGELOG.md", "changelog.d/*")

#: Branches our own sessions create. Any other branch is an outside contribution, and so is
#: any branch of a fork, whatever it is called.
OWN_BRANCH_PREFIX = "claude/"

#: Dependabot as `gh pr view` and as the REST API name it. Neither is a name a user can take.
DEPENDABOT = {"app/dependabot", "dependabot[bot]"}

#: The pull request template's line of agreement, ticked or not. The link is part of it:
#: agreeing to other terms is not agreeing to these.
TERMS_URL = (
    "https://github.com/creatoan/scenet/blob/main/CONTRIBUTING.md#the-terms-you-contribute-under"
)
TERMS_LINE = re.compile(
    r"^ {0,3}[-*] \[([ xX])\] I have read \[the terms you contribute under\]\("
    + re.escape(TERMS_URL)
    + r"\), and I agree to them\s*$",
    re.MULTILINE,
)

#: A comment, which GitHub does not show; the template's own speak of `prepush.py`.
COMMENT = re.compile(r"<!--.*?(?:-->|\Z)", re.DOTALL)

#: What a description holds that GitHub does not show as text: comments and fenced blocks.
NOT_SHOWN = re.compile(
    r"<!--.*?(?:-->|\Z)|^ {0,3}(```|~~~).*?(?:^ {0,3}\1|\Z)", re.MULTILINE | re.DOTALL
)

#: Paths whose change needs a reviewer before auto-merge.
RISKY = (
    "src/scenet/core.py",
    "src/scenet/solve/*",
    "src/scenet/emit/*",
    "src/scenet/schema.py",
    "src/scenet/__init__.py",
    "src/scenet/paths.py",
    "src/scenet/images.py",
    "src/scenet/mcp.py",
    "docs/reference/panel_core.md",
    ".github/*",
)

#: Files that are gates in themselves.
GATE_FILES = (
    ".github/workflows/*",
    "scripts/prepush.py",
    "scripts/pitfalls.py",
    "scripts/mutation.py",
    "tests/under_mutmut.py",
    "tests/leaks.py",
    ".claude/hooks/*",
    ".claude/agents/*",
    ".claude/settings.json",
    ".claude/skills/scenet-done-check/*",
)

#: Added lines that weaken or move a gate, outside the documentation.
GATE_LINES = re.compile(
    r"fail_under|cov-fail-under|threshold|pytest\.mark\.(skip|xfail)|skipif|"
    r"type:\s*ignore|pyright:\s*ignore|noqa|pitfall-ok|pragma:\s*no cover|"
    r"continue-on-error"
)

#: An ignore that names its rule and gives a reason, as AGENTS.md asks: not a gate change.
EXPLAINED_IGNORE = re.compile(
    r"#\s*(type|pyright|ty):\s*ignore\[[^\]]+\]\s*(#|--)\s*\S.*$"
    r"|#\s*noqa:\s*[A-Z]+\d+(\s*,\s*[A-Z]+\d+)*\s*(--|#)\s*\S.*$"
)

#: The line of a pull request's body that names its declared files, as the brief asks.
DECLARED = re.compile(r"^[*_\s]*Declared files:[*_\s]*(.+)$", re.IGNORECASE | re.MULTILINE)

#: How a body says the pre-push replay ran: by its script's name, or as the pull request body of
#: #557 did, "the fast replay".
PREPUSH = re.compile(r"pre-?push|replay", re.IGNORECASE)
SKIPPED_STEPS = re.compile(
    r"not run|not replayed|skipped|did not run|--full only|--fast only", re.IGNORECASE
)
RED = {"FAILURE", "ERROR", "CANCELLED", "TIMED_OUT", "STARTUP_FAILURE", "ACTION_REQUIRED"}

#: A job conclusion that counts in the history: a cancelled or superseded job did not fail.
FAILED_JOB = {"failure", "timed_out", "startup_failure"}

#: Run conclusions whose jobs need no reading, unless the run was rerun.
QUIET_RUN = {"success", "skipped", "neutral"}

#: The rows that ask for the `scenet-reviewer` before a pull request is queued.
REVIEW_ROWS = ("risky area", "goldens", "origin")


@dataclass
class Check:
    """One entry of a pull request's status rollup."""

    name: str
    status: str
    conclusion: str

    @property
    def outcome(self) -> str:
        """`red`, `running` or `green` (skipped and neutral count as green)."""
        if self.conclusion in RED:
            return "red"
        if self.status != "COMPLETED" and not self.conclusion:
            return "running"
        return "green"


@dataclass(frozen=True)
class Red:
    """A required check that failed: in which run, at which attempt, testing which head."""

    check: str
    run: int
    attempt: int
    sha: str
    queue: bool  # a merge-queue run


@dataclass
class Facts:
    """Everything the verdict depends on, read once from GitHub."""

    state: str
    mergeable: str
    is_draft: bool
    author: str
    body: str
    files: list[str]
    checks: list[Check]
    diff: "str | None"  # None: GitHub would not send it (over 300 files or 20,000 lines)
    behind: int
    branch: str
    comments: "list[str] | None"  # None: not asked (no --since)
    head: str = ""
    queued: bool = False  # auto-merge is on, or the pull request is in the merge queue
    reds: list[Red] = field(default_factory=list[Red])
    fork: bool = False  # the head branch is in another repository


@dataclass
class Options:
    """What the brief declared."""

    files: "Sequence[str] | None"
    expect_goldens: "int | None"
    no_changelog: bool
    allowed_comments: "Sequence[str]" = ()
    reviewed: "str | None" = None  # the head the reviewer read and passed


@dataclass
class Row:
    """One line of the table: OK, FLAG, WAIT or BLOCK, what was checked, and the detail."""

    verdict: str
    check: str
    detail: str


ZERO_TIME = "0001-01-01T00:00:00Z"  # how `gh` writes a time that does not exist yet


def _real_time(value: "str | None") -> str:
    """A timestamp, or "" when it is missing or the zero time of a run that has not started."""
    return "" if not value or value == ZERO_TIME else value


def parse_checks(rollup: "list[dict[str, str]]") -> "list[Check]":
    """Read the rollup's check runs and status contexts, one result per workflow and name.

    After a force-push the rollup keeps the old head's runs beside the new ones. A name (within
    its workflow, when `workflowName` is given) is judged by its latest entry: the one that started
    last (`startedAt`; a running check has no real `completedAt`), the later one in the list when
    times are missing or tie. Cautious: an unfinished entry with no real start time always wins,
    since it may be newer than anything timed.
    """
    latest: dict[tuple[str, str], tuple[tuple[int, str, int], Check]] = {}
    for index, item in enumerate(rollup):
        if "context" in item:  # a commit status: `state` is all it has
            state = item.get("state", "")
            done = state in ("SUCCESS", "FAILURE", "ERROR")
            check = Check(
                item["context"], "COMPLETED" if done else "PENDING", state if done else ""
            )
        else:
            check = Check(item.get("name", "?"), item.get("status", ""), item.get("conclusion", ""))
        started = _real_time(item.get("startedAt")) or _real_time(item.get("completedAt"))
        pending_untimed = check.outcome == "running" and not started
        key = (int(pending_untimed), started, index)
        group = (item.get("workflowName", ""), check.name)
        if group not in latest or key >= latest[group][0]:
            latest[group] = (key, check)
    return [check for _, check in latest.values()]


def lines_by_file(diff: str) -> "dict[str, list[str]]":
    """Each file's added and removed lines, keyed by path, signs kept."""
    found: dict[str, list[str]] = {}
    current = ""
    in_hunk = False
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            current = line.split(" b/", 1)[-1]
            found[current] = []
            in_hunk = False
        elif line.startswith("@@"):
            in_hunk = True
        elif in_hunk and line.startswith(("+", "-")) and current:
            found[current].append(line)
    return found


def headers_by_file(diff: str) -> "dict[str, list[str]]":
    """What git says of each file before its first hunk: new, deleted, renamed from where."""
    found: dict[str, list[str]] = {}
    current = ""
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            current = line.split(" b/", 1)[-1]
            found[current] = []
        elif line.startswith("@@"):
            current = ""
        elif current:
            found[current].append(line)
    return found


def _is_entry(path: str) -> bool:
    """Whether `path` is a changelog entry's file; the folder's README shows examples only."""
    return (
        path.startswith("changelog.d/") and path.endswith(".md") and path != "changelog.d/README.md"
    )


def _entry_files(diff: str) -> "tuple[list[str], list[str]]":
    """The entry files a diff adds, and the pending ones it edits, renames or deletes."""
    added: list[str] = []
    touched: list[str] = []
    for path, header in headers_by_file(diff).items():
        source = next(
            (h.removeprefix("rename from ") for h in header if h.startswith("rename from ")), path
        )
        if _is_entry(path) and any(h.startswith("new file mode") for h in header):
            added.append(path)
        elif _is_entry(source):
            touched.append(source)
    return added, touched


def matches(path: str, globs: "Sequence[str]") -> bool:
    """Whether `path` matches a glob; `*` crosses folders, and a trailing `/**` means the same."""
    return any(fnmatch.fnmatchcase(path, glob.replace("/**", "/*")) for glob in globs)


def _checks(facts: Facts) -> Row:
    red = sorted(c.name for c in facts.checks if c.outcome == "red")
    running = [c for c in facts.checks if c.outcome == "running"]
    if red:
        return Row("BLOCK", "checks", "red: " + ", ".join(red))
    if running:
        return Row("WAIT", "checks", f"{len(running)} still running")
    if not facts.checks:  # right after a push: none reported is not green
        return Row("WAIT", "checks", "no checks reported yet")
    return Row("OK", "checks", f"{len(facts.checks)} green or skipped")


def _named(reds: "list[Red]") -> str:
    """The reds, shortest useful form, the first few of them."""
    shown = [
        f"{red.check} (run {red.run} attempt {red.attempt}, head {red.sha[:7]}"
        f"{', merge queue' if red.queue else ''})"
        for red in reds[:6]
    ]
    return "; ".join(shown) + (" ..." if len(reds) > 6 else "")


def _history(facts: Facts) -> Row:
    # A check that is red now is the `checks` row's business.
    now = {c.name for c in facts.checks if c.outcome == "red"}
    reds = [red for red in facts.reds if red.check not in now]
    same = [red for red in reds if red.sha == facts.head]
    if same:
        detail = "rerun or requeued on the same head, not fixed: " + _named(same)
        return Row("BLOCK", "red history", detail)
    if reds:
        detail = "red on an earlier head, check a later commit fixes the cause: " + _named(reds)
        return Row("FLAG", "red history", detail)
    return Row("OK", "red history", "no required check failed and was outrun")


def _queue(facts: Facts, options: Options, rows: "list[Row]") -> "list[Row]":
    asking = [r.check for r in rows if r.check in REVIEW_ROWS and r.verdict == "FLAG"]
    if not asking or not facts.queued:
        return []
    sha = (options.reviewed or "").lower()
    if len(sha) >= 7 and facts.head.startswith(sha):
        return [Row("OK", "review before queue", f"reviewed at {sha[:7]}, still the head")]
    detail = (
        f"auto-merge is on but {', '.join(asking)} ask for a reviewer: once its verdict is merge, "
        f"rerun with --reviewed {facts.head[:12]} (the head it read), else "
        "`gh pr merge <N> --disable-auto`"
    )
    return [Row("BLOCK", "review before queue", detail)]


def _mergeable(facts: Facts) -> list[Row]:
    if facts.state != "OPEN":
        first = Row("OK", "mergeable", f"already {facts.state.lower()} (dry run)")
    elif facts.mergeable == "UNKNOWN":  # GitHub is still working it out after a push
        first = Row("WAIT", "mergeable", "UNKNOWN: GitHub is still computing it")
    else:
        ok = facts.mergeable == "MERGEABLE"
        first = Row("OK" if ok else "BLOCK", "mergeable", facts.mergeable)
    behind = Row("OK" if facts.behind == 0 else "FLAG", "rebased", f"{facts.behind} commits behind")
    return [first, behind]


def declared_in(body: str) -> "list[str] | None":
    """The globs a `Declared files:` line of the body names, or None if it has none."""
    found = DECLARED.search(body)
    if found is None:
        return None
    listed = found.group(1).split(". ")[0]  # a sentence after the list is not part of it
    globs = [word.strip("`").rstrip(",;.") for word in re.split(r"[,\s]+", listed)]
    return [glob for glob in globs if glob] or None


def _scope(facts: Facts, options: Options) -> Row:
    declared, where = options.files, ""
    if declared is None:
        declared, where = declared_in(facts.body), " (from the body)"
    if declared is None:
        return Row("FLAG", "declared files", "no --files and no `Declared files:` line")
    allowed = [*declared, *ALWAYS_ALLOWED]
    outside = [f for f in facts.files if not matches(f, allowed)]
    if outside:
        return Row("BLOCK", "declared files", "outside: " + ", ".join(outside) + where)
    return Row("OK", "declared files", f"{len(facts.files)} files, all declared{where}")


def _goldens(facts: Facts, options: Options, diff: dict[str, list[str]]) -> Row:
    golden = [f for f in facts.files if f.startswith("tests/golden/")]
    digests = sum(1 for line in diff.get("tests/golden/digests.json", []) if line[0] == "+")
    detail = f"{len(golden)} golden files, {digests} digest lines added"
    if options.expect_goldens is not None and len(golden) > options.expect_goldens:
        return Row("FLAG", "goldens", f"{detail} (expected at most {options.expect_goldens})")
    return Row("OK", "goldens", detail)


def _changelog(facts: Facts, options: Options, diff: dict[str, list[str]]) -> Row:
    if facts.diff is None:
        return Row("FLAG", "changelog", "not checked: the diff is too large")
    # A line of CHANGELOG.md, or a file of its own; an `upgrading` note goes beside an entry.
    added, _ = _entry_files(facts.diff)
    entries = [line for line in diff.get("CHANGELOG.md", []) if line.startswith("+- ")]
    entries += [path for path in added if not path.endswith(".upgrading.md")]
    if facts.author in DEPENDABOT or options.no_changelog:
        return Row("OK", "changelog", f"not recorded for this task ({len(entries)} added)")
    return Row("OK" if len(entries) == 1 else "BLOCK", "changelog", f"{len(entries)} entries added")


def _pending_entries(facts: Facts) -> list[Row]:
    _, touched = _entry_files(facts.diff or "")
    if not touched:
        return []
    detail = "edits, renames or deletes another's pending entry: " + ", ".join(touched)
    return [Row("FLAG", "pending entries", detail)]


def _prepush(facts: Facts) -> Row:
    # The body may be prose or a table; CONTRIBUTING.md asks only that it names what did not run.
    body = COMMENT.sub("", facts.body)
    if not PREPUSH.search(body):
        verdict = "BLOCK" if _is_own(facts) else "FLAG"  # outside: CI runs the gates anyway
        return Row(verdict, "prepush", "the body does not say the prepush replay ran")
    if SKIPPED_STEPS.search(body):
        return Row("OK", "prepush", "ran; skipped steps named")
    return Row("FLAG", "prepush", "ran; skipped steps not named")


def _risk(facts: Facts, diff: dict[str, list[str]]) -> list[Row]:
    rows: list[Row] = []
    risky = [f for f in facts.files if matches(f, RISKY)]
    if risky:
        shown = ", ".join(risky[:6]) + (" ..." if len(risky) > 6 else "")
        rows.append(Row("FLAG", "risky area", "reviewer: " + shown))
    gate_files = [f for f in facts.files if matches(f, GATE_FILES)]
    gate_lines = [
        f"{path}: {line[:90]}"
        for path, lines in diff.items()
        for line in lines
        if line[0] == "+"
        and GATE_LINES.search(EXPLAINED_IGNORE.sub("", line))
        and not path.startswith("docs/")
    ]
    if gate_files or gate_lines:
        rows.append(Row("FLAG", "gate touched", "; ".join(gate_files + gate_lines[:5])))
    else:
        rows.append(Row("OK", "gate touched", "none"))
    return rows


def _is_own(facts: Facts) -> bool:
    return not facts.fork and facts.branch.startswith(OWN_BRANCH_PREFIX)


def _origin(facts: Facts) -> Row:
    if _is_own(facts):
        return Row("OK", "origin", f"own branch {facts.branch}")
    where = f"branch {facts.branch}" + (" of a fork" if facts.fork else "")
    return Row(
        "FLAG", "origin", f"{where} was not made by our sessions: reviewer, and read the diff"
    )


def _terms(facts: Facts) -> Row:
    if _is_own(facts):
        return Row("OK", "terms", "our own branch")
    if facts.author in DEPENDABOT:
        return Row("OK", "terms", "Dependabot has no description of its own to tick")
    boxes = TERMS_LINE.findall(NOT_SHOWN.sub("", facts.body))
    if any(box != " " for box in boxes):
        return Row("OK", "terms", "agreed to in the description")
    what = "is there but not ticked" if boxes else "is missing from the description"
    detail = f"outside contribution: the template's `I have read the terms ...` line {what}"
    return Row("BLOCK", "terms", detail)


def evaluate(facts: Facts, options: Options) -> "list[Row]":
    """The table: one row per thing worth knowing before merging."""
    diff = lines_by_file(facts.diff or "")
    rows = [_checks(facts), _history(facts), *_mergeable(facts), _scope(facts, options)]
    rows += [_goldens(facts, options, diff), _changelog(facts, options, diff), _prepush(facts)]
    rows += _pending_entries(facts)
    rows += _risk(facts, diff)
    if facts.diff is None:
        detail = "too large for GitHub to send (over 300 files or 20,000 lines): review by hand"
        rows.append(Row("FLAG", "diff", detail))
    if facts.comments is not None:
        posted = [url for url in facts.comments if url not in options.allowed_comments]
        detail = ", ".join(posted) if posted else "none since the session started"
        if not posted:
            detail += " (a review approved without text is not listed)"
        rows.append(Row("BLOCK" if posted else "OK", "public comments", detail))
    rows += [
        _origin(facts),
        _terms(facts),
        Row("FLAG" if facts.is_draft else "OK", "draft", str(facts.is_draft)),
    ]
    rows += _queue(facts, options, rows)
    return rows


def verdict(rows: "list[Row]") -> str:
    """One line for the whole table."""
    kinds = {row.verdict for row in rows}
    if "BLOCK" in kinds:
        return "NOT DONE"
    if "WAIT" in kinds:
        return "WAITING"
    if "FLAG" in kinds:
        return "DONE, needs review or a decision"
    return "DONE"


def table(rows: "list[Row]") -> str:
    """The rows as aligned columns."""
    width = max(len(row.check) for row in rows)
    return "\n".join(f"{row.verdict:<5}  {row.check:<{width}}  {row.detail}" for row in rows)


class GhError(Exception):
    """`gh` failed: GitHub could not be read, which says nothing about the pull request."""


def gh(*args: str) -> str:
    """Run `gh`, returning its output; raise `GhError` with its message if it fails."""
    try:
        done = subprocess.run(  # noqa: S603 -- gh, found on PATH
            ["gh", *args],  # noqa: S607
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as error:  # gh is not installed, or not on PATH
        raise GhError(f"gh could not be run: {error}") from error
    if done.returncode != 0:
        raise GhError(f"gh {' '.join(args)} failed: {done.stderr.strip()}")
    return done.stdout


def nonempty_lines(text: str) -> "list[str]":
    """The lines of `gh api --paginate --jq` output, one item each."""
    return [line for line in text.splitlines() if line]


def threads_of(pr: int, body: str) -> "set[int]":
    """The pull request's number and the issues its body references (`#12`): its own threads."""
    return {pr, *(int(n) for n in re.findall(r"(?<![\w/])#(\d+)", body))}


def posted_by_me(repo: str, since: str, threads: "set[int]") -> "list[str]":
    """Links to the comments the signed-in account wrote since `since` on `threads`, every page.

    Comments on other issues are not the pull request's doing (the orchestrator writes there).
    """
    me = gh("api", "user", "--jq", ".login").strip()
    found: list[str] = []
    when = urllib.parse.quote(since, safe=":")  # a `+` in a query string is a space
    for kind in ("issues/comments", "pulls/comments"):
        pages = gh(
            "api", f"repos/{repo}/{kind}?since={when}&per_page=100", "--paginate",
            "--jq", r'.[] | "\(.user.login)\t\(.html_url)\t\(.issue_url // .pull_request_url)"',
        )  # fmt: skip
        for line in nonempty_lines(pages):
            login, url, thread = line.split("\t")
            number = thread.rsplit("/", 1)[-1]
            if login == me and number.isdigit() and int(number) in threads:
                found.append(url)
    return found


def _json_lines(path: str, jq: str) -> "list[dict[str, Any]]":
    """Every page of `path`, one object per item `jq` selects."""
    found = gh("api", path, "--paginate", "--jq", f"{jq} | @json")
    return [json.loads(line) for line in nonempty_lines(found)]


def _runs(repo: str, query: str) -> "list[dict[str, Any]]":
    """The workflow runs matching `query`, trimmed to what the history reads."""
    jq = (
        ".workflow_runs[] | {id, head_branch, head_sha, run_attempt, conclusion, created_at, "
        "head_repository: .head_repository.full_name}"
    )
    return _json_lines(f"repos/{repo}/actions/runs?{query}&per_page=100", jq)


def required_checks(repo: str, base: str) -> "set[str]":
    """The names the base branch requires (none listed means every job counts)."""
    jq = (
        '.[] | select(.type == "required_status_checks") '
        "| .parameters.required_status_checks[].context"
    )
    path = f"repos/{repo}/rules/branches/{base}"
    return set(nonempty_lines(gh("api", path, "--paginate", "--jq", jq)))


def read_reds(pr: int, repo: str, data: "dict[str, Any]") -> "list[Red]":
    """Every required check that failed on any head of the pull request, merge queue included.

    Read from the runs, not from the commits: a force-pushed head keeps its runs. Jobs are read
    only for runs that did not simply succeed, or that were rerun.
    """
    end = data.get("closedAt")
    window = f"{data['createdAt']}..{end}" if end else f">={data['createdAt']}"
    created = "created=" + urllib.parse.quote(window, safe=":.")
    base, branch = data["baseRefName"], data["headRefName"]
    source: dict[str, Any] = data.get("headRepository") or {}  # null once a fork is deleted
    ours = source.get("nameWithOwner")
    own = [
        run
        for run in _runs(repo, f"branch={urllib.parse.quote(branch, safe='')}&{created}")
        if not ours or run["head_repository"] == ours
    ]
    # A queue run's own sha is the queue's merge commit: it tested the head of that moment.
    pushed = sorted((run["created_at"], run["head_sha"]) for run in own)

    def tested(when: str) -> str:
        before = [sha for at, sha in pushed if at <= when]
        return before[-1] if before else data["headRefOid"]

    queued = [
        {**run, "head_sha": tested(run["created_at"]), "queue": True}
        for status in ("failure", "cancelled", "timed_out")
        for run in _runs(repo, f"event=merge_group&status={status}&{created}")
        if run["head_branch"].startswith(f"gh-readonly-queue/{base}/pr-{pr}-")
    ]
    required = required_checks(repo, base)
    found: dict[tuple[str, int], Red] = {}
    for run in [*own, *queued]:
        if run["run_attempt"] == 1 and run["conclusion"] in QUIET_RUN:
            continue
        path = f"repos/{repo}/actions/runs/{run['id']}/jobs?filter=all&per_page=100"
        for job in _json_lines(path, ".jobs[] | {name, conclusion, run_attempt}"):
            name, attempt = job["name"], int(job["run_attempt"])
            if job["conclusion"] not in FAILED_JOB or (required and name not in required):
                continue
            red = Red(name, int(run["id"]), attempt, str(run["head_sha"]), bool(run.get("queue")))
            first = found.get((name, red.run))
            if first is None or attempt < first.attempt:
                found[name, red.run] = red
    return sorted(found.values(), key=lambda red: (red.run, red.check))


def is_queued(pr: int, repo: str) -> bool:
    """Whether auto-merge is on, or the pull request already sits in the merge queue."""
    owner, name = repo.split("/", 1)
    query = (
        "query($owner: String!, $name: String!, $number: Int!) { repository(owner: $owner, "
        "name: $name) { pullRequest(number: $number) { isInMergeQueue autoMergeRequest "
        "{ enabledAt } } } }"
    )
    jq = ".data.repository.pullRequest | .isInMergeQueue or (.autoMergeRequest != null)"
    answer = gh(
        "api", "graphql", "-f", f"query={query}", "-f", f"owner={owner}", "-f", f"name={name}",
        "-F", f"number={pr}", "--jq", jq,
    )  # fmt: skip
    return answer.strip() == "true"


def _diff(pr: int, repo: str) -> "str | None":
    """The pull request's diff, or None when GitHub refuses to send one that large."""
    try:
        return gh("pr", "diff", str(pr), "--repo", repo)
    except GhError as error:
        if "406" in str(error) or "too_large" in str(error) or "exceeded" in str(error):
            return None
        raise


def fetch(pr: int, repo: str, since: "str | None") -> Facts:
    """Read the facts from GitHub (read-only calls)."""
    fields = (
        "state,mergeable,headRefName,headRefOid,baseRefName,body,statusCheckRollup,author,isDraft,"
        "createdAt,closedAt,headRepository,isCrossRepository"
    )
    data = json.loads(gh("pr", "view", str(pr), "--repo", repo, "--json", fields))
    compare = json.loads(
        gh("api", f"repos/{repo}/compare/{data['baseRefName']}...{data['headRefOid']}")
    )
    # `gh pr view --json files` stops at 100 files; a golden move can be larger.
    names = gh("api", f"repos/{repo}/pulls/{pr}/files", "--paginate", "--jq", ".[].filename")
    reds = read_reds(pr, repo, data)
    since = since or data.get("createdAt")  # no launch time given: the pull request's own
    return Facts(
        state=data["state"],
        mergeable=data["mergeable"],
        is_draft=data["isDraft"],
        author=data["author"]["login"],
        body=data["body"] or "",
        files=nonempty_lines(names),
        checks=parse_checks(data["statusCheckRollup"]),
        diff=_diff(pr, repo),
        behind=int(compare.get("behind_by", 0)),
        branch=data["headRefName"],
        fork=data["isCrossRepository"],
        comments=posted_by_me(repo, since, threads_of(pr, data["body"] or "")) if since else None,
        head=data["headRefOid"],
        queued=data["state"] == "OPEN" and is_queued(pr, repo),
        reds=reds,
    )


#: Exit codes: 0 done or only flagged, 1 a BLOCK, 2 GitHub could not be read.
EXIT_BLOCK = 1
EXIT_GH_FAILED = 2


def main(argv: "Sequence[str] | None" = None) -> int:
    """Print the table and the verdict; exit 1 on a BLOCK, 2 if GitHub could not be read."""
    summary = (__doc__ or "").splitlines()[0]
    parser = argparse.ArgumentParser(description=summary)
    parser.add_argument("pr", type=int)
    parser.add_argument("--repo", default=DEFAULT_REPO, help="owner/name (default: %(default)s)")
    parser.add_argument(
        "--files",
        nargs="*",
        help="the brief's declared files or globs (default: the body's `Declared files:` line)",
    )
    parser.add_argument("--expect-goldens", type=int, help="how many golden files may move")
    parser.add_argument(
        "--since",
        help="ISO time the session was launched (default: when the pull request was opened); "
        "comments the signed-in account wrote since then block (agents and the maintainer share "
        "an account, so vouch for yours below)",
    )
    parser.add_argument(
        "--allow-comment", nargs="*", default=[], help="links of comments the maintainer wrote"
    )
    parser.add_argument(
        "--no-changelog",
        action="store_true",
        help="the brief said this task records no changelog entry (tests only, a follow-up)",
    )
    parser.add_argument(
        "--reviewed",
        metavar="SHA",
        help="the head the reviewer passed, so that a queued risky pull request does not block",
    )
    args = parser.parse_args(argv)
    try:
        facts = fetch(args.pr, args.repo, args.since)
    except GhError as error:
        print(f"could not read GitHub: {error}", file=sys.stderr)
        return EXIT_GH_FAILED
    options = Options(
        args.files, args.expect_goldens, args.no_changelog, args.allow_comment, args.reviewed
    )
    rows = evaluate(facts, options)
    print(table(rows))
    print("\nverdict:", verdict(rows))
    return EXIT_BLOCK if any(row.verdict == "BLOCK" for row in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
