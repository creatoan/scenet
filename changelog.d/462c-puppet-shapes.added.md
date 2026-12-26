- **A puppet's parts can be shapes, and each part has a fill and a line** (#462). Beside a bone
  and a blob, a part of a `*.puppet.yaml` may be a closed outline at a joint, with `at` and
  `points`: hair, an ear, the hem of a coat. `smooth: true` rounds it, and it turns, mirrors and
  scales with its joint. Any part may name a `fill`, from `paper` to `ink`, and a `line`, from
  `none` to `bold`. In a tinted panel a `hue` colours the fill: `red`, `orange`, `yellow`,
  `green`, `blue`, `purple`, `pink` or `brown`, as light as the fill's grey, with a CMYK twin in
  print. `paper` and `ink` take no hue. The solver sees a shape only in the outline around the
  figure, so a fill, a hue or a line moves nothing. **A puppet has at most 200 parts, and a shape
  at most 200 points: a puppet of more than 200 parts, which loaded before, is now refused.** Any
  other puppet file that uses none of this compiles to what it did. A figure that does is written
  in Panel Core as a drawing of `parts`, which a Scenet before 0.18 leaves out.
