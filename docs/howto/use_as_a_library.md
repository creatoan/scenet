# Use Scenet as a library

The `scenet` command is a thin wrapper over the same functions you can call yourself.
This page covers the public API: what is in it, what is not, and how to reach the parts
the command line does not expose. To learn it step by step, with every example's output,
follow [Learn Scenet from Python](../tutorial/python/index.md).

## The one function you probably want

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
| An already-validated `PanelIR` | {func}`compile_ir <scenet.pipeline.compile_ir>` |

A `str` is the document's text and a `Path` its file: a file name in a `str` is compiled as
text, and refused with a note saying so. {func}`scenet.compile <scenet.pipeline.compile>`
chooses the syntax by the file's name -- `.yaml` or `.yml`, `.json`, `.script` -- which is
what the CLI does; for text read from a file, pass `path=` and it chooses by that, and finds
the files the document names beside it. Text with no path is YAML. Call it qualified,
`scenet.compile`, as you would `re.compile`: imported bare, it hides Python's own. Each `parse_*` and `load_*` function stops at the IR,
without compiling: everything an author can get wrong is found there.

## Seven renderers

Every renderer reads a Core and makes no layout decision of its own: what it draws is what
the compiler decided.

| Renderer | Draws | Returns |
|---|---|---|
| {func}`render <scenet.emit.svg.render>` | One panel | SVG text |
| {func}`render_debug <scenet.emit.debug_svg.render_debug>` | One panel's geometry: hulls, face zones, anchors, gaze, tail routes | SVG text |
| {func}`render_strip <scenet.emit.strip.render_strip>` | Several panels side by side, in reading order | SVG text |
| {func}`render_page <scenet.emit.page.render_page>` | One page, each panel at its frame | SVG text |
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

`render` takes `live_text=True` if you want selectable `<text>` elements instead of
glyph outlines. The default emits outlines, which makes the file self-contained — no
font to embed and none to be missing — at the cost of a larger file and text you cannot
select.

### What a renderer must be handed back

A Core names its fonts and pictures by the digest of their bytes, and holds neither. What
the compile read, it returns in `result.resources`, or `book.resources` for a whole book --
each file's bytes, by digest -- and every renderer takes that one mapping back as
`resources=`:

- **Fonts** — every font a document declared, and one given as `font=`. A Core lettered in a
  font that is not one Scenet ships, drawn without it, raises `RenderError`: drawing the
  lettering in another face would draw text that does not fit the balloons measured for it.
- **Pictures** — a supplied picture's bytes. Pass `embed_images=True` to an SVG renderer to
  write each into the SVG as a `data:` URL; left out, the SVG links the picture by the path
  the document wrote, which a viewer must then find beside it. The print PDF always carries
  them.

Both are shown in [your own font](#your-own-font) below.

## Pages, and books

A scene with `pages:` lays its panels out on pages. {func}`scenet.compile
<scenet.pipeline.compile>` returns a {class}`Book <scenet.pipeline.Book>`: every
panel, compiled at its frame's shape, and a Page Core per page. The page renderers take the
whole of it as one document, `book.core`, a {class}`BookCore <scenet.core.BookCore>`: the same
document `scenet build --core` writes as `stem.book.core.json`, which
`BookCore.from_json` reads back to draw again.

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

A page unit prints as 0.1 mm, and lettering is on the black plate. `live_text=True` letters
the PDF in its embedded faces rather than outlines, and `mono=True` prints the greys rather
than the tinted palette's CMYK twins. See [Print a comic](print_a_comic.md).

Handed a `Path`, `scenet.compile` reads any document and its pages, choosing the frontend by
extension — what `scenet build` calls.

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

Each is drawn from the Core alone. See [Export for image models](export_for_image_models.md).

## Handling errors

Everything the compiler can object to inherits `ScenetError`:

```python
import scenet
from scenet import ScenetError

try:
    scenet.compile_panel("cast: {ghost: {reference: nobody}}")
except ScenetError as exc:
    message = str(exc.args[0])

assert "nobody" in message
```

The middle tier of the hierarchy answers the question you usually have, which is whose
fault it is:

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

Every concrete error also keeps the built-in base you would have reached for before this
hierarchy existed — `SourceError` is a `ValueError`, `UnknownPuppetError` is a `KeyError`,
`MissingFileError` is a `FileNotFoundError` — so existing handlers keep working. Beyond the
document's own faults:

| Error | Raised when | Also a |
|---|---|---|
| `FileReadError`, `MissingFileError` | A file a call names cannot be read, or is not there | `OSError`, `FileNotFoundError` |
| `MalformedAssetError` | A puppet or font file is there and is not one | `ValueError` |
| `RenderError` | A renderer is not handed a font, a picture's bytes, or a panel a page places | `ValueError` |
| `UnknownActorError` | `PanelCore.actor` or `.speaker` is asked for an id the panel lacks | `KeyError` |
| `CoreSyntaxError` | `PanelCore.from_json` or `PageCore.from_json` is given text that is not one | `ValueError` |

A model you build yourself, such as `PanelIR(...)`, raises pydantic's `ValidationError`, as
pydantic does. Every function's entry in the reference lists exactly what it raises.

See {mod}`scenet.errors` for the full tree.

## Reading the layout instead of drawing it

The interesting information is in `result.core`, not in the SVG. Panel Core is fully
resolved and entirely numeric, but every name you wrote survives:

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

That round trip is the point of the tier. A layout can leave the compiler, be adjusted by
hand or by another tool, and come back for emission without ever touching the source.

## Supplying your own characters

Both the puppet library and the font are injectable:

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

A document can also name a puppet file of its own, `reference: puppets/pip.puppet.yaml`, read
beside it — or, for text, from the files passed as `base=` — with no library to build. See
[add your own character](add_your_own_character.md) for both, and for the file format.

## Your own font

A document names its font as a file beside it, `lettering: {font: fonts/neue.ttf}`. From
Python, the files a document names can be handed over as a mapping with `base=`, so
nothing is read from disk:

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

To letter every panel in one font without a document naming it, read it as a
{class}`Font <scenet.lettering.Font>` and pass it as `font=` to the compile. Its bytes come
back in `resources`, like a declared font's:

```python
from pathlib import Path

import scenet
from scenet import Font, render

font = Font.from_bytes(Path("examples/gallery/fonts/ComicNeue-Regular.ttf").read_bytes())
result = scenet.compile_panel("cast: {a: {reference: alice}}", font=font)
svg = render(result.core, resources=result.resources)
```

A font is always a file, never a system font: what is measured has to be what is drawn,
everywhere. See [Letter in your own font](letter_in_your_own_font.md).

## Building a panel in Python

The language is the IR's models, and each validates as it is built. Build one by hand and
compile it with {func}`compile_ir <scenet.pipeline.compile_ir>`:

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

A model built by hand raises pydantic's `ValidationError` for a bad value, as pydantic
does; the frontends turn the same fault into a `PanelSyntaxError` that says where it is.

## The Core object model

A Panel Core is a tree of plain, frozen models. What you will read most:

| Read | Type | What it holds |
|---|---|---|
| `core.width`, `core.height` | `float` | The panel's size, in panel units |
| `core.actors` | `CoreActor` | Each character: transform, anchors, face, hull, pose, depth |
| `core.figures` | `CoreFigure` | Each figure a supplied picture draws |
| `core.balloons` | `CoreBalloon` | Each balloon: box, lines as broken, font size, tail |
| `core.captions` | `CoreCaption` | Each caption box |
| `core.sfx` | `CoreSfx` | Each sound effect, its glyphs placed |
| `core.backdrop` | `CoreBackdrop` | The setting, resolved: masses, atmosphere, a picture |
| `core.camera` | `CoreCamera` | The shot asked for, and what the camera made of it |

Every type is on [the Panel Core types](../reference/api/public/core-types.md) page, and
every field of a Panel Core is in [the format's reference](../reference/panel_core.md).
Import a type from `scenet.core` to annotate with it. A layout read off the Core is the
compiler's own: change it and write it back with `to_json`, and the renderers draw what you
wrote.

## Threads, caches, and the files a compile reads

- **Threads.** Compiles may run in parallel threads; they share only bounded caches, of
  parsed fonts and of checked artwork contracts.
  Call {func}`default_library <scenet.assets.contract.default_library>` once and pass the
  library on: it reads the shipped puppets on every call.
- **Files.** A compile reads only the files the document names, from `base` or the folder
  of `source`, and only inside its root: `root=`, else the nearest folder above the document's
  that holds a `scenet.toml`, else its own folder. Compiling documents you do not trust, hand
  their files over as a mapping, or pass `root=` a folder that holds nothing but theirs.
- **Dependencies.** `scenet.compile(path, dependencies=set())` fills the set with every
  file the compile read, which is how `scenet build --watch` knows what to watch.

The [Guarantees](../reference/api/guarantees.md) page has the details, and timings.

## What is public

`scenet.__all__` is the contract, and [the reference](../reference/api/index.md) has an
entry for each name in it, with the release it appeared in. Names outside it are internal
and may change in any minor release:

```python
import scenet

assert "compile" in scenet.__all__
assert "render" in scenet.__all__

# Reachable, but not promised. Import from these at your own risk.
import scenet.solve.balloons  # noqa: F401
```

If you find yourself needing something that is not exported, that is worth
[raising as an issue](https://github.com/creatoan/scenet/issues) — it usually means the
public surface has a gap.

## Determinism, and what it buys you

The same input always produces byte-identical output: see
[Determinism](../reference/language/index.md#determinism) for what that covers.

```python
import scenet
from scenet import render

source = "cast: {a: {reference: alice}}"
assert render(scenet.compile_panel(source).core) == render(scenet.compile_panel(source).core)
```

That is what makes golden-file testing possible, and it is why a Scenet panel can live in
version control as a source file rather than as a binary blob.
