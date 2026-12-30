- **A picture's artwork contract is checked once for a whole scene**, not once for each panel
  lettered over the picture, so `scenet check` on many panels over one large contract is several
  times faster. Three faults in a puppet file read from disk now say what is wrong, where they
  said "a value it does not allow here": a joint other than the root with no `parent`, a root joint
  with one, and a `head_top` that is not 0. And a fault in a puppet file or an artwork contract met
  while compiling a scene is now said at its own line, as `scenet check` says it, where it was said
  at line 1 with the panel's path before it.
