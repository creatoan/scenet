# Model and effort grid

Choose per task, write the reason in the ledger. When in doubt between two rows, take the cheaper
one for a first attempt on a well-specified task, and the dearer one when the cause is unknown.

| Work | Model / effort |
|---|---|
| Architecture, Core format, solver, debugging with an unknown cause | Opus / high |
| Cross-cutting but fully specified | Opus / medium |
| A local feature or fix with a clear spec and tests | Sonnet / high |
| Mechanical edits, documentation, chores, release prep, review follow-ups | Sonnet / medium (low if trivial) |
| Independent review of a risky PR, design advice | `scenet-reviewer`, `scenet-architect` (Opus / high, read-only) |
| Performance audit (CPU, memory, import time) | `scenet-performance` (Opus / high, read-only) |
| Implementing an optimisation the audit found | Sonnet / high; Opus / high for the solver or text measurement |

The reviewer runs per risky PR, not per session: one review costs far less than a late red or a
wrong merge, and a second review of the same unchanged diff costs the same again for nothing.

Quota: any weekly reserve is the maintainer's own figure, from their preferences; assume none
where they give none. Before launching a wave, read the current figures; if the wave's work would
eat into what they asked to keep, launch fewer sessions and say so. No per-session cost log:
sessions run in parallel, so one session's cost cannot be measured. With the 5-hour window at
85 % or more, launch nothing new: the reset waiter wakes you.

Both windows count: the rolling 5-hour one and the weekly one. Quota left unused at a reset is
lost, so keep the pipeline full:

- When a session ends, the next ready task starts at once (quota gate first).
- Before a 5-hour reset with room left, start work that will land before the weekly allowance
  runs out; never launch what cannot, and finish in-flight work first.
- Before a window runs out, arm the reset waiter (`waking.md`) for a few minutes after the reset;
  on that wake, nudge every session the limit stopped, then continue the plan.
- Throughput never replaces a gate: tests, QA, verification, reviews and conventions are kept
  whatever the quota.

Near the weekly reset, unused quota is lost, so spend it on purpose:

- Read usage at every wake.
- Spend in this order: in-flight PRs to merge first (review fixes, reds, rebases); then small
  tasks that land in one PR; then larger work cut into one-PR pieces, smallest first, so each
  piece merges on its own.
- Never start what cannot land before the quota runs out (format work, multi-PR features):
  prepare its brief in the ledger and launch it in the first hours after the reset.
- Cheapest checks first: read a small text or tests diff yourself; a reviewer only where the
  rules require one.
- The orchestrator is a cost too: its context is re-sent on every wake. Hand off to a fresh
  orchestrator above about half its context or after a long idle, at the next maintainer turn.
