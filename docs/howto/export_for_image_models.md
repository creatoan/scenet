# Export a panel's staging for image models

You may want an image model to paint your panel, in a style that Scenet does not have. Image models
are bad at some things: who stands where, how large they are, which way they face, how close the
camera is. Scenet decides exactly these things. It can write them in files that image models already
read: the pose of each character, a box around each one, a map of the depth, a mask, and a
description of the scene as data.

**Scenet does not run the model.** It writes the files from the [Panel
Core](../reference/panel_core.md), the compiled panel, and the same panel always gives the same
files. You then run the model of your choice yourself. The files are text, JSON and SVG. If your
tool needs a PNG, convert the SVG with any program that does it.

## Build them

```bash
scenet build examples/gallery/01-two-characters.panel.yaml --conditioning
```

This writes five files beside `01-two-characters.svg`:

| File | What it is | Read by |
|---|---|---|
| `01-two-characters.pose.json` | The skeleton of each character, in the COCO-18 form of [OpenPose](https://github.com/CMU-Perceptual-Computing-Lab/openpose/blob/master/doc/02_output.md) | ControlNet's OpenPose tools: ComfyUI's `POSE_KEYPOINT`, the WebUI pose editor |
| `01-two-characters.boxes.json` | A phrase and a box for each figure | GLIGEN, and later models that take boxes |
| `01-two-characters.depth.svg` | How near things are: white is near, black is far. Each thing is one flat grey, and floors fade into the distance | ControlNet depth, after you convert it to pixels |
| `01-two-characters.mask.svg` | Each figure and each part of the backdrop in a flat colour of its own | Prompts for one region, and repainting one figure |
| `01-two-characters.semantics.json` | The camera, the setting, the cast and the text, as data | Whatever writes your prompt |

For a scene or a comic script, you get five files for each panel, named after the panel's SVG. From
Python:

```python
import scenet
from scenet import render_conditioning

core = scenet.compile_panel("""
camera: {shot: full_shot}
cast:
  alice: {reference: alice, pose: pointing}
  bob: {reference: bob, facing: left}
staging: [alice left_of bob, alice looking_at bob]
""").core

exports = render_conditioning(core)
files = dict(exports.files())
assert list(files) == [".pose.json", ".boxes.json", ".depth.svg", ".mask.svg", ".semantics.json"]
```

With the [MCP server](../reference/mcp.md), give `conditioning: true` to `render`, and it returns
the same five for each panel.

The [playground](https://creatoan.github.io/scenet/playground/) shows them in its Depth, Mask, Pose,
Boxes and Semantics tabs, with all the panels side by side, each under its name. It draws the pose
as OpenPose draws a skeleton, and the boxes as rectangles with their phrases. Its Download menu
gives you the five files of a panel. For a document of several panels, it gives a ZIP with the files
of each, named as `build --conditioning` names them.

![The docks at noon, Alice and Bob on the quay, as Scenet draws them](../images/conditioning/panel.svg)

![Its depth map: the sky black, the far warehouses and pilings in flat steps, the water and the quay paling from the horizon toward the bottom edge, the two figures white](../images/conditioning/depth.svg)

![Its mask: every figure and mass in a colour of its own](../images/conditioning/mask.svg)

## The pose

`people[]` has one entry for each character, in the order of the Panel Core. An entry has 18 points,
each written as `x, y, confidence`. The points are in COCO-18 order: nose, neck, right shoulder,
elbow, wrist, left shoulder, elbow, wrist, right hip, knee, ankle, left hip, knee, ankle, right eye,
left eye, right ear, left ear.

The positions are in pixels, on a canvas of `canvas_width` by `canvas_height`. This is the size of
the panel, with one pixel for each unit, rounded up. If your tool wants fractions, divide by the
size of the canvas.

**Left and right are the character's own.** Every Scenet body faces the reader, turned a little to
one side, so its right hand is on your left. Scenet names its joints the other way: `shoulder_l` is
the shoulder on the left of the screen when the puppet is at rest. The export translates the names,
according to the way the character faces:

| `facing` | OpenPose right | OpenPose left |
|---|---|---|
| `right` | `shoulder_l`, `elbow_l`, `wrist_l`, `hip_l`, … `eye_l` | the `_r` joints |
| `left` (mirrored) | the `_r` joints | the `_l` joints |

So the character's right shoulder is always on the reader's left, and the model never takes it for
somebody seen from behind.

A point is `0, 0, 0`, which is how OpenPose writes a part it did not find, in these cases:

- The point is outside what the panel shows. A medium shot has no knees, for example, and a slanted
  panel cuts off its corners.
- The puppet has no joint of that name.
- The point is an ear. Puppets have no ears among their joints.

Scenet's joints `root`, `spine` and `head` have no equivalent in COCO-18, so they are left out.
People who are already in a picture of yours are not in `people`, because Scenet does not know their
pose. A character whose `body_plan` is not `human` keeps its place in `people`, but all its points
are missing. These are the joints of a person, and a dog does not have them.

## The boxes

```python
import json

import scenet
from scenet import render_conditioning

core = scenet.compile_panel("""
camera: {shot: full_shot}
cast:
  alice: {reference: alice, pose: pointing, expression: angry}
  bob: {reference: bob, facing: left}
staging: [alice left_of bob]
""").core

boxes = json.loads(render_conditioning(core).boxes)["boxes"]
phrases = [box["phrase"] for box in boxes]
locations = [box["box"] for box in boxes]
assert phrases == ["Alice, pointing, angry", "Bob"]
assert all(0 <= value <= 1 for box in locations for value in box)
```

Each box is `[xmin, ymin, xmax, ymax]`, in fractions of the panel. In the example, `phrases` and
`locations` are what the GLIGEN pipeline of the diffusers library takes as `gligen_phrases` and
`gligen_boxes`.

The box of a character is the smallest rectangle around its outline, cropped to the panel. For
somebody who is already in your picture, it goes around the body and the face you measured. The
phrase is what the panel's [description](make_accessible_output.md) says of the character, without
the place, which the box already gives.

## Depth and masks

### How the depth map is made

Scenet's pictures are flat. Scenet knows what is in front of what, but not how far away anything is.
So the depth map uses one flat grey for each level, in even steps, and the nearest level is white.
Black means as far as possible: the paper, the sky, and a picture of yours, since Scenet does not
know what is in it.

Do not be surprised if this is the opposite of the panel itself, where distant things are paler.
Models expect white to be near.

A ground, a floor or a stretch of water is different, because it goes from the reader's feet to the
horizon. In one flat grey, a model would take it for a wall with the figures in front. So Scenet
fades it: from its own grey at the horizon to a paler one at the bottom of the panel. A ceiling
fades in the same way toward the top. The fade is even, because models measure the inverse of the
distance, and on flat ground that grows evenly from the horizon down.

- **At the horizon, the surface has the grey of its own level.** Real distance would make it black
  there. But Scenet stands walls and buildings on the horizon line, and black would put the ground
  behind them.
- **At the edge of the panel, it has the grey of the farthest figure**, which is white when all the
  figures are. So the floor at a figure's feet is never nearer than the figure. In the alley
  example, a wall in the foreground is white and Alice is one step darker, so the ground stops at
  her grey.
- **If the fade would not make it paler, the surface stays flat.** This happens with a ground in the
  `foreground` plane, which is drawn in front of all the characters and is already paler than they
  are.

In the SVG, the paint of a faded surface also names its flat grey, as in `fill="url(#ramp-4)
#bfbfbf"`. A program that cannot draw the fade uses that grey, and you can read the level of any
region from its `fill`. If you edit a Panel Core by hand and remove its horizon, each surface fades
from its own far edge instead: the top of a ground, the bottom of a ceiling.

### How the mask is made

The mask fills each region with its own colour. A region has the same id as in the panel's SVG, such
as `actor-alice`, `mass-m0` or `figure-ana`, so you can read its colour from the mask. The semantics
file says, under the same id, whether a region is a character or what kind of backdrop it is.

**A character usually keeps its colour from one panel to the next, but not always.** Scenet chooses
one of 64 hues from the character's id. When two characters in a panel get the same hue, the one
whose id comes later in sorted order takes the next free hue. With four characters in a panel, this
happens about one time in ten. So do not assume the colour. Read it from the SVG, or from the
semantics file, where each entry of `actors` and `figures` has its `mask`.

Somebody who is already in your picture has the colour of the character they play. The parts of the
backdrop have paler, greyer colours that no character can have.

### What both have in common

Both files have the same size as the pose: one pixel for each unit. So the positions agree in all
the exports. If the size of a panel is not a whole number, as can happen on a page, the panel is not
stretched, and the last pixels past its edge are black. The edges are sharp, so a program that
converts the SVG to pixels does not mix two regions into a third colour.

Both use the outlines that Scenet used for the layout: the outline around a character, the shape of
a backdrop part, and the body and face of somebody in your picture. They do not show the arms and
legs. These files say where a character is, and the pose says how it stands. Marks and sound effects
are drawn around a figure and are not part of it, so neither file has them. The semantics file lists
them.

## The semantics, which is not a prompt

Each model wants its prompt written differently, and this changes every few months. So Scenet does
not write a prompt. It gives you the facts, and you write the sentence:

- the shot and the angle;
- the place, the time of day and the weather;
- for each character: its puppet, pose, expression, marks, the way it faces, whom it looks at, its
  depth, and its colour in the mask;
- everybody who is already in your picture, with their colour in the mask;
- every balloon, caption and sound effect, in reading order, each with its box. The DiffSensei model
  calls these dialog boxes.

`description` and the `label` of each entry are the same words a screen reader gets.

## Right to left, figures, pictures

- **A panel read right to left** has the same pose, boxes, depth and mask as the panel read left to
  right, because the scene is not mirrored. The semantics file gives the `direction`, names the
  characters from the right in its description, and has each balloon where it was placed.
- **People who are already in your picture** have boxes, regions in the mask, and one shared level
  of depth in front of the picture, because Scenet does not know which of them is nearer. They have
  no pose and no camera: the artist chose those.
- **With a picture of yours as the setting**, the picture is the farthest level of the depth map and
  the background of the mask. The semantics file names the picture, and says nothing about its place
  or time of day.
- **A panel in colour** has the same pose, boxes, depth and mask as in grey, because a
  [palette](../reference/language/palette.md#palette) moves nothing and changes no shade. The
  semantics file has `"palette": "tinted"` for it, and nothing for a panel in `mono`.

## A whole page

Scenet compiles each panel of a page at the exact size of its frame. So to go from a position in the
panel to one on the page, you add the position of the frame. `--core` writes the frames of each page
in the page's Page Core. For a model that takes the layout of a whole page, such as DiffSensei,
combine the frames with the boxes of each panel:

```python
import json

import scenet
from scenet import render_conditioning

book = scenet.compile("""
cast: {alice: {reference: alice}, bob: {reference: bob}}
panels:
  one: {staging: [alice left_of bob]}
  two: {camera: {shot: close_up}}
pages: [{tiers: [{panels: [one, two]}]}]
""")

page = book.pages[0]
layout = []
for frame in page.frames:
    core = book.panels[frame.panel].core
    for box in json.loads(render_conditioning(core).boxes)["boxes"]:
        xmin, ymin, xmax, ymax = box["box"]
        layout.append(
            {
                "panel": frame.panel,
                "id": box["id"],
                "box": [
                    frame.x + xmin * frame.width,
                    frame.y + ymin * frame.height,
                    frame.x + xmax * frame.width,
                    frame.y + ymax * frame.height,
                ],
            }
        )
assert {entry["panel"] for entry in layout} == {"one", "two"}
```

The frame of a slanted panel also has an `outline`, and the frame of an inset a `clearance`, the
space kept free around it. Both are in the units of the page.
