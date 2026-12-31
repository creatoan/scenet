# Right to left

Manga are read from right to left, starting at the top right. Comics in Arabic, Hebrew and Persian
are too. In Scenet, one key sets this. It changes the order in which things are read, and it
changes nothing else in the picture.

## What you will make

![A page of 8 panels. Long shot. A street at night, in the rain. Hana, right, pointing, looking at Ken; Ken, left. Caption: Shinjuku. Ten past midnight. Hana: You came. Ken: You called. Medium close-up. A street at night, in the rain. Ken, centre. Ken, whispering: Is anybody else coming? Close-up. A street at night, in the rain. Hana, centre. Hana: Only us. Close-up. A street at night, in the rain. Ken, centre, surprised. Ken: Then why the umbrella? Full shot. A street at night, in the rain. Hana, centre right; Ken, centre left. Sound effect: KRAK. Hana: Because it is raining. Ken: It always is, here. Long shot. A street at night, in the rain. Ken, centre, sad. Caption: 00:10. Medium shot. A street at night, in the rain. Hana, centre. Mother, off panel: Hana? Where are you? Hana: Nearly home. Medium shot. A street at night, in the rain. Ken, centre, arms crossed. Ken: Go. I will wait.](../images/gallery/36-right-to-left.page-1.svg)

This is a page of manga, at night, in the rain. You start reading at the top right, where Hana and
Ken meet. The second row has two close-ups, one above the other, next to a tall panel of the
street. The tall panel has a clock in its corner. The page ends at the bottom left.

## One key for the whole document

The key is [`direction`](../reference/language/direction.md). `rtl` means right to left, and `ltr`
means left to right. If you do not write it, you get `ltr`. You write it once, beside `panels:`,
and it is true for the whole document:

```{code-block} yaml
:caption: manga.scene.yaml

# A manga page, read from the top right.
#
# `direction: rtl` is the whole document's, written once beside `panels:`. The panels are
# written in reading order, as on any page, and read right to left: `arrival` is top right,
# the stack beside the tall street is read down before across, and the last tier ends at
# the bottom left. In each panel the balloons are read the same way -- never above and right
# of one before -- and the caption, given no zone, sits where reading starts.
#
# Nothing in the picture is mirrored: Hana stands where `at:` puts her and faces the way
# `facing:` says, the clock is in the corner its `at:` names, and the sound sits where the
# sound is. 37-left-to-right.scene.yaml is this page read left to right, figure for figure.

direction: rtl
page: {size: [1500, 2250], margin: 75, gutter: 30, tier_gutter: 45}
setting: {place: street, time: night, weather: rain}

pages:
  - tiers:
      - panels: [{use: arrival, width: 2}, door]
      - height: 1.4
        columns:
          - {panels: [asks, answers]}
          - width: 1.2
            panels:
              - use: street
                insets: [{use: clock, at: bottom_left, scale: 0.4}]
      - panels: [phone, wait]

panels:
  arrival:
    camera: {shot: long_shot}
    cast:
      hana: {reference: alice, pose: pointing, at: right_third, facing: left}
      ken: {reference: bob, at: left_third}
    staging: [ken left_of hana, hana looking_at ken]
    script:
      - caption: {text: "Shinjuku. Ten past midnight."}
      - say: {by: hana, text: "You came."}
      - say: {by: ken, text: "You called."}

  door:
    camera: {shot: medium_close_up}
    cast:
      ken: {reference: bob, at: center}
    script:
      - say: {by: ken, text: "Is anybody else coming?", kind: whisper}

  asks:
    camera: {shot: close_up}
    cast:
      hana: {reference: alice, at: center, facing: left}
    script:
      - say: {by: hana, text: "Only us."}

  answers:
    camera: {shot: close_up}
    cast:
      ken: {reference: bob, expression: surprise, at: center}
    script:
      - say: {by: ken, text: "Then why the umbrella?"}

  street:
    camera: {shot: full_shot}
    cast:
      hana: {reference: alice, at: right_third, facing: left}
      ken: {reference: bob, at: left_third}
    staging: [ken left_of hana]
    script:
      - sfx: {text: KRAK, size: medium, prefer: top_center}
      - say: {by: hana, text: "Because it is raining."}
      - say: {by: ken, text: "It always is, here."}

  clock:
    camera: {shot: long_shot}
    cast:
      ken: {reference: bob, expression: sad, at: right_third}
    script:
      - caption: {text: "00:10"}

  phone:
    camera: {shot: medium_shot}
    cast:
      hana: {reference: alice, at: center, facing: left}
    script:
      - say: {by: mother, text: "Hana? Where are you?", off_panel: true}
      - say: {by: hana, text: "Nearly home."}

  wait:
    camera: {shot: medium_shot}
    cast:
      ken: {reference: bob, pose: arms_crossed, at: center}
    script:
      - say: {by: ken, text: "Go. I will wait."}
```

```bash
scenet build manga.scene.yaml
```

To compare, here is the same page with `direction: ltr`. Everything else in the file is the same:

```{code-block} yaml
:caption: western.scene.yaml

# The manga page of 36-right-to-left.scene.yaml, read left to right.
#
# The same document with `direction: ltr`, which is also what a page with no `direction`
# reads as. Put the two side by side: every panel draws the same figures, staged the same
# way, at the same size -- only where each panel sits on the page, and where its lettering
# sits in it, follows the direction.

direction: ltr
page: {size: [1500, 2250], margin: 75, gutter: 30, tier_gutter: 45}
setting: {place: street, time: night, weather: rain}

pages:
  - tiers:
      - panels: [{use: arrival, width: 2}, door]
      - height: 1.4
        columns:
          - {panels: [asks, answers]}
          - width: 1.2
            panels:
              - use: street
                insets: [{use: clock, at: bottom_left, scale: 0.4}]
      - panels: [phone, wait]

panels:
  arrival:
    camera: {shot: long_shot}
    cast:
      hana: {reference: alice, pose: pointing, at: right_third, facing: left}
      ken: {reference: bob, at: left_third}
    staging: [ken left_of hana, hana looking_at ken]
    script:
      - caption: {text: "Shinjuku. Ten past midnight."}
      - say: {by: hana, text: "You came."}
      - say: {by: ken, text: "You called."}

  door:
    camera: {shot: medium_close_up}
    cast:
      ken: {reference: bob, at: center}
    script:
      - say: {by: ken, text: "Is anybody else coming?", kind: whisper}

  asks:
    camera: {shot: close_up}
    cast:
      hana: {reference: alice, at: center, facing: left}
    script:
      - say: {by: hana, text: "Only us."}

  answers:
    camera: {shot: close_up}
    cast:
      ken: {reference: bob, expression: surprise, at: center}
    script:
      - say: {by: ken, text: "Then why the umbrella?"}

  street:
    camera: {shot: full_shot}
    cast:
      hana: {reference: alice, at: right_third, facing: left}
      ken: {reference: bob, at: left_third}
    staging: [ken left_of hana]
    script:
      - sfx: {text: KRAK, size: medium, prefer: top_center}
      - say: {by: hana, text: "Because it is raining."}
      - say: {by: ken, text: "It always is, here."}

  clock:
    camera: {shot: long_shot}
    cast:
      ken: {reference: bob, expression: sad, at: right_third}
    script:
      - caption: {text: "00:10"}

  phone:
    camera: {shot: medium_shot}
    cast:
      hana: {reference: alice, at: center, facing: left}
    script:
      - say: {by: mother, text: "Hana? Where are you?", off_panel: true}
      - say: {by: hana, text: "Nearly home."}

  wait:
    camera: {shot: medium_shot}
    cast:
      ken: {reference: bob, pose: arms_crossed, at: center}
    script:
      - say: {by: ken, text: "Go. I will wait."}
```

![A page of 8 panels. Long shot. A street at night, in the rain. Ken, left; Hana, right, pointing, looking at Ken. Caption: Shinjuku. Ten past midnight. Hana: You came. Ken: You called. Medium close-up. A street at night, in the rain. Ken, centre. Ken, whispering: Is anybody else coming? Close-up. A street at night, in the rain. Hana, centre. Hana: Only us. Close-up. A street at night, in the rain. Ken, centre, surprised. Ken: Then why the umbrella? Full shot. A street at night, in the rain. Ken, centre left; Hana, centre right. Sound effect: KRAK. Hana: Because it is raining. Ken: It always is, here. Long shot. A street at night, in the rain. Ken, centre, sad. Caption: 00:10. Medium shot. A street at night, in the rain. Hana, centre. Mother, off panel: Hana? Where are you? Hana: Nearly home. Medium shot. A street at night, in the rain. Ken, centre, arms crossed. Ken: Go. I will wait.](../images/gallery/37-left-to-right.page-1.svg)

## What the compiler decided

**The reading order changes, but the drawings do not.** With `rtl`:

- You read each tier from the right. The panel `arrival` is at the top right, and the last tier
  ends at the bottom left.
- You read each column from top to bottom, and then go to the column on its left.
- Inside a panel, you read the balloons from the right. A balloon is never both above and to the
  *right* of a balloon that comes before it.
- A caption without `prefer` goes to the top right, where reading starts.
- Suppose somebody speaks with `off_panel: true`, so you did not choose a side. Scenet places the
  balloon high up, on the side where reading starts. The tail goes to the nearer side of the
  panel.

Scenet does not mirror anything in the picture. Hana stands where her `at` says, and looks the way
her `facing` says. The clock is in the corner that you named, and each sound stays near the place
it comes from. Left always means the left of the panel, in `top_left` and in `off_panel: left`,
whatever the reading direction.

**The whole document is read in one direction.** If two panels of a page were read in different
directions, nobody would know which panel comes next. So you cannot write `direction` inside a
single panel. If you do, you get the error
[`panel-direction`](../reference/diagnostics.md#panel-direction):

```{scenet-example}
:gives: panel-direction

cast:
  hana: {reference: alice}
panels:
  first: {}
  second: {direction: rtl}
```

In a comic script, write `direction: rtl` in the front matter. Chapter 9 has an example, [the
manga script](https://creatoan.github.io/scenet/playground/#example=a-manga-script).

## Try it

- [Right to left](https://creatoan.github.io/scenet/playground/#example=right-to-left): this is
  the page you built. Change `direction: rtl` to `direction: ltr`, and compare the result with the
  next example.
- [The same page, left to
  right](https://creatoan.github.io/scenet/playground/#example=left-to-right): give the caption of
  the first panel `prefer: top_left`. Then change the direction. The caption stays at the top
  left.

## Check it

```bash
scenet check manga.scene.yaml western.scene.yaml
```

```text
manga.scene.yaml: ok
western.scene.yaml: ok
```

## What you learned

- With `direction: rtl`, the whole document is read from the top right: the pages, the columns and
  the balloons.
- Only the reading order changes. The people, the sides and the corners you named stay where they
  are.
- You set the direction for the whole document, never for one panel.

## Where to go next

- The last chapter is [What Scenet tells you, and publishing](what_scenet_tells_you.md).
- The language reference describes [`direction`](../reference/language/direction.md#direction).
- The guide to comic scripts has a section about [a manga, right to
  left](../howto/write_a_comic_script.md#a-manga-right-to-left).
