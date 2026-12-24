# Changelog entries waiting for a release

Each pull request that a user can notice adds **one file here**, instead of a line in
[`CHANGELOG.md`](../CHANGELOG.md), so that two open pull requests never edit the same lines. A
release gathers the files into `CHANGELOG.md`, verbatim, and removes them
([Releasing](../docs/maintainer/releasing.md)).

## The name

`<what-it-is>.<kind>.md`, in lowercase letters, digits and hyphens. Your branch's name, without
a `claude/` prefix, serves well; no pull request number is needed. The kind says the section:

| File | Section |
|---|---|
| `spread-balloons.added.md` | Added |
| `one-compile-function.breaking.md` | Changed (breaking) |
| `lazy-kerning.changed.md` | Changed |
| `old-flag.deprecated.md` | Deprecated |
| `old-module.removed.md` | Removed |
| `empty-cue-crash.fixed.md` | Fixed |
| `docutils-bump.security.md` | Security |
| `large-pictures.known-limitations.md` | Known limitations |
| `one-compile-function.upgrading.md` | opens the version's notes, above the sections |

## The text

The finished Markdown, in words a reader of the release notes understands: it is copied as it
is. One entry, starting `- `, its next lines indented two spaces; no heading; one newline at
the end. A line that starts with `#`, even inside a code fence, is read as a heading and
refused. Links are full addresses (`https://...`): the file is copied to the top of the
repository and read on the site and in the release notes, where a relative path leads nowhere. For example, `lazy-kerning.changed.md`:

```markdown
- **Kerning is read when a pair first needs it**: the first measurement of a face is faster.
  No output changes.
```

An `upgrading` file is prose instead: what someone coming from the release before has to do.

## Commands

```bash
uv run python scripts/changelog_entries.py check   # every file can be gathered
uv run python scripts/changelog_entries.py show    # Unreleased, with them in it
```
