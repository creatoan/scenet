- **Panel Core is now format 2.1** (#462). It can describe a figure made of shapes: capsules, discs
  and polygons, each with a fill, a colour and a line width. It can also say that a character is an
  animal (`body_plan`), and the OpenPose export then leaves all its points empty. Only a puppet that
  draws its own shapes, fills or lines uses the new drawing, and only an animal puppet has
  `body_plan`. A 2.0 Core can still be read and is saved as 2.1. An older Scenet can read a 2.1
  Core, ignores the new parts and says so. The 2.0 schemas stay online. New Python types in
  `scenet.core`: `CoreParts`, `PartCapsule`, `PartDisc`, `PartPolygon`.
