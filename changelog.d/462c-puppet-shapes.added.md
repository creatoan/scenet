- **You can draw your own puppets in more detail** (#462). In a `*.puppet.yaml` file, a part can now
  be a closed shape at a joint, such as hair, an ear or the hem of a coat: give its `points`, and
  `smooth: true` to round it.
  - Each part can have a `fill` (from `paper` to `ink`) and a `line` (from `none` to `bold`). In a
    tinted panel, a `hue` such as `red` or `blue` colours the fill. These change the look only,
    never where things are placed.
  - A puppet can have at most 200 parts, a shape at most 200 points, and all the shapes of a puppet
    2,000 points together. **A puppet with more than 200 parts, which loaded before, is now
    refused.**
  - A Scenet older than 0.18 does not draw the new shapes.
  - **An animal puppet's Core now says it is an animal, and its OpenPose export, which used to show
    a human skeleton, is empty.**
