- **A shot frames a figure in the pose it takes**
  ([#388](https://github.com/creatoan/scenet/issues/388)). The camera used to frame every pose as
  if the puppet were standing, so somebody seated hung above the bottom of the panel, and somebody
  bowing had empty air above their head. It now measures from the top of the head as posed down to
  where the figure rests, and so do the ground lines of `ground_shared_with`.
  - A pose of your own that moves the head or the feet is drawn at another size or height.
    A pose that moves only the arms is drawn as before, and so is every pose of the puppets that
    come with Scenet.
  - Two soles that are meant to be on the floor must be level in the pose: the figure stands on the
    lower one.
  - `medium_full_shot` and `full_shot` are the same picture of somebody seated.
    [A figure in a pose](https://creatoan.github.io/scenet/reference/shot_types.html#a-figure-in-a-pose)
    has the rules.
