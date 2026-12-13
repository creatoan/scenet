# The gallery's pictures

The [Gallery](../gallery.md) shows every example the playground offers, drawn as `scenet build`
draws it. Its pages are generated from the gallery's manifest by `scripts/build_spec.py`: a card
per example on `docs/gallery.md`, and a page of its own under `docs/gallery/`, named by the
example's stable `id`.

## Where a picture comes from

Each example is a file under `examples/gallery/` that the test suite compiles. Its pictures,
under `docs/images/gallery/`, are golden outputs of that build: its pages, or else its strip, or
else its one panel, written whole. `scripts/update_golden.py` rewrites them with the other
goldens:

```bash
uv run python scripts/update_golden.py
```

An example lettered over a picture of its own is built once more with `--embed-images`, since
an SVG shown as an image loads nothing from outside itself.

## What holds a picture to the compiler

`tests/test_docs_gallery.py` holds each picture to its SHA-256 digest in
`tests/golden/digests.json`. A picture in the documentation therefore cannot drift from what
the compiler draws: a change that moves one fails the test until the goldens are regenerated
and the diff is read. [Testing](testing.md) lists everything else the goldens hold.

## What moves when the manifest changes

Run `uv run python scripts/build_spec.py` after changing the manifest or an example. It rewrites
the Gallery page, every example's page, and the copy of the gallery the skill carries, and
removes the page of an example that is gone.
