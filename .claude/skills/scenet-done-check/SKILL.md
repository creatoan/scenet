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
  [--reviewed <sha>]  # only once the reviewer's verdict on that head is merge
  [--no-changelog]    # only if the brief said the task records no entry
```

Exit codes: 0 done or only flagged, 1 a BLOCK, 2 GitHub could not be read (it says nothing about
the pull request: run it again). `--repo owner/name` overrides the repository. Without `--files` the scope is read from the body's
`Declared files:` line (brief rule 6); with neither it is not checked, and the table says so.
Without `--since`, comments are read from the pull request's creation.

## Reading the verdict

| Row | Verdict | Do |
|---|---|---|
| any | BLOCK | Send the row, verbatim, to the same implementer: "done_check says: ... Fix it and report." Do not merge. |
| `checks` | WAIT | Not a reason to hold auto-merge: if nothing else blocks, queue it now; the queue waits for every required check, and the waiter wakes you when they finish. Never poll in model turns. |
| `red history` | BLOCK | A required check failed, then was rerun or requeued on the same head. Send it to the implementer: the cause is a bug until the log shows otherwise. An infrastructure fault is judged the same way; a new head (a rebase) turns the row into the FLAG below. |
| `red history` | FLAG | A required check failed on an earlier head: read that run and check that a commit between the two heads fixes the cause, not merely outruns it. |
| `review before queue` | BLOCK | Auto-merge is on (or the PR is in the queue) and a row asks for the reviewer. Disable auto-merge, or, once the reviewer's verdict is merge, rerun with `--reviewed <the head it read>`; a later push brings the BLOCK back. |
| `changelog` | BLOCK | Not exactly one new entry: a file added to `changelog.d/` (an `upgrading` note and the README do not count), or, on an older branch, a `- ` line in `CHANGELOG.md`. Both together make two. A release pull request runs with `--no-changelog`: it gathers the entries. |
| `pending entries` | FLAG | The pull request edits, renames or deletes an entry that was already waiting: check that it may. A release pull request deletes them all, and there that is expected. |
| `rebased` | FLAG | Fine for a merge queue, which rebases; ask for a rebase only if `mergeable` is not MERGEABLE. |
| `risky area` | FLAG | Run the `scenet-reviewer` subagent on the PR before auto-merge. |
| `origin` | FLAG | A branch our sessions did not make (for example `codex/*`, or any branch of a fork, a `claude/*` one included): run the reviewer **and** read the diff yourself before anything else. |
| `terms` | BLOCK | An outside pull request whose description lacks the template's ticked line agreeing to [the terms](../../../CONTRIBUTING.md#the-terms-you-contribute-under). Ask its author to tick it: never tick or add it for them. Our own branches and Dependabot (known by its author) are OK. |
| `goldens` | FLAG | More goldens moved than the brief expected: reviewer. |
| `gate touched` | FLAG | Read the lines. A threshold lowered, a test skipped, an ignore added, a workflow changed is **the maintainer's decision**: ask in one plain sentence with your recommendation. A gate *raised*, or a `pitfall-ok` that carries its reason, is fine. An ignore that names its rule and gives a reason (AGENTS.md) is not flagged at all. |
| `diff` | FLAG | GitHub would not send a diff this large (over 300 files or 20,000 lines), so the changelog, gate and golden lines were not read: review the file list by hand. |
| `mergeable` | WAIT | GitHub is still computing it after a push: ask again on the next wake. |
| `public comments` | BLOCK | The signed-in account (agents and the maintainer share it) posted since `--since` on the pull request or on an issue its body references (`#N`); comments on other issues are ignored. Read the links; pass the maintainer's own with `--allow-comment <url>...`. |
| `declared files` | FLAG (no `--files`, and no `Declared files:` line in the body) | Rerun with the ledger's list. |
| `prepush` | BLOCK | The body of our own branch never says the replay ran. Ask the author to run it and say which steps it skipped. |
| `prepush` | FLAG | An outside pull request that does not say it ran: CI runs the gates anyway, so read its checks. |

Verdicts: `DONE`; `DONE, needs review or a decision` (do the FLAG rows first); `WAITING` (checks
still running, or none reported yet); `NOT DONE` (a BLOCK). Auto-merge needs no BLOCK and every
FLAG cleared, not green checks; whether to enable it at all is the maintainer's standing
decision, which lives in their own preferences, not here.

## What it cannot see

Correctness. A green table proves hygiene, not that the design is right. Risky areas still go to
the reviewer, and an outside contribution is read, not trusted.

The same script has unit tests with fixtures in `tests/test_done_check.py`; change them together.
