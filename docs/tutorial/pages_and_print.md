# Pages and print

In the last chapter, the panels stood side by side in a strip. In a comic book, they are arranged
on pages. In this chapter, you put panels in rows and in columns, place a small panel in the
corner of a large one, and lean the space between two panels. You also let a picture run off the
edge of the paper. At the end, you make a PDF for a printer.

## What you will make

![A page of 5 panels. Long shot. A street at night, in the rain. Alice, left, pointing, looking at Bob; Bob, right, arms crossed. Caption: Midnight. The corner of Fifth. Alice: You forgot your umbrella! Medium close-up. A street at night, in the rain. Bob, centre, arms crossed. Bob, whispering: I know. Full shot. A street at night, in the rain. Alice, left, pointing, looking at Bob; Bob, centre, arms crossed. Alice: You know? Then why did you leave it? Bob: So you would come after me. Close-up. A street at night, in the rain. Alice, centre, surprised. Alice: Oh. Close-up. A street at night, in the rain. Bob, centre, happy. Bob, whispering: Shall we?](../images/gallery/24-page.page-1.svg)

This page has five panels in three rows. In the first row, a wide panel shows the street, and Bob
answers in the panel beside it. In the second row, which is taller, Alice has caught up with him.
The last row has two close-ups.

## A page

To make pages, add two keys to a scene. [`page`](../reference/language/page.md#page) describes the
paper, and all the pages share it:

- [`size`](../reference/language/page.md#pagesize) is the width and the height of the page.
- [`margin`](../reference/language/page.md#pagemargin) is the empty space along its edges.
- [`gutter`](../reference/language/page.md#pagegutter) is the space between two panels side by
  side.
- [`tier_gutter`](../reference/language/page.md#pagetier_gutter) is the space between two rows.

[`pages`](../reference/language/page.md#pages) says which panels go on each page. A row of panels
is called a **tier**, and each page is a list of
[`tiers`](../reference/language/page.md#pagestiers), from top to bottom. A tier lists the names of
its [`panels`](../reference/language/page.md#tierspanels), in reading order.

A tier can have a [`height`](../reference/language/page.md#tiersheight), and a panel can have a
[`width`](../reference/language/page.md#panelswidth). These numbers compare it with its
neighbours: a panel with `width: 2` is twice as wide as the panel beside it. To give a panel a
width, write [`use`](../reference/language/page.md#panelsuse) before its name, as in
`{use: establishing, width: 2}`. Otherwise, the name alone is enough.

```{code-block} yaml
:caption: page.scene.yaml

# A page: panels laid out in tiers, read left to right and top to bottom.
#
# `page:` sets the format; `pages:` lays panels out. A panel takes a share of its
# tier's width, and a tier a share of the page's height, by weight -- the way CSS
# Grid's `fr` tracks share a row. A panel named alone has a weight of 1.
#
# Each panel is still compiled on its own, at the size of its frame, so the page
# changes nothing about how a panel is composed -- except that every panel on it
# letters at one type size, as a letterer would.

page: {size: [1500, 2250], margin: 75, gutter: 30, tier_gutter: 45}
palette: tinted
setting: {place: street, time: night, weather: rain}

pages:
  - tiers:
      - panels: [{use: establishing, width: 2}, reply]
      - {height: 1.2, panels: [closer]}
      - panels: [her, him]

panels:
  establishing:
    camera: {shot: long_shot}
    cast:
      alice: {reference: alice, pose: pointing, at: left_third}
      bob:   {reference: bob,   pose: arms_crossed, at: right_third, facing: left}
    staging:
      - alice left_of bob
      - alice looking_at bob
      - alice ground_shared_with bob
    script:
      - caption: {text: "Midnight. The corner of Fifth.", kind: locale}
      - say: {by: alice, text: "You forgot your umbrella!"}

  reply:
    camera: {shot: medium_close_up}
    cast:
      bob: {reference: bob, pose: arms_crossed, facing: left}
    script:
      - say: {by: bob, text: "I know.", kind: whisper}

  closer:
    over: establishing
    camera: {shot: full_shot}
    script:
      - say: {by: alice, text: "You know? Then why did you leave it?"}
      - say: {by: bob, text: "So you would come after me."}

  her:
    camera: {shot: close_up}
    cast:
      alice: {reference: alice, expression: surprise, facing: right}
    script:
      - say: {by: alice, text: "Oh."}

  him:
    camera: {shot: close_up}
    cast:
      bob: {reference: bob, expression: happy, facing: left}
    script:
      - say: {by: bob, text: "Shall we?", kind: whisper}
```

```bash
scenet build page.scene.yaml
```

```text
wrote page.establishing.svg
wrote page.reply.svg
wrote page.closer.svg
wrote page.her.svg
wrote page.him.svg
wrote page.page-1.svg
```

Scenet writes one file for each page, starting with `page.page-1.svg`. It also writes one file for
each panel.

## A page's panel size is the layout's

In this file, no panel has a `panel: {size: ...}`. On a page, you do not set the size of a panel.
Scenet calculates it from the size of the page, the height of the tier and the width of the panel.
Then it draws the panel like any other. The letters have the same size in all the panels of the
page, as explained in [chapter 4](lettering_and_sound.md).

## Margins

A panel that is not on a page can have its own
[`margin`](../reference/language/panel.md#panelmargin). Scenet keeps the balloons, the captions
and the sounds inside this margin. The characters can still go past it, up to the edge of the
panel and beyond, as they often do in comics.

```{code-block} yaml
:caption: margin.panel.yaml

# `margin` insets the usable area. Balloons are kept inside it; actors may bleed
# past it, which is ordinary comics practice.
#
# That asymmetry is deliberate. Panel bounds are a STRONG constraint on actors rather
# than a required one, so a crowded panel lets a figure run off the edge instead of
# refusing to compile. Lettering has no such licence: text that leaves the panel is
# text nobody can read.
#
# Its top says what it is: a panel of language 1, checked in an editor with the published
# schema, and `meta:`, what it says of itself: its title, its rights, what identifies it,
# who made it and when. The PDF says all of that; one panel's SVG says none of it.

scenet: 1
$schema: https://creatoan.github.io/scenet/schemas/panel.schema.json
kind: panel
meta:
  title: The margin
  rights: Scenet contributors, 0BSD
  identifier: urn:scenet:gallery:margin
  creators: [{name: Scenet contributors, role: writer}]
  date: 2026-12

panel:
  size: [900, 700]
  margin: 60

camera:
  shot: medium_close_up

cast:
  alice: {reference: alice, pose: shrugging, at: center}

script:
  - caption: {text: "The words stop at the margin.", prefer: top_left}
  - say: {by: alice, text: "My arms do not."}
  - caption: {text: "Here too.", prefer: top_right}
```

![Medium close-up. Alice, centre, shrugging. Caption: The words stop at the margin. Alice: My arms do not. Caption: Here too.](../images/gallery/15-margin.svg)

## Columns

Instead of panels, a tier can have [`columns`](../reference/language/page.md#tierscolumns). Each
column holds [`panels`](../reference/language/page.md#columnspanels), one above the other. You
read a column from top to bottom, and then go to the next one. A column can have a
[`width`](../reference/language/page.md#columnswidth), compared with the other columns. A panel in
a column can have a [`height`](../reference/language/page.md#columnspanelsheight), compared with
the other panels of the column.

```{code-block} yaml
:caption: columns.scene.yaml

# A page with a tall panel beside a stack: columns.
#
# A tier can hold `columns:` in place of `panels:`. It is split across into columns
# by `width`, and each column down into its panels by `height`. A column of one
# panel spans the tier's whole height.
#
# The stack is read down before across -- `where`, then `warning`, then `turn` --
# because the tall panel beside it blocks the way across. That is what about nine
# readers in ten do with this layout (Cohn, 2013). Two stacks side by side block
# nothing, readers go across them, and they are refused.

page: {size: [1500, 2250], margin: 75, gutter: 30, tier_gutter: 45}
palette: tinted
setting: {place: street, time: dusk}

pages:
  - tiers:
      - panels: [spotted]
      - height: 2
        columns:
          - {width: 3, panels: [where, {use: warning, height: 1.5}]}
          - {width: 2, panels: [turn]}
      - panels: [laugh]

panels:
  spotted:
    camera: {shot: long_shot}
    cast:
      alice: {reference: alice, pose: pointing, expression: shouting, at: left_third}
      bob:   {reference: bob,   at: right_third, facing: right}
    staging:
      - alice left_of bob
      - alice ground_shared_with bob
    script:
      - say: {by: alice, text: "Bob! Don't move!"}

  where:
    camera: {shot: close_up}
    cast:
      bob: {reference: bob, expression: scared, facing: left}
    script:
      - say: {by: bob, text: "Why? What is it?"}

  warning:
    camera: {shot: medium_shot}
    cast:
      alice: {reference: alice, pose: pointing, expression: shouting, facing: right}
    script:
      - say: {by: alice, text: "Right behind you!", kind: shout}

  turn:
    camera: {shot: full_shot}
    cast:
      bob: {reference: bob, pose: hands_on_hips, expression: surprise, facing: right}
    script:
      - say: {by: bob, text: "...A puddle?"}

  laugh:
    over: spotted
    camera: {shot: full_shot}
    cast:
      alice: {pose: standing_neutral, expression: laughing, facing: right}
      bob:   {expression: angry, facing: left}
    staging:
      - alice left_of bob
      - alice looking_at bob
      - alice ground_shared_with bob
    script:
      - say: {by: alice, text: "Your new shoes, Bob!"}
      - say: {by: bob, text: "Very funny."}
```

![A page of 5 panels. Long shot. A street at dusk. Alice, left, pointing, shouting; Bob, centre. Alice: Bob! Don't move! Close-up. A street at dusk. Bob, centre, scared. Bob: Why? What is it? Medium shot. A street at dusk. Alice, left, pointing, shouting. Alice, shouting: Right behind you! Full shot. A street at dusk. Bob, centre, hands on hips, surprised. Bob: ...A puddle? Full shot. A street at dusk. Alice, centre left, laughing, looking at Bob; Bob, centre right, angry. Alice: Your new shoes, Bob! Bob: Very funny.](../images/gallery/25-columns.page-1.svg)

## Insets

An inset is a small panel in the corner of a larger one, and it is drawn over the larger one. On a
page, you add insets to a panel with [`insets`](../reference/language/page.md#panelsinsets). Each
inset has these keys:

- [`use`](../reference/language/page.md#insetsuse) is the name of the small panel.
- [`at`](../reference/language/page.md#insetsat) is the corner where it goes.
- [`scale`](../reference/language/page.md#insetsscale) is its size, as a fraction of the large
  panel.
- [`read`](../reference/language/page.md#insetsread) says whether you read it `before` or `after`
  the large panel. If you leave it out, you read it after.

```{code-block} yaml
:caption: insets.scene.yaml

# Insets: a small panel set into the corner of another, and drawn over it.
#
# `insets:` on a placement sets panels into its corners, `at` one of top_left,
# top_right, bottom_left or bottom_right, a gutter in from both edges. `size` is the
# inset's width and height as a fraction of its parent's, at most 0.5. A ring of white
# a gutter wide separates it from the art beneath.
#
# Readers split about evenly over whether an inset comes before the panel it sits in
# or after it (Cohn, 2013), so it never guesses: it is read after its parent unless it
# says `read: before`. Here the clock is read first, then the street, then the face,
# and the page is written in that order; the street is cut around the clock, which is
# how the clock stays on top though it comes first.
#
# The street's art is drawn as if the insets were not there. Only its lettering moves:
# the caption would have sat where the clock is.

page: {size: [1500, 2250], margin: 75, gutter: 30, tier_gutter: 45}
setting: {place: street, time: day}

pages:
  - tiers:
      - height: 2
        panels:
          - use: street
            insets:
              - {use: clock, at: top_left, scale: 0.22, read: before}
              - {use: worry, at: bottom_right, scale: 0.35}
      - panels: [arrive, {use: shrug, width: 1.5}]

panels:
  clock:
    camera: {shot: close_up}
    cast:
      bob: {reference: bob, expression: bored, facing: right}
    script:
      - caption: {text: "9:14.", kind: locale}

  street:
    camera: {shot: long_shot}
    cast:
      alice: {reference: alice, pose: hands_on_hips, at: left_third}
      bob:   {reference: bob,   pose: arms_crossed, at: right_third, facing: left}
    staging:
      - alice left_of bob
      - bob looking_at alice
      - alice ground_shared_with bob
    script:
      - caption: {text: "Outside the cinema."}
      - say: {by: bob, text: "The film started at nine."}

  worry:
    camera: {shot: close_up}
    cast:
      alice: {reference: alice, expression: scared, facing: left}
    script:
      - say: {by: alice, text: "Oops.", kind: whisper}

  arrive:
    over: street
    camera: {shot: medium_shot}
    script:
      - say: {by: alice, text: "I brought popcorn?"}

  shrug:
    over: street
    camera: {shot: full_shot}
    cast:
      bob: {expression: laughing}
    script:
      - say: {by: bob, text: "Then we watch the next one."}
```

![A page of 5 panels. Close-up. A street by day. Bob, centre, bored. Caption: 9:14. Long shot. A street by day. Alice, centre left, hands on hips; Bob, centre right, arms crossed, looking at Alice. Caption: Outside the cinema. Bob: The film started at nine. Close-up. A street by day. Alice, centre, scared. Alice, whispering: Oops. Medium shot. A street by day. Alice, left, hands on hips; Bob, right, arms crossed, looking at Alice. Alice: I brought popcorn? Full shot. A street by day. Alice, centre left, hands on hips; Bob, centre right, arms crossed, laughing, looking at Alice. Bob: Then we watch the next one.](../images/gallery/26-insets.page-1.svg)

## Slanted tiers

In an action scene, the space between two panels is often drawn at an angle. To do this, give the
tier a [`slant`](../reference/language/page.md#tiersslant), from -30 to 30 degrees:

```{code-block} yaml
:caption: slant.scene.yaml

# Slanted tiers: gutters that lean, for a beat that should not sit square.
#
# `slant` on a tier of panels leans every gutter inside it by that many degrees, from
# -30 to 30; positive leans the top to the right. Each gutter tilts about its centre at
# the tier's mid-height, so neighbours share one cut and the weights still share the
# width out as they would upright. A gutter stays a gutter wide measured across the cut,
# and the tier's outer edges stay upright.
#
# A slanted panel is staged in its bounding box and cropped to its outline, like a
# margin; its lettering stays inside the outline. When the cut runs through a face, the
# compiler says so.

page: {size: [1500, 2250], margin: 75, gutter: 30, tier_gutter: 45}
palette: tinted
setting: {place: street, time: night}

pages:
  - tiers:
      - panels: [standoff]
      - {height: 1.2, slant: 12, panels: [wind_up, {use: swing, width: 1.3}]}
      - {slant: -8, panels: [miss, {use: splash, width: 1.4}, look]}

panels:
  standoff:
    camera: {shot: long_shot}
    cast:
      alice: {reference: alice, pose: hands_on_hips, at: left_third, expression: angry}
      bob:   {reference: bob,   pose: arms_crossed, at: right_third, facing: left, expression: coy}
    staging:
      - alice left_of bob
      - alice looking_at bob
      - alice ground_shared_with bob
    script:
      - say: {by: bob, text: "You wouldn't dare."}

  wind_up:
    camera: {shot: medium_shot}
    cast:
      alice: {reference: alice, pose: pointing, expression: shouting, facing: right}
    script:
      - say: {by: alice, text: "Watch me!", kind: shout}

  swing:
    camera: {shot: full_shot}
    cast:
      bob: {reference: bob, pose: arms_crossed, expression: surprise, facing: left}

  miss:
    camera: {shot: medium_shot}
    cast:
      alice: {reference: alice, expression: surprise, facing: right}

  splash:
    camera: {shot: full_shot}
    cast:
      bob: {reference: bob, pose: hands_on_hips, expression: laughing, facing: left}
    script:
      - say: {by: bob, text: "Missed."}

  look:
    camera: {shot: medium_shot}
    cast:
      alice: {reference: alice, expression: angry, facing: left}
```

![A page of 6 panels. Long shot. A street at night. Alice, centre left, hands on hips, angry, looking at Bob; Bob, centre right, arms crossed, coy. Bob: You wouldn't dare. Medium shot. A street at night. Alice, left, pointing, shouting. Alice, shouting: Watch me! Full shot. A street at night. Bob, centre, arms crossed, surprised. Medium shot. A street at night. Alice, centre, surprised. Full shot. A street at night. Bob, centre, hands on hips, laughing. Bob: Missed. Medium shot. A street at night. Alice, centre, angry.](../images/gallery/27-slant.page-1.svg)

## Several pages

`pages` is a list, so you can add as many pages as you like. The file below has two pages, and
Scenet draws each of them in its own file:

```{code-block} yaml
:caption: two-pages.scene.yaml

# Two pages: a document longer than one page.
#
# `pages:` is a list, and each page in it is laid out on its own, in the format `page:`
# gives them all. The playground and `scenet build` draw them side by side, in reading
# order: from the left, or from the right in a comic read right to left.
#
# A panel's name is text, so it can say where the panel is: `2-1` is the first panel of
# page two, the name a comic script gives a panel when its numbers start again on each
# page. The quotes do no harm and are not needed: Scenet YAML reads a name as the
# text it is, `2-1` or `2` alike.
#
# On page two, an inset sits in the top right corner of its panel and says `read: after`,
# which is the default written out: it is read after the panel it is set into.

page: {size: [1500, 2250], margin: 75, gutter: 30, tier_gutter: 45}
setting: {place: street, time: day}

cast:
  alice: {reference: alice, at: left_third}
  bob:   {reference: bob,   at: right_third, facing: left}

pages:
  - tiers:
      - panels: ['1-1', '1-2']
      - {height: 1.3, panels: ['1-3']}
  - tiers:
      - height: 1.5
        panels:
          - use: '2-1'
            insets: [{use: '2-2', at: top_right, scale: 0.35, read: after}]
      - panels: ['2-3']

panels:
  '1-1':
    camera: {shot: long_shot}
    script:
      - caption: {text: "Page one.", kind: locale}
      - say: {by: alice, text: "Where does this street go?"}
  '1-2':
    camera: {shot: medium_shot}
    script:
      - say: {by: bob, text: "On to the next page."}
  '1-3':
    camera: {shot: full_shot}
    script:
      - say: {by: alice, text: "Then turn it."}
  '2-1':
    camera: {shot: long_shot}
    setting: {time: dusk}
    cast:
      alice: {at: center}
      bob: {at: left_third, facing: right}
    script:
      - caption: {text: "Page two. Much later."}
      - say: {by: bob, text: "Still walking."}
  '2-2':
    camera: {shot: close_up}
    cast:
      bob: null
    script:
      - say: {by: alice, text: "My feet.", kind: whisper}
  '2-3':
    camera: {shot: full_shot}
    setting: {time: night}
    script:
      - say: {by: alice, text: "Is this the end?"}
      - say: {by: bob, text: "Of the document, yes."}
```

![A page of 3 panels. Long shot. A street by day. Alice, centre left; Bob, centre right. Caption: Page one. Alice: Where does this street go? Medium shot. A street by day. Alice, left; Bob, centre. Bob: On to the next page. Full shot. A street by day. Alice, centre left; Bob, centre right. Alice: Then turn it.](../images/gallery/48-two-pages.page-1.svg)

![A page of 3 panels. Long shot. A street at dusk. Bob, centre left; Alice, centre right. Caption: Page two. Much later. Bob: Still walking. Close-up. A street by day. Alice, centre. Alice, whispering: My feet. Full shot. A street at night. Alice, centre left; Bob, centre right. Alice: Is this the end? Bob: Of the document, yes.](../images/gallery/48-two-pages.page-2.svg)

## Bleed

Sometimes a picture must go right to the edge of the paper. A printer cannot cut the paper
perfectly, so the picture is printed a little too large, and the extra strip is cut off. This
strip is called the **bleed**, and the line where the paper is cut is called the **trim**.

[`page.bleed`](../reference/language/page.md#pagebleed) sets the width of the strip. Then, for
each panel that goes to the edge, write [`bleed`](../reference/language/page.md#panelsbleed).
`bleed: true` works on every side where the panel touches the edge of the page. You can also list
the sides you want. The panel has no border on those sides.

```{code-block} yaml
:caption: bleed.scene.yaml

# Panels that bleed: frames that run past the trim, out to the bleed line.
#
# `bleed: true` on a placement bleeds every side of its frame that reaches the page's margin;
# `bleed: [top, left]` bleeds those sides only. A bleeding side has no border, and the art
# runs on to the bleed line so the cutter has something to spare. The page needs a `bleed`
# of its own for that: here 30 units, 3 mm printed.
#
# The cast is staged and framed in what the reader sees, the frame out to the trim, so the
# trim never cuts a shot. The lettering keeps inside the frame as it was, inside the panel
# margin, where the page margin keeps it safe from the cutter.
#
# `wide` bleeds off the top and left; `look` off the top and right. In the tier below, `dock`
# bleeds off the left alone, `gull` off the left and bottom, and `far`, beside them, keeps its
# border on every side.

page: {size: [1600, 2400], margin: 80, gutter: 30, tier_gutter: 45, bleed: 30}
palette: tinted
setting: {place: docks, time: dawn}

cast:
  alice: {reference: alice, at: left_third}
  bob:   {reference: bob,   at: right_third, facing: left}

pages:
  - tiers:
      - panels: [{use: wide, width: 2, bleed: [top, left]}, {use: look, bleed: true}]
      - height: 1.6
        columns:
          - panels: [{use: dock, bleed: [left]}, {use: gull, bleed: true}]
          - {width: 1.2, panels: [far]}

panels:
  wide:
    camera: {shot: long_shot}
    cast:
      alice: {pose: walking}
      bob: {pose: thinking}
    staging: [alice left_of bob]
    script:
      - caption: {text: "The docks, before the first ferry.", kind: locale}
      - say: {by: alice, text: "Nobody here yet."}
  look:
    camera: {shot: medium_close_up}
    cast:
      alice: null
    script:
      - say: {by: bob, text: "Give it a minute."}
  dock:
    camera: {shot: full_shot}
    cast:
      alice: {reference: alice, pose: pointing, at: center}
      bob: null
    script:
      - say: {by: alice, text: "There!"}
  gull:
    camera: {shot: medium_shot}
    setting: {place: shore, time: dawn}
    cast:
      alice: null
      bob: {reference: bob, expression: happy, at: center}
    script:
      - sfx: {text: SKREE, prefer: top_right, size: small}
  far:
    camera: {shot: long_shot}
    setting: {place: docks, time: day}
    cast:
      alice: {pose: hands_on_hips}
      bob: {pose: waving}
    staging: [alice left_of bob]
    script:
      - caption: {text: "This one keeps its border.", kind: editorial}
```

![A page of 5 panels. Long shot. The docks at dawn. Alice, centre, walking; Bob, right, thinking. Caption: The docks, before the first ferry. Alice: Nobody here yet. Medium close-up. The docks at dawn. Bob, centre. Bob: Give it a minute. Full shot. The docks at dawn. Alice, centre, pointing. Alice: There! Medium shot. A shore at dawn. Bob, centre, happy. Sound effect: SKREE. Long shot. The docks by day. Alice, left, hands on hips; Bob, right, waving. Editor's note: This one keeps its border.](../images/gallery/73-panels-that-bleed.page-1.svg)

## A PDF for print

This page is ready for a printer. It has the size of an American comic book, with the bleed that
American printers ask for, and it is in colour. The first panel uses a painted picture of a
street, `art/street.png`. You can find it in
[`examples/gallery/art/`](https://github.com/creatoan/scenet/tree/main/examples/gallery/art). Save
it in a folder named `art/`, next to your document. [Chapter 10](your_own_art.md) explains how to
use your own pictures.

```{code-block} yaml
:caption: for-print.scene.yaml

# A page made for print: `scenet build --pdf`, or the Print tab.
#
# A page unit prints as a tenth of a millimetre, so this is a US comic's 6.625 x 10.25
# inches, and `bleed: 31.75` runs the printed sheet the 0.125 in past the trim that US
# printers ask for. The bleed is paper around the page: nothing on it moves.
#
# Print says everything in inks. Lettering, balloon borders and every line are 100% black
# and overprint, so type stays sharp when the colour plates drift; the paper knocks out;
# greys are black tints. A tinted palette prints in colour, each colour as its CMYK twin
# under GRACoL 2013, the night foreground included; `--mono` prints the greys every colour
# was chosen against. The picture goes in with its pixels unchanged. The notes say what print
# leaves out or changes.

page: {size: [1682.75, 2603.5], bleed: 31.75, margin: 90, gutter: 30, tier_gutter: 45}
palette: tinted

pages:
  - tiers:
      - panels: [{use: arrival, width: 2}, cold]
      - {height: 1.2, panels: [alley]}

panels:
  arrival:
    camera: {shot: long_shot}
    setting: {image: art/street.png, fit: cover, time: dusk}
    cast:
      alice: {reference: alice, pose: pointing, at: left_third}
      bob:   {reference: bob,   pose: arms_crossed, at: right_third, facing: left}
    staging:
      - alice left_of bob
      - alice looking_at bob
      - alice ground_shared_with bob
    script:
      - sfx: {text: HONK, prefer: top_right, size: medium, rotate: -6}
      - say: {by: alice, text: "Is that the press?"}

  cold:
    camera: {shot: medium_close_up}
    setting: {place: street, time: dusk}
    cast:
      bob: {reference: bob, expression: happy, facing: left}
    script:
      - caption: {text: "Printed in black, every word.", kind: editorial, tone: ink}
      - say: {by: bob, text: "The last one tonight."}

  alley:
    camera: {shot: full_shot}
    setting: {place: alley, time: night}
    cast:
      alice: {reference: alice, pose: standing_neutral, at: left_third}
      bob:   {reference: bob,   pose: arms_crossed, at: right_third, facing: left}
    script:
      - sfx: {text: CLANG, prefer: bottom_left, size: medium}
      - say: {by: bob, text: "Then it goes to the binders."}
      - say: {by: alice, text: "And the plates?"}
```

![A page of 3 panels. Long shot. Alice, left, pointing, looking at Bob; Bob, centre, arms crossed. Sound effect: HONK. Alice: Is that the press? Medium close-up. A street at dusk. Bob, centre, happy. Editor's note: Printed in black, every word. Bob: The last one tonight. Full shot. An alley at night. Alice, centre left; Bob, centre right, arms crossed. Sound effect: CLANG. Bob: Then it goes to the binders. Alice: And the plates?](../images/gallery/70-a-page-for-print.page-1.svg)

```bash
scenet build for-print.scene.yaml --pdf
```

```text
wrote for-print.arrival.svg
wrote for-print.cold.svg
wrote for-print.alley.svg
wrote for-print.page-1.svg
wrote for-print.pdf
note: the picture 'art/street.png' in panel 'arrival' prints at 253 dpi at its size; printers ask for 300
```

`for-print.pdf` has one page for each page of the document. Each page has its bleed around it, and
the colours are given as amounts of the four inks that a printing press uses.

The note is only about printing. A printer asks for 300 pixels in each inch of paper, and this
picture has 253. [Print a
comic](../howto/print_a_comic.md) explains what the PDF contains, and what else a printer may ask
for.

## Whose it is, and in which language

Your comic will be read by people who know nothing about it, listed by shops and libraries, and
read aloud by screen readers. Two keys help them:

- [`language`](../reference/language/document.md#language) is the language of your text. With it,
  a screen reader can pronounce the words correctly.
- [`meta`](../reference/language/document.md#meta) gives the title, the people who made the comic,
  and who holds the rights.

```{code-block} yaml
:caption: in-its-own-language.scene.yaml

# `language` says which language the words are written in, as a tag: `fr`, `pt-BR`. A screen
# reader then pronounces them in it, and the PDF says it too.
#
# `meta` says whose the work is. Its title names each page, and the title, the makers, the
# rights and the date are written into the pages and the PDF, where a library or a shop
# reads them. Nobody has to open the comic to know what it is.

scenet: 1
kind: scene
language: fr
meta:
  title: Le dernier train
  rights: Scenet contributors, 0BSD
  identifier: urn:scenet:gallery:in-its-own-language
  creators: [{name: Scenet contributors, role: autrice}]
  date: 2026-12

cast:
  alice: {reference: alice, at: left_third}
  bob: {reference: bob, at: right_third, facing: left}

staging:
  - alice left_of bob

page: {size: [1600, 1000]}
palette: tinted
setting: {place: street, time: night}

panels:
  quai:
    cast:
      alice: {pose: hands_on_hips}
      bob: {pose: shrugging}
    description: Alice et Bob, face à face, se demandent où est leur train.
    script:
      - say: {by: alice, text: "Où est passé le train ?"}
      - say: {by: bob, text: "Déjà parti. Désolé !"}
  nuit:
    camera: {shot: medium_close_up}
    description: Plan rapproché sur Alice et Bob, qui décident de rentrer à pied.
    script:
      - say: {by: alice, text: "Alors, à pied…"}

pages:
  - tiers: [{panels: [quai]}]
  - tiers: [{panels: [nuit]}]
```

![A French page: Alice and Bob look for their train. Alice: Où est passé le train ? Bob: Déjà parti. Désolé !](../images/gallery/79-in-its-own-language.page-1.svg)

None of this is drawn in the picture. Scenet writes it inside the SVG of each page and inside the
PDF. When you open the PDF, the window shows the title, *Le dernier train*, and not the name of
the file. Each panel here has its own `description` in French, because the descriptions that
Scenet writes are in English.

## What the compiler decided

**Scenet arranges the page first, and then draws the panels.** It calculates the place and the
size of every panel. Then it compiles each one exactly like a file with a single panel of that
size.

**The page has a reading order.** You read the tiers from top to bottom, and each tier from left
to right. In a tier with columns, you read each column from top to bottom before the next one. You
read an inset after its large panel, unless you wrote `before`.

**Scenet tells you when a face is hidden or cut.** If an inset covers a face in the large panel,
`scenet build` gives you an [`inset-covers-face`](../reference/diagnostics.md#inset-covers-face)
note. If a slanted edge cuts through a face, it gives you a
[`slant-cuts-face`](../reference/diagnostics.md#slant-cuts-face) note.

**The PDF is made for printing inks.** The letters and all the lines use only black ink. If the
press prints the other inks slightly out of place, the letters are still sharp. Greys are also
printed with black ink only. If the palette is tinted, each colour is changed into the matching
mix of inks. Scenet does not change the pixels of your own pictures.

**A page can only use panels that exist.** If a tier names a panel that is not under `panels:`,
you get the error [`page-layout`](../reference/diagnostics.md#page-layout):

```{scenet-example}
:gives: page-layout

pages:
  - tiers:
      - panels: [opening, ending]
panels:
  opening: {cast: {alice: {reference: alice}}}
```

## Try it

- [Margins and bleed](https://creatoan.github.io/scenet/playground/#example=margin): set
  `margin: 0`.
- [A page](https://creatoan.github.io/scenet/playground/#example=page): this is the page you
  built. Give the last tier `height: 2`.
- [Columns](https://creatoan.github.io/scenet/playground/#example=columns): exchange the widths of
  the two columns.
- [Insets](https://creatoan.github.io/scenet/playground/#example=insets): move the clock with
  `at: top_right`.
- [Slanted tiers](https://creatoan.github.io/scenet/playground/#example=slant): set every `slant`
  to 25.
- [In its own
  language](https://creatoan.github.io/scenet/playground/#example=in-its-own-language): change the
  `title` and open the Print tab. The PDF has the new title.
- [Two pages](https://creatoan.github.io/scenet/playground/#example=two-pages): move the panel
  `'1-3'` to the second page.
- [A page for print](https://creatoan.github.io/scenet/playground/#example=a-page-for-print): open
  the Print tab, and download the PDF.
- [Panels that bleed](https://creatoan.github.io/scenet/playground/#example=panels-that-bleed):
  give the last panel `bleed: true`.

## Check it

```bash
scenet check page.scene.yaml insets.scene.yaml for-print.scene.yaml
```

```text
page.scene.yaml: ok
insets.scene.yaml: ok
for-print.scene.yaml: ok
```

## What you learned

- `page` describes the paper, and `pages` lists the pages. A page has `tiers`, and a tier has
  `panels` or `columns`. You set their `height` and `width` compared with their neighbours.
- On a page, Scenet calculates the size of each panel.
- `insets` puts small panels in the corners of a large one. `slant` leans the space between the
  panels of a tier.
- `page.bleed` and the `bleed` of a panel let a picture go right to the edge of the paper.
- `scenet build --pdf` makes a PDF for a printer.
- `language` says which language your text is in. `meta` gives the title, the authors and the
  rights.

## Where to go next

- In the next chapter, [Comic scripts](comic_scripts.md), you make the same kind of page from a
  script.
- [Compose a page](../howto/compose_a_page.md) and [Print a comic](../howto/print_a_comic.md) are
  practical guides.
- The language reference has a page about [pages](../reference/language/page.md), which describes
  every key you can use for the layout.
