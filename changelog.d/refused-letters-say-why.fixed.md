- **A letter Scenet cannot draw is now found by `scenet check`.** Before, a damaged or oversized
  letter passed the check and then crashed the build. It is now reported as `font-file`, at the line
  that names the font. Two things that used to work are refused: an SVG with `--live-text` for a
  document with such a letter, and a panel whose letters are together too large for the font's
  limit.
