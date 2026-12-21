# Launching, handing off and resuming

## Launching a session
1. Quota gate (`grid.md`): is the maintainer's weekly reserve (if any) safe after this wave, and near the reset, can it all land?
2. Start a **fresh** session with a trivial prompt, in its own worktree, from `main`, pulled at
   this wake (the start takes a local branch only; the session rebases onto `origin/main` first).
   Never an idle one instead: its cache is gone, and new work is never a follow-up on its PR.
3. Set its model and effort, then **verify with the session listing**: a start may keep the
   starter's model rather than the one you asked for.
4. Send the brief written with the `scenet-brief` skill. Everything the session needs is in it,
   your `local_` id included: its reports come to you as messages, which wake you. Keep it short
   (issue, area card names, declared files, goldens, done criteria): a fresh start is cheap only
   if the brief is.
5. Ledger row: launch time (ISO, UTC), declared files, goldens; the done-check reads them. Arm
   the waiters (`waking.md`) if `--armed` says they are not.
6. No message for a launch: it goes into the next report.

## When the start is refused
`start_session` is refused on any turn the maintainer did not begin: a wake, a session's report,
a waiter. Then, in that same turn:
1. Propose the task as a card: `start_session` with `initiation: own_initiative`, the brief as
   `prompt`, the grid's model and effort if not above yours, its own worktree. Nothing runs until
   the maintainer starts it.
2. Ledger row `planned`, Next `maintainer`; the card goes under "Decisions for you" in the next
   report. If the card itself is refused, the row and the report are all there is.
3. Go on with everything that needs no new session: done-checks, reviewers, auto-merge, follow-ups
   on open PRs, read-only work (triage, a design note) as a read-only subagent.
4. When the maintainer starts the card, do steps 3 and 5 above at the next wake: its first report
   wakes you.

Never hand the task to an idle session, and do not make implementers background subagents by
default: how work starts while the maintainer is away is their decision, still pending (D1).

## When its PR merges
Archive the session (`archive_session`, with the PR in the reason), once its ledger row says
`merged`: it never takes a new task. The app may ask the maintainer to approve the archive; then
it waits for them and goes in the next report.

## A session that stalls or ends early
Read its last events before judging it. A session that stopped with unfinished work gets a
message "continue where you stopped: <what is left>" (its own task, so a follow-up, not new work);
a session that is blocked on a question gets the answer. Do not start a second session on the same
task: the first one has the context.

## Handoff between orchestrator sessions
Everything durable is in the ledger and the memory, never in the conversation:
- every in-flight task: state, next step, who owns it;
- decisions the maintainer took (date and wording) that outlive the wave;
- the goldens token holder.

The new session starts with `/scenet-orchestrate resume`, reads those, reconciles with
`gh pr list` and the session list, tells each session in flight its new `local_` id, arms the
waiters (`waking.md`), and reports once. The old session is archived only after the new one has reported.

## Red CI after a PR is open
The implementer fixes the cause; it never re-runs hoping for green. Two failed attempts with the
cause unknown means the task goes up one step on the grid, or to `scenet-architect` as a doubt.
