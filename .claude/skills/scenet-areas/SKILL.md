---
name: scenet-areas
description: Area cards for the Scenet repository (Core format, solver, testing and mutation, performance) giving the files, invariants, what to regenerate, known traps and who reviews. Use before changing code in one of these areas of Scenet, or when reviewing such a change.
---

# Scenet area cards

Read only the card(s) your brief names. Each card is short on purpose: it points at the normative
documents in the repository instead of repeating them. When a card and the repository disagree,
the repository wins; say so in your report so the card gets fixed.

| Card | Covers |
|---|---|
| `cards/core-format.md` | Panel and Page Core, the schema, the reader, the upgrade path, what emitters may and may not decide |
| `cards/solver.md` | `src/scenet/solve/`, Cassowary, how ties between candidates are broken |
| `cards/testing-mutation.md` | the suite's layers, mutation legs and the clean run, what breaks only there |
| `cards/performance.md` | measuring a speed or memory change, what must not move, the usual safe wins and their traps |
