# Card: Core format

**Normative:** `docs/reference/panel_core.md`, CLAUDE.md ("Pipeline"), the published schema.
**Files:** `src/scenet/core.py`, `src/scenet/schema.py`, `src/scenet/emit/` (the consumers),
`tests/golden/core/` (every gallery Core), `tests/test_core_format.py`,
`tests/test_core_schema.py`, `tests/test_core_upgrade.py`, `tests/test_core_hostile.py`.
**Risk:** always risky: a reviewer before merge, and the architect before any format change.

## Invariants
- The tiers stay separate. The Core is resolved and numeric; emitters look things up and never make
  layout decisions (lettering positions live in the Core).
- Every Core names its format (`CORE_FORMAT_VERSION` in `core.py`, currently `2.0`). A reader
  refuses a major it does not know, and reads a newer minor of its own major, leaving out what it
  cannot interpret and saying so. A change to what a Core holds is a format decision: minor or
  major, with an upgrade path from the previous format (see `_upgrade_from_one` in `core.py`), and
  the schema and the reader updated together so they agree on every type and path.
- A hand-edited Core is untrusted input: no markup or PDF syntax may reach any output, and a
  string field a Core can carry goes through the same escaping and the sweep tests
  (`tests/test_core_hostile.py`, `tests/test_core_hostile_outputs.py`).
- Prefer deriving from fields the Core already has over adding one, when adding would move the
  format. That is the architect's call, and the maintainer is told in plain words.
- Determinism: no dict or set order, no float printing that differs by platform.

## Regenerate
`uv run python scripts/update_golden.py` rewrites the goldens (`--check` reports the stale ones);
`scripts/build_spec.py` and `scripts/build_api_pages.py` when public names or the reference move;
CONTRIBUTING.md, "When the output moves", is the full list. Read the Core diff: count the files
and say why each family moved.

## Traps
- Goldens move in bulk when the format moves. Such a PR holds the goldens token and goes alone
  into the merge queue.
- New code in `core.py` falls in the `core` mutation leg; a branch no test pins shows up as a
  survivor on the next weekly run. Write a behaviour test for every new branch, and for every
  refusal message (they are held word for word, `tests/test_core_refusal_words.py`).
- Hand-given parametrize ids must be plain ASCII (`tests/plain_ids.py`).
