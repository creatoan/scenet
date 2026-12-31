# Letter over your own art

You may already have a picture for a panel: a painted background, an artist's pencils, or an image
from another program. Name it in the panel's setting. Scenet then uses it instead of the simple
backdrop it would draw, puts its characters in front, and adds the balloons by its usual rules: in
reading order, never over a face, with their tails pointing at the mouth.

## Keep the picture beside the document

```text
comic/
├── chapter-one.scene.yaml
└── art/
    └── p01-street.png
```

The picture must be a PNG or a JPEG. As for a [font](letter_in_your_own_font.md), Scenet reads the
path from the folder the document is in, so it finds `art/p01-street.png` wherever you run `scenet`
from. It refuses an absolute path, and a path with a backslash.

## Name it

```{code-block} yaml
:caption: Part of a panel in comic/chapter-one.scene.yaml

setting:
  image: art/p01-street.png
  fit: cover        # or contain
  weather: rain     # optional: drawn over the picture
```

`fit` says how the picture fills the panel:

- `cover` fills the whole panel. Whatever is too wide or too tall is cropped, equally on both sides.
- `contain` shows the whole picture, with the panel visible around it.

Both centre the picture, and neither stretches it.

Use `image` instead of `place` or `masses`, never with them. If the panel inherits a place from the
scene's defaults, write `place: null` beside `image` to remove it.

Scenet uses only the size of the picture. It does not know that there is a doorway in it, for
example, and may put a balloon over it. It keeps balloons off its own characters only. If there are
people in your picture, see [Letter the people in your own art](letter_the_figures_in_your_art.md).
There you write a file that says where each face and mouth is, and which areas the balloons should
avoid.

## Build it

```bash
scenet check examples/gallery/34-supplied-art.scene.yaml
scenet build examples/gallery/34-supplied-art.scene.yaml
```

By default, the SVG does not contain the picture. It links to it by the path you wrote. This works
when the SVG is beside the document, which is where `scenet build` writes it. If you write the SVG
somewhere else, Scenet copies the picture too and tells you: with `-o out/`, the picture goes to
`out/art/…` and the SVG to `out/…svg`.

A linked picture does not show when the SVG is in the `<img>` of a web page, or when a program turns
the SVG into a PNG. An SVG shown as an image cannot load other files. For these uses, add
`--embed-images`, which puts the picture inside the SVG:

```bash
scenet build examples/gallery/34-supplied-art.scene.yaml -o out/ --embed-images
```

`scenet check` reports `image-file`, on the line that names the picture, when the picture:

- is missing;
- has an absolute path;
- is not a PNG or a JPEG;
- is turned by its EXIF orientation, a tag that cameras write to say which way up a photo is. Some
  programs obey the tag and others ignore it, so Scenet refuses it. Open the picture in an image
  editor, turn it, and save it again.

## In the playground

**Image…**, above the editor, adds `.png` and `.jpg` files to the document's `art/` folder. Name
them as above: `setting: {image: art/Name.png}`. The playground keeps them only while the tab is
open: they are lost when you reload the page, and a share link does not contain them. The preview
and the downloads have the picture inside them, so an SVG or a PNG you download needs no other file.

## Say what it shows

A screen reader reads each panel as one image: first its description, then its text (see [Make a
panel a screen reader can read](make_accessible_output.md)). Scenet cannot see your picture. The
description it generates does not say what the picture shows, neither the place nor the time of day.
It mentions only the weather that Scenet drew on top. So write the description yourself:

```{code-block} yaml
:caption: Part of a panel in comic/chapter-one.scene.yaml

description: A brick street at dusk, every window lit. Alice points up at them; Bob shrugs.
```

## From Python

When you compile from text, use `base` to give either the folder the files are in, or the files
themselves, each under the path the document writes. The compile returns the pictures in
`resources`. Give them to `render` to embed them:

```python
import scenet
from scenet import render
from scenet.images import measure

# A real, if tiny, PNG: three pixels by two, all grey.
png = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000003000000020800000000b81f39c6"
    "0000001049444154789c636868686068686800000c0803011cb51d7b"
    "0000000049454e44ae426082"
)
result = scenet.compile_panel(
    "cast: {alice: {reference: alice}}\nsetting: {image: art/a.png}\n",
    base={"art/a.png": png},
)
assert measure(png) == ("image/png", 3, 2)
embedded = render(result.core, resources=result.resources, embed_images=True)
assert "data:image/png;base64," in embedded
assert 'xlink:href="art/a.png"' in render(result.core)
```
