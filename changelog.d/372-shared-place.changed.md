- **An error `scenet.compile` raises is where the wrong value is written, as `scenet check` says**
  ([#372](https://github.com/creatoan/scenet/issues/372)). A font, a picture, a puppet, a figure,
  a pose or an expression that every panel takes from the top of a scene, or from a script's front
  matter, is at that place: `cast.a.pose`, and no longer `panels.one.cast.a.pose`. In a `cast` or
  a `panels` written as a list, it is at the item: `cast.0.pose`, and `scenet check` now
  says the same of a comic script's. The error's `loc` and `findings[0].path` change for these
  faults. So does `findings[0].panel`, which is `None` for a value every panel takes, as it is in
  no one of them; the error's own `panel` still names the first panel that has it. A value a panel
  takes from the one it is `over:` is still placed in the panel that takes it. A
  `panels:` that is no mapping, or a panel of it that is none, now has its place in the error too.
