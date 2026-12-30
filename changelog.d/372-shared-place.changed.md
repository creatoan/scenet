- **An error `scenet.compile` raises is where the wrong value is written, as `scenet check` says**
  ([#372](https://github.com/creatoan/scenet/issues/372)). A font, a picture, a puppet, a figure,
  a pose or an expression that every panel takes from the top of a scene, or from a script's front
  matter, is at that place: `cast.a.pose`, and no longer `panels.one.cast.a.pose`. In a `cast` or
  a `panels` written as a list, it is at the item: `cast.0.pose`. The error's `loc` and
  `findings[0].path` change for these faults; its `panel` still names the first panel that has it.
