- **A fault in a value a panel takes through `over:` is one finding, where that value is written**
  ([#372](https://github.com/creatoan/scenet/issues/372)). `scenet check` reported it again in each
  panel over that one, at a place that may hold nothing, and `scenet.compile` in the panel it was
  compiling. When only a panel over it has the fault, the finding's `panel` is that panel, and
  `scenet check` begins the message with it: `in panel two: ...`. The fingerprint of such a
  finding changes, so an alert or a baseline kept from an earlier version shows it as new.
