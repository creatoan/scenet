# Camera and staging

In the first chapter you used a camera and three staging sentences. This chapter explains them in
full. You will see the nine shots and the three camera angles, the poses, the direction each
person faces, and every relation that `staging` can describe. At the end, you will see what
happens when two of your instructions disagree.

## What you will make

![Medium shot. Back, left, hands on hips, behind Near; Near, centre left, arms crossed, in front of Far; Far, centre right, pointing. Far: Move.](../images/gallery/09-depth.svg)

The panel has three people, side by side. You do not give any coordinates. You say who stands to
the left of whom and who is drawn in front of whom, and Scenet places them.

## The shot

A shot says how much of the body you see. `full_shot` shows the whole body, down to the feet.
`medium_shot` cuts the body at the waist, and `close_up` cuts it at the shoulders. So the name of
a shot tells you where the bottom of the frame cuts the body. It does not tell you what share of
the panel the person fills.

This file draws the same person at each of the nine shots, from the widest to the closest:

```{code-block} yaml
:caption: shots.scene.yaml

# Every shot type, on the same character, from widest to tightest.
#
# A shot type is a crop landmark plus headroom, measured in HEAD-HEIGHTS -- not as a
# fraction of panel height. Watch where the frame cuts the body as you go down: feet,
# feet, knees, mid-thigh, waist, chest, shoulders, chin, eyes.
#
# `medium_full_shot` and `cowboy_shot` are NOT synonyms, though they were briefly
# implemented as though they were. Medium full cuts at the knees; the cowboy shot cuts
# at mid-thigh, a framing that comes from 1930s Westerns needing the holster in frame.
#
# The two widest shots leave ground beneath the feet. That is footroom, and it is not
# decoration: the crop lands the FEET landmark on the frame edge, but the shin is drawn
# as a round-capped stroke that continues past it, so without footroom a long shot
# clipped the feet off.

panel: {size: [420, 560]}
lettering: {size: 26}

cast:
  alice: {reference: alice, pose: standing_neutral}

panels:
  long_shot:
    camera: {shot: long_shot}
    script: [{caption: {text: long shot}}]
  full_shot:
    camera: {shot: full_shot}
    script: [{caption: {text: full shot}}]
  medium_full_shot:   # knees
    camera: {shot: medium_full_shot}
    script: [{caption: {text: medium full shot}}]
  cowboy_shot:        # mid-thigh
    camera: {shot: cowboy_shot}
    script: [{caption: {text: cowboy shot}}]
  medium_shot:
    camera: {shot: medium_shot}
    script: [{caption: {text: medium shot}}]
  medium_close_up:
    camera: {shot: medium_close_up}
    script: [{caption: {text: medium close up}}]
  close_up:
    camera: {shot: close_up}
    script: [{caption: {text: close up}}]
  # A face this near leaves no room for a caption, and lettering never covers a face.
  big_close_up: {camera: {shot: big_close_up}}
  extreme_close_up: {camera: {shot: extreme_close_up}}
```

![A strip of 9 panels. Long shot. Alice, centre. Caption: long shot. Full shot. Alice, centre. Caption: full shot. Medium full shot. Alice, centre. Caption: medium full shot. Cowboy shot. Alice, centre. Caption: cowboy shot. Medium shot. Alice, centre. Caption: medium shot. Medium close-up. Alice, centre. Caption: medium close up. Close-up. Alice, centre. Caption: close up. Big close-up. Alice, centre. Extreme close-up. Alice, centre.](../images/gallery/02-shot-ladder.strip.svg)

A file with several panels is called a **scene**. Everything written beside `panels:`, at the same
level, is shared by all the panels. Each panel then adds what is different about it, which here is
only its camera. [Chapter 7](sequences.md) explains scenes. For now, read each line under
`panels:` as one panel.

```bash
scenet build shots.scene.yaml --strip
```

This command writes one SVG for each panel, from `shots.long_shot.svg` to
`shots.extreme_close_up.svg`. Because of `--strip`, it also writes `shots.strip.svg`, which shows
all the panels side by side, as above.

## The angle

[`camera.angle`](../reference/language/camera.md#cameraangle) says how high the camera is: `low`,
`eye_level` or `high`. Scenet's drawings are flat, so the angle does not change the shape of a
person. It changes the empty space above their head. With a low camera there is less space, and
the person seems to tower over you. With a high camera there is more.

```{code-block} yaml
:caption: angles.scene.yaml

# The three camera heights, at one shot type.
#
# This compiler is orthographic, so an angle cannot foreshorten anything. What it
# changes is HEADROOM -- the air above the head -- which is the cue readers actually
# take from an angle, and one that survives being drawn flat.
#
# A low camera looks up and the subject looms, so headroom tightens. A high camera
# looks down and it opens out.

panel: {size: [600, 620]}
lettering: {size: 34}
camera: {shot: medium_close_up}

cast:
  bob: {reference: bob, pose: hands_on_hips}

panels:
  low:
    camera: {angle: low}
    script: [{caption: {text: low}}]
  eye_level:
    camera: {angle: eye_level}
    script: [{caption: {text: eye level}}]
  high:
    camera: {angle: high}
    script: [{caption: {text: high}}]
```

![A strip of 3 panels. Medium close-up, from a low angle. Bob, centre, hands on hips. Caption: low. Medium close-up. Bob, centre, hands on hips. Caption: eye level. Medium close-up, from a high angle. Bob, centre, hands on hips. Caption: high.](../images/gallery/03-camera-angles.strip.svg)

## Where each one stands, and how

For each person in the cast, you can set three things. All of them are optional:

- [`at`](../reference/language/cast.md#castidat) is where you would like the person to stand
  across the panel: `left_edge`, `left_third`, `center`, `right_third` or `right_edge`.
- [`facing`](../reference/language/cast.md#castidfacing) is the direction the person faces, `left`
  or `right`. Their eyes look that way too.
- [`pose`](../reference/language/cast.md#castidpose) is the name of one of the poses of their
  puppet. A **puppet** is a character that Scenet can draw. A pose is a list of angles for its
  joints, not a separate drawing, so every pose works in both directions.

Every puppet of a person has the same ten [core
poses](../reference/language/puppet.md#the-core-vocabulary), and a puppet may have more of its
own. The page below shows the ten, with `bob` facing left in each.

In `cast`, the name before the colon is who the person is in your file, and `reference` is the
puppet that draws them. So the same puppet can play two different people.

```{code-block} yaml
:caption: poses.scene.yaml

# A pose is a set of joint angles, not a drawing -- which is what avoids one image
# per pose per expression per facing direction.
#
# The ten core poses: every puppet of a person has them all, so a panel that keeps to
# these can cast any. Bob faces the other way in each, with the same angles.
#
# A shot frames a figure in its pose: somebody seated has their feet on the floor and their
# head near the top of the panel, on a chair that is not drawn.

page: {size: [1500, 2600], margin: 50, gutter: 24}
lettering: {size: 24}

camera: {shot: full_shot}
cast:
  alice: {reference: alice, at: left_third}
  bob: {reference: bob, at: right_third, facing: left}
staging: [alice left_of bob, alice ground_shared_with bob]

pages:
  - tiers:
      - panels: [stand, cross]
      - panels: [hips, point]
      - panels: [wave, think]
      - panels: [shrug, walk]
      - panels: [run, sit]

panels:
  stand:
    cast: {alice: {pose: standing_neutral}, bob: {pose: standing_neutral}}
    script: [{caption: {text: standing_neutral}}]
  cross:
    cast: {alice: {pose: arms_crossed}, bob: {pose: arms_crossed}}
    script: [{caption: {text: arms_crossed}}]
  hips:
    cast: {alice: {pose: hands_on_hips}, bob: {pose: hands_on_hips}}
    script: [{caption: {text: hands_on_hips}}]
  point:
    cast: {alice: {pose: pointing}, bob: {pose: pointing}}
    script: [{caption: {text: pointing}}]
  wave:
    cast: {alice: {pose: waving}, bob: {pose: waving}}
    script: [{caption: {text: waving}}]
  shrug:
    cast: {alice: {pose: shrugging}, bob: {pose: shrugging}}
    script: [{caption: {text: shrugging}}]
  think:
    cast: {alice: {pose: thinking}, bob: {pose: thinking}}
    script: [{caption: {text: thinking}}]
  walk:
    cast: {alice: {pose: walking}, bob: {pose: walking}}
    script: [{caption: {text: walking}}]
  run:
    cast: {alice: {pose: running}, bob: {pose: running}}
    script: [{caption: {text: running}}]
  sit:
    cast: {alice: {pose: sitting}, bob: {pose: sitting}}
    script: [{caption: {text: sitting}}]
```

![A page of 10 panels. Full shot. Alice, left; Bob, right. Caption: standing_neutral. Full shot. Alice, left, arms crossed; Bob, right, arms crossed. Caption: arms_crossed. Full shot. Alice, left, hands on hips; Bob, right, hands on hips. Caption: hands_on_hips. Full shot. Alice, left, pointing; Bob, right, pointing. Caption: pointing. Full shot. Alice, left, waving; Bob, right, waving. Caption: waving. Full shot. Alice, left, thinking; Bob, right, thinking. Caption: thinking. Full shot. Alice, centre left, shrugging; Bob, centre right, shrugging. Caption: shrugging. Full shot. Alice, centre left, walking; Bob, centre right, walking. Caption: walking. Full shot. Alice, left, running; Bob, centre, running. Caption: running. Full shot. Alice, left, sitting; Bob, right, sitting. Caption: sitting.](../images/gallery/11-poses.page-1.svg)

## Staging

[`staging`](../reference/language/staging.md) is a list of short sentences, such as
`alice left_of bob`. Each sentence has a subject, a
[predicate](../reference/language/staging.md#stagingpredicate) and an object. The predicate is the
word in the middle, which says how the two people are related. There are six:

| Predicate | What it says | What it changes |
|---|---|---|
| `left_of`, `right_of` | who stands to the left of whom | where they stand; Scenet always respects it |
| `in_front_of`, `behind` | who is drawn over whom | the drawing order; nobody moves |
| `looking_at` | where the eyes look | nobody moves, but Scenet tries to keep balloons out of the way of the look |
| `ground_shared_with` | both people's feet are on the same line | how high they stand |

Now save the panel from the top of this chapter:

```{code-block} yaml
:caption: depth.panel.yaml

# Who is drawn in front, and the two ways to say every order.
#
# `in_front_of` and `behind` say who is drawn over whom. They move nobody: Scenet always
# keeps people apart. So the order shows only where the marks around one head, such as
# drops of sweat, reach another person. Here nobody has marks.
#
# `left_of` and `right_of` are the same relation written from either end. Both are
# resolved into a single linear ordering at parse time, because Cassowary is a linear
# solver and cannot express the disjunction "A left of B OR B left of A". Any construct
# that reintroduces a disjunction has to be resolved in the frontend, not the solver.

panel:
  size: [1200, 800]

camera:
  shot: medium_shot

cast:
  back:  {reference: alice, pose: hands_on_hips, at: left_edge}
  near:  {reference: bob,   pose: arms_crossed,  at: center, facing: left}
  far:   {reference: alice, pose: pointing,      at: right_third}

staging:
  - back left_of near
  - far right_of near
  - near in_front_of far
  - back behind near

script:
  - say: {by: far, text: "Move.", prefer: top_right}
```

```bash
scenet build depth.panel.yaml
```

```text
wrote depth.svg
depth.panel.yaml: note: camera-retreated: camera retreated to 75% of the requested 'medium_shot' framing so the cast would fit across the panel
```

You can also write a sentence in a longer form, with its
[`subject`](../reference/language/staging.md#stagingsubject), its
[`predicate`](../reference/language/staging.md#stagingpredicate) and its
[`object`](../reference/language/staging.md#stagingobject) each under its own name. Both forms
mean the same, and you can use both in one list. The longer form is easier to write for a program.

```{code-block} yaml
:caption: spelled-out.panel.yaml

# Staging, spelled out.
#
# `alice left_of bob` is a convenience. Underneath, every relation is a subject, a
# predicate and an object, and it may be written that way: the form a program that writes
# Scenet finds easiest to produce. The two forms mix freely, and mean the same.

panel:
  size: [1100, 700]

camera:
  shot: full_shot

cast:
  alice: {reference: alice, at: left_third}
  bob:   {reference: bob,   at: right_third, facing: left}

staging:
  - {subject: alice, predicate: left_of, object: bob}
  - {subject: bob, predicate: looking_at, object: alice}
  - alice ground_shared_with bob

script:
  - say: {by: bob, text: "Subject, predicate, object."}
  - say: {by: alice, text: "Like a scene graph."}
```

## What the compiler decided

**The camera stepped back**, as in the first chapter. At a medium shot, three people do not fit
side by side in this panel, so Scenet drew all three at 75% of the size that shot asks for.

**People never overlap.** Scenet always keeps them apart. When you write `near in_front_of far`,
Scenet draws `near` after `far`, but it moves neither of them. You see the difference only when
the [marks](faces_and_marks.md) around one head, such as drops of sweat, reach the other person.
The person in front then covers those marks.

**`far right_of near` means the same as `near left_of far`.** Before Scenet places anybody, it
puts all these sentences together into one order, from left to right. Scenet never guesses who
stands to the left of whom. If the order matters to you, write it.

**When the order and the place disagree, the order wins.** `at` is only a wish. In this example,
Alice asks for the right side, but the staging says that she is to the left of Bob. She is drawn
on the left:

```{scenet-example}
camera: {shot: full_shot}
cast:
  alice: {reference: alice, at: right_third}
  bob: {reference: bob, at: left_third, facing: left}
staging: [alice left_of bob]
```

**An order that goes round in a circle is an error.** Alice cannot be to the left of Bob while Bob
is to the left of Alice. Scenet draws nothing, and `scenet check` reports an
[`ordering-cycle`](../reference/diagnostics.md#ordering-cycle):

```{scenet-example}
:gives: ordering-cycle

cast:
  alice: {reference: alice}
  bob: {reference: bob}
staging:
  - alice left_of bob
  - bob left_of alice
```

Two other mistakes are reported in the same way. A sentence about one person only, such as
`alice left_of alice`, is a
[`reflexive-relation`](../reference/diagnostics.md#reflexive-relation). A name that is not in the
cast is an [`unknown-actor`](../reference/diagnostics.md#unknown-actor).

## Try it

- [The shot ladder](https://creatoan.github.io/scenet/playground/#example=shot-ladder): give the
  cast `pose: hands_on_hips`. Each shot still cuts the body at the same place.
- [Camera angles](https://creatoan.github.io/scenet/playground/#example=camera-angles): set
  `shot: full_shot`, and see how the space above the head changes with each angle.
- [Gaze steers balloons](https://creatoan.github.io/scenet/playground/#example=gaze): delete the
  two `looking_at` lines. The people stay where they are, but the balloons move.
- [Ground and height](https://creatoan.github.io/scenet/playground/#example=ground-and-height):
  delete `ground_shared_with`. Scenet then frames each person separately.
- [Who is drawn in front](https://creatoan.github.io/scenet/playground/#example=depth): this is
  the panel you built. Change `near in_front_of far` to `near behind far`. Nobody moves.
- [Poses and facing](https://creatoan.github.io/scenet/playground/#example=poses): make everybody
  face left, with `facing: left`.
- [Staging, spelled
  out](https://creatoan.github.io/scenet/playground/#example=staging-spelled-out): write the last
  sentence in the longer form too.

## Check it

```bash
scenet check depth.panel.yaml spelled-out.panel.yaml
```

```text
depth.panel.yaml: ok
spelled-out.panel.yaml: ok
```

You can give `scenet check` several files at once. If you misspell a predicate, for example
`left_off`, it reports an [`invalid-field`](../reference/diagnostics.md#invalid-field) and lists
the six predicates that exist.

## What you learned

- A shot is named after the place where the frame cuts the body. There are nine shots, and each
  panel has one camera. The angle changes the space above the head.
- `at` is where you would like a person to stand, and `facing` is the direction they face. A
  `pose` is one of the poses of their puppet.
- `staging` says who is to the left of whom, who is drawn in front, who looks at whom, and who
  stands on the same ground. You can write short sentences or the longer form.
- Scenet always respects an order. A place is only a wish.
- It is an error to write orders that go round in a circle, to relate a person to themselves, or
  to name somebody who is not in the cast.

## Where to go next

- The next chapter is [Balloons and captions](balloons_and_captions.md).
- [Shot types](../reference/shot_types.md) defines each shot exactly.
- The language reference has a page for [`camera`](../reference/language/camera.md) and its
  [`camera.shot`](../reference/language/camera.md#camerashot), for
  [`cast`](../reference/language/cast.md), and for [`staging`](../reference/language/staging.md).
