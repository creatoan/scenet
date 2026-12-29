- **What is wrong with a document, as data**
  ([#372](https://github.com/creatoan/scenet/issues/372)), for a program, an agent or a model
  that wants findings without reading prose or SARIF.
  - `scenet check --format json` writes a list with one flat object a finding: `rule`, `level`,
    `message`, `panel`, `path`, `file`, `line`, `column`, `end_line`, `end_column`, `allowed`
    and `suggestion`. `scenet schema --findings` writes its JSON Schema, which
    [the site serves too](https://creatoan.github.io/scenet/schemas/findings.schema.json). A
    later release may add a key: ignore one you do not know.
  - `scenet.check(source)` returns the same findings in Python, from a text or a `Path`, as
    `Diagnostic`s. A fault in the document is returned, never raised.
  - `-` as a file name reads the document from standard input, for `scenet check` and
    `scenet build`. `--stdin-kind script` says it is a comic script. The files it names are
    read from the current directory, and `build` writes `stdin.svg` there unless `-o` says
    otherwise.
  - `scenet check --deep` also reports what the compiler decided -- a camera that retreated, a
    tail that bent -- as notes, as the MCP tool `validate` does with `deep`. Notes never fail a
    check, so no exit status changes; a SARIF report made with `--deep` can hold more results.
