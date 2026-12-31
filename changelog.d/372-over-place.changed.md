- **A fault in a value a panel takes through `over:` is one finding, where that value is written**
  ([#372](https://github.com/creatoan/scenet/issues/372)). `scenet check` reported it again in each
  panel over that one, at a place that may hold nothing, and `scenet.compile` in the panel it was
  compiling. A key that is missing is in the nearest panel that writes what it is missing from.
  When only panels over it have the fault, `scenet check` begins the message with each of them,
  `in panels two and three: ...`, and the finding's `panel` is the first. A script's message says
  `once in PANEL 2` for a line that another panel writes. The fingerprint of such a finding
  changes, so an alert or a baseline kept from an earlier version shows it as new.
