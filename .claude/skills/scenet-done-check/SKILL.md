---
name: scenet-done-check
description: Verify from facts that a Scenet pull request is really done (checks, scope, CHANGELOG, prepush, goldens, gate changes, risky areas, outside contributions, public comments) before trusting a session's report or enabling auto-merge. Use when an implementation session says it is done, when reading an outside contribution, or before `gh pr merge --auto`.
allowed-tools: Bash(python3 .claude/skills/scenet-done-check/done_check.py *), Bash(gh pr view *), Bash(gh pr diff *)
---

# Is it really done?

Never trust "done" from a report. Run the script, read the table, act on the verdict. The script
reads GitHub through `gh` and writes nothing.

```bash
python3 .claude/skills/scenet-done-check/done_check.py <PR> \
  --files <the brief's declared files or globs> \
  --expect-goldens <N from the brief, 0 if none> \
  --since <the session's launch time, ISO, from the ledger> \
  [--no-changelog]   # only if the brief said the task records no line
```

Exit codes: 0 done or only flagged, 1 a BLOCK, 2 GitHub could not be read (it says nothing about
the pull request: run it again). `--repo owner/name` overrides the repository. Without `--files` the scope is not checked, and the
table says so.

## Reading the verdict

| Row | Verdict | Do |
|---|---|---|
| any | BLOCK | Send the row, verbatim, to the same implementer: "done_check says: ... Fix it and report." Do not merge. |
| `checks` | WAIT | Nothing now. The orchestrator's background waiter wakes it when they finish; never poll in model turns. |
| `rebased` | FLAG | Fine for a merge queue, which rebases; ask for a rebase only if `mergeable` is not MERGEABLE. |
| `risky area` | FLAG | Run the `scenet-reviewer` subagent on the PR before auto-merge. |
| `origin` | FLAG | A branch our sessions did not make (for example `codex/*`): run the reviewer **and** read the diff yourself before anything else. |
| `goldens` | FLAG | More goldens moved than the brief expected: reviewer. |
| `gate touched` | FLAG | Read the lines. A threshold lowered, a test skipped, an ignore added, a workflow changed is **the maintainer's decision**: ask in one plain sentence with your recommendation. A gate *raised*, or a `pitfall-ok` that carries its reason, is fine. |
| `diff` | FLAG | GitHub would not send a diff this large (over 300 files or 20,000 lines), so the CHANGELOG, gate and golden lines were not read: review the file list by hand. |
| `mergeable` | WAIT | GitHub is still computing it after a push: ask again on the next wake. |
| `public comments` | BLOCK | The signed-in account (agents and the maintainer share it) posted since `--since`. Read the links; pass the maintainer's own with `--allow-comment <url>...`. |
| `declared files` | FLAG (no `--files`) | You forgot the scope; rerun with the brief's list. |
| `prepush` | BLOCK | The body never says the replay ran. Ask the author to run it and say which steps it skipped. |

Verdicts: `DONE`; `DONE, needs review or a decision` (do the FLAG rows first); `WAITING` (checks
still running); `NOT DONE` (a BLOCK). Whether to enable auto-merge on `DONE` is the maintainer's
standing decision, which lives in their own preferences, not here.

## What it cannot see

Correctness. A green table proves hygiene, not that the design is right. Risky areas still go to
the reviewer, and an outside contribution is read, not trusted.

The same script has unit tests with fixtures in `tests/test_done_check.py`; change them together.
