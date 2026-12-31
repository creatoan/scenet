- **Comic scripts now read more headings** ([#358](https://github.com/creatoan/scenet/issues/358)).
  Before, a heading Scenet did not know was silently taken as description, and its panel was mixed
  with the one before. **Some scripts you already have will be drawn differently, and some are now
  refused.** Run `scenet check` on your scripts: each message names the line to fix.
  - `PAGE 1, PANEL 2` opens the page and the panel. `PANEL 1 (wide)` and `PANEL TWENTY ONE` are
    panel headings. `PAGES 2-3` or `PLANCHES 2-3` opens a new page, drawn as one page for now.
  - The most common errors are a panel number used twice (give the second its own number), a line
    between `PAGES 2-3` and its first `PANEL` heading (write the heading above it), a speaker who is
    not in the cast (add them to `cast:`, or write `(OP)` if they are off panel), and an `@tiers:`
    that no longer matches the number of panels.
  - A heading in lower case, such as `panel two.`, needs a blank line above it. Without one it is
    now treated as text, and a note tells you.
  - `Page turn.` and `Panel borders.` stay ordinary text. A panel or page name made of a word must
    be in capitals, as in `PAGE ALPHA`.
  - `PAGE TWO-THREE` is now page `2-3`, so its first panel is `2-3-1`. Update any command that used
    the old name. `PAGE 4-9` is one page: if you mean six pages, give each one a heading.
  - A line that only looks like a heading or a direction, such as `PANEL 2 Maya climbs.`, stays
    text, and a note names it.
  - English shot and angle names can be written in any way, such as `Close Up` or `close-up`.
