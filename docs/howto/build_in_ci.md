# Build and check a comic in CI

This guide makes GitHub Actions, GitHub's service for running commands on each change, look after
your comic. At every push and pull request, it checks the source file, shows what Scenet found as
annotations on the pull request, builds the SVGs and keeps them for you to download.

Your source file must be in the repository. The example assumes it is `comics/issue-01.scene.yaml`.
Replace that path with yours, and save this as a workflow:

```{code-block} yaml
:caption: .github/workflows/comic.yml

name: Check and build comic

on:
  push:
  pull_request:

permissions:
  contents: read
  actions: read
  security-events: write

jobs:
  comic:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1

      - uses: actions/setup-python@5fda3b95a4ea91299a34e894583c3862153e4b97 # v7.0.0
        with:
          python-version: "3.12"

      - name: Install Scenet
        id: install
        run: python -m pip install "scenet==0.18.0"

      - name: Check source
        id: check
        continue-on-error: true
        run: scenet check --format sarif -o scenet.sarif comics/issue-01.scene.yaml

      - name: Upload findings to code scanning
        if: >-
          always()
          && steps.check.outcome != 'skipped'
          && (github.event_name != 'pull_request'
          || github.event.pull_request.head.repo.full_name == github.repository)
        uses: github/codeql-action/upload-sarif@24c54180a607b1449ed407dd24f251e4e9147c8d # v4
        with:
          sarif_file: scenet.sarif
          category: scenet

      - name: Build SVGs
        id: build
        if: always() && steps.install.outcome == 'success'
        run: |
          mkdir -p dist
          scenet build comics/issue-01.scene.yaml -o dist/

      - name: Upload SVG artifact
        if: always() && steps.build.outcome != 'skipped'
        uses: actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9 # v7.0.2
        with:
          name: comic-svgs
          path: dist/*.svg
          if-no-files-found: ignore

      - name: Fail if the check found diagnostics
        if: steps.check.outcome == 'failure'
        run: exit 1
```

The check step has `continue-on-error`, so the job goes on when Scenet finds a problem. That way the
report is still uploaded and the SVGs are still built. The last step then makes the job fail.

The report is written in SARIF, the format GitHub's code scanning reads. The upload step has `if:
always()`, so it also runs after a failure. It is skipped for a pull request from a fork, because
the token of a fork cannot write code-scanning results.

You can download the SVGs from the **Artifacts** section of the workflow run.

Run `scenet check` from the top of the repository, as above. Code scanning recognises an alert from
one run to the next by its rule, its file, and a hash of the text at its line, which the upload step
adds to the report. When you run the check from the top, Scenet names each file by its path in the
repository, so the name stays the same. A file outside the folder the check runs in [is not named
that way](../reference/cli.md#files). Scenet also writes a fingerprint in the report, which is for
[other tools that read it](../reference/cli.md#fingerprints).

## Code scanning availability

Code scanning is free for public repositories. For a private or internal repository, you need
[GitHub Code Security
enabled](https://docs.github.com/en/code-security/how-tos/find-and-fix-code-vulnerabilities/integrate-with-existing-tools/upload-sarif-file).
The upload also needs the permission `security-events: write`, which the workflow above grants.

If you do not have Code Security, use `--format text` instead. Scenet then prints each finding on
one line, as `file:line:column: rule: message`. A [GitHub Actions problem
matcher](https://github.com/actions/toolkit/blob/main/docs/problem-matchers.md), a file of patterns
that GitHub looks for in the output, turns those lines into annotations. Save this one as
`.github/scenet-problem-matcher.json`:

```json
{
  "problemMatcher": [
    {
      "owner": "scenet-note",
      "severity": "warning",
      "pattern": [
        {
          "regexp": "^(.*):(\\d+):(\\d+): note: ([^:]+): (.*)$",
          "file": 1,
          "line": 2,
          "column": 3,
          "code": 4,
          "message": 5
        }
      ]
    },
    {
      "owner": "scenet",
      "pattern": [
        {
          "regexp": "^(.*):(\\d+):(\\d+): (?!note: )([^:]+): (.*)$",
          "file": 1,
          "line": 2,
          "column": 3,
          "code": 4,
          "message": 5
        }
      ]
    }
  ]
}
```

The first matcher shows Scenet's notes as warnings. The second shows every other finding, and leaves
out the lines that start with `note`, so that `note` is not taken for the name of a rule.

Then replace the check step and the SARIF upload step of the workflow with these two. Keep the final
step, which makes the job fail:

```{code-block} yaml
:caption: Part of .github/workflows/comic.yml

      - name: Register Scenet problem matcher
        run: echo "::add-matcher::.github/scenet-problem-matcher.json"

      - name: Check source
        id: check
        continue-on-error: true
        run: scenet check --format text comics/issue-01.scene.yaml
```

## Inspect findings locally

To read the same report on your computer, run `scenet check --format sarif -o scenet.sarif
comics/issue-01.scene.yaml`. Then open `scenet.sarif` with Microsoft's [SARIF Viewer for VS
Code](https://github.com/microsoft/sarif-vscode-extension).

Always give an exact version of Scenet in CI, as the workflow does. Before `1.0.0`, a minor release
may contain breaking changes, so change the version only when you decide to upgrade.

If you check documents from a Python program of your own, see [Outputs, batch and
CI](../tutorial/python/outputs_batch_and_ci.md).

*Last checked with Scenet 0.18.0. The documentation test suite runs Python and bash examples, but
does not execute this GitHub Actions workflow.*
