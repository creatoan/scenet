# Work out why a panel looks wrong

Sometimes a panel compiles but does not look as you expected. Looking at the SVG will not tell you
why. Try these three things, in this order.

## 1. Read the notes

When Scenet does something you did not ask for, it tells you in a note:

```python
import scenet

result = scenet.compile_panel("""
panel: {size: [600, 400]}
camera: {shot: close_up}
cast:
  alice: {reference: alice}
  bob:   {reference: bob}
staging: [alice left_of bob]
""")

for note in result.notes:
    print(note.rule, "--", note.message)

(note,) = result.notes
assert note.rule == "camera-retreated"
assert note.level == "note"
assert note.message.startswith("camera retreated")
```

{attr}`result.notes <scenet.pipeline.CompileResult.notes>` holds the notes. Each has a sentence,
`message`, and a name for the kind of note, `rule`. We may reword the sentence in a later version,
but the name stays. If your program looks for a note, look for its name.

[The diagnostics reference](../reference/diagnostics.md#notes-from-the-compiler) has an entry for
each. It says why the note appears and what to do about it, and shows a panel that causes it beside
the same panel corrected.

| Name | What happened |
|---|---|
| [`camera-retreated`](../reference/diagnostics.md#camera-retreated) | The camera stepped back so the cast would fit in the frame |
| [`curved-tail`](../reference/diagnostics.md#curved-tail) | A balloon's tail bends around a face |
| [`cropped-mouth`](../reference/diagnostics.md#cropped-mouth) | A speaking figure's mouth is cropped out of the panel by the picture's fit |
| [`cropped-marks`](../reference/diagnostics.md#cropped-marks) | A character's marks run off the panel at this framing |
| [`cropped-feet`](../reference/diagnostics.md#cropped-feet) | A long or full shot cuts a figure at the feet |
| [`inset-covers-face`](../reference/diagnostics.md#inset-covers-face) | An inset is drawn over a face |
| [`slant-cuts-face`](../reference/diagnostics.md#slant-cuts-face) | A slanted gutter cuts across a face |
| [`crowded-lettering`](../reference/diagnostics.md#crowded-lettering) | The lettering did not fit as it is normally set, so it is set more closely |
| [`italic-stand-in`](../reference/diagnostics.md#italic-stand-in) | No italic face is named, so the regular face stands in for it |
| [`bold-italic-stand-in`](../reference/diagnostics.md#bold-italic-stand-in) | No bold italic face is named, so another face stands in for it |

On the command line, `scenet build` prints the notes to stderr as `FILE: note: NAME: message`, with
those [`scenet check`](../reference/cli.md#notes) gives. You can hide them with `--quiet`, but
normally you should not. The playground lists them under the picture, after those of `scenet check`.
Its gallery has an example for each, under *What Scenet tells you*.

## 2. Look at the debug overlay

```bash
scenet build examples/gallery/01-two-characters.panel.yaml --debug
```

This also writes `01-two-characters.debug.svg`, which draws the shapes Scenet used to work out the
layout:

| Overlay | What it shows |
|---|---|
| Silhouette hulls | The convex outline used for the balloon occlusion cost |
| Face exclusion discs | The regions no balloon may overlap, at all |
| Named anchors | `mouth`, `eyes`, and anything else the puppet declares |
| Gaze vectors | Where each character is looking, and how far that reaches |
| Tail routes | Including the control point, when a tail had to bend |
| Figures a picture draws | Each figure's face disc, mouth and body, from its [artwork contract](../reference/asset_contract.md#artwork-contracts), labelled with the part it plays or `(not cast)` |
| Keep-out regions | Dashed: what the picture's contract asks lettering to stay off, at a cost |

If you wonder why a balloon is where it is, look at the circles around the faces and at the lines
that show where people look. They are usually the answer.

If the panel uses a picture of yours, the overlay shows only the rectangle it was placed in. To
check an artwork contract, lay the overlay over the panel's SVG: every face circle should surround a
face, and every mouth should be on a mouth. You can try it with
`examples/gallery/35-figures.scene.yaml`, where the contract and the picture were made from the same
numbers.

From Python, use {func}`render_debug <scenet.emit.debug_svg.render_debug>`:

```python
import scenet
from scenet import render_debug

result = scenet.compile_panel("cast: {a: {reference: alice}}")
overlay = render_debug(result.core)
assert overlay.lstrip().startswith("<?xml")
```

## 3. Read the Panel Core

```bash
scenet build examples/gallery/01-two-characters.panel.yaml --core
```

This also writes `01-two-characters.core.json`, called the Panel Core. It is a text file with
everything Scenet decided: every position and every size.

It is most useful when the layout changes and you do not know why. Compare the Panel Core from
before with the one from after, and you see exactly what moved. Comparing two SVGs does not work as
well: a small change in how the file is written can make many lines differ without meaning anything.

```python
import scenet

result = scenet.compile_panel("""
cast:
  alice: {reference: alice, at: left_third}
script:
  - say: {by: alice, text: "Why am I here?"}
""")

alice = result.core.actor("alice")
balloon = result.core.balloons[0]

# Where the figure landed, and at what scale.
assert alice.transform.scale > 0

# Where the balloon landed, and where its tail attaches.
assert balloon.box.width > 0
assert balloon.tail.start != balloon.tail.end

# Whether the tail had to bend.
assert balloon.tail.is_curved in (True, False)
```

## Common causes

**"The balloon is nowhere near the speaker."** Look at the face circles in the overlay. A balloon
may never cover a face, and probably every place near the mouth would have covered one. Scenet then
puts the balloon in a corner of the panel. Comics often do this, and it looks natural on the page.

**"My `at:` anchor was ignored."** `at:` is a wish. Scenet follows it only as far as the characters
do not overlap and stay in the order you gave, and does not tell you when it has to move somebody.
If two characters both ask for `center`, they end up on either side of it.

**"My `prefer:` zone was ignored."** `prefer` is the weakest wish of all. Scenet follows it only
after it has kept the balloon off the characters, out of the way of their looks, and in reading
order.

**"The figures are smaller than I asked for."** The camera stepped back so that everybody fits. A
note in `result.notes` says so.

**"A figure is half off the edge."** Scenet tries to keep everybody inside the panel, but does not
insist. Comics often crop a character at the edge, and this is better than refusing to compile a
crowded panel. Make the panel wider, or choose a wider shot.

**"Reading order looks wrong."** The balloons are read in the order you wrote the lines in the
script, so first check that order. Scenet never puts a balloon above and to the left of one that
comes before it. In a panel with `direction: rtl`, it never puts one above and to the right, and the
overlay says "read right to left".

## When it will not compile at all

There are two kinds of error, and each tells you where to look.

`SourceError` means there is a mistake in the document. Correct the file:

```python
import scenet
from scenet import SolverError, SourceError

# SourceError: the document is wrong. Fix the panel source.
try:
    scenet.compile_panel("staging: [alice left_of bob]")
except SourceError as exc:
    assert "unknown actor" in str(exc)
```

`SolverError` means the document is correct, but Scenet cannot find a layout for it. Either the
order you ask for contradicts itself, or there is far too much dialogue for the size of the panel.
Make the panel larger, shorten the text, or divide it between two panels.
