- **Over MCP, `get_spec` answers a long part of the spec with its contents, not its text.**
  `language`, `gallery` and `diagnostics` no longer come in one answer: each lists its headings,
  and `heading` reads one. The language part had grown to where one more addition would have had
  `get_spec` refuse it. From Python, `scenet.spec_pack.part("language")` is still the whole text. An
  answer of the MCP tool `get_spec` that is contents begins with `**Contents only, not the text
  of`, and no other does. A `heading` that is not there is answered with the headings that hold
  the word, or mention it most, instead of every heading of the part.
