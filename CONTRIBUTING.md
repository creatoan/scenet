# Contributing

Thanks for looking. Please read the [AI disclosure](README.md) first — it explains what this
project is for.

Contributions are welcome and studied with interest. They are answered on a best-effort basis,
within the maintainer's availability, and no response time is promised.

This page is what a pull request needs. [The maintainer guide](docs/maintainer/index.md) is
the rest: why each gate exists, every check CI runs, [how the suite is built](docs/maintainer/testing.md),
and [how a release is cut](docs/maintainer/releasing.md).

Contributions made with AI are welcome: Scenet itself is almost entirely written that way, and
the tests and our automated review decide. For a large change, opening an issue first is a good
idea, so that its direction is agreed, but it is never required.

## The terms you contribute under

You keep the copyright in what you write, and there is nothing to sign. By opening a pull request:

- you certify the [Developer Certificate of Origin 1.1](https://developercertificate.org/): the work is yours, or you have the right to submit it, with your employer's permission where it is needed;
- you license it to everyone under the project's licence, [0BSD](LICENSE): to use, copy, modify and distribute, for any purpose, worldwide, free of charge, for as long as the rights last. You will not withdraw this permission, and it covers any patent of yours that your contribution needs;
- you name anything in it that is not yours, with its licence: code, drawing, font or text, including what an AI tool reproduced from elsewhere.

## Setup

Everything goes through [uv](https://docs.astral.sh/uv/), which manages the Python version too.
Install every dependency group, as CI does: the documentation build needs its own.

```bash
uv sync --all-groups
```

The floor is Python 3.12: CI runs the suite on 3.12, 3.13 and 3.14, and on Windows. `uv`
develops on the version `.python-version` names, the newest.

CI pins `uv`: every `astral-sh/setup-uv` step in `.github/workflows` installs the same exact
release (its `version:` input; `tests/test_uv_pin.py` fails if one differs), and the first job
runs `uv lock --check`, which fails when `uv.lock` is not current. A different `uv` once
rewrote `uv.lock`'s `revision` line and broke a release
([#342](https://github.com/creatoan/scenet/issues/342)). `pyproject.toml` holds only a floor,
`[tool.uv] required-version = ">=0.13"`: an exact pin there would make Dependabot, which runs
its own `uv`, refuse the project. So Dependabot's `uv` has to satisfy that floor; keep it in
step if you raise it. Locally, any `uv` at or above the floor works, but do not commit a
`uv.lock` your `uv` rewrote without meaning to: if `git diff uv.lock` shows a changed
`revision` line, use the CI release. Homebrew has no older formula and no `uv self update`;
install a fixed release with the standalone installer
(`curl -LsSf https://astral.sh/uv/0.13.10/install.sh | sh`, with the version from the
workflows) or `pipx install uv==0.13.10`.

To move the pin, change the `version:` input in every workflow in one change, and run `uv lock`
with that release. Dependabot's `github-actions` entry bumps only the action's commit SHA,
never the `version:` input.

## Before you push

One command replays what CI requires of a pull request, in parallel, and ends with a table
of each step, its result and its time:

```bash
uv run python scripts/prepush.py --fast
uv run python scripts/prepush.py
uv run python scripts/prepush.py --full
```

- `--fast`, in a few minutes: the lock file, format, lint, both type checkers, the
  documentation, the gallery, every module imported on Python 3.12, the test files you
  changed, and mutmut's clean run on those files, where a test that reads the package's
  source breaks.
- No flag: everything but the four mutation shards, which is both whole suites, the fuzzer,
  the licences and the package, and TypeScript if you changed `playground/` or `editor/`.
- `--full`: everything, the four shards of *Mutation clean run* and TypeScript included.

The first failing step stops the rest unless you pass `--keep-going`; its output is printed
whole, and every step's is in `.prepush/logs/`. `--list` says what would run, and why not
the rest.

**A failing step blocks the push. A step you did not run is named in the pull request's
description**, with the reason the table gives, so that a reviewer knows what CI is the
first to try.

*Tests on Windows* is required and no Mac or Linux machine can replay it. To ask it of a
branch that has no pull request yet, push the branch and run:

```bash
uv run python scripts/prepush.py --windows
uv run python scripts/prepush.py --windows tests/test_cli.py
```

It runs `.github/workflows/windows.yml` on GitHub, on the branch as pushed, waits for the
verdict and names the tests that failed. It needs [`gh`](https://cli.github.com), signed in.
What usually breaks only there is listed under
[Windows pitfalls](docs/maintainer/index.md#windows-pitfalls).

## Formatting before each commit (optional)

[`.pre-commit-config.yaml`](.pre-commit-config.yaml) runs `ruff format .` and
`ruff check --fix .` before a commit, the two commands CI runs, through `uv run --frozen`: the
ruff that runs is the one `uv.lock` pins, and no hook repository brings a tool of its own.
You need not turn it on, and CI does not depend on it. The playground and the editor have no
formatter to run. [pre-commit](https://pre-commit.com) itself is yours to install:

```bash
uvx pre-commit install
uvx pre-commit run --all-files
```

## Before opening a pull request

Run what CI runs:

```bash
uv run python scripts/check_python.py
uv run ruff format .
uv run ruff check --fix .
uv run zizmor --offline --strict-collection .github/workflows
uv run ty check
uv run basedpyright
uv run pytest
uv run sphinx-build -W --keep-going -b html docs docs/_build/html
uv run python scripts/site_versions.py check docs/_build/html
uv run python scripts/check_gallery.py
```

`pytest` takes about 25 minutes in full. While you work, run the files you touched
(`uv run pytest tests/test_cli.py --no-cov`), and the whole suite before you push.

`pytest` includes property-based tests, which check generated panels rather than
hand-written ones. If one fails, it prints the document that broke and fails the same way
on every run. [The testing guide](docs/maintainer/testing.md) explains how to replay it
and how to add a generator.

If you changed the playground or the editor extension, CI's TypeScript job also runs, in
`playground/` and in `editor/`:

```bash
npm ci
npm run typecheck
npm run test
npm run build
```

## When the output moves

Some committed files are generated, and a test fails while one is stale. After a change
that is meant to move what they hold, regenerate them and read the diff before committing
it. Each script takes `--check`, which exits 1 if anything it writes is stale.

| Regenerate | When you changed |
|---|---|
| `uv run python scripts/update_golden.py` | what the compiler writes for the gallery: SVG, Core, exports; what `scenet check` says and what the front ends read |
| `uv run python scripts/build_spec.py` | the language or the gallery: the spec pack, the agent skill, the Gallery page |
| `npm run schemas`, in `editor/` | a model of the language: the JSON Schemas the editor ships |
| `uv run python scripts/build_language_pages.py` | a key, its type or default: the language reference's key cards |
| `uv run python scripts/build_api_pages.py` | a public name or its docstring: the Python reference's pages |
| `uv run python scripts/build_diagnostics.py` | a rule or a compile note: the diagnostics reference |
| `uv run python scripts/mine_cli_since.py` | a command or a flag: the release each appeared in |
| `uv run python scripts/make_palette.py` | the tinted ladder: its colours and their print twins |
| `uv run python scripts/build_lettering_face.py` | which letters Scenet adds to Comic Neue, or a font it takes them from: the three files in `src/scenet/fonts/comic-neue/`. A released file keeps shipping, since a Panel Core names it by digest |
| `uv run python scripts/refresh_inventories.py --linked` | what the documentation links in another project, as a type named in a docstring does: `docs/_inventories/linked.txt`. It builds the documentation, which fails while the list is stale |

**When the Core format's version moves**, first copy the three Core schemas `editor/schemas/` holds
to `scripts/schemas/core/<the version it leaves>/`, as `panel`, `page` and `book`, unchanged: Cores
already written name them by address, and the site serves them from there for good.

**A runtime dependency's version can move the output too**: fontTools 4.69 subsets fonts
differently from 4.68, and changes every PDF lettered in its embedded faces. So each one in
`pyproject.toml` has a ceiling, the next minor after the version `uv.lock` holds, and is never
raised in passing. To raise one, say fontTools to 4.69:

```bash
uv lock --upgrade-package fonttools   # after raising the ceiling to <4.70 in pyproject.toml
uv sync --all-groups
uv run python scripts/update_golden.py
uv run python scripts/dependency_ranges.py lowest
uv run python scripts/dependency_ranges.py latest
```

Read the goldens' diff, and check Pyodide, whose own builds set the floors.
[Moving a runtime dependency's range](docs/maintainer/dependencies.md#moving-a-runtime-dependencys-range)
has every step.

Then add a file in [`changelog.d/`](changelog.d/README.md), `<branch name>.<kind>.md`, holding
one entry in words a reader of the release notes understands: a release copies it into the
CHANGELOG, verbatim, and the notes are the CHANGELOG. Do not edit
[`CHANGELOG.md`](CHANGELOG.md) itself: two pull requests that did would conflict.

## House rules

[`AGENTS.md`](AGENTS.md) states them for an agent, and they bind people just the same.

- **Everything is typed.** `ruff`'s `ANN` rules are on, and `ty` and `basedpyright` both run as
  blocking gates. A bare `# type: ignore` is rejected (`PGH003`) — use a specific error code and
  say why.
- **No `from __future__ import annotations`.** Pydantic resolves annotations at runtime to
  build its validators, and the future import is on a deprecation path.
- **Quote self- and forward-references:** `-> "Point"` inside `class Point`. Python 3.14
  evaluates annotations lazily (PEP 649), but on the 3.12 floor an unquoted one raises
  `NameError` at import. `ruff` targets `py312` so that `UP037` does not strip the quotes, and
  the 3.12 CI job catches what slips through.
- **TypeScript, never plain JavaScript**, wherever JS is involved — including small glue scripts.
- **The compiler is deterministic.** The same input must always yield byte-identical output. No
  wall-clock time, no unseeded randomness, no dictionary-ordering dependence, no absolute paths in
  output.
- **Tests before implementation.** Each module's tests land first.
- **Every example works pasted into a fresh file.** A docstring example or a Python block in the
  docs imports every name it uses, a public one from `scenet` (`from scenet import Mass`, not
  `from scenet.ir import Mass`) and anything else from the module that defines it. It leans on no
  other block. Every `yaml` and `scenet-script` block in `docs/` and the README compiles as the
  document it shows, or carries a caption that says it is a part of one:
  ```` ```{code-block} yaml ```` with `:caption: Part of story.scene.yaml`. `pytest` fails on
  each; [the testing guide](docs/maintainer/testing.md#examples-a-reader-can-paste) has the
  details.
- **A file the wheel ships under a licence is named in `license-files`.** A vendored font,
  profile or notice gets its licence beside it *and* a line in `pyproject.toml`'s
  `license-files`, and a row in
  [who owns what you build](docs/explanation/licensing.md);
  `tests/test_wheel_contents.py` builds the wheel and fails on a font or profile without one.
- **No personal information in committed files.** Package metadata is attributed to
  "Scenet contributors"; keep real names, emails and local machine paths out of the tree.
- **English** in the code, the documents, commits, issues and pull requests.

## Commits and pull requests

A pull request is squash-merged, so its title becomes the one commit on `main`. Write it as
a sentence saying what is now true, with the issue it closes in parentheses:
`Every diagnostic has an entry: why, how to fix it, and a document fixed (#320)`. GitHub adds
the pull request's number when it merges. Two kinds keep a prefix of their own: a release
is `chore: release 0.12.0`, and Dependabot titles its updates `deps: bump …`. The description says what changed and why, and
anything a reviewer should look at first.

Versioning follows [SemVer](https://semver.org/); the changelog follows
[Keep a Changelog](https://keepachangelog.com/).
