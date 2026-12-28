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
| `.claude/hooks/guard_public_actions.py` | hook | Refuses, inside a session's worktree, the actions an agent may not take: comments, reviews, closing, issue, label, release and repository changes, tags, pushes to anything but the branch the worktree has checked out (not `main`, not another session's, no `--all`, `--mirror`, deletes or plain force pushes), writing `gh api` calls, `gh pr merge`. It reads the command as a shell does, so quoted text and heredocs are not commands, and it sees through `env`, `sudo`, subshells, `$(...)` and `bash -c '...'`. Outside a worktree it has no opinion. |
| `.claude/settings.json` | settings | Registers the hook. It holds no `deny` rule on purpose: a project rule cannot be overridden from a lower scope, so it would also bind the maintainer's own tags and pushes. |
| `scenet-brief` | skill | The template for briefing an implementation session: standing rules, stop conditions, variants. |
| `scenet-done-check` | skill and script | `done_check.py <PR>` decides from facts whether a pull request is done: checks (each judged by its latest run), scope, changelog entry, prepush, goldens, gates touched, risky areas, outside branches, public comments. |
| `scenet-research` | skill | How to check what a decision rests on, in every phase: which statements deserve it and how much, where to look (the repository, then whoever knows at first hand, then an experiment in the place a user meets it), what counts as evidence, and the few lines to write. |
| `scenet-orchestrate` | skill | The playbook of the session that coordinates several others: model and effort per task, launching, what wakes it between messages, ledger, handoff, status. It reads the maintainer's own preferences from their own memory, never from the repository. |
| `scenet-reviewer`, `scenet-architect` | subagents | Read-only Opus advisors: an independent review of a risky pull request, and design advice before architecture or Core-format work. |
| `scenet-performance` | subagent | A read-only Opus Python performance engineer: it profiles the gallery, the CLI, the MCP tools and the import time with `cProfile`, `tracemalloc` and `-X importtime`, in scratch space only, and returns a ranked, measured table of optimisations that keep the output byte-identical, with public API changes kept apart and the three to five best pull requests briefed. |
| `scenet-areas` | skill | Short cards for the Core format, the solver, testing and mutation, and performance: files, invariants, what to regenerate, traps. |
| `scripts/status.sh` | script | Live pull request state (conflicts included), the merge queue, the last push run of CI on `main` when it is red and, if given, the orchestrator's ledger; no model involved; runs from any directory. |
| `scripts/wait_for_change.py` | script | The orchestrator's waiter. It runs `status.sh` every two minutes and exits, which wakes the orchestrator, when its output changes, at a 60-minute heartbeat, or at a 5-hour reset. If `status.sh` fails at each of its first three looks, it exits with `UNREADABLE` and the reason rather than wait. One waiter of each kind runs per clone; `--armed` says which are alive. On Windows it runs `status.sh` with Git's bash, not WSL's, and asks PowerShell whether a waiter is alive. |

Their tests are `tests/test_agent_guard.py`, `tests/test_done_check.py`,
`tests/test_wait_for_change.py`, `tests/test_agent_files.py` (which also runs the status script's
filters, if `jq` is installed) and `tests/test_agent_types.py`, which holds the three Python
scripts to basedpyright's strict check: that tool skips every folder whose name starts with a
dot, so `.claude/` is checked on copies, and the waiter with them.

## Checking what a decision rests on

Several costly mistakes here had one cause: a statement everyone built on and nobody had looked at.
0.16.0 announced a DOMPurify fix because the lock file named the fixed version, while the bundle
shipped the copy Monaco carries inside itself. The `scenet-research` skill is the answer, and it is
a habit of every agent and not an agent of its own: whoever holds the question does the checking,
because a separate researcher would have to be told what matters and its report would be one more
thing to check.

| Phase | Where it is asked for |
|---|---|
| Any session | `AGENTS.md`, "Check what a decision rests on": sessions and subagents that read the rules meet it there |
| A ticket, before it is briefed | `scenet-orchestrate`, "Turning a request into tasks" |
| The brief | `scenet-brief`: the **Premises** line, rule 2, and a stop condition for a false premise |
| Design | `scenet-architect`: an **Evidence** line, and web access |
| Review | `scenet-reviewer`: a **Claims checked** line, and web access |

`scenet-performance` is unchanged: it already separates what it measured from what it estimates.
The done-check has no row for this. A script can see that evidence was written, not that it is true:
the wrong DOMPurify claim would have passed one.

It was tried on 2026-12-24, before it was written down here. Two Sonnet agents were given the same
open ticket, one with the skill and one without, and then a second ticket:

- [#453](https://github.com/creatoan/scenet/issues/453): only the agent with the skill found that a
  recorded decision already refuses what the ticket asks for (`SOURCE_DATE_EPOCH`). The other
  wrote rules for applying it.
- [#409](https://github.com/creatoan/scenet/issues/409): both saw the missing rasteriser and the
  draft schema. Only the one with the skill read a comic reader's source, and found that one of the
  schema's values sets no reading direction there.
- It cost 7 % and 13 % more tokens. That is two tickets, one run each, and the agents without the
  skill may have seen part of the orchestrator's conversation: an indication, not a measurement. The
  skill was adjusted after these runs, and the adjusted text has not been compared again.

## What has been checked, and what has not

Verified, by a session that ran it (2026-12-05):

- A Sonnet session that called the Agent tool with `model: opus` got a subagent whose transcript
  shows only `claude-opus-5-5` requests, and so did a call to a project agent.
- Project agents (`.claude/agents/`) are loaded only from the **main checkout**: a session in a
  worktree did not list them, one in the main checkout did. The orchestrator, which runs in the
  main checkout, has them after a `git pull`; a session in a worktree does not.
- The guard hook is live in worktree sessions, and so the project's `settings.json` is loaded there:
  in a worktree session the guard refused `gh pr comment` and `git tag` (2026-12-05).
- Hooks in a subagent's front matter (`hooks:` with `--always`) are honoured: `scenet-reviewer`
  had `git tag -d` refused by the guard (2026-12-05).

Verified from the fleet's own transcripts (2026-12-07 to 2026-12-15):

- A background command's exit starts a turn in the session that ran it, with no human turn
  needed (75 automated turns in a row in one session).
- `start_session` is refused on a turn the maintainer did not begin (2026-12-07, 2026-12-12).
- `gh pr merge --squash` fails on `main`, because the merge queue sets the strategy.
- The classifier refused one `for` loop of `gh pr merge --auto` over five PRs; single commands
  passed.

Observed by the maintainer, not from a recorded run: the `effort:` line of an agent's front matter
works.

**Not verified:**

- **A card on such a turn.** Whether `start_session` with `initiation: own_initiative`, which only
  proposes a card for the maintainer to start, is accepted on a turn the maintainer did not begin.
  The orchestrator's fallback for a refused start relies on it, and falls back to the ledger and
  its next report if the card is refused too.

- **What an advisor does with web access.** The `scenet-reviewer` that read
  [#700](https://github.com/creatoan/scenet/issues/700) had `WebSearch` and `WebFetch`
  (2026-12-24), so the tools its front matter lists are there; `scenet-architect` lists the same
  two, and no run of it has been checked. What they read there is untrusted and they hold `Bash`,
  and the guard does not cover this: it reads `gh` and `git` commands, so it sees neither a
  `curl` that posts nor what a fetched URL carries. Their prompt, and Claude Code's own
  permissions, are what is left.
- **PR monitors.** `auto_fix` was off in 139 of 141 status reads, and no session ever received a
  monitor event; sessions watch their own checks instead (brief rule 7).
- The `model:` line of the agents' own front matter. The call above named the model itself,
  which overrides the file, so it does not show that the file's `model: opus` is honoured. Treat
  it as a request.
- **A live session on Windows.** The launcher was run on `windows-latest` (2026-12-05, `windows.yml`
  on `tests/test_agent_guard.py`, `TestTheLauncher`): under Git Bash, the registered command read
  from `settings.json`, with `CLAUDE_PROJECT_DIR` a Windows path inside `.claude/worktrees/`,
  refused `git tag --annotate x` with the guard's deny decision and said nothing about
  `git tag -l`; the same held when a `python3` that exits 9009 stood on `PATH` ahead of
  `python`. That stand-in is a script, not the Microsoft Store's own `python3.exe`, and the hook
  was run by the runner's Python, not by Claude Code: that Claude Code on Windows finds Git Bash,
  loads this `settings.json` and honours the hook is not verified. Without a shell and a working
  Python on `PATH` the hook errors, which Claude Code does not treat as a refusal, and the guard
  is off.
- **Windows on ARM64.** `windows.yml` can be dispatched with `-f runner=windows-11-arm` (on
  demand only: never required, never in `ci.yml`). On 2026-12-05 the first run **failed before any
  test ran**: `uv sync --frozen --all-groups` could not build `cryptography` 50.0.2 (pulled in by
  `scenet[mcp]` → `mcp` → `pyjwt[crypto]`), which has no Windows ARM64 wheel. The lock now pins
  `cryptography` 51.0.0, the first release that ships one, and the run passes on ARM64.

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
shell. **A change to `.claude/hooks/`, to `.claude/agents/` (the advisors start the guard from
their own front matter), to `.claude/settings.json` or to `done_check.py` is reviewed line by line,
like a change to a workflow.** The done-check flags these paths as a gate
touched. The reason is plain: an agent can edit these files, and only a reviewer reading the diff
stops a bad change.

**When a change of the guard takes effect.** A session follows the hook of the main checkout,
not the one in its own worktree (seen on Windows, 2026-12-26, from a worktree session), so a
change of the guard is in force once the main checkout is pulled.

Hooks from every settings scope run together, so a user or local setting cannot remove the
project's hook. The one switch is `disableAllHooks`, which also turns off your own hooks. To
remove the guard for everyone, delete the entry in `.claude/settings.json` in a pull request.

The hook has no opinion in a maintainer's own checkout, so a maintainer can still comment, tag,
release and merge there. It is a guardrail against mistakes, not a sandbox: a command assembled
where it cannot read it, such as `bash -c "$(...)"` or a script it runs, gets through, and it is
no substitute for the branch protection on `main`. It fails open on input that is not a hook
event; a command it fails to read is refused in a worktree.

**What the guard does not do.** It stops accidents; it is not a boundary against an agent that
means to get round it. It reads commands, so it does not see:

- text piped or heredoc'd into a shell it cannot read, or a script a command runs;
- a git alias or configuration set elsewhere than on the command line, `git push` through a tool it
  does not know, or a `gh` alias the user made (`gh co 1`);
- `git -C ../another-worktree push --force-with-lease`, which is allowed on purpose: "its own
  branch" means the one checked out in the directory the push runs in;
- a `gh pr review --approve` without text, which the done-check's "public comments" row cannot
  list (it reads comments, not reviews).

A command that runs in a worktree is guarded from anywhere: in the main checkout, `git -C
.claude/worktrees/x tag v1` is refused and `git worktree remove .claude/worktrees/x && gh pr merge
--auto` is not, because only the first runs inside a worktree. The guard follows `cd`, `pushd`,
`env -C` and `git -C`, and in a session whose directory is a Windows one reads `D:\x`, `d:/x` and
Git Bash's `/d/x` as one folder. A folder that the shell has yet to work out (`cd $X`, `cd
"$(pwd)"`, `~`, a glob, `popd`) counts as inside a worktree, so from a worktree a `git push` after
one is refused: no branch can be read there.

The same actions are refused in the PowerShell tool, which the hook reads with a reader of its
own. It refuses what it cannot follow: a `git` or `gh` command whose verb or target a variable,
a splat or a subexpression fills in, and a line that names `gh`, or `git` with `push` or `tag`,
beside a command that could run it (`iex`, an alias, `pwsh -c`, a script it writes). Run the
`git` or `gh` command on a line of its own. A tool that runs a command under another name, such
as the app's terminal tools or an MCP server's, is not read. In either shell, a command built
from pieces, or a script written earlier and then run, is not read.

**The advisors.** `scenet-reviewer`, `scenet-architect` and `scenet-performance` cannot edit files,
but they have `Bash`, which they need for `gh pr view` and `git log`. What keeps them from posting
is the guard, which they start with `--always`, and their prompt; the guard stops the `gh` and
`git` commands it knows, not a `curl` (see above for what is not verified).

## Files that must stay true

- A skill's `description` is what an agent matches a request against; it says when to use the
  skill. Do not put a colon followed by a space in it, which breaks the front matter.
- The area cards name files and commands. A test checks that every path a card names exists;
  when a card and the repository disagree, the repository wins, and the card is fixed.
- The mutation clean run copies `.claude/agents/`, `.claude/hooks/`, `.claude/skills/` and
  `.claude/settings.json` (`also_copy` in `pyproject.toml`), because tests read them.
