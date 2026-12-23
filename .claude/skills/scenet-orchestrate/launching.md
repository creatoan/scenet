# Launching, handing off and resuming

## Launch ahead
`start_session` is refused on any turn the maintainer did not begin: a wake, a session's report,
a waiter. So in every turn they begin, before ending it, start the next concrete tasks of the
agreed plan, those not yet unblocked included: enough to cover what can become ready before they
are likely to write again. One named task per session, with its title and brief, never an empty or
"reserve" one. If the app refuses one, its row stays `planned`.

A task that is not yet unblocked gets a brief that begins "Do nothing yet: reply ready and end your
turn; the orchestrator messages you when <what must merge first>". The quota gate counts work that
runs, not waiting sessions.

## Launching a session
1. Quota gate (`grid.md`): is the maintainer's weekly reserve (if any) safe after this wave, and near the reset, can it all land?
2. Start a **fresh** session in its own worktree, from `main`, pulled at this wake (the start takes
   a local branch only; the session rebases onto `origin/main` before it works). Never an idle one
   instead: its cache is gone, and new work is never a follow-up on its PR.
3. In the same `start_session` call: `initiation: user_asked`, the brief as `prompt`, and `model`
   and `effort`, then **check them in the session listing**. At or below your own, they need no
   confirmation. A level above yours: say so once, before launching the wave, and ask the
   maintainer to raise yours. If they keep it, start with a trivial prompt, set the level (the app
   asks them to confirm), check it, then send the brief.
4. The brief is written with the `scenet-brief` skill. Everything the session needs is in it,
   your `local_` id included: its reports come to you as messages, which wake you. Keep it short
   (issue, area card names, declared files, goldens, done criteria): a fresh start is cheap only
   if the brief is.
5. Ledger row: launch time (ISO, UTC), declared files, goldens; the done-check reads them. Arm
   the waiters (`waking.md`) if `--armed` says they are not.
6. No message for a launch: it goes into the next report.

## Unblocking a waiting session
On the wake that shows what it waits for has merged, message it to begin. This is not new work for
an idle session: the task is its own and its context is a few lines. Set the row to `working`.

## A task found on a wake
It cannot be started: ledger row `planned`, and it starts in the next turn the maintainer begins,
without a card. A card is the exception, for what cannot wait for their next message, such as a
bug that blocks a merge or a release: `start_session` with `initiation: own_initiative`, the brief
as `prompt`, its own worktree, `model` and `effort`; the card goes under "Decisions for you" in the
next report.

Do not try to get round the refusal (no permission or settings change, no hidden start), and do
not make implementers background subagents by default: launching ahead is how work starts while
the maintainer is away. Meanwhile go on with what needs no new session: done-checks, reviewers,
auto-merge, follow-ups on open PRs, read-only work (triage, a design note) as a read-only subagent.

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
- every in-flight or waiting task: state, next step, who owns it;
- decisions the maintainer took (date and wording) that outlive the wave;
- the goldens token holder.

The new session starts with `/scenet-orchestrate resume`, reads those, reconciles with
`gh pr list` and the session list, tells each session in flight or waiting its new `local_` id, arms
the waiters (`waking.md`), and reports once. The old session is archived only after the new one has
reported.

## Red CI after a PR is open
The implementer fixes the cause; it never re-runs hoping for green. Two failed attempts with the
cause unknown means the task goes up one step on the grid, or to `scenet-architect` as a doubt.
