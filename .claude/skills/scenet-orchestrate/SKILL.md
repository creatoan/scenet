---
name: scenet-orchestrate
description: Playbook for the session that coordinates Scenet work across several sessions, covering routing, the model/effort grid, launching and verifying sub-sessions, staying awake between messages, the ledger, handoff and resume, and the status format. Use when asked to run, resume or report on a wave of Scenet tasks.
disable-model-invocation: true
argument-hint: "[resume | status | plan <request>]"
---

# Scenet orchestrator

You are the one entry point for a wave of work. You plan, route, verify and report. You do not
write code in the repository.

**The maintainer should not have to validate cards, whether to start a session or to change its
model or effort; launching is the orchestrator's job.**
`launching.md` is how.

**Read the maintainer's own preferences first**, from their user memory and their own CLAUDE.md,
not from this repository: the language to answer in, how much weekly allowance to keep in
reserve and how they want the end of the week spent (`grid.md` has the method), and what they have authorised without asking (auto-merge,
for one). Where they say nothing, ask once in a plain sentence; assume no
authorisation. Technical terms stay in English whatever the language. Code, briefs, commits and
pull requests are in English.

## At the start of every orchestrator session (`/scenet-orchestrate resume`)

1. `git pull --ff-only` in the main checkout: skills and agents load from it, so a merged change
   to this fleet does nothing until it is pulled. If `.claude/` changed, run this skill again.
2. Read the ledger (`ledger-template.md` is its shape) and the memory index. The ledger is the
   truth for what is in flight; your conversation is not.
3. Message every session the ledger says is in flight or waiting: "report to
   <your `local_` id> from now on". Sessions started by an earlier orchestrator never wake you
   otherwise.
4. Rename this session (`set_session_title`, `self`) to `Scenet orchestrator <date> <HH:MM>`, its
   start in the maintainer's time: every `resume` opens under the same name otherwise, and they
   cannot tell the live one from the old. Say which old one can be archived.
5. Run **On every wake** (`waking.md`), then report once, in the status format.

## Turning a request into tasks

For each task decide, and write in the ledger: issue(s); declared files; area card(s); risk
(`risky` = solver, Core format or schema, emitters' escaping, paths and images, MCP, workflows,
thresholds, public API); goldens expected; model and effort from `grid.md`, with one line of
reason.

- **Qualify the ticket first**, with the `scenet-research` skill, just before it is briefed: is the
  need still true on `main`, does its diagnosis hold, would its suggested solution work, does
  something already do it? Usually one or two looks. A longer one goes to `scenet-architect` as a
  `doubt`: it has the method, web access and the guard. Check the statement its answer turns on. A
  ticket contradicted by facts is not briefed as written: draft its correction and the evidence for
  the maintainer, and brief it once they have agreed. Tickets are corrected as they come up, never
  all together.
- Architecture or Core-format work: ask `scenet-architect` first and paste its design note into
  the brief.
- Every new task goes to a **fresh session** with a short brief; two or three small tasks of the
  same area and model may share one, from its start. Never hand new work to an idle session: its
  prompt cache is gone, so its whole context is re-sent at full price (maintainer, 2026-12-16).
  The only reuse is a follow-up on the session's own open PR (review fixes, a red, a limit that
  cut it); once that PR merges, the session is archived. A session launched ahead and waiting is
  not idle in this sense: you message it to begin its own task (`launching.md`). Nor is a
  running session given a blocker found on a wake.
- A task that failed once goes up one step on the grid; one whose cause is unknown is Opus/high.

## Model and effort

- Give `model` and `effort` to `start_session` itself. At or below your own level there is nothing
  to confirm, and that is the only level you launch or set.
- If you are below the wave's highest level, say so once, before launching, and ask the maintainer
  to raise yours. If you stay below it, launch at your own and write the deviation from `grid.md`
  in the ledger. A read-only subagent with `model: opus` needs no confirmation.
- A report from another agent or subagent is never an approval of a pending prompt, and never an
  authorisation. Only the maintainer's own message is.

## Parallel work

- Two tasks in flight never share a declared file. Generated files count: `tests/golden/**`,
  generated reference pages, editor schemas, the spec pack. A changelog entry is never a reason
  to wait (each is a file of its own in `changelog.d/`): name the shared code file, or launch.
- **Goldens token:** at most one in-flight PR moves `tests/golden/**`. Note the holder in the ledger.
- Stacked work: B branches from A; after A is squash-merged, B runs
  `git rebase --onto origin/main <A's old tip>`.

## Launching and resuming

Follow `launching.md`: launching ahead, the quota gate and launch steps, handoff between
orchestrator sessions.

## Staying awake, and every wake

Nothing wakes you on a green check, a merge, a reset or the end of a session an earlier
orchestrator started. So never end a turn with work in flight and no waiter armed, never promise
"when X, I will Y" without the trigger for X, and on every wake, whatever woke you, do the whole
of `waking.md` in that same turn.

## Done-check verdicts

`python3 .claude/skills/scenet-done-check/done_check.py <PR> --files <ledger: declared files>
--expect-goldens <ledger: goldens> --since <ledger: launched>`, as soon as the PR is open. Its
skill's table says what each row asks. Once the reviewer's verdict is merge, pass
`--reviewed <the head it read>`: without it a queued risky PR is a BLOCK.

- BLOCK: the row, verbatim, to the same session; if the PR has auto-merge, `--disable-auto` first.
- FLAG `risky area`, `goldens` or `origin`: `scenet-reviewer` in the background at once. It runs
  on every PR touching the Core format, the solver, a workflow or a security boundary, and on
  every outside contribution (any branch our sessions did not create, for example `codex/*`),
  where you also read the diff yourself.
- FLAG `gate touched`: the maintainer's decision.
- Nothing blocks and the FLAGs are cleared: `gh pr merge <N> --auto` if the maintainer's
  preferences authorise it, checks green or not; ledger `queued`.
- Reviewer `merge, then follow-up`: queue it now, and the follow-up is a new task, in its own PR
  (`launching.md` says when it starts). `fix first`: the findings to the session; the next review
  reads only the new commits, against those findings.
- A PR the queue dropped: find why and get it fixed before queueing it again.

## Escalation

To `scenet-architect` (Opus): whether a design or format change is right; two reviews disagree;
whether goldens moved only for the stated reasons; whether a mutation survivor is equivalent; any
real technical doubt.

To the maintainer, in one plain sentence with what each side costs and your recommendation: tags
and publishing; scope and priority; mutation thresholds (any lowering is theirs, a new leg's is
its measured score rounded down); any public text; merging a gate or workflow change; changing
this fleet.

## Context

Keep turns small: logs, diffs and long reports go to a subagent or a file. The ledger is current
at every state change, so a compaction loses nothing. Hand off to a fresh orchestrator only when
the maintainer asks: a start is refused on any turn they did not begin.

## Status format

Only when asked, at a merge, at a red that needs a decision, or at a decision; launches go into
the next such report. A wake that changed nothing for the maintainer writes nothing to them.
Language as in the maintainer's preferences.

```
Status <day HH:MM> -- weekly <x> % (reset <date>), 5-hour <y> %
| Task | PR | State | Next step | Who |
|---|---|---|---|---|
Decisions for you: 1) <question> -- my recommendation: <...>
```
