- **`scenet build` says the line of every fault `scenet check` can place**
  ([#372](https://github.com/creatoan/scenet/issues/372)). For a pose, an expression or a puppet
  that does not exist, a balloon with no legal place, and a font, picture, puppet or contract that
  a comic script names, it gave the message alone. It now prints what `check` prints of the same
  fault, `scenet: duel.panel.yaml:3:31: unknown-pose: ...`, and so does the editor's preview. A
  build that fails reads the document again to find the line; one that succeeds is as fast as
  before.
