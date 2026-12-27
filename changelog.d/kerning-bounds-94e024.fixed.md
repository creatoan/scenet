- **A font's kerning can no longer hang a compile.** A kerning table of a few kilobytes could
  name the same pairs, classes or glyphs millions of times, and reading the font then ran for
  hours. A face whose kerning tables expand to more than 2,000,000 entries is now refused, as
  `font-file`, before they are read. The heaviest real face tried counts about 470,000.
