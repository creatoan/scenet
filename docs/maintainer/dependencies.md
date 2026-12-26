# Dependencies

**The maintainer looks at the open Dependabot alerts once a week**, on the day the weekly
version updates arrive, and whenever GitHub notifies a new one. There is also a check
before every release: a release does not go out with an alert open.

```bash
gh api repos/creatoan/scenet/dependabot/alerts --jq '[.[] | select(.state=="open")] | length'
```

That prints `0`, or there is work to do. An alert open longer than a week is never
"Dependabot will get to it": if Dependabot could, it already has.

Dependabot reads the lock files, so a `0` speaks for them and not for what is shipped. After
an override, check the built files (step 3 below): the playground served the old DOMPurify
while both of its alerts read as fixed.

## Why an alert can stay open

A security update is not held to the `[minor, patch]` limit in
`.github/dependabot.yml`: that limit belongs to the groups, and the groups apply to
version updates only. A security fix that needs a new major version gets its own pull
request.

What stops one is the dependency graph. When the vulnerable package is pulled in by
another, Dependabot has to stay inside that parent's version range, or bump the parent,
and it cannot when no release of the parent admits the fix yet. The update job then fails
without opening anything. The failure is visible only under **Actions → Dependabot
Updates**, as a run named after the package (`npm_and_yarn in /editor for minimatch`),
whose log says:

```text
The latest possible version that can be installed is 10.2.6 because of the following conflicting dependencies:
```

Dependabot retries a failed security update now and then, not when the parent it was
waiting for is released. The one for `@azure/msal-node` ran on 2026-10-28, a day before
`@azure/identity` 4.14.1 admitted the fix, and never ran again
([#344](https://github.com/creatoan/scenet/issues/344)).

## What to do

1. Find the path: `npm ls <package> --all` in `editor/` or `playground/`, or
   `uv tree --invert --package <package>` for Python.
2. If a newer release of the parent admits the fix within its range, refresh it:
   `npm update <parent>`.
3. If none does, override the one package under that parent alone, in `package.json`,
   so nothing else that depends on it is forced onto a new major too:

   ```json
   "overrides": {
     "@vscode/vsce": {
       "minimatch": "^11.0.1"
     }
   }
   ```

   For Python, the equivalent is `[tool.uv] override-dependencies` in `pyproject.toml`,
   which replaces what every parent asks of that package, their ceilings included.
   (`constraint-dependencies` only narrows a range, so it cannot admit a version a parent
   refuses.)
   Check that the parent still works with the new major: read how it calls the package,
   then run what exercises it (for `vsce`, `vsce ls` before and after must list the same
   files).

   Then check the built files, not the lock. A package may ship a copy of its dependency
   among its own files, which no override reaches, while `npm ls` reports the override as
   applied: `monaco-editor` does so with DOMPurify.
4. `package.json` holds no comments, so the pull request that adds an override says why.
   Remove the override once the parent's own range admits the fix.

## Overrides in force

- **docutils, `>=0.23.1,<0.24`**, for two advisories fixed in 0.23.1,
  [GHSA-c3cf-rq9c-2hg9](https://github.com/advisories/GHSA-c3cf-rq9c-2hg9) and
  [GHSA-v94f-35v7-v735](https://github.com/advisories/GHSA-v94f-35v7-v735). Every Sphinx that
  runs on Python 3.12 stops below docutils 0.23; Sphinx 9.2 admits it and needs 3.13. So the lock holds
  two Sphinx releases: 9.2 for Python 3.13 and later, which builds the published
  documentation, and 9.1 for 3.12, where the override lifts its cap so that the 3.12 tests
  keep reading the documentation. A marker on the `docs` group would have taken those tests off
  3.12 instead. Remove the override when 3.12 support goes;
  `tests/test_dependency_ranges.py` fails once nothing needs it.
- **dompurify, `^3.5.0`**, in `playground/package.json`, for Dependabot alerts 21 and 22
  ([GHSA-qm7q-q8h9-jg8q](https://github.com/advisories/GHSA-qm7q-q8h9-jg8q),
  [GHSA-hrxw-jjj6-2g2j](https://github.com/advisories/GHSA-hrxw-jjj6-2g2j)). `monaco-editor`
  imports a copy of DOMPurify vendored in its own files, so the override alone changes only
  the lock file: `playground/scripts/monaco-dompurify.ts` points that import at the locked
  package, and `playground/scripts/monaco-dompurify.test.ts` reads the version in the served
  files. Remove the override once `monaco-editor` itself asks for 3.5.0 or later. The
  redirect stays for as long as it imports its own copy, so that an alert on the lock file
  speaks for the page.
- **minimatch, `^11.0.1` under `@vscode/vsce`**, in `editor/package.json`, for Dependabot
  alerts 14 and 23
  ([GHSA-g3hv-75wg-m249](https://github.com/advisories/GHSA-g3hv-75wg-m249),
  [GHSA-3924-r96c-gp9w](https://github.com/advisories/GHSA-3924-r96c-gp9w), the second fixed
  in 11.0.10, which the lock file holds). `@vscode/vsce` 4.1.1 asks for minimatch 10. Remove
  the override once its own range admits 11.0.10 or later.

## Moving a runtime dependency's range

Every runtime dependency in `pyproject.toml` has a floor and a ceiling
([#440](https://github.com/creatoan/scenet/issues/440)), because the
promise of byte-identical output holds only for versions somebody has compiled the gallery
with. CI compiles it with the version `uv.lock` pins, with each floor
(`Goldens on the lowest dependencies`), with the newest version under each ceiling
(`Goldens on the latest dependencies`), and under Pyodide (in `TypeScript`), and compares every
byte with the goldens. `tests/test_dependency_ranges.py` fails if a range loses its ceiling, if
the ceiling admits the next minor after the locked version, or if the installed version is
outside the range.

**The ceiling** is the next minor after the locked version: fontTools 4.68 is locked, so the
range stops before 4.69. Dependabot's weekly update cannot cross it unseen: a pull request that
does fails the goldens, which is the point. Close it, and raise the ceiling on purpose:

1. Raise the ceiling past the new minor and lock it: `fonttools>=4.62.1,<4.70`, then
   `uv lock --upgrade-package fonttools` and `uv sync --all-groups`.
2. Regenerate and read what moved: `uv run python scripts/update_golden.py`, then
   `git diff --stat tests/golden docs/images`. A fontTools release usually moves PDF digests
   alone; a moved Core means a layout changed, which wants a reason before it is accepted.
3. Check the other end of the range: `uv run python scripts/dependency_ranges.py lowest`. If
   the floor now writes other bytes than the new version, raise the floor too, as far as the
   build Pyodide ships and no further (below).
4. Check Pyodide: `uv build --wheel`, then `npm run assets` and `npm run goldens` in
   `playground/`. Pyodide keeps its own build of the old version, so the same difference can
   show here.
5. Add a `changed` entry in `changelog.d/`, saying what output moved.

**The floor** is the build Pyodide ships, which is what the playground runs: it installs the
wheel against those builds and can fetch nothing else, so a floor above one makes the wheel
uninstallable there. `npm run assets` prints the Pyodide release; its `pyodide-lock.json`
names each build. When the playground moves to a new Pyodide, `npm run goldens` says whether
its builds still write the same bytes, and the floors may rise to them.

**When one end cannot be made to agree** -- a Pyodide build that writes other bytes than every
native version, say -- the difference is filed as an issue, and
`docs/reference/api/guarantees.md` narrows the promise to exclude it, saying so. A golden is
never regenerated on one platform alone.

## The inventories of other projects

The documentation links a name such as `dict` or `ValidationError` to the project that
documents it, through that site's inventory, `objects.inv`. The five inventories are committed
in `docs/_inventories/`, so a build fetches none of them: fetched, one reset connection to
docs.python.org gave hundreds of warnings under `-W` and failed a Pages deploy. To refresh
them:

```bash
uv run python scripts/refresh_inventories.py
```

It rewrites each file whose entries differ, and says what was added, removed or moved, and
which linked addresses are gone. A file that differs only in its bytes is left alone, as a site
compresses its inventory anew on every build. Run it again with `--linked`, which rewrites
`linked.txt` with the new addresses, and commit the result.

`docs/_inventories/linked.txt` lists every address the pages link through an inventory, sorted.
The documentation build holds it to its pages: a link it does not list fails under `-W`, and so
does a listed address that no page links. Each warning names the address, and the command that
rewrites the list from a build:

```bash
uv run python scripts/refresh_inventories.py --linked
```

Refresh when:

- **The build cannot find a name** the other project documents, after a change that names a
  newer one (`-W` fails on the unresolved reference).
- **The weekly check fails.** The `inventories` job of `linkcheck.yml` runs the script with
  `--check`, which writes nothing and fails when an address in `linked.txt` is no longer in its
  site's inventory, so that the link leads nowhere, or when a site moved, or cannot be read.
  Other entries removed, moved or added are counted and pass: the sites change most weeks, and
  what nothing here links breaks nothing.
- **A site moved.** The script writes nothing for it and names the new address. Put that in
  `intersphinx_mapping`, in `docs/conf.py`, then run it again: the pages' links change with it.

A new project is one line in `intersphinx_mapping`, one run of the script, and its licence in
`docs/_inventories/README.md` and `LICENSES.txt`: check that the licence allows a copy before
committing it.

