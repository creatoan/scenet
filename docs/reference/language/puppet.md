# Puppet files

A {term}`puppet` of your own is a `*.puppet.yaml` file: a skeleton in its own units, the parts
drawn on it, the landmarks a shot crops at, a face, and the poses and expressions it can take, by
name. A [cast member](cast.md#castidreference) names it by its path, relative to the document, and
the compiler reads only what that cast names. What the solver sees of it, and why, is in the
[asset contract](../asset_contract.md#skeletal-puppets); this page has a card for every key.

Every fault in a puppet file is `puppet-file`: at the key that is wrong, in the puppet file, when the
document naming it is checked as a file, and on the line naming it otherwise. Its schema is
`scenet schema --puppet`, which an editor associates with `*.puppet.yaml`; what no schema can say --
landmarks increasing downward, a skeleton that is a tree, every joint a part or a pose names
declared -- `scenet check` does.

## A puppet file

Every card below points here. This is Pip, the gallery's puppet, five heads tall; the panel after it
casts Pip beside Alice.

```{literalinclude} ../../../examples/gallery/puppets/pip.puppet.yaml
:language: yaml
:caption: puppets/pip.puppet.yaml
```

```{scenet-example}
:beside: examples/gallery
:playground: a-puppet-of-your-own

camera: {shot: full_shot}
cast:
  alice: {reference: alice, at: left_third}
  pip: {reference: puppets/pip.puppet.yaml, pose: arms_up, expression: happy, at: right_third, facing: left}
staging: [alice ground_shared_with pip]
```

## The numbers

**Normative.** Every number in a puppet file has a range, and one out of it is a `puppet-file`
finding that says the range:

| A number | Range |
|---|---|
| An offset, or a corner of a shape | -100 000 to 100 000 of the puppet's units |
| A width, a radius, `units_per_head`, a landmark below `head_top` | 0.001 to 100 000 units |
| The size of a face feature | 0 to 100 000 units |
| The angle of a joint in a pose | -360 to 360 degrees |

So a puppet may be measured in the pixels of a large drawing, in heads, or in metres.

A puppet has at most 200 joints, 200 anchors, 200 poses and 200 expressions, and a pose turns at most
200 joints; [`parts`](#parts) and [`points`](#partspoints) have limits of their own.

## The core vocabulary

**Normative.** Every puppet, shipped or supplied, declares every pose of the core vocabulary of its
[body plan](#body_plan), and every puppet with a face every expression of it, whatever its plan; a
puppet with no face features has nothing for an expression to move, and takes every one, drawn
alike. So a document that keeps to the core is valid with any puppet of that plan: a model that
writes only these cannot name a pose the puppet lacks. A puppet may declare more poses and
expressions, which are its own, Pip's `arms_up` say; a document that names one works
with that puppet.

| | The core vocabulary |
|---|---|
| Poses of a `human` | `standing_neutral`, `arms_crossed`, `hands_on_hips`, `pointing`, `walking`, `running`, `sitting`, `waving`, `shrugging`, `thinking` |
| Poses of a `quadruped` | `standing_neutral`, `sitting`, `lying`, `running` |
| Expressions | `neutral`, `happy`, `sad`, `angry`, `surprise`, `scared`, `bored`, `coy`, `laughing`, `shouting` |

What a person does in each core pose, which is what a puppet of your own should draw:

| Pose | The figure |
|---|---|
| `standing_neutral` | stands, arms at its sides |
| `arms_crossed` | stands, forearms crossed over the chest |
| `hands_on_hips` | stands, elbows out, a hand at each hip |
| `pointing` | stands, one arm held out toward the side it faces |
| `walking` | takes a step, one arm forward and the other back |
| `running` | leans into a long stride, elbows bent, one foot kicked back |
| `sitting` | sits upright, thighs level, hands on the lap; the seat is not drawn |
| `waving` | stands, one hand raised |
| `shrugging` | stands, shoulders lifted, both hands out to the sides |
| `thinking` | stands, a hand at the chin, the other arm under its elbow |

A later plan adds a row of its own to the vocabulary and changes none above it.

`standing_neutral` and `neutral` are what a cast member gets when it names no pose or expression. A
puppet file that leaves out one of them is a `puppet-file` finding, in the puppet file, at its
`poses` or `expressions`. The JSON Schema offers the core names for every cast member's `pose` and
`expression` -- the poses of a `human`, the plan a puppet has unless it says otherwise -- and for
one whose `reference` names a shipped puppet, that puppet's names only; a supplied puppet's own
names, a quadruped's core among them, are checked by `scenet check`, which reads the file.

## `name`

<!-- facts: name -->
The name a cast member's `reference` uses.

| | |
|---|---|
| Where | A puppet file, a `.puppet.yaml`. Not in a comic script |
| Type | text |
| Default | none: required |
| Since | 0.13 |
| Diagnostics | [`puppet-file`](../diagnostics.md#puppet-file) |
<!-- /facts -->

The name the puppet goes by in messages and in Panel Core. A cast member names a puppet file by its
path, not by this, so two files may share a name without either shadowing the other or a shipped
puppet. See [the example](#a-puppet-file).

## `units_per_head`

<!-- facts: units_per_head -->
How many of the puppet's own units one head height is.

| | |
|---|---|
| Where | A puppet file, a `.puppet.yaml`. Not in a comic script |
| Type | a number |
| Values | 0.001 to 100000 |
| Default | none: required |
| Since | 0.13 |
| Diagnostics | [`puppet-file`](../diagnostics.md#puppet-file) |
<!-- /facts -->

The puppet's own unit, against the one measure every shot is defined in: a head height. Every
length in the file is in the puppet's units, landmarks among them. A figure is as tall as its
`feet` landmark says: divided by this, that is its height in heads -- Pip is five, Alice seven and a
half. See
[the example](#a-puppet-file).

## `body_plan`

<!-- facts: body_plan -->
What kind of body it has, which decides the landmarks and core poses it declares.

| | |
|---|---|
| Where | A puppet file, a `.puppet.yaml`. Not in a comic script |
| Type | a name |
| Values | `human`, `quadruped` |
| Default | `human` |
| Since | 0.16 |
| Diagnostics | [`puppet-file`](../diagnostics.md#puppet-file) |
<!-- /facts -->

What kind of body the puppet has: `human`, the default, or `quadruped`. The plan decides which
[landmarks](#landmarks) the puppet must declare and which poses of [the core
vocabulary](#the-core-vocabulary) it must have. It decides nothing in placement: every
figure's face is held in the panel by one rule, whatever its plan (see [A figure wider than its
panel](../shot_types.md#a-figure-wider-than-its-panel)). Shots frame a quadruped by a crop
landmark and a headroom in head heights, as they frame a person. A puppet file that leaves it out
is a human, so every file written before body plans means what it meant. See
[the example](#a-puppet-file), and a quadruped in the
[asset contract](../asset_contract.md#body-plans).

## `landmarks`

<!-- facts: landmarks -->
Each vertical body landmark, as a distance down from the top of the head, in the puppet's own units: the crop lines a shot type names.

| | |
|---|---|
| Where | A puppet file, a `.puppet.yaml`. Not in a comic script |
| Type | a mapping |
| Default | none: required |
| Since | 0.13 |
| Diagnostics | [`puppet-file`](../diagnostics.md#puppet-file) |
<!-- /facts -->

The nine crop lines a shot names, each as a distance down from the top of the head, in the
puppet's units:
`head_top`, `eyes`, `chin`, `shoulders`, `chest`, `waist`, `mid_thigh`, `knees` and `feet`. A
`human` declares all nine, because any shot may crop at any of them; a `quadruped` declares
`head_top`, `eyes`, `chin` and `feet`, and any of the others it likes. Whatever is declared must
increase downward. A shot that names a landmark the puppet leaves out crops at the next one it
declares below, so it shows more, never less: the
[landmark requirements](../asset_contract.md#landmark-requirements) give the table. What each shot
does with them is in [Shot types](../shot_types.md). They are those of
`standing_neutral`: [a pose moves them](../shot_types.md#a-figure-in-a-pose). See
[the example](#a-puppet-file).

## `landmarks.head_top`

<!-- facts: landmarks.head_top -->
The origin every other landmark is measured down from.

| | |
|---|---|
| Where | A puppet file, a `.puppet.yaml`. Not in a comic script |
| Type | `0` |
| Values | `0` |
| Default | none: required |
| Since | 0.13 |
| Diagnostics | [`puppet-file`](../diagnostics.md#puppet-file) |
<!-- /facts -->

The origin every other landmark is measured down from, so it is `0`. See
[the example](#a-puppet-file).

## `joints`

<!-- facts: joints -->
The skeleton, by joint name.

| | |
|---|---|
| Where | A puppet file, a `.puppet.yaml`. Not in a comic script |
| Type | a mapping |
| Default | none: required |
| Since | 0.13 |
| Diagnostics | [`puppet-file`](../diagnostics.md#puppet-file) |
<!-- /facts -->

The skeleton, by joint name: a tree rooted at [`root`](#root), every joint reaching it through its
parents. A joint's pose angle rotates the bone arriving at it *and* everything below it, which is
what makes posing read naturally: bending `elbow_l` swings the forearm and takes the hand with it.
See [the example](#a-puppet-file).

## `joints.<joint>.parent`

<!-- facts: joints.<joint>.parent -->
The joint it hangs from. Left out for the root.

| | |
|---|---|
| Where | A puppet file, a `.puppet.yaml`. Not in a comic script |
| Type | text |
| Default | none |
| Since | 0.13 |
| Diagnostics | [`puppet-file`](../diagnostics.md#puppet-file) |
<!-- /facts -->

The joint this one hangs from. The root has none, and every other joint must reach the root: a
cycle, or a joint that hangs from nothing, is refused, whether or not anything is drawn on it. See [the example](#a-puppet-file).

## `joints.<joint>.offset`

<!-- facts: joints.<joint>.offset -->
Where it is from its parent in the rest pose, in the puppet's own units.

| | |
|---|---|
| Where | A puppet file, a `.puppet.yaml`. Not in a comic script |
| Type | `[number, number]` |
| Default | `[0, 0]` |
| Since | 0.13 |
| Diagnostics | [`puppet-file`](../diagnostics.md#puppet-file) |
<!-- /facts -->

Where the joint is from its parent in the rest pose, `[x, y]` in the puppet's units, with y
downward. See [the example](#a-puppet-file).

## `root`

<!-- facts: root -->
The joint every other one hangs from.

| | |
|---|---|
| Where | A puppet file, a `.puppet.yaml`. Not in a comic script |
| Type | text |
| Default | `root` |
| Since | 0.13 |
| Diagnostics | [`puppet-file`](../diagnostics.md#puppet-file) |
<!-- /facts -->

The joint every other one hangs from. It must be declared, with no parent. See
[the example](#a-puppet-file).

## `root_landmark`

<!-- facts: root_landmark -->
The landmark the root joint sits at.

| | |
|---|---|
| Where | A puppet file, a `.puppet.yaml`. Not in a comic script |
| Type | a name |
| Values | `head_top`, `eyes`, `chin`, `shoulders`, `chest`, `waist`, `mid_thigh`, `knees`, `feet` |
| Default | `waist` |
| Since | 0.13 |
| Diagnostics | [`puppet-file`](../diagnostics.md#puppet-file) |
<!-- /facts -->

The landmark the root joint physically sits at. The skeleton is built outward from the root, while
landmarks are measured downward from the top of the head; this is what bridges the two frames.
Declared rather than assumed, because a puppet may root itself somewhere other than the waist. See
[the example](#a-puppet-file).

## `parts`

<!-- facts: parts -->
The shapes the body is drawn from, back to front.

| | |
|---|---|
| Where | A puppet file, a `.puppet.yaml`. Not in a comic script |
| Type | a list of mappings |
| Default | none |
| Since | 0.13 |
| Diagnostics | [`puppet-file`](../diagnostics.md#puppet-file) |
<!-- /facts -->

What is drawn, back to front, each part over the ones before it:

- a **bone**, a capsule between two joints, written with `from`, `to` and `width`;
- a **blob**, a disc at a joint, written with `at` and `radius`;
- a **shape**, a closed outline at a joint, written with `at` and `points`: hair, an ear, the hem of
  a coat.

A part's keys say which kind it is. It is checked only as the kind it is written as, and one that
uses the keys of two kinds, or of none, is a single error saying so. Any part may say how it is
drawn, with [`fill`](#partsfill), [`hue`](#partshue) and [`line`](#partsline). A puppet has at most
200 parts. What the solver sees of them is the outline around them all, never a fill, a hue or a
line, so none of them ever moves a character or a balloon. See [the example](#a-puppet-file), and a shape in the
[asset contract](../asset_contract.md#body-plans).

## `parts[].from`

<!-- facts: parts[].from -->
The joint the bone starts at.

| | |
|---|---|
| Where | A puppet file, a `.puppet.yaml`. Not in a comic script |
| Type | text |
| Default | none: required |
| Since | 0.13 |
| Diagnostics | [`puppet-file`](../diagnostics.md#puppet-file) |
<!-- /facts -->

The joint a bone starts at. It must be declared. See [the example](#a-puppet-file).

## `parts[].to`

<!-- facts: parts[].to -->
The joint the bone ends at.

| | |
|---|---|
| Where | A puppet file, a `.puppet.yaml`. Not in a comic script |
| Type | text |
| Default | none: required |
| Since | 0.13 |
| Diagnostics | [`puppet-file`](../diagnostics.md#puppet-file) |
<!-- /facts -->

The joint a bone ends at. It must be declared. See [the example](#a-puppet-file).

## `parts[].width`

<!-- facts: parts[].width -->
How thick it is drawn, in the puppet's own units.

| | |
|---|---|
| Where | A puppet file, a `.puppet.yaml`. Not in a comic script |
| Type | a number |
| Values | 0.001 to 100000 |
| Default | none: required |
| Since | 0.13 |
| Diagnostics | [`puppet-file`](../diagnostics.md#puppet-file) |
<!-- /facts -->

How thick a bone is drawn, in the puppet's units, with round caps at both ends. See
[the example](#a-puppet-file).

## `parts[].at`

<!-- facts: parts[].at -->
The joint it is centred on.

| | |
|---|---|
| Where | A puppet file, a `.puppet.yaml`. Not in a comic script |
| Type | text |
| Default | none: required |
| Since | 0.13 |
| Diagnostics | [`puppet-file`](../diagnostics.md#puppet-file) |
<!-- /facts -->

The joint a blob is centred on -- the head, or the chest of a round torso -- or a shape is attached
to. The part turns with it. See [the example](#a-puppet-file).

## `parts[].radius`

<!-- facts: parts[].radius -->
Its radius, in the puppet's own units.

| | |
|---|---|
| Where | A puppet file, a `.puppet.yaml`. Not in a comic script |
| Type | a number |
| Values | 0.001 to 100000 |
| Default | none: required |
| Since | 0.13 |
| Diagnostics | [`puppet-file`](../diagnostics.md#puppet-file) |
<!-- /facts -->

A blob's radius, in the puppet's units. See [the example](#a-puppet-file).

## `parts[].offset`

<!-- facts: parts[].offset -->
Where its centre is from that joint, in the puppet's own units.

| | |
|---|---|
| Where | A puppet file, a `.puppet.yaml`. Not in a comic script |
| Type | `[number, number]` |
| Default | `[0, 0]` |
| Since | 0.13 |
| Diagnostics | [`puppet-file`](../diagnostics.md#puppet-file) |
<!-- /facts -->

Where a blob's centre is from its joint, before posing, or how far a shape's whole outline is moved
from it. See [the example](#a-puppet-file).

## `parts[].points`

<!-- facts: parts[].points -->
Its corners, in order, each from that joint in the puppet's own units. The last joins the first.

| | |
|---|---|
| Where | A puppet file, a `.puppet.yaml`. Not in a comic script |
| Type | a list of `[number, number]` |
| Default | none: required |
| Since | 0.18 |
| Diagnostics | [`puppet-file`](../diagnostics.md#puppet-file) |
| In the gallery | [Two dressed puppets](../../gallery.md#two-dressed-puppets) |
<!-- /facts -->

A shape's corners, in order, each `[x, y]` from its joint in the puppet's units, with y downward,
as the figure is at rest and facing right. The last joins the first. A shape turns, mirrors and
scales with its joint, so hair drawn on `head` follows every nod. Three corners at least, and 200 at
most; all the shapes of a puppet together have at most 2 000, which the schema does not count.

[The example](#a-puppet-file) has bones and blobs alone; the dog in the
[asset contract](../asset_contract.md#body-plans) has an ear written this way.

## `parts[].smooth`

<!-- facts: parts[].smooth -->
Whether its corners are rounded into one closed curve.

| | |
|---|---|
| Where | A puppet file, a `.puppet.yaml`. Not in a comic script |
| Type | `true` or `false` |
| Default | `false` |
| Since | 0.18 |
| Diagnostics | [`puppet-file`](../diagnostics.md#puppet-file) |
<!-- /facts -->

`true` rounds the corners into one closed curve. The curve goes through the middle of each side and
bends toward each corner without reaching it, so it stays inside the outline the corners make: for a
sharper turn, put two corners close together.

[The example](#a-puppet-file) has bones and blobs alone; the dog in the
[asset contract](../asset_contract.md#body-plans) has an ear written this way.

## `parts[].fill`

<!-- facts: parts[].fill -->
The value it is filled with, from pale to dark.

| | |
|---|---|
| Where | A puppet file, a `.puppet.yaml`. Not in a comic script |
| Type | a name |
| Values | `paper`, `figure`, `light`, `mid`, `dark`, `ink` |
| Default | `figure` |
| Since | 0.18 |
| Diagnostics | [`puppet-file`](../diagnostics.md#puppet-file) |
<!-- /facts -->

How light or dark a part is, from pale to dark: `paper`, `figure`, `light`, `mid`, `dark`, `ink`.
`paper` is the panel's white and `ink` the black of its lines. `figure` is the pale grey every part
is filled with unless it says otherwise, and `light` is the next one down: a light grey, but darker
than `figure`. It is a name, not a colour code, and it is as light at every hour and under every
[palette](palette.md); a [`hue`](#partshue) makes it a colour in a tinted one. The order of the fills
is a promise, and the exact greys are not: a later version may move one.

On `dark` the ink lines of a part, and of a face drawn on it, still show but only just, and on `ink`
they do not.

[The example](#a-puppet-file) has bones and blobs alone; the dog in the
[asset contract](../asset_contract.md#body-plans) has an ear written this way.

## `parts[].hue`

<!-- facts: parts[].hue -->
The colour that value turns to in a tinted panel, as light as the fill's grey.

| | |
|---|---|
| Where | A puppet file, a `.puppet.yaml`. Not in a comic script |
| Type | a name |
| Values | `red`, `orange`, `yellow`, `green`, `blue`, `purple`, `pink`, `brown` |
| Default | none |
| Since | 0.18 |
| Diagnostics | [`puppet-file`](../diagnostics.md#puppet-file) |
<!-- /facts -->

What colour a part's [`fill`](#partsfill) turns to in a panel drawn in
[`palette: tinted`](palette.md). The colour is as light as the fill's grey, so a figure reads the
same in colour, in a `mono` panel and in the `scenet build --mono` edition, and both of those draw
the grey. It is the same at every hour: a green coat is that green at noon and at midnight.

The fill decides how light the colour is, so one hue is several colours:

| `hue` | `figure` | `light` | `mid` | `dark` |
|---|---|---|---|---|
| `red` | pale pink | salmon | brick red | dark red |
| `orange` | pale peach | orange | burnt orange | russet |
| `yellow` | light yellow | gold | ochre | dark olive |
| `green` | pale green | light green | green | dark green |
| `blue` | pale blue | sky blue | blue | navy |
| `purple` | pale lilac | lilac | purple | dark purple |
| `pink` | pale rose | pink | raspberry | dark raspberry |
| `brown` | beige | tan | brown | dark brown |

A hue without a `fill` is on `figure`. `paper` and `ink` take none, and a part that asks for one is
an error whatever the palette: white has no room for a colour, and ink is printed as solid black.

**Skin is `brown`, with the fill for how light it is.** The darkest skin is darker than `dark`, and
no fill matches it.

**Tell characters apart by fill and silhouette, never by hue alone.** Two hues on one fill are
equally light, so they are one grey in `mono`, and to some colour-blind readers one colour: red and
green, green and brown, blue and purple. Two different fills are told apart by everybody.

A word keeps its colour family for good. The exact colours may change in a later version.

No part of [the example](#a-puppet-file) names a hue, so it is grey in every palette.

## `parts[].line`

<!-- facts: parts[].line -->
How heavy the ink line around it is.

| | |
|---|---|
| Where | A puppet file, a `.puppet.yaml`. Not in a comic script |
| Type | a name |
| Values | `none`, `thin`, `regular`, `bold` |
| Default | `regular` |
| Since | 0.18 |
| Diagnostics | [`puppet-file`](../diagnostics.md#puppet-file) |
<!-- /facts -->

How heavy the ink line around a part is: `none`, `thin`, `regular` or `bold`. A line is as wide in a
close-up as in a wide shot, as a pen's is: 1.5, 3 and 5 panel units. A bone's or a blob's `none`
lets it run into what it overlaps with no edge between them.

Every part of [the example](#a-puppet-file) is `regular`, which is what a part that does not say is.

## `anchors`

<!-- facts: anchors -->
Named attachment points, such as `mouth` and `eyes`, each on a joint.

| | |
|---|---|
| Where | A puppet file, a `.puppet.yaml`. Not in a comic script |
| Type | a mapping |
| Default | none |
| Since | 0.13 |
| Diagnostics | [`puppet-file`](../diagnostics.md#puppet-file) |
<!-- /facts -->

Named points that ride along with a joint. They are how the solver addresses anatomy without
knowing anatomy: a balloon's tail ends at `mouth`, and the line of sight starts at the
[gaze](#gazeorigin) origin, conventionally `eyes`. See [the example](#a-puppet-file).

## `anchors.<anchor>.joint`

<!-- facts: anchors.<anchor>.joint -->
The joint it rides along with.

| | |
|---|---|
| Where | A puppet file, a `.puppet.yaml`. Not in a comic script |
| Type | text |
| Default | none: required |
| Since | 0.13 |
| Diagnostics | [`puppet-file`](../diagnostics.md#puppet-file) |
<!-- /facts -->

The joint the anchor rides along with, through every pose. It must be declared. See
[the example](#a-puppet-file).

## `anchors.<anchor>.offset`

<!-- facts: anchors.<anchor>.offset -->
Where it is from that joint, in the puppet's own units, before posing.

| | |
|---|---|
| Where | A puppet file, a `.puppet.yaml`. Not in a comic script |
| Type | `[number, number]` |
| Default | `[0, 0]` |
| Since | 0.13 |
| Diagnostics | [`puppet-file`](../diagnostics.md#puppet-file) |
<!-- /facts -->

Where the anchor is from its joint, before posing. See [the example](#a-puppet-file).

## `face`

<!-- facts: face -->
Where the face is, and what is drawn in it.

| | |
|---|---|
| Where | A puppet file, a `.puppet.yaml`. Not in a comic script |
| Type | a mapping |
| Default | none: required |
| Since | 0.13 |
| Diagnostics | [`puppet-file`](../diagnostics.md#puppet-file) |
<!-- /facts -->

The disc no balloon, caption or sound effect may cover, and what is drawn inside it. A circle rather
than a polygon: faces are roughly round, the test is cheap, and a slightly generous face only puts a
balloon a little further away, which is never wrong. What a face is drawn from is in the
[asset contract](../asset_contract.md#faces). See [the example](#a-puppet-file).

## `face.joint`

<!-- facts: face.joint -->
The joint the face is centred on: the head, unless the puppet says otherwise.

| | |
|---|---|
| Where | A puppet file, a `.puppet.yaml`. Not in a comic script |
| Type | text |
| Default | `head` |
| Since | 0.13 |
| Diagnostics | [`puppet-file`](../diagnostics.md#puppet-file) |
<!-- /facts -->

The joint the face is centred on. See [the example](#a-puppet-file).

## `face.offset`

<!-- facts: face.offset -->
Where the face's centre is from that joint, in the puppet's own units.

| | |
|---|---|
| Where | A puppet file, a `.puppet.yaml`. Not in a comic script |
| Type | `[number, number]` |
| Default | `[0, 0]` |
| Since | 0.13 |
| Diagnostics | [`puppet-file`](../diagnostics.md#puppet-file) |
<!-- /facts -->

Where the face's centre is from its joint, before posing. See [the example](#a-puppet-file).

## `face.radius`

<!-- facts: face.radius -->
The face's radius, in the puppet's own units: the circle no balloon covers.

| | |
|---|---|
| Where | A puppet file, a `.puppet.yaml`. Not in a comic script |
| Type | a number |
| Values | 0.001 to 100000 |
| Default | none: required |
| Since | 0.13 |
| Diagnostics | [`puppet-file`](../diagnostics.md#puppet-file) |
<!-- /facts -->

The face's radius, in the puppet's units: the circle lettering may not overlap. See
[the example](#a-puppet-file).

## `face.features`

<!-- facts: face.features -->
What is drawn inside the face, by feature. Empty for a plain round head.

| | |
|---|---|
| Where | A puppet file, a `.puppet.yaml`. Not in a comic script |
| Type | a mapping |
| Default | none |
| Since | 0.13 |
| Diagnostics | [`puppet-file`](../diagnostics.md#puppet-file) |
<!-- /facts -->

What is drawn inside the face, by feature: `brow_l`, `brow_r`, `eye_l`, `eye_r`, `nose` and
`mouth`, named after MPEG-4's facial feature groups. Each is optional -- a stylised character may
have no eyebrows -- but in a face seen from the front a pair comes in pairs, since a face with one
eyebrow is a typo far more often than it is a character; a [profile](#faceview) may declare one of
each. Pupils are not declared: they are placed inside each eye toward whoever the
character is looking at. A puppet with no features is drawn as it was before faces existed, a
filled circle, and may declare no expressions. See [the example](#a-puppet-file).

## `face.features.<feature>.joint`

<!-- facts: face.features.<feature>.joint -->
The joint the feature rides, practically always `head`.

| | |
|---|---|
| Where | A puppet file, a `.puppet.yaml`. Not in a comic script |
| Type | text |
| Default | `head` |
| Since | 0.13 |
| Diagnostics | [`puppet-file`](../diagnostics.md#puppet-file) |
<!-- /facts -->

The joint the feature rides, which is the head for practically every face. See
[the example](#a-puppet-file).

## `face.features.<feature>.offset`

<!-- facts: face.features.<feature>.offset -->
Where the feature is from that joint, in the puppet's own units, before posing.

| | |
|---|---|
| Where | A puppet file, a `.puppet.yaml`. Not in a comic script |
| Type | `[number, number]` |
| Default | `[0, 0]` |
| Since | 0.13 |
| Diagnostics | [`puppet-file`](../diagnostics.md#puppet-file) |
<!-- /facts -->

Where the feature is from its joint, before posing, mirrored with the puppet. See
[the example](#a-puppet-file).

## `face.features.<feature>.size`

<!-- facts: face.features.<feature>.size -->
How big the feature is drawn, in the puppet's own units: an eye's radius, a brow's or a mouth's half-width, a nose's length.

| | |
|---|---|
| Where | A puppet file, a `.puppet.yaml`. Not in a comic script |
| Type | a number |
| Values | 0 to 100000 |
| Default | `0` |
| Since | 0.13 |
| Diagnostics | [`puppet-file`](../diagnostics.md#puppet-file) |
<!-- /facts -->

What the number means depends on the feature: an eye's radius, a brow's or a mouth's half-width, a
nose's length. Zero draws the feature as a bare point. See [the example](#a-puppet-file).

## `face.view`

<!-- facts: face.view -->
How the face is seen: `front`, whose paired features come in pairs, or `profile`.

| | |
|---|---|
| Where | A puppet file, a `.puppet.yaml`. Not in a comic script |
| Type | a name |
| Values | `front`, `profile` |
| Default | `front` |
| Since | 0.16 |
| Diagnostics | [`puppet-file`](../diagnostics.md#puppet-file) |
<!-- /facts -->

How the face is seen: `front`, the default, or `profile`. A front face's paired features come in
pairs, and a brow's inner end is the one toward the face's centre. A profile may declare one eye and
one brow, and a brow's inner end is the one toward the side the figure faces, so an angry brow
stays angry when the figure turns round. To the solver the face is the same disc either way. See
[the example](#a-puppet-file), and a profile in the
[asset contract](../asset_contract.md#profile-faces).

## `gaze`

<!-- facts: gaze -->
Where the puppet's line of sight starts.

| | |
|---|---|
| Where | A puppet file, a `.puppet.yaml`. Not in a comic script |
| Type | a mapping |
| Default | each key's own |
| Since | 0.13 |
| Diagnostics | [`puppet-file`](../diagnostics.md#puppet-file) |
<!-- /facts -->

Where the puppet's line of sight starts. Its direction is not declared: it comes from staging, so a
`looking_at` relation is enough and nobody computes an angle. See [the example](#a-puppet-file).

## `gaze.origin`

<!-- facts: gaze.origin -->
The anchor the line of sight starts at, conventionally `eyes`. It must be declared.

| | |
|---|---|
| Where | A puppet file, a `.puppet.yaml`. Not in a comic script |
| Type | text |
| Default | `eyes` |
| Since | 0.13 |
| Diagnostics | [`puppet-file`](../diagnostics.md#puppet-file) |
<!-- /facts -->

The anchor the line of sight starts at, which must be one of the puppet's [anchors](#anchors). See
[the example](#a-puppet-file).

## `poses`

<!-- facts: poses -->
Named poses, each a set of joint angles, in degrees. Every puppet declares its plan's core: a human, `standing_neutral`, `arms_crossed`, `hands_on_hips`, `pointing`, `walking`, `running`, `sitting`, `waving`, `shrugging`, `thinking`; a quadruped, `standing_neutral`, `sitting`, `lying`, `running`. It may add its own.

| | |
|---|---|
| Where | A puppet file, a `.puppet.yaml`. Not in a comic script |
| Type | a mapping |
| Default | none: required |
| Since | 0.13 |
| Diagnostics | [`puppet-file`](../diagnostics.md#puppet-file) |
<!-- /facts -->

Named poses, each a mapping of joint to angle, in degrees, that a cast member selects with
[`pose`](cast.md#castidpose). A joint a pose leaves out keeps its rest angle. `standing_neutral` is
required of every puppet, since it is what a member gets when it names no pose, and every joint a
pose names must be declared. What ends lowest in a pose rests on the floor. See
[the example](#a-puppet-file).

## `expressions`

<!-- facts: expressions -->
Named expressions, each a state of brow, eyes and mouth. Every puppet declares the core expressions: `neutral`, `happy`, `sad`, `angry`, `surprise`, `scared`, `bored`, `coy`, `laughing`, `shouting`; it may declare more of its own.

| | |
|---|---|
| Where | A puppet file, a `.puppet.yaml`. Not in a comic script |
| Type | a mapping |
| Default | none |
| Since | 0.13 |
| Diagnostics | [`puppet-file`](../diagnostics.md#puppet-file) |
<!-- /facts -->

Named expressions, each a state of the brows, the eyes and the mouth, that a cast member selects
with [`expression`](cast.md#castidexpression). An expression is to features what a pose is to
joints, but a face deforms rather than rotating about bones, which is why it is a set of states and
not of angles. A puppet that declares any declares `neutral`, which a member gets unasked, and has
face features for them to move. See [the example](#a-puppet-file).

## `expressions.<expression>.brow`

<!-- facts: expressions.<expression>.brow -->
The brows' state.

| | |
|---|---|
| Where | A puppet file, a `.puppet.yaml`. Not in a comic script |
| Type | a name |
| Values | `neutral`, `raised`, `lowered`, `angled_in`, `angled_out` |
| Default | `neutral` |
| Since | 0.13 |
| Diagnostics | [`puppet-file`](../diagnostics.md#puppet-file) |
<!-- /facts -->

What the eyebrows are doing. `angled_in` puts the inner ends down, the anger brow; `angled_out` puts
them up, the sad or frightened one. Inner and outer are taken against the face's centre rather than
the page, so both survive mirroring. See [the example](#a-puppet-file).

## `expressions.<expression>.eyes`

<!-- facts: expressions.<expression>.eyes -->
The eyes' state.

| | |
|---|---|
| Where | A puppet file, a `.puppet.yaml`. Not in a comic script |
| Type | a name |
| Values | `open`, `wide`, `narrowed`, `half`, `closed` |
| Default | `open` |
| Since | 0.13 |
| Diagnostics | [`puppet-file`](../diagnostics.md#puppet-file) |
<!-- /facts -->

How open the eyes are. `half` is the heavy-lidded eye of boredom, distinct from `narrowed`, the
squint of anger or suspicion: one droops, the other is tightened. See [the example](#a-puppet-file).

## `expressions.<expression>.mouth`

<!-- facts: expressions.<expression>.mouth -->
The mouth's state.

| | |
|---|---|
| Where | A puppet file, a `.puppet.yaml`. Not in a comic script |
| Type | a name |
| Values | `neutral`, `flat`, `smile`, `grin`, `frown`, `open`, `small` |
| Default | `neutral` |
| Since | 0.13 |
| Diagnostics | [`puppet-file`](../diagnostics.md#puppet-file) |
<!-- /facts -->

What the mouth is doing. `grin` is an open smile, `smile` a closed one, and `small` the reticent
little mouth that does most of the work in a coy face. See [the example](#a-puppet-file).
