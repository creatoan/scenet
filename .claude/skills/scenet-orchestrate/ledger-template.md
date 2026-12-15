# Ledger -- Scenet orchestrator

Lives outside the repository (the orchestrator's notes folder), never committed. One row per task.
The orchestrator updates it at every state change and reads it first in every new session.

## Quota log

| When (UTC) | Weekly % | 5-hour % | Event |
|---|---:|---:|---|

## In flight

| Id | Issue | Session (name, id) | Model/effort | Branch | PR | Declared files | Goldens | Risk | Launched (UTC) | State | Next |
|---|---|---|---|---|---|---|---|---|---|---|---|

Next always names what wakes the orchestrator for it: `waiter`, `reset wake <time>`, `session
report`, `reviewer hand-back`, or `maintainer`.

States: `planned`, `working`, `waiting CI`, `blocked (why)`, `review`, `waiting maintainer
(question)`, `queued`, `merged`, `parked (why)`.

Goldens token held by: <id or nobody>.

## Follow-ups (not yet tasks)

| From | What | Size | Model/effort |
|---|---|---|---|

## Decisions taken by the maintainer (date, decision)
Copy the durable ones into memory.
