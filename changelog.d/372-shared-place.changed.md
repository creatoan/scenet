- **An error points at the line where you wrote the wrong value**
  ([#372](https://github.com/creatoan/scenet/issues/372)). For example, if every panel uses a pose
  written once at the top of the scene, `scenet.compile` now points at `cast.a.pose`, not at the
  first panel. In a list, it points at the item, as `cast.0.pose`. A program that reads the error's
  `loc` or `findings[0].path` will see new values, and `findings[0].panel` is `None` for a value
  every panel uses.
