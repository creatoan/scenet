- **A puppet's parts can be shapes, and each part has a fill and a line** (#462). Beside a bone
  and a blob, a part of a `*.puppet.yaml` may be a closed outline at a joint, with `at` and
  `points`: hair, an ear, the hem of a coat. `smooth: true` rounds it, and it turns, mirrors and
  scales with its joint. Any part may name a `fill`, from `paper` to `ink`, and a `line`, from
  `none` to `bold`. The solver sees a shape only in the outline around the figure, so a fill or a
  line moves nothing. A puppet file that uses none of this compiles to what it did. A figure that
  does is written in Panel Core as a drawing of `parts`, which a Scenet before 0.18 leaves out.
