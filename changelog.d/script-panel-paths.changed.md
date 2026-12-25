- **A finding in a panel of a comic script names its panel**
  ([#617](https://github.com/creatoan/scenet/issues/617)): in the text, `[panel 1]`, in SARIF and
  in MCP, whose `compile_panel` files a note under the panel it is about. Its path starts
  `("panels", "1", ...)`, as a scene's does, where it started with the panel's label, so a fault in
  `PANEL cast` had the path of one in the front matter's `cast`. An error raised reading a panel,
  and one for an `@over:` that names no panel, now say where they are too, as `scenet check` does.
  The fingerprints of findings in a script's panels change once; those of its front matter, and of
  every scene, do not.
