# Compile and render

Scenet is a Python library. The `scenet` command is a small program that calls the functions you
will use in this chapter. You will install Scenet, compile every kind of document it can read, and
draw the results in every way it offers.

To **compile** a document is to work out where everything goes. To **render** it is to draw the
result. Two functions compile a document:

- [`scenet.compile`](../../reference/api/public/compile.md) accepts any document: a panel, a scene
  or a comic script. It returns a [`Book`](../../reference/api/public/Book.md), which holds all
  the panels and pages.
- [`compile_panel`](../../reference/api/public/compile_panel.md) accepts a document with a single
  panel, and returns that panel.

You can give both functions either text or a file. A `str` is the text of the document, and a
`Path` is the file to read.

Always write `import scenet` and then `scenet.compile`, as you would write `re.compile`. Python
has its own function named `compile`, and `from scenet import compile` would hide it.

## What you will build

You will write several short scripts that turn documents into files. They compile a panel from
text and from a file, and draw a sequence as a strip. They draw a page as SVG and print it as PDF.
They also read a comic script, build a panel from Python objects, and make the files that an image
model reads.

Every example on this page is a complete script. Make a new folder, and save the scripts and the
documents in it. Run each script with `python`. Under each script, you see what it prints.

## Install

```bash
pip install scenet
```

If you use uv for your project, write `uv add scenet` instead. Scenet needs Python 3.12 or later.
It comes with its own fonts and two characters, Alice and Bob, and does not look for anything on
your system.

## A panel from a string

In this script, the panel is a piece of text.
[`compile_panel`](../../reference/api/public/compile_panel.md) returns a
[`CompileResult`](../../reference/api/public/CompileResult.md). Its `core` is the [Panel
Core](../../reference/panel_core.md), which holds every position that the compiler chose.
[`render`](../../reference/api/public/render.md) draws a Core and returns the SVG as text.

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

The SVG needs no other file. Its letters are drawn as shapes, so it looks the same on a computer
that does not have the font.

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

If you give `compile_panel` a `Path`, it reads the file. `render` returns text and does not write
a file. You write the file yourself, where you want it:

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

Always write the SVG with `encoding="utf-8"`. Otherwise Python may use another encoding on some
systems, and some characters in the balloons could be lost.

## Several panels, as a strip

A scene has several panels under `panels:`. A panel with `over:` starts from another panel, takes
its cast and staging, and changes only what you write. Save this as `story.scene.yaml`:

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

[`scenet.compile`](../../reference/api/public/compile.md) compiles a scene, from a file or from
text. In the result, `panels` is a dictionary. Its keys are the names of the panels, in reading
order. [`render_strip`](../../reference/api/public/render_strip.md) draws the panels side by side:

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

A scene with `pages:` puts its panels on pages. Save this as `page.scene.yaml`:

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

`scenet.compile` arranges the pages too. The [`Book`](../../reference/api/public/Book.md) it
returns holds every panel, compiled at the size it has on the page. It also holds a [Page
Core](../../reference/api/public/PageCore.md) for each page, which says where the panels go.

`book.core` is the whole book as one document, called a [Book
Core](../../reference/api/public/BookCore.md). It is also what `scenet build --core` writes as
`stem.book.core.json`, where `stem` is the name of your file. Three functions draw pages from it:

- [`render_page`](../../reference/api/public/render_page.md) draws one page as SVG. The first page
  is number 0.
- [`render_pages`](../../reference/api/public/render_pages.md) draws all the pages side by side in
  one SVG.
- [`render_pdf`](../../reference/api/public/render_pdf.md) makes a PDF with all the pages.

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

A PDF is not text, so `render_pdf` returns bytes, and you write them with `write_bytes`. The size
of the paper comes from `page.size`, in tenths of a millimetre.

## A comic script

Writers often write comics as scripts, with `PAGE` and `PANEL` headings, a line that describes the
panel, and the dialogue. Save this as `corner.script`:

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

The part between the `---` lines is the front matter. It says which character plays each person in
the dialogue.

When you give `scenet.compile` a file whose name ends in `.script`, it knows that the file is a
comic script. Text has no file name, so you have to say it with `syntax="script"`:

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

Sometimes the user of your program chooses the file, and you do not know what kind of document it
is. `scenet.compile` handles all of them in the same way. It looks at the end of the file name,
which can be `.yaml`, `.yml`, `.json` or `.script`:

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

When the document has a single panel, the name of that panel in the result is `panel`.

## A panel built in Python

You do not have to write a document at all. When Scenet reads a document, it turns it into Python
objects. You can create these objects yourself: make a
[`PanelIR`](../../reference/api/public/PanelIR.md), and compile it with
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

Each object checks its values when you create it. If a value is wrong, you get a `ValidationError`
from pydantic, the library that these objects are made with. The error comes from the line where
you created the object.

## The geometry, and exports for image models

Two more functions do not draw the finished panel, but what the compiler knows about it:

- [`render_debug`](../../reference/api/public/render_debug.md) draws the layout. You see the
  outline of each person, the area of each face that no balloon may cover, important points such
  as the mouth, the direction each person looks, and the path of each balloon's tail.
- [`render_conditioning`](../../reference/api/public/render_conditioning.md) makes files that an
  image model can follow when it paints the panel. It returns them in a
  [`Conditioning`](../../reference/api/public/Conditioning.md).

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

A `Conditioning` has five parts. `pose` holds the points of each body in the OpenPose format.
`boxes` and `semantics` are JSON: the boxes around things, and a description of what the panel
holds. `depth` and `mask` are SVG. [Export for image
models](../../howto/export_for_image_models.md) explains each of them.

## What a renderer is handed back: `resources=`

A Core does not contain the fonts and the pictures of the document. It only names each file by its
digest, a code calculated from the bytes of the file. The files themselves are in the `resources`
of the result: `result.resources` for a panel, or `book.resources` for a whole book. This is a
dictionary with the bytes of each file, by digest.

When you draw the Core, give these files back with `resources=`. This matters for two things:

- **Fonts.** If the document uses its own font and you do not pass `resources=`, you get a
  `RenderError`. Scenet does not use another font in its place, because the balloons were measured
  for this one and the text would not fit.
- **Pictures.** With `embed_images=True`, the SVG contains the pictures. Without it, the SVG only
  contains the path that the document gives for each picture, so the picture must be in the right
  place next to the SVG. `render_pdf` always puts the pictures in the PDF.

The next document uses a font and a picture from the gallery. Save it as `street.panel.yaml`. Next
to it, save
[`fonts/ComicNeue-Regular.ttf`](https://github.com/creatoan/scenet/tree/main/examples/gallery/fonts)
and [`art/street.png`](https://github.com/creatoan/scenet/tree/main/examples/gallery/art), each in
its folder:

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

- **`scenet.compile` accepts every kind of document**, as text or as a file, and returns a `Book`
  with its panels and pages. `compile_panel` is for a document with a single panel. `compile_ir`
  is for a panel that you build in Python.
- **Seven functions draw a result, and they need only the Core and its files.** `render`,
  `render_debug`, `render_strip`, `render_page` and `render_pages` return SVG text.
  `render_conditioning` returns a `Conditioning`, whose parts are text. `render_pdf` returns
  bytes. You write the files yourself.
- **Give the renderer the files that the compiler read**, with `resources=`. With
  `embed_images=True`, the pictures are inside the SVG.

## Where to go next

- [Read what it decided](read_what_it_decided.md) explains what is in a Panel Core and what you
  can do with it.
- [The Python reference](../../reference/api/index.md) has a page for each function in this
  chapter. It lists the arguments, the errors, and the release in which the function appeared.
- [The author's tour](../first_panel.md) teaches the language of the documents.
