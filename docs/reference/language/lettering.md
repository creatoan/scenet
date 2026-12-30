# `lettering`

<!-- facts: lettering -->
How the lettering is set: the dialogue type size, and the font files.

| | |
|---|---|
| Where | A `.panel.yaml`; a panel under `panels:`; beside `panels:`, for every panel. In a comic script: `@lettering:` in a panel, or `lettering:` in the front matter |
| Type | a mapping |
| Default | each key's own |
| Since | 0.11 |
| Diagnostics | [`invalid-field`](../diagnostics.md#invalid-field), [`unknown-key`](../diagnostics.md#unknown-key), [`duplicate-key`](../diagnostics.md#duplicate-key) |
<!-- /facts -->

How the lettering is set: its size, and the face it is set in. Both are the author's to choose,
and the compiler measures every line against exactly what was chosen, because a balloon's size
decides where it can go.

![A page of two panels of Alice and Bob in the rain, a long shot and a medium shot, every balloon and the caption lettered at the one type size the page sets](../../images/gallery/29-type-size.page-1.svg)

Set beside `panels:`, lettering is a default every panel inherits, which is how a whole page
letters at one size you chose. Set on one panel, it letters that panel alone. In a comic script,
put it in the front matter for every panel, or in an `@lettering:` directive for one.

```{scenet-example}
lettering: {size: 46}
cast: {alice: {reference: alice}}
script:
  - say: {by: alice, text: "Big type, for a children's comic."}
```

**See also:** [`say.text`](script.md#saytext), which line breaking is measured for;
[Letter in your own font](../../howto/letter_in_your_own_font.md).

## `lettering.size`

<!-- facts: lettering.size -->
The dialogue type size, in panel units; captions keep 30 parts in 35 of it. Left out, 3.5% of the height the panel letters against -- its own, or one tier of a three-tier page -- counted as 600 at least and 1000 at most: 21 to 35 units, which print at 6 to 10 points.

| | |
|---|---|
| Where | A `.panel.yaml`; a panel under `panels:`; beside `panels:`, for every panel. In a comic script: `@lettering:` in a panel, or `lettering:` in the front matter |
| Type | a number |
| Values | above 0 |
| Default | none |
| Since | 0.11 |
| Diagnostics | [`invalid-field`](../diagnostics.md#invalid-field), [`balloon-placement`](../diagnostics.md#balloon-placement), [`crowded-lettering`](../diagnostics.md#crowded-lettering) |
| In the gallery | [Type size](../../gallery.md#type-size) |
<!-- /facts -->

Left out, dialogue is lettered at 3.5% of the height the panel letters against and captions at
3% -- the panel's own height when it stands alone, and one tier of a three-tier page when it is
on a page, so that no letterer's short panel and tall panel are set at two sizes. That height counts
as 600 units at least and 1000 at most. A unit is a tenth of a millimetre, so dialogue nobody sized
is 21 to 35 units, which print at 6 to 10 points, whether the panel is a strip or fills a page. That
is a good default and a bad only choice: a children's comic wants larger type, a picture meant for a
thumbnail much larger, and neither is something the compiler should guess. A size you write is taken
as it is, whatever it prints at.

`size` is in the units of `panel.size`, which on a page are the page's, since a panel there is
compiled at its frame's size. Captions keep their proportion to it, 30 parts in 35; a line
written `size: small` and a sound effect are measured from it too.

The type is measured at exactly this size, so it decides how big every balloon is. A size too
large for the panel leaves a balloon nowhere to go, which `scenet check --deep` reports as
`balloon-placement`.

In a panel too full for its lettering as it is normally set, the lettering takes other line breaks,
closer boxes, less margin and last a smaller type for the whole panel, never under 15.75 units, 4.5
points in print. A note, [`crowded-lettering`](../diagnostics.md#crowded-lettering), says which. A
size you write is never made smaller.

```{scenet-example}
lettering: {size: 24}
cast:
  alice: {reference: alice, at: left_third}
  bob: {reference: bob, at: right_third, facing: left}
script:
  - say: {by: alice, text: "Small type leaves the picture room to breathe."}
  - say: {by: bob, text: "And the balloons room to move."}
```

**See also:** [`say.size`](script.md#saysize), [`sfx.size`](script.md#sfxsize).

## `lettering.font`

<!-- facts: lettering.font -->
The font files to letter in, relative to the document: one file for every face, or one for each. Left out, Comic Neue.

| | |
|---|---|
| Where | A `.panel.yaml`; a panel under `panels:`; beside `panels:`, for every panel. In a comic script: `@lettering:` in a panel, or `lettering:` in the front matter |
| Type | text, or a mapping |
| Default | none |
| Since | 0.11 |
| Diagnostics | [`invalid-field`](../diagnostics.md#invalid-field), [`unknown-key`](../diagnostics.md#unknown-key), [`duplicate-key`](../diagnostics.md#duplicate-key), [`font-file`](../diagnostics.md#font-file), [`missing-glyph`](../diagnostics.md#missing-glyph), [`italic-stand-in`](../diagnostics.md#italic-stand-in), [`bold-italic-stand-in`](../diagnostics.md#bold-italic-stand-in), [`limit`](../diagnostics.md#limit) |
| In the gallery | [Your own font](../../gallery.md#your-own-font) |
<!-- /facts -->

Scenet letters in Comic Neue unless you name a face of your own. A font is always a **file
you name**, never a font installed on the machine: what is measured has to be the same
everywhere, or the same document would letter differently on two computers. Write one file for
every face, `font: fonts/Comic-Regular.ttf`, or a mapping with a file for each.

![Two panels of Alice and Bob lettered in Comic Neue: dialogue, a caption and the sound CLUNK](../../images/gallery/42-your-own-font.strip.svg)

- **Paths are relative to the document**, the way a link in a web page is: `fonts/x.ttf` is the
  `fonts` folder beside the file, wherever `scenet` was run from. A path may not leave the
  document's root: its own folder, or the nearest folder above it that holds a `scenet.toml`, or
  the folder `--root` names. So `../fonts/x.ttf` is read only with an empty `scenet.toml` in a
  folder that holds both, or `--root` that folder. An absolute path is refused, so a document and
  its fonts move together, and a server compiling documents it is sent reads only the files sent
  with them, never its own. Folders are separated by `/`,
  never `\`, which only Windows reads as a separator: a backslash is refused, so a document finds
  its files on every system or on none. Text compiled with no file behind it -- by the MCP
  server, say -- has no folder, so it can name a font only when its caller says which folder it
  belongs to, or sends the file with it.
- **TrueType or OpenType**, with a Unicode character map, since every line is measured against
  it -- kerning included. A path that is absolute, missing, or not such a font is reported as
  `font-file`, at the face that names it.
- **It must draw every character it letters.** A character is drawn when the face has a glyph for
  it other than `.notdef`. One it lacks is reported as `missing-glyph` at the balloon, caption or
  sound effect, naming the character and its code point, and nothing is built: it would have been
  measured as a blank and drawn as nothing. A space may be missing, and is set as wide as the
  face's own word space; a zero-width joiner, a variation selector or another default-ignorable
  character may be missing too, and takes no room. U+1680 OGHAM SPACE MARK is drawn, so it is not
  one of the spaces.
- **An accented letter may be written as one character or as two.** `é` typed as `e` and a
  combining U+0301, as macOS writes file names, is lettered as the one letter `é` when the face
  has it, and so are two marks on a letter, in either order. When the face has not, the letter and
  the mark are set one after the other, and a mark the face lacks is a `missing-glyph`. The text
  Panel Core records, and the one a screen reader reads, stay as you wrote them.
- **A face you do not name stands in from one you do**, and the compiler says so when a stand-in
  is used; see each face's card below. A family from one file stays one family, rather than
  mixing your face with the shipped one.

Panel Core records each face by its family, style and a digest of its bytes, never by where the
file was (a font with no family of its own is called by the first twelve characters of its digest); see [Panel Core](../panel_core.md). Rendering needs the same files, and refuses a panel
whose fonts it was not given rather than draw its lettering in a face it was not measured in.
`scenet build` and the playground hand them over for you. `--live-text` names your font's family.

The faces letterers use are mostly commercial, or free only on their own terms. You can name one;
Scenet can only ship a face whose licence allows it, which is why the default is Comic Neue, under
the SIL Open Font License. It draws the letters of most languages of western and central Europe. It
has no Greek, no Cyrillic and no Vietnamese, and lacks some letters of Turkish, Romanian, Latvian,
Lithuanian, Welsh and Maltese and the long vowels of romanised Japanese: for those, name a font that
has them, such as
[Source Sans Pro, the default up to 0.17](../../howto/letter_in_your_own_font.md#keep-source-sans-pro). In the
[playground](https://creatoan.github.io/scenet/playground/), **Font…** adds a file to the
document's `fonts/` folder for as long as the tab is open.

```{scenet-example}
:beside: examples/gallery
:playground: your-own-font

lettering: {font: fonts/ComicNeue-Regular.ttf}
cast: {alice: {reference: alice}}
script:
  - say: {by: alice, text: "One file, every face."}
```

**See also:** [Letter in your own font](../../howto/letter_in_your_own_font.md).

## `lettering.font.regular`

<!-- facts: lettering.font.regular -->
The font file dialogue and `spoken` captions are lettered in, relative to the document. Written alone, as `font: fonts/Comic.ttf`, it letters every face.

| | |
|---|---|
| Where | A `.panel.yaml`; a panel under `panels:`; beside `panels:`, for every panel. In a comic script: `@lettering:` in a panel, or `lettering:` in the front matter |
| Type | text |
| Default | none: required |
| Since | 0.11 |
| Diagnostics | [`invalid-field`](../diagnostics.md#invalid-field), [`missing-field`](../diagnostics.md#missing-field), [`font-file`](../diagnostics.md#font-file), [`limit`](../diagnostics.md#limit) |
<!-- /facts -->

The face italic and bold italic stand in from, when they are not named. It is the only face a
mapping must name, and writing `font:` as one path is writing this one.

```{scenet-example}
:beside: examples/gallery
:playground: your-own-font

lettering:
  font: {regular: fonts/ComicNeue-Regular.ttf}
cast: {alice: {reference: alice}}
script:
  - say: {by: alice, text: "Dialogue in Comic Neue."}
```

**See also:** [`lettering.font.italic`](#letteringfontitalic).

## `lettering.font.italic`

<!-- facts: lettering.font.italic -->
The font file every caption but a `spoken` one is lettered in. Left out, they are set in `regular`.

| | |
|---|---|
| Where | A `.panel.yaml`; a panel under `panels:`; beside `panels:`, for every panel. In a comic script: `@lettering:` in a panel, or `lettering:` in the front matter |
| Type | text |
| Default | none |
| Since | 0.11 |
| Diagnostics | [`invalid-field`](../diagnostics.md#invalid-field), [`font-file`](../diagnostics.md#font-file), [`italic-stand-in`](../diagnostics.md#italic-stand-in), [`limit`](../diagnostics.md#limit) |
<!-- /facts -->

Italic is what `locale`, `monologue` and `editorial` captions are set in, and what emphasis falls
back to when there is no bold italic. A real italic file, never a slant applied to the roman: a
synthetic slant would be measured as the roman and drawn as neither.

```{scenet-example}
:beside: examples/gallery
:playground: your-own-font

lettering:
  font: {regular: fonts/ComicNeue-Regular.ttf, italic: fonts/ComicNeue-Italic.ttf}
cast: {alice: {reference: alice}}
script:
  - caption: {text: "Later. The same corner."}
```

**See also:** [`caption.kind`](script.md#captionkind), which decides which captions are italic.

## `lettering.font.bold_italic`

<!-- facts: lettering.font.bold_italic -->
The font file a stressed word, `_word_`, is lettered in. Left out, it is `italic`, or `regular` when there is no italic, and a note says so.

| | |
|---|---|
| Where | A `.panel.yaml`; a panel under `panels:`; beside `panels:`, for every panel. In a comic script: `@lettering:` in a panel, or `lettering:` in the front matter |
| Type | text |
| Default | none |
| Since | 0.11 |
| Diagnostics | [`invalid-field`](../diagnostics.md#invalid-field), [`font-file`](../diagnostics.md#font-file), [`bold-italic-stand-in`](../diagnostics.md#bold-italic-stand-in), [`limit`](../diagnostics.md#limit) |
<!-- /facts -->

A word written between underscores is stressed, and lettered in bold italic, the letterers'
convention for it. The stressed word is measured in this face too, so it widens its balloon by
exactly as much as it is drawn wider.

```{scenet-example}
:beside: examples/gallery
:playground: your-own-font

lettering:
  font:
    regular: fonts/ComicNeue-Regular.ttf
    bold_italic: fonts/ComicNeue-BoldItalic.ttf
cast: {alice: {reference: alice}}
script:
  - say: {by: alice, text: "I _told_ you."}
```

**See also:** [`say.text`](script.md#saytext), where emphasis is written.

## `lettering.font.display`

<!-- facts: lettering.font.display -->
The font file sound effects are lettered in. Left out, the shipped display face, Bangers, whatever the other faces are.

| | |
|---|---|
| Where | A `.panel.yaml`; a panel under `panels:`; beside `panels:`, for every panel. In a comic script: `@lettering:` in a panel, or `lettering:` in the front matter |
| Type | text |
| Default | none |
| Since | 0.11 |
| Diagnostics | [`invalid-field`](../diagnostics.md#invalid-field), [`font-file`](../diagnostics.md#font-file), [`limit`](../diagnostics.md#limit) |
<!-- /facts -->

Sound effects are letters that are part of the picture, so they have a face of their own, and it
does not stand in from `regular`: left out, effects are lettered in Bangers, which ships with
Scenet, whatever the dialogue is set in.

```{scenet-example}
:beside: examples/gallery
:playground: your-own-font

lettering:
  font: {regular: fonts/ComicNeue-Regular.ttf, display: fonts/ComicNeue-Bold.ttf}
cast: {alice: {reference: alice}}
script:
  - sfx: {text: CLUNK, from: alice}
```

**See also:** [`sfx`](script.md#sfx).

## Capitals are yours to set

Comics are conventionally lettered in capitals, and Scenet sets exactly what you type. It does not
uppercase for you, because doing it well is not a case conversion: the personal pronoun "I" takes a
crossbar that every other capital I does not, and choosing between the two needs a font with both
forms and the contextual substitution that picks one, which only a full text shaper performs.
Scenet applies no glyph substitution at all, so a face that picks its crossbar "I" contextually will
not pick it here either. Write in capitals if you want them.
