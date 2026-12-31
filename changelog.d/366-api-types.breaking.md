- **The Python types that describe a Core have changed**
  ([#366](https://github.com/creatoan/scenet/issues/366)). Your drawings do not change.
  - `bounds` is now a `scenet.core.Box` with `x`, `y`, `width`, `height`, `right` and `bottom`. For
    the old `bounds.centre.x`, write `bounds.x + bounds.width / 2`. The other geometry methods are
    gone.
  - `Box.of`, `Box.as_bbox`, `Disc.of` and `Disc.as_circle` are gone. Build a `Box` or a `Disc` from
    its numbers.
  - `scenet.core.__all__` no longer lists the internal names `CoreModel`, `PRECISION`,
    `lettered_faces`, `point_pair`, `round_pairs` and `vector_pair`.
  - You can now write `from scenet import DocumentIR`, the type that `parse_scene_document` returns.
