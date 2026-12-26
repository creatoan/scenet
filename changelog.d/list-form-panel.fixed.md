- **A finding in a list of panels names the panel by its `id`**
  ([#370](https://github.com/creatoan/scenet/issues/370)): `[panel two]`, where `scenet check`,
  SARIF and MCP said `[panel 1]`, the panel's place in the list. An item whose `id` is missing,
  already used by another panel, or not an identifier names no panel. `Diagnostic.panel` can be
  given when a finding is built, and is no part of what two findings are compared by. Paths, lines
  and fingerprints do not change.
