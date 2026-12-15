# Launching, handing off and resuming

## Launching a session
1. Quota gate (`grid.md`): is the weekly reserve safe after this wave?
2. Start the session with a trivial prompt, in its own worktree, from `origin/main`.
3. Set its model and effort, then **verify with the session listing**: a start may keep the
   starter's model rather than the one you asked for.
4. Send the brief written with the `scenet-brief` skill. Everything the session needs is in it,
   your `local_` id included: its reports come to you as messages, which wake you.
5. Ledger row with the launch time (ISO, UTC): the done-check's `--since` reads it.
   Arm the waiter (SKILL.md, "Staying awake") if none is armed.
6. One line to the maintainer: what, model/effort, why.

## A session that stalls or ends early
Read its last events before judging it. A session that stopped with unfinished work gets a
message "continue where you stopped: <what is left>"; a session that is blocked on a question
gets the answer. Do not start a second session on the same task: the first one has the context.

## Handoff between orchestrator sessions
Everything durable is in the ledger and the memory, never in the conversation:
- every in-flight task: state, next step, who owns it;
- decisions the maintainer took (date and wording) that outlive the wave;
- the goldens token holder and the quota log.

The new session starts with `/scenet-orchestrate resume`, reads those, reconciles with
`gh pr list` and the session list, tells each session in flight its new `local_` id, arms the
waiter, and reports once. The old session is archived only after the new one has reported.

## Red CI after a PR is open
The implementer fixes the cause; it never re-runs hoping for green. Two failed attempts with the
cause unknown means the task goes up one step on the grid, or to `scenet-architect` as a doubt.
