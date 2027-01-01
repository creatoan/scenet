# Testing

The suite has three layers, and each catches what the one before cannot.

| Layer | Where | What it checks |
|---|---|---|
| Examples | `tests/test_*.py`, docstrings, the Markdown docs | One input, one expected answer |
| Properties | `tests/properties/` | A rule, against every input a generator can draw |
| Invariants | `tests/invariants.py` | What a correct panel is, shared by both layers above |

Coverage says which lines ran, not whether anything checked what they did. The bugs
that prompted these tests were in code the suite already ran, at 95% coverage; nobody had
written the input that broke it. The properties exist for that gap: the checks that used to run on five hand-written panels now
run on every panel `tests/strategies.py` can draw.

Coverage, branches included, is measured by `uv run pytest` and must reach 90%. In CI only
the Linux Python 3.14 job measures it; the 3.12, 3.13 and Windows jobs run the same tests
with `--no-cov`. Before 3.14, coverage cannot use `sys.monitoring` for branches and falls
back to a tracer, which made the 3.12 job, a required check, the slowest of every pull
request. Pass `--no-cov` locally too when the number is not what you are after.

## The properties

`tests/properties/test_panel_properties.py` compiles generated single-panel documents and
checks four kinds of property, the kinds that have found real bugs in numerical code
(*Falsify your Software*, SciPy 2020):

- **Determinism.** Compiling twice gives byte-identical Core JSON and SVG, with and
  without live text, and the debug overlay.
- **Invariants.** A compiled panel satisfies everything in `tests/invariants.py`:
  - balloons and captions stay inside the margin, off every face, out from under any
    exclusion, and clear of each other;
  - each one reads after **every** box before it, not only the last;
  - every tail runs from its balloon to its speaker;
  - the SVG parses, its ids are unique and every reference resolves, no number in it is
    `nan` or `inf`, its `viewBox` is the panel's size, and every glyph is drawn at the
    scale it was measured at.
- **Round trip.** Panel Core reads back equal, and writes back the same bytes.
- **Oracle.** `scenet check --deep` is clean exactly when the panel compiles, and
  otherwise reports one finding whose rule names how it failed. A compile may fail only
  with `BalloonPlacementError` or `LayoutError`; anything else escaping is a bug.

`tests/properties/test_page_properties.py` does the same for books:

- **Reading order.** Frames come out tier by tier, left to right, down each column, each
  inset before or after its parent as `read` says. The expected order is worked out from
  the authored pages by `tests.strategies.scenes`, never by asking the solver.
- **Frames.** Every frame stays inside the page margins, and no two overlap, compared as
  the shapes they are drawn as, so a slanted tier's shared cuts count. The exception is an
  inset, which lies wholly inside its parent. Each panel is compiled at its frame's size.
- **Round trip and determinism.** Page Core reads back equal and writes back the same
  bytes, and compiling twice gives the same pages.
- **SVG.** Pages, a book of pages and a strip all pass the SVG checks, ids included:
  unique across every page, not only within one.
- **Comic scripts lose nothing.** As many panels as were written, each holding as many
  balloons and captions as it had lines, whether panel numbers run on or start again on
  each page.

`tests/properties/test_broken_documents.py` holds `scenet check` to its purpose:

- **One mistake, one finding.** A valid generated document with exactly one mistake from
  the catalogue in `tests.strategies.MISTAKES` -- a misspelled key, a missing field, a
  wrong type, `.nan`, an unknown actor, a cycle, a duplicate key and the rest -- gives
  exactly one finding, under the right rule, at the right path, on a line that holds the
  mistake, in a SARIF document that serialises. Every entry runs against its own examples.
  Scenes add a page naming a missing panel, a panel placed twice, two stacks side by side
  and a missing `over:` parent; scripts add a repeated PANEL heading.
- **Two mistakes, two findings.** Independent mistakes in fields are reported
  independently.
- **Never a traceback.** Arbitrary documents, arbitrary text and arbitrary scripts get
  findings, never an exception and never the `internal` rule, and `scenet check` exits 0
  or 1.

A cross-reference check, such as an unknown actor, runs only once every field is valid,
so a document with a broken field and an unknown actor reports the field first. That is
by design: the reference cannot be checked against a cast that did not validate.

## Golden outputs

`tests/test_golden.py` checks the promise in the reference that two machines produce files
`cmp` calls equal, which compiling twice in one process cannot see. It builds the whole
gallery through `scenet build`, in every CI job -- Linux on 3.12, 3.13 and 3.14, and Windows -- and
compares the bytes on disk with what is committed:

- `tests/golden/core/` holds every Panel Core and Page Core, so a layout change is reviewed
  coordinate by coordinate in the diff;
- `tests/golden/digests.json` holds the SHA-256 of every SVG: panels, overlays, live text,
  strips and pages; and of every print PDF;
- `docs/images/gallery/` holds what the documentation shows of each gallery example: its pages,
  or else its strip, or else its one panel, written whole. An example lettered over a picture
  of its own is built once more with `--embed-images` for it, since an SVG shown as an image
  loads nothing from outside itself. `tests/test_docs_gallery.py` holds each picture to its
  digest;
- `tests/golden/findings.json` holds every finding `scenet check` gives, with and without
  `--deep`, on every gallery example, every document of `tests/rule_corpus/` and its fixed
  twins, and every document of `tests/finding_corpus/`: its rule, level, message, path, file,
  region and fingerprint. The rule corpus says which rule a document breaks; this says
  everything else, and the gallery is there for what it does not say -- a check that lost the
  document's folder or its puppets would find fault with it;
- `tests/golden/parsed.json` holds the SHA-256 of what the front ends read from each of the
  same documents -- every panel's IR, a script's lines, notes and page layout -- or of how they
  refused it: what is read on the way to a Core, which a Core does not show.

`tests/finding_corpus/` is one document for each way of reaching a finding or a refusal that
neither the gallery nor the rule corpus takes: a fault inherited over a panel, a default no
panel overrides, a script's every refusal. Mutation testing is what found each of them
missing ([#345](https://github.com/creatoan/scenet/issues/345)); a new way of refusing a
document adds one.

It also builds the gallery in two processes with different `PYTHONHASHSEED`s, and one scene
and one script from a relative path, an absolute one and another directory; each must
write the same bytes, and none may hold the path it was built from.

After a change that is meant to move the output, regenerate the goldens and read the diff:

```bash
uv run python scripts/update_golden.py
```

`--check` exits 1 and names every stale golden without writing anything.

A golden says that the output has not changed, never that it was right: until
[#651](https://github.com/creatoan/scenet/issues/651) was fixed, the goldens held faces off
their panels. So `tests/test_golden_framing.py` holds every Panel Core golden to what
[shot types](../reference/shot_types.md) promises of a face, through
`assert_faces_are_framed` in `tests/invariants.py`, which names each exception the reference
makes. A golden that fails it is a solver bug, fixed in the solver: the check is loosened
only for an exception the reference states.

## The rules of the page

A golden says nothing about whether a picture is right, so the rules a reader would hold a
panel to are computed from its resolved Panel Core, in `tests/invariants.py`
([#385](https://github.com/creatoan/scenet/issues/385)):

| Rule | What fails |
|---|---|
| `assert_lettering_is_placed` | a balloon or caption over a face, past the margin, over another, read out of order, or with a tail that does not reach its speaker |
| `assert_effects_are_placed` | a sound effect over a face, past the margin or over another |
| `assert_letters_are_inside` | a letter not on the paper of its balloon or caption, the outline's ink excluded |
| `assert_drawn_shapes_are_clear` | a balloon *as drawn* (a shout's burst reaches past its box) over a face or other lettering |
| `assert_tails_cross_no_balloon`, `assert_tails_cross_no_caption_or_sound` | a tail drawn across another balloon, a caption or a sound effect |
| `assert_tails_reach_the_mouth` | a tail that ends more than `TIP_REACH` face radii from the mouth, unless it ends on the frame |
| `assert_nothing_leaves_the_panel` | a balloon, tail, caption or sound effect cut by the edge of the panel |
| `assert_no_balloon_covers_a_figure_needlessly` | a balloon covering 1 % of itself or more with a figure when a place of its size is free: inside the margin, off faces and lettering, in reading order |
| `assert_lettering_is_painted_last` | anything but the border painted after the first letter |

`tests/test_invariants_gallery.py` holds every lettered Panel Core golden to them, one test per
picture that reports every rule it breaks. `tests/test_invariants_generated.py` holds 40
generated panels to the rules that look at what is drawn. They were drawn once and are
committed in `tests/invariants_sample.yaml`, text, margin and files, so a new Hypothesis or a
new strategy does not change them; `uv run python -m tests.draw_invariants_sample` draws a new
sample, only on purpose. `tests/test_invariants.py` shows each rule failing on a panel broken
on purpose; `assert_faces_are_framed` is shown in `tests/test_golden_framing.py`. A new rule
comes with such a test.

A picture that breaks a rule is a bug in `src/`, fixed there. One that is to be fixed later is a
line of `tests/invariants_known.yaml`, with its issue:

- a broken rule, of a golden or of a sampled panel, is a strict expected failure, so the fix
  fails that test, which takes the line out;
- a balloon over a figure is a matter of degree: the line holds the share it covers today,
  and it fails when it covers more, or less.

The rule is never loosened to let a picture through. The gallery and sample sweeps are not run
under mutmut, where each surviving mutant would run all of them; `tests/test_invariants.py`
is.

## The print plates

`tests/test_print_separations.py` renders the print PDF ([#80](https://github.com/creatoan/scenet/issues/80)) to its plates with
Ghostscript's `tiffsep` device, one per ink, and checks the black-plate rule in ink: lettering
on K alone, an overprinting line leaving the colour under it, the paper and reversed captions
knocking out, the night foreground rich black. `qpdf --check` reads every gallery PDF. Both
are external tools, installed in CI's Python 3.14 job, where `SCENET_REQUIRE_PRINT_TOOLS` makes
a missing one fail; elsewhere the tests skip without them. To run them locally, install
Ghostscript (`gs`, or `gswin64c` on Windows) and qpdf, then:

```sh
SCENET_PLATES_DIR=print-plates uv run pytest tests/test_print_separations.py
```

`SCENET_PLATES_DIR` keeps the plates, which CI also uploads as the `print-plates` artifact.
They are looked at, never kept as goldens: the determinism contract is on the PDF's bytes.

## The reference as a contract

`docs/reference/cli.md` is the specification, so `tests/test_reference_contract.py`
holds the code to it, failing in both directions -- documented and missing, or present and
undocumented:

- each command's options, their choices and the values marked as defaults, against
  `scenet.cli.build_parser()`;
- each command's exit-status table, against a scenario that produces every code in it;
- each command's and each option's release, against `docs/reference/cli.since.toml`, which
  `scripts/mine_cli_since.py` mines from the tags, and each option against a `bash` example
  in its command's section that uses it;
- the extension table, against the frontends `build` reads with;
- every rule except `internal`, against a document in `tests/rule_corpus/` named after it
  that must produce exactly one finding of that rule, read beside `examples/gallery` as the
  playground reads a document, and the rule objects SARIF emits against the catalogue;
- the behavioural sentences -- output naming, clashes, `--quiet`, what `check` writes,
  SARIF on stdout -- one test each.

`docs/reference/diagnostics.md` is generated from the catalogue and the same corpus by
`scripts/build_diagnostics.py`, and `tests/test_diagnostics_reference.py` holds it to them:
an entry for every rule and every compile note, each document giving exactly its diagnostic,
each fixed twin in `tests/rule_corpus/fixed/` giving nothing, and the cards and the entries
linking each other.

The `scenet` lines of every `bash` block in the documentation run as well, in-process in a
copy of `examples/` (`tests/shell_examples.py`). `pip`, `uv`, `git` and the like never run.
A block that needs a file the reader creates along the way is marked `<!--- skip: next -->`.

A new rule needs a corpus document; a new option needs a definition in the reference. The
tests say which.

## Examples a reader can paste

A reader copies an example into a fresh file and runs it, and it must work. The suite runs
every example that way ([#317](https://github.com/creatoan/scenet/issues/317)), and fails on each way it could not:

- **A missing import.** `--doctest-modules` runs a docstring's examples in a copy of its
  module's globals, where an example could call the function it documents without importing
  it. A hook in the root `conftest.py` empties them first: each docstring runs with builtins
  only, as a pasted script does.
- **A block that leans on an earlier one.** Sybil runs every example of a page in one
  namespace. The root `conftest.py` gives each Python block a namespace of its own; the
  `>>>` lines of one block still share it, as the lines of one session do.
- **A public name imported from a submodule.** `from scenet.ir import Mass` works, and teaches
  an import path the API does not promise. A name in `scenet.__all__` is imported from
  `scenet`; any other class or function from the module that defines it, not one that only
  imports it.
- **A document that does not compile.** Every `yaml` and `scenet-script` block in `docs/` and
  `README.md` is compiled as the kind of document it shows: a scene when it holds `panels:` or
  `pages:`, a script when it is a `scenet-script` block, and a panel otherwise. A comic script
  in a `text` or untagged block fails, since it would never be compiled.

A block that is only a part of a document says so where the reader sees it, in a caption:

````markdown
```{code-block} yaml
:caption: Part of story.scene.yaml

pages:
  - tiers: [{panels: [arrival, door]}]
```
````

A caption of `Part of <document>` is not compiled, on purpose; a YAML part is still read as
YAML. A caption that is a file name says what the block is when its contents cannot: a
`*.puppet.yaml` is loaded as a puppet, a `*.art.yaml` as an artwork contract, and a file
Scenet does not read, such as `.github/workflows/comic.yml`, is only read as YAML. Any other
caption is an error. The README holds no caption, since GitHub and PyPI render no MyST: every
block of it is complete. A block that is an example file word for word, as each one on the
gallery page is, is compiled by `tests/test_gallery.py` beside the files it names.

`tests/doc_examples.py` holds the mechanisms and `tests/test_doc_examples.py` the tests,
including one per mistake above, on an example written to make it.

## Profiles

A property failure has to replay identically, so **the default is derandomized
everywhere**, on a laptop as in CI. The profiles are in `tests/conftest.py`, chosen with
`HYPOTHESIS_PROFILE`:

| Profile | Examples | Seeds | Use |
|---|---|---|---|
| `fixed` (default) | 20 | fixed | every run, locally and in CI |
| `ci` | 20 | fixed | the same as `fixed`; replaces Hypothesis's own `ci` profile, which runs 100 |
| `explore` | 300 | random, remembered in `.hypothesis/` | hunting for new failures |

```bash
uv run pytest tests/properties --hypothesis-show-statistics
HYPOTHESIS_PROFILE=explore uv run pytest tests/properties --no-cov
```

`--hypothesis-show-statistics` prints, for each property, how many examples compiled, how
many failed for lack of room, and how many balloons and captions they held. A generator
whose examples mostly fail, or mostly hold no lettering, tests far less than its example
count suggests, so check those numbers after changing a strategy.

## When a property fails

Hypothesis shrinks the failure to the smallest document it can and prints it, along with
a `@reproduce_failure` line. Under `fixed` the same example comes back on every run, so
re-running the test is enough to replay it.

A failure found under `explore` is different: its seed was random. Pin the document it
printed as an `@example(...)` on the property, so the fixed run covers it from then on,
and then fix the bug in its own pull request with its own failing test.

## Adding a strategy

Strategies live in `tests/strategies.py` and return a `Drawn`, which keeps the authored
document as a dict. Tests derive their expectations from what was authored, such as the
margin, never from what the compiler made of it.

- **Draw the vocabulary from the code.** Enums, puppet poses and expressions, places and
  font coverage are all read from the package, so a new shot type is generated the day it
  lands. Never copy a list of values into a strategy.
- **Build valid documents by construction** rather than drawing and filtering. Pydantic v2
  has no Hypothesis plugin, and the model validators would reject most of what
  `st.builds(PanelIR)` drew.
- **Keep the failure rate low.** A panel that is valid but has no room for its lettering
  tests only the failure path. `panels()` holds the tightest shots to one line or none for
  that reason.

## How sensitive the properties are

A property that cannot fail is worth nothing, so each was checked against a deliberate
break in the code it guards. Each break below made a property fail, and the failure
replayed on the next run:

- the solver's reading-order rule disabled, which a caption placed before a balloon
  caught;
- the glyph scale written to two places again, the bug fixed in [#99](https://github.com/creatoan/scenet/issues/99), which the SVG check
  caught at the first panel with lettering.

## What the properties found

Each was fixed in its own pull request, with a failing test first, before the property
that trips on it landed:

| Found | Fixed in |
|---|---|
| A control character in a panel wrote an SVG no XML parser accepts | [#101](https://github.com/creatoan/scenet/issues/101) |
| A document nested a few hundred levels deep ended in `RecursionError` | [#103](https://github.com/creatoan/scenet/issues/103) |
| An inset in a narrow panel was drawn outside it | [#104](https://github.com/creatoan/scenet/issues/104) |
| `a left_of a` was filed under `invalid-field`, not `reflexive-relation` | [#105](https://github.com/creatoan/scenet/issues/105) |
| A misspelled required key was reported twice | [#106](https://github.com/creatoan/scenet/issues/106) |
| A broken `over:` was located at the whole `panels:` block | [#107](https://github.com/creatoan/scenet/issues/107) |
| A syntax error at the end of a file pointed past its last line; a block value at its first field | [#108](https://github.com/creatoan/scenet/issues/108) |
| An unknown speaker was located one step short of its `by:` | [#109](https://github.com/creatoan/scenet/issues/109) |

## Fuzzing

The properties check what a good document compiles to. Fuzzing checks what any input at all
does: for any bytes, every entry point answers with findings or a `ScenetError`, within a
time and a memory budget, and never prints a traceback. That one rule is the oracle,
`check(entry, data)` in `tests/fuzzing.py`, and it has seven entry points, each an input read
the way Scenet reads it: `panel` (a panel or a scene), `script`, `puppet`, `contract` (an
artwork contract), `core` (a Panel Core read back), `picture` (a PNG or JPEG, drawn into the
SVG and the PDF) and `font` (a face, drawn in outlines and as live text in print). The files a
document names are sent in a mapping, as the MCP server is sent them, so nothing reads past
the input.

An answer in time can still be wrong, so the oracle also holds what was said and drawn to
four rules. It checks them outside the budget:

| Rule | What fails it |
|---|---|
| A finding is inside its document | A region that starts on a line or a column the file does not have, or ends past just after its final line end. Lines are counted as that file is read: JSON ends one at a CR or an LF, YAML at NEL, LS and PS too, a script after its line ends are made `\n` |
| A message is bounded | One over `MESSAGE`, sixteen times the echo limit of `safe_yaml`. A message repeats a few pieces of the document, each cut by `safe_yaml.echo`, and lists no more names than `safe_yaml.echo_few` does |
| One finding, one fingerprint | Two findings of one check, compile or error with the same fingerprint: code scanning shows them as one alert |
| A picture is the picture | A PNG whose image in the PDF, read back as PDF reads it (`tests/print_pixels.py`), differs from what Pillow decodes, in a pixel or in the mask, or whose colour table or `/Mask` PDF cannot hold |

A JPEG goes into a PDF as its own bytes, so there is nothing to compare. A PNG has no
reference when the specification gives its pixels no one meaning -- a chunk out of place, of
the wrong length or repeated, a palette index past the palette -- when Pillow cannot read it,
or when it is past 24 MiB of samples; print's dictionary is still held to what PDF allows.
Where the specification and Pillow disagree on a picture it does allow:

| Picture | Pillow | The check |
|---|---|---|
| 2 or 4-bit grey with a `tRNS` key | Compares the key, as written, with samples it widened to 8 bits | Applies the key to Pillow's samples, widened alike |
| 16-bit grey with a `tRNS` key | Loses the key in its conversion | Applies it to Pillow's 16-bit samples |
| 16 bits a channel, in colour or with alpha | Keeps the high byte of each sample | Compares the high bytes |
| 16-bit RGB with a `tRNS` key | Keeps too little of a sample to compare with the key | Compares the colour and not the mask |

Two engines feed it:

| Engine | Where | When | What it does |
|---|---|---|---|
| Hypothesis | `fuzz/test_fuzz.py` | Every pull request, the `Fuzz (short)` job, in under five minutes | Real inputs bent byte by byte, documents `tests/strategies.py` draws and then bends, whole PNGs of every shape, any text, any bytes |
| Atheris | `fuzz/atheris_fuzz.py` | Wednesdays, `fuzz-weekly.yml`, 45 minutes | Coverage-guided: mutates towards branches nothing has reached yet, from a corpus kept between runs as a cache |

`fuzz/` is outside `tests/` on purpose: the ordinary suite and every mutation leg would
otherwise pay for it. What either engine ever found is kept in `tests/fuzz_regressions/`,
one folder per entry point, with the inputs of the bugs the four rules were written for, and `tests/test_fuzz_regressions.py` replays every file there in
the ordinary suite, with every seed.

Atheris ships wheels for Linux on x86-64 only, so the `fuzz` dependency group is empty
anywhere else. OpenSSF Scorecard's Fuzzing check recognises it, and recognises neither
Hypothesis nor HypoFuzz.

### Reproducing a crash

A failed pull-request run prints the input as a `@reproduce_failure` blob, and the failing
example; run the one test again with it to see the traceback:

```bash
uv run pytest fuzz/test_fuzz.py --no-cov -k test_any_bytes
```

A failed weekly run uploads `fuzz-crashes`: each `crash-<sha1>`, and beside it the same input
minimised, `crash-<sha1>.min`. The first byte picks the entry point, in the sorted order of
`ENTRY_POINTS`; the rest is the input. On Linux, after `uv sync --group fuzz`, run it alone:

```bash
uv run python fuzz/atheris_fuzz.py crash-0123abcd.min
```

On any system, feed the oracle the input without its first byte, and read the traceback the
`OracleError` carries:

```python
from pathlib import Path

from tests.fuzzing import ENTRY_POINTS

entries = sorted(ENTRY_POINTS)
found = Path("tests/fuzz_regressions/font/kerned-or-drawn-after-opening-font-1.ttf").read_bytes()
data = bytes([entries.index("font")]) + found  # as a crash file holds it
entry, body = entries[data[0] % len(entries)], data[1:]
assert entry == "font" and body == found
```

Then keep it: write the input, without its first byte, to
`tests/fuzz_regressions/<entry point>/<what it did>`, which fails the ordinary suite until the
fix lands, and open an issue for it. Fix it in the pull request that keeps the file.

### What fuzzing found

| Found | Fixed in |
|---|---|
| A font that opened, then failed inside fontTools when its kerning or a glyph was first read: an internal error half way through a compile, or a render | [#378](https://github.com/creatoan/scenet/issues/378): an author's face is probed when it is read, and what the probe does not reach is refused as `MalformedAssetError` |
| A font whose glyphs were sound and whose layout tables were not failed inside fontTools' subsetter when print embedded it as live text, though print reads no layout table | [#378](https://github.com/creatoan/scenet/issues/378): the tables print never reads are let go before subsetting, and a face print cannot embed is a one-line refusal |
| An 83-word caption took a minute to letter: every run of words was tried as the measure, and each try wrapped the text afresh, measuring every line glyph by glyph | [#547](https://github.com/creatoan/scenet/issues/547): only the measures at which the wrapping changes are tried, and a run's width is carried on a word at a time, as `sum` would add it |
| A PNG whose `tRNS` chunk was an odd size, a PNG whose header chunk was under 13 bytes and a JPEG whose frame was cut short each failed print inside `struct` or an index, and a wrong even `tRNS` size was taken silently | [#615](https://github.com/creatoan/scenet/issues/615): each is refused as a `RenderError`, and `tests/test_pdf_images_matrix.py` tries every colour type, depth, chunk variant, truncation and altered length field |
| Before the four rules, none of these failed the oracle: an interlaced grey PNG whose key masked nothing and a palette that made a broken colour table ([#624](https://github.com/creatoan/scenet/issues/624)); a JSON error placed past the last line, a tag repeated whole, and two findings with one fingerprint ([#366](https://github.com/creatoan/scenet/issues/366), [#368](https://github.com/creatoan/scenet/issues/368)) | Each input is kept, and fails the ordinary suite with its fix undone |

## Mutation testing

Coverage shows which lines ran, not whether any assertion would notice them changing.
[mutmut](https://github.com/boxed/mutmut) does notice: it makes one small edit at a time to
the solver, the emitters, the front ends, the Core, the IR and the diagnostics -- `<` becomes
`<=`, a constant is nudged, an argument dropped -- and reports every edit the suite still
passes. Each survivor is a behaviour nothing checks.

It runs weekly, and on demand, in `.github/workflows/mutation.yml`, split into **legs**: one
job each, listed in `scripts/mutation.py`, each sized to finish from nothing well inside the
job's time limit. One job mutating everything stopped finishing -- three weekly runs were
cancelled at 120 minutes ([#345](https://github.com/creatoan/scenet/issues/345)). Each leg runs
from nothing, every time: mutmut can resume from a kept `mutants/`, but it re-tests only the
functions whose code changed, so a survivor a new test now kills would stay one, and triage
would be done against a list that is no longer true. A file under a mutated directory belongs to
exactly one leg, or is split between several, and `tests/test_mutation_legs.py` fails on a new one
until it is given one.

**A file split between legs.** A leg's path may end in `::first..after`: the functions and classes
written at the module's level from the one named `first` up to, but not including, the one named
`after`, an empty name standing for the start or the end of the file. The job's `narrow` step marks
every other one `# pragma: no mutate block` in its own checkout, which is thrown away with the job,
so mutmut makes no mutant there and numbers the rest as it does in the whole file. The same test
holds the parts of a file to follow one another from its start to its end, and counts mutmut's
own mutants: together the legs try what the whole file holds, each once, a new function included.
A definition renamed or moved past a boundary fails the job or that test, rather than go untried.

Each leg's job summary gives its score and lists its survivors. Its `mutmut-results-<leg>`
artifact holds the same list, and `survivors.diff`: every survivor's change, as `mutmut show`
prints it, which is what triage starts from. **A leg fails** when its score falls below its
threshold, in the table below, or when it stopped with mutants it never tried: those count as
survivors, and the list would not be the whole list. A run by hand is a `workflow_dispatch`
on whichever branch holds the tests to try: `legs` runs the named legs, with their
thresholds; `path` mutates one file or glob instead, with none.

Pull requests do not run mutants: a run takes far longer than a review should wait. They run
the check **Mutation clean run** (`ci.yml`): mutmut up to its forced-fail test, every leg's
files mutated together, in four shards of the test files, each a job of its own, then a
second worker (below). Whole, it
ran 22 minutes: it is the suite three times over, and the stats pass three times slower with
every function behind a trampoline. A shard leaves out the coverage pass, which only decides
which lines get mutants. The weekly run broke four times in that step and nowhere else
([#139](https://github.com/creatoan/scenet/issues/139),
[#152](https://github.com/creatoan/scenet/issues/152),
[#193](https://github.com/creatoan/scenet/issues/193), [#345](https://github.com/creatoan/scenet/issues/345)), so it is a required check. What
breaks it:

- **A test that reads a mutated file's text**, to compare it with what a generator writes or
  to scan it: mutmut has rewritten it. Mark it `@reads_the_source`, from
  `tests/under_mutmut.py`, which skips it under mutmut. It holds the text, not the behaviour,
  so no mutant could be killed by it.
- **A file the tests read that `mutants/` does not hold.** `also_copy` in `pyproject.toml`
  is everything git tracks at the top of the repository, and a test holds it to that.
- **A child process of the stats run.** It inherits `MUTANT_UNDER_TEST=stats` and, importing
  a mutated module, looks for mutmut's configuration in its own working directory. The tests'
  `conftest.py` drops the variable in the stats run, which mutmut does not need.

**A test that fails in a worker and nowhere else.** mutmut forks a worker for each mutant,
and once it has forked the first it starts a thread to time them, so every later worker is
forked with that thread, ended. A test that fails there counts every mutant that reaches it as
killed, whatever the mutant does. One did, from
[#545](https://github.com/creatoan/scenet/issues/545) on: it counted every ended thread the
process held, mutmut's among them, and each score of a leg that reaches it was too high by
the mutants only it "killed".

So the clean run ends with that second worker: after the forced-fail test, mutmut's own runner
forks one worker that runs a single test, which starts the thread, then another, with no
mutant, that runs every test that looks at the whole process. Running all of them again would
pass the job's time limit. A test file is one of them when it calls something
`LOOKS_AT_THE_PROCESS` in `scripts/mutation.py` matches -- the collector's objects, the
threads, `tracemalloc`, the process's own files and resources -- under whatever name an import
gave it, or imports a module of the tests that does, another test file among them. So a new
test needs no listing; a new way of looking needs its pattern there. Its fixtures must not
live in a `conftest.py`, which no test imports. The job also fails when such a file is among
its tests and `mutmut` recorded no test under its name, rather than run nothing.

What it does not see:

- a test that fails only in a third worker or later, after the parent has gathered more;
- a test that fails only beside a given mutant, or only among the few tests a mutant selects,
  because an earlier one of them left something behind;
- a test that looks at the process in a way the pattern does not match, such as
  `threading._dangling`, `gc.get_freeze_count()` or `resource.getrlimit(resource.RLIMIT_CPU)`,
  which mutmut sets in each worker;
- a test that fails because of where its output goes: this worker keeps its standard output
  and error, to say what failed, where a mutant's writes them to `/dev/null`;
- the environment, which mutmut does not change between one worker and the next.

A mutant no test can kill, recorded as killed, is the sign of one. Run the suite on it by hand
before believing the score.

**How the shards are split.** By what each test file costs there, so that none comes near the
job's time limit while the others finish early. A file that reads the whole package, such as
`tests/test_api_reference.py` or `tests/test_security_model.py`, takes about three minutes in
the mutants tree and about one outside CI, whatever its size, so
`SECONDS_OF_SLOW_TESTS` in `scripts/mutation.py` holds the ten costliest and every other file
counts by its size. A new or renamed file needs nothing; a test fails when an entry's file is
gone.

The numbers come from the job's own step times. A shard takes a fixed part plus its files'
costs, and runs with different files in a shard tell those costs apart: the last fit
(2026-12-24) solved that by least squares over 236 shards of 59 runs, each cost held towards
2.3 times what one local run had timed for the file, setup and teardown included. On runs
left out of the fit it was wrong by 80 seconds on average, most of which is one runner being
slower than another. Fit them again when one shard is regularly much slower than the others.

**Why mutmut.** Our imports are slow -- numpy, shapely, kiwisolver, fontTools -- and the suite
takes about 40 seconds. mutmut forks each mutant from a process that has already imported
everything, runs only the tests that reach the mutated function, and resumes where it left
off, re-testing only functions whose code changed. A tool that ran the whole suite once per
mutant would take days.

**Running it.** It is in its own dependency group, so a plain `uv sync` does not install it.
Install every group: its clean run is the whole suite, and `tests/test_site.py` needs `docs`:

```bash
uv sync --all-groups
ulimit -v 3145728
uv run mutmut run --max-children 4
uv run mutmut results
uv run mutmut show <mutant>
```

The `ulimit` caps each process at 3 GiB. A few mutants allocate without bound -- `/` turned
into `*` in the rain or snow density asks for millions of streaks -- and, uncapped, one of
them can fill a 16 GB machine before mutmut's timeout fires. Capped, it ends in a
`MemoryError` and counts as killed. A test process needs under 1 GB, but mutmut's clean run
is the whole suite in one process, which at 2 GiB ended in a `MemoryError` in whichever test
came last.

The cap is on **address space**, not on memory: what a process has reserved, touched or not.
So a `MemoryError` in the clean run, or in a pull request's *Mutation clean run* check, is not
by itself a leak. Before raising the cap, read the traceback's last frame. The `MemoryError`s
of [#524](https://github.com/creatoan/scenet/issues/524), [#526](https://github.com/creatoan/scenet/issues/526) and [#529](https://github.com/creatoan/scenet/issues/529) all came from one `file.read(limit + 1)`, which reserves the whole bound
before reading a byte: 128 MiB for every picture and 64 MiB for every font, whatever their size.
Whichever test happened to read one when the process was near 2 GiB failed, so the failure moved
from test to test and from shard to shard. A leak grows instead: check the process's resident
size (`ru_maxrss` from `resource.getrusage`, or `VmRSS` in `/proc/self/status`) and
`threading.active_count()` before and after the tests around the failure. Each thread reserves
its stack and, under glibc, up to 64 MiB of malloc arena, so threads that are never joined use
up the cap long before they use the memory. `tracemalloc`'s peak shows what one call allocates:
`tests/test_paths_contract.py` holds a small file's read to well under its bound with it.

`[tool.mutmut]` in `pyproject.toml` limits it to `solve/`, `emit/`, `frontends/`, `core.py`,
`core_geometry.py`, `ir.py`, `identifiers.py`, `namespace.py`, `diagnostics.py`, `compose.py`,
`limits.py`, `safe_json.py`, `schema.py`, `safe_yaml.py`, `images.py`, `paths.py`, `lettering.py` and
`assets/contract.py` and `assets/artwork.py`, mutates only lines the tests cover, and runs mutants without the
coverage floor, doctests or the documentation examples. To run one leg locally, narrow it
first, as its job does, and restore `pyproject.toml`, and the source in which it marked
definitions, after (`narrow` refuses a file that still carries those marks):

```bash
uv run python scripts/mutation.py matrix          # every leg, its paths and threshold
uv run python scripts/mutation.py narrow src/scenet/core.py
uv run python scripts/mutation.py clean-run --shard 1/4   # one of the pull request's checks
```

**On Windows**, mutmut needs `fork()`, so run it under WSL with a Linux distribution:

```bash
wsl --install -d Ubuntu
```

then, inside WSL, clone the repository and run the commands above. A checkout on the Windows
side, under `/mnt/c/`, works but is several times slower.

**Known blind spot.** mutmut 3 does not mutate a decorated function, other than a plain
`@classmethod` or `@staticmethod`. A pydantic validator is decorated, so each of the sixteen in
`ir.py` and `core.py` holds only its name, docstring and a call: the check itself is a plain
function after its class -- `_reference_faults`, `_check_room` -- which is mutated as
usual. The three validators of a panel's checks across its fields also ask whether those
checks were left for later (`CROSS_FIELD_LATER`): that line is not mutated, so
`tests/test_cross_field.py` and `tests/test_one_run.py` hold it both ways. What is left
is properties and cached loaders, none of them ever mutated. Lines are of code, the
docstring left out:

| Function | Decorator | Lines |
|---|---|---|
| `compose.py::_keys` | `@functools.cache` | 6 |
| `core.py::Box.right` | `@property` | 1 |
| `core.py::Box.bottom` | `@property` | 1 |
| `core.py::CoreActor.bounds` | `@property` | 3 |
| `core.py::Tail.is_curved` | `@property` | 1 |
| `core.py::PanelCore.bounds` | `@property` | 1 |
| `diagnostics.py::Diagnostic.level` | `@property` | 1 |
| `emit/conditioning.py::Region.sky` | `@property` | 1 |
| `emit/marks.py::Polygon.tag` | `@property` | 1 |
| `emit/marks.py::Mark.is_veil` | `@property` | 1 |
| `emit/pdf.py::_GraphicsState.name` | `@property` | 3 |
| `emit/pdf_fonts.py::refusal` | `@functools.lru_cache` | 16 |
| `emit/pdf_fonts.py::_pdf_font` | `@functools.lru_cache` | 18 |
| `emit/turbulence.py::lattice` | `@functools.lru_cache` | 30 |
| `emit/turbulence.py::_alpha` | `@functools.lru_cache` | 20 |
| `frontends/script_front.py::ScriptDocument.direction` | `@property` | 1 |
| `frontends/positions.py::_composed` | `@functools.lru_cache` | 4 |
| `identifiers.py::_compiled` | `@functools.cache` | 3 |
| `identifiers.py::Grammar.pattern` | `@property` | 1 |
| `ir.py::PlacementZone.fractions` | `@property` | 4 |
| `ir.py::CaptionKind.is_italic` | `@property` | 1 |
| `ir.py::CaptionKind.is_quoted` | `@property` | 1 |
| `ir.py::Spans.fractions` | `@property` | 6 |
| `ir.py::Horizon.fraction` | `@property` | 1 |
| `ir.py::PanelSpec.width` | `@property` | 1 |
| `ir.py::PanelSpec.height` | `@property` | 1 |
| `ir.py::SettingSpec.is_bare` | `@property` | 1 |
| `ir.py::CastMember.is_figure` | `@property` | 1 |
| `ir.py::PanelIR.drawn_by_its_picture` | `@property` | 1 |
| `ir.py::PageFormat.width` | `@property` | 1 |
| `ir.py::PageFormat.height` | `@property` | 1 |
| `ir.py::Tier.placed` | `@property` | 12 |
| `ir.py::DocumentIR.direction` | `@property` | 1 |
| `solve/backdrop.py::_Plot.width` | `@property` | 1 |
| `solve/balloons.py::TailRoute.is_curved` | `@property` | 1 |
| `solve/camera.py::CameraSolution.was_pulled_back` | `@property` | 1 |
| `solve/camera.py::CameraSolution.head_top_y` | `@property` | 1 |
| `solve/figures.py::PlacedFigure.speaker` | `@property` | 1 |
| `solve/speakers.py::Speaker.outline` | `@property` | 9 |
| `solve/staging.py::Placement.origin` | `@property` | 1 |
| `solve/staging.py::_Extent.centre_offset` | `@property` | 1 |
| `solve/text.py::Styled.runs` | `@property` | 7 |
| `solve/text.py::TextBlock.aspect` | `@property` | 1 |
| `solve/text.py::TextBlock.raggedness` | `@property` | 3 |
| `solve/text.py::FontMetrics.extent` | `@property` | 2 |
| `solve/text.py::FontMetrics.data` | `@property` | 1 |
| `solve/text.py::FontMetrics.units_per_em` | `@property` | 1 |
| `solve/text.py::load_metrics` | `@functools.lru_cache` | 1 |

The undecorated methods of the same classes are mutated as usual. The ones that matter most
are the cached loaders -- `lattice` and `_alpha`, the turbulence a PDF's paper is printed from,
and `_pdf_font` and `refusal`, the faces a PDF embeds -- and `Tier.placed`, which reads a
page's panels in order. Lifting a cached loader's body out would not reach it: a mutant runs
in a process whose cache the unmutated code already filled (see the lessons below). Until
mutmut reaches them, the tests named in those lessons, the golden outputs and the
gallery are what guard them.

### Scores and thresholds

| Leg | Files | Mutants | Survivors | Score | Threshold | Run |
|---|---|---|---|---|---|---|
| `solve/balloons 1` | `solve/balloons.py`, up to `_half_base` | 481 | 8 | 98.3% | 97% | [`52839534677`](https://github.com/creatoan/scenet/actions/runs/52839534677) |
| `solve/balloons 2` | `solve/balloons.py`, from `_half_base` up to `route_tail` | 539 | 6 | 98.9% | 98% | [`52839534677`](https://github.com/creatoan/scenet/actions/runs/52839534677) |
| `solve/balloons 3` | `solve/balloons.py`, from `route_tail` up to `_Laid` | 500 | 11 | 97.8% | 97% | [`52839534677`](https://github.com/creatoan/scenet/actions/runs/52839534677) |
| `solve/balloons 4` | `solve/balloons.py`, from `_Laid` up to `_Look` | 430 | 6 | 98.6% | 98% | [`52839534677`](https://github.com/creatoan/scenet/actions/runs/52839534677) |
| `solve/balloons 5` | `solve/balloons.py`, from `_Look` up to `_gap_between` | 394 | 6 | 98.5% | 97% | [`52839534677`](https://github.com/creatoan/scenet/actions/runs/52839534677) |
| `solve/balloons 6` | `solve/balloons.py`, from `_gap_between` | 591 | 8 | 98.6% | 98% | [`52839534677`](https://github.com/creatoan/scenet/actions/runs/52839534677) |
| `solve/backdrop` | `solve/backdrop.py` | 1,060 | 8 | 99.2% | 99% | [`49476265604`](https://github.com/creatoan/scenet/actions/runs/49476265604) |
| `solve/text 1` | `solve/text.py`, up to `FontMetrics` | 1,325 | 29 | 97.8% | 97% | [`52839534677`](https://github.com/creatoan/scenet/actions/runs/52839534677) |
| `solve/text 2` | `solve/text.py`, from `FontMetrics` up to `_summed` | 639 | 29 | 95.5% | 94% | [`52839534677`](https://github.com/creatoan/scenet/actions/runs/52839534677) |
| `solve/text 3` | `solve/text.py`, from `_summed` up to `layout_text` | 254 | 9 | 96.5% | 95% | [`52839534677`](https://github.com/creatoan/scenet/actions/runs/52839534677) |
| `solve/text 4` | `solve/text.py`, from `layout_text` | 209 | 5 | 97.6% | 97% | [`52839534677`](https://github.com/creatoan/scenet/actions/runs/52839534677) |
| `solve/staging` | `solve/__init__.py`, `solve/camera.py`, `solve/choice.py`, `solve/figures.py`, `solve/speakers.py`, `solve/staging.py` | 448 | 11 | 97.5% | 97% | [`44108642164`](https://github.com/creatoan/scenet/actions/runs/44108642164) |
| `solve/page` | `solve/describe.py`, `solve/lines.py`, `solve/page.py`, `solve/sfx.py` | 1,414 | 46 | 96.7% | 96% | [`43410981157`](https://github.com/creatoan/scenet/actions/runs/43410981157) |
| `emit/pdf` | `emit/pdf.py` | 1,388 | 32 | 97.7% | 97% | [`43410981157`](https://github.com/creatoan/scenet/actions/runs/43410981157) |
| `emit/pdf parts` | `emit/pdf_fonts.py`, `emit/pdf_images.py` | 1,243 | 37 | 97.0% | 95% | [`50622571920`](https://github.com/creatoan/scenet/actions/runs/50622571920) |
| `emit/svg` | `emit/faces.py`, `emit/marks.py`, `emit/svg.py` | 1,370 | 16 | 98.8% | 98% | [`43410981157`](https://github.com/creatoan/scenet/actions/runs/43410981157) |
| `emit/drawing` | `emit/debug_svg.py`, `emit/geometry.py`, `emit/metadata.py`, `emit/page.py`, `emit/strip.py` | 1,093 | 12 | 98.9% | 98% | [`43410981157`](https://github.com/creatoan/scenet/actions/runs/43410981157) |
| `emit/other` | `emit/__init__.py`, `emit/boxes.py`, `emit/cmyk.py`, `emit/conditioning.py`, `emit/depth.py`, `emit/export.py`, `emit/mask.py`, `emit/pose.py`, `emit/preview.py`, `emit/semantics.py`, `emit/turbulence.py` | 1,006 | 43 | 95.7% | 95% | [`43410981157`](https://github.com/creatoan/scenet/actions/runs/43410981157) |
| `frontends/script` | `frontends/script_front.py` | 2,568 | 63 | 97.5% | 97% | [`49129804051`](https://github.com/creatoan/scenet/actions/runs/49129804051) |
| `frontends/common` | `frontends/__init__.py`, `frontends/common.py`, `frontends/registry.py` | 1,231 | 7 | 99.4% | 99% | [`50900474308`](https://github.com/creatoan/scenet/actions/runs/50900474308) |
| `frontends/yaml` | `frontends/positions.py`, `frontends/yaml_front.py` | 736 | 0 | 100.0% | 99% | [`50900474308`](https://github.com/creatoan/scenet/actions/runs/50900474308) |
| `core` | `core.py`, `core_geometry.py` | 911 | 31 | 96.6% | 96% | [`47449621112`](https://github.com/creatoan/scenet/actions/runs/47449621112) |
| `ir` | `ir.py` | 812 | 16 | 98.0% | 98% | [`45425131503`](https://github.com/creatoan/scenet/actions/runs/45425131503) |
| `identifiers` | `identifiers.py` | 46 | 0 | 100.0% | 100% | [`44802722199`](https://github.com/creatoan/scenet/actions/runs/44802722199) |
| `namespace` | `namespace.py` | 96 | 0 | 100.0% | 100% | [`44802728686`](https://github.com/creatoan/scenet/actions/runs/44802728686) |
| `diagnostics` | `diagnostics.py` | 3,260 | 86 | 97.4% | 96% | [`52771027231`](https://github.com/creatoan/scenet/actions/runs/52771027231) |
| `compose` | `compose.py` | 682 | 8 | 98.8% | 98% | [`50905478683`](https://github.com/creatoan/scenet/actions/runs/50905478683) |
| `limits` | `limits.py` | 139 | 0 | 100.0% | 100% | [`45907199603`](https://github.com/creatoan/scenet/actions/runs/45907199603) |
| `safe_json` | `safe_json.py` | 482 | 8 | 98.3% | 98% | [`51483806587`](https://github.com/creatoan/scenet/actions/runs/51483806587) |
| `schema` | `schema.py` | 2,002 | 193 | 90.4% | 90% | [`46090729513`](https://github.com/creatoan/scenet/actions/runs/46090729513) |
| `safe_yaml` | `safe_yaml.py` | 1,579 | 88 | 94.4% | 89% | [`50900474308`](https://github.com/creatoan/scenet/actions/runs/50900474308) |
| `images` | `images.py` | 307 | 49 | 84.0% | 84% | [`46086795695`](https://github.com/creatoan/scenet/actions/runs/46086795695) |
| `paths` | `lettering.py`, `paths.py` | 1,041 | 7 | 99.3% | 99% | [`50922530633`](https://github.com/creatoan/scenet/actions/runs/50922530633) |
| `assets/contract` | `assets/artwork.py`, `assets/contract.py` | 326 | 37 | 88.7% | 88% | [`46086795695`](https://github.com/creatoan/scenet/actions/runs/46086795695) |

A leg's score is the share of its mutants the tests kill, a timeout counted as a kill; its
threshold is that score in whole percent, rounded down, and the weekly run fails the leg below
it. Survivors are numbered from the run named, and the numbers shift when the function they
are in changes. The first run of the legs, [`43410981157`](https://github.com/creatoan/scenet/actions/runs/43410981157),
measured them from nothing, each in its own job:

- **`solve/` and `emit/`**, triaged before: their survivors are the accepted lists below, and
  those the code has gained since, in modules that had not run on their own --
  `emit/preview.py`, `solve/speakers.py` and `solve/figures.py` among them. Those are triaged
  in [#472](https://github.com/creatoan/scenet/issues/472).
- **`frontends/`, `core.py`, `ir.py` and `diagnostics.py`**, mutated for the first time: each
  is triaged below, and its threshold raised with what is killed.

`frontends/` was one leg, and ran out of time with 26 of its 859 mutants untried: a mutant of a
function every document goes through runs most of the suite before a test fails, and all of it
when none does. It is two legs now, measured on their own by
[`43429063598`](https://github.com/creatoan/scenet/actions/runs/43429063598).

`solve/text` held `solve/text.py` with the staging modules, and the scheduled run of
16 November ran it out of time with 54 of its 1,287 mutants untried
([#485](https://github.com/creatoan/scenet/issues/485)); `emit/drawing` took twice as long as
before. Two tests of the gallery's goldens had grown dear: comparing the outputs read every
document's findings and readings again, which their own tests already hold, and a mutant of
any function in `solve/` or `emit/` runs both. They compare the outputs only now, and
`solve/text.py`, which held three fifths of the leg's cost, is a leg of its own. Both legs were
measured on their own by
[`44108642164`](https://github.com/creatoan/scenet/actions/runs/44108642164), in which no leg
took more than 90 minutes.

The default lettering's new face and the bounds on fonts then made both files outgrow a leg each:
run [`52735880973`](https://github.com/creatoan/scenet/actions/runs/52735880973) cut `solve/text`
and `solve/balloons` at 240 minutes, with 2,065 of 2,389 and 1,235 of 2,932 mutants tried
([#579](https://github.com/creatoan/scenet/issues/579)). Setting up took up to 45 minutes of
each, and a mutant of a function most of the suite reaches took a minute or more. So
`balloons.py` is split into six legs and `text.py` into four, at the definitions that divide
what that run measured about evenly.

Run [`52839534677`](https://github.com/creatoan/scenet/actions/runs/52839534677) measured the
ten, with the tests of [#458](https://github.com/creatoan/scenet/issues/458): none took more than
151 minutes. Each new leg's threshold is its score rounded down, and one point less where the score
is under half a point above that, so that a few new lines do not turn a Monday red; none is under
the 97% and 89% of the two legs they replace.

### Baseline

The first full run with the golden outputs, made locally on four cores in about 57 minutes,
produced 4,094 mutants: **3,761 killed (91.9%)** and 333 survivors. The three that ran out of
memory, described above, are among the killed. By module:

| Module | Survivors | Triage |
|---|---|---|
| `solve/balloons.py` | 123 | done: 16 accepted, below |
| `solve/text.py` | 50 | done: 14 accepted, below |
| `solve/page.py` | 49 | done: 23 accepted, below |
| `solve/backdrop.py` | 32 | done: 7 accepted, below |
| `solve/staging.py` | 22 | done: 9 accepted, below |
| `emit/page.py` | 18 | done: none accepted |
| `emit/svg.py` | 16 | done: 8 accepted, below |
| `emit/debug_svg.py` | 9 | done: none accepted |
| `solve/camera.py` | 7 | done: 1 accepted, below |
| `emit/strip.py` | 7 | done: 6 accepted, below |

Before the golden outputs, the same run left 845 survivors (79.4% killed), 188 of them in
`emit/svg.py`: comparing every emitted byte took most of the emitters' share.

### Triage

Every survivor ends in one of two states:

- **Killed**, by a new assertion in the relevant `tests/test_*.py`.
- **Accepted**, recorded below with a reason: an equivalent mutant that cannot change any
  output, or one whose effect is below what the format can show. `# pragma: no mutate` is
  used only where nothing else works, with a comment saying why.

A triaged module's survivors in the weekly summary should be exactly its accepted list
below. Anything else is new, and is triaged the same way.

### Accepted survivors

**`solve/balloons.py`** -- triaged: of the 123 survivors, 107 are killed by tests in
`tests/test_balloons.py`; of the 16 left, 11 no longer survive under mutmut 3.10 (see the note
below the second table) and these 5 are accepted. Mutant numbers are mutmut's, from
`uv run mutmut show <name>`, and shift when the function they are in changes.

| Mutant | Change | Why it cannot change an output |
|---|---|---|
| `_score_caption` 59 | `default=0.0` to `default=1.0` | The default applies only when the panel has no actors, and then the loop the reach is for runs zero times. |
| `letter_tone` 5 | `>=` to `>` | Differs only when ink and paper contrast exactly equally with the fill. Contrast is measured on neutral greys, so there are 256 fills to try, and none ties. |
| `_curve_hits` 6 | sampling starts at step 0 | Step 0 adds a zero-length segment at the start; the next segment begins there anyway. |
| `_curve_hits` 2, 8 | sample count 16 to 17, or the first sample skipped | Sampling resolution, below what the format can show: the chord between samples is within a fraction of a unit of the curve, and faces and boxes are tens of units across. |

Off-panel speech and small type ([#75](https://github.com/creatoan/scenet/issues/75)) added 27 survivors. 16 are killed by `TestOffPanel`
and `TestTheNearerSide` in `tests/test_balloons.py` and by `tests/test_off_panel.py`, and
these 11 are accepted, numbered as in run `49476265604`:

| Mutant | Change | Why it cannot change an output |
|---|---|---|
| `_place_off_panel` 100 | `speaker_face=None` dropped | `None` is the parameter's default. |
| `_edge_point` 29, 34 | the line out doubled to tripled | Any end past the rectangle crosses the outline at the same point. |
| `_edge_point` 31 | `or centre.y` to `and centre.y` | For left and right the line's height is the centre's either way. For top and bottom the line collapses to a point, crosses nothing, and falls back to the rectangle's edge -- which is where it would have crossed, because a slant leans only the gutters: a panel's top and bottom stay level. |
| `_edge_point` 47, 53, 54, 57, 60, 64, 66 | the handling of several crossings, or none | The line runs from the balloon, inside the outline, to beyond it, and a panel's outline is convex, so it crosses exactly once: a single point, which has `coords` and no `geoms`. |

Thirteen more are accepted. Under mutmut 3.10 they stopped appearing among the survivors
([#472](https://github.com/creatoan/scenet/issues/472)) although `_stop_at_face` 35 and
`_segment_hits_box` 2, applied by hand, passed the whole suite: mutmut recorded them as killed for
a cause not found. Run [`51794744677`](https://github.com/creatoan/scenet/actions/runs/51794744677)
reports all thirteen as survivors again, the five of `_stop_at_face` and the one of
`_segment_hits_box` among them, which makes 29 survivors of 1,351, 97.85%.

| Mutant | Change | Why it cannot change an output |
|---|---|---|
| `_stop_at_face` 35 | `discriminant < 0` to `<= 0` | The mouth is strictly inside the face, so the line through it always crosses the outline twice: the discriminant is never zero. |
| `_stop_at_face` 46, 47 | the second root mutated | The tail starts outside the face -- a balloon may not overlap one -- so the first crossing is always the smaller root, in (0, 1). The second is never chosen. |
| `_stop_at_face` 52 | `t <= 1.0` to `t < 1.0` | `t == 1` would put the mouth on the outline, and the function has already returned unless the mouth is strictly inside. |
| `_stop_at_face` 53 | `t <= 1.0` to `t <= 2.0` | Only a tail that starts inside the face has its first crossing past 1, and none does, for the reason above. |
| `route_tail` 41, 44, 45 | `length` miscomputed, but not zero | `length` divides the normal and multiplies the offset, so it cancels: the control point is `(-dy, dx)` times the bend, whatever `length` is. |
| `route_tail` 46 | `or 1.0` to `or 2.0` | Used only for a zero-length chord, whose normal is `(0, 0)` whatever it is divided by. |
| `route_tail` 59 | `magnitude * sign` to `magnitude / sign` | `sign` is 1 or -1, and dividing by either is multiplying by it. |
| `_segment_hits_box` 2 | sample count 12 to 13 | Sampling resolution, as `_curve_hits` 2 above. |
| `_within_frame` 29, 31 | `min(points, key=...)` without the key | A convex frame is crossed at most once, so there is never a second point to choose between: the same argument as `_edge_point` 47 and the rest. |

The leg's threshold stays 97: a kept record of those thirteen as killed would put it at 98.8%,
and a threshold of 98 would fail the leg once they came back.

Leaving the figures and the words uncovered ([#387](https://github.com/creatoan/scenet/issues/387), [#458](https://github.com/creatoan/scenet/issues/458)) more than doubled the
file, to 2,932 mutants, and the leg was cut at its four hours with 1,235 tried (run
`52735880973`): 94 survived. 72 are killed by `tests/test_balloon_places_exactly.py`, among them
ten accepted above: `_curve_hits` 2 and 8, `_edge_point` 31, and the seven that a frame with a
hollow tells apart, which no panel has today: `_edge_point` 47, 53, 54, 64 and 66 and
`_within_frame` 29 and 31, which are 16 and 18 in that run. These 22 are accepted, numbered as in
that run; seven of them are rows above, one under another number.

| Mutant | Change | Why it cannot change an output |
|---|---|---|
| `_edge_point` 29, 34; `_curve_hits` 6; `letter_tone` 5 | as above | As above. |
| `_edge_point` 57, 60 | what a crossing with no `coords` counts as | A line crosses an outline at points, and each has its `coords`. |
| `_score_caption` 73 | `default=0.0` to `default=1.0` | `_score_caption` 59 above. |
| `_segment_hits_box` 1, 2, 3 | one of the four early answers needs another one too | They are a shortcut: a segment wholly on one side of the box has no sample in it. |
| `_segment_hits_box` 29 | one sample more, past the end | A box that holds a point past the end, and is not wholly on one side of the segment, holds the end too, which is a sample. |
| `_with_the_rest` 20 | `caption_size=None` | Only a balloon has other places to try, and the captions' size is read for a caption. |
| `_Look.sorted_out` 7, 11, 20; `_better_place` 10, 13, 14 | `strict` dropped from a `zip` | The lists are made one entry for one: they are always of one length. |
| `_Frame.holds` 26 | the centre on an edge taken for outside it | The centre of a shape with an area is on none of its edges. |
| `_Frame.holds` 48 | `bend < 0` to `<= 0` | At 0 the curve comes no nearer than `first * last / (first + last)`, which is never below 0. |
| `_Frame.holds` 50 | `turn > 0` to `>= 0` | With the bend outside and both ends inside, `turn` is above 0. |
| `_Frame.holds` 57 | past the slack, or at it | Differs only for a curve exactly a millionth of a unit outside. |

Run [`52782500019`](https://github.com/creatoan/scenet/actions/runs/52782500019) tried the whole file, in six legs, before those tests were there. What
it found, leg by leg, numbered as in that run:

- `_Fit` to `_tail_shapes`: 35 of 481 survived, and the same tests kill 27. These 8 are accepted.

| Mutant | Change | Why it cannot change an output |
|---|---|---|
| `_segment_hits_box` 1, 2, 3, 29 | as above | As above. |
| `_Fit.type` 1, 4 | the size worked out even at a scale of 1 | It is the size: once itself, and no less than itself or the smallest type. |
| `_tail_shapes` 38 | `or 1.0` to `or 2.0` | Used only for a tail of no length, whose direction is `(0, 0)` whatever it is divided by. |
| `_tail_shapes` 71 | `> 0` to `>= 0` | A bend's control point is off the line, on one side or the other. |

- `_score_caption` to `_stop_at_face`: 12 of 539 survived, and the same tests kill 6. The 6 others,
  `_score_caption` 73 and `_stop_at_face` 35, 46, 47, 52 and 53, are accepted above.
- `route_tail` to `_lay_out`: 18 of 500 survived, and the same tests kill 7, of which two say
  when type is set smaller. These 11 are accepted.

| Mutant | Change | Why it cannot change an output |
|---|---|---|
| `route_tail` 42, 45, 46, 47, 65; `_curve_hits` 6; `letter_tone` 5 | as above | As above: what `route_tail` divides by cancels, unless it is zero. |
| `route_tail` 1 | `em=1.0` as the default | Both its callers give the type size. |
| `_fit_in` 30 | `may_shrink = None` | Read only as true or false. |
| `_lay_out` 36, 66 | another place looked for where no line follows, or none is looked ahead to | It is kept beside the best, and read only to place the lines that follow. |

- `_put` to `_place_balloon`: 20 of 430 survived, and `tests/test_balloon_places_exactly.py`
  kills 14. These 6 are accepted.

| Mutant | Change | Why it cannot change an output |
|---|---|---|
| `_with_the_rest` 20 | as above | As above. |
| `_place_balloon` 1 | `options=1` as the default | Only `_put` calls it, and it always says how many. |
| `_place_balloon` 4, 5 | a mouth inside the frame taken for one outside | The tail then ends where the line to the mouth leaves the frame, or at the mouth when it does not, which is the case. |
| `_place_balloon` 13, 14 | a tail worked out again each time | The cache only saves work: the same place has the same tail. |

- `_Look` to `_better_place`: 34 of 394 survived, and the same tests kill 28. The 6 others,
  `_Look.sorted_out` 7, 11 and 20 and `_better_place` 10, 13 and 14, are accepted above.
- `_gap_between` to `_place_caption`: 42 of 591 survived, and the same tests kill 34. The 8 others,
  `_edge_point` 29, 34, 57 and 60 and `_Frame.holds` 26, 48, 50 and 57, are accepted above.

**`solve/text.py`** -- triaged twice. The first pass, before kerning, killed 36 of 50
survivors; most were in `FontMetrics`'s constructor, and survived for a reason worth knowing:
`load_metrics` is cached, so a test that measures only through it uses the instance built at
import and never runs the constructor under a mutant. The tests build one of their own.

Kerning, an author's own face and dashes that keep to their word brought it to 81 survivors
in run `39038961474`, whose numbers are the ones below. 37 are killed by tests in
`tests/test_kerning.py` and `tests/test_text.py`. Kerning is the reason most of those exist:
a font in every shape a reader must handle -- Apple's `kern` table, a skipped subtable before
a kept one, a `latn` script beside `DFLT`, two lookups kerning one pair, a class row shorter
than its classes, a font with no `name` table -- is built in the test, since the shipped
faces are none of them. These 44 are accepted:

| Mutant | Change | Why it cannot change an output |
|---|---|---|
| `FontMetrics.__init__` 8, 10, 12 | `lazy=True` to `None`, `False`, or left out | Laziness decides when fontTools parses a table, not what it reads from it. |
| `FontMetrics.__init__` 31, 33, 36 | the default for a missing `.notdef` changed | Every TrueType font has a `.notdef`, glyph 0, with an advance in `hmtx`, so the default is never used. |
| `FontMetrics._raw_advance` 5, 7, 9 | the default for a glyph with no advance changed, or always looked up | Every glyph the character map names has an advance in `hmtx`; a character with no glyph looks up `None`, which is not a glyph name, and gets `.notdef` either way. |
| `FontMetrics._pair` 1, 2, 20 | the cache never hit, or written as `None` | The cache only saves work: a miss computes the same sum again. |
| `FontMetrics.glyph_outlines` 20 | `name is None or name not in glyph_set` to `and` | Every glyph the character map names is in the glyph set, so the second test only ever agrees with the first. |
| `Typeface.face` 4 | the regular face loaded through its file path | `SHIPPED_FACES` names the same file `load_metrics()` opens: a second cache entry, the same metrics. |
| `Typeface.measure` 26, 29, 30; `_pair_table` 6, 9, 10 | `strict=True` to `None`, `False`, or left out | A `Styled` refuses faces that do not match its characters one for one, and a PairPos format 1 has one pair set per covered glyph, so neither `zip` has anything to refuse. |
| `_x_advance` 5 | the default `0` to `None` | Followed by `or 0`: a record with no `XAdvance` is zero either way. |
| `_legacy_kerning` 7, 10 | the default for a table with no `kernTables` | fontTools always gives a `kern` table its `kernTables`, an empty list at least. |
| `_legacy_kerning` 20, 29, 32, 35, 40, 43, 46 | the defaults for a subtable's `format`, `coverage` and `apple` | Every subtable fontTools reads has a `format`, and a format 0 one -- the only kind read further -- always has its `coverage` and `apple`. |
| `_legacy_kerning` 52 | the Apple mask `0xC0` to `0xC1` | Bit 0 of Apple's coverage flags is reserved, and zero. |
| `_words` 4 | the first gap's face `None` | A gap is recorded only after whitespace has set its face. |
| `_words` 20 | the last word sliced to `None` instead of the length | The same slice. |
| `_candidates` 17, 19; `candidate_measures` 15, 17 | runs that end before they start, or a gap too many | An empty run measures the one word `_line` starts from, a width already in the set; a gap past the last word is never read. |
| `layout_text` 16 | the line height taken from the regular face | Line height is the size times a fixed factor, the same for every face. |
| `layout_text` 34 | `line_widths=()` left out | `()` is its default. |
| `layout_text` 96 | `score < best_score` to `<=` | An exact tie between two different wrappings needs two different blocks to score the same float; equal wrappings tie, and either is the same block. |
| `layout_text` 101 | the fallback line built with no gaps | The fallback is reached only when every block is 0 wide. With two words or more, the space between them has width, so the fallback only ever sets one word -- and one word has no gap to read. |
| `_keep_marks_with_their_words` 8, 11, 13 | `strict=True` to `None`, `False`, or left out | `_words` gives one gap fewer than words, always, so the two lists never differ in length and `strict` never has anything to refuse. |

The leg was cut at its four hours in run `52735880973`, with 2,065 of 2,389 mutants tried. From
`FontMetrics` to `_added`, 414 of 476 were killed, 87.0%; `tests/test_font_exactly.py` kills 46 of the 62
others, with faces made for it: an outline short enough to write out in PDF operators, a letter
that comes before its base in Unicode, no `.notdef`, an extended glyph table beside a classic
one. The default for a missing `.notdef`, accepted above, is among them. Two more went with
the code they changed, and these 14 are accepted, numbered as in that run:

| Mutant | Change | Why it cannot change an output |
|---|---|---|
| `FontMetrics._open` 51 | the map asked for in a font with no `cmap` | The fontTools that runs here answers `None` itself; an older one raises `KeyError`, which is what the test is for. |
| `FontMetrics._composed` 10 | the letter tried as a mark of its own | Its combining class is 0, the side it starts at, and a mark never passes another on its own side. |
| `FontMetrics.glyph_outlines` 4, 7, 10 | `strict` dropped from a `zip` | One letter and one step are given for each character, always. |
| `FontMetrics.unbounded` 4, 5 | the character refused before any is looked at | Nothing fails before the first glyph is named: opening the face has read the names already. |
| `_number` 6, 7 | `rstrip` of `XX0XX` and `XX.XX` | A number holds no X. |
| `_number` 12 | the empty text no longer written `0` | Two decimals always leave a digit before the point. |
| `_words` 4, 20; `candidate_measures` 16, 18 | as above | As above. |

Run [`52782500019`](https://github.com/creatoan/scenet/actions/runs/52782500019) tried the whole file, in four legs, before those tests were there. What
it found, leg by leg, numbered as in that run:

- `Styled` to `_Measured`: 60 of 1,325 survived, and `tests/test_font_counts_exactly.py` kills 31,
  with a legacy `kern` table written as only one tool writes it, parts nested to the bound and
  charstrings that call each other. These 29 are accepted.

| Mutant | Change | Why it cannot change an output |
|---|---|---|
| `_x_advance` 5; `_pair_table` 6, 9, 10; `_legacy_kerning` 14, 17, 27, 37, 40, 43, 48, 51, 54, 60 | as above | As above, those of `_legacy_kerning` under other numbers. |
| `_uint` 5, `_count_cmap` 27 | `int.from_bytes(..., "big")` with the byte order left out | Big-endian is the default since Python 3.11, and the floor is 3.12. |
| `_count_glyphs` 60, 61 | the ranges end 4 or 6 bytes early | A record is 6 bytes or more, or 8 where the ends are of 3: the last still starts before the end. |
| `_count_pairs` 78 | a format OpenType has not is asked for its pairs | `_pair_table` knows formats 1 and 2, and answers `None`. |
| `_count_pairs` 82 | `classes=None` | Read only as true or false. |
| `_count_legacy` 3, 4 | a table of exactly 8 bytes read by the short header | It ends where its header does: no subtable is counted either way. |
| `_count_groups` 19 | `max(0, ...)` to `max(1, ...)` | Divided by 12, 1 is 0 too. |
| `_count_sequences` 64 | five bytes looked at for four | Only the fourth is read, and whether there are four. |
| `_Expansion._glyph` 8, `_Measured.execute` 25 | `_within` asked with a 1 for a 0 | Neither one point nor one level is past a bound. |
| `_Expansion._outline` 32 | the height starts at 1 | A composite has a part, which makes it 1 at least. |
| `_Measured.__init__` 27 | `running` starts at 1 | Each charstring counts one for itself, so what is refused for this is refused at its end. |
| `_Measured.execute` 4 | the length divided by 8 and not rounded down | It differs by less than one token, for a charstring of the bound's length: one whose every token takes eight bytes, and none does. |

- `FontMetrics` to `_added`: 76 of 639 survived, and the tests of `tests/test_font_exactly.py` and
  `tests/test_font_counts_exactly.py` kill 47. Two more went with the code they changed, and
  these 27 are accepted.

| Mutant | Change | Why it cannot change an output |
|---|---|---|
| `FontMetrics._open` 51; `FontMetrics._composed` 10; `FontMetrics.glyph_outlines` 4, 7, 10; `FontMetrics.unbounded` 4, 5; `_number` 6, 7, 12; `Typeface.face` 4; `_words` 4, 20; `_keep_marks_with_their_words` 8, 11, 13; `candidate_measures` 16, 18 | as above | As above. |
| `FontMetrics._raw_advance` 3, 5, 17, 19 | the default for a glyph with no advance | Every glyph the character map names has one, as above. |
| `FontMetrics._raw_advance` 13 | the plain space looked up as the other spaces are | They are given its advance, so it is given its own. |
| `FontMetrics.letters` 10, 20, 21 | a letter alone, or none, tried for marks | With no mark after it, it is itself. |
| `_added` 4 | `>=` to `>` | Of two numbers of one size, either may be taken for the larger: what rounding lost is the same. |

- `_summed` to `_Runs`: 21 of 254 survived, and `tests/test_text.py` kills 12. These 9 are
  accepted.

| Mutant | Change | Why it cannot change an output |
|---|---|---|
| `_Runs.width` 1, 2, 13, 19, 43 | what was summed before is not found, or is summed again | It only saves work: the same steps are added in the same order. |
| `_Runs.breaks` 1; `_Runs.__init__` 55 | the lines of the last measure forgotten when it is asked for again, or before there is any | As above. |
| `_Runs._fit` 39, 55 | `>=` to `>` | `_added` 4 above, written out in the loop. |

- `layout_text` to `balloon_size`: 8 of 209 survived, and `tests/test_text.py` kills 3, of which two
  lost the italics of a line broken otherwise than in its best shape. These 5 are accepted.

| Mutant | Change | Why it cannot change an output |
|---|---|---|
| `line_breaks` 8 | the line height taken from the regular face | As `layout_text` 16 above. |
| `line_breaks` 26 | `runs=()` left out | `()` is its default. |
| `line_breaks` 71, 85, 89 | a block cut into its faces before it is scored | The score reads no face, and only the block chosen is kept. |

**`solve/page.py`** -- triaged: of the 49 survivors, 26 are killed by tests in
`tests/test_page_solver.py`, which call the solver's pieces directly at the edges each one
holds -- an inset that exactly fits, two insets exactly a gutter apart, a lean that leaves
half a unit -- and these 23 are accepted.

| Mutant | Change | Why it cannot change an output |
|---|---|---|
| `_frame` 1 | `gutter` defaults to 1 | It is read only for an inset's clearance, and every inset passes its gutter. |
| `_fmt` 5, 6 | `rstrip("0")` to `rstrip("XX0XX")`, `rstrip(".")` to `rstrip("XX.XX")` | `rstrip` takes a set of characters, and no number has an `X` in it. |
| `_slanted` 30, 33, 41; `resolve_frames` 26, 30, 34, 75, 79, 83, 118, 122, 126, 140, 144, 148 | `zip(..., strict=True)` to `None`, `False` or left out | Each zip pairs sequences built from the same list of weights, so they are always the same length, and `strict` only matters when they are not. |
| `_slanted` 35 | `spans[:-2:2]` to `spans[:-3:2]` | `spans` has an even length, so both slices stop at the same element. |
| `_slanted` 87, 92 | `<= 0` to `< 0` for the width at the top or bottom | Differs only for a width of exactly 0, which needs the tangent of the slant times a height to land exactly on a gutter's edge; a width half a unit either side is tested. |
| `_slanted` 142, 157 | `corners[0]` to `corners[1]` for the frame's top | Both are top corners, at the same `y`. |
**`solve/backdrop.py`** -- triaged: of the 32 survivors, 25 are killed by tests in
`tests/test_backdrop.py`, most by calling a generator directly with a `_Plot` whose
horizon is half a unit from the top, where a clamp anywhere but the panel's edge shows.
These 7 are accepted, and `_luminance` 2, accepted with the colour policy below, makes 8.

| Mutant | Change | Why it cannot change an output |
|---|---|---|
| `seed_for` 7, `_rng` 6, `_atmosphere` 38 | `int.from_bytes(..., "big")` with the byte order left out | Big-endian is the default since Python 3.11, and the floor is 3.12. |
| `seed_for` 14, `_rng` 13 | `encode("utf-8")` to `encode("UTF-8")` | The same codec; Python's codec names are case-insensitive. |
| `_luminance` 24 | `channel <= 0.04045` to `<` | No 8-bit channel is exactly 0.04045, and the sRGB curve is continuous there anyway. |
| `_atmosphere` 55 | `> FALL_CONTRAST_THRESHOLD` to `>=` | The sky under rain cloud is 0.69, 0.83, 0.55 and 0.37 at dawn, day, dusk and night: never exactly 0.5. |
**`solve/camera.py`** -- triaged: of the 7 survivors, 6 are killed by tests in
`tests/test_camera.py`. Both shipped puppets measure from the top of the head at 0, where a
sum and a difference from it agree, so the tests also frame a puppet measured from lower
down, and one drawn a thousand times smaller. Framing a figure in the pose it takes
([#388](https://github.com/creatoan/scenet/issues/388)) brought most of the 13 more that run
[`52735880973`](https://github.com/creatoan/scenet/actions/runs/52735880973) left. 11 are killed
by `tests/test_framing_exactly.py`, whose figures are measured by hand. These 3 are accepted,
numbered as in that run.

| Mutant | Change | Why it cannot change an output |
|---|---|---|
| `CameraSolution.root_y_hung` 3 | `whole=False` to `whole=None` | Read only as a condition, where the two are the same. |
| `CameraSolution.drop_to_rest` 20 | `drop > ROUNDING * panel_height` to `>=` | Only at a drop of exactly a billionth of the panel's height, which no output can show. |
| `CameraSolution.pulled_back_to` 1 | `scale >= self.scale` to `>` | At an equal scale it builds a solution of the same framing, pullback 1.0, differing at most in `retreated_for`, which is read only when the pullback is below 1. |
**`solve/staging.py`** -- triaged: of the 22 survivors, 13 are killed by tests in
`tests/test_staging.py`. The one that does the most work frames a cast drawn five hundred
times smaller: a puppet's units are its own, so the composition must come out the same,
even with the whole cast less than one unit wide. A ninth of those accepted then,
`_facing_for` 5, is killed since a gaze may be aimed at somebody off panel, who is in no
order (`tests/test_off_panel.py`; run `39038963872`). The width measurement has since moved
from `_fit_cast_across_frame` to `_width_limit`. Framing a figure in the pose it takes
([#388](https://github.com/creatoan/scenet/issues/388)) brought most of the 11 more that run
[`52735880973`](https://github.com/creatoan/scenet/actions/runs/52735880973) left. 8 are killed
by `tests/test_framing_exactly.py`. These 11 are accepted, numbered as in that run.

| Mutant | Change | Why it cannot change an output |
|---|---|---|
| `_width_limit` 11, 21 | widths measured with `facing_right` `None` or `False` | A mirrored silhouette is exactly as wide. |
| `_width_limit` 27, 28 | widths measured from an origin of `(1, 0)` or `(0, 1)` | Moving a silhouette does not change its width. |
| `_width_limit` 45 | `native_total <= 0` to `< 0` | Every part has a positive width or radius, so a cast's total width is never 0. |
| `_ground_line_limit` 36 | `whole=False` to `whole=None` | Read only as a condition, where the two are the same. |
| `_fit_cast_across_frame` 18 | `on_the_ground < camera.scale` to `<=` | When the two are equal, a full shot of the cast is no larger than either, and the next test turns it down. |
| `_fit_cast_across_frame` 40 | `on_the_ground < full.scale` to `<=` | The two limits come from different lines of the figures, so they are equal only by coincidence. The scale is then the same either way, and only the headroom could differ. |
| `_facing_for` 10 | `>` to `>=` | Only equal for an actor looking at itself, which the IR refuses as `reflexive-relation`. |
| `solve_staging` 61 | extents measured with the root at `x = 1` | An extent is measured from the root wherever it stands; `TestAnExtentIsMeasuredFromTheRoot` holds that. |
| `solve_staging` 72 | the expression left out when measuring extents | An expression moves the features inside the head, which the silhouette does not include. |
**`solve/choice.py` and `solve/speakers.py`** -- run
[`52735880973`](https://github.com/creatoan/scenet/actions/runs/52735880973) left 3 survivors, of
which 2 are killed by `tests/test_framing_exactly.py`: a candidate cheaper by exactly a quantum,
and a body of exactly three points. This one is accepted.

| Mutant | Change | Why it cannot change an output |
|---|---|---|
| `cheapest` 2 | `best_cost = math.inf` to `None` | It is not read before a first candidate has replaced it. |
**`solve/describe.py`** ([#76](https://github.com/creatoan/scenet/issues/76)) -- a fresh run,
[`39124930311`](https://github.com/creatoan/scenet/actions/runs/39124930311), tried 177
mutants and left 2, `_figure` 26 and 27: an expression's underscores read as spaces, which no
shipped expression has. `test_a_puppets_own_expression_is_read_with_its_underscores_as_spaces`
kills both. None accepted.

**The emitters** -- triaged together: of their 50 survivors, 36 are killed by
`tests/test_emit_edges.py`. The goldens pin every byte the gallery produces, so what
survived is what the gallery never produces: several pages side by side, a curved tail, a
gaze that is not level, a limb thinner than its outline. A Core is a format people
hand-edit, so the tests edit a compiled one to hold them.

Accessible output ([#76](https://github.com/creatoan/scenet/issues/76)) changed `svg.py`, `strip.py`, `page.py` and `debug_svg.py`: `render`
and `render_debug` became wrappers round `panel_body` and `debug_body`, which `placed_panel`
places instead of cutting text, and every renderer took `aria`. A fresh run of `emit/*`,
[`39124932431`](https://github.com/creatoan/scenet/actions/runs/39124932431), tried 1438
mutants and left 15. Seven are killed in `tests/test_emit_edges.py`,
`tests/test_accessible.py` and `tests/test_lettering_face.py`, each applied by hand to see
its test fail. These 8 are accepted, numbered as in that run -- six of them the same
mutants as before, one renumbered, one new.

| Mutant | Change | Why it cannot change an output |
|---|---|---|
| `emit/svg.py` `fmt` 7, 8 | `rstrip("0")` to `rstrip("XX0XX")`, `rstrip(".")` to `rstrip("XX.XX")` | `rstrip` takes a set of characters, and no number has an `X` in it. |
| `emit/svg.py` `fmt` 13 | `""` to `"XXXX"` in the set of zeros | A number formatted to fixed places always keeps the digit before its point, so stripping never leaves `""` -- only `"0"` or `"-0"`. |
| `emit/svg.py` `_filter_id` 2, 4 | the id for a missing veil changed | Both callers return before asking when there is no veil. |
| `lettering.py` `typeface_of` 2 | `Typeface(regular=metrics)` to `Typeface(regular=None)` | A Core compiled with those `metrics` names their font in `fonts`, and the loop below puts it back as the regular face; shipped metrics are the shipped face either way. |
| `emit/svg.py` `_tail_shape` 47 (now `emit/geometry.py` `pointer`) | `or 1.0` to `or 2.0` | Used only for a zero-length chord, whose normal is `(0, 0)` whatever it is divided by. |

Supplied pictures ([#70](https://github.com/creatoan/scenet/issues/70)) changed `solve/backdrop.py`, `solve/describe.py` and every emitter.
Fresh runs from the stack's emitter branch:

- `solve/describe.py`,
  [`39154486553`](https://github.com/creatoan/scenet/actions/runs/39154486553): 190 mutants, all
  killed.
- `solve/backdrop.py`,
  [`39154483015`](https://github.com/creatoan/scenet/actions/runs/39154483015): 1001 mutants and
  8 survivors -- the 7 accepted above, under the same numbers, and `solve_backdrop` 6, a changed
  message, now killed in `tests/test_image_backdrop.py`.
- `emit/*`, [`39154489426`](https://github.com/creatoan/scenet/actions/runs/39154489426): 1520
  mutants and 13 survivors -- the 8 accepted above, `panel_body` 39 now numbered 49; `image_href`
  11 and `render_pages` 76, killed in `tests/test_emit_image.py`; and these 3, accepted,
  numbered as in that run.

Each mutant killed was applied by hand to see its test fail.

| Mutant | Change | Why it cannot change an output |
|---|---|---|
| `emit/svg.py` `image_href` 5 | `quote(href, safe="/")` to `quote(href)` | `/` is already `quote`'s default `safe`. |
| `emit/svg.py` `image_href` 6 | `safe="/"` to `safe="XX/XX"` | `quote` never escapes a letter, so adding `X` to what it leaves alone changes nothing. |
| `emit/svg.py` `image_href` 15 | `decode("ascii")` to `decode("ASCII")` | The same codec; Python's codec names are case-insensitive. |

Figures a picture draws ([#71](https://github.com/creatoan/scenet/issues/71)) changed `solve/balloons.py` and `solve/sfx.py` -- the speaker
interface, bystanders, keep-outs, a tail to a cropped mouth -- added `solve/speakers.py` and
`solve/figures.py`, and drew figures in the debug overlay. Fresh runs from the stack's top
branch. The first batch never tried a mutant: two `@given` tests written as methods failed
Hypothesis's `differing_executors` health check in mutmut's clean run, which runs the suite twice
in one process; every property test is a module function now, as the rest of the suite's are.

- `solve/speakers.py`,
  [`39483572899`](https://github.com/creatoan/scenet/actions/runs/39483572899): 26 mutants, all
  killed.
- `solve/figures.py`,
  [`39483587638`](https://github.com/creatoan/scenet/actions/runs/39483587638): 52 mutants, all
  killed.
- `solve/describe.py`,
  [`39483600321`](https://github.com/creatoan/scenet/actions/runs/39483600321): 195 mutants, all
  killed.
- `emit/*`, [`39483612696`](https://github.com/creatoan/scenet/actions/runs/39483612696): 1589
  mutants and 11 survivors, exactly the 11 accepted above under the same numbers. The figures in
  the debug overlay left none.
- `solve/balloons.py`,
  [`39483547250`](https://github.com/creatoan/scenet/actions/runs/39483547250): 1335 mutants and
  51 survivors.
  - 27 are the 27 accepted above. Two are renumbered: `_score_caption` 55 is now 59, and
    `_place_off_panel` 87 is now 89.
  - **Killed in `tests/test_balloons.py`** (`TestTriageForFigures`, `TestASoundInAPanelOfFigures`):
    - bystanders' bodies dropped from `_score` (23) and `_score_caption` (21, 22), or overwritten
      rather than summed in `_occlusion_cost` (33);
    - bystanders not handed to an off-panel balloon (`_place_off_panel` 54, `place_script` 163) or
      to the sound effects (`place_script` 78);
    - the sound effects' `inside`, `marks` -- which hold the keep-outs -- and `blocked` dropped
      (`place_script` 67, 75, 76, 77);
    - the bottom-right corner candidate (`_candidate_positions` 62-65) and the fallback tail's
      start (`route_tail` 83). These two had been killed only by golden panels whose balloons sat
      there before [#71](https://github.com/creatoan/scenet/issues/71)'s speaker fix moved them.
  - **Removed:** `_within_frame` 15, 30, 36, 37, 40 and 43 checked whether a mouth was inside the
    frame first, and walked shapely's result by hand. A convex frame is crossed once by a line to
    a mouth beyond it and never by one to a mouth inside, so the function now only intersects, and
    reads the crossing with `shapely.get_coordinates`. Every golden is unchanged.
- `solve/sfx.py`, [`39483560230`](https://github.com/creatoan/scenet/actions/runs/39483560230):
  489 mutants and 37 survivors. `solve/sfx.py` arrived after the baseline above and had not been
  triaged. [#71](https://github.com/creatoan/scenet/issues/71) changed `_cost` and `place_effects`, and their 21 survivors are triaged here:
  - **18 killed** in `tests/test_sfx.py`: `TestTheCostOfAPosition` pins each term of `_cost`
    exactly, on a footprint smaller than a mutant's area floor; `TestWhereAnEffectMayGo` holds
    `place_effects` to an inset elsewhere, a sliver of one, and a shaped panel.
  - **3 accepted**, below.
  - The other 16, in `layout_effect` (9), `_ring` (6) and `_candidates` (1), are in code [#71](https://github.com/creatoan/scenet/issues/71) did
    not change, and were triaged after it. `TestTheShapeOfAnEffect` and
    `TestWhereAnEffectIsLookedFor` in `tests/test_sfx.py` kill 9: the last pair of letters
    kerned as every other is (`layout_effect` 10), an arc of one degree bowing the same way as
    one of thirty (41), the rings round a source at its reach times each factor (`_candidates`
    16), and every ring starting straight up and going clockwise (`_ring` 5, 8, 10, 16, 21). The
    other 7 are accepted, below. `solve/sfx.py` is triaged: run
    [`39497617662`](https://github.com/creatoan/scenet/actions/runs/39497617662), from that
    branch, left 11 survivors of 489 mutants, exactly the 11 accepted below.

Both files were run again from the triage branch, after the tests and the change to
`_within_frame`: `solve/balloons.py`,
[`39491758453`](https://github.com/creatoan/scenet/actions/runs/39491758453), 1317 mutants and 29
survivors -- the 27 accepted above and the two below (the two `_within_frame` rows that were below are now under the balloons table); `solve/sfx.py`,
[`39491774024`](https://github.com/creatoan/scenet/actions/runs/39491774024), 489 mutants and 19
survivors -- the three below and the 16 still to triage. The numbers below are those runs'.

Each mutant killed was applied by hand to see its test fail.

| Mutant | Change | Why it cannot change an output |
|---|---|---|
| `solve/sfx.py` `_cost` 12 | the source term `+=` to `=` | It is the first term, added to the `0.0` the cost starts at. |
| `solve/sfx.py` `place_effects` 87 | `cost < best[0]` to `<=` | Differs only on an exact tie, which a later candidate would then win. Candidates are placed by trigonometry, so two that look equally good differ in their last bits -- and which way depends on the platform: a test pinning one, with an inset over the middle and its two mirror points left, passed on Windows and failed on Linux. No test can hold a tie that the arithmetic never makes exact. |
| `solve/sfx.py` `layout_effect` 40 | `arc > 0` to `arc >= 0` for the bow | The bow is read only when the arc is not zero. |
| `solve/sfx.py` `layout_effect` 52, 55, 56 | `zip(..., strict=True)` loosened or dropped | The steps are built one per character of the same text, so the two are always the same length. |
| `solve/sfx.py` `layout_effect` 63, 74 | every glyph's height shifted by 1, or by the arc's radius | The shift is the same for every glyph and corner, and the footprint is re-centred on its hull afterwards, which takes it back out: below what the format can show. |
| `solve/sfx.py` `layout_effect` 153 | the rotation about the hull's centre instead of `(0, 0)` | The hull has just been centred on `(0, 0)`, so the two are the same point. |
| `solve/sfx.py` `_ring` 19 | `sin(-pi / 2 + a)` to `sin(-pi / 2 - a)` | Both are `-cos(a)`. |
| `solve/sfx.py` `place_effects` 42 | `distance < radius` to `<=` | Differs only for a footprint exactly tangent to a face. Footprints are glyph outlines placed at candidate centres a ring step apart, which never land at a face's radius exactly; a balloon's own face test is strict for the same reason. |

Right-to-left reading ([#68](https://github.com/creatoan/scenet/issues/68)) changed `solve/balloons.py`, `solve/page.py`, `solve/describe.py`,
`emit/strip.py`, `emit/page.py` and `emit/debug_svg.py`. Fresh runs from the stack's top branch:

- `solve/balloons.py`,
  [`39836238615`](https://github.com/creatoan/scenet/actions/runs/39836238615): 1356 mutants and
  40 survivors.
  - 29 are the 29 accepted above. One more is renumbered: `_place_off_panel` 89 is now 96.
  - **11 killed** in `tests/test_direction.py`:
    - which way caption zones are tried (`_caption_positions` 41). The mirror test alone could
      not tell the two directions apart, since flipping both still mirrors, so
      `TestTheRuleItself` pins the first zone to where reading starts;
    - the tolerance of the right-to-left rule (`_reading_order_allows` 4, 5), mirrored from the
      left-to-right tests;
    - the direction dropped from the zones, the order and the nearer side of an off-panel balloon
      (`_place_off_panel` 27, 30, 34, 37, 70, 73) and from a caption's zones (`_place_caption`
      24, 27). Most of these change a layout only on an exact tie between mirrored candidates,
      which falls differently by platform and so is never pinned.
      `TestEveryReadingDecisionIsAskedTheWayThePanelReads` watches every reading decision in a
      panel read right to left, and requires each to be asked right to left.
- `solve/page.py`,
  [`39836251923`](https://github.com/creatoan/scenet/actions/runs/39836251923): 542 mutants and
  26 survivors, all accepted above:
  - `_frame` 1, `_fmt` 5 and 6, and `_slanted` 30, 33, 35, 41, 87, 92, 142 and 157, under the
    same numbers;
  - the `zip(..., strict=True)` mutants, renumbered to `resolve_frames` 28, 32, 36, 90, 93, 98,
    137, 140, 145, 159, 163 and 167;
  - three new ones of the same kind in `_across` (5, 8, 12), which pairs the starts and sizes of
    one `_split`.
- `solve/describe.py`,
  [`39836265688`](https://github.com/creatoan/scenet/actions/runs/39836265688): 203 mutants and
  2 survivors, accepted below.
- `emit/*`, [`39836278068`](https://github.com/creatoan/scenet/actions/runs/39836278068): 1643
  mutants and 20 survivors.
  - 11 are the 11 accepted above, under the same numbers.
  - **9 killed** in `tests/test_reading_pages.py` (`TestTwoDirectionsAreRefusedByName`): the
    refusal of panels or pages read two ways, word for word (`reading_direction` 8, 9;
    `render_strip` 7, 10, 11; `render_pages` 7, 10, 11), and the default for nothing to lay out
    (`reading_direction` 11).

Each mutant killed was applied by hand to see its test fail.

| Mutant | Change | Why it cannot change an output |
|---|---|---|
| `solve/describe.py` `describe` 8, 10 | the sort key scaled by -2 instead of -1, or 2 instead of 1 | Scaling every face's x by one factor of the same sign keeps their order, and keeps a tie a tie for the id to break. |

The second job of each of those runs, exploring with fresh seeds, found the right-to-left page
property compiling the reversed scene in full to compare its frames. That scene's lettering is
read the other way and can find no room where the original did. The property now lays the
reversed pages out without compiling a panel, since frames cannot depend on lettering, and passes
300 examples.

The exports for image models ([#72](https://github.com/creatoan/scenet/issues/72)) added `emit/conditioning.py`, `emit/pose.py`,
`emit/boxes.py`, `emit/semantics.py`, `emit/depth.py`, `emit/mask.py` and `emit/export.py`, moved
the painter's order of `emit/svg.py` into `in_painters_order` ([#221](https://github.com/creatoan/scenet/issues/221): masses past the tenth were
drawn out of order), and took `traits` out of `solve/describe.py`.

A first triage ran before the stack's review: `emit/*`
[`40008532976`](https://github.com/creatoan/scenet/actions/runs/40008532976), 2177 mutants and 17
survivors, which killed `emit/depth.py` `_plane` 2 and 3 (a figure's plane merged with an
actor's, by `test_a_hand_edited_core_with_figures_and_actors_puts_the_figures_in_front`) and
`emit/conditioning.py` `_fraction` 1 (`+ 0.0` to `- 0.0`, by
`test_a_negative_zero_is_written_as_zero`). The review then changed the box clipping, the maps'
canvas and edges, the mask colours, and the semantics, so `emit/*` was run again from the top of
the stack. A cached run of it (40031036460) reported 46 mutants and was discarded; the branch's
`mutants/` caches were deleted and it ran again from nothing:

- `emit/*`, [`40032456101`](https://github.com/creatoan/scenet/actions/runs/40032456101): 2263
  mutants and 27 survivors.
  - 10 are the `emit/svg.py` survivors accepted above, under the same numbers. `panel_body` 39,
    the painter's sort keyed on the whole tuple, is gone with the sort it mutated, and its row
    with it: `in_painters_order` sorts on depth alone.
  - **2 killed**:
    - `emit/mask.py` `colours` 9, a character stepping aside tested at `slot - step` but placed
      at `slot + step`. The two agree unless a third character holds the slot ahead, so
      `test_a_character_stepping_aside_never_lands_on_a_colour_already_taken` builds that
      case: under the mutant two characters share a colour;
    - `emit/conditioning.py` `fraction_box` 21, `area <= 0.0` to `<= 1.0`, by
      `test_a_box_smaller_than_a_unit_is_still_a_box`.
  - 15 accepted below.
- `solve/describe.py`,
  [`40008537043`](https://github.com/creatoan/scenet/actions/runs/40008537043): 210 mutants and
  2 survivors, `describe` 8 and 10, accepted above under the same numbers. The review changed
  nothing in it.

Each mutant killed was applied by hand to see its test fail.

| Mutant | Change | Why it cannot change an output |
|---|---|---|
| `emit/conditioning.py` `to_json` 5 | `ensure_ascii=False` to `ensure_ascii=None` | `json.dumps` only asks whether it is true, and `None` is not. |
| `emit/mask.py` `mass_colour` 16, 18 | `% 1.0` to `/ 1.0`, or to `% 2.0` | `colorsys.hsv_to_rgb` takes the hue's sixth modulo 6, so a hue and the same hue plus a whole turn give one colour. |
| `emit/mask.py` `mass_colour` 17 | `index * GOLDEN` to `index / GOLDEN` | `1 / 0.618…` is `1.618…`, one more than `0.618…`, so the two hues differ by `index` whole turns -- the same colour, the golden ratio's own identity. |
| `emit/mask.py` `slot_of` 5 | `encode("utf-8")` to `encode("UTF-8")` | The same codec; Python's codec names are case-insensitive. |
| `emit/mask.py` `slot_of` 10 | `int.from_bytes(digest[:8], "big")` without `"big"` | `"big"` is the default since Python 3.11, and the package needs 3.12. |
| `emit/mask.py` `render_mask` 10, 13, 15; `emit/semantics.py` `render_semantics` 9, 12, 14 | `zip(regions, colours(regions), strict=True)` with `strict` dropped, `None` or `False` | `colours` returns one colour per region it is given, so the two always have one length. |
| `emit/export.py` `Conditioning.files` 6, 9, 10 | `zip(suffixes, astuple(self), strict=True)` with `strict` dropped, `None` or `False` | `EXPORTS` and `Conditioning` both have five entries, in one order: a test compares every file with its own export. |

The second job of every run, exploring with fresh seeds, passed every property, the new ones for
the exports included, at 300 examples.

The depth export's receding surfaces ([#227](https://github.com/creatoan/scenet/issues/227)) added `recedes` and a ramped `render_depth` to
`emit/depth.py`, and taught `flat_map` in `emit/conditioning.py` a `Ramp`. Both modules were run
from the pull request's branch, each from nothing (the totals are every mutant of the module):

- `emit/depth.py`, [`40952714050`](https://github.com/creatoan/scenet/actions/runs/40952714050):
  81 mutants and 1 survivor, **killed**: `recedes` 25, a ceiling's run checked against `1.0`
  instead of the top edge, so a horizon less than a unit below the top left it flat.
  `test_a_ceiling_with_a_horizon_just_below_the_top_still_recedes` sets one at `0.5`; the mutant,
  applied by hand, fails it.
- `emit/conditioning.py`,
  [`40952725859`](https://github.com/creatoan/scenet/actions/runs/40952725859): 188 mutants and 1
  survivor, `to_json` 5, accepted above under the same number.

The colour policy ([#244](https://github.com/creatoan/scenet/issues/244)) changed `solve/backdrop.py` (the tinted ladder, `colour_for`, the
twins in `_atmosphere`, and `_luminance` refusing a colour), `solve/balloons.py` (the `warm`
caption's colour), and in `emit/`, `svg.py`, `page.py`, `strip.py` and `semantics.py` (drawing the
colour, `mono=`, and the semantics' `palette`). Fresh runs from the stack's top branch, each from
nothing (the totals are every mutant of the path):

- `solve/backdrop.py`,
  [`41293701148`](https://github.com/creatoan/scenet/actions/runs/41293701148): 1068 mutants and
  12 survivors.
  - 7 are the 7 accepted above: `seed_for` 7 and 14 and `_rng` 6 and 13 under the same numbers,
    and three renumbered: `_luminance` 15 is now 24, `_atmosphere` 22 is now 38, and
    `_atmosphere` 63 is now 55.
  - **1 killed**: `_atmosphere` 106, the snowy sky's colour left out. Rain's was pinned and snow's
    was not, so `test_the_air_it_falls_through_is_tinted` checks the sky and the cloud of a snowy
    panel at every hour.
  - **3 removed**: `_atmosphere` 107, 112 and 114 mutated `fall_colour=colour_for(SNOW_TONE, ...)`,
    which is always `""`, since white snow is not a rung of the ladder. The line is gone and
    snow's `fall_colour` takes its default, which says the same thing.
    `test_snow_stays_white` still holds it.
  - 1 accepted below.
- `solve/balloons.py`,
  [`41293703313`](https://github.com/creatoan/scenet/actions/runs/41293703313): 1371 mutants and
  29 survivors, the 29 accepted above under the same numbers. None is in the caption's colour.
- `emit/*`, [`41293705447`](https://github.com/creatoan/scenet/actions/runs/41293705447): 2349
  mutants and 28 survivors.
  - 25 are the 25 accepted above, under the same numbers: the 10 in `emit/svg.py` and the 15 in
    the exports.
  - **3 killed**: `render_page` 4, `render_pages` 4 and `render_strip` 4, `mono` on by default.
    The gallery test always passes `mono=True` and the command always passes `mono` itself, so
    nothing called them without it.
    `test_without_it_a_page_and_a_strip_draw_the_colour_too` does.

Each mutant killed was applied by hand to see its test fail. `core.py`, where `as_mono` lives, is
outside what the workflow mutates; `as_mono` is held by the gallery test, which compares it with
the mono Core on every example.

| Mutant | Change | Why it cannot change an output |
|---|---|---|
| `solve/backdrop.py` `_luminance` 2 | `.lower()` to `.upper()` on each channel | The channels are only compared with each other and read as hexadecimal, and both are case-insensitive. |

The print PDF ([#80](https://github.com/creatoan/scenet/issues/80)) added four modules to `emit/`: `geometry.py` and `marks.py`, which the
SVG now draws from, and `pdf.py` and `pdf_images.py`. A run of all of `emit/`,
[`41777653921`](https://github.com/creatoan/scenet/actions/runs/41777653921), reached the
job's time limit with 748 of 4767 mutants untried, all in `geometry.py` and `marks.py`, so each
was run on its own, and `pdf*.py` again once the new tests were in:

- `emit/geometry.py`, [`41791026492`](https://github.com/creatoan/scenet/actions/runs/41791026492):
  199 mutants and 1 survivor, `pointer` 20: the `or 1.0` accepted above as `_tail_shape` 47.
- `emit/marks.py`, [`41795875604`](https://github.com/creatoan/scenet/actions/runs/41795875604):
  590 mutants and 22 survivors. 14 were a `rounded` or a `width` set on a mark with no
  outline, where caps, joins and width mean nothing; the parameters are gone, and with them
  the mutants. `test_the_marks_are_what_the_svg_paints_in_order` now compares every mark's
  fill, stroke, width, caps, opacity and dash with the SVG's, which kills the colour mutants
  of the first run, and the paper caption and the snow have tests of their own.
- `emit/pdf*.py`, [`41792992306`](https://github.com/creatoan/scenet/actions/runs/41792992306):
  1603 mutants and 52 survivors. 10 are killed since -- a JPEG's single fill byte, and the
  page boxes' fourth decimal place -- each applied by hand to see its test fail.

Accepted, by what makes them equivalent:

| Mutants | Change | Why it cannot change an output |
|---|---|---|
| `marks.py` `_lettering`: `strict=True` | `None`, `False`, or no `strict` | The three sequences zipped come from one run's text, so they are always as long. |
| `pdf.py` `_page_content`: the sheet's and rings' owner | `"page"` changed or `None` | The owner names a mark for tests; the PDF writer never reads it. |
| `pdf.py` `_state` 2, 3 | the default opacity changed | Every call passes a fill or a stroke, whose opacity replaces it. |
| `pdf.py` `_path` 23, `_Document.write` 126 | `closed=None`, a content stream's entries `None` | Both are read as false, as `False` and `""` are. |
| `pdf.py` `_linear` 5, `ink` 7 | `<=` to `<` at the sRGB knee and at L 0.10 | Both sides of the knee give the same value there, and no `#rrggbb` grey has an OKLab L of exactly 0.10. |
| `pdf.py` `_embedded` 6 | 13 digits of the digest in the message | A message, which says the same thing. |
| `pdf_images.py` `_jpeg` 3 | `False` to `None` | Read only for truth, and `None` is false as it is. |
| `pdf_images.py` `_jpeg` 6, 7 | a loop's bound one byte wider | A frame is longer than the slack, so it still ends where the format says. |
| `pdf_images.py` `_decoded` 52, 64, 65, 68, 80; `_unpacked` 1, 2, 29; `_inflated` 10 | a bit-depth test moved by one, the widening test `> 1` to `> 2`, the widening table's padding, a whole-grid return turned into a row-by-row cut, one byte more asked of the inflater | At depth 8 the scale is 1 and nothing is widened or unpacked; a scale is 1 or at least 17, never 2; the table's entries past `1 << depth` are never looked up; the row-by-row cut takes the same bytes; any inflated length past the declared one is refused with the same message. |
| `pdf_images.py` `_unfiltered` 21, 30, 75, 81, 96 | `"big"` left out of `int.from_bytes` and `to_bytes` | Python's default byte order is big-endian. |
| `pdf_images.py` `_unfiltered` 130, 156 | a lane's first left and corner start at 1, a row's slice one row wider | Paeth with left equal to corner returns the byte above, whatever they are; the wider slice replaces the next row's empty slot too, and the next row writes over it, so the rows come out the same. |
| `pdf_images.py` `_paeth` 12 | `<=` to `<` between left and up | They tie only when they are equal, so which is returned cannot be told apart. |
| `pdf_images.py` `_deinterlaced` 19, 25, 29, 35 | a pass's empty test made always true, or `>` to `>=` | A pass that starts past the edge counts 0 either way. |

The print follow-ups ([#280](https://github.com/creatoan/scenet/issues/280)–[#284](https://github.com/creatoan/scenet/issues/284)) added `emit/pdf_fonts.py` and `emit/turbulence.py`, changed
`emit/pdf.py` and `emit/geometry.py`, and made `solve/page.py` bleed. Each file was run on its own
from the stack's top ([#310](https://github.com/creatoan/scenet/issues/310)):

| File | Run | Mutants | Survivors | Killed since | Accepted |
|---|---|---|---|---|---|
| `emit/pdf.py` | [`42006878954`](https://github.com/creatoan/scenet/actions/runs/42006878954) | 1380 | 52 | 27 | 25: 13 above, 12 below |
| `emit/pdf_fonts.py` | [`42006883885`](https://github.com/creatoan/scenet/actions/runs/42006883885) | 306 | 51 | 35 | 16, below |
| `emit/turbulence.py` | [`42006888799`](https://github.com/creatoan/scenet/actions/runs/42006888799) | 143 | 5 | 3 | 2, below |
| `solve/page.py` | [`42006894798`](https://github.com/creatoan/scenet/actions/runs/42006894798) | 715 | 52 | 17 | 35: 26 above, 9 below |
| `emit/geometry.py` | [`42006899872`](https://github.com/creatoan/scenet/actions/runs/42006899872) | 237 | 5 | 1 | 4: 1 above, 3 below |

Each mutant killed was applied by hand to see its test fail. Two lessons from it:

- **A cache outlives a mutant.** mutmut forks each mutant from a process that has already run
  the suite, so a function behind an `lru_cache` -- `lattice`, `_pdf_font` -- answers from what
  the unmutated code put there. `park_miller` 7, 9 and 11 survived that way, and
  `test_the_lattice_is_the_reference_codes` could not see them. They are killed by tests of
  `park_miller` itself: every number stays between 1 and M - 1, and the step that gives 1
  gives 1. Schrage's step is right modulo M whichever way it corrects, so the 10,000th number
  alone cannot tell.
- **A run's test selection can miss a test that kills.** `render_pdf` 54, which prints every
  panel's pictures rather than the printed ones, fails `test_a_picture_on_no_page_is_not_carried`
  when applied by hand.

Killed since, by what the tests now hold:

- **Faces unlike the gallery's**, which are all 1000 units per em, upright, proportional and
  fully named. A 2048-unit face scales its box, ascent, descent, cap height and widths to
  thousandths (`_descriptor` 66, 81, 83, 85; `_widths` 15, 20). A kern in it is written to the
  millionth (`_shown` 29, 45). Other cases:
  - italic by its angle or its selection, and fixed pitch (`_descriptor` 25, 30, 32, 33, 35,
    36, 40, 78, 79);
  - a cap height stated at `OS/2` version 2, or of 0 or 1 (`_descriptor` 52-55);
  - no `OS/2`, which takes a regular stem (`_descriptor` 61);
  - names that need cutting, missing, or absent (`_postscript_name` 1, 2, 13, 16, 26-30);
  - a CFF font's CIDFont, which maps no glyphs (`objects` 31);
  - a face that may not be subset, which goes in byte for byte, or, from a WOFF, unwrapped
    with its date (`_sfnt` 2, 6, 7, 11, 14).
- **Faces print may not embed**, in two files and two runs of a line: each glyph outlined
  exactly as outline mode outlines it, in every run, and each face said (`_outlined_run` 9,
  22, 24, 25, 27-30; `_text` 5, 11; `_faces_lettered` 13).
- **Hand-edited colours** in the rain, the veil and a caption are said, and air with no veil
  says nothing (`_colours_not_owned` 4, 6, 8-13).
- **The ends of the greys**: `#050505` on CIELAB's straight part, a grey lighter than black's
  first step, and one between its last two (`_linear` 4, `_star` 9, `black_for` 12, 16).
- **A picture with alpha**: its soft mask is an object, and the profile's number counts it
  (`_shared` 8).
- **Where a bleed mistake is said** -- a column, a slanted tier, a panel that reaches no edge --
  and a slanted outline whose every corner moves only on the sides that bleed
  (`resolve_frames` 75, 76, 199-203; `_bled` 28, 31, 34, 35, 86, 87, 89, 92, 96, 99).
- **A border round three sides** is one line, wherever the open side is listed
  (`border` 17).
- **Two pictures with alpha**, each naming its own mask, and what a PDF name may hold
  (`_shared` 22, 23, 50, 51, 52 and `_name` 7-10 of run `52738699577`, where the leg fell to
  96.9% of 1,436 mutants). Also killed there: a step after a letter with no glyph (`_shown` 21),
  a line's place and a width of the font to the millionth (`_text` 24, 30, 35 and `_shown` 43),
  the panel a note names (`print_notes` 21, 24) and a digest's twelve digits (`_embedded` 7,
  accepted until then).

Accepted above, under new numbers: in `pdf.py`, `_linear` 5, `ink` 22 (was 7), `_embedded` 6,
`_page_content` 3, 9, 10, 29, 35 and 36, `_state` 2 and 3, `_path` 23 and `_Document.write` 131
(was 126); in `solve/page.py`, `_frame` 1, `_fmt` 5 and 6, `_slanted` 30, 33, 35, 41, 87, 92, 142
and 157, the `zip(..., strict=True)` mutants now `resolve_frames` 30, 34, 38, 96, 99, 104, 146,
149, 154, 168, 172 and 176, and `_across` 5, 8 and 12; in `geometry.py`, `pointer` 20. Accepted
here:

| Mutants | Change | Why it cannot change an output |
|---|---|---|
| `pdf.py` `_star` 8, `_luminance` 1, `black_for` 11, 20 | `>` to `>=`, `<=` to `<` at CIELAB's knee and between two steps of the ramp | Both sides give the same value there: the two parts of CIELAB's curve meet at the knee, and interpolating at a step gives that step's percent from either segment. |
| `pdf.py` `ink` 5 | the CMYK table read for a grey too | No key of the table is a grey, so a grey finds no twin either way. |
| `pdf.py` `_text` 24 | a type size written to 2 places, not 6 | Core rounds every type size to 2 places (`pipeline.py`). |
| `pdf.py` `_outlined_run` 4, 7, 8 | `zip(..., strict=True)` relaxed | A run has one origin per character. |
| `pdf.py` `_outlined_run` 12, 13 | a glyph's metrics or character `None` | `_glyph_transform` reads only its origin, baseline, scale and angle. |
| `pdf.py` `_Document._shared` 15 | `tagged = None` | Read only for truth. |
| `pdf_fonts.py` `_subset` 3, 4, 14; `_sfnt` 3, 4, 5, 9, 13 | `False` to `None`, `lazy` changed | Read only for truth; lazy loading only decides when a table is decompiled. |
| `pdf_fonts.py` `_subset` 16 | `layout_features = None` | `GSUB` and `GPOS` are dropped before any feature is read. |
| `pdf_fonts.py` `_sfnt` 8, 12 | boxes recalculated when a WOFF is unwrapped | Read lazily, `glyf` is never decompiled, so there is nothing to recalculate from; a test with a wrong box keeps it either way. |
| `pdf_fonts.py` `_saved` 1 | `flavor = ""` | fontTools reads the flavour for truth, so an empty one writes a plain font file. |
| `pdf_fonts.py` `_descriptor` 20, 23 | the italic angle when there is no `post` table | `post` is a table every OpenType face must have. |
| `pdf_fonts.py` `_character_map` 17, 38 | `UTF-16-BE`, `ASCII` | Python's codec names are not case-sensitive. |
| `turbulence.py` `park_miller` 10 | `<= 0` to `< 0` | A result is 0 only for a seed that is a multiple of M, and no seed between 1 and M - 1 is. |
| `turbulence.py` `fractal_noise` 2 | `zeros_like(None)` | A 0-d zero, which broadcasts to the same sums; the alpha is cast to bytes either way. |
| `solve/page.py` `_bled` 9, 13, 16, 20, 85, 90, 95, 100 | `< REACH` to `<= REACH` | An edge on the margin is within float noise of it; one that is not is a gutter or more away, never exactly a hundredth. |
| `solve/page.py` `_bled` 97 | every corner not on the top moved to the bottom line | A slanted tier's corners all lie on its top or its bottom edge. |
| `geometry.py` `border` 16 | `range(4)` to `range(5)` | A panel whose border is drawn open has a side open and a side kept, so a start is found before the fifth. |
| `geometry.py` `border` 22, 38 | the current line `None` instead of empty | `current or [...]` and `if current` read both as empty. |

**`paths`** -- the scheduled run `50801750862` left 24 survivors; `tests/test_paths_mutants.py`
kills 17, and run `50922530633` measured the leg at 7 survivors of 1,041. Lettering grew past that
measure, and run [`52016442262`](https://github.com/creatoan/scenet/actions/runs/52016442262) found
96.8%, 39 survivors of 1,205. `tests/test_paths_leg_mutants.py` kills 28
([#579](https://github.com/creatoan/scenet/issues/579)). These 11 are accepted, numbered as in that
run:

| Mutant | Change | Why it cannot change an output |
|---|---|---|
| `draw_lettering` 13, 16, 17; `missing_glyphs` 11, 14, 15 | `zip(text.text, text.faces, strict=True)` not strict | `Styled` refuses a text and faces of two lengths as it is built. |
| `_toml_fault` 5 | the pattern without `re.DOTALL` | Every message of `tomllib` is one line: what it quotes, it quotes as `repr` writes it. |
| `NamedFileError.__init__` 10, 13 | `rule=self.RULE` to `rule=None`, or dropped | The base class falls back to the class's own `RULE`, which is the value passed. |
| `missing_glyphs` 60 | the text passed as quoted for every entry | Only a spoken caption is lettered with marks its text does not hold; in any other, a mark that is missing is one the text holds, and is not said to be Scenet's. |
| `_lacking` 9 | `quoted or ""` to `quoted or "XXXX"` | Only read when `quoted` is not `None`, and the only characters tested against it are the two curly quotes, which `"XXXX"` does not hold either. |

### Past `solve/` and `emit/`

`frontends/`, `core.py`, `ir.py` and `diagnostics.py` were mutated for the first time by
[`43410981157`](https://github.com/creatoan/scenet/actions/runs/43410981157)
([#345](https://github.com/creatoan/scenet/issues/345)). Two things kept mutants from
`ir.py` before a test could see them, and both are lessons for any module:

- **A decorated function is never mutated.** A pydantic validator is one, and the IR's
  checks -- every reference resolving, no ordering cycle, a page with room for its panels --
  were all in validators. Each validator now calls a plain function after its class, which
  holds the check and is mutated as usual; see the blind spot above.
- **A function that only runs at import runs before the mutant is chosen.** mutmut forks each
  mutant from a process that has imported everything, so `tag_by`, which builds a union's
  discriminator once as `ir.py` is imported, ran unmutated in every mutant's process: its 14
  mutants survived whatever the tests did. The closure it builds now calls `_tag_of`, which
  runs on every value a union validates. The mutants of `tag_by`'s own body are reached only
  by a test that calls it, as `tests/test_ir_checks.py` does
  ([#579](https://github.com/creatoan/scenet/issues/579)).

#### The definitive run

[`43478921809`](https://github.com/creatoan/scenet/actions/runs/43478921809) ran the six legs of these modules from nothing. `core`'s survivors are
numbered from a later run, below. Scenet YAML ([#352](https://github.com/creatoan/scenet/issues/352)) changed the other five, which were run from
nothing again: [`43597307790`](https://github.com/creatoan/scenet/actions/runs/43597307790) numbers the survivors of `frontends/common` and `diagnostics`, and
[`43606025253`](https://github.com/creatoan/scenet/actions/runs/43606025253), on the commit that holds every test below, those of `frontends/yaml`
and `frontends/script`. Strict validation ([#353](https://github.com/creatoan/scenet/issues/353)) changed `ir.py` again, and
[`44133756281`](https://github.com/creatoan/scenet/actions/runs/44133756281) numbers its survivors, the same sixteen. Every survivor these runs left is in a table here: each is a change no output can show. Each mutant killed before it was also applied
by hand to see a test fail, on the way.

#### `core.py`

The first run, `43478921809`, left 5 survivors of 351 mutants, 98.6% killed, and
`tests/test_core_documents.py` killed what it could: the path and the rule a hand-edited picture
or puppet file is refused under when a Core is read back, the kind of Core a refusal names, a
Page Core's text beyond ASCII, an unknown actor's message, a tail aimed at the face of a puppet
with no mouth, and a monochrome copy of weather with no veil.

Panel Core format 2 ([#433](https://github.com/creatoan/scenet/issues/433)), the reader's refusals
and the upgrade from format 1 took the leg from 351 to 911 mutants, and it fell to 86.3% killed
(118 survivors and 5 that no test reached, measured locally on 2026-12-04 from nothing).
Nearly all were in what a refusal says and in the upgrade of format 1, which no test had held to
more than "it is refused" and "it reads". `tests/test_core_refusal_words.py` holds each refusal's
words, and `tests/test_core_upgrade.py` writes a compiled document as format 1 wrote it and holds
the upgrade to the original, face by face, and a damaged one to a refusal.
[`47449621112`](https://github.com/creatoan/scenet/actions/runs/47449621112) measured the leg
after the first: 96.6%, 26 survivors and the 5 no test reaches. Three of them, in
`_shipped_where_unnamed`, were on lines a damaged run takes, and a test kills them since. Run
[`52003010349`](https://github.com/creatoan/scenet/actions/runs/52003010349) measured it at 96.5%
once parts were in the Core ([#682](https://github.com/creatoan/scenet/issues/682)): 39 survivors and
the 5 no test reaches, of 1,267. `tests/test_core_mutants.py` kills what it can of them
([#579](https://github.com/creatoan/scenet/issues/579)), calling the two functions that run only as
`core.py` is imported. The rest are accepted below, numbered from that run; the numbers shift when
the function they are in changes.

| Mutants | Change | Why it cannot change an output |
|---|---|---|
| `_written` 13 | `ensure_ascii=False` to `None` | `json.dumps` only asks whether it is true, and `None` is not. |
| `_upgrade_from_one` 3, 4 | the `format_version` the copy leaves out, misspelt | The next lines write `format_version` whatever the copy held. |
| `_set_as_it_was` 32, 34 | the default of `item.get("italic", ...)` | `bool(None)` is `False`, the default it replaces; and `get("italic", )` is `get("italic")`. |
| `_read_back` 45, 47 | the default of `"$defs"` | A model's JSON Schema always has `$defs`, so the default is never used. |
| `_read_back` 98, 99 | the `stacklevel` of the newer-minor warning | It points at the line that read the document, which `tests/test_core_refusal_words.py` holds -- but in mutmut's tree every mutated function is called through a trampoline, one frame more, so the test is skipped there (`counts_stack_frames`). |
| `_depth` 2 | the start of the count, 0 to 1 | Only compared with `DEEPEST`, and a scalar is 1 deep at most. |
| `_resolved` 8, 13, 14 | `rsplit("/", 1)[-1]` with no limit, with 2, or indexed by `+1` | A `$ref` is `#/$defs/Name`: split any of these ways, the last part is the name. |
| `_mistyped` 81, 82, 83 | the default of `_JSON_TYPES.get(kind, kind)` | Every JSON Schema type is in the table, so the default is never used. |
| `_mistyped` 24 | `_mistagged` asked even when a branch is possible | The object branches of a union are all tagged by the same key, so a value one of them could be has a tag that is a string, and there is nothing to say. |
| `_check_runs` 7, 10, 11; `_check_setting` 6, 9, 10 | `zip(..., strict=True)` not strict | The two lengths are compared just above. |
| `_counted` 37 | the book's pages counted as `None` | What stands for the pages is three levels deep, far under `DEEPEST`. |
| `BookCore.digests` 9 | the value a digest is stored with | The mapping is read for its keys alone. |

#### What holds the rest

Most survivors of the other three modules were what a refusal or a finding says -- its
message, its rule, its path, the file it names, where it points -- or what a front end reads
on the way to a Core. Two goldens hold all of that for every document of the gallery, the rule
corpus and `tests/finding_corpus/`; see [Golden outputs](#golden-outputs). The finding corpus
holds a document for each way of reaching a refusal that no other document took: a fault
inherited over a panel, a default no panel overrides, a script's every refusal, a file that is
not what it is named. What no document can reach -- an IR check the front ends always refuse
first, a page's room to the unit, the words a script is read by -- has a test of its own:
`tests/test_page_room.py`, `tests/test_ir_checks.py`, `tests/test_diagnostics_library.py`,
`tests/test_locating.py`, `tests/test_summaries.py` and `tests/test_script_words.py`.

Checking with a library of one puppet the shipped one lacks, which
`tests/test_diagnostics_library.py` does at every step, found a bug: a puppet that draws
nothing but a face crashed balloon placement. It is fixed in `solve/speakers.py`.

Twelve `locate(text, path) or locate(text, prefix) or DOCUMENT_START` in `diagnostics.py` were
two lookups where one decides: `locate` is `None` only for text that does not compose, and then
no path in it is found. The second lookup is gone, and with it a dozen mutants no test could
see.

#### `ir.py`

812 mutants and 16 survivors, 98.0% killed, numbered from run `45425131503` (batch B): the same
survivors as before it, the cycle check now `_check_no_cycle` for both orders.

Since [#369](https://github.com/creatoan/scenet/issues/369) the checks across a panel's
fields collect every fault rather than raise the first: `_check_references_resolve`, `_check_no_cycle` and `_check_figures` are now
`_reference_faults`, `_cycles` and `_figure_faults`. Three rows went with them: the
`continue` after an off-panel voice is now a condition, a cycle's culprit is read without a
fallback, and with a mixed cast no longer stopping the check, a relation may name no figure,
which `test_staging_between_two_puppets_beside_a_figure_stages_no_figure` now kills. These
rows are reasoned from the code, not measured: a mutation run renumbers them and may find
others.

| Mutants | Change | Why it cannot change an output |
|---|---|---|
| `_said` 3, 5; `_check_backdrop` 21, 24 | the refusal's `rule` as `None`, or left out | `invalid-field` is the rule a `RuleViolationError` has when none is given, and the one these two name. |
| `_names_a_puppet_or_a_figure` 23, 28 | the title of the error a wrap validator raises | pydantic re-raises it under the model's own title. |
| `_cycles` 11 | a finished node marked `None` | Every test of a node's colour reads `None` as it reads `_DONE`: not unvisited, not on the stack. |
| `check_placements` 34 | where a placement was first seen, kept as `None` | Only whether a panel was placed is read, never where. |

#### `diagnostics.py`

`diagnostics.py` measured 94.3%, under its 96% ([#579](https://github.com/creatoan/scenet/issues/579), run `50801750862`: 174 survivors of 3,039). Most were what only shows with two faults at once, or a fault above the one looked at: what a reduction remembers, which line a finding of a comic script is put at once a cue above it is cut, a picture inherited through `@over:`, the file, folder and library a `deep` check hands the compiler, and a syntax with no check of its own. `tests/test_diagnostics_mutants.py` states each. One survivor was a bug: `check` put a script's `missing-glyph` finding on an earlier cue when another fault had cut one, fixed with its own test in `tests/test_script_salvage.py`.

Findings as data ([#372](https://github.com/creatoan/scenet/issues/372)) and the checks that came with it brought the leg to 95.9%, under its 96% again (run [`52745522086`](https://github.com/creatoan/scenet/actions/runs/52745522086): 134 survivors of 3,260). `tests/test_diagnostics_survivors.py` kills 48 of them: the font, the root and the library a check is given, reaching every stage that reads them, and what is said of a panel once something was cut from it.

The survivors left are accepted below, numbered from run [`52745522086`](https://github.com/creatoan/scenet/actions/runs/52745522086).

| Mutants | Change | Why it cannot change an output |
|---|---|---|
| `rule_named` 4, 8, 9, 10 | the type `cast` is told | `typing.cast` returns its value and reads no type. |
| `_nearest` 8, 10 | the walk up a path ends one step later, or takes two at a time | `locate` gives the deepest node it reaches, so the first try answers for every text that composes, and no try answers for one that does not. |
| `_diagnose_setting` 4, 8 to 11; `_diagnose_figures` 15, 19 to 22 | the place `load_image` puts in its error | The first writes the finding's path itself, and the second drops the error: `image-file` has said it. |
| `_diagnose_script_letters` 41 | the rule of the finding handed to `read_back` as `None` | It asks a rule only whether it is `unknown-actor` or `limit`, and the finding reported has its own. |
| `_Reduced.__init__` 8 | the panel as written starts as `None` | `normalised` sets it before anything reads it. |
| `_Reduced._finding` 12, 18 | what a finding allows left out; its rule not given to `pointed_at` | Only the script's override is handed what a finding allows. Only an unknown key is pointed at elsewhere, and neither normalising nor validation raises one here: the parsers do. |
| `_Reduced.normalised` 6 | the findings so far replaced | It is asked only when there are none. |
| `_Reduced.normalised` 17; `_diagnose_panel` 52 | a fault with no place cut all the same; a panel normalising gave up on validated anyway | Cutting the whole panel gives up on it too. What validating adds is about the panel as a whole, which is above what was deleted, so not said. |
| `_Reduced.validated` 56 | `later=False` to `None` | It is read as a truth value alone. |
| `_Reduced._reduced` 29 | a limit of another place kept beside the script's | The first validation says every other limit, or the place is above one deleted, so not said. |
| `_Reduced._as_written` 15, 18, 19 | `zip` not strict | `staged_at` gives one index for each relation kept. |
| `_Reduced.read_back` 17 | a finding that did not move located again | It is located where it was. |
| `_at_the_panels_masses` 49; `_scene_entries` 98; `_diagnose_script_setting` 44; `_diagnose_script_figures` 80; `_diagnose_script_lettering` 45; `_diagnose_script_cast` 58 | `source=source` left out of `dataclasses.replace` | The finding replaced is of that file already. |
| `_scene_entries` 97; `_diagnose_source` 70 | the panel left out of `dataclasses.replace` | `_diagnose_source` names every finding's panel last, and a finding whose path holds a panel's name has read it already. |
| `_diagnose_scene` 178, 179 | the path of a composition error with none | Every composition error is at the `over:` it is about. |
| `_diagnose_scene` 247 | a finding said not remembered | `_once_at_the_default` gives each once. |
| `_diagnose_scene` 264, 270; `_diagnose_script` 178, 184 | `compile_text` without the file | It is given the folder, and the finding names the file itself. A document that is JSON opens with `{`, and is read as JSON whatever its file is called. |
| `_diagnose_scene` 278, 279 | the path of a paged compile's error with none | An error raised compiling a panel is placed under it, and a page's own faults are found before. |
| `_scene_entries` 4, 11 | `if defaults` always true | Merging no defaults into a panel gives the panel. |
| `_scene_entries` 64; `_diagnose_source` 64 | a path inside another file read as the document's | No path inside a puppet file or a contract is a path the document's defaults hold, or one of its lists. |
| `_scene_entries` 111, 112, 113; `_salvaged` 46 | a finding about no default given its panel's name, or one in another file not given it | The name only merges findings of one rule, path and file: a panel holds one of a rule at a place, and a contract's or a puppet file's fault says the same for every panel that reads it. |
| `_diagnose_panel` 1; `_diagnose_source` 1; `_diagnose_script` 1 | `deep` defaults to true | Every caller passes it. |
| `_in_source_order` 9, 12, 13 | where a finding with no region is sorted | Lines and columns count from 1, so it still comes before every place, and two of them still tie. |
| `_diagnose_script` 9, 12 | the parser not told the file | The file only prefixes the text of its errors, which a finding leaves out. |
| `_diagnose_script` 99 | the script's text not passed | It is not read. |
| `_diagnose_script` 153 | `len(path) > 1` to `> 2` | A word count's path is `("script",)` or four steps long. |
| `_diagnose_script` 194, 200, 204 | the panel and line of a compile error with no panel, or none in it | A script's compile errors are its panels', each placed under its panel; a page's faults are refused as the script is read. |
| `_ScriptReduced.__init__` 2; `_salvaged` 6 | a script's front matter not passed | Only a finding that moves is located in it, and only a list's items move: a script's later findings are at none. |
| `_ScriptReduced._finding` 9 | a fault of the front matter not remembered | Each panel then finds it again, and `_once_at_the_default` makes one of them. |
| `_salvaged` 40 | a panel normalising gave up on validated anyway | What that adds is about the panel as a whole, which is above what was deleted, so not said. |
| `_script_front_matter` 6, 13 | an empty front matter written, or counted from `None` | Without front matter no finding is located in it; counting from `None` is counting from the start. |
| `_written_through` 5 | one more step up the `@over:` chain | A loop of `@over:` is refused before this is asked. |
| `_once_at_the_default` 21 | the value kept beside a key | Only the keys are read. |
| `_diagnose_script_setting` 10; `_diagnose_script_figures` 16; `_diagnose_script_lettering` 10 | the panel's findings not read back | The path of a picture, a font, a figure or a line's speaker has no list's item to move, for a line cut has another in its place; and a panel that lost one of them has none to report. |
| `_diagnose_script_setting` 36; `_diagnose_script_figures` 33, 45 | `continue` to `break` | A panel has one picture finding, and one contract or picture-less fault. |
| `_diagnose_script_figures` 48, 50 | a path's head read otherwise | A figure finding's path is under `cast`, `setting` or `script`, and only a script's second step is a number. |
| `_diagnose_by_parsing` 2 | the findings so far replaced | There are none yet. |
| `_diagnose_by_parsing` 24; `_findings_of` 5 | the file not given to an error's findings | An error raised during the check names its file already (`reading_within`). |

#### `frontends/`

After the diagnostics work of December ([#368](https://github.com/creatoan/scenet/issues/368), [#462](https://github.com/creatoan/scenet/issues/462), [#651](https://github.com/creatoan/scenet/issues/651)) `frontends/yaml` measured 98.4%, under its 99% ([#579](https://github.com/creatoan/scenet/issues/579), run `50801750862`). `tests/test_yaml_leg_mutants.py` kills its survivors: a list form's named items, an index one past the end of a list, a mark with no buffer or no name, a mark past the end of a document that ends in an `X`, a fault a scene's panel writes over a default, a fault in `page:`, and the rule and place of a panel's fault. Run `50900474308` measured it at 736 mutants and 0 survivors; the rows below that name `_as_written` 7, `locate` 5 and `syntax_error_region` 24 and 30 are gone, since a test kills each. `_validate_panels` 93 and 100 (`if defaults` always true) stay accepted. Of three more that survived a local run, a test now kills `_validate_panels` 120 and 125 (`rule=exc.rule` left out), and 132 (`source` passed as `None`) is accepted, since a `PanelSyntaxError` takes its file from its own `source`.

`frontends/common`: 760 mutants and 7 survivors, 99.1% killed. `frontends/yaml`: 539 mutants and 5 survivors, 99.1% killed.
Both measured by batch B's run `45503879757`, which numbers their rows; batch B's own are in its table.
`frontends/yaml` and `frontends/script` were measured again by run `49129804051`, which numbers the rows below: 641 mutants and 6 survivors, 99.1% killed, and 2,568 mutants and 63 survivors, 97.5% killed.
`frontends/script`: 2,312 mutants and 58 survivors, 97.5% killed. From run `44802722199`;
`_panel_casts` 56 is killed since ([#357](https://github.com/creatoan/scenet/issues/357)). Batch B measured
`frontends/script` again, by run `45531607316`, which numbers its rows below: 2,551 mutants and 62
survivors, 97.6% killed; five of them are the batch's own, in its table.

| Mutants | Change | Why it cannot change an output |
|---|---|---|
| `_merge_misspellings` 60, 63 | `n=1` left out, or 2 | Only the first match is read, and `get_close_matches` puts the best first. |
| `_validate_panels` 93, 100 | `if defaults` always true | Merging no defaults into a panel gives the panel. |
| `_PanelDraft.line_of` 5, 6, 7, 15 | a fault's event index read otherwise | No fault of a script panel is at `("script",)`, at `("script", i)` or past its last event. |
| `_PanelDraft.line_of` 19, 21 | `max(..., key=len)` without its key | The directives a fault falls under are prefixes of its path, so the longest is also the greatest. |
| `_split_front_matter` 7, 19 | `count("\n", 0, ...)` from `None` | Counting from `None` is counting from the start. |
| `_split_front_matter` 68, 69 | the branch with no line | Every YAML error has a mark. |
| `_check_prose` 4 | words joined by `"XX XX"` | `unholdable` names the first character it cannot hold, and the join adds none. |
| `_recognisable` 7, 9 | `count=1` left out, or 2 | The heading pattern is anchored at the start, so it matches once at most. |
| `_read_page_heading` 30 | a note of `"XXXX"` | A note of `"XXXX"` is no count. |
| `_read_panel_heading` 37, 38 | `"CASE"` spelled otherwise | `_is_a_panel_label` only asks whether the keyword is `PANEL`. |
| `_Reader.__init__` 10, 11, 16 | a first value | A panel heading clears the cue and the speech, a page heading the count, before either is read. |
| `_Reader.heading` 7 | a page's line kept as `None` | A page's line is never read. |
| `_Reader.caption` 24 | `if speaker` always true | A missing speaker is `None` either way. |
| `_Reader.end_of_page` 3 | the page heading cleared to `""` | Every page heading sets it again before it is read. |
| `default_tiers` 2, 11 | the entry for one panel, or four, moved | The rows computed for one panel and for four are `[1]` and `[2, 2]`. |
| `_modifiers` 8 | `parentheticals or "XXXX"` | No parenthesis is found in `"XXXX"`. |
| `_unquoted` 3, 4 | `len(text) > 1` moved by one | A text of one or two characters that opens and closes with a quote has nothing inside to keep. |
| `_panel_casts` 2 | a panel before any PAGE heading looked up by page | Without pages, every panel is named by its label, which the lookup falls back to; with pages, a panel before the first is refused. |
| `_panel_casts` 14, 15, 19 | the line or page given to `_read_panel_heading` | The pre-scan reads only a heading's label, which neither decides. |
| `_panel_casts` 50 | `continue` to `break` after a `@cast:` that is not YAML | That panel is refused at that line when it is read, before any later panel is. |
| `_inherited_casts` 11, 14, 15 | `zip(..., strict=True)` relaxed | The names are made from the panels, one each. |
| `_inherited_casts` 22, 28 | a panel before any PAGE heading looked up by page | Without pages, every panel is named by its label, which the lookup falls back to; with pages, a panel before the first is refused. |
| `_read_script` 1 | `offset` defaults to 1 | Its one caller passes it. |
| `_camera_word` 40 | French words of more than four letters, not three | No French shot or angle is four letters long. |
| `parse_script_document` 202 | a panel's directives copied shallow, not deep | Nothing changes them once they are copied: validation has read them already, and every reader of the copy only reads it. |
| `_off_panel` 67, 69, 84, 86 | who leaves read otherwise, or a missing script defaulted | A voice nobody casts is in no relation but `looking_at`, which stays either way; a panel somebody leaves from off panel has a script. |
| `_over_target` 15, 16 | the composition error's path written otherwise | Only the name in the path is read. |
| `_composed` 17, 20, 21, 22, 25 | the composition error's path read otherwise | Every composition error is at `("panels", name, "over")`, and only the name in it is read. |
| `_composed` 37 | the branch with no line | Every `@over:` has a line. |
| `_first_fault` 18, 20 | `min` without its key | The faults are tuples that start with their line, so the first line is the least either way. |
| `_first_fault` 28, 29 | the branch with no path | Every fault of a panel's IR names a field. |

#### `compose.py` ([#579](https://github.com/creatoan/scenet/issues/579))

682 mutants and 8 survivors, 98.8% killed, after `tests/test_compose_mutants.py` killed nine of the sixteen the weekly run of 2026-12-21 left.

| Mutants | Change | Why it cannot change an output |
| --- | --- | --- |
| `on_their_side` 26, 28, 31, 32 | the default of a speaker's `at` read otherwise, or `""` for a non-mapping member replaced | A text that is not `"left..."` or `"right..."` -- `"None"`, `"XXXX"` -- names no side, as `""` does. |
| `_reader` 7 | `or` to `and` between `Union` and `UnionType` | On Python 3.14 the two are the same object, so the condition is unchanged; the test kills it on 3.12. |
| `_declared` 3 | `or` to `and` | A reader that is not a model has no keys from `_keys_of`, so the two conditions agree for every reader the walk passes. |
| `_walk` 3 | `via` starts as `""` | `via` is set by the first step before anything reads it. |
| `_walk` 18 | `and` to `or` | Only `PanelIR` has a `direction`, and it is only ever read in a collection at the scene's depth. |

After the diagnostics work of December ([#368](https://github.com/creatoan/scenet/issues/368), [#462](https://github.com/creatoan/scenet/issues/462), [#651](https://github.com/creatoan/scenet/issues/651)) `frontends/common` measured 95.1%, under its 99% ([#579](https://github.com/creatoan/scenet/issues/579), run `50801750862`). `tests/test_common_mutants.py` gives each rewrite of pydantic's error list its own inputs: a misspelt key and the missing one it was meant for, a key judged by the place it is written in, a coordinate beside a key it is near, the twenty keys listed, which limit a bound is, what replaced a retired key, and the order places are pruned in. Run `50900474308` measured the leg at 1,231 mutants and 7 survivors, 99.4% killed; the numbers below are that run's, and `_merge_misspellings` 53 and 56 above are 60 and 63 in it. The wording work of [#368](https://github.com/creatoan/scenet/issues/368) then renumbered `_name_what_replaced` 43 to 51, as run [`51797421154`](https://github.com/creatoan/scenet/actions/runs/51797421154) numbers it.

| Mutants | Change | Why it cannot change an output |
|---|---|---|
| `_say_unknown_keys` 87 | `place is not None` and `False`, for the suggestion | Where a coordinate or a size is refused the language has no key near it: no key of a cast member, an entry or a panel is within the edit distance `nearest` allows of `x`, `y`, `position`, `width` or `height`, so the nearest key is `None` either way. |
| `_limit_of` 7 | `key is not None` or `True` | A type that is no bound has no key, and `.get(None)` is `None`: the same answer as the branch it replaces. |
| `_limit_of` 37, 41 | the default of the last text step `None` or `"XXXX"`, not `""` | The default only picks a limit by name from a dict that has no such key, so each falls to `characters_per_text`. |
| `_name_what_replaced` 51 | `isinstance(within, str)` or `True` | `retired_key` answers `None` for a step that is no name, which is what the branch gave. |

A finding that names its panel ([#370](https://github.com/creatoan/scenet/issues/370)) took
`frontends/yaml` to 97.0%, under its 99% ([#579](https://github.com/creatoan/scenet/issues/579),
run [`51985411191`](https://github.com/creatoan/scenet/actions/runs/51985411191): 24 survivors of
807), and `tests/test_yaml_leg_mutants.py` killed 16. `positions.as_written`, which came after,
took it to 98.7% (run [`52777428033`](https://github.com/creatoan/scenet/actions/runs/52777428033):
11 survivors of 875). The same file kills 6 of them. The one a user could meet is `as_written` 13:
with it, `scenet check --deep` stops with a `StopIteration` where a note is about a member of the
shared cast and the panel lists a cast of its own. These 5 are accepted, numbered from that run, and
`_validate_panels` 93 and 100 above are 95 and 102 in it:

| Mutants | Change | Why it cannot change an output |
|---|---|---|
| `_validate_panels` 95, 102 | `if defaults` always true | Merging no defaults into a panel gives the panel. |
| `_validate_panels` 136 | a finding's file given as `None` | The error gives a finding that has no file its own, which is the document's. |
| `as_written` 8 | `and` as `or`: an item is looked for by name in what is no list, or by an index | An entry of a mapping is a pair of nodes and a character of a scalar is text, so neither is the item looked for; a name is never equal to an index. The step stays as given. |
| `as_written` 11 | a name no item answers to becomes `None`, not itself | `_step` finds no item under either, and the path given back is then read from `path`, not from the step. |

Errors placed where the wrong value is written ([#372](https://github.com/creatoan/scenet/issues/372))
took the leg to 97.3% (run [`53176835039`](https://github.com/creatoan/scenet/actions/runs/53176835039):
27 survivors of 1,017). `tests/test_yaml_leg_mutants.py` kills 12 of them: the panel a fault is named
by, the key an error's finding says was meant, the file of a `panels:` that is no panels. Seven more
went with code that decided nothing: a step into a list in `_written_down_to`, a start below zero in
`writer`, and the two `if defaults` of `_validate_panels`, 95 and 102 above. These 8 are accepted,
numbered as in run
[`53198814190`](https://github.com/creatoan/scenet/actions/runs/53198814190), which measured 99.2%
(8 survivors of 1,007). The last three are 8, 11 and 136 of the table above:

| Mutants | Change | Why it cannot change an output |
|---|---|---|
| `Origins.where` 11 | the panel's name read at index 1, not last | A panel is at `("panels", name)`, or at `()`, which the line before has answered: its second step is its last. |
| `Origins.where` 17 | the steps before the name taken as the first one, not all but the last | The same two steps: the first is all but the last. |
| `_written_down_to` 2 | `whole` starts as `None`, not `False` | The first step sets it, and a path with no step gives `True` without reading it. |
| `_written_down_to` 14 | `continue` as `break` after a step to a key | That step is always the last of its path. |
| `_written_down_to` 15 | a path written to its end does not say it is whole | The search then goes on to the panels below, and none can write more of the path than all of it. The nearer panel wins a tie. |
| `as_written` 8 | `and` as `or` | As above. |
| `as_written` 11 | a name no item answers to becomes `None` | As above. |
| `_validate_panels` 150 | a finding's file given as `None` | As 136 above. |

#### `safe_yaml.py`

The diagnostics work of December ([#368](https://github.com/creatoan/scenet/issues/368), [#462](https://github.com/creatoan/scenet/issues/462), [#651](https://github.com/creatoan/scenet/issues/651)) grew the module's hints from 628 mutants to about 1,550, and `safe_yaml` measured 83.2%, under its 89% ([#579](https://github.com/creatoan/scenet/issues/579), run `50801750862`: 259 survivors). The substring checks of `tests/test_safe_yaml.py` let a hint's code change without its words changing, so three files now hold it:

- `tests/test_safe_yaml_messages.py`: the whole message of every document of the gallery, and of 37 documents a search for mistakes found, each one a place where a change to a hint's code changes its words and the gallery did not.
- `tests/test_safe_yaml_mutants.py`: `_open_bracket` on text that tells each of its conditions apart, what a character joins (`_continues`), the text around a mark, a tab, a tag, a number YAML 1.1 read otherwise, the order a document is dumped in.

Run `50900474308` measured the leg at 1,579 mutants and 88 survivors, 94.4% killed (16 more timed out and count as kills); the numbers below are that run's. 30 survivors are accepted:

| Mutants | Change | Why it cannot change an output |
|---|---|---|
| `_as_decimal` 11 | `replace("_", "")` to `replace("XX_XX", "")` | `int(digits, base)` accepts underscores between digits. |
| `_as_decimal` 73, 84 | `lstrip("0")` or the octal digits wrapped in `XX` | `lstrip("XX0XX")` strips the same zeros, and `whole` holds digits only, so the wider set tests the same. |
| `compose_node` 2, 3 | the parent or the index lost | Both go to `descend_resolver`, which does nothing where no path resolver is declared. |
| `_AsWritten.__init__` 16 | `sort_keys=None` | `None` is as false as `False`. |
| `_written_out` 17, 19 | `"unicode_escape"` or `"ascii"` in capitals | Python's codec names are not case-sensitive. |
| `_stray_quote` 15, `_quoted_value_end` 11, `_open_bracket` 25, 57, 84, 96 | a string of one character's candidates wrapped in `XX` | `char in "XX \tXX"` is true of the same single characters as `char in " \t"`. |
| `_open_bracket` 7, 53 | `quote` is `None`, not `""` | Both are false. |
| `_open_bracket` 28 | `if index` always true | At index 0 `text[-1:0]` is `""`, the same as the branch it replaces. |
| `_parser_message` 6, 12, 19, 25; `_indentation_hint` 6, 22, 25, 28; `_reads_past` 7 | the default of a `getattr` on an error's `context`, `problem` or `problem_mark` | `MarkedYAMLError` sets each in its constructor, so the default is never read. |

The other 58 are not triaged: `_colon_parts` 16, `_indentation_hint` 11, `_stray_quote` 6, `_colon_hint` 3, `_open_bracket` 39 and 52, and 20 in the small helpers around them (`_after`, `_closer_hint`, `_holds_a_mapping`, `_block_end_hint`, `_parser_message` 13, 26 and 77, and the scanner's tab message). The leg is held by its threshold, 89, with five points of margin.

### Batch B: the last breaking changes

Batch B of [#343](https://github.com/creatoan/scenet/issues/343) -- [#361](https://github.com/creatoan/scenet/issues/361), [#356](https://github.com/creatoan/scenet/issues/356), [#354](https://github.com/creatoan/scenet/issues/354), [#364](https://github.com/creatoan/scenet/issues/364), [#363](https://github.com/creatoan/scenet/issues/363), [#375](https://github.com/creatoan/scenet/issues/375), [#360](https://github.com/creatoan/scenet/issues/360), one pull request each, stacked -- changed `ir.py`,
`diagnostics.py` and `frontends/`, and wrote `compose.py`'s lowering, `limits.py` and
`safe_json.py`, which had no leg and have one each since. The top of the stack was mutated
once, every leg it changed and every other module it touched as a path run, and each survivor
was traced to the pull request that wrote its line and killed there or accepted below. Each
kill was applied by hand to see its test fail.

| Run | What |
|---|---|
| [`45379813474`](https://github.com/creatoan/scenet/actions/runs/45379813474)–[`45379933991`](https://github.com/creatoan/scenet/actions/runs/45379933991) | the first: the five changed legs, `solve/page`, `solve/staging`, and `compose.py`, `limits.py`, `safe_json.py` as paths |
| [`45394991587`](https://github.com/creatoan/scenet/actions/runs/45394991587)–[`45395131380`](https://github.com/creatoan/scenet/actions/runs/45395131380) | the touched modules with no leg, as paths ([#518](https://github.com/creatoan/scenet/issues/518)) |
| [`45425131503`](https://github.com/creatoan/scenet/actions/runs/45425131503) | after triage: numbers `ir` |
| [`45503879757`](https://github.com/creatoan/scenet/actions/runs/45503879757) | numbers `frontends/common`, `frontends/yaml` and `compose` |
| [`45525866827`](https://github.com/creatoan/scenet/actions/runs/45525866827) | numbers `limits` |
| [`45531607316`](https://github.com/creatoan/scenet/actions/runs/45531607316) | numbers `frontends/script` |
| [`45907199603`](https://github.com/creatoan/scenet/actions/runs/45907199603) | numbers `limits`, on the stack rebased onto batch F |

What the runs found beyond a missing assertion:

- **Two gaps between the schemas and `scenet check`**, both on main before the batch, found by
  the Hypothesis job of a mutation run: a scene default that every panel overrides was never
  checked, and the schemas did not say a mark is listed once.
- **A comic-script panel `@over:` a panel of its page was blamed on the front matter** in a
  script with pages: the check looked `@over: 1` up as written, not as panel `2-1`. On main
  before the batch too.
- **Reading JSON took the square of its length**: each mark counted the line breaks from the
  start. A mark counts from the last one now.
- **The YAML writer wrote the text `"1"` or `"true"` bare**, and it read back as a number or a
  flag, so converting a document could change what it says.
- **Three more of the blind spots above**: what reads each value for its nulls answers from
  `compose._keys`'s cache, and is tested directly; the strict schemas' tests built both as the
  module was imported, and nothing held their output, which `tests/golden/strict/` holds now;
  and `safe_yaml._FastLoader` is built at import, and is tested where it is built.
- **A test that reads the source**, `test_line_endings`, failed the clean run of the first run
  that mutated `cli.py`; it is skipped in the mutants tree now.
- **Code no input reaches**, gone: a second lookup in `locate`, `_drawn`'s guard against a loop
  `_composed` refuses first, two branches of the JSON reader, a prefix no default's fault
  carries.

`schema.py` has a leg since [#518](https://github.com/creatoan/scenet/issues/518): of its 193
survivors, the 128 in the batch's code were each applied by hand and leave both strict
schemas byte for byte as they are -- branches for shapes the language does not have, a `oneOf`
or an `enum` with no `type`, and defaults never read. The survivors the new legs started with
are [#520](https://github.com/creatoan/scenet/issues/520)'s.

Accepted, by what makes them equivalent, numbered from the run that numbers their leg:

| Mutants | Change | Why it cannot change an output |
|---|---|---|
| `_limit_of` 7, 37, 39, 41 | a bound's key or a location's last name read with another default | A bound error always carries its key, and a location always holds a field's name. |
| `_name_what_replaced` 42 | an unknown key's place always read as text | `RETIRED_KEYS` holds no number, so an index finds nothing either way. |
| `_on_their_side` 26, 28, 31, 32 | a member's `at` read with another default | A default that names no side reads as one that names none. |
| `_reader` 7 | `or` to `and` between the two unions | On Python 3.14, where the legs run, `typing.Union` and `types.UnionType` are one object. |
| `Lowered.where` 7 | paths of one step not looked up | Every written path is at least two steps: a collection and a name. |
| `_drawn` 46, 47, 48 | the middle word of a staging sentence drawn too | It is a predicate, and the words of a staging sentence are reserved: no member is named one. |
| `_drawn` 55, `parse_script_document` 206 | `@over:` resolved without the panel's own name | The name only refuses a panel over itself, which `_composed` has refused first. |
| `_Reader.mark` 5 | counting again from the start at the last mark | It gives the same line and the same line start. |
| `_Reader._bad_string` 10, 27, 32, 33 | an escape read one character longer, or `\u` skipped two characters | An escape's message reads two characters; the four digits of `\u` are no fault. |
| `_Reader._bad_string` 54 | the unclosed string's mark at `None` | `mark(None)` is the mark where reading is. |
| `_dump_scalar` 5 | `allow_nan=None` | `None` is false, as `False` is. |
| `_text` 9 | `ensure_ascii=None` | `None` is false, as `False` is. |

### mutmut 3.10

mutmut 3.10.0 makes more mutants of code that has not changed: a condition forced true with
`or True`, a keyword argument set to `None` or left out. And the code of
[#554](https://github.com/creatoan/scenet/issues/554), [#555](https://github.com/creatoan/scenet/issues/555)
and [#575](https://github.com/creatoan/scenet/issues/575) had not been through its legs yet.
Five legs fell below their threshold in the scheduled run
[`47869114320`](https://github.com/creatoan/scenet/actions/runs/47869114320)
([#579](https://github.com/creatoan/scenet/issues/579)). No threshold was lowered.

Most new survivors were missing assertions: an error that lost its file, its rule, its panel
or its message, a read that went past its bound, a line one past the end. They are killed by
tests in `tests/test_list_form.py`, `tests/test_locating.py`,
`tests/test_findings_name_their_panel.py`, `tests/test_document_ir.py`,
`tests/test_yaml_front.py`, `tests/test_compose.py`, `tests/test_no_cast.py` and
`tests/test_paths_contract.py`. Two equivalent mutants of `expand_place` went with the
argument they changed: it no longer passes `rule="invalid-field"`, which is the error's
default rule anyway. The rest are accepted below, numbered from run [`48151568615`](https://github.com/creatoan/scenet/actions/runs/48151568615), which measured
`frontends/script`, `frontends/common`, `frontends/yaml` and `paths` again. It also renumbered
three rows above, which give the new numbers: `_validate_panels` 92 and 99 are 93 and 100, and
`parse_script_document` 200 and 204 are 202 and 206.

`safe_json.py` measured 96.4%, under its 98% ([#579](https://github.com/creatoan/scenet/issues/579),
run `50801750862`). `tests/test_safe_json_mutants.py` holds a mark put between the two characters
of a CRLF, and that each member is read once. Run [`51483806587`](https://github.com/creatoan/scenet/actions/runs/51483806587)
numbers the leg: 474 of 482 killed, timeouts included (98.3%), and the eight survivors are the
ones accepted above.

`_Reader.mapping` 55 and `_Reader.sequence` 33 each send the reader back after a comma, to read
for ever. Under the leg's 3 GiB cap the growing list ends in a `MemoryError` inside mutmut's
audit hook, which mutmut records as suspicious, not as killed. mutmut runs a mutant's tests
quickest first and stops at the first failure, so the quickest tests of the reader take the
fixture `reader_that_ends` of `tests/conftest.py`, which fails a reader that went back before it
fills memory. A new test of the reader as quick as those takes it too.

| Mutants | Change | Why it cannot change an output |
|---|---|---|
| `_check_direction` 12 | `rule="invalid-field"` set to `None` | `_front_matter_fault` builds the error with `rule=None`, and `invalid-field` is a script error's rule when none is given. Leaving the argument out is no survivor: `_front_matter_fault` requires it. |
| `NamedFileError.__init__` 10, 13 | `rule=self.RULE` set to `None` or left out | A rule not given is the class's `RULE`. |
| `_read_up_to` 8 | the first read one byte longer | Only a file that holds more than its size reads past it, and that one is read on to the bound either way. |
| `_read_up_to` 9 | `len(first) <= size` to `<` | A file exactly its size then asks for one more chunk, gets none and stops with the same bytes. |
| `_read_up_to` 12 | `held < most` to `<=` | At the bound the next read asks for nothing, gets nothing and stops. |

### Exploring with fresh seeds

The same workflow's second job runs the property tests under the `explore` profile: random
seeds, 300 examples each. A failure prints the shrunk document and a `@reproduce_failure`
line. Pin the document as an `@example(...)` on the property, so the fixed run covers it from
then on, and fix the bug in its own pull request.
