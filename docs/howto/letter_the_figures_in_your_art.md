# Letter the people in your own art

Use this guide when the people are already in your picture: an artist's pencils, a painted scene, a
still from a film. Scenet adds the balloons around them by its usual rules: in reading order, never
over a face, with their tails pointing at the mouth.

Scenet never looks at the picture. You tell it once where each face and mouth is, in a small file
beside the picture. If you want Scenet's own characters in front of your picture instead, see
[Letter over your own art](letter_over_your_own_art.md).

## Keep the picture and its contract together

```text
comic/
├── chapter-one.scene.yaml
└── art/
    ├── p01-street.png
    └── p01-street.art.yaml
```

The small file is called an artwork contract. Give it the name of the picture, with `.art.yaml` in
place of the extension: the contract of `p01-street.png` is `p01-street.art.yaml`. Scenet finds it
by that name, so you do not name it in the panel. When you move the picture, move the contract with
it.

## Measure the picture

Open the picture in an image editor that shows coordinates in pixels. `x` is the distance from the
left edge, and `y` the distance from the top. Write down where things are:

```{code-block} yaml
:caption: comic/art/p01-street.art.yaml

# art/p01-street.art.yaml
size: [3000, 2000]                     # the picture's size, exactly
figures:
  ana:
    face: {center: [1240, 610], radius: 150}
    mouth: [1270, 700]
    body: [[1050, 520], [1450, 520], [1500, 2000], [1000, 2000]]
  ben:
    face: {center: [2210, 580], radius: 140}
    mouth: [2180, 670]
keep_out:
  - [[400, 1200], [900, 1200], [900, 1700], [400, 1700]]   # the shop sign
```

- **`face`** is a circle that no balloon, caption or sound effect may cover. Make it generous: the
  whole head and a little space around it. A balloon's tail stops at its edge.
- **`mouth`** is the point the tail aims at. It can be any place the sound comes from, such as a
  radio or a hand over a mouth. If you leave it out, the tail aims at the centre of the face.
- **`body`** is optional. It is the outline of the person, which Scenet tries not to cover with
  balloons. Covering part of the speaker's own body counts half as much, so a balloon may rest on
  its speaker's shoulder.
- **`keep_out`** is optional. It marks what the reader must see, such as a sign, a hand or a clue.
  Scenet tries to keep balloons off these areas, but in a crowded panel it may cover one.

Describe everybody in the picture, including people who do not speak. Scenet keeps the balloons off
their faces too.

`size` must be the exact size of the picture. If you export the picture again at another size,
Scenet refuses the old contract. Either measure again, or multiply every coordinate by the same
factor and change `size` to match.

Your editor can complete and check this file as you type, with [its schema](editor_support.md). The
full format is in the [asset contract](../reference/asset_contract.md#artwork-contracts).

## Cast them

```{code-block} yaml
:caption: Part of a panel in comic/chapter-one.scene.yaml

setting: {image: art/p01-street.png}
cast:
  ana: {figure: ana}
  ben: {figure: ben}
script:
  - say: {by: ana, text: "Where are we?"}
  - say: {by: ben, text: "Somewhere they won't look."}
```

Write `figure:` where you would write `reference:` for one of Scenet's own characters. You choose
the name on the left. The name after `figure:` is the one in the contract.

Do not write `pose`, `at`, `facing`, `camera` or `staging`. The artist has already posed and framed
everybody, so they have no use here, and `scenet check` reports them. See [what does not
apply](../reference/language/cast.md#castidfigure).

In a scene or a comic script, you can cast everybody in the chapter once, in the defaults or the
front matter. Each panel then keeps only the people its own picture contains. If somebody speaks in
a panel whose picture does not contain them, `scenet check` reports it and lists who is there.

## Check it against the picture

```bash
scenet check examples/gallery/35-figures.scene.yaml
scenet build examples/gallery/35-figures.scene.yaml -o out/ --debug --embed-images
```

`scenet check` reads the contract without working out the layout. It reports two kinds of mistake:

- `artwork-contract`: the contract cannot be read. The finding is at the wrong line of the contract.
- `unknown-figure`: the panel names somebody the contract does not have. The finding is at the line
  that names them.

To check your measurements, use the overlay that `--debug` writes,
`out/35-figures.platform.debug.svg`. It draws every face, mouth, body and keep-out area of the
contract, in the panel's units. Lay it over the panel's SVG, for example in a web page with one
image on top of the other at half opacity. Every circle should surround a face, and every mouth
should be on a mouth.

In the gallery's `35-figures` example they always match, because the script
`scripts/make_gallery_figures.py` paints the picture and writes the contract from the same numbers.

## Fit and crop

Scenet applies the panel's `fit` to the contract as well as to the picture. So with `cover` and with
`contain`, the protected circle is exactly where the face is drawn.

`cover` crops what does not fit in the panel. If a face is partly cropped, Scenet protects the part
you can see. If a mouth is cropped away, the tail ends at the frame, pointing towards the mouth, and
`scenet build` tells you. To show the whole picture, use `fit: contain`.

## In the playground

**Image…** adds the contract too. Select `p01-street.png` and `p01-street.art.yaml` together, and
both go into the document's `art/` folder, where the panel finds them. The playground keeps them
only while the tab is open.

## Over MCP

A program that calls Scenet's [MCP server](../reference/mcp.md) sends the contract in `files`,
beside the picture, each under the path the document would use: `{"art/p01-street.png": "<base64>",
"art/p01-street.art.yaml": "<base64>"}`. If there is a mistake in the contract, the finding is at
the line of the document that names the picture, and its message gives the line of the contract.

## From Python

When you compile from text, use `base` to give the picture and its contract, or the folder they are
in:

```python
import scenet

png = bytes.fromhex(  # a real PNG, three pixels by two
    "89504e470d0a1a0a0000000d4948445200000003000000020800000000b81f39c6"
    "0000001049444154789c636868686068686800000c0803011cb51d7b"
    "0000000049454e44ae426082"
)
contract = b"size: [3, 2]\nfigures:\n  ana: {face: {center: [1, 1], radius: 0.5}}\n"
result = scenet.compile_panel(
    "cast: {ana: {figure: ana}}\nsetting: {image: art/a.png}\n"
    "script: [{say: {by: ana, text: Hello.}}]\n",
    base={"art/a.png": png, "art/a.art.yaml": contract},
)
(ana,) = result.core.figures
assert ana.actor == "ana"
assert result.core.camera is None  # nobody to frame: the artist did
assert result.core.balloons[0].speaker == "ana"
```
