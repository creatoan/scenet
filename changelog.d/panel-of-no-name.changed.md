- **A finding in a panel whose name is not an identifier names no panel, in a scene's mapping too**
  ([#617](https://github.com/creatoan/scenet/issues/617)): `panels: {bad name: ...}` said
  `[bad name]`, where a list of panels names none for the same `id`. The path still holds the name
  as written, so its fingerprint does not change.
