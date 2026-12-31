# Your own art and characters

Until now, Scenet has drawn everything: the characters and the places. In this chapter, you use
your own work. First, you put your own picture behind the characters. Then you add balloons to a
picture that already has people in it. At the end, you make a character of your own.

## What you will make

![A strip of 2 panels. Long shot. In the rain. Alice, left, pointing, looking at Bob; Bob, centre. Caption: Eight o'clock. Still raining. Alice: You painted every one of those windows? Bob: Every one. Twice. Full shot. Alice, left, pointing, looking at Bob; Bob, right. Alice: It looks smaller from here.](../images/gallery/34-supplied-art.strip.svg)

The first panel shows a painting of a street at dusk. Alice and Bob stand in front of it, in the
rain. The second panel is square. It shows the whole painting, and the rain has stopped.

## A picture behind the cast

With [`setting.image`](../reference/language/setting.md#settingimage), you put a PNG or JPEG
picture behind the characters. It replaces the `place`. Write the path of the picture starting
from the folder of your document.

[`fit`](../reference/language/setting.md#settingfit) says how the picture fills the panel. Scenet
never stretches it:

- `cover` fills the whole panel, and cuts off the parts of the picture that do not fit.
- `contain` shows the whole picture, and leaves an empty space around it if the shapes are
  different.

This example uses `art/street.png`, which is in
[`examples/gallery/art/`](https://github.com/creatoan/scenet/tree/main/examples/gallery/art). Save
it in a folder named `art/`, next to your document. You can also use a picture of your own.

```{code-block} yaml
:caption: street.scene.yaml

# A picture drawn elsewhere, behind the cast.
#
# `image` names a PNG or JPEG beside this document -- art/street.png, painted by
# scripts/make_gallery_art.py -- and the cast is drawn in front of it and lettered by the
# same rules as on any other backdrop. The compiler lays out from the picture's size
# alone: it does not know there is a road, so a balloon pays nothing to sit on it.
#
# `fit` says how the picture fills the panel, keeping its proportions: `cover` fills it
# and crops what overhangs, equally top and bottom here; `contain` shows the whole
# picture, and the panel shows round it. Weather is drawn over the picture as over masses.
#
# A link by default -- the SVG names art/street.png, as written -- or the picture's own
# bytes with `scenet build --embed-images`, which the playground always uses.

camera:
  shot: long_shot

cast:
  alice: {reference: alice, at: left_third, pose: pointing}
  bob:   {reference: bob,   at: right_third, facing: left}

staging:
  - alice left_of bob
  - alice looking_at bob
  - alice ground_shared_with bob

setting: {image: art/street.png, time: dusk}

panels:
  arrival:
    panel: {size: [1200, 600]}
    setting: {fit: cover, weather: rain}
    script:
      - caption: {text: "Eight o'clock. Still raining.", kind: locale, prefer: top_left}
      - say: {by: alice, text: "You painted every one of those windows?"}
      - say: {by: bob, text: "Every one. Twice."}

  framed:
    over: arrival
    panel: {size: [700, 700]}
    camera: {shot: full_shot}
    setting: {fit: contain, weather: clear}
    script:
      - say: {by: alice, text: "It looks smaller from here."}
```

```bash
scenet build street.scene.yaml --embed-images
```

```text
wrote street.arrival.svg
wrote street.framed.svg
```

Normally, the SVG only contains the path of the picture. If you move the SVG somewhere else
without the picture, the picture is missing. With `--embed-images`, Scenet puts the whole picture
inside the SVG, so you can move the SVG anywhere.

A JPEG picture works in the same way:

```{code-block} yaml
:caption: harbour.panel.yaml

# A JPEG behind the cast.
#
# A supplied picture may be a PNG or a JPEG, the two raster formats every SVG viewer must
# draw. The compiler tells them apart by their first bytes, not by the file's name, and
# lays out from the size alone of either. This one, art/harbour.jpg, was painted and
# encoded by scripts/make_gallery_photo.py.
#
# `time: dawn` changes nothing in the picture, whose values are the artist's: over a
# picture, the hour only tints weather, and there is none.

panel:
  size: [1200, 700]

camera:
  shot: full_shot

setting:
  image: art/harbour.jpg
  fit: cover
  time: dawn

cast:
  alice: {reference: alice, at: left_third, pose: pointing}
  bob:   {reference: bob,   at: center, facing: left}

staging:
  - alice left_of bob
  - alice looking_at bob

script:
  - say: {by: alice, text: "The first boat leaves at six."}
  - say: {by: bob, text: "Then we have time for coffee."}
```

## Figures the picture draws

Perhaps the people are already in your picture. Then Scenet does not have to draw them, but it has
to know where they are. You tell it in a second file, the **artwork contract**. For each person in
the picture, it gives the position of the face, the mouth and the body, in pixels.

The contract is a YAML file. Put it next to the picture, and give it the same name: the contract
of `figures.png` is `figures.art.yaml`.

```{code-block} yaml
:caption: art/figures.art.yaml

# The artwork contract for figures.png, written by scripts/make_gallery_figures.py
# from the same constants the picture is painted from. Pixels, from the top left.
size: [1800, 1200]
figures:
  ana:
    face: {center: [460, 500], radius: 111}
    mouth: [460, 546]
    body: [[336, 592], [584, 592], [632, 1200], [288, 1200]]
  ben:
    face: {center: [820, 472], radius: 120}
    mouth: [820, 522]
    body: [[680, 572], [960, 572], [1004, 1200], [636, 1200]]
  carl:
    face: {center: [1440, 600], radius: 92}
    mouth: [1440, 638]
    body: [[1336, 676], [1544, 676], [1572, 1200], [1308, 1200]]
keep_out:
  # The timetable board.
  - [[1120, 120], [1720, 120], [1720, 400], [1120, 400]]
```

This is what the contract contains:

- [`size`](../reference/language/artwork.md#size) is the size of the picture, in pixels.
- [`figures`](../reference/language/artwork.md#figures) lists the people. The face is a circle,
  and Scenet never puts text on it. The mouth is the point where the tail of a balloon ends. The
  body is an outline, and Scenet avoids putting balloons over it.
- [`keep_out`](../reference/language/artwork.md#keep_out) lists other parts of the picture that
  the text should not cover. Here, it is a board with the train times.

In the cast, write [`figure`](../reference/language/cast.md#castidfigure) and the name of the
person in the contract. You use it instead of `reference`:

```{code-block} yaml
:caption: platform.scene.yaml

# Figures a picture draws, lettered over.
#
# The people are in the picture -- art/figures.png, painted by
# scripts/make_gallery_figures.py -- so the cast names them with `figure:` instead of
# posing puppets. Where each face, mouth and body is lives in the picture's artwork
# contract, art/figures.art.yaml, beside it and named after it; this document writes no
# coordinate. Balloons keep off every declared face, Carl's too though nobody cast him,
# tails aim at each speaker's mouth, and the timetable board is a keep-out: lettering
# pays to cover it, and does not.
#
# Nobody is posed, placed or framed: the artist did all of that, so there is no camera
# and no staging. `fit` maps the contract through the same transform as the picture.

cast:
  ana: {figure: ana}
  ben: {figure: ben}

setting: {image: art/figures.png, time: night}

panels:
  platform:
    panel: {size: [1200, 600]}
    setting: {fit: cover}
    script:
      - caption: {text: "The last train. Again.", kind: locale}
      - say: {by: ana, text: "Is it always this late?"}
      - say: {by: ben, text: "Only when it rains somewhere else."}

  waiting:
    over: platform
    panel: {size: [600, 700]}
    setting: {fit: contain}
    script:
      - say: {by: ana, text: "Is that ours?"}
      - say: {by: ben, text: "No."}
```

![A strip of 2 panels. Ana, left; Ben, centre. Caption: The last train. Again. Ana: Is it always this late? Ben: Only when it rains somewhere else. Ana, left; Ben, centre. Ana: Is that ours? Ben: No.](../images/gallery/35-figures.strip.svg)

Carl is in the contract but not in the cast. He says nothing, but Scenet still keeps the text off
his face.

You can also start with puppets in one panel, and use the people in the picture in the next one.
Puppets have keys that people in a picture do not have, such as `at` and `facing`. Remove those
keys with `null`:

```{code-block} yaml
:caption: to-figures.scene.yaml

# From puppets to figures: the same two people, drawn first by Scenet, then by a picture.
#
# In the first panel Ana and Ben are puppets in a named place. The second is `over:` it, and
# takes everything it does not take away with `null`:
#
# - `place: null` beside its `image`, since a picture is a backdrop of its own;
# - `camera: null`, since the artist already framed the picture;
# - `reference: null` beside each `figure`, and every key that posed the puppet -- `at`,
#   `facing` -- since a member is a puppet or a figure, never both.
#
# The picture's artwork contract, art/figures.art.yaml, says where each face and mouth is.

palette: tinted

panels:
  waiting:
    panel: {size: [1200, 600]}
    camera: {shot: full_shot}
    setting: {place: street, time: night}
    cast:
      ana: {reference: alice, at: left_third}
      ben: {reference: bob,   at: right_third, facing: left}
    script:
      - say: {by: ana, text: "Is it always this late?"}
      - say: {by: ben, text: "Only when it rains somewhere else."}

  platform:
    over: waiting
    camera: null
    setting: {place: null, image: art/figures.png, fit: cover}
    cast:
      ana: {reference: null, figure: ana, at: null}
      ben: {reference: null, figure: ben, at: null, facing: null}
    script:
      - say: {by: ana, text: "Is that ours?"}
      - say: {by: ben, text: "No."}
```

![A strip of 2 panels. Full shot. A street at night. Ana, centre left; Ben, centre right. Ana: Is it always this late? Ben: Only when it rains somewhere else. Ana, left; Ben, centre. Ana: Is that ours? Ben: No.](../images/gallery/51-puppets-to-figures.strip.svg)

## A puppet of your own

Scenet comes with two puppets, `alice` and `bob`. You can describe a character of your own in a
**puppet file**, whose name ends in `.puppet.yaml`. To use it, write its path in the cast:
`reference: puppets/pip.puppet.yaml`. Here is Pip, a child who is five heads tall:

```{code-block} yaml
:caption: puppets/pip.puppet.yaml

# Pip: a child, five heads tall, and the gallery's own puppet -- Scenet does not ship it.
#
# A document casts it by its path, relative to the document, as it names a font or a
# picture: `reference: puppets/pip.puppet.yaml`. The `name:` below is what a message calls it.
#
# What sets it apart from alice and bob, who are both seven and a half heads tall:
#
# - Five heads, not seven and a half. A head is the same 100 units as alice's, so the body
#   below it is shorter, and the head is big for it -- a child's proportion. At the same
#   shot, a camera that framed by fractions of the panel instead of by landmarks in heads
#   would get pip visibly wrong.
# - Big eyes, set low in the face, a small nose and a small mouth.
# - A knot of hair on top of the head: a blob, as the head is, so pip reads as pip even at
#   a distance, where a face is too small to draw.
#
# Values are native units, one head being 100; landmarks are measured down from the top of
# the head, and each joint's offset from its parent's. The root sits at the waist.

name: pip
units_per_head: 100
root: root
root_landmark: waist

landmarks:
  head_top: 0
  eyes: 50
  chin: 100
  shoulders: 120
  chest: 165
  waist: 245
  mid_thigh: 320
  knees: 375
  feet: 500

joints:
  root: {parent: null, offset: [0, 0]}
  spine: {parent: root, offset: [0, -80]}
  neck: {parent: spine, offset: [0, -45]}
  head: {parent: neck, offset: [0, -70]}

  shoulder_l: {parent: neck, offset: [-26, 4]}
  shoulder_r: {parent: neck, offset: [26, 4]}
  elbow_l: {parent: shoulder_l, offset: [0, 62]}
  elbow_r: {parent: shoulder_r, offset: [0, 62]}
  wrist_l: {parent: elbow_l, offset: [0, 55]}
  wrist_r: {parent: elbow_r, offset: [0, 55]}

  hip_l: {parent: root, offset: [-20, 8]}
  hip_r: {parent: root, offset: [20, 8]}
  knee_l: {parent: hip_l, offset: [0, 122]}
  knee_r: {parent: hip_r, offset: [0, 122]}
  ankle_l: {parent: knee_l, offset: [0, 125]}
  ankle_r: {parent: knee_r, offset: [0, 125]}

parts:
  - {from: neck, to: root, width: 64}
  - {from: shoulder_l, to: elbow_l, width: 22}
  - {from: elbow_l, to: wrist_l, width: 18}
  - {from: shoulder_r, to: elbow_r, width: 22}
  - {from: elbow_r, to: wrist_r, width: 18}
  - {from: hip_l, to: knee_l, width: 28}
  - {from: knee_l, to: ankle_l, width: 24}
  - {from: hip_r, to: knee_r, width: 28}
  - {from: knee_r, to: ankle_r, width: 24}
  - {at: head, radius: 50}
  - {at: head, radius: 16, offset: [0, -56]}   # the knot of hair

anchors:
  head_top: {joint: head, offset: [0, -50]}
  eyes: {joint: head, offset: [0, 0]}
  mouth: {joint: head, offset: [0, 26]}
  feet: {joint: root, offset: [0, 255]}

face:
  joint: head
  radius: 60
  # Feature points ride the head joint, so they mirror and scale with it. `size` means an
  # eye's radius, a brow's or mouth's half-width, a nose's length.
  features:
    brow_l: {offset: [-19, -22], size: 10}
    brow_r: {offset: [19, -22], size: 10}
    eye_l:  {offset: [-19, -2], size: 12}
    eye_r:  {offset: [19, -2], size: 12}
    nose:   {offset: [0, 12], size: 6}
    mouth:  {offset: [0, 26], size: 12}

gaze:
  origin: eyes

poses:
  standing_neutral:
    elbow_l: -5
    elbow_r: 5

  waving:
    elbow_l: -5
    elbow_r: -150
    wrist_r: 35

  arms_up:
    elbow_l: 155
    wrist_l: -20
    elbow_r: -155
    wrist_r: 20

  # The rest of the ten core poses every person declares, `standing_neutral` and `waving` being
  # above, so a document that keeps to them works with pip. The same joints as the shipped
  # puppets, so the same angles, but where a hand has to meet the lap or a chin this low.
  arms_crossed:
    elbow_l: 20
    wrist_l: -122
    elbow_r: -20
    wrist_r: 134

  pointing:
    elbow_r: -85
    wrist_r: 0
    elbow_l: -8

  hands_on_hips:
    elbow_l: 38
    wrist_l: -72
    elbow_r: -38
    wrist_r: 72

  walking:
    spine: 3
    elbow_l: 26
    wrist_l: -16
    elbow_r: -32
    wrist_r: -24
    knee_l: -24
    ankle_l: 8
    knee_r: 20
    ankle_r: 16

  running:
    spine: 12
    head: -6
    elbow_l: 44
    wrist_l: -84
    elbow_r: -58
    wrist_r: -84
    knee_l: -66
    ankle_l: 74
    knee_r: 30
    ankle_r: 60

  # The hands rest on the lap.
  sitting:
    elbow_l: -13
    wrist_l: -28
    elbow_r: 11
    wrist_r: -43
    knee_l: -80
    ankle_l: 88
    knee_r: -80
    ankle_r: 72

  # Turning a shoulder lifts it: the arm hangs from a joint beside the neck.
  shrugging:
    head: 10
    shoulder_l: 32
    wrist_l: 80
    shoulder_r: -32
    wrist_r: -80

  # A hand at the chin, its elbow resting on the other forearm.
  thinking:
    head: 10
    shoulder_r: -40
    elbow_r: 8
    wrist_r: -164
    elbow_l: -34
    wrist_l: -61

expressions:
  neutral:  {}
  happy:    {mouth: smile}
  surprise: {brow: raised,     eyes: wide, mouth: open}
  scared:   {brow: angled_out, eyes: wide, mouth: small}
  sad:      {brow: angled_out, eyes: half, mouth: frown}
  angry:    {brow: angled_in,  eyes: narrowed, mouth: frown}
  bored:    {brow: lowered,    eyes: half, mouth: flat}
  coy:      {brow: raised,     eyes: narrowed, mouth: small}
  laughing: {brow: raised,     eyes: closed, mouth: grin}
  shouting: {brow: angled_in,  eyes: wide, mouth: open}
```

A puppet file describes the shape of a character and how it moves:

- [`name`](../reference/language/puppet.md#name) is the name of the character.
  [`units_per_head`](../reference/language/puppet.md#units_per_head) is the height of the head.
  All the other measurements use the same units.
- [`landmarks`](../reference/language/puppet.md#landmarks) says how far the eyes, the waist, the
  knees and other places are from the top of the head. Each shot uses them to decide where to cut
  the body.
- [`joints`](../reference/language/puppet.md#joints) are the points where the body bends. Each
  joint is attached to another one, and they all start from the
  [`root`](../reference/language/puppet.md#root).
  [`root_landmark`](../reference/language/puppet.md#root_landmark) says which landmark the root is
  at.
- [`parts`](../reference/language/puppet.md#parts) are the shapes that make the body. The first
  one is drawn first, and the others are drawn over it.
- [`face`](../reference/language/puppet.md#face) describes the face.
  [`anchors`](../reference/language/puppet.md#anchors) gives the position of important points,
  such as the mouth. [`gaze`](../reference/language/puppet.md#gaze) says from where the character
  looks.
- [`poses`](../reference/language/puppet.md#poses) and
  [`expressions`](../reference/language/puppet.md#expressions) are the poses and the expressions
  that the character can have, each with its name.

Pip has the ten poses that every person has. There is also one more, in which Pip throws both arms
up.

A character does not have to be a person. For an animal, write its
[`body_plan`](../reference/language/puppet.md#body_plan). A dog has four landmarks, and a person
has nine. A dog cannot cross its arms or point, but it can sit, lie down and run. The [asset
contract](../reference/asset_contract.md#body-plans) shows a complete dog.

```{code-block} yaml
:caption: Part of rex.puppet.yaml

body_plan: quadruped
```

Now use Pip in a scene:

```{code-block} yaml
:caption: docks.scene.yaml

# A puppet of your own: pip, a child five heads tall, at the docks with alice.
#
# Scenet ships two puppets, alice and bob, and pip is not one of them. Its file,
# pip.puppet.yaml, is in puppets/, beside this document, and the cast names it by that path:
# relative to the folder the document is in, as a font or a picture is named. The
# playground writes it there for you, and Puppet... adds one of your own the same way.
#
# A puppet file says what a character is made of -- landmarks, joints, the parts drawn, a
# face -- and the poses and expressions it can take, by name. Pip has
# the ten poses every puppet of a person has, and one of its own, its arms thrown up. The
# panels below draw every pose and every expression pip has, and five of them are on the page.
#
# Pip is five heads tall to alice's seven and a half. The camera frames each shot by the
# landmarks a puppet declares, counted in heads, so pip fills a panel of its own at the
# shot asked for. Beside alice, `ground_shared_with` stands them on one ground, and pip
# comes up to her chest; without it, each would be framed alone, head under the top of the
# panel, and pip would float.

page: {size: [1500, 2100], margin: 60, gutter: 30, tier_gutter: 40}
palette: tinted
setting: {place: docks, time: dusk}

cast:
  alice: {reference: alice, at: left_third}
  pip: {reference: puppets/pip.puppet.yaml, at: right_third, facing: left}

pages:
  - tiers:
      - panels: [quay]
      - {height: 1.2, panels: [wave, enormous, loud]}
      - panels: [gone]

panels:
  quay:
    camera: {shot: full_shot}
    cast:
      pip: {pose: walking}
    staging: [alice left_of pip, pip looking_at alice, alice ground_shared_with pip]
    script:
      - say: {by: pip, text: "Is that our boat?"}
      - say: {by: alice, text: "Not yet."}

  wave:
    camera: {shot: cowboy_shot}
    cast:
      alice: null
      pip: {pose: waving, expression: happy, at: center}
    script:
      - say: {by: pip, text: "Hello, boat!"}

  enormous:
    camera: {shot: cowboy_shot}
    cast:
      alice: null
      pip: {pose: arms_up, expression: surprise, at: center}
    script:
      - say: {by: pip, text: "It's enormous!"}

  loud:
    camera: {shot: cowboy_shot}
    cast:
      alice: null
      pip: {expression: scared, at: center}
    script:
      - say: {by: pip, text: "And so loud.", kind: whisper}

  # Pip declares the core vocabulary every puppet does, so these work with any puppet.
  cross:
    camera: {shot: cowboy_shot}
    cast:
      alice: null
      pip: {pose: arms_crossed, expression: angry, at: center}
    script:
      - say: {by: pip, text: "Why won't it stop?"}

  call:
    camera: {shot: cowboy_shot}
    cast:
      alice: null
      pip: {pose: pointing, expression: shouting, at: center}
    script:
      - say: {by: pip, text: "Wait for us!", kind: shout}

  wait:
    camera: {shot: cowboy_shot}
    cast:
      alice: null
      pip: {pose: hands_on_hips, expression: bored, at: center}
    script:
      - say: {by: pip, text: "Still waiting."}

  ask:
    camera: {shot: cowboy_shot}
    cast:
      alice: null
      pip: {pose: thinking, expression: coy, at: center}
    script:
      - say: {by: pip, text: "Can we go on the next one?"}

  joke:
    camera: {shot: cowboy_shot}
    cast:
      alice: null
      pip: {pose: shrugging, expression: laughing, at: center}
    script:
      - say: {by: pip, text: "It's honking at us!"}

  chase:
    camera: {shot: full_shot}
    cast:
      alice: null
      pip: {pose: running, expression: shouting, at: center}
    script:
      - say: {by: pip, text: "Come back!", kind: shout}

  rest:
    camera: {shot: full_shot}
    cast:
      alice: null
      pip: {pose: sitting, expression: bored, at: center}
    script:
      - say: {by: pip, text: "Boats are slow."}

  gone:
    camera: {shot: full_shot}
    cast:
      alice: {expression: happy}
      pip: {expression: sad}
    staging: [alice left_of pip, pip looking_at alice, alice ground_shared_with pip]
    script:
      - say: {by: pip, text: "It's going without us."}
      - say: {by: alice, text: "That one wasn't ours."}
```

![A page of 5 panels. Full shot. The docks at dusk. Alice, centre left; Pip, centre right, walking, looking at Alice. Pip: Is that our boat? Alice: Not yet. Cowboy shot. The docks at dusk. Pip, centre, waving, happy. Pip: Hello, boat! Cowboy shot. The docks at dusk. Pip, centre, arms up, surprised. Pip: It's enormous! Cowboy shot. The docks at dusk. Pip, centre, scared. Pip, whispering: And so loud. Full shot. The docks at dusk. Alice, centre left, happy; Pip, centre right, sad, looking at Alice. Pip: It's going without us. Alice: That one wasn't ours.](../images/gallery/69-a-puppet-of-your-own.page-1.svg)

```bash
scenet build docks.scene.yaml
```

## What the compiler decided

**Scenet does not look at what is in your picture.** It only knows the size of the picture. It
does not see that there is a road in the street, so it may put a balloon over the road. If your
picture has a contract, Scenet also knows what the contract says: the faces, the mouths, the
bodies and the parts to keep free.

**People in a picture need no camera.** The artist has already decided where they stand, how they
are posed and how much of them you see. So when the cast uses `figure`, there is no camera and no
staging. If you write a `camera` anyway, you get the error
[`figure-staging`](../reference/diagnostics.md#figure-staging). If you write both `reference` and
`figure` for the same person, you get the error
[`conflicting-cast`](../reference/diagnostics.md#conflicting-cast).

**Shots work for Pip as for anybody else.** Each shot cuts the body at one of the landmarks in the
puppet file. With `ground_shared_with`, Pip and Alice stand on the same ground, and the top of
Pip's head is at the height of her chest.

**Scenet checks every file you name.** Each problem has its own error:

- The picture is missing: [`image-file`](../reference/diagnostics.md#image-file).
- The contract does not match its picture:
  [`artwork-contract`](../reference/diagnostics.md#artwork-contract).
- The contract has no person with that name:
  [`unknown-figure`](../reference/diagnostics.md#unknown-figure).
- There is a mistake in the puppet file: [`puppet-file`](../reference/diagnostics.md#puppet-file).
- The `reference` is neither a puppet that comes with Scenet nor a file:
  [`unknown-puppet`](../reference/diagnostics.md#unknown-puppet).

This example gives the last one:

```{scenet-example}
:gives: unknown-puppet

cast:
  carol: {reference: carol}
```

## Try it

- [Supplied art](https://creatoan.github.io/scenet/playground/#example=supplied-art): this is the
  scene you built. Exchange `cover` and `contain`.
- [Figures in a picture](https://creatoan.github.io/scenet/playground/#example=figures): add Carl
  to the cast with `{figure: carl}`, and give him a line.
- [Puppets to figures](https://creatoan.github.io/scenet/playground/#example=puppets-to-figures):
  delete `camera: null`, and read the error.
- [A JPEG](https://creatoan.github.io/scenet/playground/#example=a-jpeg): set `fit: contain`.
- [A puppet of your
  own](https://creatoan.github.io/scenet/playground/#example=a-puppet-of-your-own): use the
  Puppet… button to add your own puppet file. Pip was added in the same way.
- [Two dressed puppets](https://creatoan.github.io/scenet/playground/#example=dressed-puppets):
  write `palette: mono`, and see that you can still tell Alice from Bob.

## Check it

```bash
scenet check street.scene.yaml platform.scene.yaml docks.scene.yaml
```

```text
street.scene.yaml: ok
platform.scene.yaml: ok
docks.scene.yaml: ok
```

`check` also reads the files that your document names. It looks at the size of the picture, the
contract and the puppet file, and it makes sure that the puppet has every pose and expression you
use.

## What you learned

- `setting.image` puts your own PNG or JPEG picture behind the characters. `fit` is `cover` or
  `contain`.
- `figure` uses a person who is already in the picture. The artwork contract says where the faces,
  the mouths and the bodies are, and which parts to keep free.
- A puppet file describes a character of your own: its landmarks, its joints, its shapes, its
  face, its poses and its expressions.
- Pictures, contracts and puppets are separate files. You write their paths starting from the
  folder of the document.

## Where to go next

- The next chapter is [Right to left](right_to_left.md).
- Three guides go further: [Letter over your own art](../howto/letter_over_your_own_art.md),
  [Letter the figures in your art](../howto/letter_the_figures_in_your_art.md) and [Add your own
  character](../howto/add_your_own_character.md).
- The language reference has a page about the [artwork contract](../reference/language/artwork.md)
  and one about the [puppet file](../reference/language/puppet.md). The [asset
  contract](../reference/asset_contract.md) gives the exact rules for both.
