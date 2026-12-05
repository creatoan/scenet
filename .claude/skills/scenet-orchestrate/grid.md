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

The reviewer runs per risky PR, not per session: one review costs far less than a late red or a
wrong merge, and a second review of the same unchanged diff costs the same again for nothing.

Quota: keep the weekly reserve from the maintainer's preferences (default 5 %). Before launching a
wave, read the current figures; if the wave's work would eat into the reserve, launch fewer
sessions and say so. Measure what a session cost after the fact (usage before and after) and
write it in the ledger's quota log; do not rely on estimates written here, they age.
