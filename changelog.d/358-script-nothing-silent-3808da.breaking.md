- **A comic script's headings and directives no longer turn into prose in silence.** `PAGE 1,
  PANEL 2` opens the page and the panel, `PANEL 1 (wide)` is a heading whose note opens the
  description, `PANEL TWENTY ONE` is panel 21, and `PAGES TWO-THREE (double-page spread)` or
  `PLANCHES 2-3` opens a page of its own, laid out as one page for now, with a
  `spread-as-one-page` note. **This changes what some accepted scripts draw**: the panels under
  such a heading used to join the page before, and the lines under `PAGE 1, PANEL 2` the panel
  before. **It also refuses two kinds of script it used to accept**, with the error `PANEL 2` or
  `PAGE 2` already gave there. A panel's number used twice, once as `PANEL 2 (wide)`, is a
  `duplicate-panel` error: give the second its own number, or start its page with a PAGE heading.
  A speaker's name alone on its line, a caption, a sound effect or a directive between `PAGES 2-3`
  and its first panel is an `invalid-field` error: write the `PANEL` heading above it. Each of
  these is a heading only with a capital, and with a blank line between it and a speech, since a
  wrapped sentence may go on with `pages 4 and 5.` A line that only looks like a heading, `PANEL 2
  Maya climbs.`, or like a directive, `@shot medium_shot` or `@shot:`, is still prose, and a
  `looks-like-heading` or `looks-like-directive` note names it. English shot and angle names are
  read however they are spelled, `Close Up` or `close-up`, as French ones already were. A script
  with no panel names its first numbered line, `1. Wide shot of the pier.`
  ([#358](https://github.com/creatoan/scenet/issues/358)).
