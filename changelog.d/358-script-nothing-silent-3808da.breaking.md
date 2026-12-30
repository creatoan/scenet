- **A comic script's headings and directives no longer turn into prose in silence.** `PAGE 1,
  PANEL 2` opens the page and the panel, `PANEL 1 (wide)` is a heading whose note opens the
  description, `PANEL TWENTY ONE` is panel 21, and `PAGES TWO-THREE (double-page spread)` or
  `PLANCHES 2-3` opens a page of its own, laid out as one page for now, with a
  `pages-as-one-page` note. **This changes what some accepted scripts draw**: the panels under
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

  **And it reads these headings differently**, since a sentence wrapped by hand may go on with a
  heading's words:
  - in lower case, `panel two. It is dark.` or `page three` is a heading only with a blank line, a
    rule or another heading above it, or in Markdown, `## panel 2`. Under a line of text it used to
    end the panel, and is now text, with a `looks-like-heading` note: if it is a heading, put a
    blank line above it, or a capital;
  - `Page turn.` or `Panel borders.` is prose. A name that is a word needs capitals: write
    `PAGE ALPHA`, `PANEL ALPHA`, and `PAGE VINGT-DEUX` for `Page vingt-deux`, since French numbers
    are read up to twenty. `Panel A` and `Page IV` are still headings, and `CASE IV` or
    `Panel II. The sea.` is one now, since a Roman numeral is a number;
  - `PAGE TWO-THREE` is the page `2-3`, so where panels are named by their page its first is `2-3-1`,
    no longer `TWO-THREE-1`: use the new name where a file or a command names that panel.
    `PAGE 2 AND 3` and `PLANCHE 2-3` open that page too, and each has a `pages-as-one-page` note;
  - `PAGE 4-9` is still one page named `4-9`, with that note: if it means six pages, give each a
    heading.

  A note after a page's number, `PAGE 2 (at night)`, is kept as a note on the page. `PANEL 2
  (wide)`, `PAGES 2-3` and `PAGE 1, PANEL 2` need a blank line between them and a speech. A
  `duplicate-panel` error names a line above it that looks like a PAGE heading and opens no page.
  A line that only looks like a heading, `PANEL 2 Maya climbs.`, or like a directive, `@shot
  medium_shot` or `@shot:`, is still prose, and a `looks-like-heading` or `looks-like-directive`
  note names it. English shot and angle names are read however they are spelled, `Close Up` or
  `close-up`, as French ones already were. A script with no panel names its first numbered line,
  `1. Wide shot of the pier.` ([#358](https://github.com/creatoan/scenet/issues/358)).
