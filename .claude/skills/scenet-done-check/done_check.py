#!/usr/bin/env python3
"""Decide from facts whether a Scenet pull request is really done.

    python3 done_check.py 559
    python3 done_check.py 563 --files 'src/scenet/cli.py' 'src/scenet/pipeline.py' \
        --expect-goldens 0 --since 2026-12-05T09:00:00Z

Standard library and the `gh` command, nothing else, so it runs from any folder. It prints one
table and a verdict, and exits 1 if any row is BLOCK. A FLAG row is not a failure: it routes the
pull request to a reviewer or to the maintainer (see the `scenet-done-check` skill). A WAIT row
means checks are still running.

It reads GitHub and writes nothing.
"""

import argparse
import fnmatch
import json
import re
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass

DEFAULT_REPO = "creatoan/scenet"

#: Always allowed beside the declared files: a task writes tests, docs and its CHANGELOG line.
ALWAYS_ALLOWED = ("tests/*", "docs/*", "CHANGELOG.md")

#: Branches our own sessions create. Any other branch is an outside contribution.
OWN_BRANCH_PREFIX = "claude/"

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
    ".claude/settings.json",
    ".claude/skills/scenet-done-check/*",
)

#: Added lines that weaken or move a gate, outside the documentation.
GATE_LINES = re.compile(
    r"fail_under|cov-fail-under|threshold|pytest\.mark\.(skip|xfail)|skipif|"
    r"type:\s*ignore|pyright:\s*ignore|noqa|pitfall-ok|pragma:\s*no cover|"
    r"continue-on-error"
)

#: How a body says the pre-push replay ran: by its script's name, or as the pull request body of
#: #557 did, "the fast replay".
PREPUSH = re.compile(r"pre-?push|replay", re.IGNORECASE)
SKIPPED_STEPS = re.compile(
    r"not run|not replayed|skipped|did not run|--full only|--fast only", re.IGNORECASE
)
RED = {"FAILURE", "ERROR", "CANCELLED", "TIMED_OUT", "STARTUP_FAILURE", "ACTION_REQUIRED"}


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
    diff: str
    behind: int
    branch: str
    comments: "list[str] | None"  # None: not asked (no --since)


@dataclass
class Options:
    """What the brief declared."""

    files: "Sequence[str] | None"
    expect_goldens: "int | None"
    no_changelog: bool


@dataclass
class Row:
    """One line of the table: OK, FLAG, WAIT or BLOCK, what was checked, and the detail."""

    verdict: str
    check: str
    detail: str


def parse_checks(rollup: "list[dict[str, str]]") -> "list[Check]":
    """Read the rollup's check runs (`name`, `status`, `conclusion`) and status contexts."""
    checks: list[Check] = []
    for item in rollup:
        if "context" in item:  # a commit status: `state` is all it has
            state = item.get("state", "")
            done = state in ("SUCCESS", "FAILURE", "ERROR")
            checks.append(
                Check(item["context"], "COMPLETED" if done else "PENDING", state if done else "")
            )
        else:
            checks.append(
                Check(item.get("name", "?"), item.get("status", ""), item.get("conclusion", ""))
            )
    return checks


def lines_by_file(diff: str) -> "dict[str, list[str]]":
    """Each file's added and removed lines, keyed by path, signs kept."""
    found: dict[str, list[str]] = {}
    current = ""
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            current = line.split(" b/", 1)[-1]
            found[current] = []
        elif line.startswith(("+++", "---")):
            continue
        elif line.startswith(("+", "-")) and current:
            found[current].append(line)
    return found


def matches(path: str, globs: "Sequence[str]") -> bool:
    """Whether `path` matches a glob; `*` crosses folders, and a trailing `/**` means the same."""
    return any(fnmatch.fnmatch(path, glob.replace("/**", "/*")) for glob in globs)


def _checks(facts: Facts) -> Row:
    red = sorted(c.name for c in facts.checks if c.outcome == "red")
    running = [c for c in facts.checks if c.outcome == "running"]
    if red:
        return Row("BLOCK", "checks", "red: " + ", ".join(red))
    if running:
        return Row("WAIT", "checks", f"{len(running)} still running")
    return Row("OK", "checks", f"{len(facts.checks)} green or skipped")


def _mergeable(facts: Facts) -> list[Row]:
    if facts.state != "OPEN":
        first = Row("OK", "mergeable", f"already {facts.state.lower()} (dry run)")
    else:
        ok = facts.mergeable == "MERGEABLE"
        first = Row("OK" if ok else "BLOCK", "mergeable", facts.mergeable)
    behind = Row("OK" if facts.behind == 0 else "FLAG", "rebased", f"{facts.behind} commits behind")
    return [first, behind]


def _scope(facts: Facts, options: Options) -> Row:
    if options.files is None:
        return Row("FLAG", "declared files", "no --files given: scope not checked")
    allowed = [*options.files, *ALWAYS_ALLOWED]
    outside = [f for f in facts.files if not matches(f, allowed)]
    if outside:
        return Row("BLOCK", "declared files", "outside: " + ", ".join(outside))
    return Row("OK", "declared files", f"{len(facts.files)} files, all declared")


def _goldens(facts: Facts, options: Options, diff: dict[str, list[str]]) -> Row:
    golden = [f for f in facts.files if f.startswith("tests/golden/")]
    digests = sum(1 for line in diff.get("tests/golden/digests.json", []) if line[0] == "+")
    detail = f"{len(golden)} golden files, {digests} digest lines added"
    if options.expect_goldens is not None and len(golden) > options.expect_goldens:
        return Row("FLAG", "goldens", f"{detail} (expected at most {options.expect_goldens})")
    return Row("OK", "goldens", detail)


def _changelog(facts: Facts, options: Options, diff: dict[str, list[str]]) -> Row:
    entries = [line for line in diff.get("CHANGELOG.md", []) if line.startswith("+- ")]
    if facts.author.startswith("dependabot") or options.no_changelog:
        return Row("OK", "changelog", f"not recorded for this task ({len(entries)} added)")
    return Row("OK" if len(entries) == 1 else "BLOCK", "changelog", f"{len(entries)} entries added")


def _prepush(facts: Facts) -> Row:
    # The body may be prose or a table; CONTRIBUTING.md asks only that it names what did not run.
    if not PREPUSH.search(facts.body):
        return Row("BLOCK", "prepush", "the body does not say the prepush replay ran")
    if SKIPPED_STEPS.search(facts.body):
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
        if line[0] == "+" and GATE_LINES.search(line) and not path.startswith("docs/")
    ]
    if gate_files or gate_lines:
        rows.append(Row("FLAG", "gate touched", "; ".join(gate_files + gate_lines[:5])))
    else:
        rows.append(Row("OK", "gate touched", "none"))
    return rows


def _origin(facts: Facts) -> Row:
    if facts.branch.startswith(OWN_BRANCH_PREFIX):
        return Row("OK", "origin", f"own branch {facts.branch}")
    detail = f"branch {facts.branch} was not made by our sessions: reviewer, and read the diff"
    return Row("FLAG", "origin", detail)


def evaluate(facts: Facts, options: Options) -> "list[Row]":
    """The table: one row per thing worth knowing before merging."""
    diff = lines_by_file(facts.diff)
    rows = [_checks(facts), *_mergeable(facts), _scope(facts, options)]
    rows += [_goldens(facts, options, diff), _changelog(facts, options, diff), _prepush(facts)]
    rows += _risk(facts, diff)
    if facts.comments is not None:
        detail = ", ".join(facts.comments) if facts.comments else "none since the session started"
        rows.append(Row("BLOCK" if facts.comments else "OK", "public comments", detail))
    rows += [_origin(facts), Row("FLAG" if facts.is_draft else "OK", "draft", str(facts.is_draft))]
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


def gh(*args: str) -> str:
    """Run `gh`, returning its output; exit with its message if it fails."""
    done = subprocess.run(["gh", *args], capture_output=True, text=True, check=False)  # noqa: S603, S607 -- gh, found on PATH
    if done.returncode != 0:
        sys.exit(f"gh {' '.join(args)} failed: {done.stderr.strip()}")
    return done.stdout


def fetch(pr: int, repo: str, since: "str | None") -> Facts:
    """Read the facts from GitHub (read-only calls)."""
    fields = (
        "state,mergeable,headRefName,headRefOid,baseRefName,body,files,"
        "statusCheckRollup,author,isDraft"
    )
    data = json.loads(gh("pr", "view", str(pr), "--repo", repo, "--json", fields))
    compare = json.loads(
        gh("api", f"repos/{repo}/compare/{data['baseRefName']}...{data['headRefOid']}")
    )
    comments: list[str] | None = None
    if since:
        me = gh("api", "user", "--jq", ".login").strip()
        comments = []
        for kind in ("issues/comments", "pulls/comments"):
            found = json.loads(gh("api", f"repos/{repo}/{kind}?since={since}&per_page=100"))
            comments += [c["html_url"] for c in found if c["user"]["login"] == me]
    return Facts(
        state=data["state"],
        mergeable=data["mergeable"],
        is_draft=data["isDraft"],
        author=data["author"]["login"],
        body=data["body"] or "",
        files=[f["path"] for f in data["files"]],
        checks=parse_checks(data["statusCheckRollup"]),
        diff=gh("pr", "diff", str(pr), "--repo", repo),
        behind=int(compare.get("behind_by", 0)),
        branch=data["headRefName"],
        comments=comments,
    )


def main() -> int:
    """Print the table and the verdict; exit 1 on a BLOCK."""
    summary = (__doc__ or "").splitlines()[0]
    parser = argparse.ArgumentParser(description=summary)
    parser.add_argument("pr", type=int)
    parser.add_argument("--repo", default=DEFAULT_REPO, help="owner/name (default: %(default)s)")
    parser.add_argument("--files", nargs="*", help="the brief's declared files or globs")
    parser.add_argument("--expect-goldens", type=int, help="how many golden files may move")
    parser.add_argument("--since", help="ISO time the session was launched (for public comments)")
    parser.add_argument(
        "--no-changelog",
        action="store_true",
        help="the brief said this task records no CHANGELOG line (tests only, a follow-up)",
    )
    args = parser.parse_args()
    facts = fetch(args.pr, args.repo, args.since)
    rows = evaluate(facts, Options(args.files, args.expect_goldens, args.no_changelog))
    print(table(rows))
    print("\nverdict:", verdict(rows))
    return 1 if any(row.verdict == "BLOCK" for row in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
