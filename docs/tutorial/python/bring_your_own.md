# Bring your own

Scenet comes with two characters and its own fonts. In this chapter, you add a character, a font
and a picture of your own. You also learn to compile a document without letting it read any file
from the disk.

## What you will build

You will write four kinds of script. The first uses a set of characters with a third one, Pip. The
second draws the text of a panel in your own font. The third gives a document its files from
memory, instead of a folder. The last puts a picture behind the characters, and saves it inside
the SVG.

The examples use three files from the gallery. Save each one next to your scripts, in a folder
with the name shown:

-
  [`puppets/pip.puppet.yaml`](https://github.com/creatoan/scenet/tree/main/examples/gallery/puppets)
-
  [`fonts/ComicNeue-Bold.ttf`](https://github.com/creatoan/scenet/tree/main/examples/gallery/fonts)
- [`art/street.png`](https://github.com/creatoan/scenet/tree/main/examples/gallery/art)

## A puppet library

A **puppet** is a character that Scenet can draw. When a document says `reference: alice`, Scenet
looks for the puppet named `alice` in a
[`PuppetLibrary`](../../reference/api/public/PuppetLibrary.md). You can make your own library:

- [`default_library`](../../reference/api/public/default_library.md) returns the library with the
  two puppets that come with Scenet.
- [`load_puppet`](../../reference/api/public/load_puppet.md) reads a puppet file. It returns a
  [`PuppetSpec`](../../reference/api/public/PuppetSpec.md), which describes the character with its
  poses and expressions.
- `PuppetLibrary` makes a library from the puppets you choose, under the names you choose.

Give your library to the compiler with `library=`:

```python
from pathlib import Path

import scenet
from scenet import PuppetLibrary, default_library, load_puppet

pip = load_puppet(Path("puppets/pip.puppet.yaml"))
print(pip.name, list(pip.poses), list(pip.expressions))

shipped = default_library()
library = PuppetLibrary({"alice": shipped.get("alice"), "pip": pip})
print(library.names())

result = scenet.compile_panel(
    "cast:\n"
    "  alice: {reference: alice, at: left_third}\n"
    "  pip: {reference: pip, at: right_third, facing: left, pose: waving}\n"
    "staging: [alice left_of pip, alice ground_shared_with pip]\n",
    library=library,
)
print([(actor.id, actor.reference, actor.pose) for actor in result.core.actors])
```

```text
pip ['standing_neutral', 'waving', 'arms_up', 'arms_crossed', 'pointing', 'hands_on_hips', 'walking', 'running', 'sitting', 'shrugging', 'thinking'] ['neutral', 'happy', 'surprise', 'scared', 'sad', 'angry', 'bored', 'coy', 'laughing', 'shouting']
('alice', 'pip')
[('alice', 'alice', 'standing_neutral'), ('pip', 'pip', 'waving')]
```

To load all the puppet files of a folder, use `PuppetLibrary.from_directory(Path("puppets"))`.
`default_library()` reads its files again each time you call it, so call it once and keep the
result. [Add your own character](../../howto/add_your_own_character.md) explains how to write a
puppet file.

There is also a way without a library. The document can give the path of the puppet file, starting
from its own folder: `reference: puppets/pip.puppet.yaml`. Save this as `docks.panel.yaml`:

```{scenet-example}
:beside: examples/gallery
:file: docks.panel.yaml

panel: {size: [900, 600]}
camera: {shot: full_shot}
cast:
  alice: {reference: alice, at: left_third}
  pip: {reference: puppets/pip.puppet.yaml, at: right_third, facing: left}
staging:
  - alice left_of pip
  - alice ground_shared_with pip
script:
  - say: {by: pip, text: "Is that our boat?"}
```

```python
from pathlib import Path

import scenet

core = scenet.compile_panel(Path("docks.panel.yaml")).core
print([actor.reference for actor in core.actors])
print(core.balloons[0].speaker, core.balloons[0].lines)
```

```text
['alice', 'puppets/pip.puppet.yaml']
pip ('Is that our', 'boat?')
```

## A font of your own: `font=`

A balloon is as large as its text needs, so Scenet has to measure the text in the font that it
will draw. For this reason, it never uses a font installed on the system: another computer might
have a different one. You always give it the font file.

[`Font`](../../reference/api/public/Font.md) reads a font from the bytes of its file. Pass it to
the compiler with `font=`, and it is used for the panel, even though the document does not name
it. The font is then in the `resources` of the result, and you give these to the renderer:

```python
from pathlib import Path

import scenet
from scenet import Font, render

bold = Font.from_bytes(Path("fonts/ComicNeue-Bold.ttf").read_bytes())
print(bold.family, bold.style)
text = "cast: {a: {reference: alice}}\nscript: [{say: {by: a, text: In my own face.}}]"

default = scenet.compile_panel(text).core.balloons[0]
result = scenet.compile_panel(text, font=bold)
print(default.box.width, "->", result.core.balloons[0].box.width)

svg = render(result.core, resources=result.resources)
print(svg.startswith("<?xml"), bold.sha256 in result.resources)
```

```text
Comic Neue Bold
198.06 -> 199.29
True True
```

A document can also name its font itself, with `lettering: {font: fonts/bold.ttf}`. You saw this
in the [first chapter](compile_and_render.md#what-a-renderer-is-handed-back-resources). In that
case too, the font is in the `resources` of the result. [Letter in your own
font](../../howto/letter_in_your_own_font.md) explains both ways, and how to add fonts for italic
and bold text.

## The files a document reads: `base=`

A document can name other files: a font, a picture or a puppet. It gives their paths starting from
its own folder. But when you compile text, there is no folder. Use `base=` to say where the files
are. It can be one of two things:

- a `Path`, which is the folder to read the files from;
- a dictionary, which gives the bytes of each file, by the path that the document uses.

With a dictionary, Scenet reads nothing from the disk. Use this when somebody else wrote the
document. A path in a document can contain `../` and lead outside its folder, but a dictionary
contains only the files that you put in it.

```python
from pathlib import Path

import scenet
from scenet import render

text = (
    "lettering: {font: fonts/bold.ttf}\n"
    "cast: {a: {reference: alice}}\n"
    "script: [{say: {by: a, text: From memory.}}]\n"
)
files = {"fonts/bold.ttf": Path("fonts/ComicNeue-Bold.ttf").read_bytes()}

result = scenet.compile_panel(text, base=files)
print(len(result.resources), "font, read from", len(files), "file handed over")
print(render(result.core, resources=result.resources).startswith("<?xml"))

from_folder = scenet.compile_panel(text.replace("bold.ttf", "ComicNeue-Bold.ttf"), base=Path("."))
print(from_folder.core.balloons[0].box == result.core.balloons[0].box)
```

```text
1 font, read from 1 file handed over
True
True
```

If a document names a file that does not exist, the mistake is in the document. So you get a
`PanelSyntaxError`, which says where the document names the file, and not a `FileNotFoundError`.
[The Guarantees page](../../reference/api/guarantees.md) says exactly what Scenet reads when it
compiles.

## A picture behind the cast

`setting: {image: ...}` puts a PNG or JPEG picture behind the characters. The compiler uses only
the size of the picture, and does not look at what it shows. As with fonts, the Core names the
picture by its digest, and its bytes are in the `resources` of the result:

```python
from pathlib import Path

import scenet
from scenet import render

text = (
    "panel: {size: [900, 500]}\n"
    "setting: {image: art/street.png, fit: cover, time: dusk}\n"
    "cast: {a: {reference: alice}}\n"
)
result = scenet.compile_panel(text, base={"art/street.png": Path("art/street.png").read_bytes()})
print([digest[:12] for digest in result.resources])

svg = render(result.core, resources=result.resources, embed_images=True)
Path("street.svg").write_text(svg, encoding="utf-8")
print("data:image/png;base64," in svg, 'href="art/street.png"' in render(result.core))
```

```text
['321795074526']
True True
```

With `embed_images=True`, the SVG contains the picture, so you need no other file. Without it, the
SVG contains only the path `art/street.png`, and the picture must be there, next to the SVG. For a
PDF, give the `resources` of the book to `render_pdf` with `resources=`. The PDF always contains
its pictures.

If your picture already has people in it, Scenet can add balloons for them. You describe where
they are in a file called an artwork contract, as [Letter the figures in your
art](../../howto/letter_the_figures_in_your_art.md) explains.

## What you learned

- **You can add your own characters.** Make a library with `default_library`, `load_puppet` and
  `PuppetLibrary`, and pass it with `library=`. Or let the document give the path of the puppet
  file.
- **You can use your own font.** Read it as a `Font`, and pass it with `font=`. It comes back in
  `resources`, which you give to the renderer.
- **`base=` says where the files of a document are.** It is a folder, or a dictionary with the
  bytes of each file. With a dictionary, Scenet reads nothing from the disk, so use one for a
  document that you do not trust.
- **The bytes of a picture are in `resources` too.** With `embed_images=True`, the renderer puts
  them in the SVG.

## Where to go next

- [Outputs, batch and CI](outputs_batch_and_ci.md) shows how to compile many documents, how to
  test them with golden files, and how to use Scenet in CI and in your own tools.
- [Your own art and characters](../your_own_art.md) covers the same files for authors.
- [The puppet format](../../reference/asset_contract.md) gives the exact rules for a puppet file.
  The reference also has a page for [`PuppetLibrary`](../../reference/api/public/PuppetLibrary.md)
  and one for [`Font`](../../reference/api/public/Font.md).
