- **A person now has ten poses.** `alice` and `bob` can be `walking`, `running`, `sitting`,
  `waving`, `shrugging` and `thinking`, as well as `standing_neutral`, `arms_crossed`,
  `hands_on_hips` and `pointing`. This list will not change.
  - **If you wrote your own person puppet, Scenet now refuses it until it has all ten poses.** Add
    the six new ones under `poses:`, as shown in
    [Add your own character](https://creatoan.github.io/scenet/howto/add_your_own_character.html).
    If your puppet has the same joints as `alice`, you can copy her angles. An animal puppet
    (`body_plan: quadruped`) needs no change.
  - `arms_crossed` and `hands_on_hips` are redrawn so that they read at a glance. Panels that use
    them look different.
  - Raised hands and the ends of legs now stay a little inside the frame, so a few characters are
    drawn slightly smaller or higher.
  - Two characters who are both seated, walking or running are now drawn as large as two who stand.
