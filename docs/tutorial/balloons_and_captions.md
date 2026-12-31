# Balloons and captions

All the words of a panel are in its [`script`](../reference/language/script.md), in the order they
are read. This chapter is about the two kinds of text that Scenet puts in a shape of its own. A
**balloon** holds what a character says or thinks. A **caption** is a box of text that is not
attached to a character, such as "Midnight. The docks." The chapter ends with the description of
the panel, for readers who cannot see the picture.

## What you will make

![Medium full shot. The docks at night. Alice, centre, arms crossed; Bob, right, pointing. Caption: Midnight. The docks. Alice: You said he would be here. Caption, inner voice: He had said a great many things. Harbourmaster, off panel: Put that down! Editor's note: Continued next issue.](../images/gallery/16-captions.svg)

This panel has five pieces of text: the place and time in the top corner, a line of dialogue, a
thought that nobody says aloud, the voice of somebody outside the panel, and a note from the
editor. You will not give a position for any of them. At most, you say which part of the panel you
would like.

## Balloon kinds

Each [`say`](../reference/language/script.md#say) line makes one balloon. Its
[`kind`](../reference/language/script.md#saykind) can be `speech`, `whisper`, `shout` or
`thought`. If you do not write a kind, you get `speech`. The kind changes the outline and the tail
of the balloon. It never changes where the balloon goes.

```{code-block} yaml
:caption: kinds.panel.yaml

# Four kinds of balloon: speech, thought, whisper, shout.
#
# The kind changes the outline and the tail, never the placement. A whisper obeys
# exactly the same face-avoidance and reading-order rules as a shout.

panel:
  size: [1300, 900]

camera:
  shot: medium_full_shot

cast:
  alice: {reference: alice, pose: pointing,     at: left_third}
  bob:   {reference: bob,   pose: arms_crossed, at: right_third, facing: left}

staging:
  - alice left_of bob
  - alice ground_shared_with bob

script:
  - say: {by: alice, text: "Did you take the last one?", kind: whisper, prefer: top_left}
  - say: {by: bob,   text: "I did not!",                 kind: shout,   prefer: top_right}
  - say: {by: alice, text: "Then where is it?",          kind: speech,  prefer: bottom_left}
  - say: {by: bob,   text: "She is going to notice.",    kind: thought, prefer: bottom_right}
```

![Medium full shot. Alice, left, pointing; Bob, right, arms crossed. Alice, whispering: Did you take the last one? Bob, shouting: I did not! Alice: Then where is it? Bob, thinking: She is going to notice.](../images/gallery/04-balloon-kinds.svg)

## Zones, and reading order

With [`prefer`](../reference/language/script.md#sayprefer), you say in which part of the panel you
would like the balloon. There are nine zones: top, middle or bottom, each at the left, in the
center or at the right.

This is the weakest wish in the language. A balloon never covers a face, never overlaps another
balloon, and never breaks the reading order. It also stays near the person who speaks. So a
balloon leans toward its zone, but it often does not reach it.

```{code-block} yaml
:caption: zones.panel.yaml

# `prefer:` names one of nine zones -- top/middle/bottom crossed with
# left/center/right.
#
# It is the WEAKEST term in the whole system. Covering a face is illegal, overlapping
# another balloon is illegal, and breaking reading order is illegal; only after all of
# that does a preference get a vote. Change these and watch how often the compiler
# quietly overrules you.

panel:
  size: [1200, 900]

camera:
  shot: full_shot

cast:
  alice: {reference: alice, at: center}

script:
  - say: {by: alice, text: "Top left.",     prefer: top_left}
  - say: {by: alice, text: "Top right.",    prefer: top_right}
  - say: {by: alice, text: "Bottom left.",  prefer: bottom_left}
  - say: {by: alice, text: "Bottom right.", prefer: bottom_right}
```

![Full shot. Alice, centre. Alice: Top left. Alice: Top right. Alice: Bottom left. Alice: Bottom right.](../images/gallery/05-placement-zones.svg)

This example uses the four corners. The other five zones are `top_center`, `middle_left`,
`middle_center`, `middle_right` and `bottom_center`:

```{code-block} yaml
:caption: other-zones.panel.yaml

# The other five zones.
#
# `prefer:` names one of nine zones, top, middle or bottom crossed with left, center or
# right. The four corners have an example of their own; these are the five between them.
#
# A zone is still the weakest wish in the language. A balloon never covers a face, never
# overlaps another balloon and never breaks reading order. It also stays near the person who
# speaks, so it leans toward its zone more than it reaches it.

panel:
  size: [1200, 900]

camera:
  shot: full_shot

cast:
  alice: {reference: alice, at: center}

script:
  - say: {by: alice, text: "Top center.",    prefer: top_center}
  - say: {by: alice, text: "Middle left.",   prefer: middle_left}
  - say: {by: alice, text: "Middle center.", prefer: middle_center}
  - say: {by: alice, text: "Middle right.",  prefer: middle_right}
  - say: {by: alice, text: "Bottom center.", prefer: bottom_center}
```

If you leave `prefer` out, Scenet chooses the place. It always keeps the **reading order**: a
balloon is never both above and to the left of a balloon that comes before it in the script. In
the next example, change the order of the four lines and build again. The balloons move, but you
never have to read up and to the left.

```{code-block} yaml
:caption: order.panel.yaml

# Script order IS reading order, and it is enforced rather than preferred.
#
# A balloon may never sit above AND left of one that precedes it -- checked against
# every predecessor, not just the last one, because the relation is not transitive.
#
# Try reordering these four lines. The layout changes, but it never asks you to read
# up and to the left.

panel:
  size: [1200, 800]

camera:
  shot: medium_full_shot

cast:
  alice: {reference: alice, at: left_third}
  bob:   {reference: bob,   at: right_third, facing: left}

staging:
  - alice left_of bob
  - alice ground_shared_with bob

script:
  - say: {by: alice, text: "First."}
  - say: {by: bob,   text: "Second."}
  - say: {by: alice, text: "Third."}
  - say: {by: bob,   text: "Fourth."}
```

## A voice from off panel

Sometimes the person who speaks is not in the picture. In that case, use
[`off_panel`](../reference/language/script.md#sayoff_panel) to say on which side of the panel they
are: `left`, `right`, `top` or `bottom`. The tail of the balloon then ends at that edge of the
panel. If you write `true` instead of a side, Scenet chooses the left or the right, whichever is
nearer to the balloon.

The speaker you name in [`by`](../reference/language/script.md#sayby) does not have to be in the
cast. Any name works, as long as it follows [the rules for
names](../reference/language/identifiers.md).

```{code-block} yaml
:caption: knock.scene.yaml

# Off-panel speech: a voice from somebody nobody draws.
#
# `off_panel` on a `say` line names a speaker who is not in the cast. The balloon's tail
# ends on the frame, on the speaker's side -- "the tail of the balloon generally butts
# against the panel border" (Blambot) -- named, or, with `off_panel: true`, the nearer of
# left and right to where the balloon was put.
#
# Bob mutters his answer: `size: small` letters it smaller, in a balloon that keeps its room.

panel: {size: [900, 600]}
setting: {place: room, time: night}

panels:
  knock:
    camera: {shot: medium_shot}
    cast:
      bob: {reference: bob, pose: arms_crossed, at: center}
    script:
      - say: {by: caller, text: "Open up!", off_panel: left, kind: shout}
      - say: {by: bob, text: "Who is it?"}
      - say: {by: neighbour, text: "Keep it down in there.", off_panel: right}

  answer:
    over: knock
    camera: {shot: close_up}
    script:
      - say: {by: upstairs, text: "Is everything all right?", off_panel: top}
      - say: {by: bob, text: "Fine. Go back to sleep.", size: small}
      - say: {by: caller, text: "Then open the door.", off_panel: bottom}
      - say: {by: caller, text: "I know you're there.", off_panel: true}
```

![A strip of 2 panels. Medium shot. A room at night. Bob, centre, arms crossed. Caller, off panel, shouting: Open up! Bob: Who is it? Neighbour, off panel: Keep it down in there. Close-up. A room at night. Bob, centre, arms crossed. Upstairs, off panel: Is everything all right? Bob, quietly: Fine. Go back to sleep. Caller, off panel: Then open the door. Caller, off panel: I know you're there.](../images/gallery/32-off-panel.strip.svg)

In the second panel, Bob mutters his answer.
[`size: small`](../reference/language/script.md#saysize) makes the letters of a line smaller, but
the balloon stays as large as it would be with letters of the usual size. The line then looks
quieter. The usual size is `normal`.

## Captions

A [`caption`](../reference/language/script.md#caption) is a box without a tail. Its
[`kind`](../reference/language/script.md#captionkind) says what the text is for:

| Kind | What it is | How it is lettered |
|---|---|---|
| `locale` | where and when the panel happens | italic |
| `monologue` | what somebody thinks | italic |
| `spoken` | what somebody outside the panel says; [`by`](../reference/language/script.md#captionby) gives their name | upright, in quotation marks |
| `editorial` | a note from the editor, such as "Continued next issue." | italic |

Save the panel from the top of this chapter:

```{code-block} yaml
:caption: captions.panel.yaml

# Four kinds of caption: locale, monologue, spoken and editorial.
#
# A caption is the panel speaking in its own voice, which is how a comic says where and
# when it happens without a character having to explain it out loud. The vocabulary is
# the letterers' own: three of the four are set in italic, and `spoken` -- somebody
# talking from off panel -- takes quotation marks instead.
#
# Captions are placed by the same machinery as balloons, so they never cover a face and
# they take their turn in reading order. What differs is the pull: a balloon mildly
# dislikes the panel edge, and a caption is looking for exactly that corner.

panel:
  size: [1400, 950]

camera:
  shot: medium_full_shot

setting:
  place: docks
  time: night

cast:
  alice: {reference: alice, pose: arms_crossed, at: left_third}
  bob:   {reference: bob,   pose: pointing,     at: right_third, facing: left}

staging:
  - alice left_of bob
  - alice ground_shared_with bob

script:
  - caption: {text: "Midnight. The docks.", kind: locale, prefer: top_left}
  - say: {by: alice, text: "You said he would be here."}
  - caption: {text: "He had said a great many things.", kind: monologue, prefer: middle_right}
  - caption: {text: "Put that down!", kind: spoken, by: harbourmaster, prefer: bottom_left}
  - caption: {text: "Continued next issue.", kind: editorial, prefer: bottom_right}
```

```bash
scenet build captions.panel.yaml
```

```text
wrote captions.svg
```

The [`tone`](../reference/language/script.md#captiontone) of a caption is the colour of its box.
There are four tones:

- `paper` is the colour of the page. It is the one you get if you do not choose.
- `pale` is a light grey.
- `ink` is almost black, with light letters.
- `warm` is the classic yellow of comics. You see the yellow only in a panel drawn in colour,
  which [chapter 6](setting_and_colour.md) explains.

Against a pale sky at noon, you can hardly see a `paper` box. That is when `pale` and `ink` are
useful:

```{code-block} yaml
:caption: tones.panel.yaml

# Three caption tones, over the background that makes the point.
#
# A caption box is opaque, so its lettering was never at risk: the text sits on the fill
# whatever is behind it. What was at risk is the *box*. On a clear day the atmosphere is
# `#eeeeee`, and the white box that every caption has been since captions shipped is
# 1.16:1 against it -- legible, and invisible. Only the stroke separates it at all.
#
# So the failing case is the pale end, not the dark one, and this panel is that case:
# a noon sky, with the same three boxes tucked into three corners of it. `paper` all but
# vanishes into the sky, `pale` sits on it quietly, and `ink` reads at 17.16:1 -- which
# costs the lettering an inversion, because black type on a near-black box is not
# lettering, it is a filled rectangle.
#
# The values are rungs of the same ladder the backdrop uses, not a second palette.

panel:
  size: [1400, 900]

camera:
  shot: long_shot

setting:
  place: field
  horizon: low
  time: day

cast:
  alice: {reference: alice, pose: standing_neutral, at: center}

script:
  - caption: {text: "Noon. Nothing for miles.", kind: locale, tone: paper, prefer: top_left}
  - caption: {text: "She had walked since dawn.", kind: monologue, tone: pale, prefer: top_right}
  - caption: {text: "Continued next issue.", kind: editorial, tone: ink, prefer: bottom_right}
```

![Long shot. A field by day. Alice, centre. Caption: Noon. Nothing for miles. Caption, inner voice: She had walked since dawn. Editor's note: Continued next issue.](../images/gallery/22-caption-tones.svg)

## What the panel shows, in words

The [`description`](../reference/language/description.md) says what the panel shows, for a reader
who cannot see it. A screen reader, a program that reads the screen aloud, says the description
first. Then it says the words of the panel, in order.

Scenet draws nothing from the description. In the next example, Alice looks bored because of her
[`expression`](../reference/language/cast.md#castidexpression), which is the subject of [chapter
5](faces_and_marks.md). The description only says so in words.

```{code-block} yaml
:caption: described.panel.yaml

# A description: what the panel shows, in words, for a reader who cannot see it.
#
# A screen reader says it first, before what is said in the panel. Nothing is drawn from it:
# Alice looks bored because of `expression: bored`, not because the description says so.
# Leave it out and Scenet describes the panel itself -- the shot, the setting, and who is
# where.
#
# Bob's line is lettered at `size: normal`, the default, written out here beside Alice's
# `size: small` to compare the two.

description: >-
  Late at night in a living room, Bob points at something off to the side, beaming. Alice
  watches him, bored stiff.

panel:
  size: [1000, 650]

camera:
  shot: full_shot

setting:
  place: room
  time: night

cast:
  alice: {reference: alice, at: left_third, expression: bored}
  bob:   {reference: bob,   at: right_third, facing: left, pose: pointing, expression: happy}

staging:
  - alice left_of bob
  - alice looking_at bob

script:
  - say: {by: bob, text: "And that is the branch line to the harbour.", size: normal}
  - say: {by: alice, text: "Fascinating.", size: small}
```

![Late at night in a living room, Bob points at something off to the side, beaming. Alice watches him, bored stiff. Bob: And that is the branch line to the harbour. Alice, quietly: Fascinating.](../images/gallery/45-a-description.svg)

If you leave the description out, Scenet writes one. It gives the shot, the setting, and where
each person is. All the other pictures on this page have a description that Scenet wrote, as their
alternative text.

## What the compiler decided

**A caption goes to a corner.** Scenet places captions in the same way as balloons, so they do not
cover faces and they follow the reading order. There is one difference: Scenet tries to keep
balloons a little away from the edge of the panel, but it puts captions right in a corner. A
caption without `prefer` goes to the corner where reading starts.

**Scenet adds the quotation marks.** For a `spoken` caption, you write only the words. Scenet puts
the quotation marks around them.

**Every tail points to a mouth.** Scenet draws the tail of each balloon to the mouth of the person
who speaks, and goes around the other balloons. When the speaker is off panel, the tail goes to
the edge of the panel.

**Only a `spoken` caption has a speaker.** The other kinds of caption are not spoken by a
character. If you write `by` on one of them, you get the error
[`caption-speaker`](../reference/diagnostics.md#caption-speaker):

```{scenet-example}
:gives: caption-speaker

cast:
  alice: {reference: alice}
script:
  - caption: {text: "Midnight.", kind: locale, by: alice}
```

If the speaker of a `say` line is not in the cast, and you did not write `off_panel`, you get the
error [`unknown-actor`](../reference/diagnostics.md#unknown-actor). Scenet would not know where to
point the tail.

## Try it

- [Every balloon kind](https://creatoan.github.io/scenet/playground/#example=balloon-kinds): give
  every line `kind: shout`. The outlines change, but the balloons stay where they are.
- [Placement zones](https://creatoan.github.io/scenet/playground/#example=placement-zones): ask
  for `top_left` four times, and see where the other three balloons go.
- [The other five zones](https://creatoan.github.io/scenet/playground/#example=the-other-zones):
  delete every `prefer`.
- [Reading order](https://creatoan.github.io/scenet/playground/#example=reading-order): move
  "Fourth." to the top of the script.
- [Captions](https://creatoan.github.io/scenet/playground/#example=captions): this is the panel
  you built. Delete the `prefer` lines, one at a time.
- [Caption tones](https://creatoan.github.io/scenet/playground/#example=caption-tones): set
  `time: night`, and see which box is now the easiest to see.
- [A warm caption](https://creatoan.github.io/scenet/playground/#example=warm-caption): this one
  has the yellow box. Delete `palette: tinted` to see the same box in grey.
- [Off-panel speech](https://creatoan.github.io/scenet/playground/#example=off-panel): change
  `off_panel: left` to `off_panel: right`.
- [Looking off panel](https://creatoan.github.io/scenet/playground/#example=looking-off-panel):
  Bob looks toward somebody who is not in the picture, with `bob looking_at carol`.
- [A description](https://creatoan.github.io/scenet/playground/#example=a-description): delete the
  description. Scenet writes another one, which you can read in the `<title>` of the picture.

## Check it

```bash
scenet check captions.panel.yaml knock.scene.yaml described.panel.yaml
```

```text
captions.panel.yaml: ok
knock.scene.yaml: ok
described.panel.yaml: ok
```

`check` can also give you a note. For example, if you put too many words in one balloon, you get a
[`word-limit`](../reference/diagnostics.md#word-limit) note. The file is still `ok`. The [last
chapter](what_scenet_tells_you.md) shows an example.

## What you learned

- Each `say` line makes a balloon. There are four kinds. The kind changes the outline and the
  tail, not the place.
- `prefer` says which of the nine zones you would like. It is only a wish, but the reading order
  is a rule.
- `off_panel` is for a speaker who is not in the picture. `size: small` is for a line that
  somebody mutters.
- A `caption` is a box of text without a tail. Its kind is `locale`, `monologue`, `spoken` or
  `editorial`. Its `tone` is `paper`, `pale`, `ink` or `warm`.
- `description` is what a screen reader says about the panel. If you do not write one, Scenet
  does.

## Where to go next

- The next chapter, [Lettering and sound](lettering_and_sound.md), is about the letters
  themselves.
- [Make accessible output](../howto/make_accessible_output.md) explains what a screen reader says.
- The language reference describes each key: [`say`](../reference/language/script.md#say),
  [`caption`](../reference/language/script.md#caption),
  [`caption.prefer`](../reference/language/script.md#captionprefer),
  [`caption.text`](../reference/language/script.md#captiontext) and
  [`description`](../reference/language/description.md#description).
