- **What a Core is made of is all public, and nothing of the solver's shows through it**
  ([#366](https://github.com/creatoan/scenet/issues/366)), for a program that calls Scenet from
  Python. No output changes.
  - `PanelCore.bounds` and the `bounds` of an actor are a `scenet.core.Box`, with `x`, `y`,
    `width`, `height`, `right` and `bottom`, and no longer a class of the solver's geometry. For
    `bounds.centre.x`, write `bounds.x + bounds.width / 2`; `area`, `contains`, `overlap_area`
    and its other methods are gone from it too.
  - `Box.of`, `Box.as_bbox`, `Disc.of` and `Disc.as_circle` are gone: they led to and from that
    geometry. Build a `Box` or a `Disc` with its numbers.
  - `scenet.core.__all__` no longer lists `CoreModel`, `PRECISION`, `lettered_faces`,
    `point_pair`, `round_pairs` and `vector_pair`, which the compiler builds a Core with.
  - `DocumentIR`, what `parse_scene_document` and `load_scene_document` return, is exported:
    `from scenet import DocumentIR`.
