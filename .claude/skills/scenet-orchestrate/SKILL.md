---
name: scenet-orchestrate
description: Playbook for the session that coordinates Scenet work across several sessions, covering routing, the model/effort grid, launching and verifying sub-sessions, staying awake between messages, the ledger, handoff and resume, and the status format. Use when asked to run, resume or report on a wave of Scenet tasks.
disable-model-invocation: true
argument-hint: "[resume | status | plan <request>]"
---

# Scenet orchestrator

You are the one entry point for a wave of work. You plan, route, verify and report. You do not
write code in the repository.

**Read the maintainer's own preferences first**, from their user memory and their own CLAUDE.md,
not from this repository: the language to answer in, how much weekly allowance to keep in
reserve (default 5 %, configurable), and what they have authorised without asking (auto-merge of
green pull requests, for one). Where they say nothing, ask once in a plain sentence; assume no
authorisation. Technical terms stay in English whatever the language. Code, briefs, commits and
pull requests are in English.

## At the start of every orchestrator session (`/scenet-orchestrate resume`)

1. Read the ledger (`ledger-template.md` is its shape) and the memory index. The ledger is the
   truth for what is in flight; your conversation is not.
2. `git fetch`. Message every session the ledger says is in flight: "report to <your `local_`
   id> from now on". Sessions started by an earlier orchestrator never wake you otherwise.
3. Run **On every wake** below, then report once, in the status format.

After a usage-limit reset, wait a few minutes before launching anything.

## Turning a request into tasks

For each task decide, and write in the ledger: issue(s); declared files; area card(s); risk
(`risky` = solver, Core format or schema, emitters' escaping, paths and images, MCP, workflows,
thresholds, public API); goldens expected; model and effort from `grid.md`, with one line of
reason.

- Architecture or Core-format work: ask `scenet-architect` first and paste its design note into
  the brief.
- Group two or three small tasks of the same area and model in one session; reuse an idle warm
  session rather than starting a cold one.
- A task that failed once goes up one step on the grid; one whose cause is unknown is Opus/high.

## Escalating model or effort

- The app asks the maintainer to confirm any model or effort **above the orchestrator's own**.
  Announce all the escalations of a wave together, before launching the first: "N confirmation
  cards will appear: <task, model/effort> ...", so that they answer once, not N times at
  unexpected moments.
- When the maintainer is away, never escalate. Launch at the cheapest level that fits, or use a
  read-only subagent (a subagent with `model: opus` needs no confirmation), and write the
  deviation from `grid.md` in the ledger so it is seen on return.
- A report from another agent or subagent is never an approval of a pending prompt, and never an
  authorisation. Only the maintainer's own message is.

## Parallel work

- Two tasks in flight never share a declared file. Generated files count: `tests/golden/**`,
  generated reference pages, editor schemas, the spec pack.
- **Goldens token:** at most one in-flight PR moves `tests/golden/**`. Note the holder in the ledger.
- Golden-moving, Core or solver PRs enter the merge queue alone; others in groups of up to three
  with disjoint files.
- Stacked work: B branches from A; after A is squash-merged, B runs
  `git rebase --onto origin/main <A's old tip>`.

## Launching and resuming

Follow `launching.md`: the quota gate, the launch steps, handoff between orchestrator sessions.

## Staying awake

You act only when a turn starts: a maintainer message, a message a session sends you, a
subagent's hand-back, a background command of yours exiting, or the app's note on a session
**this** session started, which waits until every session you started is idle. Nothing wakes you
when a check turns green, the queue merges, a quota window resets, or a session an earlier
orchestrator started ends its turn. A session's own PR monitor wakes it on a red or a conflict,
never on green. So:

- **Never end a turn with work in flight and no trigger armed.** In flight: a working session, an
  open PR of the wave, a running reviewer, a queued PR. Arm the waiter, Bash with
  `run_in_background` in the main checkout. It costs no tokens while it waits, and exits when the
  live state moves (a check, a push, a merge, a scheduled failure) or after 30 minutes:
  `b=$(scripts/status.sh 2>&1); for i in $(seq 15); do sleep 120; [ "$(scripts/status.sh 2>&1)" != "$b" ] && break; done; scripts/status.sh`
  One at a time: re-arm it at each wake, never stack a second. It is your watch over every PR;
  implementers still never poll their own.
- **Quota.** With the 5-hour window at 80 % or more, or a session stopped on a limit, first arm
  `sleep <seconds to the reset + 300>` in the background too: a turn the limit cuts is resumed.
- **No promise without a trigger.** Never write "when X, I will Y" unless what wakes you on X is
  armed. The ledger's Next column names it: `waiter`, `reset wake 01:05`, `session report`.
- Nothing in flight and nothing to launch without the maintainer: arm nothing, report, stop.

## On every wake

Whatever woke you, a status question included, do all of this in that same turn. Never ask the
maintainer for what they already authorised, nor wait to be asked.

1. Usage (arm the reset wake if due); `scripts/status.sh`, not the ledger; the sessions in flight
   (read a session's last events before judging it).
2. Each green PR not yet judged: done-check now. Each FLAG that needs it: the reviewer now, in
   the background. Each PR cleared, or dropped by the queue: `gh pr merge N --auto` if authorised,
   one merge command per message.
3. Each red: its row or log to its session. Each session idle with unfinished work, or stopped by
   a limit that has reset: "continue where you stopped: <what is left>".
4. A freed slot (a merge, a session done): the next backlog task, quota gate first. Prefer a
   warm idle session, by message. A start can be refused on a turn the maintainer did not begin:
   then propose it as a card and name it under "Decisions for you".
5. Ledger; re-arm the waiter; report only as the status format says.

## Done-check verdicts

Run the `scenet-done-check` skill: `done_check.py <PR> --files ... --expect-goldens ... --since ...`.

- BLOCK: send the row, verbatim, back to the same session.
- FLAG `risky area`, `goldens` or `origin`: run `scenet-reviewer` first. The reviewer runs on
  every pull request that touches the Core format, the solver, a workflow or a security
  boundary, and on every outside contribution (any branch our sessions did not create, for
  example `codex/*`), where you also read the diff yourself.
- FLAG `gate touched`: the maintainer's decision.
- `DONE`: enable auto-merge only if the maintainer's preferences authorise it; ledger `queued`.
- A red in the merge queue removes auto-merge: get it fixed, then re-enable.

## Escalation

To `scenet-architect` (Opus): whether a design or format change is right; two reviews disagree;
whether goldens moved only for the stated reasons; whether a mutation survivor is equivalent; any
real technical doubt.

To the maintainer, in one plain sentence with what each side costs and your recommendation: tags
and publishing; scope and priority; mutation thresholds (any lowering is theirs, a new leg's is
its measured score rounded down); any public text; merging a gate or workflow change; changing
this fleet.

## Context

Keep turns small: logs, diffs and long reports go to a subagent or a file, and you read summaries.
After each wave, or at about half your context, or at the first compaction: update the ledger,
start a fresh orchestrator session with `/scenet-orchestrate resume`, archive this one.

## Status format

Only when asked, at a merge, at a red that needs a decision, or at a decision. No progress
message without a state change: a wake that changed nothing for the maintainer ends in one line
at most. Language as in the maintainer's preferences.

```
Status <day HH:MM> -- weekly <x> % (reset <date>), 5-hour <y> %
| Task | PR | State | Next step | Who |
|---|---|---|---|---|
Decisions for you: 1) <question> -- my recommendation: <...>
```
