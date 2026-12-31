---
orphan: true
---

# Maintainer guide

For anyone with commit rights, and for anyone returning to the project who has forgotten
how any of this works. What a pull request needs — the setup, the commands, what to
regenerate and the house rules — is in
[the contributor's guide](https://github.com/creatoan/scenet/blob/main/CONTRIBUTING.md);
this guide says why, and what happens after.

| | |
|---|---|
| [Releasing](releasing.md) | How to cut a release, and what happens when you do |
| [Credentials](secrets.md) | Which secrets exist (almost none), and why |
| [Dependencies](dependencies.md) | Who looks at Dependabot alerts, how often, and what to do when Dependabot cannot fix one |
| [Testing](testing.md) | The suite's layers: golden outputs, the reference as a contract, examples a reader can paste, properties, mutation testing |
| [How we write](writing.md) | The rule for every text: documentation, messages, docstrings and comments |
| [Agents](agents.md) | The skills, subagents and guard hook an AI coding agent works with, and how to read or disable them |

## The gates

Everything below runs in CI on every pull request; [which event runs what](#which-event-runs-what)
says where each job runs after that. Run them locally first.

```bash
uv sync --all-groups
uv run python scripts/check_python.py
uv run ruff format --check .
uv run ruff check .
uv run zizmor --offline --strict-collection .github/workflows
uv run ty check
uv run basedpyright
uv run pytest
uv run python scripts/check_gallery.py
```

`basedpyright` is the second type checker, and it blocks as `ty` does: the
[design decisions](../explanation/design_decisions.md#ty-and-basedpyright-both-gate-the-build)
say why both. `check_gallery.py` is `scenet check` over the gallery, less the notes its
examples give on purpose.

[`zizmor`](https://docs.zizmor.sh/) audits the workflows for what gets a repository taken
over: a token left behind in a checkout, a value spliced into a script, a cache read by what
is published. It runs offline, so that a red run comes from the tree and the release `uv.lock`
pins, which leaves out the audits that ask GitHub's API. `--strict-collection` makes a
workflow it cannot read a failure: alone, it warns, skips the file and passes. A finding is
fixed; one that cannot
be is ignored by a `# zizmor: ignore[rule] reason` comment on its own line, never by a
configuration file, and `tests/test_workflows.py` holds both. A workflow of this repository
is called as `$/.github/workflows/name.yml`, read at the commit that is running.

`pytest` runs more than the unit tests. It also executes every example in every docstring
and every fenced Python block in the Markdown documentation, so a documented example that
has drifted fails the build. That is deliberate: the commonest complaint about Python
library documentation is examples that do not run, and the only durable fix is to run
them.

Coverage is gated at 90%, branches included. `pytest` measures it on every run, locally
as in CI's Python 3.14 job. The 3.12, 3.13 and Windows jobs pass `--no-cov`: before 3.14,
coverage cannot use `sys.monitoring` for branches, and its tracer doubled the time of the
required 3.12 check. They run everything else.

The documentation build is a separate gate:

```bash
uv run sphinx-build -W --keep-going -b html docs docs/_build/html
uv run python scripts/site_versions.py check docs/_build/html
```

`-W` turns warnings into errors, so a broken cross-reference or a page missing from a
table of contents fails rather than quietly producing a worse site. `site_versions.py`
then checks that every page says which version it documents, where the version
switcher's data is, and its canonical address at the root.

## Before you push

`scripts/prepush.py` replays the required checks before a push, so that a red check is seen
on the laptop rather than after it. [The contributor's guide](https://github.com/creatoan/scenet/blob/main/CONTRIBUTING.md#before-you-push)
says how to run it:

```bash
uv run python scripts/prepush.py --fast
uv run python scripts/prepush.py
uv run python scripts/prepush.py --full
uv run python scripts/prepush.py --windows
```

Each step runs the commands of the job it replays, as the workflows write them, and a test
holds the two together: a new command in `ci.yml` fails it until a step replays it. The first
failing step stops the rest, and every process they started, unless `--keep-going` is passed. On Windows,
ending prepush itself ends a running step's processes too. **A failing step blocks the
push. A step you did not run is named in the pull request's description.**

What it adds to CI:

- `pitfalls`, `scripts/pitfalls.py`: tests that break in the mutants tree, and code that
  breaks on Windows, found without running anything. Each rule is narrow, so the tree has
  no finding; a line it is wrong about says so: `# pitfall-ok: <rule> -- <reason>`.
- A leak check: with `SCENET_LEAK_CHECK` set, `tests/leaks.py` fails the session and names
  each test that left a thread or a child process running. Leaked threads are what made
  later tests of a mutation shard fail to start one, under its 2 GiB cap.
- `mutation-changed`: mutmut's clean run on the changed test files alone, in a copy of the
  tree, about 15 seconds where a shard takes ten minutes. `tests/test_choice.py` is always in
  the selection: mutmut stops before its forced-fail test when no selected test reaches a
  mutated line, as happens to a change to tests of scripts or documents alone.

What it cannot replay: *Dependency review* and CodeQL, which need GitHub, and *Tests on
Windows*, which `--windows` asks GitHub for through `windows.yml`, a workflow run by hand.
Its job is *Windows on demand*, never the required check's name; with no test named it is two
jobs, a half of the suite each. GitHub dispatches a
workflow only once its file is on `main`, and then on any branch that also holds it: a
branch cut before it reached `main` is rebased first.

`macos.yml` asks the same suite of a Mac, by hand and never required: `gh workflow run macos.yml
--ref <branch>` runs it on Apple Silicon (`macos-latest`), `-f runner=macos-26-intel` on Intel, and
`-f tests=...` or `-f extra_args=...` narrow it as for Windows. It shows whether bytes (fontTools,
floats) differ on a Mac, except the print plates: the print-separation tests need Ghostscript and
qpdf, which the run does not install, so they are skipped. It is not a gate, and says nothing
about other macOS versions than the runner's. Standard runners are free for a public repository.

Measured on a laptop with 12 cores and 32 GB, with warm caches: the steps down to
`mutation-changed` alone, by `--fast --jobs 1`, the rest in one `--full` run where they
share the machine, so each is slower than alone. Peak is the most memory one process of the
step used. `--fast` takes about 40 seconds and `--full` 7 minutes, the time of its slowest
shard; the first run takes longer, to build the 3.12 and 3.13 environments and download VS
Code. `zizmor`'s row was measured later, on a 4-core PC under load.

| Step | Modes | Seconds | Peak MiB | Replays |
|---|---|---:|---:|---|
| `lock` | fast, default, full | <1 | 26 | every job: `uv sync --frozen` |
| `format` | fast, default, full | <1 | 24 | Lint, types and tests (Python 3.14) |
| `lint` | fast, default, full | <1 | 24 | Lint, types and tests (Python 3.14) |
| `zizmor` | fast, default, full | 2 | 44 | Lint, types and tests (Python 3.14) |
| `ty` | fast, default, full | <1 | 319 | Lint, types and tests (Python 3.14) |
| `basedpyright` | fast, default, full | 5 | 1,324 | Strict type check |
| `pitfalls` | fast, default, full | 1 | 36 | Mutation clean run (1 of 4), Mutation clean run (2 of 4), Mutation clean run (3 of 4), Mutation clean run (4 of 4) |
| `docs` | fast, default, full | 13 | 455 | Documentation |
| `gallery` | fast, default, full | <1 | 82 | Gallery diagnostics |
| `imports-3.12` | fast | 10 | 334 | Lint, types and tests (Python 3.12) |
| `changed-tests` | fast | 8 | 120 | Lint, types and tests (Python 3.14) |
| `mutation-changed` | fast, default | 20 | 655 | Mutation clean run (1 of 4), Mutation clean run (2 of 4), Mutation clean run (3 of 4), Mutation clean run (4 of 4) |
| `tests-3.14` | default, full | 265 | 997 | Lint, types and tests (Python 3.14) |
| `tests-3.12` | default, full | 257 | 867 | Lint, types and tests (Python 3.12) |
| `tests-3.13` | full | 255 | 903 | Lint, types and tests (Python 3.13) |
| `fuzz` | default, full | 22 | 147 | Fuzz (short) |
| `licenses` | default, full; fast on a change | 2 | 57 | Dependency licenses |
| `ranges` | default, full; fast on a change | 20 | 189 | Goldens on the lowest dependencies, Goldens on the latest dependencies |
| `package` | default, full; fast on a change | 2 | 87 | Package |
| `playground` | full; fast, default on a change | 9 | 587 | TypeScript |
| `editor` | full; fast, default on a change | 41 | 376 | TypeScript, Editor end to end |
| `mutation-1` | full | 145 | 926 | Mutation clean run (1 of 4) |
| `mutation-2` | full | 409 | 1,235 | Mutation clean run (2 of 4) |
| `mutation-3` | full | 356 | 1,528 | Mutation clean run (3 of 4) |
| `mutation-4` | full | 213 | 1,323 | Mutation clean run (4 of 4) |

`ulimit -v` does not exist on macOS, so the shards run without CI's 2 GiB cap there; the
leak check stands in for it.

### Windows pitfalls

What has passed every other check and failed only on Windows:

- **A symbolic link needs a privilege.** Make one in a `try` that skips the test on
  `OSError`.
- **A junction is not a symbolic link.** `is_symlink()` and `S_ISLNK` miss an NTFS
  junction: a check that refuses links also checks `is_junction()` or `st_file_attributes`.
- **A `stat_result` made from a tuple** has `st_file_attributes` and `st_reparse_tag` set to
  `None` there. A stand-in has the fields the code reads.
- **POSIX only:** `os.fork`, `os.killpg`, `os.getuid`, `signal.SIGKILL`, `signal.alarm`, and
  the modules `resource`, `fcntl`, `pwd`, `termios`. Ask `sys.platform` first, or skip.
- **Recursion.** The main thread's stack is 1 MiB, so a depth safe on Linux can crash the
  interpreter. Bound the depth in the code, not by `sys.getrecursionlimit()`.
- **Paths printed with `\`.** A test that compares `str(path)` with a string holding `/`
  fails; compare `Path` objects, or `.as_posix()`.
- **Line endings.** Text written without `newline="\n"` comes out with CRLF.
- **Encodings.** A file read without `encoding="utf-8"` is read in the locale's.

`scripts/pitfalls.py` finds the first five; the rest are for the reader.

## The checks a pull request runs

| Check | Required | What it runs |
|---|---|---|
| `Lint, types and tests (Python 3.12)` | Yes | The suite on the floor, without coverage |
| `Lint, types and tests (Python 3.13)` | No | The suite, without coverage |
| `Lint, types and tests (Python 3.14)` | Yes | Format, lint, `zizmor` over the workflows, `ty`, and the suite with its coverage gate |
| `Tests on Windows (half 1 of 2)` | No | One half of the suite on Windows, where writing text can change line endings: whole files, each placed by its path (`tests/halves.py`) |
| `Tests on Windows (half 2 of 2)` | No | The other half |
| `Tests on Windows` | Yes | Passes only when both halves did, a half cut at its time limit failing it |
| `Mutation clean run (1 of 4)` | Yes | mutmut up to its forced-fail test, then the tests that look at the whole process in a second worker: a quarter of the test files in the mutants tree, every leg's files mutated |
| `Mutation clean run (2 of 4)` | Yes | The second quarter |
| `Mutation clean run (3 of 4)` | Yes | The third quarter |
| `Mutation clean run (4 of 4)` | Yes | The fourth quarter |
| `Documentation` | Yes | The Sphinx build with `-W`, and `site_versions.py check` |
| `Dependency licenses` | Yes | The runtime dependencies against `.github/allowed-licenses.txt` |
| `Strict type check` | Yes | `basedpyright` |
| `Gallery diagnostics` | No | `check_gallery.py`, uploaded to code scanning |
| `Package` | Yes | The sdist and wheel, `twine check --strict`, the wheel smoke test, the same bytes from two builds in two directories (`scripts/check_reproducible.py`) |
| `Goldens on the lowest dependencies` | No | The gallery compiled on each runtime dependency's floor, on Python 3.12, compared with every golden |
| `Goldens on the latest dependencies` | No | The same on the newest version under each ceiling, on Python 3.14 |
| `TypeScript` | Yes | The playground and the editor extension: typecheck, tests, build, `vsce package`; the goldens under Pyodide |
| `Editor end to end` | Yes | The extension in a real VS Code |
| `Analyze (python)` | No | CodeQL, on the Python |
| `Analyze (javascript-typescript)` | No | CodeQL, on the TypeScript |
| `Analyze (actions)` | No | CodeQL, on the workflows |
| `Dependency review` | Yes | A new dependency with a known high or critical vulnerability |
| `Fuzz (short)` | No | Hypothesis against the fuzzing oracle, every entry point, in under five minutes |

The first seventeen rows are `ci.yml`, the next three `codeql.yml`, and the last
`dependency-review.yml`. A test holds this table to the workflows, so a new job fails it
until it has a row. Which checks are required is the ruleset's, on GitHub, which no test
can read. A check marked *No* still runs on every pull request, and a red one is fixed
before merging all the same.

### Which event runs what

A pull request runs every job, and so does `ci.yml` run by hand, which is how to check
`main` again in full: `gh workflow run ci.yml --ref main`. After the pull request, each
job of `ci.yml` runs once more, on one of two events:

| Event | What `ci.yml` runs |
|---|---|
| Merge queue (`merge_group`) | Its required checks, on the commit that becomes `main` |
| Push to `main` | What the queue left out: the 3.13 tests, `Gallery diagnostics` and the goldens on both ends of the dependency ranges. And the job that fills the uv cache |

A push to `main` keeps its run: a later merge does not cancel it, since nothing else would
run those jobs. When the queue merges several pull requests in one push, they run on the last
commit alone. `scripts/status.sh` says when the push run that ended last is red.

So the CI badge in the README, which follows `main`, speaks for those jobs alone. That rests
on the queue being the only way into `main`: the ruleset lets nobody bypass it, and if that
changes, the push must run every job again.

A job skipped by `if` reports success, even a required one. A required job therefore has
no `needs` and no condition but `github.event_name != 'push'`, which
`tests/test_workflows.py` holds. `Dependency review` runs on pull requests and in the
queue. `Playground end to end` is not required, so the queue does not run it: put its
`merge_group` trigger back before the ruleset ever names it.

### The uv cache

One job saves it: `cache` in `ci.yml`, on a push to `main` and by hand, once on Linux and once
on Windows. When no cache exists yet for the lock file, it installs every locked dependency
for every interpreter the tests run, and it tests nothing. Every other `setup-uv` step says
`save-cache: false`. A cache is never saved over, so a job that installs less would otherwise
decide what all the others find. After a change to `uv.lock` or `pyproject.toml`, each job
downloads what it installs until that job has run on `main`. The key also holds the patch
version of the runner's Python, so a new runner image finds no cache until the next push to
`main`. The jobs that only build download their build tools every time. Those that publish
(`release.yml`, `testpypi.yml`, `pages.yml`, `site-backfill.yml`) read no cache at all, so
that nothing another run wrote reaches what they build. Nothing runs the cache job again by
itself: if a download stalls in it, re-run it by hand from the run's page. To start again from nothing, change `cache-suffix` in
the workflows, or delete the entries on GitHub under Actions, Caches.

Every workflow that installs uv lets a download be silent for 60 seconds before uv starts it
again, of four attempts (`UV_HTTP_TIMEOUT`; uv's default is 30), and only the weekly fuzzing
installs the `fuzz` group, whose one wheel is 35 MB. `tests/test_workflows.py` holds both.

## The weekly runs, and who hears of a failure

Three workflows run on a schedule, every Monday: the mutation run (`mutation.yml`, 05:00
UTC), CodeQL (`codeql.yml`, 06:00) and the link check (`linkcheck.yml`, 07:00). Nobody
watches a scheduled run, so each ends in a job that calls `scheduled-report.yml`:

- a failure opens an issue titled `Scheduled run failed: <workflow>`, labelled
  `scheduled-failure`, which notifies whoever watches the repository;
- a further failure while that issue is open comments on it, rather than opening another;
- the next success closes it.

The job holds `issues: write` and nothing else, and runs only on the schedule, so it shows
as skipped on a pull request. A test lists every workflow with a `schedule:` trigger and
fails if one does not end in it. To see it work on a branch, dispatch the link check with
`force-failure` and `report` set, then with `report` alone:

```bash
gh workflow run linkcheck.yml --ref <branch> -f force-failure=true -f report=true
gh workflow run linkcheck.yml --ref <branch> -f report=true
```

The link check has a second job, `inventories`, which says when a committed copy of another
project's inventory has gone stale;
[how to refresh them](dependencies.md#the-inventories-of-other-projects).

The link check skips what it cannot check, in `docs/conf.py`: the playground's state after
the `#` (`#example=…`, `#src=…`), and the hosts that answer every automated client with an
error, listed by host with the error each gives. A link to one of those hosts is unchecked,
not known good.

## How a change reaches main

`main` is protected by a repository ruleset. **Direct pushes are rejected** — including
by the maintainer, deliberately, because a rule with an exception for the person most
likely to be in a hurry is not a rule.

```bash
git switch -c fix/whatever
# ... work ...
git push -u origin fix/whatever
gh pr create --fill
gh pr checks --watch      # the required ones must pass
gh pr merge --squash --delete-branch
```

The ruleset requires:

| Rule | Why |
|---|---|
| Pull request required | Nothing reaches `main` without a diff somebody could have read |
| Fourteen status checks green | The checks marked *Required* above |
| Merge queue | Each change is checked again on top of the ones merged before it |
| Branch up to date before merge | A green check against a stale base proves nothing |
| Linear history | `main` stays bisectable; a regression can be found by halving |
| No force push, no deletion | History is evidence |

**Approvals are set to zero, on purpose.** GitHub does not let you approve your own pull
request, so on a single-maintainer repository requiring even one approval would make
`main` permanently unmergeable. The status checks are the gate; the pull request is the
record. Add a review requirement the day a second person has commit rights.

**There is no `CODEOWNERS` file yet.** GitHub accepts only a user or a team with write access
as an owner, and the repository belongs to an organization with no team: naming the
organization is rejected as an unknown owner, and a personal handle does not belong in a
committed file. The file waits for a team (an owner step, [#400](https://github.com/creatoan/scenet/issues/400)); the ruleset does not
require a code-owner review, so nothing depends on it.

Tags matching `v*` are protected too: they cannot be deleted, moved or force-pushed. A
released version number is a promise, and PyPI enforces the same thing from the other
side — a version can never be re-uploaded.

## Non-negotiables

These are enforced by tests, not by good intentions:

- **Determinism.** Identical input produces byte-identical output, as
  [the language promises](../reference/language/index.md#determinism): no clock, no
  randomness that is not seeded, no order that depends on a set or a dict, no absolute path
  in the output. Golden-file tests are meaningless without it.
- **The solver never sees artwork.** It sees a geometric contract only — bounding boxes,
  named anchors, exclusion polygons, gaze vectors. Rendering stays swappable.
- **Everything is typed.** `ty` is a blocking gate. A bare `# type: ignore` is rejected;
  use a specific code and give a reason.
- **Everything public is documented.** `ruff`'s pydocstyle rules are blocking, and a test
  asserts that every name in `scenet.__all__` has a docstring.
- **TypeScript, never plain JavaScript**, wherever JS appears — including build scripts.
- **No personal information in committed files.** Attribution is to "Scenet contributors".
  Commit metadata is a separate matter and carries whatever the author's git config says.

## Python version floor

The floor is **3.12**, and CI runs the suite on 3.12, 3.13 and 3.14 -- every version
`pyproject.toml` lists as supported, which a test holds it to. The floor is not
decoration. Before Python 3.14 and PEP 649, annotations are evaluated at definition time,
so a self-referential `-> Point` inside `class Point` raises `NameError` at import.
Developing only on 3.14 hides that completely — it first surfaced in the browser, where
Pyodide ran an older Python, and cost an afternoon.

Self- and forward-references are therefore quoted (`-> "Point"`), and `ruff` targets
`py312` so that `UP037` does not helpfully strip the quotes back off.

Do not reach for `Self` to dodge the quoting unless the body really does use `cls(...)`.
Otherwise it promises subclass-preserving behaviour the code does not deliver, and `ty`
will say so.

```{toctree}
:hidden:
:maxdepth: 1

releasing
secrets
dependencies
testing
gallery_pictures
writing
agents
best_practices
```
