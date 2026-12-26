# OpenSSF Best Practices: the "passing" answers

The [OpenSSF Best Practices](https://www.bestpractices.dev/) badge is a self-certified
questionnaire. This page holds an answer to every criterion of the **passing** level, with the
evidence in the repository, so that whoever submits it has nothing left to look up. The
criteria are those listed at <https://www.bestpractices.dev/en/criteria/0>; the list is
re-read before each submission, because the site changes it.

Nothing here has been submitted. Submitting is a public act by the repository owner, on the
site, signed in with their GitHub account. Where the answer depends on something only the
owner can see (settings, a report's age), it says **Owner to confirm**.

Links to files point at `main` on GitHub, which is where the form's URL fields want them.
The documentation site is <https://creatoan.github.io/scenet/>.

```{contents}
:local:
:depth: 1
```

## Where it stands

Of the criteria below, **one is Unmet** and several need the owner's confirmation (marked **Owner to confirm**); every
other one is Met or N/A, with the evidence named. The Unmet one, and why:

| Criterion | Why |
|---|---|
| `vulnerability_report_response` | The project makes no commitment to a response time, by decision (2026-12-21): it answers reports as best it can, with no promised delay, and studies outside contributions within the maintainer's availability. The criterion is **Unmet by decision**, and N/A while no report arrived in the last six months (**Owner to confirm** in the repository's Security tab). [SECURITY.md](https://github.com/creatoan/scenet/blob/main/SECURITY.md) says the same. |

This is a decision, not an oversight: no response time is promised, and the page does not
ask the project to promise one.

## Basics

| Criterion | Answer | Evidence |
|---|---|---|
| `description_good` | Met | [README](https://github.com/creatoan/scenet/blob/main/README.md) and the [documentation home](https://creatoan.github.io/scenet/) say what it does: it compiles a semantic description of a comic panel into SVG. |
| `interact` | Met | The README and [CONTRIBUTING.md](https://github.com/creatoan/scenet/blob/main/CONTRIBUTING.md) say how to install it (`pip`/`uv`), where to file a bug or an enhancement (the [issue forms](https://github.com/creatoan/scenet/tree/main/.github/ISSUE_TEMPLATE)), and how to contribute. |
| `contribution` | Met | [CONTRIBUTING.md](https://github.com/creatoan/scenet/blob/main/CONTRIBUTING.md): a pull request, run through `scripts/prepush.py`, then the checks CI requires. |
| `contribution_requirements` | Met | The same file lists every gate (formatter, linter, two type checkers, tests, docs build) and the [pull request template](https://github.com/creatoan/scenet/blob/main/.github/PULL_REQUEST_TEMPLATE.md) asks how the change was checked. |
| `floss_license` | Met | 0BSD, in [LICENSE](https://github.com/creatoan/scenet/blob/main/LICENSE). |
| `floss_license_osi` | Met | 0BSD is [approved by the OSI](https://opensource.org/license/0bsd). |
| `license_location` | Met | [LICENSE](https://github.com/creatoan/scenet/blob/main/LICENSE) at the root, and `license` and `license-files` in [pyproject.toml](https://github.com/creatoan/scenet/blob/main/pyproject.toml). |
| `documentation_basics` | Met | The [tutorial and how-to guides](https://creatoan.github.io/scenet/). |
| `documentation_interface` | Met | The [reference](https://creatoan.github.io/scenet/reference/): language, command line, Python API, Panel Core, MCP. |
| `sites_https` | Met | GitHub, PyPI and GitHub Pages all serve HTTPS only. |
| `discussion` | Met | GitHub issues and pull requests: searchable, addressable by URL, open to anyone with an account, no client to install. Discussions are not enabled and are not needed. |
| `english` | Met | Everything is written in English, and the issue forms ask for English. |
| `maintained` | Met, **Owner to confirm** | Commits and releases land weekly ([releases](https://github.com/creatoan/scenet/releases)). Note that SECURITY.md says no *version* is supported; the criterion asks whether the *project* is maintained, which its history shows, but a reviewer may read the two together. |

## Change control

| Criterion | Answer | Evidence |
|---|---|---|
| `repo_public` | Met | <https://github.com/creatoan/scenet>. |
| `repo_track` | Met | git history: author, date and message of every change. |
| `repo_interim` | Met | Work is merged to `main` by pull request, not only at releases. |
| `repo_distributed` | Met | git. |
| `version_unique` | Met | Each release has its own version in `pyproject.toml`; a [test](https://github.com/creatoan/scenet/blob/main/tests/test_build_in_ci.py) holds the documentation to it. |
| `version_semver` | Met | [Semantic Versioning](https://semver.org/spec/v2.0.0.html), stated at the top of [CHANGELOG.md](https://github.com/creatoan/scenet/blob/main/CHANGELOG.md). |
| `version_tags` | Met | Every release is a `vX.Y.Z` git tag ([tags](https://github.com/creatoan/scenet/tags)); [releasing](releasing.md) makes the tag the source of truth. |
| `release_notes` | Met | [CHANGELOG.md](https://github.com/creatoan/scenet/blob/main/CHANGELOG.md), written for people, and the GitHub release carries it ([releasing](releasing.md)). Not a log. |
| `release_notes_vulns` | N/A | No release has fixed a vulnerability with a CVE assigned. Answer again if one does. |

## Reporting

| Criterion | Answer | Evidence |
|---|---|---|
| `report_process` | Met | The [issue forms](https://github.com/creatoan/scenet/issues/new/choose). |
| `report_tracker` | Met | GitHub issues. |
| `report_responses` | Met, **Owner to confirm** | Answer by looking at the issues opened in the last 2 to 12 months and counting those that got a reply or a linked pull request; the maintainers and their sessions answer in the issue or fix it in a pull request that closes it. |
| `enhancement_responses` | Met, **Owner to confirm** | The same count, over issues opened with the feature request form. |
| `report_archive` | Met | [github.com/creatoan/scenet/issues](https://github.com/creatoan/scenet/issues), public and searchable. |
| `vulnerability_report_process` | Met | [SECURITY.md](https://github.com/creatoan/scenet/blob/main/SECURITY.md), which GitHub shows on the repository's Security tab. |
| `vulnerability_report_private` | Met | The same file: GitHub private vulnerability reporting. **Owner to confirm** the setting is on. |
| `vulnerability_report_response` | **Unmet by decision**, or N/A | See the table at the top. |

## Quality

| Criterion | Answer | Evidence |
|---|---|---|
| `build` | Met | `uv build` produces the sdist and wheel; CI's *Package* job builds them, and `scripts/check_reproducible.py` builds them twice and compares the bytes. |
| `build_common_tools` | Met | `uv build` and a standard `pyproject.toml` build backend ([pyproject.toml](https://github.com/creatoan/scenet/blob/main/pyproject.toml)). |
| `build_floss_tools` | Met | Every tool in the build and the checks is FLOSS. |
| `test` | Met | `pytest`, in the repository, run by `uv run pytest` ([CONTRIBUTING.md](https://github.com/creatoan/scenet/blob/main/CONTRIBUTING.md)); [testing](testing.md) describes the layers. |
| `test_invocation` | Met | `pytest`, the standard way for Python. |
| `test_most` | Met | Branch coverage is measured (`[tool.coverage.run]` in pyproject), and mutation testing checks that the tests would notice a change ([testing](testing.md)). |
| `test_continuous_integration` | Met | [ci.yml](https://github.com/creatoan/scenet/blob/main/.github/workflows/ci.yml) on every pull request, plus macOS and Windows runs. |
| `test_policy` | Met | "Tests first" in [AGENTS.md](https://github.com/creatoan/scenet/blob/main/AGENTS.md) and the checkbox "Tests cover it" in the [pull request template](https://github.com/creatoan/scenet/blob/main/.github/PULL_REQUEST_TEMPLATE.md). |
| `tests_are_added` | Met | Any recent feature pull request adds its test file or cases; point the form at one, for example a merged pull request from the [release notes](https://github.com/creatoan/scenet/blob/main/CHANGELOG.md). |
| `tests_documented_added` | Met | The same checkbox, in the instructions for a change. |
| `warnings` | Met | `ruff` (a wide rule set in `[tool.ruff.lint]`), `ty` and `basedpyright`, all blocking. |
| `warnings_fixed` | Met | They are required checks: a warning fails the pull request. The documentation build runs with `-W`. |
| `warnings_strict` | Met | Typing is strict, a bare `# type: ignore` is rejected, and the docs build treats warnings as errors. |

## Security

| Criterion | Answer | Evidence |
|---|---|---|
| `know_secure_design` | Met, **Owner to confirm** | The owner attests. In the repository: the [security model](https://creatoan.github.io/scenet/explanation/security_model.html), a strict YAML profile, root-confined paths, each guarantee named by a test. |
| `know_common_errors` | Met, **Owner to confirm** | The same documents name the classes of error (untrusted YAML, path traversal, decompression bombs, output escaping) and the test that holds each defence. |
| `crypto_published` | N/A | Scenet implements and uses no cryptography. The only hash is SHA-256 for fingerprints and font identity, from the standard library. |
| `crypto_call` | N/A | As above. |
| `crypto_floss` | N/A | As above. |
| `crypto_keylength` | N/A | As above. |
| `crypto_working` | N/A | As above. |
| `crypto_weaknesses` | N/A | As above. |
| `crypto_pfs` | N/A | As above. |
| `crypto_password_storage` | N/A | Scenet stores no passwords. |
| `crypto_random` | N/A | Scenet generates no keys or nonces; its output is deterministic by design. |
| `delivery_mitm` | Met | Source on GitHub and packages on PyPI, both over HTTPS; releases are published by trusted publishing, no token ([secrets](secrets.md)). |
| `delivery_unsigned` | Met | No hash is fetched over HTTP. |
| `vulnerabilities_fixed_60_days` | Met, **Owner to confirm** | Dependabot alerts are looked at weekly and a release does not go out with one open ([dependencies](dependencies.md)). Check the Security tab for any alert older than 60 days. |
| `vulnerabilities_critical_fixed` | Met | The same routine. |
| `no_leaked_credentials` | Met | No secret is needed by the project: publishing uses no token ([secrets](secrets.md)). |

## Analysis

| Criterion | Answer | Evidence |
|---|---|---|
| `static_analysis` | Met | [CodeQL](https://github.com/creatoan/scenet/blob/main/.github/workflows/codeql.yml) on every pull request, and `ruff`, `ty`, `basedpyright` and, over the workflows, [zizmor](index.md#the-gates) in CI. |
| `static_analysis_common_vulnerabilities` | Met | CodeQL's security queries, and the `S` (flake8-bandit) rules of ruff, enabled in `[tool.ruff.lint]`. |
| `static_analysis_fixed` | Met | A CodeQL alert is a code-scanning alert on the repository; none is left open. **Owner to confirm** on the Security tab. |
| `static_analysis_often` | Met | On every pull request and weekly ([codeql.yml](https://github.com/creatoan/scenet/blob/main/.github/workflows/codeql.yml)). |
| `dynamic_analysis` | Met | Fuzzing ([fuzz.yml](https://github.com/creatoan/scenet/blob/main/.github/workflows/fuzz.yml), [fuzz-weekly.yml](https://github.com/creatoan/scenet/blob/main/.github/workflows/fuzz-weekly.yml)), property tests and mutation testing; see [testing](testing.md#fuzzing). |
| `dynamic_analysis_unsafe` | N/A | Pure Python; no C or C++ is shipped. |
| `dynamic_analysis_enable_assertions` | Met | Property tests and the fuzzers run with the invariants of `tests/invariants.py` asserted. |
| `dynamic_analysis_fixed` | Met | A finding from the fuzzers becomes a regression file in `tests/fuzz_regressions` and a fix in its own pull request. |
