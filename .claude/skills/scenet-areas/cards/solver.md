# Card: solver

**Normative:** CLAUDE.md ("Design constraints worth knowing"), `docs/reference/shot_types.md`,
`docs/explanation/prior_art.md`.
**Files:** `src/scenet/solve/`, `src/scenet/compose.py`, `src/scenet/geom.py`, and the property
tests in `tests/properties/`.
**Risk:** always risky: the architect before, a reviewer after. Opus/high.

## Invariants
- The solver sees a geometric contract only: boxes, anchors, exclusion polygons, gaze vectors.
  Never artwork.
- Cassowary is linear. Any "A or B" (non-overlap, ordering) is resolved in the frontend before the
  solver sees it. A new construct that brings a disjunction back is a frontend change.
- Reading order is a hard constraint; `direction: rtl` mirrors what reading decides and nothing
  else. The scene is never mirrored.
- Shot types are a crop landmark plus a headroom fraction in head-height units, not a percentage
  of the panel (`docs/reference/shot_types.md` is normative).
- Choices between candidates are made by `solve/choice.py`: a later candidate wins only if it is
  cheaper by more than `QUANTUM`, and a tie goes to the candidate tried first, so the order a
  generator produces candidates in is part of the layout. A new choice point goes through
  `cheapest` and says what its order is. Which candidates are legal at all is decided by the
  geometry's own predicates, which that module does not quantise.
- Output must not depend on the platform's maths library or on dependency versions: the goldens
  are compared on the lowest and the newest versions the ranges allow, and under Pyodide.

## Before pushing
`uv run python scripts/prepush.py`, which runs the suite, the fuzz run and the goldens on the
lowest and latest dependencies. `uv run python scripts/update_golden.py --check` says whether a
golden is stale; `uv run python scripts/dependency_ranges.py lowest` and `latest` compile the
gallery on each end of the ranges.

## Traps
- A refactor that only reorders candidates still moves goldens.
- A tight wall-clock limit in a test flakes on CI runners. Assert on counts or structure when they
  can express the property; otherwise use a wide cap plus a same-process size ratio, as in
  `TestTimeOnUntrustedText` (`tests/test_safe_yaml.py`).
- Line breaking is in `solve/text.py`; a caption that is quadratic or worse in its length is a
  bug the fuzz run finds.
