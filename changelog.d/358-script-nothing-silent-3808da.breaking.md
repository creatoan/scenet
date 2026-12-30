- **A comic script's headings and directives no longer turn into prose in silence.** `PAGE 1,
  PANEL 2` opens the page and the panel, `PANEL 1 (wide)` is a heading whose note opens the
  description, `PANEL TWENTY ONE` is panel 21, and `PAGES TWO-THREE (double-page spread)` or
  `PLANCHES 2-3` opens a page of its own, laid out as one page for now, with a
  `spread-as-one-page` note. **This changes what some accepted scripts draw**: the panels under
  such a heading used to join the page before, and the lines under `PAGE 1, PANEL 2` the panel
  before. **It also refuses some scripts it used to accept**, since a line newly read as a heading
  is held to what every heading is, and the lines under it are read as script. Each error names
  its line:
  - `duplicate-panel`, a panel's number used twice, once as `PANEL 2 (wide)`: give the second its
    own number, or start its page with a PAGE heading;
  - `duplicate-panel`, "PANEL 1 comes before any PAGE heading", for `PANEL 1` and then `PAGE 2,
    PANEL 1`: put a PAGE heading above the first panel;
  - `invalid-field`, a cast member's name alone on its line, a caption, a sound effect or a
    directive between `PAGES 2-3` and its first panel: write the `PANEL` heading above it;
  - `unknown-actor`, a cue under `PANEL 1 (wide)` for somebody who is not in the cast: add them to
    `cast:`, or mark the cue `(OP)` if they speak from outside the panel;
  - `page-layout`, an `@tiers:` that no longer adds up to its page's panels: count the newly read
    one. And an `@tiers:` under a newly read panel: move it right under the PAGE heading.

  A note after a page's number, `PAGE 2 (at night)`, is kept as a note on the page. Each of the
  longer headings is one only with a capital, and with a blank line between it and a speech, since a
  wrapped sentence may go on with `pages 4 and 5.` A line that only looks like a heading, `PANEL 2
  Maya climbs.`, or like a directive, `@shot medium_shot` or `@shot:`, is still prose, and a
  `looks-like-heading` or `looks-like-directive` note names it. English shot and angle names are
  read however they are spelled, `Close Up` or `close-up`, as French ones already were. A script
  with no panel names its first numbered line, `1. Wide shot of the pier.`
  ([#358](https://github.com/creatoan/scenet/issues/358)).
