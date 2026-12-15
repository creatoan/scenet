# Launching, handing off and resuming

## Launching a session
1. Quota gate (`grid.md`): is the weekly reserve safe after this wave?
2. Start the session with a trivial prompt, in its own worktree, from `main`, pulled at this wake
   (the start takes a local branch only; the session rebases onto `origin/main` first).
   A start is refused on any turn the maintainer did not begin. Then: a warm idle session of the
   same area with its context under about 40 %, by message, its model and effort set to the
   grid's first; otherwise propose it as a card and name it under "Decisions for you".
3. Set its model and effort, then **verify with the session listing**: a start may keep the
   starter's model rather than the one you asked for.
4. Send the brief written with the `scenet-brief` skill. Everything the session needs is in it,
   your `local_` id included: its reports come to you as messages, which wake you.
5. Ledger row: launch time (ISO, UTC), declared files, goldens; the done-check reads them. Arm
   the waiters (`waking.md`) if `--armed` says they are not.
6. No message for a launch: it goes into the next report.

## A session that stalls or ends early
Read its last events before judging it. A session that stopped with unfinished work gets a
message "continue where you stopped: <what is left>"; a session that is blocked on a question
gets the answer. Do not start a second session on the same task: the first one has the context.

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
