# Compose a page

This guide shows how to arrange panels on a page: how many rows, which panel is wider, and where the
next page starts. You write the panels as usual, under `panels:`, and arrange them under `pages:`.

## Tiers, by weight

```{code-block} yaml
:caption: Part of story.scene.yaml

page: {size: [1500, 2250], margin: 75, gutter: 30, tier_gutter: 45}

pages:
  - tiers:
      - panels: [{use: establishing, width: 2}, reply]
      - {height: 1.2, panels: [closer]}
      - panels: [her, him]

panels:
  establishing: {...}
  reply: {...}
  closer: {...}
  her: {...}
  him: {...}
```

A row of panels is called a tier. You write a page as a list of tiers, from top to bottom, and a
tier as a list of panels, in the order they are read.

Write a panel by its name. To make it wider, write `{use: name, width: 2}`: it then gets twice the
share of a panel with no `width`. In the same way, `height` gives a tier a larger or smaller share
of the page. Scenet first takes away the margin around the page and the gutters, which are the
spaces between the panels. Then it divides the rest by these shares. This is how CSS Grid divides a
row with `fr` units.

The panels are read in the order you write them: tier by tier, and from left to right in each.
Readers follow a grid in the same order, so they cannot read a page of tiers in the wrong order.

## A page read right to left

A manga is read from the top right. Write `direction: rtl` once, beside `panels:`, and go on writing
the panels in the order they are read:

```{code-block} yaml
:caption: Part of story.scene.yaml

direction: rtl
pages:
  - tiers:
      - panels: [{use: arrival, width: 2}, door]
      - panels: [phone, wait]
```

`arrival` is now on the right, across two thirds of the first tier, and `door` is on the left.
`phone` is at the bottom right. Columns, described below, also go from right to left, and each is
still read from top to bottom.

Scenet does not mirror anything inside a panel. Each panel keeps its size, and its characters stand
where their `at:` puts them. An inset stays in the corner you named, and a slanted border leans the
way its `slant` says. Only the balloons and captions in each panel change: they are read from the
top right too.

To see the difference, compare the gallery's *Read right to left* page with the same page read left
to right.

## A tall panel beside a stack

```{code-block} yaml
:caption: Part of story.scene.yaml

pages:
  - tiers:
      - panels: [arrival]
      - height: 2
        columns:
          - {width: 2, panels: [look_up, {use: horror, height: 2}]}
          - {width: 1, panels: [the_fall]}
```

A tier can hold `columns:` in place of `panels:`. `width` gives each column its share of the tier,
and `height` gives each panel its share of the column. The gutter between tiers is also used between
the panels of a column. A column with one panel takes the full height of the tier.

Readers read one column after another, each from top to bottom: here `look_up`, `horror`,
`the_fall`. When a tall panel stands beside a stack of panels, it blocks the way across, and about
nine readers in ten go down the stack first.

Do not put two stacks side by side. Nothing blocks the way between them, so readers would go across
and not down. `scenet check` refuses this. Write those panels as tiers instead.

`examples/gallery/25-columns.scene.yaml` is a page built this way.

## An inset

```{code-block} yaml
:caption: Part of story.scene.yaml

pages:
  - tiers:
      - height: 2
        panels:
          - use: street
            insets:
              - {use: clock, at: top_left, scale: 0.22, read: before}
              - {use: worry, at: bottom_right, scale: 0.35}
      - panels: [arrive, shrug]
```

An inset is a small panel in the corner of a larger one. Any panel in a tier or a column can have
some, under `insets:`.

- `at` names the corner.
- `scale` is the size of the inset: its width and height as a fraction of the larger panel's, at
  most a half.

Scenet draws the inset over the larger panel, one gutter away from both edges of the corner, with a
white border one gutter wide around it.

**Say when it is read.** About half of readers read an inset before the panel it is in, and half
after, so Scenet does not guess. By default, the inset is read just after the larger panel. Write
`read: before` when the inset sets the scene, like the clock here.

**Choose a corner with nothing important in it.** Scenet draws the characters and the setting of the
larger panel as if the inset were not there, and moves only its balloons and captions out of the
way. If an inset covers a face, Scenet tells you in a note.

`examples/gallery/26-insets.scene.yaml` is the page above in full.

## A slanted tier

```{code-block} yaml
:caption: Part of story.scene.yaml

pages:
  - tiers:
      - panels: [standoff]
      - {height: 1.2, slant: 12, panels: [wind_up, {use: swing, width: 1.3}]}
      - {slant: -8, panels: [miss, {use: splash, width: 1.4}, look]}
```

`slant` tilts the borders between the panels of a tier, by up to 30 degrees. A positive number moves
the top of the border to the right, and a negative one to the left. Slanted borders suit a fight, a
fall or a shock. Keep them straight for a conversation.

Panels share the width as in a straight tier, measured at half the tier's height, and the gutter
keeps the same width.

Scenet composes a slanted panel in the smallest rectangle that contains it, then crops it to its
real shape. Whatever is outside that shape is lost, so keep faces away from the slanted border. This
happens most often with a close-up in a narrow panel. Scenet tells you when a border cuts across a
face.

`examples/gallery/27-slant.scene.yaml` is the page above in full.

`examples/gallery/24-page.scene.yaml` is a whole page, and the playground offers it as "A page:
panels in tiers".

You can lay out pages in a comic script too. Each `PAGE` heading is a page. Scenet arranges its
panels in tiers by a fixed rule, or as you say with `@tiers:`. See [Write a panel as a comic
script](write_a_comic_script.md#pages).

## What the page decides, and what it does not

```python
import scenet

book = scenet.compile("""
cast: {alice: {reference: alice}}
page: {size: [1200, 1800], margin: 60, gutter: 30, tier_gutter: 40}
pages:
  - tiers:
      - panels: [wide, {use: tall, width: 2}]
      - {height: 3, panels: [last]}
panels:
  wide: {script: [{say: {by: alice, text: "Hello."}}]}
  tall: {over: wide}
  last: {over: wide, camera: {shot: close_up}}
""")

# Each panel is compiled at the size of its frame...
(page,) = book.pages
assert [(frame.panel, frame.width, frame.height) for frame in page.frames] == [
    ("wide", 350.0, 410.0),
    ("tall", 700.0, 410.0),
    ("last", 1080.0, 1230.0),
]
assert (book.panels["tall"].core.width, book.panels["tall"].core.height) == (700.0, 410.0)

# ...and every panel on the page letters at one size, whatever its height.
wide = book.panels["wide"].core.balloons[0].font_size
last = book.panels["last"].core.balloons[0].font_size
assert wide == last
```

The page decides two things about a panel: its size, and the size of its letters. Scenet compiles
the panel at that size as if it were alone, so the panels beside it never change it.

The size of the letters is the one exception. Normally it is a fixed fraction of the panel's height,
and on a page a small panel would have smaller letters than a tall one. So all the panels of a page
use the same size of letters: the one that suits a page of three tiers.

## Building it

<!--- skip: next -->

```bash
scenet build story.scene.yaml --core
```

This writes an SVG for each panel, as before, and one for each page beside them:

```
story.wide.svg  story.tall.svg  story.last.svg
story.page-1.svg               the page, every panel at its frame
story.page-1.core.json         where each frame is (with --core)
```

If a panel is named `page-1`, its file would have the same name as the first page's. `scenet build`
then stops and asks you to rename the panel.

## Mistakes it catches

`scenet check` reports these mistakes as `page-layout`, on the line where they are:

- a tier names a panel that `panels:` does not define;
- a panel is placed twice, on one page or on two;
- a tier has both `panels:` and `columns:`, or neither;
- two stacks are side by side, so readers would go across them and not down;
- two insets in one panel are less than a gutter apart;
- a slant is on a tier of columns, on a tier of one panel, or on panels with insets;
- a slant is so steep that a panel would have no width left at its top or bottom;
- `bleed` names a side of the panel that does not reach the page's margin, or `bleed: true` is on a
  panel that reaches no edge;
- the margin and the gutters leave no room for the panels;
- the document has `pages:` but no `panels:`.

A panel that is on no page is not a mistake. Scenet still compiles it. You may have written it only
for others to be drawn `over:` it.

## Frame shapes and bleed

You cannot yet make [round, borderless and other frame
shapes](https://github.com/creatoan/scenet/issues/417).

For a printed comic, write the page's size and its bleed in `page:`. The bleed is the strip around
the page that the printer cuts off. A panel whose picture should reach the cut edge has `bleed:`
where you place it. See [the language reference](../reference/language/page.md#page-and-pages) and
[Print a comic](print_a_comic.md).
