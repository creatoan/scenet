- **A person has ten core poses, and the list is final.** `alice` and `bob` can now be `walking`,
  `running`, `sitting`, `waving`, `shrugging` and `thinking`, beside `standing_neutral`,
  `arms_crossed`, `hands_on_hips` and `pointing`. Every puppet of a person must declare all ten,
  so one you wrote is refused until it has the six new ones: add them under `poses:`, each a set
  of joint angles, as in
  [Add your own character](https://creatoan.github.io/scenet/howto/add_your_own_character.html).
  A puppet with the joints of `alice` can start from her angles. A puppet with
  `body_plan: quadruped` changes nothing: its core is still `standing_neutral`, `sitting`, `lying`
  and `running`.
  - `alice` and `bob` draw `arms_crossed` and `hands_on_hips` anew, so that each reads at a glance:
    the forearms cross on the chest with both hands tucked in, and the elbows stand out with the
    hands at the waist. A panel that uses either moves. The camera may stand a little closer or
    further back, since the arms reach less far or further, and a balloon beside them may move.
  - Two people on a shared ground who are both seated, walking or running are drawn as large as the
    one written first is alone, as two who stand are: the camera no longer steps back for the
    second to have the same air above. And no `camera-retreated` note says that it retreated to
    100% of the framing.
