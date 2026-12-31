- **Panel Core is format 2.1: a figure can be drawn from parts of its own** (#462). An actor's
  `drawing` may be of a second kind, `parts`: an ordered list of capsules, discs and polygons,
  each with its grey `fill`, the fill's `colour` in the panel's palette and the width of its
  `line`. SVG, print and the debug overlay draw it, and `--mono` draws its greys. An actor may
  also carry `body_plan`, left out for a human; the OpenPose export writes a body that is not
  human as all points missing. Only a puppet with shapes, fills or lines of its own uses `parts`,
  and only a quadruped carries `body_plan`. A Core of
  format 2.0 still reads, and is written back as 2.1; a Scenet that reads 2.0 reads a 2.1 Core,
  leaves out `parts` and `body_plan`, and says so. The schemas of 2.0 stay published at their
  addresses, beside 2.1's. New in `scenet.core`: `CoreParts`, `PartCapsule`, `PartDisc`,
  `PartPolygon`.
