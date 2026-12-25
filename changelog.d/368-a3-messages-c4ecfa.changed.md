- **A value the language does not take is said in Scenet's words.** Messages such as
  `Field required`, `Input should be a valid tuple` or a list of enum values in quotes are
  gone: each now names the key, says what to write (`'size' takes a list, as in
  'size: [1000, 800]'`), and for a value from a closed set lists the set and suggests the
  nearest (`did you mean 'close_up'?`), which a finding also carries as `allowed` and
  `suggestion` in SARIF and over MCP. Rules, paths, fingerprints and exit codes do not
  change.
