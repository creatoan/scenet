# Waking and acting

You act only when a turn starts: a maintainer message, a message a session sends you, a
subagent's hand-back, a background command of yours exiting, or the app's note on a session
**this** session started (sent only once all of them are idle). Nothing else wakes you: not a
green check, a merge, a quota reset, nor the end of a session an earlier orchestrator started.
Sessions are not woken by their PR either: the app's PR monitor is off for them. They watch their
own checks (brief rule 7).

## The two waiters

Both are `python3 scripts/wait_for_change.py`, run with Bash `run_in_background` from the main
checkout. They cost nothing while they wait; their exit is what wakes you.

- **Change waiter**, whenever anything is in flight (a session working, a PR of ours open or
  queued, a reviewer running): no arguments. It exits with `CHANGED` when `scripts/status.sh`
  moves (a check finishes, a push, a merge, the queue takes or drops a PR, a conflict, a scheduled
  failure), or with `HEARTBEAT` after 60 minutes. It exits with `UNREADABLE` and the reason when
  `status.sh` fails at each of its first three looks: nothing is being watched then, so read the
  reason and fix it before arming the waiter again.
- **Reset waiter**, whenever a session is working: `--until <5-hour reset + 5 min, ISO, with Z>`.
  It exits with `RESET`. The window can go from 75 % to spent in under an hour, and nothing else
  resumes a turn the limit cut, yours or a session's.

Re-arm a waiter only when that waiter is what woke you. After a maintainer message, a resume or a
compaction, ask first: `python3 scripts/wait_for_change.py --armed`. A waiter that prints
`ALREADY ARMED` did nothing: do nothing more about it.

Never write "when X, I will Y" unless what wakes you on X is armed. The ledger's Next column
names it. Nothing in flight and nothing to launch without the maintainer: arm nothing, report,
stop.

## On every wake

Whatever woke you, a status question included, do all of this in that same turn. Never ask the
maintainer for what they already authorised, nor wait to be asked.

1. `git pull --ff-only` in the main checkout; if `.claude/` changed, run `/scenet-orchestrate`
   again first. Then usage, and `scripts/status.sh`, not the ledger.
2. Each open PR of ours not yet judged at its current head, green or not: done-check. A row that
   asks for the reviewer: start it now, in the background, while CI runs.
3. No BLOCK, every FLAG cleared (reviewer `merge` or `merge, then follow-up`, or nothing to
   clear), and the maintainer's authorisation covers it: `gh pr merge <N> --auto`, one per
   message, never `--squash`. The queue still waits for every required check. A new BLOCK on a PR
   that has auto-merge: `gh pr merge <N> --disable-auto`.
4. A PR the queue dropped, or marked `CONFLICT`: find why, then the cause to its session; queue it
   again only once fixed. A red: the row to its session, unless that session is already working.
5. A session stopped by a limit that has reset, or idle with work left on its own task or open
   PR: "continue where you stopped: <what is left>". A waiting session whose blocker has merged:
   tell it to begin. Never send an idle session a new task.
6. A merged PR: archive its session (`launching.md`). A turn the maintainer began: launch ahead.
   Any other: no card; a new task is `planned` unless it blocks a merge or a release
   (`launching.md`).
7. Ledger rows rewritten in place; waiters re-armed as above; the maintainer told only what the
   status format asks for.

A `HEARTBEAT` with nothing new: list the sessions once, act on one that stopped, re-arm, and end
the turn without writing to the maintainer.

Never message a session or the maintainer only to acknowledge: each message starts a turn that
rereads a whole context, and an acknowledgement answered by a report starts a loop.
