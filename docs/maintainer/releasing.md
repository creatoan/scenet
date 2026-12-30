# Releasing

A release is a **git tag**. Everything else follows from it automatically.

That is not a Scenet invention: a GitHub Release is by definition metadata attached to a
tag, and the Python Packaging Authority's own publishing guide triggers on exactly this.
The tag is the single source of truth.

## Cutting a release

A release is one command, a pull request, a tag and one click:

1. Run `prepare_release.py`, which sets the version everywhere and gathers the changelog.
2. Read what it wrote, and write the opening of the CHANGELOG section.
3. Merge it through a pull request.
4. On the merged commit on `main`, run `changelog_entries.py check --released`; then tag it,
   and push the tag.
5. Approve the `pypi` deployment when the release run asks.

The command takes the version, without a leading `v`, and the day of the release pull
request, in UTC (today unless given). It refuses a day the calendar lacks, or one before the last
release's. Install everything first: a release that is not the next minor one writes pages with
the documentation's tools.

```bash
uv sync --all-groups
uv run python scripts/prepare_release.py 0.2.0 2026-08-23
```

It checks every place before it writes the first, so it changes them all or none. It commits,
tags and publishes nothing. It writes:

| Where | What |
|---|---|
| `pyproject.toml`, `uv.lock` | the project's version |
| [`server.json`](https://github.com/creatoan/scenet/blob/main/server.json) | the version the MCP registry manifest points at, in both places |
| [`editor/package.json`](https://github.com/creatoan/scenet/blob/main/editor/package.json) and its lockfile | the extension's version |
| [Build and check a comic in CI](../howto/build_in_ci.md) | the `scenet==` pin its workflow installs, and the release it was last checked with |
| [What Scenet does today](../explanation/status.md) | *not yet released* comes off what this release holds |
| `CHANGELOG.md`, `changelog.d/` | the version's section, gathered from the entries, which go, and the links at its foot |

The changelog section is what each pull request left in
[`changelog.d/`](https://github.com/creatoan/scenet/blob/main/changelog.d/README.md), under
`## [0.2.0] - 2026-08-23`, as
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) has it. Run alone,
`changelog_entries.py release 0.2.0 2026-08-23` writes just that.

What is new on `main` is said to come in the next minor release, `0.18`. Where it comes in
another, `1.0`, or `0.17` in a patch release `0.17.1`, the command says so in the
`since.toml` files, the status page and the command-line reference, and writes the generated
pages again, then the spec pack and the skill's reference files that copy them, for a candidate
too. It then lists each line that still names `0.18`, which is a
person's to rewrite. If the pages cannot be written, run the same command again once the cause
is gone.

The release workflow runs the whole suite on the tag itself, so what the scripts read from the
tags must be the same just before a tag, on it and after it: they take the version of
`pyproject.toml` while it is past the last tag (`scripts/release_tags.py`).

Then edit the section. **Write it for people.** These become the release notes verbatim. A
list of commit subjects is not release notes — it is a list of commit subjects. The command
writes no "Upgrading from ..." paragraph: what a release asks of whoever upgrades is yours to
say, above the first heading.

```bash
uv sync --all-groups && uv run pytest
```

`main` is protected, so the version bump and changelog go through a pull request like
anything else:

```bash
git switch -c release/0.2.0
git commit -am "chore: release 0.2.0"
git push -u origin release/0.2.0
gh pr create --fill && gh pr checks --watch
gh pr merge --squash --delete-branch
```

A pull request merged while that one was open leaves its entry pending, and nothing conflicts
to say so. On the exact commit to be tagged, check that none is left:

```bash
git switch main && git pull
uv run python scripts/changelog_entries.py check --released
```

It names what is left: a file in `changelog.d/`, or a line written by hand under
`[Unreleased]`. Then run `release` again with the same version, which adds to the section, in a
small pull request, and check again. Do this before the tag: once `v0.2.0` exists, it is
protected, and `release` refuses to write that section again.

Then tag that commit:

```bash
git tag -a v0.2.0 -m "scenet 0.2.0"
git push origin v0.2.0
```

Pushing the tag is what starts everything. **Tag only a green `main`** — the release
workflow re-runs every gate anyway, but a tag it refuses stays: a `v*` tag can be neither
deleted nor moved ([what to do then](#if-something-goes-wrong)).

Green means both runs of `ci.yml` on that commit, the merge queue's and the push's, since
each runs only its part of the jobs ([which event runs what](index.md#which-event-runs-what)):

```bash
gh run list --workflow ci.yml --commit "$(git rev-parse HEAD)"
```

Read the runs, not the check names: a job one of them skipped counts as a success there. The
badge in the README follows the push run alone. A commit the queue merged in one push with a
later one has no push run of its own: tag the last of them, or run `ci.yml` by hand on `main`
while the commit is still its tip, which runs every job.

Nothing about the package itself should surprise you at this point: every pull request
already builds the sdist and the wheel, checks with `twine check --strict` that PyPI can
render the description, runs the same wheel smoke test as the release (`scripts/smoke_wheel.py`),
and builds the wheel again from the sdist alone. That is CI's **Package** job.

### A release candidate

A candidate is a release to try, written `1.0.0rc1`: the next is `1.0.0rc2`. The command is
the same:

```bash
uv run python scripts/prepare_release.py 1.0.0rc1
```

It is not the latest release, and nothing is to treat it as one:

- it gets the version and a changelog section of its own; the pin in the CI how-to and every
  *not yet released* stay as they are. The extension is versioned `1.0.0-rc.1`, since npm
  and the VS Code packager take semantic versions only;
- what first appears in it is *since 1.0*, never since `1.0.0rc1`: the scripts that read the
  release tags for that leave a candidate's out, so no page moves when it is tagged;
- PyPI installs it only when asked, by `pip install scenet==1.0.0rc1`;
- its GitHub release is a pre-release, whose notes link no `/v1.0/` page, and it is not
  listed in the MCP registry: the release leaves it out, and `registry.yml` run by hand
  skips its tag;
- the documentation site never serves it, at the root, under `/v1.0/` or in the version
  switcher, though its site is built and attached to its GitHub release like any other;
- the final release, `prepare_release.py 1.0.0`, takes the candidates' sections into its own,
  so that its notes say everything since the release before.

Once `main` is at a candidate, a fix goes into the next candidate: an older minor release gets
no patch release.

## What happens next

```
push tag v0.2.0
      │
      ├─ verify    the tagged commit is on main?
      │            tag == project.version?
      │            CHANGELOG has a [0.2.0] section?
      │            format, lint, types, full test suite
      │
      ├─ build     uv build → sdist + wheel
      │            install the wheel in a clean environment and exercise it
      │
      ├─ extension npm ci → tsc → vsce package → scenet.vsix
      │
      ├─ site      the documentation and the playground, running the wheel
      │            `build` made → scenet-0.2.0-site.zip
      │
      ├─ publish   ⏸ waits for you to approve the `pypi` environment
      │            → pypi.org, via Trusted Publishing, with attestations
      │
      ├─ release   → GitHub Release, notes from CHANGELOG,
      │              sdist + wheel + vsix + site attached
      │
      └─ registry  → listed in the MCP registry, from the PyPI package

then, once the run completes:

      Pages        → the site's root serves the release; /vX.Y/ holds it too
```

**For this repository, all of it is switched on**: PyPI publishing, the approval before it,
and the registry listing. So a release is the pull request, the tag, and one click to
approve -- nothing else is done by hand. The sections below say how each switch works and
how to turn it off.

**Everything that can fail runs before anything is published.** PyPI never allows
re-uploading a version — not after a delete, not ever — so a half-finished release burns
that number permanently. The `verify` job exists to make that impossible.

You will get an email when the run reaches `publish`. Open it, click **Review
deployments**, tick `pypi`, **Approve and deploy**. That click is the last gate between a
tag and PyPI.

### Why the click is kept

The required reviewer on the `pypi` environment is kept **on purpose** for 1.0.0 (maintainer
decision, 2026-12-17). A tag alone never publishes: a mistaken tag, or a stolen
low-privilege token that can push one, stops at the approval and never reaches PyPI.

Removing the click would first need all three of these to be true:

- tag creation is restricted to the maintainer role by the tag ruleset;
- `release.yml` checks that the tag's commit is on `main`, which it does
  ([below](#the-tag-must-be-on-main));
- the `pypi` environment is restricted to `v*` tags.

Until then, leave it as it is.

### Removing that gate

The approval is a **required reviewer** on the `pypi` GitHub Environment, not anything in
the workflow file. It can be removed, and the release then runs unattended from the tag:

```bash
gh api -X PUT repos/creatoan/scenet/environments/pypi   --input - <<'JSON'
{"wait_timer": 0, "reviewers": null, "deployment_branch_policy": null}
JSON
```

**What you give up.** PyPI never allows re-uploading a version — not after a delete, not
ever — so an accidental or mistaken tag would publish, and burn that number for good: the
click is what stops it, up to the last moment. What you keep is not nothing:
`verify` still runs format, lint, types and the full suite before anything is published,
the tagged commit must be on `main`, the tag must match `project.version`, the CHANGELOG
must have a section for it, and `v*` tags are protected against deletion.

It is a real trade. Releases stop being synchronous, which matters when the person who
tagged is not around to approve; and the gate protects against a mistake that cannot be
undone. Decide once, deliberately, rather than discovering it mid-release.

## The tag must be on main

The first thing `verify` does is refuse a tag whose commit is not `main`'s tip or an ancestor
of it: a tag on a release branch, on a pull request's head or on a local commit releases
nothing. It reads the full history of the checkout, and fails closed: if `origin/main` or the
history is missing, the release stops.

It catches a mistake, and only that. A tag runs the `release.yml` of the commit it points at,
so whoever writes that commit can take the check out of it. The approval on the `pypi`
environment is not in the file, and is what stands then.

## The site attached to each release

Every release carries its documentation site, built by the `site` job: the documentation,
the playground running the very wheel PyPI gets, the JSON Schemas, the spec pack, the agent core and
`llms.txt`, as `scenet-X.Y.Z-site.zip` on the GitHub Release. It is built before anything
is published, so a documentation build that fails (`sphinx -W`) stops the release while
nothing is out yet.

That attachment is the one build of the release's site there will ever be. The
documentation site serves every version from the attachments, so the site of a version is
exactly what was released, whatever has changed since. Anyone can also download it to read
offline; the playground in it needs a local web server, not `file://`.

### What the site serves

| Path | What |
|---|---|
| `/scenet/` | The latest release: documentation, playground, `schemas/`, `scenet-spec.md`, `scenet-core.md`, `llms.txt` |
| `/scenet/dev/` | `main`, rebuilt on every push |
| `/scenet/vX.Y/` | Each released minor version, its highest patch, from 0.8 |
| `/scenet/switcher.json` | The version switcher's data, which every version reads |

`pages.yml` builds `main`, downloads the site attached to each release, and assembles them
(`scripts/build_site.py`). It runs on every push to `main`, which changes `/dev/` and
nothing else, and when the release workflow completes, which moves the root to the new
release. **Run it by hand** (**Actions → Pages → Run workflow**) after a backfill, or after
deleting a release's site:

```bash
gh workflow run pages.yml
```

Some consequences worth knowing:

- **A documentation fix merged to `main` appears under `/dev/` only.** The root changes when a
  release does. To correct the documentation of a release people are using, cut a patch
  release: `/vX.Y/` and the root then serve it.
- **Only the three newest minor versions keep their playground**, besides the root and
  `/dev/`. An older version keeps its documentation, schemas and spec pack, and its
  `playground/` becomes a page pointing at the latest playground and at the full site on the
  release. GitHub Pages caps a site at 1 GB; the assembly fails before it gets there.
- **Every page names its counterpart at the root as canonical**, so search engines send
  readers to the current documentation.

To look at the site as it will deploy, build it and serve it locally — under `/scenet/`,
as Pages does, which the version switcher needs:

```bash
uv run python scripts/build_site.py
uv run python scripts/serve_site.py
```

That downloads the releases' sites with `gh`, so it must be signed in. With
`--releases DIR` it takes them from a directory instead, such as the one `backfill_site.py`
writes to.

### Backfilling a release made before that

Releases up to 0.11.0 were made before releases carried a site. **Actions → Site backfill
→ Run workflow**, giving the tag, builds one and attaches it:

```bash
gh workflow run site-backfill.yml -f tag=v0.11.0
```

It builds the release's own sources with its own lockfiles, and its playground runs the
wheel attached to that release. Only the files that make a build versioned
(`backfill_site.py` lists them) are taken from `main` and laid over the release's. That is
sound only where the release built its site with the same tooling as v0.11.0, which holds
from **v0.8.0 to v0.11.0**; the script refuses any other tag. The documentation of v0.1.0
to v0.7.0 is not on the site, and stays readable at its tag on GitHub.

The workflow never replaces a site already attached. To rebuild one, delete the asset from
the release first. The same build runs locally, without attaching anything:

```bash
uv run python scripts/backfill_site.py v0.11.0 --out build/backfill
```

**If immutable releases are ever enabled** for this repository, a published release can
no longer gain an asset, and backfilling stops being possible. Releases made by the workflow
are unaffected: their site is attached as they are created.

## Listing in the MCP registry

Automatic, as the release workflow's last job, once PyPI has the release. The
[official MCP registry](https://github.com/modelcontextprotocol/registry) stores metadata only:
`server.json` describes how to launch `scenet mcp` from the PyPI package, and the registry checks
that the package's description — the README — carries the `mcp-name` marker for the
`io.github.creatoan/scenet` namespace.

**This is done by a workflow, not from a laptop.** `mcp-publisher login github` — the interactive
login — fails for an organisation namespace: the registry's GitHub App is not installed on the
organisation, so the registry sees only `io.github.<your-user>/*` and answers 403 for
`io.github.creatoan/*`, whatever the role and whatever the membership visibility. That is an open
upstream bug reported by several people
([#1468](https://github.com/modelcontextprotocol/registry/issues/1468),
[#1537](https://github.com/modelcontextprotocol/registry/issues/1537),
[#1649](https://github.com/modelcontextprotocol/registry/issues/1649)). The workflow,
`.github/workflows/registry.yml`, logs in the other way the registry supports — GitHub's OIDC token,
which proves the namespace through the repository it runs in — and needs no secret.

`release.yml` calls that workflow after the GitHub Release, because the repository variable
`MCP_REGISTRY_PUBLISH` is `true`. It was switched on once a hand run had listed 0.9.0, which
proved the login works for this namespace, and 0.10.0 was the first release listed by the
release itself. There is nothing to do for the registry when you release.

Nothing waits on it: a failed listing leaves a complete release behind. **Run it by hand only
to retry one that failed**, or to list a release cut while the variable was unset: **Actions →
MCP Registry → Run workflow**, giving the tag (`v0.10.0`). Check the release run first: when
its *List in the MCP registry* job passed, the version is listed and there is nothing to retry.

To stop listing releases, delete the variable; `release.yml` then skips the job:

```bash
gh variable delete MCP_REGISTRY_PUBLISH
```

The workflow checks that `server.json` names the tag's version and that the version is on PyPI,
then runs `mcp-publisher validate`, `login github-oidc` and `publish`. **`publish` has no dry-run
flag**: an unknown flag is ignored, so `publish --dry-run` publishes. Use `validate`, which checks
the manifest against the live registry and changes nothing.

`mcp-publisher` is pinned to a version and a SHA-256 in the workflow, because it runs with the
credential in reach. To update it, download the new `linux_amd64` tarball, check it, and replace
both values.

A listing can be withdrawn. `mcp-publisher status --status deprecated|deleted <name> <version>`
(or `--all-versions`) changes a version's status, with an optional `--message`.

## PyPI is opt-in

The `publish` job is skipped unless the repository variable `PYPI_TRUSTED_PUBLISHER`
is `true`. It is, for this repository; this section is how it was set up, and what happens
without it:

```bash
gh variable set PYPI_TRUSTED_PUBLISHER --body true
```

That exists because a trusted publisher has to be registered through a web form on
pypi.org -- there is no API, deliberately, since it is the thing that grants publishing
rights. Until somebody has done that, the job cannot succeed, and gating it on an
explicit switch is better than every release failing on a step nobody enabled.

**A release still happens without it.** The GitHub Release is created either way, with
the sdist, the wheel and the `.vsix` attached, and the notes say to install from the
wheel URL rather than claiming a `pip install scenet` that would not work. The release
is only blocked if PyPI is enabled *and* fails -- announcing a version whose upload
broke halfway would be worse than not announcing it.

## Rehearsing first

Before the *first* real release, or any release you are nervous about, run the **TestPyPI
rehearsal** workflow from the Actions tab. It publishes to `test.pypi.org` — a throwaway
instance of the same software, periodically wiped — and then installs the result back in a
clean environment to prove the artifact works.

TestPyPI also refuses duplicate versions, so pass a `dev1`, `dev2`… suffix when you
re-rehearse the same version.

## If something goes wrong

**The release refused the tag.** `verify` fails before anything is published: the tagged
commit is not on `main`, the tag does not match `project.version`, or a gate is red. The tag
stays on GitHub. The `release tags` ruleset forbids deleting and moving a `v*` tag, and lets
nobody bypass it, the maintainer included. There are two ways out:

- **Release the next patch version**, and leave the refused tag without a release. Bump the
  version as in [Cutting a release](#cutting-a-release). The refused version's CHANGELOG
  section was never published: give its heading, and its link at the foot of the file, the
  new version. Then tag the merged commit on `main`.
- **Or lift the rule for that tag**, which only the maintainer can: disable the `release tags`
  ruleset (Settings → Rules → Rulesets), delete the tag, enable the ruleset again, then tag
  the merged commit on `main`.

  ```bash
  git tag -d v0.2.0 && git push origin :refs/tags/v0.2.0
  ```

**Published to PyPI, then found a bug.** You cannot replace it. Yank the release on PyPI —
which hides it from new installs while leaving it available to anyone who pinned it — and
release a patch version. Yanking is the recovery mechanism; deleting is not.

**The GitHub Release step failed after PyPI succeeded.** The package is out. Re-run just
that job from the Actions tab; it is idempotent apart from the release already existing.

## The AI-generation disclosure is a release requirement

Every published surface must carry the statement that this project is deliberately
AI-generated. Not as a courtesy — as a condition of publishing. Anyone who finds the
package on PyPI, installs the extension, or opens the playground is entitled to know what
they are looking at before they decide to rely on it.

It is said in one wording everywhere. A surface with room carries the whole notice, and a
surface of one line carries its first sentence, "This project is deliberately AI-generated."
Both are written in `tests/test_disclosure.py`: change the words there, then on each surface.

| Surface | Where it comes from |
|---|---|
| The PyPI project page | `README.md`, via `readme = "README.md"` |
| The GitHub landing page | `README.md` |
| The documentation site | `docs/index.md` |
| The playground | the header of `playground/index.html` |
| The VS Code extension | the `description` in `editor/package.json`, and `editor/README.md` |

`tests/test_disclosure.py` checks all of them, and checks that the README's disclosure comes
before its first section, in bold. It is tested rather than trusted
because it is exactly the kind of thing that quietly disappears: somebody rewrites a
description, trims a README, restructures a page, and it goes with them. Nobody notices,
because nothing was watching.

**Adding a new published surface means adding it to that test.** A new marketplace
listing, a new landing page, a package on another index — each is a place a stranger can
arrive without having read anything else.

## Versioning

[Semantic versioning](https://semver.org/spec/v2.0.0.html), applied to two things:

- **The Python API** — everything in `scenet.__all__`. Names outside it are internal and
  may change in a minor release.
- **The language** — a construct that stops compiling is a major change. New optional keys
  are minor.

`format_version` inside a Core document is separate, as `major.minor`: the minor is bumped when
a release adds something an older reader can leave out, the major when the shape of the document
changes incompatibly, and then the release ships the upgrade from the major before it. A Core's
JSON Schemas are published once per format version, at the address its `$schema` names.

While the version is below `1.0.0`, minor versions may break things. That is what being
below 1.0 means, and the status is [alpha](../explanation/status.md) for a reason.

## What is not automated, deliberately

Nothing decides on its own that a release should happen. There is no bot reading commit
messages and opening a release pull request.

That is a choice. Conventional-commit automation trades a small amount of typing for a
strict format on every commit message forever, and for a project of this size the
arithmetic does not work out. Deciding that a release is worth making is a judgement, and
it is a cheap one to make by hand.
