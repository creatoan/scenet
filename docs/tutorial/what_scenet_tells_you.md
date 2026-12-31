# What Scenet tells you, and publishing

In every chapter, you have seen Scenet report errors and notes. This last chapter explains the
three kinds of message, when you get each of them, and how to look inside a panel to understand
it. The second half is about publishing. You will see what a screen reader says about your
picture, how to make files for an image model, how to check your comics automatically, and how to
rebuild a picture each time you save.

## What you will make

![Close-up, from a high angle. Alice, far left; Bob, left of centre, arms crossed; Carol, centre, hands on hips; Dave, right, pointing. Alice: All here? Dave: Looks like it.](../images/gallery/10-crowd-pullback.svg)

This panel asks for a close-up of four people. They do not fit side by side in a close-up, so
Scenet moves the camera back until they do, and tells you.

## Three kinds of thing Scenet tells you

| Kind | Which command reports it | Does it stop the build? | Example |
|---|---|---|---|
| An **error**: something in the file is wrong | `scenet check`, which lists them all, and `scenet build`, which stops at the first one | yes | [`ordering-cycle`](../reference/diagnostics.md#ordering-cycle) |
| A **note** from `check`: the file goes past a limit that comics publishers recommend | `scenet check` | no | [`word-limit`](../reference/diagnostics.md#word-limit) |
| A **compile note**: Scenet made a decision that you should know about | `scenet build` | no | [`camera-retreated`](../reference/diagnostics.md#camera-retreated) |

Each message has a name, which never changes. You can look it up in the [list of
messages](../reference/diagnostics.md). There you find why it happens and how to fix it, with an
example of the problem and the same example corrected.

Save the panel from the top of this chapter, and a second one in which Bob talks too much:

```{code-block} yaml
:caption: crowd.panel.yaml

# Four characters at a close-up cannot fit side by side. A real camera operator
# would step backwards, so that is what happens: everybody gets smaller and more of
# the body comes into view.
#
# The requested shot is an UPPER BOUND ON TIGHTNESS, not a promise -- and the retreat
# is reported rather than done silently, because a panel that is quietly not the shot
# you asked for is a panel you cannot debug. Look at the note under the picture:
# `camera-retreated`. To make it go away, widen the panel or ask for a looser shot.
#
# A retreat is a compromise the compiler can make. Constraints that cannot all hold are
# not: the last line shows one.

panel:
  size: [1400, 900]
  margin: 24

camera:
  shot: close_up
  angle: high

cast:
  alice: {reference: alice}
  bob:   {reference: bob,   pose: arms_crossed}
  carol: {reference: alice, pose: hands_on_hips}
  dave:  {reference: bob,   pose: pointing}

script:
  - say: {by: alice, text: "All here?", prefer: top_left}
  - say: {by: dave,  text: "Looks like it."}

staging:
  - alice left_of bob
  - bob left_of carol
  - carol left_of dave
  - alice ground_shared_with bob
  - bob ground_shared_with carol
  - carol ground_shared_with dave

# Try this: delete the "# " that starts the last line. Dave left of Alice closes a loop
# that no order can satisfy: the error `ordering-cycle`, on that line.
#   - dave left_of alice
```

```{code-block} yaml
:caption: words.panel.yaml

# Too many words for one balloon: a note, not an error.
#
# Dark Horse's script format asks for "approximately 25 words per balloon, and about 50
# words per panel, max". Bob's answer holds 34, so `scenet check` notes it, on its line,
# under the rule `word-limit`. It is a limit a letterer works to, not a contradiction: the
# panel compiles all the same, and the balloon is lettered as large as it has to be.
#
# Words are counted as they are lettered: `--` and an ellipsis are no words, and the
# underscores around a stressed word add none.
#
# To make the note go away, split the balloon in two -- a second `say:` by Bob, which is
# what a letterer would do -- or carry the rest of the words to the next panel.

panel: {size: [1000, 700]}
camera: {shot: full_shot}

cast:
  alice: {reference: alice, at: left_third}
  bob:   {reference: bob,   pose: arms_crossed, at: right_third, facing: left}

staging:
  - alice left_of bob
  - alice looking_at bob

script:
  - say: {by: alice, text: "So what happened?"}
  - say: {by: bob, text: "Well, I got up late, missed the bus, walked all the way, lost my keys on the way, found them again, and then the door was locked anyway, so I just came back here."}

# Try this: delete the "# " that starts the last line. Alice opens a stressed word with
# an underscore and never closes it: the error `unbalanced-emphasis`, on that line.
#   - say: {by: alice, text: "You _walked?"}
```

## What the compiler decided

**The camera stepped back.** Build the panel with four people:

```bash
scenet build crowd.panel.yaml
```

```text
wrote crowd.svg
crowd.panel.yaml: note: camera-retreated: camera retreated to 26% of the requested 'close_up' framing so the cast would fit across the panel
```

The shot you ask for is the closest that the camera can be. Four people do not fit in this panel
at that size, so Scenet draws them at a third of it. It always tells you when it does this.
Otherwise you would see a picture that is not the shot you asked for, and you would not know why.
To make the note go away, make the panel wider or ask for a wider shot.

**Scenet can step back, but it cannot solve a contradiction.** The last line of the file is
`dave left_of alice`, and it is commented out: the `#` in front of it tells Scenet to ignore it.
Delete the `#` and the space after it. Now each of the four people has to be to the left of the
next one, all the way round in a circle. No camera can show that, so you get the error
`ordering-cycle` on that line.

**Too many words is only a note.** Bob's answer has 34 words, and the publisher Dark Horse asks
for about 25 in a balloon at most. Scenet draws the panel anyway. To make the note go away, do
what a letterer would do and split the text into two balloons.

There are other compile notes. Each has its own example under [Try it](#try-it):

- [`curved-tail`](../reference/diagnostics.md#curved-tail): the tail of a balloon had to bend to
  go around another balloon.
- [`cropped-mouth`](../reference/diagnostics.md#cropped-mouth): the edge of the panel cuts off the
  mouth of somebody who speaks.
- [`cropped-marks`](../reference/diagnostics.md#cropped-marks): some marks go past the edge of the
  panel.
- [`cropped-feet`](../reference/diagnostics.md#cropped-feet): in a full shot, the edge of the
  panel cuts off the feet of a tall character.
- [`inset-covers-face`](../reference/diagnostics.md#inset-covers-face): an inset covers a face.
- [`slant-cuts-face`](../reference/diagnostics.md#slant-cuts-face): a slanted edge cuts through a
  face.
- [`crowded-lettering`](../reference/diagnostics.md#crowded-lettering): the panel is very full, so
  Scenet broke the lines in another way, moved the text closer together, or made it smaller.
- [`italic-stand-in`](../reference/diagnostics.md#italic-stand-in): you named a regular font but
  no italic one, so Scenet used the regular one for the captions.

## Reading the panel behind them

When a panel looks wrong, start with these two options:

- `--debug` makes a second picture, with lines drawn over the panel. They show the outline of each
  person, the circle around each face, important points such as the mouth, the direction each
  person looks, and the tail of each balloon.
- `--core` writes the **Panel Core**, a text file with every number that Scenet calculated, next
  to the names you used.

```bash
scenet build crowd.panel.yaml --core --debug
```

```text
wrote crowd.svg
wrote crowd.core.json
wrote crowd.debug.svg
crowd.panel.yaml: note: camera-retreated: camera retreated to 26% of the requested 'close_up' framing so the cast would fit across the panel
```

In the Panel Core, look for `pullback` under the camera. It says how far the camera stepped back.
[Debug a layout](../howto/debug_a_layout.md) explains the picture that `--debug` makes, one part
at a time.

## A picture a screen reader can read

Somebody who cannot see your comic can still follow it. A screen reader says the
[`description`](../reference/language/description.md) of the panel first. If you did not write
one, it says the one that Scenet wrote, with the shot, the setting and where each person is. Then
it says every balloon, caption and sound, in reading order. The pictures in this tour have exactly
this text as their alternative text.

When you put a picture in a web page, you have to do it in a way that keeps this text. [Make
accessible output](../howto/make_accessible_output.md) shows how. If another program processes the
SVG afterwards and you do not want the text in it, use `--no-aria`.

## Files for an image model

Scenet's drawings are simple, and they are not finished art. But Scenet knows exactly where
everybody stands and how they are posed. With `--conditioning`, it writes this down in files that
an image model can follow when it paints the panel:

```bash
scenet build crowd.panel.yaml --conditioning
```

```text
wrote crowd.svg
wrote crowd.pose.json
wrote crowd.boxes.json
wrote crowd.depth.svg
wrote crowd.mask.svg
wrote crowd.semantics.json
crowd.panel.yaml: note: camera-retreated: camera retreated to 26% of the requested 'close_up' framing so the cast would fit across the panel
```

These files hold:

- the poses, in the OpenPose JSON format;
- a box around each thing in the panel, with a few words that describe it;
- a depth map, which shows what is near and what is far;
- a mask, in which each person and each mass has its own flat colour;
- a description of the panel for programs, the semantics.

Scenet does not run any model. [Export for image models](../howto/export_for_image_models.md)
explains how to use each file.

## A check in CI

If you keep your comic on a site such as GitHub, it can check your files each time you change
them. This is called continuous integration, or CI. `scenet check` works there without any special
setting. When there is an error, it exits with the code 1, and the CI job fails. When there are
only notes, or nothing at all, it exits with 0.

With `--format sarif`, Scenet writes its messages in SARIF, a format that GitHub can read. GitHub
then shows each message in the pull request, on the line that caused it:

```bash
scenet check --format sarif -o findings.sarif words.panel.yaml crowd.panel.yaml
```

[Build and check a comic in CI](../howto/build_in_ci.md) shows how to set this up from start to
finish. You can also see the same messages in VS Code while you type, as [Editor
support](../howto/editor_support.md) explains.

## A build that follows every save

```bash
scenet build crowd.panel.yaml --watch
```

With `--watch`, Scenet builds the picture once and then keeps running. It builds the picture again
each time you save the document or a file that the document names. Open the SVG in a browser next
to your editor, and reload it to see the change. To stop, press Ctrl-C. If you install the
[`watch` extra](../howto/install.md#extras), your computer tells Scenet when a file changes, so
Scenet does not have to look at the files again and again.

## Try it

Each of these examples gives a note on purpose. In each one, a comment that starts with "Try this"
shows a line that is commented out. If you delete the `#` and the space after it, the file has an
error.

- [The camera retreats](https://creatoan.github.io/scenet/playground/#example=crowd-pullback):
  this is the panel you built. Delete the `#` and the space after it on the last line.
- [Too many words](https://creatoan.github.io/scenet/playground/#example=too-many-words): split
  Bob's answer into two `say` lines.
- [A page miscounted](https://creatoan.github.io/scenet/playground/#example=a-page-miscounted):
  the heading gives the wrong number of panels. The note is `panel-count`.
- [Not read as
  dialogue](https://creatoan.github.io/scenet/playground/#example=not-read-as-dialogue): a line
  looks like dialogue, but the name is not in the cast. The note is `looks-like-dialogue`.
- [Nearly a heading](https://creatoan.github.io/scenet/playground/#example=nearly-a-heading): some
  lines of this script are almost right. The notes are `looks-like-heading`,
  [`looks-like-directive`](../reference/diagnostics.md#looks-like-directive) and
  [`pages-as-one-page`](../reference/diagnostics.md#pages-as-one-page).
- [For the artist](https://creatoan.github.io/scenet/playground/#example=for-the-artist): the
  notes are [`unread-parenthetical`](../reference/diagnostics.md#unread-parenthetical) and
  [`looks-like-emphasis`](../reference/diagnostics.md#looks-like-emphasis).
- [A relation left
  out](https://creatoan.github.io/scenet/playground/#example=a-relation-left-out): the note is
  [`dropped-relation`](../reference/diagnostics.md#dropped-relation).
- [A tail that bends](https://creatoan.github.io/scenet/playground/#example=a-tail-that-bends):
  the note is `curved-tail`.
- [A mouth cropped
  away](https://creatoan.github.io/scenet/playground/#example=a-mouth-cropped-away): the note is
  `cropped-mouth`.
- [Marks cut off](https://creatoan.github.io/scenet/playground/#example=marks-cut-off): the note
  is `cropped-marks`.
- [Feet cut off](https://creatoan.github.io/scenet/playground/#example=feet-cut-off): the note is
  `cropped-feet`.
- [An inset over a
  face](https://creatoan.github.io/scenet/playground/#example=an-inset-over-a-face): the note is
  `inset-covers-face`.
- [A slant through a
  face](https://creatoan.github.io/scenet/playground/#example=a-slant-through-a-face): the note is
  `slant-cuts-face`.
- [A panel too full](https://creatoan.github.io/scenet/playground/#example=a-panel-too-full): the
  note is `crowded-lettering`.
- [A face standing in](https://creatoan.github.io/scenet/playground/#example=a-face-standing-in):
  the notes are `italic-stand-in` and
  [`bold-italic-stand-in`](../reference/diagnostics.md#bold-italic-stand-in).

## Check it

```bash
scenet check words.panel.yaml crowd.panel.yaml
```

```text
words.panel.yaml:27:26: note: word-limit: this balloon holds 34 words; Dark Horse asks for about 25 a balloon or caption at most
words.panel.yaml: ok
crowd.panel.yaml: ok
```

You can recognise a note by the word `note:` before its name. The file is still `ok`.

`scenet check --deep` checks more. If a file has no errors, Scenet also compiles it completely,
without writing a picture. This finds two errors that `check` alone cannot find,
[`layout`](../reference/diagnostics.md#layout) and
[`balloon-placement`](../reference/diagnostics.md#balloon-placement). It also shows you the
compile notes.

## What you learned

- Scenet gives you three kinds of message. An error stops the build. A note from `check` says that
  you went past a recommended limit. A compile note tells you about a decision. Every message has
  a name and an entry in the list of messages.
- `--debug` shows how Scenet placed things, and `--core` shows the numbers.
- Every SVG contains the text that a screen reader says.
- `--conditioning` writes files for an image model. `--format sarif` shows the messages in a pull
  request. `--watch` builds the picture again each time you save.

You have now seen the whole language. The twelve chapters taught you everything you need to write
any example in the [gallery](../gallery.md).

## Where to go next

- [The list of messages](../reference/diagnostics.md) and [the command line](../reference/cli.md)
  give all the details.
- [The language reference](../reference/language/index.md) describes every part of a file, and
  [All keys, A to Z](../reference/language/keys.md) lists every key.
- [The how-to guides](../howto/index.md) each explain one task.
