- **A person has ten core poses, and the list is final.** `alice` and `bob` can now be `walking`,
  `running`, `sitting`, `waving`, `shrugging` and `thinking`, beside `standing_neutral`,
  `arms_crossed`, `hands_on_hips` and `pointing`. Every puppet of a person must declare all ten,
  so one you wrote is refused until it has the six new ones: add them under `poses:`, each a set
  of joint angles, as in
  [Add your own character](https://creatoan.github.io/scenet/howto/add_your_own_character.html).
  A puppet with the joints of `alice` can start from her angles. A puppet with
  `body_plan: quadruped` changes nothing: its core is still `standing_neutral`, `sitting`, `lying`
  and `running`.
