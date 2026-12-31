- **One mistake in a value that panels share is reported once**
  ([#372](https://github.com/creatoan/scenet/issues/372)). This is about a value a panel takes from
  another panel through `over:`. Before, `scenet check` repeated it for every panel. Now it reports
  it once, on the line where you wrote the value, and names the panels it affects. If you keep a
  list of known findings, this one will appear as new.
