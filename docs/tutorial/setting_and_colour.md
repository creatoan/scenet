# Setting and colour

Until now, most panels had a white background. In this chapter, you add a
[`setting`](../reference/language/setting.md): the place, the time of day and the weather. You can
use one of the places that Scenet knows, or build a background yourself from simple shapes. Then
you choose a [`palette`](../reference/language/palette.md), which says whether the panel is drawn
in grey or in colour.

## What you will make

![A strip of 4 panels. Long shot. The docks at night, in the rain. Alice, centre left, arms crossed, looking at Bob; Bob, centre right. Caption: Midnight. The docks. Alice: You said you would be here at ten. Bob, whispering: I was. Long shot. The docks at dawn, in fog. Alice, centre left, arms crossed, looking at Bob; Bob, centre right. Caption: Six hours later. Long shot. The docks by day. Alice, centre left, arms crossed, looking at Bob; Bob, centre right. Editor's note: It never rains at noon. Long shot. The docks at dusk, in the snow. Alice, centre left, arms crossed, looking at Bob; Bob, centre right. Caption: December.](../images/gallery/21-atmosphere.strip.svg)

All four panels show the same place, the docks. It rains at midnight, there is fog at dawn, the
sky is clear at noon, and it snows at dusk. The place and the two people do not change.

## A place

You choose a [`place`](../reference/language/setting.md#settingplace) by name. There are ten:
`alley`, `desert`, `docks`, `field`, `forest`, `mountain`, `office`, `room`, `shore` and `street`.

```{code-block} yaml
:caption: places.scene.yaml

# The place library: all ten, one panel each.
#
# `place:` is the headline surface, because the thing an author wants to write is where
# the scene is, not a list of shapes. Each of these expands into exactly the mass list
# you could have typed yourself -- 19-setting shows that layer -- which is the rule that
# keeps a preset a library rather than a second, opaque format.
#
# Free prose is deliberately not offered. `setting: "a rainy street corner at midnight"`
# needs language understanding, and guessing produces panels that are confidently wrong.
# A named place is the honest middle: it reads like a description and resolves
# deterministically.

palette: tinted
lettering: {size: 40}

panel:
  size: [900, 560]

camera:
  shot: long_shot

cast:
  alice: {reference: alice, at: center}

panels:
  docks:
    setting: {place: docks, time: night}
    script: [{caption: {text: docks}}]
  street:
    setting: {place: street}
    script: [{caption: {text: street}}]
  alley:
    setting: {place: alley, time: dusk}
    script: [{caption: {text: alley}}]
  room:
    setting: {place: room}
    script: [{caption: {text: room}}]
  office:
    setting: {place: office, horizon: high}
    script: [{caption: {text: office}}]
  forest:
    setting: {place: forest, time: dawn}
    script: [{caption: {text: forest}}]
  field:
    setting: {place: field, horizon: low}
    script: [{caption: {text: field}}]
  shore:
    setting: {place: shore, time: dusk}
    script: [{caption: {text: shore}}]
  desert:
    setting: {place: desert}
    script: [{caption: {text: desert}}]
  mountain:
    setting: {place: mountain, time: dawn}
    script: [{caption: {text: mountain}}]
```

![A strip of 10 panels. Long shot. The docks at night. Alice, centre. Caption: docks. Long shot. A street by day. Alice, centre. Caption: street. Long shot. An alley at dusk. Alice, centre. Caption: alley. Long shot. A room by day. Alice, centre. Caption: room. Long shot. An office by day. Alice, centre. Caption: office. Long shot. A forest at dawn. Alice, centre. Caption: forest. Long shot. A field by day. Alice, centre. Caption: field. Long shot. A shore at dusk. Alice, centre. Caption: shore. Long shot. A desert by day. Alice, centre. Caption: desert. Long shot. A mountainside at dawn. Alice, centre. Caption: mountain.](../images/gallery/20-places.strip.svg)

You cannot describe a place in your own words, such as "a rainy street corner at midnight". To
draw that, a program would have to guess what you mean, and it would sometimes guess wrong. With a
name from the list, you always know what you get.

A panel can also show a place with nobody in it. Leave the cast out, and Scenet draws the whole
place. You can still add captions and sounds. The description that Scenet writes then says, for
example, `Long shot. A street at night, in the rain.` The playground has an example: [A panel with
nobody in it](https://creatoan.github.io/scenet/playground/#example=a-panel-with-nobody-in-it).

## The horizon

The [`horizon`](../reference/language/setting.md#settinghorizon) is the line where the ground ends
and what is behind it begins. It can be `high`, `mid` or `low`. With a high horizon, you see more
ground. With a low horizon, you see more sky.

```{code-block} yaml
:caption: horizons.scene.yaml

# The horizon: one line for the whole panel, which every mass is composed against.
#
# Masses of the ground sort -- ground, floor, water -- start at the horizon and run down to
# the bottom edge; masses that stand in the world rise from it. A high horizon sits near the
# top of the frame, so more ground is in view; a low one gives the panel to the sky.
#
# The same shore three times, with nothing changed but `horizon`, which each caption names.
# Alice stands where she stands in each: the camera frames the cast, and the horizon moves
# only the backdrop.

panel:
  size: [900, 560]

camera:
  shot: long_shot

cast:
  alice: {reference: alice, at: left_third, facing: right}

panels:
  high:
    setting: {place: shore, horizon: high}
    script: [caption: {text: "A high horizon: more ground in view.", kind: editorial}]
  mid:
    setting: {place: shore, horizon: mid}
    script: [caption: {text: "A horizon in the middle.", kind: editorial}]
  low:
    setting: {place: shore, horizon: low}
    script: [caption: {text: "A low horizon: the panel is mostly sky.", kind: editorial}]
```

![A strip of 3 panels. Long shot. A shore by day. Alice, centre. Editor's note: A high horizon: more ground in view. Long shot. A shore by day. Alice, centre. Editor's note: A horizon in the middle. Long shot. A shore by day. Alice, centre. Editor's note: A low horizon: the panel is mostly sky.](../images/gallery/72-three-horizons.strip.svg)

## The hour and the weather

The [`time`](../reference/language/setting.md#settingtime) is `dawn`, `day`, `dusk` or `night`.
The [`weather`](../reference/language/setting.md#settingweather) is `clear`, `rain`, `fog` or
`snow`. Save the scene from the top of this chapter:

```{code-block} yaml
:caption: hours.scene.yaml

# Time of day and weather, on one place.
#
# `time` does not tint a daytime panel. It supplies the two ends of the value ladder --
# the foreground and the atmosphere -- and the planes are spaced between them. So night
# is a darker, narrower ladder, which is what night actually does to a drawn scene, and
# the ladder stays monotonic in depth at every hour.
#
# `weather` adds a layer over that. Fog is a turbulence veil tinted with the atmosphere
# itself, because fog *is* the atmosphere arriving in the foreground. Rain and snow carry
# the same veil as cloud -- nearer, and so darker than the sky it covers -- and put
# falling marks over the figures and below the lettering. Rain flips to ink over a
# bright sky and to paper over a dark one. Snow is white in every setting.
#
# The determinism contract is on the **emitted SVG text**, which stays byte-identical.
# It has never been on pixels: `feTurbulence` is reproducible by specification -- the
# spec ships reference code and the seed is fixed -- and browsers still agree only
# approximately on what to paint from it. See docs/reference/language/index.md.

palette: tinted

panel:
  size: [1100, 620]

camera:
  shot: long_shot

cast:
  alice: {reference: alice, at: left_third, pose: arms_crossed}
  bob:   {reference: bob,   at: right_third, facing: left}

staging:
  - alice left_of bob
  - alice looking_at bob
  - alice ground_shared_with bob

panels:
  midnight:
    setting: {place: docks, time: night, weather: rain}
    script:
      - caption: {text: "Midnight. The docks.", kind: locale, prefer: top_left}
      - say: {by: alice, text: "You said you would be here at ten."}
      - say: {by: bob, text: "I was.", kind: whisper}

  morning:
    setting: {place: docks, time: dawn, weather: fog}
    script:
      - caption: {text: "Six hours later.", kind: locale, prefer: top_left}

  noon:
    setting: {place: docks, time: day, weather: clear}
    script:
      - caption: {text: "It never rains at noon.", kind: editorial, prefer: top_right}

  winter:
    setting: {place: docks, time: dusk, weather: snow}
    script:
      - caption: {text: "December.", kind: locale, prefer: top_left}
```

```bash
scenet build hours.scene.yaml --strip
```

```text
wrote hours.midnight.svg
wrote hours.morning.svg
wrote hours.noon.svg
wrote hours.winter.svg
wrote hours.strip.svg
```

## Masses and planes

Scenet draws every place from large simple shapes, called
[`masses`](../reference/language/setting.md#settingmasses). A wall is a mass, and so is the sky.
When no place on the list suits you, you can write the masses yourself. Each mass has three keys:

- [`kind`](../reference/language/setting.md#settingmasseskind) is what the mass is, such as
  `water` or `building`. It decides the shape of its outline.
- [`plane`](../reference/language/setting.md#settingmassesplane) is how far away the mass is:
  `foreground`, `near`, `mid` or `far`. It decides how dark the mass is, and what is drawn over
  what.
- [`spans`](../reference/language/setting.md#settingmassesspans) is the part of the width that the
  mass takes: `full`, `left`, `center` or `right`.

```{code-block} yaml
:caption: masses.scene.yaml

# Masses, planes and the notan value ladder -- written out by hand.
#
# `place:` is the headline surface, and 20-places shows it. This is the layer
# underneath: the mass list a place expands into, which stays authorable when you want
# control. Every one of the twelve mass kinds appears across these two panels.
#
# Value comes from the *plane*, never from the kind. Reading front to back a mass never
# gets darker, which is aerial perspective as a parametric rule -- and it is why two
# masses at one distance read as one mass, which is the whole notan argument.

palette: tinted

panel:
  size: [1000, 620]

camera:
  shot: long_shot

panels:
  # Outdoors: the seven exterior kinds, stacked back to front.
  outside:
    setting:
      horizon: mid
      masses:
        - {kind: sky,        plane: far}
        - {kind: solid,      plane: far,  spans: left}
        - {kind: building,   plane: mid,  spans: right}
        - {kind: water,      plane: mid}
        - {kind: structural, plane: near, spans: right}
        - {kind: plant,      plane: near, spans: left}
        - {kind: ground,     plane: near}
    cast:
      alice: {reference: alice, at: center}
    script:
      - caption: {text: "Every shape here is one line of the document.", kind: editorial}

  # Indoors: the five interior kinds. A `window` is toned one plane *farther* than the
  # wall it is cut into, because a window is a hole showing a more distant plane.
  inside:
    setting:
      horizon: mid
      time: dusk
      masses:
        - {kind: wall,      plane: far}
        - {kind: window,    plane: far,  spans: right}
        - {kind: ceiling,   plane: mid}
        - {kind: floor,     plane: near}
        - {kind: furniture, plane: near, spans: left}
    cast:
      bob: {reference: bob, at: right_third, facing: left}
    script:
      - caption: {text: "Indoors, at dusk.", kind: locale}
```

![A strip of 2 panels. Long shot. Outdoors by day. Alice, centre. Editor's note: Every shape here is one line of the document. Long shot. A room at dusk. Bob, right. Caption: Indoors, at dusk.](../images/gallery/19-setting.strip.svg)

A mass on the `foreground` plane is drawn over the characters. In this example, it is a
dark building, and Alice's arm goes behind it:

```{code-block} yaml
:caption: in-front.panel.yaml

# In front of the cast: a mass on the `foreground` plane.
#
# Masses on the `near`, `mid` and `far` planes stand behind everybody. One on `foreground`
# is drawn over the cast, the way a doorway in silhouette is, and darkest of all: reading
# front to back, a mass never gets darker. Here it is the corner of a
# building, and Alice's arm goes behind it.
#
# `spans` says how much of the width a mass covers: `full`, the default, written out here,
# `left`, `right`, or `center` -- the hill in the distance.

panel:
  size: [1100, 700]

camera:
  shot: full_shot

setting:
  horizon: mid
  time: dusk
  masses:
    - {kind: sky,        plane: far,        spans: full}
    - {kind: solid,      plane: far,        spans: center}
    - {kind: ground,     plane: near,       spans: full}
    - {kind: building,   plane: foreground, spans: left}

cast:
  alice: {reference: alice, at: left_third, facing: left, pose: pointing}
  bob:   {reference: bob,   at: right_third, facing: left}

staging:
  - alice left_of bob

script:
  - say: {by: alice, text: "Are you coming in?"}
  - say: {by: bob, text: "When the sun is down."}
```

![Full shot. Outdoors at dusk. Alice, centre left, pointing; Bob, centre right. Alice: Are you coming in? Bob: When the sun is down.](../images/gallery/47-in-front-of-the-cast.svg)

## Colour

By default, Scenet draws in shades of grey, from the white of the paper to the black of the ink.
The [`palette`](../reference/language/palette.md) says what to draw with. `mono` gives you the
greys. `tinted` replaces each grey with a colour that is exactly as light or as dark. If you write
the palette beside `panels:`, all the panels use it.

```{code-block} yaml
:caption: tinted.scene.yaml

# The tinted palette: the value ladder in colour, at every hour.
#
# `palette: tinted`, written beside `panels:`, is a default every panel inherits. Each value
# on the ladder is drawn in its twin: a colour with the same lightness, on the same rung,
# at the same hour. Each hour has a shadow hue at the front and an atmosphere hue at the
# sky -- warm light and cool shadow, as painters put it -- and the planes between move from
# one to the other, so with distance colour drifts toward the colour of the air. Night is
# blue all the way back, and the dark end of the ladder holds almost no colour at all.
#
# Build it with `--mono`, or write `palette: mono`, and every panel is the grey one, value
# for value: colour never changes a value, so nothing moves.

palette: tinted

panel:
  size: [1100, 620]

camera:
  shot: long_shot

cast:
  alice: {reference: alice, at: left_third, pose: arms_crossed}
  bob:   {reference: bob,   at: right_third, facing: left}

staging:
  - alice left_of bob
  - alice looking_at bob
  - alice ground_shared_with bob

pages:
  - tiers:
      - panels: [dawn, noon]
      - panels: [dusk, midnight]

panels:
  dawn:
    setting: {place: docks, time: dawn, weather: fog}
    script:
      - caption: {text: "Dawn.", kind: locale, prefer: top_left}

  noon:
    setting: {place: docks, time: day}
    script:
      - caption: {text: "Noon.", kind: locale, prefer: top_left}

  dusk:
    setting: {place: docks, time: dusk}
    script:
      - caption: {text: "Dusk.", kind: locale, prefer: top_left}

  midnight:
    setting: {place: docks, time: night, weather: rain}
    script:
      - caption: {text: "Midnight.", kind: locale, prefer: top_left}
```

![A page of 4 panels. Long shot. The docks at dawn, in fog. Alice, left, arms crossed, looking at Bob; Bob, right. Caption: Dawn. Long shot. The docks by day. Alice, left, arms crossed, looking at Bob; Bob, right. Caption: Noon. Long shot. The docks at dusk. Alice, left, arms crossed, looking at Bob; Bob, right. Caption: Dusk. Long shot. The docks at night, in the rain. Alice, left, arms crossed, looking at Bob; Bob, right. Caption: Midnight.](../images/gallery/40-tinted-hours.page-1.svg)

One panel can also have its own palette. Here the middle panel has `palette: mono`. Comics often
use grey in this way to show a memory:

```{code-block} yaml
:caption: flashback.scene.yaml

# A flashback in grey, on a page in colour.
#
# `palette: tinted` beside `panels:` colours every panel, and the middle one writes
# `palette: mono` for itself: the way a comic drops into grey for a memory. Unlike
# `direction`, which is the whole document's, a palette may be a panel's own. A page read
# two ways has no order a reader could follow; a page in two palettes is a convention.
#
# The yellow `warm` caption says where the story is now. In the grey panel the caption is
# `paper`, because a memory has no hour of its own to name.

palette: tinted

panel:
  size: [1100, 620]

camera:
  shot: medium_shot

setting: {place: street, time: dusk}

cast:
  alice: {reference: alice, at: left_third, facing: right}
  bob:   {reference: bob,   at: right_third, facing: left}

staging:
  - alice left_of bob
  - alice looking_at bob
  - bob looking_at alice

pages:
  - tiers:
      - panels: [now]
      - panels: [then]
      - panels: [again]

panels:
  now:
    cast:
      alice: {expression: happy}
      bob: {expression: surprise}
    script:
      - caption: {text: "The same street, years on.", kind: locale, tone: warm, prefer: top_left}
      - say: {by: alice, text: "You haven't changed."}

  then:
    palette: mono
    setting: {time: day}
    cast:
      alice: {expression: sad}
      bob: {expression: neutral}
    script:
      - caption: {text: "Ten years earlier.", kind: locale, prefer: top_left}
      - say: {by: bob, text: "Promise you'll come back."}

  again:
    cast:
      alice: {expression: laughing}
      bob: {expression: happy}
    script:
      - say: {by: bob, text: "Neither have you."}
```

![A page of 3 panels. Medium shot. A street at dusk. Alice, centre left, happy, looking at Bob; Bob, centre right, surprised, looking at Alice. Caption: The same street, years on. Alice: You haven't changed. Medium shot. A street by day. Alice, centre left, sad, looking at Bob; Bob, centre right, looking at Alice. Caption: Ten years earlier. Bob: Promise you'll come back. Medium shot. A street at dusk. Alice, centre left, laughing, looking at Bob; Bob, centre right, happy, looking at Alice. Bob: Neither have you.](../images/gallery/41-flashback.page-1.svg)

## What the compiler decided

**The nearer a mass is, the darker it is.** Only its plane decides this, not its kind. A mass is
never darker than one that is nearer to you. Two masses on the same plane have the same shade, so
they look like one large shape. Cartoonists plan the dark and light parts of a panel in the same
way.

**The time of day changes all the shades.** `time` sets how dark the nearest shapes are and how
light the air is. Scenet spaces the other planes between these two. At night, everything is
darker, and the shades are closer to each other.

**Weather never covers the text.** Fog is drawn over the background but behind the characters.
Rain and snow add clouds to the background, and fall in front of the characters. The balloons,
captions and sounds are drawn over all of it.

**Colour never makes anything lighter or darker.** Scenet decides everything in grey first,
including whether you can read the text on its box. Then it replaces each grey with its colour. So
you can draw a tinted panel in grey with `scenet build --mono`, and nothing moves.

**A setting says where in only one way.** You can use a place, a list of masses, or a picture of
your own, but only one of the three. If you write both `place` and `masses`, you get the error
[`conflicting-setting`](../reference/diagnostics.md#conflicting-setting). If the place does not
exist, you get the error [`unknown-place`](../reference/diagnostics.md#unknown-place):

```{scenet-example}
:gives: unknown-place

setting: {place: harbour}
cast: {alice: {reference: alice}}
```

## Try it

- [Masses and planes](https://creatoan.github.io/scenet/playground/#example=setting): move the
  `water` to the `near` plane.
- [Ten places](https://creatoan.github.io/scenet/playground/#example=places): give every panel
  `time: night`.
- [Time and weather](https://creatoan.github.io/scenet/playground/#example=atmosphere): this is
  the scene you built. Make it snow at midnight.
- [Tinted hours](https://creatoan.github.io/scenet/playground/#example=tinted-hours): write
  `palette: mono`, and compare the two.
- [A flashback](https://creatoan.github.io/scenet/playground/#example=flashback): move
  `palette: mono` to the last panel.
- [In front of the
  cast](https://creatoan.github.io/scenet/playground/#example=in-front-of-the-cast): for the
  building, change `spans: left` to `spans: right`.
- [Three horizons](https://creatoan.github.io/scenet/playground/#example=three-horizons): change
  the place to `desert`.
- [A panel with nobody in
  it](https://creatoan.github.io/scenet/playground/#example=a-panel-with-nobody-in-it): add a cast
  to this panel.

## Check it

```bash
scenet check hours.scene.yaml masses.scene.yaml flashback.scene.yaml
```

```text
hours.scene.yaml: ok
masses.scene.yaml: ok
flashback.scene.yaml: ok
```

## What you learned

- `place` is one of ten places. `horizon`, `time` and `weather` change how it looks.
- `masses` lets you build a background yourself. Each mass has a `kind` and a `plane`, and says
  which part of the width it `spans`.
- The plane and the time of day decide how dark a mass is. Rain and snow fall in front of the
  characters, and fog stays behind them.
- `palette: tinted` replaces each grey with a colour that is just as light or dark. You can set it
  for the whole file or for one panel. If you do not choose, you get `mono`.

## Where to go next

- The next chapter, [Sequences](sequences.md), is about panels that follow one another.
- The language reference has a page for [`setting`](../reference/language/setting.md). It lists
  all twelve kinds of mass under
  [`setting.masses[].kind`](../reference/language/setting.md#settingmasseskind).
- It also has a page for [`palette`](../reference/language/palette.md#palette).
- [Export for image models](../howto/export_for_image_models.md) shows another use of the light
  and dark shades.
