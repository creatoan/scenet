# Read what it decided

Suppose your program needs to know where Bob's mouth is. The SVG is only a picture, so it would be
hard to find out from there. The Panel Core gives you the answer directly. It holds every number
that the compiler chose, next to the names you used in the document. In this chapter, you read a
Core as Python objects and as JSON. Then you change it and draw it again.

## What you will build

You will write scripts that ask questions about a compiled panel: how large the camera drew the
people, where a mouth is, where each balloon is, and how its text was broken into lines. Then you
write the Core to a file, move a balloon in it, read it back and draw it. At the end, you check
that compiling a document twice gives exactly the same bytes.

Save this panel as `talk.panel.yaml`, in the same folder as your scripts. It is the gallery's example
[Two characters](../../gallery.md#two-characters):

```{code-block} yaml
:caption: talk.panel.yaml

panel:
  size: [1000, 800]

camera:
  shot: medium_shot

cast:
  alice: {reference: alice, pose: pointing,     at: left_third}
  bob:   {reference: bob,   pose: arms_crossed, at: right_third, facing: left}

staging:
  - alice left_of bob
  - alice looking_at bob
  - alice ground_shared_with bob

script:
  - say: {by: alice, text: "You forgot your umbrella!", prefer: top_left}
  - say: {by: bob,   text: "I know."}
```

## The Core, as objects

A [`PanelCore`](../../reference/api/public/PanelCore.md) is made of Python objects that you can
read but not change. `actors` are the people in the cast, `balloons` are the balloons, and
`camera` is the shot. The page on [the Panel Core types](../../reference/api/public/core-types.md)
describes each kind of object.

People keep the names you gave them. [`actor`](../../reference/api/public/PanelCore.md) finds a
person by that name, and the `speaker` of a balloon is the name of the person who speaks:

```python
from pathlib import Path

import scenet

core = scenet.compile_panel(Path("talk.panel.yaml")).core
print(core.width, core.height, core.camera.shot, "scale", core.camera.scale)

alice = core.actor("alice")
print(alice.reference, alice.pose, "at", alice.transform.x, "depth", alice.depth)
print("mouth", alice.anchors["mouth"])

for balloon in core.balloons:
    print(balloon.id, balloon.speaker, balloon.lines, balloon.box)
```

```text
1000.0 800.0 medium_shot scale 2.02
alice pointing at 100.94 depth 0
mouth (100.94, 231.41)
b0 alice ('You forgot', 'your umbrella!') x=252.14 y=57.36 width=203.11 height=100.8
b1 bob ('I know.',) x=500.58 y=174.53 width=115.78 height=65.8
```

All the positions are in the units of the panel. They are measured from the top left corner, and
`y` grows downwards. `lines` is the text of the balloon, broken into lines by the compiler. The
compiler measured these lines in the font it draws them in, and made the box as large as they
need.

## The Core, as JSON

[`to_json`](../../reference/api/public/PanelCore.md) turns the Core into JSON. The keys are
sorted, so you can compare two Cores with `diff`.
[`from_json`](../../reference/api/public/PanelCore.md) reads the JSON back and checks it.
`scenet build --core` writes the same JSON next to the SVG. [The Panel Core
reference](../../reference/panel_core.md) describes every field.

```python
import json
from pathlib import Path

import scenet
from scenet import PanelCore

core = scenet.compile_panel(Path("talk.panel.yaml")).core
Path("talk.core.json").write_text(core.to_json(), encoding="utf-8")

document = json.loads(Path("talk.core.json").read_text(encoding="utf-8"))
print(sorted(document))
print(document["format_version"], document["balloons"][1]["lines"])

restored = PanelCore.from_json(Path("talk.core.json").read_text(encoding="utf-8"))
print(restored == core)
```

```text
['$schema', 'actors', 'balloons', 'camera', 'description', 'fonts', 'format', 'format_version', 'height', 'units', 'width']
2.1 ['I know.']
True
```

`format_version` is the version of the Core format itself, not the version of Scenet. It has two
numbers, a major one and a minor one. What `from_json` does depends on them:

- If the file is in format 1, it converts it.
- If the file is in format 2 with a higher minor number than it knows, it reads the file and tells
  you what it left out.
- If the file has any other major number, it raises an error, because the picture could be wrong.

[The
reference](../../reference/panel_core.md#reading-which-versions-and-what-to-do-with-what-it-does-not-know)
gives the details.

## Edit a Core, and draw it again

`render` draws exactly what the Core says, and decides nothing itself. So you can save a Core,
change it by hand or with another tool, and draw the changed version. You do not need the original
document for that. This script changes the JSON. It moves Alice's balloon down by 60 units,
together with the start of its tail:

```python
import json
from pathlib import Path

import scenet
from scenet import PanelCore, render

core = scenet.compile_panel(Path("talk.panel.yaml")).core
document = json.loads(core.to_json())

balloon = document["balloons"][0]
balloon["box"]["y"] += 60
x, y = balloon["tail"]["start"]
balloon["tail"]["start"] = [x, y + 60]
Path("talk.core.json").write_text(json.dumps(document, indent=2), encoding="utf-8")

edited = PanelCore.from_json(Path("talk.core.json").read_text(encoding="utf-8"))
print(core.balloons[0].box.y, "->", edited.balloons[0].box.y)
Path("talk.svg").write_text(render(edited), encoding="utf-8")
print(render(edited) == render(core))
```

```text
57.36 -> 117.36
False
```

You can also make a change in Python. You cannot modify the objects of a Core, so use `model_copy`
to make a changed copy:

```python
from pathlib import Path

import scenet

core = scenet.compile_panel(Path("talk.panel.yaml")).core
bob = core.balloons[1]
louder = bob.model_copy(update={"font_size": bob.font_size * 1.25})
edited = core.model_copy(update={"balloons": (core.balloons[0], louder)})
print(bob.font_size, "->", edited.balloons[1].font_size)
```

```text
28.0 -> 35.0
```

Scenet does not check your changes against the rules of the compiler. If you move a balloon over a
face, it is drawn over the face. After a change, it is up to you to keep the reading order, to
leave the faces free, and to make each tail reach its mouth.

## A page's Core

A page has its own Core, a [`PageCore`](../../reference/api/public/PageCore.md). It gives the size
of the page and the place of each panel on it. The place of a panel is called its **frame**. Each
panel is compiled at the size of its frame, so the two sizes are the same. Save this as
`page.scene.yaml`:

```{code-block} yaml
:caption: page.scene.yaml

page: {size: [1500, 1000], margin: 60, gutter: 30}
cast:
  alice: {reference: alice}
pages:
  - tiers:
      - panels: [{use: wide, width: 2}, close]
panels:
  wide:
    camera: {shot: full_shot}
  close:
    over: wide
    camera: {shot: close_up}
```

```python
from pathlib import Path

import scenet
from scenet import PageCore

book = scenet.compile(Path("page.scene.yaml"))
page = book.pages[0]
print(page.width, page.height)
for frame in page.frames:
    core = book.panels[frame.panel].core
    print(
        frame.panel,
        "at",
        (frame.x, frame.y),
        (frame.width, frame.height),
        "->",
        core.width,
        core.height,
    )

print(PageCore.from_json(page.to_json()) == page)
```

```text
1500.0 1000.0
wide at (60.0, 60.0) (900.0, 880.0) -> 900.0 880.0
close at (990.0, 60.0) (450.0, 880.0) -> 450.0 880.0
True
```

## Determinism

If you compile the same document twice, you get the same Core, and drawing the same Core twice
gives the same bytes. Nothing in the result depends on the time, on chance, on the computer or on
the folder you work in. So your laptop and a CI server get exactly the same file. This is called
**determinism**:

```python
import hashlib
from pathlib import Path

import scenet
from scenet import render

first = render(scenet.compile_panel(Path("talk.panel.yaml")).core)
second = render(scenet.compile_panel(Path("talk.panel.yaml")).core)
print(first == second)

digest = hashlib.sha256(first.encode("utf-8")).hexdigest()
print(len(digest), digest == hashlib.sha256(second.encode("utf-8")).hexdigest())
```

```text
True
64 True
```

This lets you test your comics. You keep the SVG that a document should give, and compare each new
result with it. The saved SVG is called a golden file. You will do this in [Outputs, batch and
CI](outputs_batch_and_ci.md).

## What you learned

- **The Core holds everything that the compiler decided**: the people, the balloons, the captions
  and the camera, under the names from your document.
- **You can save a Core as JSON and read it back**, with `to_json` and `from_json`.
  `scenet build --core` writes the same file.
- **`render` draws any Core you give it.** You can change a Core and draw it, but then it is up to
  you to keep the rules of the compiler.
- **A page has a Core too.** It says where each frame is, and each panel is compiled at the size
  of its frame.
- **The same document always gives the same bytes.**

## Where to go next

- [Errors and notes](errors_and_notes.md) explains what the compiler tells you when it cannot do
  what a document asks, or when it does something slightly different.
- [The Panel Core reference](../../reference/panel_core.md) describes every field, and [the Core
  types](../../reference/api/public/core-types.md) describes every kind of object.
- [The Guarantees page](../../reference/api/guarantees.md) says exactly what determinism promises,
  and what it does not.
