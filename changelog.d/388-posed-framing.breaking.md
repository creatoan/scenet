- **The camera frames a character in the pose they take**
  ([#388](https://github.com/creatoan/scenet/issues/388)). Before, it framed everyone as if they
  were standing: a seated person floated above the bottom of the panel, and someone bowing had empty
  space above their head.
  - A pose of your own that moves the head or the feet is now drawn at another size or height. A
    pose that moves only the arms looks as before, apart from the two cases below. The ten core
    poses also redraw two poses of the built-in characters and keep raised hands inside the frame.
  - When characters of different heights share the ground, the shorter ones are now shown at least
    to the chest, not only to the chin. A `medium_shot` of an adult and a child or a dog is a little
    wider.
  - When the camera has to step far back to fit everyone, the characters now stand at the bottom of
    the panel.
  - If both feet should touch the floor, draw them at the same height in the pose.
  - For a seated person, `medium_full_shot` and `full_shot` now give the same picture.
    [A figure in a pose](https://creatoan.github.io/scenet/reference/shot_types.html#a-figure-in-a-pose)
    explains the rules.
