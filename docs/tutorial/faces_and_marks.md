# Faces and marks

A pose moves the body. This chapter is about the face, and about the small signs that comics draw
around a character: drops of sweat flying off a head, stars around somebody who is dizzy, or a
scribble in place of a swear word.

## What you will make

![A strip of 4 panels. Medium shot. Alice, left, scared, sweating, looking at Bob; Bob, right, arms crossed, angry, looking at Alice. Bob: Where is my umbrella? Medium shot. Alice, left, angry, swearing, looking at Bob; Bob, right, arms crossed, angry, looking at Alice. Alice: It was hideous! Medium shot. Alice, left, sad, dizzy, looking at Bob; Bob, right, arms crossed, bored, looking at Alice. Alice: I spun it round. Very fast. Then it was gone. Full shot. Alice, left, surprised; Bob, centre, pointing, shouting, dashing off. Alice: Bob?](../images/gallery/23-emanata.strip.svg)

These four panels tell a short story. Bob asks for his umbrella, and Alice starts to sweat. She
swears when he asks about it, and gets dizzy when she explains what happened. Then Bob runs off in
a cloud of dust, and Alice is left behind, surprised.

## Expressions

An [`expression`](../reference/language/cast.md#castidexpression) is the look on a character's
face. You choose it by name, as you choose a pose. The puppets that come with Scenet have ten
expressions: `neutral`, `happy`, `laughing`, `sad`, `angry`, `shouting`, `surprise`, `scared`,
`coy` and `bored`. These are the faces that comics use most.

```{code-block} yaml
:caption: expressions.scene.yaml

# Ten expressions, which is every face the shipped puppets can make.
#
# An expression is to features what a pose is to joints: the puppet declares feature
# points that ride the head, declares named expressions as a state per feature, and the
# panel selects one by name. Nothing here touches the solver -- a face is still one disc
# that balloons may not cover, exactly as it was.
#
# The vocabulary is Comic Chat's emotion wheel plus `surprise`, which is to say it is a
# **drawing convention**: the small closed set of faces comics actually draw. It is not
# a claim that a person feeling anger produces this face.
#
# Watch the pupils. `looking_at` has always turned a figure toward its target and made
# the space in front of them expensive for a balloon; now it aims their eyes as well.

camera:
  shot: medium_shot

cast:
  alice: {reference: alice, pose: arms_crossed, at: left_third}
  bob:   {reference: bob,   pose: hands_on_hips, at: right_third, facing: left}

staging:
  - alice left_of bob
  - alice ground_shared_with bob
  - alice looking_at bob
  - bob looking_at alice

panels:
  confrontation:
    cast:
      alice: {expression: angry}
      bob:   {expression: shouting}

  surprised:
    cast:
      alice: {expression: neutral}
      bob:   {expression: surprise}

  delighted:
    cast:
      alice: {expression: happy}
      bob:   {expression: laughing}

  unimpressed:
    cast:
      alice: {expression: coy}
      bob:   {expression: bored}

  afraid:
    cast:
      alice: {expression: sad}
      bob:   {expression: scared}
```

![A strip of 5 panels. Medium shot. Alice, left, arms crossed, angry, looking at Bob; Bob, right, hands on hips, shouting, looking at Alice. Medium shot. Alice, left, arms crossed, looking at Bob; Bob, right, hands on hips, surprised, looking at Alice. Medium shot. Alice, left, arms crossed, happy, looking at Bob; Bob, right, hands on hips, laughing, looking at Alice. Medium shot. Alice, left, arms crossed, coy, looking at Bob; Bob, right, hands on hips, bored, looking at Alice. Medium shot. Alice, left, arms crossed, sad, looking at Bob; Bob, right, hands on hips, scared, looking at Alice.](../images/gallery/17-expressions.strip.svg)

The cast, the staging and the camera are written once, beside `panels:`, and all five panels share
them. Each panel changes only the two expressions. Look at the pupils too: `looking_at` turns the
eyes toward the other person.

A big close-up is a good shot for a face. The head fills the panel:

```{code-block} yaml
:caption: face.panel.yaml

# A big close-up, which is the framing that pays for the face rig: the head fills the
# panel, and until expressions existed it was a circle.
#
# One character on purpose. A big close-up of two is not a big close-up for long -- the
# camera retreats to fit them both across the panel, and the note it prints says so.

panel:
  size: [900, 900]

camera:
  shot: big_close_up

cast:
  alice: {reference: alice, expression: angry}

# No lettering. At this framing the head fills the panel and there is nowhere a balloon
# could sit without covering the face, which the compiler refuses to do -- and a silent
# reaction panel is what a letterer would have drawn here anyway.
```

![Big close-up. Alice, centre, angry.](../images/gallery/18-a-face.svg)

## Marks

The signs that a comic draws around a character are called **emanata**. In Scenet, you add them
with [`marks`](../reference/language/cast.md#castidmarks). There are four, and their names come
from the cartoonist Mort Walker:

| Mark | What it shows |
|---|---|
| `plewds` | drops of sweat flying off the head |
| `squeans` | stars around the head of somebody who is dizzy |
| `grawlixes` | a scribble in place of a swear word |
| `briffits` | the dust that somebody leaves behind when they run off |

`marks` is a list, because a character can have several marks at once. Marks also go together with
an expression: Alice can be scared *and* sweating. Save the scene from the top of this chapter:

```{code-block} yaml
:caption: marks.scene.yaml

# Emanata: what a comic draws around a character, rather than on them.
#
# Mort Walker named them in The Lexicon of Comicana, and four of his names are the
# vocabulary: `plewds` fly off a sweating head, `squeans` circle a dizzy one,
# `grawlixes` stand in for an oath, and `briffits` are the dust somebody leaves behind.
#
# They are a list, not a second `expression:`, because they compose -- Alice is scared
# *and* sweating, angry *and* swearing.
#
# Unlike a face, they are drawn outside the head, in the space balloons go, so they
# matter to the layout. How much is the decision this example shows: a balloon pays to
# cover them, so in `oath` Alice's line settles beside her grawlixes rather than on
# them. But they never move anybody. Strip every mark from this file and both
# characters stand exactly where they stand now.
#
# That cuts both ways. The camera frames by the body and makes no room for marks, so
# over the taller character's head, at this framing, they would run off the top of the
# panel -- which is why they are on Alice. Try them on Bob: `scenet build` says so, as
# the example "Marks cut off" shows.

panel:
  size: [1000, 700]

camera:
  shot: medium_shot

cast:
  alice: {reference: alice, at: left_third}
  bob:   {reference: bob,   pose: arms_crossed, at: right_third, facing: left}

staging:
  - alice left_of bob
  - alice ground_shared_with bob
  - alice looking_at bob
  - bob looking_at alice

panels:
  heat:
    cast:
      alice: {expression: scared, marks: [plewds]}
      bob:   {expression: angry}
    script:
      - say: {by: bob, text: "Where is my umbrella?"}

  oath:
    over: heat
    cast:
      alice: {expression: angry, marks: [grawlixes]}
    script:
      - say: {by: alice, text: "It was hideous!", prefer: top_left}

  dizzy:
    over: heat
    cast:
      alice: {expression: sad, marks: [squeans]}
      bob:   {expression: bored}
    script:
      - say: {by: alice, text: "I spun it round. Very fast. Then it was gone."}

  gone:
    camera: {shot: full_shot}
    cast:
      alice: {expression: surprise}
      bob:   {pose: pointing, expression: shouting, marks: [briffits], facing: right}
    staging:
      - alice left_of bob
      - alice ground_shared_with bob
    script:
      - say: {by: alice, text: "Bob?"}
```

```bash
scenet build marks.scene.yaml --strip
```

```text
wrote marks.heat.svg
wrote marks.oath.svg
wrote marks.dizzy.svg
wrote marks.gone.svg
wrote marks.strip.svg
```

Two of the panels say `over: heat`. Each of them starts as a copy of the panel `heat`, and you
write only what is different. [Chapter 7](sequences.md) explains `over`.

## What the compiler decided

**Nothing is written over a face.** For Scenet, a face is a circle, and the circle is the same for
every expression. Scenet never puts a balloon, a caption or a sound on it. This is why the big
close-up has no text: the head fills the panel, and there is no place left for a balloon.

**Marks can move a balloon, but never a character.** Marks are drawn around the head, which is
also where balloons go. Scenet avoids covering them. In the panel `oath`, Alice's balloon goes
beside her grawlixes and not over them. If you delete all the marks from the file, both characters
stay exactly where they are.

**The camera does not make room for marks.** The shot depends only on the body. At this shot,
marks above Bob's head would go past the top of the panel, because he is taller. That is why this
example puts them on Alice. If you put them on Bob, `scenet build` tells you with a
[`cropped-marks`](../reference/diagnostics.md#cropped-marks) note. In the same way, you get a
[`cropped-mouth`](../reference/diagnostics.md#cropped-mouth) note when the edge of the panel cuts
off the mouth of somebody who speaks.

**You can only use the expressions that the puppet has.** There is no expression named `smirking`.
If you write it, `scenet check` reports an
[`unknown-expression`](../reference/diagnostics.md#unknown-expression) error and lists the
expressions that exist:

```{scenet-example}
:gives: unknown-expression

cast:
  alice: {reference: alice, expression: smirking}
```

## Try it

- [Ten expressions](https://creatoan.github.io/scenet/playground/#example=expressions): in each
  panel, give Alice the expression of Bob, and Bob the expression of Alice.
- [A face](https://creatoan.github.io/scenet/playground/#example=a-face): try each of the ten
  expressions in the big close-up.
- [Emanata](https://creatoan.github.io/scenet/playground/#example=emanata): this is the scene you
  built. Move the `plewds` to Bob, and read the note.

## Check it

```bash
scenet check expressions.scene.yaml marks.scene.yaml
```

```text
expressions.scene.yaml: ok
marks.scene.yaml: ok
```

`check` looks up every pose and every expression in the puppet you chose. So it finds an
expression that the puppet does not have, without drawing anything.

## What you learned

- `expression` chooses the look on a character's face, by name. The puppets that come with Scenet
  have ten.
- `marks` is a list of signs to draw around a character: `plewds`, `squeans`, `grawlixes` and
  `briffits`.
- Scenet never puts text over a face. It avoids putting balloons over marks, but it does not move
  anybody or change the camera to make room for marks.

## Where to go next

- The next chapter, [Setting and colour](setting_and_colour.md), is about what is behind the
  characters.
- [Add your own character](../howto/add_your_own_character.md) explains how to make a puppet that
  has its own expressions. [Chapter 10](your_own_art.md) shows one.
- The language reference describes
  [`cast.<id>.expression`](../reference/language/cast.md#castidexpression) and
  [`cast.<id>.marks`](../reference/language/cast.md#castidmarks).
