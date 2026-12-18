# Card: testing and mutation

**Normative:** `docs/maintainer/testing.md` (the layers, mutation testing, scores and thresholds,
triage, accepted survivors), `docs/maintainer/index.md` ("Before you push"),
`tests/under_mutmut.py`, `.github/workflows/mutation.yml`.

## What breaks only in the mutants tree
The required *Mutation clean run* (four shards) runs the suite in a copy of the tree where every
mutated file is rewritten.
- A test that reads the package's source text (a whole-file comparison, `inspect.getsource`) reads
  the rewrite: mark it `reads_the_source`.
- A test that keeps a child process speaking over pipes loses it there:
  `needs_a_clean_child_process`.
- A thread or child process a test leaves running makes later tests fail to start one under the
  memory cap. Run the changed tests with `SCENET_LEAK_CHECK=1`.
- Reading a file with `read(limit + 1)` reserves the whole limit; bounded reads use the file's size.
- Non-ASCII or escaped characters in hand-given parametrize ids make mutmut mark every mutant
  suspicious. Use `tests/plain_ids.py`.
- A file the tests read that `also_copy` in `pyproject.toml` does not list is missing there.

`scripts/pitfalls.py` finds the first two statically, and `scripts/prepush.py --fast` runs mutmut's
clean run on the changed test files alone. For `core`, `compose`, `solve` or `emit`, use `--full`.

## Survivors (a task of its own)
Start from the run's `survivors.diff` artifact. Kill each survivor with a test that states a
behaviour, or accept it under "Accepted survivors" in `docs/maintainer/testing.md` with the
reason (an equivalent mutant, defensive code). Report the leg's new score with the run id.

## Thresholds
A leg's threshold is in `scripts/mutation.py` (`LEGS`) and in the table of "Scores and thresholds".
A new leg's threshold is its measured score rounded down to a whole percent. **Never lower an
existing threshold without the maintainer's explicit go**: propose the number in the report, and
do not change `mutation.yml` or `scripts/mutation.py` to make a run green.

## Other suite rules
Tests first. Golden outputs, the reference as a contract, examples a reader can paste, and
properties are separate layers (`docs/maintainer/testing.md`). A failing property prints its
document; replay it as the guide says. No absolute paths. A timing assertion is allowed only to catch a blow-up
(a quadratic loop): a wide absolute cap several times above the worst measured run, plus a ratio
between two input sizes measured in the same process, gc off, its worst ratio proved under
parallel load (`TestTimeOnUntrustedText` in `tests/test_safe_yaml.py`). A tight bound in seconds,
or one near the measured time, is forbidden; so is any timing test that fails once then passes.
