# Compile and render

Scenet is a library first: the `scenet` command is a thin wrapper over the functions this
chapter calls. Here you install it, compile a document in every form it comes in, and draw
the result with every renderer there is.

Two functions compile a document.
[`scenet.compile`](../../reference/api/public/compile.md) compiles any document -- a panel, a
scene, a comic script -- and returns a [`Book`](../../reference/api/public/Book.md) of every
panel and page; [`compile_panel`](../../reference/api/public/compile_panel.md) compiles a
document of one panel and returns that panel. Each takes a `str` as the document's text and a
`Path` as its file. Write `import scenet` and call `scenet.compile`, as you would
`re.compile`: imported bare, it would hide Python's own `compile`.

## What you will build

A script that turns documents into files: a panel compiled from a string and from a file,
a sequence drawn as a strip, a page drawn as SVG and printed as PDF, a comic script, a
panel built from Python objects, and the exports an image model reads. Each step prints
what it made, so you can see it worked.

Every example on this page is a complete script. Save it as a file, in a folder of its
own, beside the documents the page asks you to save, and run it with `python`. What it
prints is shown under it.

## Install

```bash
pip install scenet
```

Or `uv add scenet` in a project of your own. Scenet needs Python 3.12 or later, and brings
its own fonts and its own two characters, Alice and Bob: nothing is looked up on your
system.

## A panel from a string

[`compile_panel`](../../reference/api/public/compile_panel.md) compiles a panel written in
the language, as text. It returns a
[`CompileResult`](../../reference/api/public/CompileResult.md), whose `core` is the
[Panel Core](../../reference/panel_core.md): every position the compiler decided.
[`render`](../../reference/api/public/render.md) draws a Core as SVG text.

```python
import scenet
from scenet import render

result = scenet.compile_panel("""
panel: {size: [800, 500]}
cast:
  alice: {reference: alice}
script:
  - say: {by: alice, text: "Compiled from a string."}
""")

svg = render(result.core)
print(svg.splitlines()[0])
print(len(result.core.balloons), "balloon")
```

```text
<?xml version="1.0" encoding="UTF-8"?>
1 balloon
```

The SVG is complete and self-contained: lettering is drawn as glyph outlines, so no font
has to be installed where it is opened.

## A panel from a file, written to a file

Save this panel as `hello.panel.yaml`:

```{code-block} yaml
:caption: hello.panel.yaml

panel: {size: [800, 500]}
camera: {shot: medium_shot}
cast:
  alice: {reference: alice, at: left_third}
  bob: {reference: bob, at: right_third, facing: left}
staging:
  - alice left_of bob
  - alice looking_at bob
script:
  - say: {by: alice, text: "Did you compile this?"}
  - say: {by: bob, text: "Every byte of it."}
```

Handed a `Path` rather than a `str`, `compile_panel` reads the file. A renderer returns
text, so writing a file is yours to do, and you choose where:

```python
from pathlib import Path

import scenet
from scenet import render

result = scenet.compile_panel(Path("hello.panel.yaml"))

out = Path("out")
out.mkdir(exist_ok=True)
(out / "hello.svg").write_text(render(result.core), encoding="utf-8")

print(sorted(path.name for path in out.iterdir()))
print([balloon.speaker for balloon in result.core.balloons])
```

```text
['hello.svg']
['alice', 'bob']
```

Write SVG as UTF-8 with `encoding="utf-8"`: the default encoding differs between systems,
and a balloon may hold any character.

## Several panels, as a strip

A scene holds several panels under `panels:`. One may be drawn `over:` another, taking its
cast and staging and changing only what it says. Save this as `story.scene.yaml`:

```{code-block} yaml
:caption: story.scene.yaml

panel: {size: [700, 500]}
cast:
  alice: {reference: alice, at: left_third}
  bob: {reference: bob, at: right_third, facing: left}
staging:
  - alice left_of bob
  - alice looking_at bob
panels:
  wide:
    camera: {shot: full_shot}
    script:
      - say: {by: alice, text: "We need to talk."}
  close:
    over: wide
    camera: {shot: close_up}
    script:
      - say: {by: bob, text: "Must we?"}
```

[`scenet.compile`](../../reference/api/public/compile.md) compiles a scene, from a file or
from text. Its `panels` are a dictionary of results, by panel name, in reading order.
[`render_strip`](../../reference/api/public/render_strip.md) draws them side by side:

```python
from pathlib import Path

import scenet
from scenet import render, render_strip

panels = scenet.compile(Path("story.scene.yaml")).panels
print(list(panels))

for name, result in panels.items():
    Path(f"{name}.svg").write_text(render(result.core), encoding="utf-8")

strip = render_strip([(name, result.core) for name, result in panels.items()])
Path("story.svg").write_text(strip, encoding="utf-8")

same = scenet.compile(Path("story.scene.yaml").read_text(encoding="utf-8")).panels
print(same.keys() == panels.keys())
```

```text
['wide', 'close']
True
```

## Pages, and print

A scene with `pages:` lays its panels out on pages. Save this as `page.scene.yaml`:

```{code-block} yaml
:caption: page.scene.yaml

page: {size: [1500, 1000], margin: 60, gutter: 30}
cast:
  alice: {reference: alice, at: left_third}
  bob: {reference: bob, at: right_third, facing: left}
staging: [alice left_of bob]
pages:
  - tiers:
      - panels: [{use: wide, width: 2}, close]
panels:
  wide:
    camera: {shot: full_shot}
    script:
      - say: {by: alice, text: "A page of our own."}
  close:
    over: wide
    camera: {shot: close_up}
    script:
      - say: {by: bob, text: "Two panels wide."}
```

`scenet.compile` lays them out too: its [`Book`](../../reference/api/public/Book.md) holds
every panel, compiled at the shape of its frame, and a
[Page Core](../../reference/api/public/PageCore.md) for each page.

Three renderers draw pages, from the whole book as one Core document, `book.core` -- a
[Book Core](../../reference/api/public/BookCore.md), which is also what `scenet build --core`
writes as `stem.book.core.json`.
[`render_page`](../../reference/api/public/render_page.md) draws one, counted from 0;
[`render_pages`](../../reference/api/public/render_pages.md) draws every page side by side, as
one SVG; and [`render_pdf`](../../reference/api/public/render_pdf.md) prints every page, as PDF
bytes:

```python
from pathlib import Path

import scenet
from scenet import render_page, render_pages, render_pdf

book = scenet.compile(Path("page.scene.yaml"))
print(len(book.pages), "page,", list(book.panels), "on it")

Path("page-1.svg").write_text(render_page(book.core, 0), encoding="utf-8")
Path("spread.svg").write_text(render_pages(book.core), encoding="utf-8")

pdf = render_pdf(book.core, resources=book.resources)
Path("page.pdf").write_bytes(pdf)
print(pdf[:5])

again = scenet.compile(Path("page.scene.yaml").read_text(encoding="utf-8"))
print(list(again.panels) == list(book.panels))
```

```text
1 page, ['wide', 'close'] on it
b'%PDF-'
True
```

The PDF is written with `write_bytes`: it is binary, and is the only renderer that returns
bytes. Its pages measure what `page.size` says, in tenths of a millimetre.

## A comic script

A comic script is the format writers already use: `PAGE` and `PANEL` headings, a line of
description, and dialogue. Save this as `corner.script`:

```{code-block} scenet-script
:caption: corner.script

---
cast:
  ALICE: {reference: alice, at: left_third}
  BOB: {reference: bob, at: right_third, facing: left}
---

PAGE ONE

PANEL 1
@shot: full_shot
Alice and Bob meet on a street corner.

ALICE
You forgot your umbrella!

PANEL 2
@shot: close_up

BOB
I know.
```

`scenet.compile` reads a `.script` file as a comic script, by its name; text has no name, so
say what it is with `syntax="script"`. The front matter between the `---` lines casts its
characters, by the names the dialogue gives them:

```python
from pathlib import Path

import scenet

book = scenet.compile(Path("corner.script").read_text(encoding="utf-8"), syntax="script")
print(list(book.panels))
print([balloon.speaker for result in book.panels.values() for balloon in result.core.balloons])

print(list(scenet.compile(Path("corner.script")).panels) == list(book.panels))
```

```text
['1', '2']
['ALICE', 'BOB']
True
```

## Any document, whatever it is

`scenet.compile` takes the path of a panel, a scene or a comic script alike, and chooses the
syntax by the file's name: `.yaml` or `.yml`, `.json`, `.script`. It is the call to make when
the reader of your program chooses the file:

```python
from pathlib import Path

import scenet

for name in ["hello.panel.yaml", "story.scene.yaml", "corner.script"]:
    panels = scenet.compile(Path(name)).panels
    print(f"{name}: {list(panels)}")
```

```text
hello.panel.yaml: ['panel']
story.scene.yaml: ['wide', 'close']
corner.script: ['1', '2']
```

A single panel's only result is named `panel`.

## A panel built in Python

The language is a set of Python models, and a document is one of them once it is read.
Build a [`PanelIR`](../../reference/api/public/PanelIR.md) yourself, and compile it with
[`compile_ir`](../../reference/api/public/compile_ir.md):

```python
from scenet import CastMember, PanelIR, PanelSpec, SayEvent, compile_ir, render

panel = PanelIR(
    panel=PanelSpec(size=(800, 500)),
    cast={"alice": CastMember(reference="alice")},
    script=(SayEvent(by="alice", text="Built, not written."),),
)
result = compile_ir(panel)
print(result.core.width, result.core.height)
print(result.core.balloons[0].lines)
print(render(result.core).startswith("<?xml"))
```

```text
800.0 500.0
('Built, not', 'written.')
True
```

Each model checks its values as it is built: a bad one raises pydantic's
`ValidationError`, at the line that built it.

## The geometry, and exports for image models

Two more renderers draw what the compiler decided rather than the panel.
[`render_debug`](../../reference/api/public/render_debug.md) draws its geometry: each
figure's outline, the face zones no balloon may cover, the anchors, the gaze, the tails'
routes. [`render_conditioning`](../../reference/api/public/render_conditioning.md) draws the
staging for an image model, as a
[`Conditioning`](../../reference/api/public/Conditioning.md): a pose, boxes, a depth map, a
mask and a description of what the panel holds:

```python
import json
from pathlib import Path

import scenet
from scenet import render_conditioning, render_debug

core = scenet.compile_panel(Path("hello.panel.yaml")).core
Path("hello.debug.svg").write_text(render_debug(core), encoding="utf-8")

exports = render_conditioning(core)
pose = json.loads(exports.pose)
print(pose["canvas_width"], pose["canvas_height"], len(pose["people"]), "people")
semantics = json.loads(exports.semantics)
print(sorted(semantics))
```

```text
800 500 2 people
['actors', 'camera', 'canvas_height', 'canvas_width', 'description', 'direction', 'figures', 'lettering', 'setting']
```

`pose` is OpenPose keypoints, `boxes` and `semantics` are JSON, and `depth` and `mask` are
SVG. [Export for image models](../../howto/export_for_image_models.md) says what each holds.

## What a renderer is handed back: `resources=`

A Core names the fonts it was lettered in, and the pictures it draws, by the digest of
their bytes; it holds neither. What a compile read, its result returns in `resources` --
`result.resources`, or `book.resources` for a whole book: each file's bytes, by digest --
and every renderer is handed it back as `resources=`:

- **Fonts.** Every font the document declared. A Core lettered in a font of its own, drawn
  without it, raises `RenderError` rather than letter in another face, which would not fit
  the balloons measured for it.
- **Pictures.** The bytes of every picture the document named. With `embed_images=True` an
  SVG renderer writes each into the SVG; without it, the SVG links each picture by the path
  the document wrote, which a viewer must find beside it. `render_pdf` always prints them.

This document names a font and a picture, both from the gallery's folders. Save it as
`street.panel.yaml`, with
[`fonts/ComicNeue-Regular.ttf`](https://github.com/creatoan/scenet/tree/main/examples/gallery/fonts)
and [`art/street.png`](https://github.com/creatoan/scenet/tree/main/examples/gallery/art)
beside it:

```{scenet-example}
:beside: examples/gallery
:file: street.panel.yaml

panel: {size: [900, 500]}
lettering: {font: fonts/ComicNeue-Regular.ttf}
setting: {image: art/street.png, fit: cover}
cast:
  alice: {reference: alice}
script:
  - say: {by: alice, text: "My own face, on my own street."}
```

```python
from pathlib import Path

import scenet
from scenet import RenderError, render

result = scenet.compile_panel(Path("street.panel.yaml"))
print(len(result.resources), "files: a font and a picture")

try:
    render(result.core)
except RenderError as exc:
    print("RenderError:", exc)

linked = render(result.core, resources=result.resources)
embedded = render(result.core, resources=result.resources, embed_images=True)
print('href="art/street.png"' in linked, "data:image/png;base64," in embedded)
```

```text
2 files: a font and a picture
RenderError: this panel's regular face was lettered in Comic Neue Regular (sha256 a0ee5a37c8b2), and that font is not in `resources=`, nor is it one this Scenet ships; pass the resources its compile returned as `resources=`, or compile the source again with this Scenet
True True
```

## What you learned

- **One compile for every document.** `scenet.compile` makes a `Book` of any document, text
  or file, with its pages; `compile_panel` makes the one panel of a document of one; and
  `compile_ir` a panel built in Python.
- **Seven renderers, each reading a Core and nothing else.** `render`, `render_debug`,
  `render_strip`, `render_page`, `render_pages` and `render_conditioning` return text;
  `render_pdf` returns bytes. Writing them to files is yours to do.
- **A renderer is handed back what the compile read:** its fonts and pictures, as
  `resources=`; `embed_images=True` writes the pictures into an SVG.

## Where to go next

- [Read what it decided](read_what_it_decided.md): what a Panel Core holds, and what you can
  do with it.
- [The Python reference](../../reference/api/index.md) has a page for each function here,
  with every argument, what it raises and the release it appeared in.
- [The author's tour](../first_panel.md) teaches the language your documents are written in.
