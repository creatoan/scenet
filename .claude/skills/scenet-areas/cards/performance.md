# Card: performance

**Normative:** AGENTS.md ("Non-negotiables"), `docs/maintainer/testing.md` (memory and time on
untrusted input), `docs/reference/cli.md` (the byte-identical promise).
**Files:** wherever the profile points. The usual suspects: `src/scenet/solve/` (candidate loops,
`solve/text.py` line breaking), `src/scenet/lettering.py` (font measurement), `src/scenet/images.py`,
`src/scenet/emit/` (`emit/turbulence.py`, `emit/pdf_fonts.py`), `src/scenet/core.py`,
`src/scenet/safe_json.py`, `src/scenet/safe_yaml.py`, `src/scenet/cli.py` and `src/scenet/mcp.py`
(import time).
**Risk:** normal for a change outside `solve/`, `core.py` and `limits.py`; risky inside them (a
reviewer after; the solver card applies). Sonnet/high, Opus/high for the solver or text
measurement. The audit itself is the read-only `scenet-performance` agent; a session applying one
of its findings starts from the finding's brief.

## Measure before and after
A speed change with no number is a refactor with risk. Take the same measurement on `main` and on
the branch, in the same session, on the same machine, and put both in the PR body with the
command, the Python version and the repeats (best or median of at least 5, after a warm-up).
Use scratch space for every output (`mktemp -d`), never the tree.
- CPU: `python -m cProfile -o "$d/p.prof" ...` read with `pstats`, and a `time.perf_counter` loop
  over `examples/gallery` or the input the finding names.
- Import and startup: `python -X importtime -c "import scenet.cli"` and a cold `scenet check`.
- Memory: `tracemalloc` peak around one build, in a separate run from the timing (it slows
  the code down several times).
- Scaling: two or three input sizes, so the PR states the slope, not one point.
A gain inside the spread of your own repeats, or under about 5%, is noise: do not open the PR.

## Invariants
- **Byte-identical output.** Goldens never move for a speed change. If `uv run python
  scripts/update_golden.py --check` says a golden moved, the change is wrong, or it is not a speed
  change: stop and report. Floating-point order of operations, rounding and number formatting
  change bytes, so a "pure" reordering of a sum is not safe.
- **Determinism.** No reliance on dict or set order that insertion does not give, no wall clock,
  no unseeded randomness. A cache must not make the output depend on what was built earlier in
  the same process.
- **Tiers stay separate.** The frontend never computes coordinates, the solver never sees artwork,
  the emitter never makes layout decisions. A cache shared between tiers is a coupling.
- **Types and floor.** `ty` and basedpyright stay clean, Python 3.12 is the floor, and no
  `from __future__ import annotations`. Self- and forward-references stay quoted.
- **Untrusted-input bounds do not weaken.** Documents, Cores, fonts, pictures and MCP folders are
  untrusted. Timeouts, size and depth ceilings (`src/scenet/limits.py`) and read bounds stay
  as they are; a faster path that skips a check is a regression. `tests/test_safe_yaml.py`
  (`TestTimeOnUntrustedText`) shows how time on hostile input is held.
- **No new runtime dependency** without saying so in the PR, with its size and licence question.

## The usual safe wins, and their traps
- **Caching a pure function** (`functools.cache`, `lru_cache`). Only if its arguments are hashable
  and immutable, its result is never mutated by a caller, and the cache has a bound
  (`maxsize=`): the code already does this (`solve/text.py`, `emit/turbulence.py`). An unbounded
  `@cache` on a key an attacker chooses is a memory leak. A cache keyed on an object's identity,
  or on something that differs per build, breaks determinism or never hits. Tests that count calls
  must clear it (`cache_clear()`).
- **Lazy imports.** Worth it only when the common command never needs the module (the MCP stack,
  `watchfiles`, a PDF or picture path). The trap is a module whose import registers something
  (a pydantic model, a table, a plugin): deferring it changes when that happens, and a type
  annotation resolved at runtime by pydantic needs the name at class creation. Show the
  `-X importtime` numbers, and keep the import visible to `ty` (`TYPE_CHECKING` for annotations).
- **`__slots__` and frozen dataclasses.** Fine for the plain value objects the code already
  declares this way (`findings.py`, `lettering.py`, `limits.py`). Not for a pydantic model: it
  does not take `__slots__` as a dataclass does, and rebuilding models by hand to skip validation (`model_construct`)
  skips the checks that make untrusted data safe.
- **Hoisting and re-use.** Compile a `re` once at module level, build a lookup `dict` or `set`
  once instead of scanning a list, measure a string once, join once. The trap is a `set` you then
  iterate to build output: sort it, or keep a list beside it.
- **Generators against lists.** A generator walked twice, or one whose consumer needs `len` or
  the order after a mutation, is a bug. Check each caller.
- **Process or thread pools for a batch.** Threads do nothing for pure-Python work under the GIL;
  a process pool costs a start per worker (spawn on Windows and macOS) and memory per worker, and
  the order of results must still be the input's order.
- **Windows and recursion.** A recursive walk that is fine on Linux can hit the recursion limit
  or a smaller thread stack elsewhere, and under Pyodide: the code walks untrusted trees without
  recursion on purpose (`src/scenet/core.py`, `src/scenet/safe_yaml.py`), so do not turn that
  into recursion for brevity. Paths in output stay relative and use `/`.

## Before pushing
`uv run python scripts/prepush.py`, which runs the goldens and the suite on the lowest and latest
dependencies, and `uv run python scripts/update_golden.py --check`. Say in the PR body which of
the numbers above you took, with the commands, and name the files that were not run.

## Public API
`scenet.__all__`, the CLI, the MCP tools and the Core format are public. A change that keeps them
is an ordinary PR. A change to them, even a backward-compatible one, goes to the maintainer first,
with the measured gain, the command that measured it, and what a user would have to change; it is
not applied on the strength of an estimate.
