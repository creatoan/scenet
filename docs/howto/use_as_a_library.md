# Use Scenet as a library

You can do everything the `scenet` command does from Python, by calling the same functions. This
page shows which functions to use and what they return. To learn them step by step, with the output
of every example, follow [Learn Scenet from Python](../tutorial/python/index.md).

## The one function you probably want

`compile_panel` reads a document of one panel, and `render` draws it:

```python
import scenet
from scenet import render

result = scenet.compile_panel("""
panel: {size: [900, 600]}
cast:
  alice: {reference: alice}
script:
  - say: {by: alice, text: "Compiled from a string."}
""")

svg = render(result.core)
assert svg.lstrip().startswith("<?xml")
```

## Choosing an entry point

| You have | Call |
|---|---|
| Any document, as a string or a `Path` | {func}`scenet.compile <scenet.pipeline.compile>`, which returns a {class}`Book <scenet.pipeline.Book>` |
| A comic script, as a string | `scenet.compile(text, syntax="script")` |
| A document of one panel, and you want that panel | {func}`compile_panel <scenet.pipeline.compile_panel>` |
| A `PanelIR`, which is a panel already read and checked | {func}`compile_ir <scenet.pipeline.compile_ir>` |

**A `str` is the text of a document, and a `Path` is a file.** If you give the name of a file as a
`str`, Scenet reads the name as if it were the document, and refuses it with an error that explains
this.

{func}`scenet.compile <scenet.pipeline.compile>` chooses the syntax from the name of the file, as
the command line does: `.yaml` or `.yml`, `.json`, or `.script`. Text that has no file name is read
as YAML. If you have read the text from a file yourself, give the file's path as `path=`. Scenet
then chooses the syntax from it, and finds the files that the document names beside it.

Write `scenet.compile` in full, as you write `re.compile`. If you import `compile` alone, it hides
the function of that name in Python.

The functions named `parse_*` and `load_*` read and check a document without compiling it. They find
every mistake that an author can make, and return the `PanelIR`.

## Seven renderers

A renderer draws a compiled panel, called the Core. It decides nothing about the layout: it draws
what the compiler decided.

| Renderer | Draws | Returns |
|---|---|---|
| {func}`render <scenet.emit.svg.render>` | One panel | SVG text |
| {func}`render_debug <scenet.emit.debug_svg.render_debug>` | The shapes behind one panel's layout: outlines, face circles, anchors, looks, balloon tails | SVG text |
| {func}`render_strip <scenet.emit.strip.render_strip>` | Several panels side by side, in reading order | SVG text |
| {func}`render_page <scenet.emit.page.render_page>` | One page, with each panel in its place | SVG text |
| {func}`render_pages <scenet.emit.page.render_pages>` | Every page, side by side | SVG text |
| {func}`render_pdf <scenet.emit.pdf.render_pdf>` | Every page, for print | PDF bytes |
| {func}`render_conditioning <scenet.emit.export.render_conditioning>` | The staging, for image models: pose, boxes, depth, mask, semantics | A {class}`Conditioning <scenet.emit.export.Conditioning>` |

```python
import scenet
from scenet import render, render_debug, render_strip

panels = scenet.compile("""
panels:
  wide:  {cast: {a: {reference: alice}}, camera: {shot: full_shot}}
  close: {over: wide, camera: {shot: close_up}}
""").panels

# One SVG per panel.
each = {name: render(result.core) for name, result in panels.items()}
assert set(each) == {"wide", "close"}

# The diagnostic overlay: hulls, face zones, anchors, gaze vectors, tail routes.
overlay = render_debug(panels["wide"].core)

# All panels laid out side by side, in reading order.
strip = render_strip([(name, result.core) for name, result in panels.items()])
```

By default, `render` draws the letters as shapes. The file then needs no font, but it is larger, and
you cannot select the text. With `live_text=True`, it writes `<text>` elements, which you can
select.

### What a renderer must be handed back

If your document uses its own fonts or pictures, give them to the renderer. The Core does not
contain them. It names each one by its digest, a short code calculated from the contents of the
file. The compile returns the files it read in `result.resources`, or in `book.resources` for a
whole book. Pass that to any renderer as `resources=`:

- **Fonts.** These are the fonts that the document names, and one you gave as `font=`. If the Core
  uses a font that does not come with Scenet and you do not pass it, the renderer raises
  `RenderError`. In another font, the text would not fit the balloons that were measured for it.
- **Pictures.** An SVG normally links to a picture, by the path that the document wrote, so the
  picture must be beside the SVG. With `embed_images=True`, the renderer puts the picture inside the
  SVG, as a `data:` URL. A PDF for print always contains the pictures.

[Your own font](#your-own-font), below, shows an example with a font.

## Pages, and books

When a scene has `pages:`, Scenet arranges its panels on pages. {func}`scenet.compile
<scenet.pipeline.compile>` returns a {class}`Book <scenet.pipeline.Book>`, with every panel compiled
at the size it has on its page, and a Page Core for each page, which says where its panels are.

`book.core` is all of this in one object, a {class}`BookCore <scenet.core.BookCore>`. Give it to the
functions that draw pages. `scenet build --core` writes the same thing to `stem.book.core.json`, and
`BookCore.from_json` reads that file, so that you can draw the book again later.

```python
import scenet
from scenet import render_page, render_pages, render_pdf

book = scenet.compile("""
cast: {a: {reference: alice}, b: {reference: bob, at: right_third, facing: left}}
pages:
  - tiers:
      - panels: [{use: wide, width: 2}, close]
panels:
  wide: {camera: {shot: full_shot}}
  close: {over: wide, camera: {shot: close_up}, script: [{say: {by: a, text: "Hello."}}]}
""")
first = render_page(book.core, 0, resources=book.resources)
spread = render_pages(book.core, resources=book.resources)
pdf = render_pdf(book.core, resources=book.resources)
assert pdf.startswith(b"%PDF-")
```

In the PDF, a page unit is 0.1 mm, and the text is printed in black ink only. With `live_text=True`,
the PDF has real text and contains the fonts. With `mono=True`, it is printed in greys and not in
the colours of the tinted palette. See [Print a comic](print_a_comic.md).

If you give `scenet.compile` a `Path`, it reads any document with all its pages, and chooses the
syntax by the extension. `scenet build` calls it in this way.

## Exports for image models

```python
import json

import scenet
from scenet import render_conditioning

exports = render_conditioning(scenet.compile_panel("cast: {a: {reference: alice}}").core)
pose = json.loads(exports.pose)  # OpenPose COCO-18 keypoints
semantics = json.loads(exports.semantics)  # what the panel holds, as structure
assert exports.depth.lstrip().startswith("<")
```

Scenet makes these files from the Core alone. See [Export for image
models](export_for_image_models.md).

## Handling errors

Every error that the compiler raises about a document is a `ScenetError`:

```python
import scenet
from scenet import ScenetError

try:
    scenet.compile_panel("cast: {ghost: {reference: nobody}}")
except ScenetError as exc:
    message = str(exc.args[0])

assert "nobody" in message
```

You usually want to know whether the document is wrong. `SourceError` means that it is, and that its
author must correct it. `SolverError` means that the document is correct, but Scenet found no layout
for it. Both are kinds of `ScenetError`, so you can also catch them together:

```python
import scenet
from scenet import ScenetError, SolverError, SourceError

# A malformed document: the person who wrote the panel needs to fix it.
try:
    scenet.compile_panel("panel: {size: [0, 100]}")
except SourceError as exc:
    assert "must be positive" in str(exc)

# Both branches are catchable as one thing when you do not care which.
assert issubclass(SourceError, ScenetError)
assert issubclass(SolverError, ScenetError)
```

Each error is also one of Python's own: `SourceError` is a `ValueError`, `UnknownPuppetError` is a
`KeyError`, and `MissingFileError` is a `FileNotFoundError`. So a program that already catches those
goes on working. These errors are not about the text of the document:

| You have | Call |
|---|---|
| Any document, as a string or a `Path` | {func}`scenet.compile <scenet.pipeline.compile>`, which returns a {class}`Book <scenet.pipeline.Book>` |
| A comic script, as a string | `scenet.compile(text, syntax="script")` |
| A document of one panel, and you want that panel | {func}`compile_panel <scenet.pipeline.compile_panel>` |
| An already-validated `PanelIR` | {func}`compile_ir <scenet.pipeline.compile_ir>` |

If you create a model yourself, such as `PanelIR(...)`, a wrong value raises the `ValidationError`
of pydantic, the library that the models are made with. In the reference, the entry of each function
lists what it raises.

See {mod}`scenet.errors` for all the errors and how they are related.

## Reading the layout instead of drawing it

`result.core` tells you where everything is. All the positions and sizes are numbers, and everything
keeps the name you gave it:

```python
import scenet
from scenet import PanelCore

result = scenet.compile_panel("""
cast:
  alice: {reference: alice, at: left_third}
  bob:   {reference: bob,   at: right_third}
staging: [alice left_of bob]
script:
  - say: {by: alice, text: "Look over there."}
""")

alice = result.core.actor("alice")

# Named attachment points, in panel coordinates.
mouth_x, mouth_y = alice.anchors["mouth"]

# The region no balloon may cover.
face = alice.face_exclusion

# Painter's order: higher values are drawn in front.
assert alice.depth >= 0

# And it serialises to something you can diff, edit, and read back.
document = result.core.to_json()
restored = PanelCore.from_json(document)
assert restored == result.core
```

You can write a Core to a file, change it by hand or with another program, read it back, and draw
it. You do not need the original document for that.

## Supplying your own characters

You can give `compile_panel` a library of puppets, the files that describe the characters:

```python
import scenet
from scenet import PuppetLibrary, default_library

library = default_library()
assert library.names() == ("alice", "bob")

# A library built by hand takes the same shape.
just_alice = PuppetLibrary({"alice": library.get("alice")})

result = scenet.compile_panel("cast: {a: {reference: alice}}", library=just_alice)
assert result.core.actors[0].reference == "alice"
```

A document can also name a puppet file itself, with `reference: puppets/pip.puppet.yaml`. Then you
do not need a library. Scenet reads the file beside the document, or from the files you give as
`base=` when the document is text. [Add your own character](add_your_own_character.md) explains both
ways, and what to write in the file.

## Your own font

A document names its font as a file beside it: `lettering: {font: fonts/neue.ttf}`. From Python, you
can give the contents of the files that a document names, in `base=`. Scenet then reads nothing from
the disk:

```python
from pathlib import Path

import scenet
from scenet import render

neue = Path("examples/gallery/fonts/ComicNeue-Regular.ttf").read_bytes()
result = scenet.compile_panel(
    "lettering: {font: fonts/neue.ttf}\n"
    "cast: {a: {reference: alice}}\n"
    "script: [{say: {by: a, text: In my own face.}}]",
    base={"fonts/neue.ttf": neue},
)
svg = render(result.core, resources=result.resources)
```

You can also choose a font that the document does not name. Read it as a {class}`Font
<scenet.lettering.Font>`, and give it to the compile as `font=`. Every panel then uses it. You find
it in `resources` too, like a font that the document names:

```python
from pathlib import Path

import scenet
from scenet import Font, render

font = Font.from_bytes(Path("examples/gallery/fonts/ComicNeue-Regular.ttf").read_bytes())
result = scenet.compile_panel("cast: {a: {reference: alice}}", font=font)
svg = render(result.core, resources=result.resources)
```

You must always give a font file. Scenet never uses the fonts installed on the computer, because
they differ from one computer to another, and the text must be measured and drawn with the same font
everywhere. See [Letter in your own font](letter_in_your_own_font.md).

## Building a panel in Python

You can describe a panel with Python objects and not write a document at all. Each object checks its
values when you create it. Compile the result with {func}`compile_ir <scenet.pipeline.compile_ir>`:

```python
from scenet import (
    AnchorX,
    CameraSpec,
    CastMember,
    Facing,
    PanelIR,
    Predicate,
    Relation,
    SayEvent,
    ShotType,
    compile_ir,
)

panel = PanelIR(
    camera=CameraSpec(shot=ShotType.MEDIUM_SHOT),
    cast={
        "alice": CastMember(reference="alice", at=AnchorX.LEFT_THIRD),
        "bob": CastMember(reference="bob", at=AnchorX.RIGHT_THIRD, facing=Facing.LEFT),
    },
    staging=(Relation(subject="alice", predicate=Predicate.LEFT_OF, object="bob"),),
    script=(SayEvent(by="alice", text="Built, not written."),),
)
result = compile_ir(panel)
assert result.core.balloons[0].speaker == "alice"
```

A wrong value raises pydantic's `ValidationError`. In a document, the same mistake raises a
`PanelSyntaxError`, which also says where it is.

## The Core object model

A Panel Core is an object that contains other objects, and you cannot change them once they are
created. These are the parts you will use most:

| Renderer | Draws | Returns |
|---|---|---|
| {func}`render <scenet.emit.svg.render>` | One panel | SVG text |
| {func}`render_debug <scenet.emit.debug_svg.render_debug>` | One panel's geometry: hulls, face zones, anchors, gaze, tail routes | SVG text |
| {func}`render_strip <scenet.emit.strip.render_strip>` | Several panels side by side, in reading order | SVG text |
| {func}`render_page <scenet.emit.page.render_page>` | One page, each panel at its frame | SVG text |
| {func}`render_pages <scenet.emit.page.render_pages>` | Every page, side by side | SVG text |
| {func}`render_pdf <scenet.emit.pdf.render_pdf>` | Every page, for print | PDF bytes |
| {func}`render_conditioning <scenet.emit.export.render_conditioning>` | The staging, for image models: pose, boxes, depth, mask, semantics | A {class}`Conditioning <scenet.emit.export.Conditioning>` |

[The Panel Core types](../reference/api/public/core-types.md) lists every type, and [the format's
reference](../reference/panel_core.md) every field. To use a type in an annotation, import it from
`scenet.core`.

To change a layout, write the Core with `to_json`, change the text, and read it back. The renderers
then draw what you wrote.

## Threads, caches, and the files a compile reads

- **Threads.** You can compile in several threads at the same time. They share only caches of
  limited size, for the fonts and the artwork contracts already read. Call {func}`default_library
  <scenet.assets.contract.default_library>` once and pass the library to each compile, because each
  call reads the puppets from the disk again.
- **Files.** A compile reads only the files that the document names, from `base` or from the folder
  of `source`. It never reads outside one folder, the root. The root is `root=` if you give it.
  Otherwise it is the nearest folder above the document that contains a `scenet.toml`, and if there
  is none, the document's own folder. If you do not trust the documents, give their files in `base`
  as a mapping, or give as `root=` a folder that contains only their files.
- **Dependencies.** To know which files a compile read, use `scenet.compile(path,
  dependencies=set())` with a set of your own. Scenet adds every file to it. `scenet build --watch`
  uses this to know which files to watch.

[Guarantees](../reference/api/guarantees.md) has the details, and how long a compile takes.

## What is public

You can rely on the names in `scenet.__all__`. [The reference](../reference/api/index.md) has an
entry for each, with the release in which it first appeared. All other names are internal, and may
change in any minor release:

```python
import scenet

assert "compile" in scenet.__all__
assert "render" in scenet.__all__

# Reachable, but not promised. Import from these at your own risk.
import scenet.solve.balloons  # noqa: F401
```

If you need something that is not in the list, please [open an
issue](https://github.com/creatoan/scenet/issues). We may have forgotten to make it public.

## Determinism, and what it buys you

The same document always gives the same result, byte for byte.
[Determinism](../reference/language/index.md#determinism) gives the exact conditions.

```python
import scenet
from scenet import render

source = "cast: {a: {reference: alice}}"
assert render(scenet.compile_panel(source).core) == render(scenet.compile_panel(source).core)
```

So you can keep only the document in version control and make the picture again whenever you need
it. You can also test your comic: keep a copy of a correct picture, and compare each new one with
it.
