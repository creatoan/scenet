---
name: scenet-brief
description: The template for briefing a Scenet implementation session (feature, fix, docs, dependency, mutation survivors, release prep), with the standing rules and stop-and-report conditions. Use when writing a brief for a session that will work on the Scenet repository.
---

# Writing a Scenet brief

Fill every `<...>`. Delete a variant section that does not apply. Keep the standing rules as they
are: they are what `scenet-done-check` and the guard hook enforce, and an implementer that knows
them in advance does not trip on them.

Every new task goes to a fresh session, which pays for each line of the brief on every turn: keep
the rest short. Point at the issue and the area cards rather than pasting them; the architect's
design note is the one thing pasted whole.

```markdown
# Task <short name> -- <issue(s)>

**Goal:** <one sentence: what is true for a user when this merges>
**Issue(s):** #<n> -- its acceptance criteria win over this brief where they differ.
**Model/effort:** <model>/<effort>, because <one line>.
**Orchestrator:** `<its local_ id>` -- send it the end-of-turn reports rule 9 names.
**Area cards to read first:** <core-format | solver | testing-mutation | performance | none>
  (the `scenet-areas` skill: read `cards/<name>.md`).
**Declared files:** <paths or globs>. Tests, docs and the CHANGELOG line are always allowed.
**Goldens:** <none | expected: which examples and why>.
**Risk:** <normal | risky: why>. <The architect's design note, if there is one, pasted here.>

## Standing rules
1. `git fetch origin && git rebase origin/main` before anything else.
2. Tests first: write them, see them fail, then implement.
3. `uv run python scripts/prepush.py --fast` while you work; `uv run python scripts/prepush.py`
   before every push (`--full` if the area card says so; `--windows <tests>` after pushing, for
   files, paths, links, subprocesses or recursion). Read the full prepush output to the end before
   EVERY push, not only the first. After rebasing onto a moved `origin/main`, re-run the tests
   before pushing. Verify a fix by actually running it, never by assuming. No `sed -i` (it differs
   on macOS): use the editor tools or portable commands.
4. Regenerate what your change moves (CONTRIBUTING.md, "When the output moves") and read the diff.
5. One line in `CHANGELOG.md` under `[Unreleased]`, in its section, in words a release-notes reader
   understands, unless the brief says this task records none. Rebase onto `origin/main` right
   before the final push.
6. Small PR. Title: what is now true, then `(#<issue>)`. Body: what changed and why; the prepush
   result and **every step it did not run, with the reason**; what a reviewer should look at first.
   The body starts with `Declared files: <the brief's list, verbatim>` and `Goldens: <the brief's
   number>`.
7. After each push, arm a watch on your own PR, then end your turn: Bash with
   `run_in_background`, `sleep 60; gh pr checks <N> --watch --fail-fast --interval 60`. Its exit
   wakes you. Red: fix the cause; never re-run hoping for green. Green: report. A run you
   dispatched: `gh run watch <id> --exit-status`, the same way. A timing assertion that
   flakes (tight, or near the measured time) becomes a count or a structural check, or a wide cap
   plus a same-process size ratio; never a rerun.
8. Never: comment on issues or PRs, reply to anyone on GitHub, merge, enable auto-merge, tag,
   release, push `main`. Rebase and `git push --force-with-lease` on your own branch are fine.
   (The guard hook refuses the rest; draft any public text in your report.) Dispatching
   `mutation.yml` or `windows.yml` on your own branch is allowed (`scripts/prepush.py --windows`
   does it).
9. End every turn with exactly this report (five lines). Send the same five lines to the
   orchestrator with `SendMessage` when this turn opened or pushed to the PR, saw its checks
   finish, or ends blocked or with a question; a message that only acknowledges gets none.
   PR: <url or none> | State: <working / waiting on CI / done / blocked>
   Checks: <head sha; green / red: which / running, for all checks>
   Deviations from the brief: <none / list>
   Open questions: <none / list>
   Next: <what you will do when woken, or what you need>

## Stop and report (end your turn with the report, do not push on) if
- you need to change a file outside the declared list (other than tests, docs, CHANGELOG);
- a gate would be lowered: a threshold, coverage, a `skip`/`xfail`, a `type: ignore`, a
  `pitfall-ok`, a workflow, a required check;
- goldens move outside the expected set;
- two attempts at a red failed and the cause is still unknown;
- the acceptance criteria conflict with each other or with AGENTS.md;
- anything would need a public action;
- the work is growing past one reviewable PR (then propose the split).
```

## Variants (append to the brief)

**Dependency bump (runtime):** follow `docs/maintainer/dependencies.md`, "Moving a runtime
dependency's range": the ceiling is the next minor, then `update_golden.py` and
`dependency_ranges.py lowest` and `latest`.

**Mutation survivors (leg `<name>`):** start from the run's `survivors.diff` artifact. Kill each
survivor with a test that states a behaviour, or record it under "Accepted survivors" in
`docs/maintainer/testing.md` with the reason. Report the leg's new measured score with the run id.
Thresholds: a new leg's threshold is its measured score rounded down to a whole percent; **never
lower an existing threshold** without the maintainer's explicit go, and say in the report if the
change would have needed it.

**Release prep:** follow `docs/maintainer/releasing.md` up to, not including, the tag. Stop with
the PR green; the tag and the publishing approval are the maintainer's.

**Docs only:** the cheapest model that writes clearly; `sphinx-build -W`; every example pasteable;
no CHANGELOG line unless the docs change what a user can do.

**Review follow-up:** the reviewer's findings, numbered, each with file:line; nothing else.
