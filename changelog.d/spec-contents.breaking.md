- **Over MCP, `get_spec` answers a long part of the spec with its contents, not its text.**
  `language`, `gallery` and `diagnostics` no longer come in one answer: each lists its headings,
  and `heading` reads one. The language part had grown to where one more addition would have had
  `get_spec` refuse it. From Python, `scenet.spec_pack.part("language")` is still the whole text.
