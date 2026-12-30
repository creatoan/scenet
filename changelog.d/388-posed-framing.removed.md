- **`PuppetSpec.crop_landmark` and `PuppetSpec.crop_line` are gone**
  ([#388](https://github.com/creatoan/scenet/issues/388)): where a shot cuts a figure now depends
  on its pose, which a puppet alone does not say. `PuppetSpec.landmarks` still holds the lines a
  puppet declares, which are those of `standing_neutral`.
