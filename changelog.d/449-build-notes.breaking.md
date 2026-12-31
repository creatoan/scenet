- **`scenet build` prints its notes on stderr, and all of them.** It says every note
  `scenet check --deep` does, a balloon over the word limit among them, in the same words:
  `FILE:LINE:COLUMN: note: RULE: MESSAGE`, without the line and column where a note has no one
  place. Before, it printed `note: MESSAGE` on stdout, for the compiler's notes and a comic
  script's alone. What it says of the files it wrote, a picture
  copied beside the SVG say, is still `note: MESSAGE`, on stderr too. A script that read the
  notes from stdout reads stderr, or takes them as data from
  `scenet check --deep --format json`. Exit statuses and `--quiet` do not change.
