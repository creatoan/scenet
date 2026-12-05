# Agents

The repository carries the files an AI coding agent needs to work on it without the usual
mistakes. They are plain files under `.claude/`, read by Claude Code; nothing here is needed to
build, test or release Scenet, and a contributor who uses no agent never meets them.

They exist to remove the waste that is not the work: a brief that forgot a rule, a session that
says "done" with a red check, a comment posted on an issue by mistake, a risky change merged
unread. They cost nothing until used: a skill is text loaded on demand, a hook is a script, and a
subagent costs what any run of the same model costs.

## What is there

| Piece | Kind | What it does |
|---|---|---|
| `.claude/hooks/guard_public_actions.py` | hook | Refuses, inside a session's worktree, the actions an agent may not take: comments, reviews, closing, issue and label changes, releases, tags, pushes to `main` or to a branch that is not `claude/*`, plain force pushes, writing `gh api` calls, `gh pr merge`. Outside a worktree it has no opinion. |
| `.claude/settings.json` | settings | Registers the hook, and denies the plain forms of pushing to `main`, forcing and pushing tags. |
| `scenet-brief` | skill | The template for briefing an implementation session: standing rules, stop conditions, variants. |
| `scenet-done-check` | skill and script | `done_check.py <PR>` decides from facts whether a pull request is done: checks, scope, CHANGELOG, prepush, goldens, gates touched, risky areas, outside branches, public comments. |
| `scenet-orchestrate` | skill | The playbook of the session that coordinates several others: model and effort per task, launching, ledger, handoff, status. It reads the maintainer's own preferences from their own memory, never from the repository. |
| `scenet-reviewer`, `scenet-architect` | subagents | Read-only Opus advisors: an independent review of a risky pull request, and design advice before architecture or Core-format work. |
| `scenet-areas` | skill | Short cards for the Core format, the solver, and testing and mutation: files, invariants, what to regenerate, traps. |
| `scripts/status.sh` | script | Live pull request state and, if given, the orchestrator's ledger; no model involved. |

Their tests are `tests/test_agent_guard.py`, `tests/test_done_check.py` and
`tests/test_agent_files.py`.

## What has been checked

- **The subagents' model.** A Sonnet session that called the Agent tool with `model: opus` got a
  subagent whose transcript shows only `claude-opus-5-5` requests (verified 2026-12-05). The
  `model: opus` line of the two advisors is therefore honoured.
- **The `effort: high` line.** Not verified. A session only learns of an agent file when it
  starts, so the session that wrote the files could not call `scenet-reviewer` to look. Until
  someone checks a transcript that records the effort used, treat `effort:` as a request, not a
  guarantee.

## Rules the fleet enforces

- Agents never take a public action. Text for an issue or a pull request goes in the agent's
  report; a maintainer posts it.
- A gate is never lowered to go green: a threshold, a skipped test, an ignore, a workflow. The
  done-check flags it and a maintainer decides. A new mutation leg's threshold is its measured
  score rounded down.
- Risky changes are reviewed by an independent reviewer before merge: the Core format, the
  solver, workflows, anything at a security boundary. So is every outside contribution, which is
  also read in full by the person merging it.

## Changing or disabling it

The hook is the one piece that runs code on a contributor's machine each time an agent uses a
shell. **A change to `.claude/hooks/`, to `.claude/settings.json` or to `done_check.py` is
reviewed line by line, like a change to a workflow**: the done-check flags these paths as a gate
touched, and a reviewer reads them in full.

To turn it off for yourself, without changing the repository, override it in
`.claude/settings.local.json` (ignored by git) or in your user settings, as Claude Code's
settings documentation describes. To remove it for everyone, delete
the file or the entry in `.claude/settings.json` in a pull request. The hook is a guardrail
against mistakes, not a sandbox: a command assembled where it cannot read it gets through, and
it is no substitute for the branch protection on `main`.

## Files that must stay true

- A skill's `description` is what an agent matches a request against; it says when to use the
  skill. Do not put a colon followed by a space in it, which breaks the front matter.
- The area cards name files and commands. A test checks that every path a card names exists;
  when a card and the repository disagree, the repository wins, and the card is fixed.
- The mutation clean run copies `.claude/agents/`, `.claude/hooks/`, `.claude/skills/` and
  `.claude/settings.json` (`also_copy` in `pyproject.toml`), because tests read them.
